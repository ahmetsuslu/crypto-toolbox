"""Girdi/çıktı bayt dönüşümleri ve ortak yardımcılar.

GUI'deki çalışma tamponu her zaman bir `str`'dir. Bayt tabanlı araçlar
(AES, hash'ler, XOR vb.) girdiyi bir "giriş formatı" parametresiyle
bayta çevirir ve sonucu bir "çıkış formatı" parametresiyle metne döker.
"""
from __future__ import annotations

import base64
import re

from .rawbytes import decode_lossless, encode_lossless

# GUI'de açılır listelerde kullanılacak standart format adları
BYTE_INPUT_FORMATS = ["UTF-8", "Latin-1", "Hex", "Base64", "Ondalık (boşluklu)"]
BYTE_OUTPUT_FORMATS = ["UTF-8", "Latin-1", "Hex", "Base64", "Ondalık (boşluklu)"]

_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")
# '0x41' ya da ters bölü + x + '41' biçimindeki önekli belirteç (haneler 1. grupta)
_HEX_PREFIXED = re.compile(r"(?:(?<![0-9A-Fa-f])0[xX]|\\[xX])([0-9A-Fa-f]*)")
_B64_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/")


def hex_to_bytes(data: str, loose: bool = False) -> bytes:
    """Hex metnini bayta çevirir.

    Katı kip (varsayılan; to_bytes(…, "Hex") bunu kullanır): '0x' / '\\x' önekleri dışında
    yalnız boşluk karakterleri ile : , - ayraç sayılır; başka her karakter hata verir.
    Modern araçların 'Oto' giriş algılaması ("girdi tümüyle geçerli Hex mi?") bu katılığa
    dayanır: '=', '+', '/' ayraç sayılırsa Base64 şifreli metin Hex sanılır.
    loose=True (yalnız açıkça "hex çöz" anlamı taşıyan araç yolu: 'Base16 / Hex' Decode):
    harf/rakam olmayan her karakter (. ; % | _ tırnak, parantez …) ayraç sayılır.
    İki kipte de hex olmayan harf/rakam, hanesiz girdi ve tek sayıda hane sessizce atılmaz;
    açıklayıcı bir hata verilir.
    """
    # Önekli belirteç tek başına bir sayıdır: '0x4' → '04'
    s = _HEX_PREFIXED.sub(lambda m: "0" * (len(m.group(1)) % 2) + m.group(1), data)
    digits = []
    for ch in s:
        if ch in _HEX_DIGITS:
            digits.append(ch)
            continue
        separator = not ch.isalnum() if loose else (ch.isspace() or ch in ":,-")
        if not separator:
            raise ValueError(f"Geçersiz hex karakteri {ch!r}: yalnızca 0-9 / a-f haneleri, '0x' öneki ve "
                             + ("harf/rakam olmayan ayraçlar (boşluk : , - . …)" if loose
                                else "boşluk : , - ayraçları") + " kabul edilir")
    if not digits and data.strip():
        raise ValueError("Girdide hex hanesi yok: 0-9 / a-f hanelerinden oluşan baytlar bekleniyor")
    if len(digits) % 2:
        raise ValueError(f"Hex hane sayısı tek ({len(digits)}): her bayt iki hane olmalı")
    return bytes.fromhex("".join(digits))


def b64_to_bytes(data: str) -> bytes:
    """Base64 metnini bayta çevirir (standart ve URL-güvenli alfabe birlikte kabul edilir).

    Eksik '=' dolgusu, boşluk ve satır sonları atıldıktan SONRA tamamlanır. Alfabe dışı
    karakter sessizce atılmaz, hata verir. '=' ile biten art arda bloklar birleştirilir.
    """
    s = "".join(data.split()).replace("-", "+").replace("_", "/")
    out = b""
    for block in s.split("="):
        if not block:
            continue
        for ch in block:
            if ch not in _B64_CHARS:
                raise ValueError(f"Geçersiz Base64 karakteri {ch!r}: yalnızca A-Z, a-z, 0-9, + / "
                                 "(URL-güvenli: - _) ve = kabul edilir")
        if len(block) % 4 == 1:
            raise ValueError(f"Base64 uzunluğu geçersiz ({len(block)} karakter): veri eksik ya da kesilmiş")
        out += base64.b64decode(block + "=" * (-len(block) % 4))
    return out


def to_bytes(data: str, fmt: str) -> bytes:
    """Metni verilen formata göre bayt dizisine çevirir."""
    fmt = (fmt or "UTF-8").strip()
    if fmt == "UTF-8":
        return encode_lossless(data)       # ham bayt karakterleri özgün baytlarına (bkz. rawbytes)
    if fmt == "Latin-1":
        try:
            return encode_lossless(data, "latin-1")
        except UnicodeEncodeError as e:
            raise ValueError(f"Latin-1 ile kodlanamayan karakter {data[e.start]!r} (konum {e.start}): "
                             "bu karakter Latin-1'de yok; giriş formatı olarak UTF-8 seçin") from None
    if fmt in ("Hex", "Base64"):
        try:
            # Hex burada katı kiptedir (bkz. hex_to_bytes); geniş ayraç kuralı yalnız Base16 aracındadır
            return hex_to_bytes(data) if fmt == "Hex" else b64_to_bytes(data)
        except ValueError as e:
            raise ValueError(f"{e}. Seçili format ({fmt}) veriyle uyuşmuyor olabilir") from None
    if fmt.startswith("Ondalık"):
        parts = data.replace(",", " ").split()
        return bytes(_decimal_byte(x, fmt) for x in parts)
    raise ValueError(f"Bilinmeyen giriş formatı: {fmt}")


def _decimal_byte(tok: str, fmt: str) -> int:
    """'Ondalık (boşluklu)' girişindeki tek belirteci 0-255 arası bayt değerine çevirir."""
    shown = repr(tok) if len(tok) <= 60 else f"{tok[:60]!r} (toplam {len(tok)} karakter)"
    try:
        v = int(tok)
    except ValueError:
        # Çok uzun bir sayı da int() içinde ValueError verir; o durumda sorun aralıktır
        # (int() '1_000' gibi alt çizgiyle gruplanmış haneleri de sayı kabul eder)
        if not re.fullmatch(r"[+-]?\d+(?:_\d+)*", tok):
            raise ValueError(f"Geçersiz ondalık belirteç {shown}: ondalık bayt değeri değil; 0-255 arası "
                             f"sayılar boşluk ya da virgülle ayrılır. Seçili format ({fmt}) veriyle "
                             "uyuşmuyor olabilir") from None
        v = None
    if v is None or not 0 <= v <= 255:
        raise ValueError(f"Ondalık değer {shown} bir bayta sığmaz: her değer 0-255 arasında olmalı") from None
    return v


def from_bytes(b: bytes, fmt: str) -> str:
    """Bayt dizisini verilen formata göre metne çevirir."""
    fmt = (fmt or "UTF-8").strip()
    if fmt == "UTF-8":
        return decode_lossless(b)          # geçersiz baytlar kayıpsız ham karakter (bkz. rawbytes)
    if fmt == "Latin-1":
        return b.decode("latin-1")
    if fmt == "Hex":
        return b.hex()
    if fmt == "Base64":
        return base64.b64encode(b).decode("ascii")
    if fmt.startswith("Ondalık"):
        return " ".join(str(x) for x in b)
    raise ValueError(f"Bilinmeyen çıkış formatı: {fmt}")


def only_alpha(text: str) -> str:
    return "".join(ch for ch in text if ch.isalpha())
