"""QR contents and barcodes. tests/code_cases.json is shared with android/.../CodesTest.kt."""
import json
from pathlib import Path

import pytest

from ipreent import cli, codes, i18n

ROOT = Path(__file__).parent.parent
CASES = json.loads((Path(__file__).parent / "code_cases.json").read_text(encoding="utf-8"))

# One valid example of every kind, to draw and read back.
SAMPLES = {
    "link": {"url": "example.com/menú?a=1"}, "text": {"text": "Hola ñandú € 😀\nlínea 2"},
    "wifi": {"ssid": 'Ca;sa "1"', "password": 'a:b\\c,d;e"9'},
    "contact": {"first": "Ana", "last": "Pérez; Soto", "phone": "+56 9 1234 5678", "email": "ana@example.cl"},
    "whatsapp": {"phone": "+56 9 1234 5678", "message": "Hola, ¿qué tal?"}, "phone": {"phone": "+56 9 1234 5678"},
    "sms": {"phone": "+56912345678", "message": "Hola: ñ"}, "email": {"to": "a@b.cl", "subject": "ñ"},
    "location": {"place": "-33.4372, -70.6506"}, "event": {"title": "Boda", "start": "2027-03-20 19:30"},
    "social": {"network": "tiktok", "user": "@yo"}, "bitcoin": {"address": "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"},
    "sepa": {"name": "François", "iban": "FR1420041010050500013M02606", "amount": "12.5", "text": "Factura ñ"},
    "otp": {"secret": "JBSWY3DPEHPK3PXP", "issuer": "Banco", "account": "ana"},
    "code128": {"data": "ORDER-12345"}, "ean13": {"data": "400638133393"}, "ean8": {"data": "7351353"},
    "upca": {"data": "03600029145"}, "upce": {"data": "425261"}, "isbn": {"data": "0-306-40615-2"},
    "itf14": {"data": "1540014128876"}, "gs1": {"data": "(01)04006381333931(10)LOT42(21)7"},
    "code39": {"data": "PART-42"}, "itf": {"data": "12345678"}, "codabar": {"data": "A12345B"},
    "datamatrix": {"data": "ñandú 123"}, "pdf417": {"data": "Hola ñandú " * 20}, "aztec": {"data": "Boleto 42 ñ"}}


@pytest.mark.parametrize("kind,values,want", CASES["payloads"])
def test_payloads(kind, values, want):
    if isinstance(want, dict):
        with pytest.raises(codes.CodeError) as e:
            codes.payload(kind, values)
        assert e.value.english == want["error"]
    else:
        assert codes.payload(kind, values) == want


def test_shared_cases():
    for kind, values, want in CASES["details"]:
        assert codes.details(kind, values) == want, kind
    for kind, data, want in CASES["bars"]:
        assert "".join(map(str, codes.bars(kind, codes.prepare(kind, data)))) == want, (kind, data)
    for kind, count, width, size, turn, want in CASES["bar_layout"]:
        try:
            got = list(codes.bar_layout(kind, count, width, size, turn))
        except codes.CodeError as e:
            got = e.key
        assert got == want, (kind, count, width, size, turn)
    for kind, across, width, size, want in CASES["square_dots"]:
        assert codes.square_dots(kind, across, width, size) == want, (kind, across, width, size)


def test_code128_known_encoding():
    assert all(sum(map(int, p)) == 11 for p in codes.C128) and len(codes.C128) == 106
    # "PJJ123C" from the Code 128 Wikipedia example, which starts in set A (103) and gets 54; from set B it's one more
    assert codes.code128_values("PJJ123C") == [104, 48, 42, 42, 17, 18, 19, 35, 55]
    assert codes.code128_values("1234")[:3] == [105, 12, 34]                    # digits go in pairs
    assert codes.code128_values("AB123456")[:5] == [104, 33, 34, 99, 12]        # set C in the middle when it's shorter


@pytest.mark.parametrize("kind", [k.id for k in codes.kinds()])
def test_every_kind_can_be_read_back(kind):
    zxingcpp = pytest.importorskip("zxingcpp")
    want = codes.payload(kind, SAMPLES[kind])
    if kind == "gs1":
        want = want.replace(codes.FNC1, "\x1d").lstrip("\x1d")
    elif kind == "upce":
        want = codes.upce_to_upca(want) + want[7]
    for size in codes.SIZES:
        for turn in ((False,) if codes.kind(kind).square else (False, True)):
            code = codes.make(kind, SAMPLES[kind], 384, size, caption="Below", turn=turn, with_details=True)
            assert code.image.width == 384 and code.dots >= 2 and (code.turned or not turn)
            got = [r.text for r in zxingcpp.read_barcodes(code.image, text_mode=zxingcpp.TextMode.Plain)]
            assert want.lstrip("0") in [t.lstrip("0") for t in got], (size, turn)


def test_long_barcodes_go_along_the_paper():
    assert not codes.make("code128", {"data": "A-1"}, 384).turned
    long = codes.make("code128", {"data": "A long name for one label"}, 384)
    assert long.turned and long.dots == 3 and not long.note()
    with pytest.raises(codes.CodeError) as e:
        codes.make("code128", {"data": "X" * 200}, 384)
    assert e.value.key == "long"
    with pytest.raises(codes.CodeError):
        codes.make("text", {"text": "x" * 5000}, 384)


def test_thin_codes_come_with_a_warning():
    assert "0.25 mm" in codes.make("code128", {"data": "ORDER-12345"}, 384).note()
    assert codes.make("ean13", SAMPLES["ean13"], 384).note() == ""              # 0.375 mm: over the 0.264 of GS1


def test_a_login_key_is_never_written_out():
    assert "JBSW" not in codes.details("otp", SAMPLES["otp"])


def test_catalogue_is_complete_in_both_languages():
    data = json.loads(codes.FILE.read_text(encoding="utf-8"))

    def texts(node):
        if isinstance(node, dict):
            if "en" in node:
                yield node
            else:
                for v in node.values():
                    yield from texts(v)
        elif isinstance(node, list):
            for v in node:
                yield from texts(v)
    for t in texts(data):
        assert t["en"].strip() and t["es"].strip()
        assert [n for n in "0123" if "{%s}" % n in t["en"]] == [n for n in "0123" if "{%s}" % n in t["es"]], t
    ids = [k["id"] for k in data["kinds"]]
    assert len(ids) == len(set(ids)) and set(ids) == set(SAMPLES)
    assert (ROOT / "android/app/src/main/assets/codes.json").read_bytes() == codes.FILE.read_bytes()


def test_errors_follow_the_language(monkeypatch):
    monkeypatch.setenv("IPREENT_LANG", "es")
    i18n.reload()
    with pytest.raises(codes.CodeError) as e:
        codes.payload("wifi", {})
    assert str(e.value) == "Nombre de la red: falta llenarlo" and e.value.english == "Network name: fill this in"


def test_cli(tmp_path, capsys):
    cli.main(["code"])
    assert "wifi" in capsys.readouterr().out
    cli.main(["code", "wifi", "--fields"])
    assert "Network name" in capsys.readouterr().out
    png = tmp_path / "w.png"
    cli.main(["code", "wifi", "Casa", "clave1234", "--set", "hidden=yes", "--details", "--preview", str(png)])
    assert png.exists()
    cli.main(["code", "text", "one\\ntwo", "--preview", str(png)])
    zxingcpp = pytest.importorskip("zxingcpp")
    from PIL import Image
    assert zxingcpp.read_barcodes(Image.open(png).convert("L"))[0].text == "one\ntwo"
    for bad in (["ean13", "4006381333930"], ["wifi", "a", "b", "c", "d", "e"], ["wifi", "--set", "nope=1"]):
        with pytest.raises(SystemExit):
            cli.main(["code", *bad, "--preview", str(png)])
