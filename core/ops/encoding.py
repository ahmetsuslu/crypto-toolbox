"""Kodlama/çözme araçları: Base ailesi, URL, HTML, Morse, Bacon, A1Z26, ...

Çoğu araç çift yönlüdür; "Yön" parametresi Encode/Decode seçimi sunar.
"""
from __future__ import annotations

import base64
import binascii
import codecs
import html
import quopri
import urllib.parse

from ..operation import Operation, Param

DIR = Param("direction", "Yön", "choice", default="Decode", choices=["Encode", "Decode"])


# --------------------------------------------------------------------------- #
# Base aileleri
# --------------------------------------------------------------------------- #
class Base64Op(Operation):
    name = "Base64"
    category = "Kodlama"
    description = "Standart veya URL-güvenli Base64."

    def params(self):
        return [DIR, Param("urlsafe", "URL-güvenli alfabe", "bool", default=False)]

    def run(self, data, p):
        alt = b"-_" if p["urlsafe"] else b"+/"
        if p["direction"] == "Encode":
            return base64.b64encode(data.encode("utf-8"), altchars=alt).decode("ascii")
        raw = data.strip()
        raw += "=" * ((4 - len(raw) % 4) % 4)
        return base64.b64decode(raw, altchars=alt).decode("utf-8", errors="replace")


class Base32Op(Operation):
    name = "Base32"
    category = "Kodlama"

    def params(self):
        return [DIR]

    def run(self, data, p):
        if p["direction"] == "Encode":
            return base64.b32encode(data.encode("utf-8")).decode("ascii")
        return base64.b32decode(data.strip(), casefold=True).decode("utf-8", errors="replace")


class Base16Op(Operation):
    name = "Base16 / Hex"
    category = "Kodlama"

    def params(self):
        return [DIR, Param("delim", "Ayraç (encode)", "text", default="")]

    def run(self, data, p):
        if p["direction"] == "Encode":
            h = data.encode("utf-8").hex()
            d = p["delim"]
            if d:
                h = d.join(h[i:i + 2] for i in range(0, len(h), 2))
            return h
        cleaned = "".join(ch for ch in data if ch in "0123456789abcdefABCDEF")
        return binascii.unhexlify(cleaned).decode("utf-8", errors="replace")


class Ascii85Op(Operation):
    name = "ASCII85 / Base85"
    category = "Kodlama"

    def params(self):
        return [DIR, Param("variant", "Tür", "choice", default="ASCII85",
                           choices=["ASCII85", "Base85 (b85)", "Z85"])]

    def run(self, data, p):
        enc = p["direction"] == "Encode"
        v = p["variant"]
        if v == "Base85 (b85)":
            fn = (base64.b85encode, base64.b85decode)
        elif v == "Z85":
            fn = (base64.z85encode, base64.z85decode) if hasattr(base64, "z85encode") else (base64.a85encode, base64.a85decode)
        else:
            fn = (base64.a85encode, base64.a85decode)
        if enc:
            return fn[0](data.encode("utf-8")).decode("ascii")
        return fn[1](data.strip().encode("ascii")).decode("utf-8", errors="replace")


_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _b58encode(b: bytes) -> str:
    n = int.from_bytes(b, "big")
    out = ""
    while n > 0:
        n, r = divmod(n, 58)
        out = _B58[r] + out
    pad = len(b) - len(b.lstrip(b"\x00"))
    return _B58[0] * pad + out


def _b58decode(s: str) -> bytes:
    n = 0
    for ch in s.strip():
        n = n * 58 + _B58.index(ch)
    body = n.to_bytes((n.bit_length() + 7) // 8, "big")
    pad = len(s.strip()) - len(s.strip().lstrip(_B58[0]))
    return b"\x00" * pad + body


class Base58Op(Operation):
    name = "Base58 (Bitcoin)"
    category = "Kodlama"

    def params(self):
        return [DIR]

    def run(self, data, p):
        if p["direction"] == "Encode":
            return _b58encode(data.encode("utf-8"))
        return _b58decode(data).decode("utf-8", errors="replace")


_B45 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"


class Base45Op(Operation):
    name = "Base45"
    category = "Kodlama"

    def params(self):
        return [DIR]

    def run(self, data, p):
        if p["direction"] == "Encode":
            b = data.encode("utf-8")
            out = ""
            for i in range(0, len(b), 2):
                if i + 1 < len(b):
                    x = b[i] * 256 + b[i + 1]
                    c, x = divmod(x, 45 * 45)
                    e, d = divmod(x, 45)
                    out += _B45[d] + _B45[e] + _B45[c]
                else:
                    x = b[i]
                    e, d = divmod(x, 45)
                    out += _B45[d] + _B45[e]
            return out
        s = data.strip()
        out = bytearray()
        for i in range(0, len(s), 3):
            chunk = s[i:i + 3]
            if len(chunk) == 3:
                n = _B45.index(chunk[0]) + _B45.index(chunk[1]) * 45 + _B45.index(chunk[2]) * 45 * 45
                out += n.to_bytes(2, "big")
            elif len(chunk) == 2:
                n = _B45.index(chunk[0]) + _B45.index(chunk[1]) * 45
                out.append(n)
        return out.decode("utf-8", errors="replace")


# --------------------------------------------------------------------------- #
# Sayı tabanları
# --------------------------------------------------------------------------- #
class BinaryOp(Operation):
    name = "İkili (Binary)"
    category = "Kodlama"

    def params(self):
        return [DIR, Param("delim", "Ayraç", "text", default=" ")]

    def run(self, data, p):
        if p["direction"] == "Encode":
            return p["delim"].join(format(b, "08b") for b in data.encode("utf-8"))
        bits = "".join(ch for ch in data if ch in "01")
        bs = bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits) - len(bits) % 8, 8))
        return bs.decode("utf-8", errors="replace")


class OctalOp(Operation):
    name = "Sekizli (Octal)"
    category = "Kodlama"

    def params(self):
        return [DIR, Param("delim", "Ayraç", "text", default=" ")]

    def run(self, data, p):
        if p["direction"] == "Encode":
            return p["delim"].join(format(b, "03o") for b in data.encode("utf-8"))
        parts = data.replace(",", " ").split()
        return bytes(int(x, 8) for x in parts).decode("utf-8", errors="replace")


class DecimalOp(Operation):
    name = "Ondalık (char kodları)"
    category = "Kodlama"

    def params(self):
        return [DIR, Param("delim", "Ayraç", "text", default=" ")]

    def run(self, data, p):
        if p["direction"] == "Encode":
            return p["delim"].join(str(b) for b in data.encode("utf-8"))
        parts = data.replace(",", " ").split()
        return bytes(int(x) for x in parts).decode("utf-8", errors="replace")


# --------------------------------------------------------------------------- #
# Web kodlamaları
# --------------------------------------------------------------------------- #
class URLOp(Operation):
    name = "URL kodlama"
    category = "Kodlama"

    def params(self):
        return [DIR, Param("plus", "Boşluk = +", "bool", default=False)]

    def run(self, data, p):
        if p["direction"] == "Encode":
            fn = urllib.parse.quote_plus if p["plus"] else urllib.parse.quote
            return fn(data)
        fn = urllib.parse.unquote_plus if p["plus"] else urllib.parse.unquote
        return fn(data)


class HTMLEntityOp(Operation):
    name = "HTML varlıkları"
    category = "Kodlama"

    def params(self):
        return [DIR]

    def run(self, data, p):
        if p["direction"] == "Encode":
            return html.escape(data)
        return html.unescape(data)


class QuotedPrintableOp(Operation):
    name = "Quoted-Printable"
    category = "Kodlama"

    def params(self):
        return [DIR]

    def run(self, data, p):
        if p["direction"] == "Encode":
            return quopri.encodestring(data.encode("utf-8")).decode("ascii")
        return quopri.decodestring(data.encode("ascii")).decode("utf-8", errors="replace")


# --------------------------------------------------------------------------- #
# Klasik kodlama şemaları
# --------------------------------------------------------------------------- #
class ROT13Op(Operation):
    name = "ROT13"
    category = "Kodlama"
    description = "Kendi tersine eşit (encode = decode)."

    def run(self, data, p):
        return codecs.encode(data, "rot_13")


class ROT47Op(Operation):
    name = "ROT47"
    category = "Kodlama"

    def run(self, data, p):
        out = []
        for ch in data:
            o = ord(ch)
            if 33 <= o <= 126:
                out.append(chr(33 + (o - 33 + 47) % 94))
            else:
                out.append(ch)
        return "".join(out)


_MORSE = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.",
    "G": "--.", "H": "....", "I": "..", "J": ".---", "K": "-.-", "L": ".-..",
    "M": "--", "N": "-.", "O": "---", "P": ".--.", "Q": "--.-", "R": ".-.",
    "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-",
    "Y": "-.--", "Z": "--..", "0": "-----", "1": ".----", "2": "..---",
    "3": "...--", "4": "....-", "5": ".....", "6": "-....", "7": "--...",
    "8": "---..", "9": "----.", ".": ".-.-.-", ",": "--..--", "?": "..--..",
    "'": ".----.", "!": "-.-.--", "/": "-..-.", "(": "-.--.", ")": "-.--.-",
    "&": ".-...", ":": "---...", ";": "-.-.-.", "=": "-...-", "+": ".-.-.",
    "-": "-....-", "_": "..--.-", '"': ".-..-.", "@": ".--.-.",
}
_MORSE_REV = {v: k for k, v in _MORSE.items()}


class MorseOp(Operation):
    name = "Mors kodu"
    category = "Kodlama"

    def params(self):
        return [DIR]

    def run(self, data, p):
        if p["direction"] == "Encode":
            return " ".join(_MORSE.get(ch.upper(), "") for ch in data if ch.strip())
        words = data.strip().split("   ") if "   " in data else [data.strip()]
        out = []
        for w in words:
            out.append("".join(_MORSE_REV.get(tok, "") for tok in w.split()))
        return " ".join(out)


_BACON = {}
_BACON_REV = {}
for _i, _c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
    _code = format(_i, "05b").replace("0", "A").replace("1", "B")
    _BACON[_c] = _code
    _BACON_REV[_code] = _c


class BaconOp(Operation):
    name = "Bacon şifresi"
    category = "Kodlama"

    def params(self):
        return [DIR]

    def run(self, data, p):
        if p["direction"] == "Encode":
            return " ".join(_BACON.get(ch.upper(), "") for ch in data if ch.isalpha())
        letters = "".join(ch for ch in data.upper() if ch in "AB")
        return "".join(_BACON_REV.get(letters[i:i + 5], "?") for i in range(0, len(letters), 5))


class A1Z26Op(Operation):
    name = "A1Z26"
    category = "Kodlama"

    def params(self):
        return [DIR, Param("delim", "Ayraç", "text", default=" ")]

    def run(self, data, p):
        if p["direction"] == "Encode":
            return p["delim"].join(str(ord(ch.upper()) - 64) for ch in data if ch.isalpha())
        parts = data.replace("-", " ").replace(",", " ").split()
        return "".join(chr(int(x) + 64) for x in parts if x.isdigit())


OPERATIONS = [
    Base64Op(), Base32Op(), Base16Op(), Ascii85Op(), Base58Op(), Base45Op(),
    BinaryOp(), OctalOp(), DecimalOp(),
    URLOp(), HTMLEntityOp(), QuotedPrintableOp(),
    ROT13Op(), ROT47Op(), MorseOp(), BaconOp(), A1Z26Op(),
]
