"""Builds ipreent/search/words.bin, the word vectors behind "search by meaning" in Templates (docs/TEMPLATES.md, Search).

A big multilingual embedding model is boiled down to a small table: the everyday words of English and Spanish, each
with a 64-number vector. The apps need no AI library and no internet: they look words up and compare vectors.

  pip install numpy safetensors "tokenizers<1"
  python tools/build_search_words.py FOLDER

FOLDER holds four downloads:
  model.safetensors, tokenizer.json   https://huggingface.co/minishlab/potion-multilingual-128M (MIT, 512 MB)
  eng_sentences.tsv.bz2, spa_sentences.tsv.bz2   https://downloads.tatoeba.org/exports/per_language/ (CC BY 2.0 FR);
                                      only used to count which words people use most

File format (little endian), the same bytes in ipreent/search/ and android/app/src/main/assets/search/:
  b"IPW1", uint32 number of words N, uint32 dimensions D, uint32 length L of the word list
  L bytes: the words, a-z only (lower case, no accents), sorted, each followed by "\\n"
  N bytes: weight of each word (its vector's length x 8: "the" is about 15, "wedding" over 100)
  N x D signed bytes: the vectors, each scaled so its largest number is 127
"""
import bz2
import collections
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ipreent import search, templates  # noqa: E402

WORDS_PER_LANGUAGE = 20000
DIMENSIONS = 64
SPANISH_BOOST = 5          # Tatoeba has about five times more English


def vocabulary(folder):
    """{folded word: its most used spelling}: corazon -> corazón."""
    spellings = {}
    for lang, boost in (("eng", 1), ("spa", SPANISH_BOOST)):
        count = collections.Counter()
        with bz2.open(folder / f"{lang}_sentences.tsv.bz2", "rt", encoding="utf-8") as f:
            for line in f:
                count.update(re.findall(r"[^\W\d_]+", line.rstrip("\n").split("\t")[-1].lower()))
        for word, n in count.most_common(WORDS_PER_LANGUAGE):
            seen = spellings.setdefault(search.fold(word), {})
            seen[word] = seen.get(word, 0) + n * boost
    for t in templates.builtin():                      # every search word of ours is in, however rare
        for word in re.findall(r"[^\W\d_]+", " ".join((t.tags, t.name, t.id)).lower()):
            spellings.setdefault(search.fold(word), {word: 1})
    return {k: max(v, key=v.get) for k, v in spellings.items() if re.fullmatch(r"[a-z]{2,24}", k)}


def main(folder):
    import numpy as np
    from safetensors.numpy import load_file
    from tokenizers import Tokenizer
    vocab = vocabulary(folder)
    keys = sorted(vocab)
    model = load_file(folder / "model.safetensors")["embeddings"]
    enc = Tokenizer.from_file(str(folder / "tokenizer.json")).encode_batch([vocab[k] for k in keys], add_special_tokens=False)
    v = np.stack([model[e.ids].mean(0) for e in enc])
    length = np.linalg.norm(v, axis=1)
    unit = v / np.maximum(length[:, None], 1e-9)
    _, _, axes = np.linalg.svd(unit.T @ unit)          # the 64 directions that keep the most of it
    v = v @ axes[:DIMENSIONS].T
    v = np.round(v / np.maximum(np.abs(v).max(1, keepdims=True), 1e-9) * 127).astype("int8")
    weights = np.clip(np.round(length * 8), 1, 255).astype("uint8")
    words = "".join(k + "\n" for k in keys).encode("ascii")
    data = struct.pack("<4sIII", b"IPW1", len(keys), DIMENSIONS, len(words)) + words + weights.tobytes() + v.tobytes()
    for d in (ROOT / "ipreent" / "search", ROOT / "android/app/src/main/assets/search"):
        d.mkdir(parents=True, exist_ok=True)
        (d / "words.bin").write_bytes(data)
    print(f"{len(keys)} words, {len(data) / 1e6:.2f} MB")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
