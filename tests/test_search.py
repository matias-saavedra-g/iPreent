"""Templates search: words, typos and meaning. tests/search_cases.json is shared with android/.../SearchTest.kt:
`python tests/test_search.py` writes it again after a change to search.py, words.bin or the templates."""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from ipreent import cli, i18n, search, templates as t  # noqa: E402

ANDROID = ROOT / "android" / "app" / "src" / "main" / "assets"
CASES = ROOT / "tests" / "search_cases.json"
QUERIES = [
    "wedding", "boda", "birthday", "coffee", "wifi",                    # exact words, or their meaning
    "birth", "chris", "ca",                                             # the beginning of a word
    "chrismas", "brithday", "cumpleanios",                              # typos
    "Corazón", "CAFÉ", "niño",                                          # accents and capitals
    "birthday cake", "lista de compras", "gift for my mother",          # several words
    "gatito", "mudanza", "marriage", "cinema", "cine", "doctor",        # mostly by meaning
    "for my", "de la",                                                  # nothing but little words
    "xqzwvk", "", " ?! ",                                               # nothing found
]


def make_cases():
    """What Python finds now, with English names whatever the machine's language is."""
    index = search.Index(t.builtin(), t.category_name)
    return {"queries": [{"q": q, "hits": [[h.template.id, round(h.score, 6), h.similar] for h in index.search(q)[:10]]}
                        for q in QUERIES]}


def write_cases():
    os.environ["IPREENT_LANG"] = "en"
    i18n.reload()
    t.builtin.cache_clear()
    rows = ",\n".join("  " + json.dumps(c, ensure_ascii=False) for c in make_cases()["queries"])
    CASES.write_text('{"queries": [\n' + rows + "\n]}\n", encoding="utf-8", newline="\n")


@pytest.fixture(autouse=True)
def _english_templates(_english):
    t.builtin.cache_clear()
    yield
    t.builtin.cache_clear()


@pytest.fixture
def words_file(monkeypatch, tmp_path):
    """Puts other bytes (or None: no file) in place of words.bin."""
    def use(data):
        p = tmp_path / "words.bin"
        p.unlink(missing_ok=True)
        if data is not None:
            p.write_bytes(data)
        monkeypatch.setattr(search, "FILE", p)
        search.vectors.cache_clear()
    yield use
    search.vectors.cache_clear()


def ids(query, **how):
    return [h.template.id for h in t.search(query, **how)]


# ---- shared cases (SearchTest.kt) --------------------------------------------------------------

def test_shared_cases():
    want = json.loads(CASES.read_text(encoding="utf-8"))["queries"]
    got = make_cases()["queries"]
    assert [c["q"] for c in got] == [c["q"] for c in want]
    for g, w in zip(got, want):
        assert [(h[0], h[2]) for h in g["hits"]] == [(h[0], h[2]) for h in w["hits"]], w["q"]
        assert [h[1] for h in g["hits"]] == pytest.approx([h[1] for h in w["hits"]], abs=2e-6), w["q"]


def test_fold_and_words():
    assert search.fold("Corazón ÑANDÚ Über") == "corazon nandu uber"
    assert search.words("  Feliz cumpleaños, Matías! 2x1 ") == ["feliz", "cumpleanos", "matias", "2x1"]
    assert search.words("?! 😀") == []


def test_typo_counts_changed_added_missed_and_swapped_letters():
    assert search.typo("wedding", "weding", 1) and search.typo("weding", "wedding", 1)
    assert search.typo("birthday", "brithday", 1) and search.typo("coffee", "coffes", 1)
    assert search.typo("same", "same", 0) and not search.typo("coffee", "cofef", 1)
    assert not search.typo("wedding", "wed", 2)


def test_letters():
    assert search.letters("love", "love") == search.EXACT
    assert search.letters("lo", "love") == search.PREFIX and search.letters("l", "love") == 0
    assert search.letters("lovers", "love") == search.LONGER and search.letters("cats", "cat") == 0
    assert search.letters("coffe", "coffee") == search.PREFIX and search.letters("cofee", "coffee") == search.TYPO
    assert search.letters("hart", "heart") == 0                   # too short to guess
    assert search.letters("toffee", "coffee") == 0                # the first letter must be right
    assert search.letters("chrsitmsa", "christmas") == search.TYPO and search.letters("crtisms", "christmas") == 0


# ---- the word vectors --------------------------------------------------------------------------

def test_vectors_know_what_words_mean():
    v = search.vectors()
    alike = lambda a, b: search.alike(v.vector(a), v.vector(b))
    assert alike("wedding", "wedding") == pytest.approx(1)
    assert alike("wedding", "boda") > 0.6 > search.CLOSE > alike("wedding", "wifi")
    assert v.vector("xqzwvk") is None and v.weight("xqzwvk") == search.UNKNOWN_WEIGHT
    assert v.weight("the") < v.weight("wedding")


@pytest.mark.parametrize("data", [None, b"", b"IPW1", b"nonsense" * 10, "cut"])
def test_without_a_good_words_file_the_letters_still_work(words_file, data):
    words_file(search.FILE.read_bytes()[:-1] if data == "cut" else data)
    assert search.vectors() is None
    assert ids("coffee") == ["coffee-seal"] and "birthday" in ids("brithday") and "cat-stamp" in ids("gatito")
    assert ids("marriage") == [] and ids("") == []


def test_android_has_the_same_words_file():
    for name in ("words.bin", "LICENSES.txt"):
        assert (ANDROID / "search" / name).read_bytes() == (search.FILE.parent / name).read_bytes(), name


# ---- the collection ----------------------------------------------------------------------------

def test_every_builtin_template_has_search_words():
    assert [x.id for x in t.builtin() if len(search.words(x.tags)) < 2] == []


@pytest.mark.parametrize("lang", ["en", "es"])
def test_searches_work_in_both_languages(monkeypatch, lang):
    monkeypatch.setenv("IPREENT_LANG", lang)
    i18n.reload()
    t.builtin.cache_clear()
    for queries, want in ((("wedding", "boda", "marriage"), "laurel-monogram"), (("gatito", "kitten"), "cat-stamp"),
                          (("mudanza", "moving house"), "moving-box"), (("wifi", "internet"), "wifi-card"),
                          (("cinema", "cine"), "movie-ticket"), (("mother", "madre"), "mothers-day"),
                          (("christmas", "navidad"), "christmas-tree")):
        for q in queries:
            assert want in ids(q)[:5], (lang, q)


def test_your_words_come_before_similar_ones():
    for q in ("gatito", "Corazón", "birthday cake", "mother"):
        similar = [h.similar for h in t.search(q)]
        assert similar == sorted(similar) and {False, True} == set(similar), q
        assert all(h.score >= search.GOOD for h in t.search(q) if h.similar), q
    assert all(h.similar for h in t.search("marriage")) and len(ids("marriage")) <= search.MAX_SIMILAR


def test_equal_scores_keep_the_gallery_order():
    order = [x.id for x in t.builtin()]
    got = [order.index(i) for i in ids("wedding")]
    assert len(got) > 1 and got == sorted(got)


def test_a_name_counts_more_than_a_search_word_and_a_category():
    def tp(id, tags="", cat="notes"):
        return t.parse(f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:ip="urn:ipreent:template" viewBox="0 0 384 100" '
                       f'ip:category="{cat}" ip:tags="{tags}"/>', id)
    items = [tp("a1", cat="games"), tp("b2", tags="games"), tp("games")]
    assert [(h.template.id, h.score) for h in t.search("games", items)] == \
        [("games", 1.0), ("b2", pytest.approx(0.9)), ("a1", pytest.approx(0.7))]


# ---- command line ------------------------------------------------------------------------------

def rows(out):
    return [line.split()[1] for line in out.splitlines() if line.startswith("  ")]


def test_cli_search(capsys):
    cli.main(["template", "--search", "gatito"])
    exact, similar = capsys.readouterr().out.split("Similar:\n")
    assert rows(exact) == ["cat-stamp"] and "bookmark" in rows(similar)
    n = exact.split()[0]
    assert t.find(n).id == "cat-stamp"                            # the number is the one `ipreent template N` takes
    cli.main(["template", "--search", "marriage"])
    assert capsys.readouterr().out.startswith("Similar:\n")
    cli.main(["template", "--search", "birthday", "cake"])        # no quotes needed
    assert rows(capsys.readouterr().out)[0] == "birthday"
    with pytest.raises(SystemExit, match="Nothing found for “xqzwvk”"):
        cli.main(["template", "--search", "xqzwvk"])
    cli.main(["template", "--search", ""])
    assert "big-heart" in capsys.readouterr().out                 # nothing to look for: the whole list


def test_cli_search_in_a_category(capsys):
    cli.main(["template", "--search", "love", "--category", "stamps"])
    out = rows(capsys.readouterr().out)
    assert "love-stamp" in out and all("stamps" in t.find(i).categories for i in out)


def test_cli_search_numbers_your_own_svgs(capsys):
    t.user_dir().mkdir(parents=True)
    (t.user_dir() / "coffee-seal.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="50"/>')
    cli.main(["template", "--search", "coffee"])
    numbers = [int(line.split()[0]) for line in capsys.readouterr().out.splitlines()]
    assert numbers == [t.builtin().index(t.find("coffee-seal")) + 1, len(t.builtin()) + 1]


def test_an_unknown_name_suggests_by_meaning():
    with pytest.raises(t.TemplateError, match="Did you mean cat-stamp"):
        t.find("kitten")
    with pytest.raises(t.TemplateError) as e:
        t.find("xqzwvk")
    assert "Did you mean" not in str(e.value)


if __name__ == "__main__":
    write_cases()
