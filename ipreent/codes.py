"""QR codes and barcodes: what they can hold (Wi-Fi, contact, EAN-13...), checked and drawn for thermal paper.

`codes.json` lists every kind with its fields and all its texts in English and Spanish; both apps build their forms
from it. This module turns the filled-in fields into the text a scanner expects (`payload`), draws the bars itself
(`bars`: Code 128, EAN, UPC, ITF, Code 39, Codabar) and leaves the square codes to segno and ZXing (`matrix`). `make` puts it
all on paper: whole dots per bar, the white border each kind needs, text below, turned along the paper if too long.

Port: android/.../Codes.kt (same functions, same shared cases in tests/code_cases.json; codes.json is copied to
android/app/src/main/assets). Where each format comes from: docs/CODES.md.
"""
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw

from . import i18n, imaging

FILE = Path(__file__).with_name("codes.json")
SIZES = ("small", "medium", "large")
LEVELS = ("L", "M", "Q", "H")            # QR error correction: 7, 15, 25, 30 % of the code may be damaged
FNC1 = "\xf1"                            # Code 128's "GS1 data follows" / end-of-field sign, inside `prepare`d data
MAX_LINES = 2400                         # longest barcode along the paper (30 cm)
YES = ("yes", "true", "1", "on", "si", "sí")


@lru_cache(maxsize=1)
def _data():
    return json.loads(FILE.read_text(encoding="utf-8"))


def _pick(text, lang=None):
    """A codes.json text in the current language, or English."""
    return text.get(lang or i18n.language()) or text["en"]


def text(key, *args, lang=None):
    s = _pick(_data()["texts"][key], lang)
    return s.format(*args) if args else s


class CodeError(ValueError):
    """The fields can't make a code; str() says why in the user's language, `english` in English."""

    def __init__(self, key, *args):
        self.key, self.values = key, args
        super().__init__(text(key, *(a.label if isinstance(a, Field) else a for a in args)))

    @property
    def english(self):
        return text(self.key, *(_pick(a.labels, "en") if isinstance(a, Field) else a for a in self.values), lang="en")


class Field:
    def __init__(self, d):
        self.key, self.type = d["key"], d["type"]        # text, lines, digits, number, url, email, phone, secret, ...
        self.required, self.unless = d.get("required", False), d.get("unless")
        self.labels, self.hints, self.choices = d["label"], d.get("hint"), d.get("choices", [])

    @property
    def label(self):
        return _pick(self.labels)

    @property
    def hint(self):
        return _pick(self.hints) if self.hints else ""

    @property
    def options(self):
        """[(id, name)] of a choice."""
        return [(c["id"], _pick(c["name"])) for c in self.choices]

    def shown(self, values):
        """False for a field another one makes pointless (the password of an open network)."""
        return not (self.unless and values.get(self.unless[0]) == self.unless[1])


class Kind:
    def __init__(self, d):
        self.id, self.group = d["id"], d["group"]        # group: qr (contents of a QR code) or bar (other codes)
        self.square = self.group == "qr" or d.get("square", False)
        self.names, self.helps = d["name"], d["help"]
        self.fields = [Field(f) for f in d["fields"]]

    @property
    def name(self):
        return _pick(self.names)

    @property
    def help(self):
        return _pick(self.helps)

    def field(self, key):
        return next(f for f in self.fields if f.key == key)


@lru_cache(maxsize=1)
def _kinds():
    return {d["id"]: Kind(d) for d in _data()["kinds"]}


def kinds(group=None):
    return [k for k in _kinds().values() if group in (None, k.group)]


def kind(kind_id):
    return _kinds()[kind_id]


# ---- what goes inside a QR code ---------------------------------------------------------------

def _clean(k, values):
    """The values by key: spaces round them removed (not in secrets), hidden fields dropped, required ones there."""
    out = {}
    for f in k.fields:
        v = str(values.get(f.key) or "").replace("\r\n", "\n")
        if f.type == "check":
            out[f.key] = "yes" if v.strip().lower() in YES else ""
        elif f.type == "choice":
            ids = [c["id"] for c in f.choices]
            out[f.key] = v.strip().lower() or ids[0]
            if out[f.key] not in ids:
                raise CodeError("choice", f, ", ".join(ids))
        else:
            out[f.key] = v if f.type == "secret" or f.key == "ssid" else v.strip()
    for f in k.fields:
        if not f.shown(out):
            out[f.key] = ""
        elif f.required and not out[f.key].strip():
            raise CodeError("need", f)
    return out


def _esc(s, chars):
    return "".join("\\" + c if c in chars else c for c in s)


def _card(s):
    """Text inside a vCard or calendar event (RFC 6350, RFC 5545)."""
    return _esc(s, "\\;,").replace("\n", "\\n")


def _url(s):
    """Percent-encoded for a link: everything but letters, digits and - . _ ~"""
    return "".join(chr(b) if chr(b).isalnum() and b < 128 or chr(b) in "-._~" else f"%{b:02X}" for b in s.encode())


def _link(f, v):
    if re.search(r"\s", v):
        raise CodeError("link", f)
    if re.match(r"[A-Za-z][A-Za-z0-9+.-]*://|(mailto|tel|sms|smsto|geo|bitcoin|market):", v, re.I):
        return v
    return "https://" + v


def _phone(f, v):
    n = re.sub(r"[\s()./-]", "", v)
    if not re.fullmatch(r"\+?[0-9]{3,15}", n):
        raise CodeError("phone", f)
    return n


def _world_phone(f, v):
    """Digits with the country code, as wa.me wants them: no +, no zeros in front."""
    n = _phone(f, v)
    n = n[1:] if n.startswith("+") else n[2:] if n.startswith("00") else n
    if n.startswith("0") or len(n) < 8:
        raise CodeError("country", f)
    return n


def _email(f, v):
    if not re.fullmatch(r"[^\s@,;:<>?&]+@[^\s@,;:<>?&]+\.[^\s@,;:<>?&]+", v):
        raise CodeError("email", f)
    return v


def _amount(f, v, whole, decimals):
    """An amount with a decimal point, without extra zeros in front."""
    m = re.fullmatch(r"([0-9]{1,%d})(?:[.,]([0-9]{1,%d}))?" % (whole, decimals), v)
    if not m or not v.strip("0.,"):
        raise CodeError("amount", f)
    return m[1].lstrip("0") or "0", m[2] or ""


COORDINATES = re.compile(r"([+-]?[0-9]{1,3}(?:\.[0-9]+)?)\s*[,;\s]\s*([+-]?[0-9]{1,3}(?:\.[0-9]+)?)")


def coordinates(s):
    """"lat,lon" if [s] is a pair of coordinates, else None."""
    m = COORDINATES.fullmatch(s.strip())
    if not m or abs(float(m[1])) > 90 or abs(float(m[2])) > 180:
        return None
    return f"{m[1].lstrip('+')},{m[2].lstrip('+')}"


def _date(f, v):
    """(datetime, whether a time was written)"""
    m = re.fullmatch(r"([0-9]{4})-([0-9]{2})-([0-9]{2})(?:[ T]([0-9]{2}):([0-9]{2}))?", v)
    try:
        return datetime(*(int(x) for x in m.groups() if x)), m[4] is not None
    except (AttributeError, ValueError):
        raise CodeError("date", f) from None


def _wifi(k, v):
    ssid, password, security = v["ssid"], v["password"], v["security"]
    if len(ssid.encode()) > 32:
        raise CodeError("ssid", k.field("ssid"))
    if security in ("wpa", "wpa3") and not (re.fullmatch(r"[ -~]{8,63}", password)
                                            or re.fullmatch(r"[0-9A-Fa-f]{64}", password)):
        raise CodeError("wpa", k.field("password"))
    # T is "WPA" for WPA2 and WPA3 alike; R:1 = "only WPA3" (Wi-Fi Alliance, WPA3 specification, section 7.1).
    out = "WIFI:" + {"wpa": "T:WPA;", "wpa3": "T:WPA;R:1;", "wep": "T:WEP;", "none": "T:nopass;"}[security]
    out += f"S:{_esc(ssid, WIFI_SPECIAL)};"
    if security != "none":
        out += f"P:{_esc(password, WIFI_SPECIAL)};"
    return out + ("H:true;" if v["hidden"] else "") + ";"


WIFI_SPECIAL = "\\;,:\""


def _contact(k, v):
    if not (v["first"] or v["last"] or v["org"]):
        raise CodeError("need_name")
    lines = ["BEGIN:VCARD", "VERSION:3.0", f"N:{_card(v['last'])};{_card(v['first'])};;;",
             "FN:" + _card(" ".join(x for x in (v["first"], v["last"]) if x) or v["org"])]
    if v["org"]:
        lines.append("ORG:" + _card(v["org"]))
    if v["title"]:
        lines.append("TITLE:" + _card(v["title"]))
    if v["phone"]:
        lines.append("TEL:" + _phone(k.field("phone"), v["phone"]))
    if v["email"]:
        lines.append("EMAIL:" + _email(k.field("email"), v["email"]))
    if v["url"]:
        lines.append("URL:" + _link(k.field("url"), v["url"]))
    if v["address"]:
        lines.append(f"ADR:;;{_card(v['address'])};;;;")
    if v["note"]:
        lines.append("NOTE:" + _card(v["note"]))
    return "\r\n".join(lines + ["END:VCARD"])


def _event(k, v):
    start, timed = _date(k.field("start"), v["start"])
    end, end_timed = _date(k.field("end"), v["end"]) if v["end"] else (None, timed)
    if v["allday"] or not timed:
        # The end day is the first day after the event.
        stamp, first = ";VALUE=DATE:%Y%m%d", start.replace(hour=0, minute=0)
        last = (end or start).replace(hour=0, minute=0) + timedelta(days=1)
        if last <= first:
            raise CodeError("order")
    else:
        if not end_timed:
            raise CodeError("date", k.field("end"))
        stamp, first, last = ":%Y%m%dT%H%M00", start, end or start + timedelta(hours=1)
        if last < first:
            raise CodeError("order")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "BEGIN:VEVENT", "SUMMARY:" + _card(v["title"]),
             "DTSTART" + first.strftime(stamp), "DTEND" + last.strftime(stamp)]
    if v["place"]:
        lines.append("LOCATION:" + _card(v["place"]))
    if v["note"]:
        lines.append("DESCRIPTION:" + _card(v["note"]))
    return "\r\n".join(lines + ["END:VEVENT", "END:VCALENDAR"])


PROFILES = {"instagram": "instagram.com/{}", "facebook": "facebook.com/{}", "tiktok": "tiktok.com/@{}",
            "youtube": "youtube.com/@{}", "x": "x.com/{}", "telegram": "t.me/{}", "linkedin": "linkedin.com/in/{}",
            "github": "github.com/{}", "paypal": "paypal.me/{}"}


def _social(k, v):
    user = v["user"].removeprefix("@")
    if not re.fullmatch(r"[^\s/?#@:]+", user):
        raise CodeError("user", k.field("user"))
    return "https://" + PROFILES[v["network"]].format(_url(user))


def _iban(f, v):
    iban = re.sub(r"\s", "", v).upper()
    if not re.fullmatch(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}", iban) or \
            int("".join(str(int(c, 36)) for c in iban[4:] + iban[:4])) % 97 != 1:
        raise CodeError("iban", f)
    return iban


def _sepa(k, v):
    """European Payments Council guideline EPC069-12, version 002 (UTF-8)."""
    for key, limit in (("name", 70), ("text", 140)):
        if len(v[key]) > limit:
            raise CodeError("length", k.field(key), limit)
    iban = _iban(k.field("iban"), v["iban"])
    bic = re.sub(r"\s", "", v["bic"]).upper()
    if bic and not re.fullmatch(r"[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?", bic):
        raise CodeError("bic", k.field("bic"))
    amount = ""
    if v["amount"]:
        whole, cents = _amount(k.field("amount"), v["amount"], 9, 2)
        amount = f"EUR{whole}.{cents.ljust(2, '0')}"
    lines = ["BCD", "002", "1", "SCT", bic, v["name"], iban, amount, "", "", v["text"].replace("\n", " ")]
    while not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def _bitcoin(k, v):
    """BIP 21. Bech32 addresses (bc1...) are written in small letters."""
    address = v["address"].removeprefix("bitcoin:")
    if re.fullmatch(r"(?i:bc1)[0-9A-Za-z]{11,87}", address):
        address = address.lower()
    elif not re.fullmatch(r"[13][1-9A-HJ-NP-Za-km-z]{25,34}", address):
        raise CodeError("bitcoin", k.field("address"))
    query = []
    if v["amount"]:
        whole, part = _amount(k.field("amount"), v["amount"], 8, 8)
        query.append("amount=" + whole + ("." + part if part.strip("0") else ""))
    if v["label"]:
        query.append("label=" + _url(v["label"]))
    return "bitcoin:" + address + ("?" + "&".join(query) if query else "")


def _otp(k, v):
    secret = re.sub(r"[\s-]", "", v["secret"]).upper().rstrip("=")
    if not re.fullmatch(r"[A-Z2-7]{8,}", secret):
        raise CodeError("secret", k.field("secret"))
    issuer, account = _url(v["issuer"]), _url(v["account"])
    return f"otpauth://totp/{issuer}:{account}?secret={secret}&issuer={issuer}"


def _whatsapp(k, v):
    return "https://wa.me/" + _world_phone(k.field("phone"), v["phone"]) + \
        ("?text=" + _url(v["message"]) if v["message"] else "")


def _sms(k, v):
    return "SMSTO:" + _phone(k.field("phone"), v["phone"]) + (":" + v["message"] if v["message"] else "")


def _mail(k, v):
    query = [f"{name}={_url(v[key])}" for name, key in (("subject", "subject"), ("body", "body")) if v[key]]
    return "mailto:" + _email(k.field("to"), v["to"]) + ("?" + "&".join(query) if query else "")


def _location(k, v):
    where = coordinates(v["place"])
    if v["app"] == "geo":
        if not where:
            raise CodeError("coordinates", k.field("place"))
        return "geo:" + where
    return "https://www.google.com/maps/search/?api=1&query=" + _url(where or v["place"])


_BUILD = {"link": lambda k, v: _link(k.field("url"), v["url"]), "text": lambda k, v: v["text"], "wifi": _wifi,
          "contact": _contact, "whatsapp": _whatsapp, "sms": _sms, "email": _mail, "location": _location,
          "phone": lambda k, v: "tel:" + _phone(k.field("phone"), v["phone"]), "event": _event, "social": _social,
          "sepa": _sepa, "bitcoin": _bitcoin, "otp": _otp}


def payload(kind_id, values):
    """The text inside the code: what a scanner reads. CodeError says what is missing or wrong."""
    k = kind(kind_id)
    v = _clean(k, values)
    return _BUILD[kind_id](k, v) if k.group == "qr" else prepare(kind_id, v["data"])


def details(kind_id, values):
    """The same information for people, to print under a QR code (never the secret of a two-step login)."""
    k = kind(kind_id)
    if k.group != "qr":
        return ""
    v = _clean(k, values)
    if kind_id == "wifi":
        out = [text("wifi_details", v["ssid"]), text("password_details", v["password"]) if v["password"] else ""]
    elif kind_id == "contact":
        out = [" ".join(x for x in (v["first"], v["last"]) if x), v["title"], v["org"], v["phone"], v["email"],
               v["url"], v["address"]]
    elif kind_id == "event":
        out = [v["title"], v["start"][:10] if v["allday"] else v["start"], v["place"]]
    elif kind_id == "sepa":
        out = [v["name"], _iban(k.field("iban"), v["iban"]), f"{v['amount']} EUR" if v["amount"] else "", v["text"]]
    elif kind_id == "bitcoin":
        out = [v["label"], v["address"], f"{v['amount']} BTC" if v["amount"] else ""]
    elif kind_id == "social":
        out = [dict(k.field("network").options)[v["network"]], "@" + v["user"].removeprefix("@")]
    elif kind_id == "otp":
        out = [v["issuer"], v["account"]]
    elif kind_id == "text":
        out = []
    else:
        out = [re.sub(r"^https?://", "", v[{"link": "url", "location": "place", "email": "to"}.get(kind_id, "phone")])]
    return "\n".join(x for x in out if x)


# ---- barcodes: checking the data ---------------------------------------------------------------

def check_digit(digits):
    """The GS1 check digit (EAN, UPC, ITF-14) that goes after [digits]."""
    return str(-sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(digits))) % 10)


def _checked(s, *lengths):
    """[s] with its check digit: added when it has the length without it, checked when it is there."""
    if not re.fullmatch(r"[0-9]+", s):
        raise CodeError("digits")
    full = lengths[-1]
    if len(s) == full - 1:
        return s + check_digit(s)
    if len(s) != full:
        raise CodeError("count", len(s), full - 1, full)
    if check_digit(s[:-1]) != s[-1]:
        raise CodeError("check", check_digit(s[:-1]))
    return s


def upce_to_upca(s):
    """The 11 digits (no check digit) that a number system and 6 UPC-E digits stand for."""
    n, d = s[0], s[1:7]
    if d[5] in "012":
        return n + d[:2] + d[5] + "0000" + d[2:5]
    if d[5] == "3":
        return n + d[:3] + "00000" + d[3:5]
    if d[5] == "4":
        return n + d[:4] + "00000" + d[4]
    return n + d[:5] + "0000" + d[5]


def _upce(s):
    if not re.fullmatch(r"[0-9]+", s):
        raise CodeError("digits")
    if len(s) == 6:
        s = "0" + s
    if len(s) not in (7, 8):
        raise CodeError("count", len(s), 6, 8)
    if s[0] not in "01":
        raise CodeError("upce")
    check = check_digit(upce_to_upca(s))
    if len(s) == 8 and s[7] != check:
        raise CodeError("check", check)
    return s[:7] + check


def _isbn(s):
    s = re.sub(r"[\s-]", "", s).upper().removeprefix("ISBN").lstrip(":")
    if re.fullmatch(r"[0-9]{9}[0-9X]", s):
        total = sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(s))
        if total % 11:
            raise CodeError("isbn")
        return _checked("978" + s[:9], 13)
    if not re.fullmatch(r"97[89][0-9]{10}", s):
        raise CodeError("isbn")
    return _checked(s, 13)


# GS1 application identifiers whose length is fixed: number of digits. The rest are text of any length.
GS1_FIXED = {"00": 18, "01": 14, "02": 14, "11": 6, "12": 6, "13": 6, "15": 6, "16": 6, "17": 6, "20": 2,
             **{str(n): 6 for n in range(310, 370)}}
# After these the next piece can follow directly; after any other one a separator (FNC1) is needed.
GS1_NO_SEPARATOR = {"00", "01", "02", "03", "04", "11", "12", "13", "14", "15", "16", "17", "18", "19", "20", "31",
                    "32", "33", "34", "35", "36", "41"}


def gs1_parts(s):
    """[(identifier, value)] of "(01)...(10)..."."""
    parts = re.findall(r"\(([0-9]{2,4})\)([^()]+)", s)
    if not parts or "".join(f"({a}){v}" for a, v in parts) != s:
        raise CodeError("gs1")
    out = []
    for ai, v in parts:
        v = v.strip()
        if not v or not all(" " < c <= "~" for c in v):
            raise CodeError("ascii")
        size = GS1_FIXED.get(ai) or GS1_FIXED.get(ai[:3] if len(ai) == 4 else "")
        if size and not re.fullmatch("[0-9]{%d}" % size, v):
            raise CodeError("gs1_digits", ai, size)
        if ai in ("00", "01", "02") and check_digit(v[:-1]) != v[-1]:
            raise CodeError("gs1_check", ai, check_digit(v[:-1]))
        if ai in ("11", "12", "13", "15", "16", "17") and not ("01" <= v[2:4] <= "12" and v[4:] <= "31"):
            raise CodeError("gs1_date", ai)
        out.append((ai, v))
    return out


C39 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ-. $/+%"
CODABAR = "0123456789-$:/.+ABCD"


def prepare(kind_id, s):
    """The data as it goes in the barcode: check digits added, checked against the rules of its kind."""
    if kind_id in ("ean13", "ean8", "upca", "itf14", "upce", "itf"):
        s = re.sub(r"[\s-]", "", s)
    if kind_id in ("ean13", "ean8", "upca", "itf14"):
        return _checked(s, {"ean13": 13, "ean8": 8, "upca": 12, "itf14": 14}[kind_id])
    if kind_id == "upce":
        return _upce(s)
    if kind_id == "isbn":
        return _isbn(s)
    if kind_id == "itf":
        if not re.fullmatch(r"[0-9]+", s):
            raise CodeError("digits")
        if len(s) % 2:
            raise CodeError("even")
        return s
    if kind_id == "gs1":
        parts, out = gs1_parts(s), FNC1
        for i, (ai, v) in enumerate(parts):
            out += ai + v + (FNC1 if i < len(parts) - 1 and ai[:2] not in GS1_NO_SEPARATOR else "")
        return out
    if kind_id == "code39":
        s = s.upper()
        if not all(c in C39 for c in s):
            raise CodeError("code39")
        return s
    if kind_id == "codabar":
        s = s.upper()
        if not re.fullmatch(r"[A-D].*[A-D]", s):
            s = f"A{s}A"
        if not re.fullmatch(r"[A-D][0-9$:/.+-]+[A-D]", s):
            raise CodeError("codabar")
        return s
    if kind_id == "datamatrix" and any(ord(c) > 0xFFFF for c in s):      # ZXing on Android can't write them
        raise CodeError("emoji")
    if kind_id == "code128" and not all(" " <= c <= "~" for c in s):
        raise CodeError("ascii")
    return s


def readable(kind_id, data):
    """What to print under the bars for prepared [data] (nothing under square codes)."""
    if kind_id in ("ean13", "isbn"):
        return f"{data[0]} {data[1:7]} {data[7:]}"
    if kind_id == "ean8":
        return f"{data[:4]} {data[4:]}"
    if kind_id == "upca":
        return f"{data[0]} {data[1:6]} {data[6:11]} {data[11]}"
    if kind_id == "upce":
        return f"{data[0]} {data[1:7]} {data[7]}"
    if kind_id == "itf14":
        return f"{data[0]} {data[1:3]} {data[3:8]} {data[8:13]} {data[13]}"
    return "" if kind(kind_id).square else data


# ---- barcodes: the bars ------------------------------------------------------------------------
# Every encoder returns modules: a list of 0/1, one per narrowest bar or space, without the white border.

def _widths(widths, first=1):
    """Modules from bar and space widths ("212222"), starting with a bar."""
    out = []
    for i, w in enumerate(widths):
        out += [first if i % 2 == 0 else 1 - first] * int(w)
    return out


def _bits(s):
    return [int(c) for c in s]


# Code 128: bar/space widths for values 0..105, then the stop pattern.
C128 = ("212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 "
        "122132 122231 113222 123122 123221 223211 221132 221231 213212 223112 312131 311222 321122 "
        "321221 312212 322112 322211 212123 212321 232121 111323 131123 131321 112313 132113 132311 "
        "211313 231113 231311 112133 112331 132131 113123 113321 133121 313121 211331 231131 213113 "
        "213311 213131 311123 311321 331121 312113 312311 332111 314111 221411 431111 111224 111422 "
        "121124 121421 141122 141221 112214 112412 122114 122411 142112 142211 241211 221114 413111 "
        "241112 134111 111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 214121 "
        "412121 111143 111341 131141 114113 114311 411113 411311 113141 114131 311141 411131 211412 "
        "211214 211232").split()
C128_STOP = "2331112"


def code128_values(data):
    """Symbol values for [data], check symbol included. Set B for text, set C (two digits per symbol) wherever
    that makes the code shorter; FNC1 is allowed anywhere."""
    if not data:
        raise CodeError("need", kind("code128").fields[0])
    if any(not " " <= c <= "~" and c != FNC1 for c in data):
        raise CodeError("ascii")
    n, far = len(data), 1 << 30

    def pair(i):
        return data[i:i + 2].isdigit() and i + 1 < n

    # Fewest symbols from position i to the end: writing the next one in set B / set C, and being in either set.
    write_b, write_c = [0] * (n + 1), [0] * (n + 1)
    in_b, in_c = [0] * (n + 3), [0] * (n + 3)
    for i in range(n - 1, -1, -1):
        write_b[i] = 1 + in_b[i + 1]
        write_c[i] = 1 + in_c[i + 1] if data[i] == FNC1 else 1 + in_c[i + 2] if pair(i) else far
        in_b[i], in_c[i] = min(write_b[i], 1 + write_c[i]), min(write_c[i], 1 + write_b[i])
    use_c = write_c[0] < write_b[0]
    values, i = [105 if use_c else 104], 0
    while i < n:
        if use_c and 1 + write_b[i] < write_c[i]:
            use_c = False
            values.append(100)
        elif not use_c and 1 + write_c[i] < write_b[i]:
            use_c = True
            values.append(99)
        if data[i] == FNC1:
            values.append(102)
            i += 1
        elif use_c:
            values.append(int(data[i:i + 2]))
            i += 2
        else:
            values.append(ord(data[i]) - 32)
            i += 1
    values.append((values[0] + sum(k * v for k, v in enumerate(values[1:], 1))) % 103)
    return values


def code128(data):
    """Code 128 modules for plain text (receipts use this directly)."""
    out = []
    for v in code128_values(data):
        out += _widths(C128[v])
    return out + _widths(C128_STOP)


EAN_L = "0001101 0011001 0010011 0111101 0100011 0110001 0101111 0111011 0110111 0001011".split()
EAN_R = ["".join("10"[int(b)] for b in p) for p in EAN_L]
EAN_G = [p[::-1] for p in EAN_R]
EAN13_SETS = "LLLLLL LLGLGG LLGGLG LLGGGL LGLLGG LGGLLG LGGGLL LGLGLG LGLGGL LGGLGL".split()
UPCE_SETS = "GGGLLL GGLGLL GGLLGL GGLLLG GLGGLL GLLGGL GLLLGG GLGLGL GLGLLG GLLGLG".split()


def _ean_half(digits, sets):
    return "".join({"L": EAN_L, "G": EAN_G, "R": EAN_R}[s][int(d)] for d, s in zip(digits, sets))


ITF_WIDE = "00110 10001 01001 11000 00101 10100 01100 00011 10010 01010".split()
C39_BITS = (0x034, 0x121, 0x061, 0x160, 0x031, 0x130, 0x070, 0x025, 0x124, 0x064, 0x109, 0x049, 0x148, 0x019, 0x118,
            0x058, 0x00D, 0x10C, 0x04C, 0x01C, 0x103, 0x043, 0x142, 0x013, 0x112, 0x052, 0x007, 0x106, 0x046, 0x016,
            0x181, 0x0C1, 0x1C0, 0x091, 0x190, 0x0D0, 0x085, 0x184, 0x0C4, 0x0A8, 0x0A2, 0x08A, 0x02A)
C39_STAR = 0x094
CODABAR_BITS = (0x03, 0x06, 0x09, 0x60, 0x12, 0x42, 0x21, 0x24, 0x30, 0x48, 0x0C, 0x18, 0x45, 0x51, 0x54, 0x15, 0x1A,
                0x29, 0x0B, 0x0E)


def _wide_narrow(bits, count):
    """Bars and spaces from a number whose 1 bits are the wide ones (twice as wide)."""
    return _widths("".join("2" if bits >> (count - 1 - i) & 1 else "1" for i in range(count)))


def bars(kind_id, data):
    """Modules of a barcode for data that went through `prepare`."""
    if kind_id in ("code128", "gs1"):
        return code128(data)
    if kind_id in ("ean13", "isbn"):
        return _bits("101" + _ean_half(data[1:7], EAN13_SETS[int(data[0])]) + "01010"
                     + _ean_half(data[7:], "RRRRRR") + "101")
    if kind_id == "upca":
        return bars("ean13", "0" + data)
    if kind_id == "ean8":
        return _bits("101" + _ean_half(data[:4], "LLLL") + "01010" + _ean_half(data[4:], "RRRR") + "101")
    if kind_id == "upce":
        sets = UPCE_SETS[int(data[7])]
        if data[0] == "1":
            sets = sets.translate(str.maketrans("GL", "LG"))
        return _bits("101" + _ean_half(data[1:7], sets) + "010101")
    if kind_id in ("itf", "itf14"):
        out = _bits("1010")
        for i in range(0, len(data), 2):
            for bar, space in zip(ITF_WIDE[int(data[i])], ITF_WIDE[int(data[i + 1])]):
                out += [1] * (3 if bar == "1" else 1) + [0] * (3 if space == "1" else 1)
        return out + _bits("11101")
    if kind_id == "code39":
        chars = [C39_STAR, *(C39_BITS[C39.index(c)] for c in data), C39_STAR]
        return [m for i, b in enumerate(chars) for m in ([0] if i else []) + _wide_narrow(b, 9)]
    if kind_id == "codabar":
        return [m for i, c in enumerate(data)
                for m in ([0] if i else []) + _wide_narrow(CODABAR_BITS[CODABAR.index(c)], 7)]
    raise ValueError(kind_id)


# ---- square codes, drawn by segno (QR) and ZXing -----------------------------------------------

def matrix(kind_id, data, level="M", columns=None):
    """Rows of 0/1 of a square code (any QR content, Data Matrix, PDF417, Aztec), without the white border."""
    try:
        if kind(kind_id).group == "qr":
            import segno
            # Plain UTF-8, said out loud: encoders fall back to Latin-1 for ñ and leave the scanner guessing.
            code = segno.make_qr(data, error=level, encoding=None if data.isascii() else "utf-8")
            return [[int(v) for v in row] for row in code.matrix]
        import zxingcpp
        formats = {"datamatrix": "DataMatrix", "pdf417": "PDF417", "aztec": "Aztec"}
        code = zxingcpp.create_barcode(data, getattr(zxingcpp.BarcodeFormat, formats[kind_id]),
                                       **({"columns": columns} if columns else {}))
        m = memoryview(code.to_image(scale=1, add_quiet_zones=False))
    except (ValueError, RuntimeError):       # more than the largest symbol holds
        raise CodeError("long") from None
    h, w = m.shape
    raw = m.tobytes()
    return [[0 if raw[y * w + x] else 1 for x in range(w)] for y in range(h)]


# ---- on paper ----------------------------------------------------------------------------------

@dataclass
class Code:
    image: Image.Image
    dots: int             # width of the narrowest bar or square in dots
    turned: bool          # along the paper
    square: bool

    def note(self, dpi=203):
        """A warning when the code is so fine it may not scan, or ""."""
        if self.dots >= 3:
            return ""
        from .protocol import dots_per_mm
        return text("thin_square" if self.square else "thin", f"{self.dots / dots_per_mm(dpi):.2f}")


# White border on each side, in modules (GS1: 11 for EAN-13; ISO 18004: 4 for QR).
QUIET = {"ean13": 11, "isbn": 11, "datamatrix": 2, "pdf417": 2, "aztec": 1}


def quiet(kind_id):
    return QUIET.get(kind_id, 4 if kind(kind_id).square else 10)


def square_dots(kind_id, across, width, size):
    """Dots per square for a code [across] squares wide: small is half a millimetre, large fills the paper."""
    fit = width // (across + 2 * quiet(kind_id))
    if size == "small":
        want = 2 if kind_id == "pdf417" else 4
    elif size == "medium":
        want = max(3, width * 65 // 100 // across)
    else:
        want = fit
    return min(want, fit)


def bar_layout(kind_id, count, width, size, turn=False):
    """(dots per module, along the paper?) for [count] modules. Turned when asked, or when the bars would be
    thinner than 2 dots across."""
    total = count + 2 * quiet(kind_id)
    fit = width // total
    if not turn and fit >= 2:
        return min({"small": 2, "medium": 3}.get(size, fit), fit), False
    dots = {"small": 2, "medium": 3}.get(size, 4 if turn else 3)
    while dots > 2 and total * dots > MAX_LINES:
        dots -= 1
    if total * dots > MAX_LINES:
        raise CodeError("long")
    return dots, True


def caption_image(s, width, size=24):
    """Centred text, wrapped at spaces, and anywhere inside a word wider than the paper."""
    lines, room = [], width - 8
    for para in s.splitlines():
        cur = ""
        for word in para.split(" "):
            trial = f"{cur} {word}" if cur else word
            if imaging.text_length(trial, size) <= room:
                cur = trial
                continue
            if cur:
                lines.append(cur)
            while imaging.text_length(word, size) > room:
                cut = next(i for i in range(len(word) - 1, 0, -1) if i == 1 or imaging.text_length(word[:i], size) <= room)
                lines.append(word[:cut])
                word = word[cut:]
            cur = word
        lines.append(cur)
    line_h = int(size * 1.25)
    img = Image.new("L", (width, line_h * len(lines) + 8), 255)
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        imaging.draw_text(d, (max(0, (width - imaging.text_length(line, size)) / 2), 4 + i * line_h), line, size)
    return img


def _stack(images, width):
    out = Image.new("L", (width, sum(i.height for i in images)), 255)
    y = 0
    for i in images:
        out.paste(i, ((width - i.width) // 2, y))
        y += i.height
    return out


def _bars_image(mods, dots, border, height):
    img = Image.new("L", ((len(mods) + 2 * border) * dots, height), 255)
    d = ImageDraw.Draw(img)
    for i, m in enumerate(mods):
        if m:
            x = (border + i) * dots
            d.rectangle((x, 0, x + dots - 1, height - 1), fill=0)
    return img


BAR_HEIGHT = 96                          # 12 mm


def make(kind_id, values, width, size=None, level="M", caption="", turn=False, with_details=False):
    """A Code ready to print. [size]: small, medium, large (default: medium for square codes, large for bars)."""
    k = kind(kind_id)
    size = size or ("medium" if k.square else "large")
    data = payload(kind_id, values)
    below = "\n".join(x for x in (details(kind_id, values) if with_details else "", caption.strip()) if x)
    if k.square:
        rows = matrix(kind_id, data, "M" if kind_id == "sepa" else level)      # the EPC guideline asks for M
        if kind_id == "pdf417" and width // (len(rows[0]) + 4) < 2:
            rows = matrix(kind_id, data, columns=max(1, (width // 2 - 73) // 17))
        across = len(rows[0])
        dots = square_dots(kind_id, across, width, size)
        if dots < 2:
            raise CodeError("long")
        img = Image.new("L", (across, len(rows)))
        img.putdata([0 if m else 255 for row in rows for m in row])
        img = img.resize((across * dots, len(rows) * dots), Image.NEAREST)
        border = Image.new("L", (width, max(8, quiet(kind_id) * dots)), 255)
        return Code(_stack([border, img, border, *([caption_image(below, width)] if below else [])], width),
                    dots, False, True)
    mods = bars(kind_id, data)
    dots, turned = bar_layout(kind_id, len(mods), width, size, turn)
    label = readable(kind_id, data if kind_id != "gs1" else values["data"].strip())
    if turned:
        length = (len(mods) + 2 * quiet(kind_id)) * dots
        strip = _stack([_bars_image(mods, dots, quiet(kind_id), min(160, width * 3 // 5)),
                        caption_image("\n".join(x for x in (label, below) if x), length)], length)
        if strip.height > width:
            strip = strip.crop((0, 0, length, width))
        return Code(_stack([strip.rotate(-90, expand=True)], width), dots, True, False)
    top = Image.new("L", (width, 8), 255)
    img = _bars_image(mods, dots, quiet(kind_id), BAR_HEIGHT)
    return Code(_stack([top, img, *(caption_image(t, width) for t in (label, below) if t)], width), dots, False, False)
