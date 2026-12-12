"""Kayıpsız ham baytlar (v1.35).

Bayt üreten araçlar (şifre çözücüler, Base64/Hex çözücüler, XOR…) sonucu metne çevirirken eskiden
``bytes.decode("utf-8", "replace")`` kullanıyordu: geçersiz her bayt U+FFFD (``�``) oluyor, farklı
baytlar aynı karaktere çöküyor ve sonraki araçlara bozuk veri gidiyordu.

Artık geçerli UTF-8 metin olduğu gibi çözülür; geçersiz her bayt ``b`` (0x80–0xFF) tek bir
Özel Kullanım Alanı (BMP) karakterine dönüşür: ``chr(RAW_BASE + b)`` (U+F780–U+F7FF).
- 1 bayt ↔ 1 karakter: Qt konumları kaymaz; Pano/reçete JSON kayıtlarında saklanabilir.
- ``encode_lossless`` metni özgün baytlara BİREBİR geri çevirir (sonraki araçlar için).
- Ekranda ``to_display`` ile Latin-1 harfine çevrilir (0xCE → Î); arayüz bunları ayrı renkte çizer.
- Puanlamada ham karakter eskiden ``�`` nasıl sayılıyorsa öyle sayılır (bkz. ``scoring_view``).

Sınır: ham bölgede baytlar rastlantıyla geçerli bir UTF-8 dizisi oluşturursa o dizi metin
karakteri olarak çözülür (yine kayıpsız; hex dökümü gerçeği gösterir). U+F780–U+F7FF aralığında
GERÇEK özel kullanım karakterleri içeren bir metin, bayta çevrilirken ham bayt sayılır.
"""
from __future__ import annotations

import codecs
import re

RAW_BASE = 0xF700
RAW_FIRST = RAW_BASE + 0x80      # U+F780
RAW_LAST = RAW_BASE + 0xFF       # U+F7FF
RAW_RE = re.compile("[-]")
RAW_RUN_RE = re.compile("[-]+")

_ERR = "ctb-rawbytes"


def _raw_handler(exc):
    if isinstance(exc, UnicodeDecodeError):
        bad = exc.object[exc.start:exc.end]
        return "".join(chr(RAW_BASE + b) for b in bad), exc.end
    raise exc


try:
    codecs.lookup_error(_ERR)
except LookupError:
    codecs.register_error(_ERR, _raw_handler)

# ham karakter → vekil (surrogateescape ile özgün bayta) / Latin-1 harfi / U+FFFD
_TO_SURROGATE = {RAW_BASE + b: 0xDC00 + b for b in range(0x80, 0x100)}
_TO_LATIN1 = {RAW_BASE + b: b for b in range(0x80, 0x100)}
_TO_FFFD = {RAW_BASE + b: 0xFFFD for b in range(0x80, 0x100)}


#: U+F780–U+F7FF'nin GEÇERLİ UTF-8 karşılıkları (EF 9E 80 … EF 9F BF): ikili veride bu üçlüler
#: kendiliğinden çıkar; çözülürse ham karakterle karışır ve gidiş-dönüş bozulur → üçlünün her
#: baytı ham karakter olarak alınır.
_PUA_UTF8 = re.compile(rb"\xef[\x9e\x9f][\x80-\xbf]")


def decode_lossless(data: bytes, encoding: str = "utf-8") -> str:
    """Baytları metne çevirir; çözülemeyen her bayt kendi ham karakteri olur (kayıpsız)."""
    data = bytes(data)
    if encoding.replace("-", "").replace("_", "").lower() in ("utf8",) and _PUA_UTF8.search(data):
        parts, pos = [], 0
        for m in _PUA_UTF8.finditer(data):
            parts.append(data[pos:m.start()].decode(encoding, _ERR))
            parts.append("".join(chr(RAW_BASE + b) for b in m.group()))
            pos = m.end()
        parts.append(data[pos:].decode(encoding, _ERR))
        return "".join(parts)
    return data.decode(encoding, _ERR)


def encode_lossless(text: str, encoding: str = "utf-8") -> bytes:
    """``decode_lossless``'ın tersi: ham karakterler özgün baytlarına, gerisi ``encoding`` ile."""
    if not has_raw(text):
        return text.encode(encoding)
    if encoding.replace("-", "").replace("_", "").lower() in ("latin1", "iso88591"):
        return text.translate(_TO_LATIN1).encode("latin-1")
    return text.translate(_TO_SURROGATE).encode(encoding, "surrogateescape")


def has_raw(text: str) -> bool:
    return bool(text) and RAW_RE.search(text) is not None


def is_raw(ch: str) -> bool:
    return len(ch) == 1 and RAW_FIRST <= ord(ch) <= RAW_LAST


def raw_byte(ch: str) -> int:
    """Ham karakterin bayt değeri (0x80–0xFF)."""
    return ord(ch) - RAW_BASE


def raw_count(text: str) -> int:
    return len(RAW_RE.findall(text)) if text else 0


def junk_count(text: str) -> int:
    """Çözülemeyen bayt sayısı: ham karakterler + (eski/başka kaynaklı) U+FFFD."""
    return raw_count(text) + text.count("�") if text else 0


def to_display(text: str) -> str:
    """Ekran için: her ham karakter Latin-1 harfine (aynı uzunluk; konumlar değişmez)."""
    return text.translate(_TO_LATIN1) if has_raw(text) else text


def scoring_view(text: str) -> str:
    """Puanlama için: ham karakterler U+FFFD (eski davranışla birebir aynı puan)."""
    return text.translate(_TO_FFFD) if has_raw(text) else text


def raw_runs(text: str):
    """Ham karakter dizilerinin (başlangıç, bitiş) aralıkları."""
    return [(m.start(), m.end()) for m in RAW_RUN_RE.finditer(text)] if text else []


def hexdump(data: bytes, width: int = 16) -> str:
    """Klasik döküm: ``00000000  ce c8 2c …  |ÎÈ,…|``. Metin sütununda ASCII dışı baytlar Latin-1
    harfi, kontrol baytları '.' olur."""
    lines = []
    for off in range(0, len(data), width):
        chunk = data[off:off + width]
        hx = " ".join(f"{b:02x}" for b in chunk)
        half = width // 2
        if len(chunk) > half:
            hx = hx[:half * 3] + " " + hx[half * 3:]
        txt = "".join(chr(b) if (32 <= b < 127 or b >= 0xA0) else "." for b in chunk)
        lines.append(f"{off:08x}  {hx:<{width * 3}}  |{txt}|")
    return "\n".join(lines)
