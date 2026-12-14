"""Kodlama/çözme araçları: Base ailesi, URL, HTML, Morse, Bacon, A1Z26, ...

Çoğu araç çift yönlüdür; "Yön" parametresi Encode/Decode seçimi sunar.
"""
from __future__ import annotations

import base64
import binascii
import codecs
import html
import quopri
import re
import urllib.parse

from ..rawbytes import decode_lossless, encode_lossless
from ..operation import Operation, Param
from ..util import (to_bytes, from_bytes, hex_to_bytes, b64_to_bytes,
                    BYTE_INPUT_FORMATS, BYTE_OUTPUT_FORMATS)

DIR = Param("direction", "Yön", "choice", default="Decode", choices=["Encode", "Decode"])
# Bayt üreten/tüketen araçlar: Encode'da girdinin, Decode'da sonucun bayt gösterimi.
# Varsayılan UTF-8 önceki davranıştır; metin olmayan veri için Hex/Base64/Latin-1 seçilir.
IN = Param("in_fmt", "Giriş formatı (encode)", "choice", default="UTF-8", choices=BYTE_INPUT_FORMATS,
           help="Encode yönünde girdinin bayt gösterimi (ör. hex baytlarını kodlamak için Hex).")
OUT = Param("out_fmt", "Çıkış formatı (decode)", "choice", default="UTF-8", choices=BYTE_OUTPUT_FORMATS,
            help="Decode yönünde çözülen baytların gösterimi. Metin olmayan veri (anahtar, özet, "
                 "adres yükü) UTF-8'de bozulur; Hex seçin.")


def _src(data, p):
    """Encode girdisini bayta çevirir ('in_fmt' yoksa UTF-8: eski kayıtlar ve analiz çağrıları)."""
    return to_bytes(data, p.get("in_fmt", "UTF-8"))


def _dst(b, p):
    """Decode sonucunu metne döker ('out_fmt' yoksa UTF-8)."""
    return from_bytes(bytes(b), p.get("out_fmt", "UTF-8"))


def _ascii(data, what):
    """ASCII tabanlı kodlamalar için girdiyi bayta çevirir; ASCII dışı karakteri adıyla bildirir."""
    try:
        return data.encode("ascii")
    except UnicodeEncodeError as e:
        raise ValueError(f"Geçersiz {what} karakteri {data[e.start]!r} (konum {e.start}): "
                         "yalnızca ASCII karakterler kabul edilir") from None


def _show(tok):
    """Hata iletisinde belirteci gösterir (çok uzunsa yalnız uzunluğunu)."""
    return repr(tok) if len(tok) <= 24 else f"({len(tok)} karakterlik belirteç)"


def _number_tokens(data, delim):
    """Sayı listesini belirteçlerine ayırır: harf/rakam olmayan her karakter ve Encode'da
    kullanılan 'Ayraç' ayırıcı sayılır (aracın kendi çıktısı aynı ayarla geri çözülsün)."""
    if delim and not any(ch.isdigit() for ch in delim):
        data = data.replace(delim, " ")
    return re.findall(r"[^\W_]+", data)


# --------------------------------------------------------------------------- #
# Base aileleri
# --------------------------------------------------------------------------- #
class Base64Op(Operation):
    name = "Base64"
    category = "Kodlama"
    description = "Standart veya URL-güvenli Base64. Çözmede iki alfabe de kabul edilir."

    def params(self):
        return [DIR, Param("urlsafe", "URL-güvenli alfabe", "bool", default=False), IN, OUT]

    def run(self, data, p):
        if p["direction"] == "Encode":
            alt = b"-_" if p["urlsafe"] else b"+/"
            return base64.b64encode(_src(data, p), altchars=alt).decode("ascii")
        # Çözmede iki alfabe de kabul edilir; boşluklar atılır, eksik dolgu tamamlanır
        return _dst(b64_to_bytes(data), p)


_B32_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz234567")


class Base32Op(Operation):
    name = "Base32"
    category = "Kodlama"

    def params(self):
        return [DIR, IN, OUT]

    def run(self, data, p):
        if p["direction"] == "Encode":
            return base64.b32encode(_src(data, p)).decode("ascii")
        # Boşluklu gruplanmış ve dolgusuz girdi (ör. TOTP sırları) da çözülür
        c = "".join(data.split()).rstrip("=")
        for ch in c:
            if ch not in _B32_CHARS:
                raise ValueError(f"Geçersiz Base32 karakteri {ch!r}: yalnızca A-Z ve 2-7 kabul edilir")
        try:
            b = base64.b32decode(c + "=" * (-len(c) % 8), casefold=True)
        except binascii.Error:
            raise ValueError(f"Base32 uzunluğu geçersiz ({len(c)} karakter): veri eksik ya da kesilmiş") from None
        return _dst(b, p)


class Base16Op(Operation):
    name = "Base16 / Hex"
    category = "Kodlama"
    description = ("Decode: '0x' / '\\x' önekleri ve harf/rakam olmayan karakterler (boşluk : , - . ; % | …) "
                   "ayraç sayılır; 'Ayraç' alanı çözmede de ayraç kabul edilir. Hex olmayan harf hata verir.")

    def params(self):
        return [DIR, Param("delim", "Ayraç", "text", default=""), IN, OUT]

    def run(self, data, p):
        d = p.get("delim", "")
        if p["direction"] == "Encode":
            h = _src(data, p).hex()
            if d:
                h = d.join(h[i:i + 2] for i in range(0, len(h), 2))
            return h
        # Encode'da kullanılan ayraç (hex hanesi içermiyorsa) çözmede de ayraç sayılır
        if d and not any(ch in "0123456789abcdefABCDEF" for ch in d):
            data = data.replace(d, " ")
        # Geniş ayraç kuralı yalnız bu araçtadır; 'Hex' giriş formatı (to_bytes) katıdır
        return _dst(hex_to_bytes(data, loose=True), p)


# Z85 (ZeroMQ) = b85 ile aynı hesap, farklı alfabe. Python sürümünden bağımsız olsun diye
# alfabe çevirisiyle uygulanır (base64.z85* yalnız 3.13+).
_B85_ALPHA = b"0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz!#$%&()*+-;<=>?@^_`{|}~"
_Z85_ALPHA = b"0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ.-:+=^!/*?&<>()[]{}@%$#"
_B85_TO_Z85 = bytes.maketrans(_B85_ALPHA, _Z85_ALPHA)
# b85'te geçerli ama Z85'te olmayan karakterler \x00'a eşlenir ki b85 hanesi sanılmasın
_Z85_TO_B85 = bytes.maketrans(_Z85_ALPHA + b";_`|~", _B85_ALPHA + b"\x00" * 5)


class Ascii85Op(Operation):
    name = "ASCII85 / Base85"
    category = "Kodlama"

    def params(self):
        return [DIR, Param("variant", "Tür", "choice", default="ASCII85",
                           choices=["ASCII85", "Base85 (b85)", "Z85"]), IN, OUT]

    def run(self, data, p):
        v = p["variant"]
        if p["direction"] == "Encode":
            b = _src(data, p)
            if v == "Base85 (b85)":
                out = base64.b85encode(b)
            elif v == "Z85":
                out = base64.b85encode(b).translate(_B85_TO_Z85)
            else:
                out = base64.a85encode(b)
            return out.decode("ascii")
        s = _ascii(data.strip(), v)
        try:
            if v == "Base85 (b85)":
                b = base64.b85decode(s)
            elif v == "Z85":
                b = base64.b85decode(s.translate(_Z85_TO_B85))
            else:
                # Adobe sarmalayıcısı (<~ ... ~>) varsa soyulur
                if s.startswith(b"<~") and not s.endswith(b"~>"):
                    s = s[2:]
                b = base64.a85decode(s, adobe=s.endswith(b"~>"))
        except ValueError as e:
            detail = str(e).replace("base85", "Z85") if v == "Z85" else str(e)
            raise ValueError(f"Geçersiz {v} girdisi: {detail}") from None
        return _dst(b, p)


_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_B58_INDEX = {ch: i for i, ch in enumerate(_B58)}
_B58_LEAF = 64  # bu uzunluğun altındaki parçalar doğrudan (hane hane) çevrilir


# Büyük girdide hane hane bölme/çarpma karesel sürede çalışıp arayüzü dondurur; sayı ikiye
# bölünerek (böl-ve-yönet) çevrilir. Sonuç hane hane çevirmeyle birebir aynıdır.
def _int_to_b58(n: int, width: int) -> str:
    """n'yi tam `width` haneli (baştan '1' dolgulu) Base58 metnine çevirir."""
    if width <= _B58_LEAF:
        out = []
        for _ in range(width):
            n, r = divmod(n, 58)
            out.append(_B58[r])
        return "".join(reversed(out))
    half = width // 2
    hi, lo = divmod(n, 58 ** half)
    return _int_to_b58(hi, width - half) + _int_to_b58(lo, half)


def _b58_to_int(digits) -> int:
    if len(digits) <= _B58_LEAF:
        n = 0
        for d in digits:
            n = n * 58 + d
        return n
    half = len(digits) // 2
    return _b58_to_int(digits[:-half]) * 58 ** half + _b58_to_int(digits[-half:])


def _b58encode(b: bytes) -> str:
    n = int.from_bytes(b, "big")
    # hane sayısı için üst sınır: bit / log2(58) (log2(58) ≈ 5.858 > 5.857)
    out = _int_to_b58(n, n.bit_length() * 1000 // 5857 + 1).lstrip(_B58[0])
    pad = len(b) - len(b.lstrip(b"\x00"))
    return _B58[0] * pad + out


def _b58decode(s: str) -> bytes:
    s = "".join(s.split())
    digits = []
    for i, ch in enumerate(s):
        d = _B58_INDEX.get(ch)
        if d is None:
            raise ValueError(f"Geçersiz Base58 karakteri {ch!r} (konum {i}): "
                             "0, O, I, l ve noktalama Base58 alfabesinde yoktur")
        digits.append(d)
    n = _b58_to_int(digits)
    body = n.to_bytes((n.bit_length() + 7) // 8, "big")
    pad = len(s) - len(s.lstrip(_B58[0]))
    return b"\x00" * pad + body


class Base58Op(Operation):
    name = "Base58 (Bitcoin)"
    category = "Kodlama"

    def params(self):
        return [DIR, IN, OUT]

    def run(self, data, p):
        if p["direction"] == "Encode":
            return _b58encode(_src(data, p))
        return _dst(_b58decode(data), p)


_B45 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"


class Base45Op(Operation):
    name = "Base45"
    category = "Kodlama"

    def params(self):
        return [DIR, IN, OUT]

    def run(self, data, p):
        if p["direction"] == "Encode":
            b = _src(data, p)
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
        # Boşluk alfabenin 36. sembolüdür ve kod boşlukla BAŞLAYABİLİR: baştaki boşluk
        # kırpılmaz. Yalnız satır sonları/sekmeler ve (hiç oluşamayan) sondaki boşluklar atılır.
        s = "".join(ch for ch in data if ch not in "\r\n\t").rstrip(" ")
        for i, ch in enumerate(s):
            if ch not in _B45:
                raise ValueError(f"Geçersiz Base45 karakteri {ch!r} (konum {i}): alfabe 0-9, A-Z (büyük harf), "
                                 "boşluk ve $%*+-./: karakterleridir")
        if len(s) % 3 == 1:
            raise ValueError(f"Base45 uzunluğu geçersiz ({len(s)} karakter): sonda tek karakter artıyor"
                             + (" (baştaki boşluk Base45'te anlamlı bir semboldür)" if s.startswith(" ") else ""))
        out = bytearray()
        for i in range(0, len(s), 3):
            chunk = s[i:i + 3]
            if len(chunk) == 3:
                n = _B45.index(chunk[0]) + _B45.index(chunk[1]) * 45 + _B45.index(chunk[2]) * 45 * 45
                if n > 0xFFFF:
                    raise ValueError(f"Geçersiz Base45 üçlüsü {chunk!r} (konum {i}): değer 65535'i aşıyor")
                out += n.to_bytes(2, "big")
            else:
                n = _B45.index(chunk[0]) + _B45.index(chunk[1]) * 45
                if n > 0xFF:
                    raise ValueError(f"Geçersiz Base45 ikilisi {chunk!r} (konum {i}): değer 255'i aşıyor")
                out.append(n)
        return _dst(out, p)


# --------------------------------------------------------------------------- #
# Sayı tabanları
# --------------------------------------------------------------------------- #
# '0b1000001' biçimindeki önekli belirteç (önekten sonraki bitler 1. grupta)
_BIN_PREFIXED = re.compile(r"(?<![01])0[bB]([01]*)")


class BinaryOp(Operation):
    name = "İkili (Binary)"
    category = "Kodlama"
    description = ("Decode: '0b' öneki ve harf/rakam olmayan karakterler (boşluk , : - _ . ; | …) ayraç "
                   "sayılır; bitler 8'erli gruplanır, sonda 8'e tamamlanmayan bitler atılır.")

    def params(self):
        return [DIR, Param("delim", "Ayraç", "text", default=" "), IN, OUT]

    def run(self, data, p):
        d = p.get("delim", " ")
        if p["direction"] == "Encode":
            return d.join(format(b, "08b") for b in _src(data, p))
        # Önekli belirteç tek başına bir sayıdır: '0b1000001' → '01000001'
        s = _BIN_PREFIXED.sub(lambda m: m.group(1).zfill(-(-len(m.group(1)) // 8) * 8), data)
        if d and not any(ch in "01" for ch in d):
            s = s.replace(d, " ")
        bits = []
        for ch in s:
            if ch in "01":
                bits.append(ch)
            elif ch.isalnum():
                raise ValueError(f"Geçersiz ikili karakter {ch!r}: yalnızca 0 / 1, '0b' öneki "
                                 "ve harf/rakam olmayan ayraçlar (boşluk : , - _ . …) kabul edilir")
        if not bits and data.strip():
            raise ValueError("Girdide ikili hane yok: 0 ve 1'lerden oluşan baytlar bekleniyor")
        bits = "".join(bits)
        bs = bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits) - len(bits) % 8, 8))
        return _dst(bs, p)


_OCT_PREFIX = re.compile(r"(?<![0-7])0[oO]")


class OctalOp(Operation):
    name = "Sekizli (Octal)"
    category = "Kodlama"

    def params(self):
        return [DIR, Param("delim", "Ayraç", "text", default=" "), IN, OUT]

    def run(self, data, p):
        d = p.get("delim", " ")
        if p["direction"] == "Encode":
            return d.join(format(b, "03o") for b in _src(data, p))
        out = bytearray()
        toks = _number_tokens(_OCT_PREFIX.sub("", data), d)
        if not toks and data.strip():
            raise ValueError("Girdide sekizli sayı yok: 0-7 hanelerinden oluşan değerler bekleniyor")
        for tok in toks:
            # Ayraçsız çıktı bayt başına 3 hanedir → üçerli grupla. 'Ayraç' boş değilken, baştaki
            # sıfırları atılınca tek bayta sığan belirteç ('000141') tek sayıdır.
            triple = len(tok) > 3 and len(tok) % 3 == 0 and (d == "" or len(tok.lstrip("0")) > 3)
            groups = [tok[i:i + 3] for i in range(0, len(tok), 3)] if triple else [tok]
            for g in groups:
                if any(ch not in "01234567" for ch in g):
                    raise ValueError(f"Geçersiz sekizli değer {_show(g)}: yalnızca 0-7 haneleri kabul edilir")
                if len(g.lstrip("0")) > 3 or int(g, 8) > 255:
                    raise ValueError(f"Sekizli değer 0–377 aralığında olmalı: {_show(g)} "
                                     "(ayraçsız girdide her bayt 3 hane olmalı)")
                out.append(int(g, 8))
        return _dst(out, p)


class DecimalOp(Operation):
    name = "Ondalık (char kodları)"
    category = "Kodlama"

    def params(self):
        return [DIR, Param("delim", "Ayraç", "text", default=" "), IN, OUT]

    def run(self, data, p):
        d = p.get("delim", " ")
        if p["direction"] == "Encode":
            return d.join(str(b) for b in _src(data, p))
        out = bytearray()
        toks = _number_tokens(data, d)
        if not toks and data.strip():
            raise ValueError("Girdide ondalık sayı yok: 0–255 aralığında değerler bekleniyor")
        for tok in toks:
            if any(ch not in "0123456789" for ch in tok):
                raise ValueError(f"Geçersiz ondalık değer {_show(tok)}: yalnızca 0-9 haneleri kabul edilir")
            v = tok.lstrip("0")
            if len(v) > 3 or int(v or "0") > 255:
                raise ValueError(f"Ondalık değer 0–255 aralığında olmalı: {_show(tok)} "
                                 "(ayraçsız girdi belirsizdir; sayıları boşluk ya da virgülle ayırın)")
            out.append(int(v or "0"))
        return _dst(out, p)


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
            return fn(encode_lossless(data))           # ham baytlar özgün değerleriyle (%CE…)
        if p["plus"]:
            data = data.replace("+", " ")
        return decode_lossless(urllib.parse.unquote_to_bytes(data))   # UTF-8 olmayan baytlar kayıpsız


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
        return [DIR, IN, OUT]

    def run(self, data, p):
        if p["direction"] == "Encode":
            return quopri.encodestring(_src(data, p)).decode("ascii")
        # Kısmen kodlanmış (ham 8-bit karakter içeren) metin de çözülür
        return _dst(quopri.decodestring(encode_lossless(data)), p)


class DecompressOp(Operation):
    name = "Sıkıştırma aç"
    category = "Kodlama"
    description = ("gzip / zlib / bz2 / ham deflate ile sıkıştırılmış baytları açar. Girdi çoğu "
                   "zaman Base64 ya da Hex metindir (sıkıştırılmış veri ikilidir); 'Otomatik' "
                   "dört biçimi sırayla dener.")
    MODES = ["Otomatik", "gzip", "zlib", "bz2", "xz", "deflate (ham)"]

    def params(self):
        return [Param("in_fmt", "Giriş formatı", "choice", default="Base64", choices=BYTE_INPUT_FORMATS,
                      help="Sıkıştırılmış baytların metin gösterimi (çoğunlukla Base64 ya da Hex)."),
                Param("mode", "Biçim", "choice", default="Otomatik", choices=self.MODES),
                OUT]

    @staticmethod
    def _open(raw, mode):
        import bz2
        import gzip
        import lzma
        import zlib
        funcs = {"gzip": gzip.decompress, "zlib": zlib.decompress, "bz2": bz2.decompress,
                 "xz": lzma.decompress, "deflate (ham)": lambda b: zlib.decompress(b, -15)}
        if mode != "Otomatik":
            return funcs[mode](raw)
        last = None
        for name in ("gzip", "zlib", "bz2", "xz", "deflate (ham)"):
            try:
                return funcs[name](raw)
            except Exception as ex:      # sıradaki biçim denenir
                last = ex
        raise ValueError(f"Sıkıştırılmış veri tanınmadı (gzip/zlib/bz2/deflate): {last}")

    def run(self, data, p):
        raw = to_bytes(data, p.get("in_fmt", "Base64"))
        return _dst(self._open(raw, p.get("mode", "Otomatik")), p)


_B36 = "0123456789abcdefghijklmnopqrstuvwxyz"
_B62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def _int_encode(b: bytes, alphabet: str) -> str:
    """Baytları büyük-sonlu tamsayı olarak alfabeye yazar; baştaki sıfır baytlar baştaki
    sıfır simgeleri olarak korunur (Base58 ile aynı kural)."""
    base = len(alphabet)
    n = int.from_bytes(b, "big")
    out = []
    while n:
        n, r = divmod(n, base)
        out.append(alphabet[r])
    pad = len(b) - len(b.lstrip(b"\x00"))
    return alphabet[0] * pad + "".join(reversed(out))


def _int_decode(s: str, alphabet: str, what: str) -> bytes:
    index = {c: i for i, c in enumerate(alphabet)}
    base = len(alphabet)
    s = "".join(s.split())
    n = 0
    for i, ch in enumerate(s):
        d = index.get(ch)
        if d is None:
            raise ValueError(f"Geçersiz {what} karakteri {ch!r} (konum {i})")
        n = n * base + d
    body = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    pad = len(s) - len(s.lstrip(alphabet[0]))
    return b"\x00" * pad + body


class Base36Op(Operation):
    name = "Base36"
    category = "Kodlama"
    description = "0–9 ve a–z (36 simge) ile tamsayı tabanlı kodlama. Çözmede büyük/küçük harf fark etmez."

    def params(self):
        return [DIR, IN, OUT]

    def run(self, data, p):
        if p["direction"] == "Encode":
            return _int_encode(_src(data, p), _B36)
        return _dst(_int_decode(data.lower(), _B36, "Base36"), p)


class Base62Op(Operation):
    name = "Base62"
    category = "Kodlama"
    description = "0–9, A–Z, a–z (62 simge) ile tamsayı tabanlı kodlama (büyük/küçük harf ayrı)."

    def params(self):
        return [DIR, IN, OUT]

    def run(self, data, p):
        if p["direction"] == "Encode":
            return _int_encode(_src(data, p), _B62)
        return _dst(_int_decode(data, _B62, "Base62"), p)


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
# Tipografik nokta/çizgi biçimleri (çözmede '.' ve '-' sayılır)
_MORSE_FIX = str.maketrans({"·": ".", "•": ".", "∙": ".", "–": "-", "—": "-", "−": "-", "_": "-"})


class MorseOp(Operation):
    name = "Mors kodu"
    category = "Kodlama"

    def params(self):
        return [DIR]

    def run(self, data, p):
        # Harfler tek boşlukla, kelimeler ' / ' ile ayrılır; tabloda olmayan sembol '?' olur
        if p["direction"] == "Encode":
            return " / ".join(" ".join(_MORSE.get(ch.upper(), "?") for ch in w) for w in data.split())
        out = []
        known = 0  # tabloda bulunan belirteç sayısı ('..--..' gerçek '?' harfidir, bilinmeyen değil)
        # Kelime ayracı: '/', '|', satır sonu ya da üç+ boşluk
        for w in re.split(r"\s*[/|\n]\s*|\s{3,}", data.translate(_MORSE_FIX).strip()):
            toks = w.split()
            known += sum(tok in _MORSE_REV for tok in toks)
            if toks:
                out.append("".join(_MORSE_REV.get(tok, "?") for tok in toks))
        if out and not known:
            raise ValueError("Girdide geçerli Mors kodu yok: harfler boşlukla ayrılmış . ve - dizileri olmalı")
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
        return [DIR,
                Param("a_sym", "A sembolü", "text", default="A",
                      help="Tablodaki 'A' yerine kullanılan tek karakter (büyük/küçük harf duyarsız)."),
                Param("b_sym", "B sembolü", "text", default="B",
                      help="Tablodaki 'B' yerine kullanılan tek karakter (büyük/küçük harf duyarsız).")]

    @staticmethod
    def _symbols(p):
        a, b = p.get("a_sym", "A"), p.get("b_sym", "B")
        a = "" if a is None else str(a)
        b = "" if b is None else str(b)
        if len(a) != 1 or len(b) != 1:
            raise ValueError("Bacon: A ve B sembolü tek karakter olmalı "
                             f"(verilen: {a!r}, {b!r})")
        if a.upper() == b.upper():
            raise ValueError(f"Bacon: A ve B sembolü farklı olmalı (ikisi de {a!r})")
        return a, b

    def run(self, data, p):
        a, b = self._symbols(p)
        if p["direction"] == "Encode":
            tr = {"A": a, "B": b}
            return " ".join("".join(tr[s] for s in _BACON.get(ch.upper(), ""))
                            for ch in data if ch.isalpha())
        au, bu = a.upper(), b.upper()
        letters = "".join("A" if u == au else "B" for u in (ch.upper() for ch in data)
                          if u == au or u == bu)
        return "".join(_BACON_REV.get(letters[i:i + 5], "?") for i in range(0, len(letters), 5))


class A1Z26Op(Operation):
    name = "A1Z26"
    category = "Kodlama"

    def params(self):
        return [DIR, Param("delim", "Ayraç", "text", default=" ")]

    def run(self, data, p):
        if p["direction"] == "Encode":
            # Yalnız A-Z kodlanır ('ß'.upper() == 'SS' gibi çok karakterli dönüşümler ve
            # ASCII dışı harfler şemanın dışındadır, atlanır)
            ups = (ch.upper() for ch in data)
            return p.get("delim", " ").join(str(ord(c) - 64) for c in ups if len(c) == 1 and "A" <= c <= "Z")
        # Encode'daki 'Ayraç' ne olursa olsun geri çözülür; sayı olmayan belirteçler atlanır
        parts = [t for t in _number_tokens(data, p.get("delim", " ")) if t.isascii() and t.isdigit()]
        if len(parts) == 1 and len(parts[0].lstrip("0")) > 2:
            raise ValueError("A1Z26 ayraçsız çözülemez (belirsiz): sayıları boşluk, '-' ya da ',' gibi "
                             "bir ayraçla ayırın")
        # 1..26 dışındaki değer harf değildir → '?'
        vals = (x.lstrip("0") for x in parts)
        out = "".join(chr(int(v) + 64) if v and len(v) <= 2 and int(v) <= 26 else "?" for v in vals)
        if out and not out.strip("?"):
            raise ValueError("Girdide 1–26 aralığında sayı yok (A1Z26: A=1 … Z=26)")
        return out


OPERATIONS = [
    Base64Op(), Base32Op(), Base16Op(), Ascii85Op(), Base58Op(), Base45Op(),
    BinaryOp(), OctalOp(), DecimalOp(),
    URLOp(), HTMLEntityOp(), QuotedPrintableOp(), DecompressOp(), Base36Op(), Base62Op(),
    ROT13Op(), ROT47Op(), MorseOp(), BaconOp(), A1Z26Op(),
]
