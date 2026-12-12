"""Kod sayfası dönüşümü (v1.36): baytları bir kod sayfasıyla okuyup başka bir kod sayfasıyla yazar.

Örnek: bir metnin baytları Windows-1252 karakteri olarak okunur, bu karakterler EBCDIC 1141'e
(IBM Almanca, €) yazılır; çıkan baytlar ASCII olarak gösterilir. EBCDIC'te harfler 0xC1…/0x81…
aralığındadır: Windows-1252'de bu baytlar Á, Â, … gibi işaretlere düşer, dolayısıyla bu dönüşüm
"harf yerine işaret" görünen bir bloğu yeniden harflere çevirir.

Ham baytlar (bkz. core/rawbytes.py) girişte özgün değerleriyle alınır, çıktıda ASCII dışı baytlar
yine kayıpsız ham karakter olur.
"""
from __future__ import annotations

import codecs
import functools

from ..operation import Operation, Param
from ..rawbytes import decode_lossless, encode_lossless, has_raw


def _cp1141_codec():
    """IBM-1141 = EBCDIC 273 (Almanca) + 0x9F'de € (Python'da hazır yok)."""
    import encodings.cp273 as base
    table = base.decoding_table[:0x9F] + "€" + base.decoding_table[0xA0:]
    enc = codecs.charmap_build(table)

    class Codec(codecs.Codec):
        def encode(self, s, errors="strict"):
            return codecs.charmap_encode(s, errors, enc)

        def decode(self, b, errors="strict"):
            return codecs.charmap_decode(b, errors, table)

    return codecs.CodecInfo(name="cp1141", encode=Codec().encode, decode=Codec().decode)


def _search(name):
    return _cp1141_codec() if name.replace("-", "").replace("_", "").lower() in ("cp1141", "ibm1141") else None


codecs.register(_search)


#: EBCDIC kod sayfaları: ASCII ile uyumsuz, yapıştırılmış karakter kısayolu uygulanmaz
_EBCDIC = frozenset(("cp1141", "cp273", "cp037", "cp1140", "cp500", "cp1026", "cp875", "cp424"))
_CP1252_UNDEFINED = frozenset((0x81, 0x8D, 0x8F, 0x90, 0x9D))


def _c1_passthrough(exc):
    """Windows-1252'de tanımsız 5 bayt (0x81, 0x8D, 0x8F, 0x90, 0x9D): Windows bunları C1 denetim
    karakteri (U+0081…) olarak geçirir; Python'un cp1252'si hata verir. Aynı davranış."""
    if isinstance(exc, UnicodeDecodeError):
        return "".join(chr(b) for b in exc.object[exc.start:exc.end]), exc.end
    if isinstance(exc, UnicodeEncodeError):
        s = exc.object[exc.start:exc.end]
        if all(ord(c) in _CP1252_UNDEFINED for c in s):     # yalnız tanımsız 5 nokta: tersinir
            return bytes(ord(c) for c in s), exc.end
    raise exc


codecs.register_error("ctb-c1", _c1_passthrough)

#: Arayüz adı → Python kodek adı
CODEPAGES = {
    "Windows-1252 (Batı)": "cp1252",
    "Latin-1 (ISO-8859-1)": "latin-1",
    "Windows-1254 (Türkçe)": "cp1254",
    "ASCII": "ascii",
    "UTF-8": "utf-8",
    "IBM 437 (DOS)": "cp437",
    "IBM 850 (DOS Batı)": "cp850",
    "IBM 857 (DOS Türkçe)": "cp857",
    "EBCDIC 1141 (Almanca, €)": "cp1141",
    "EBCDIC 273 (Almanca)": "cp273",
    "EBCDIC 037 (ABD/Kanada)": "cp037",
    "EBCDIC 1140 (ABD, €)": "cp1140",
    "EBCDIC 500 (Uluslararası)": "cp500",
    "EBCDIC 1026 (Türkçe)": "cp1026",
    "EBCDIC 875 (Yunanca)": "cp875",
    "EBCDIC 424 (İbranice)": "cp424",
    "Mac Roman": "mac_roman",
}

#: Magic'in "işaret bloğu → harf" için denediği EBCDIC kod sayfaları (sıra önemlidir: eşitlikte
#: ilk kazanan)
EBCDIC_TRY = ("cp1141", "cp273", "cp037", "cp1140", "cp500", "cp1026", "cp875")


def transcode(data: str, src: str, dst: str) -> str:
    """Metnin baytlarını ``src`` ile okur, ``dst`` ile yazar; sonucu ASCII metin olarak (ASCII dışı
    baytlar ham karakter) döndürür. Kodlanamayan karakterde ValueError."""
    err = "ctb-c1" if src == "cp1252" else "strict"
    chars = None
    if (src not in ("utf-8", "utf8") and src not in _EBCDIC and not has_raw(data)
            and not data.isascii()):
        # ham bayt yoksa metin zaten KAYNAK kod sayfasının karakterleri olarak yapıştırılmış
        # olabilir (ör. 'ÁÇÑ…'): o sayfaya sığıyorsa karakterler olduğu gibi okunur
        try:
            data.encode(src, err)
            chars = data
        except UnicodeEncodeError:
            chars = None
    if chars is None:
        raw = encode_lossless(data)
        try:
            chars = raw.decode(src, err)
        except UnicodeDecodeError as e:
            raise ValueError(f"0x{raw[e.start]:02X} baytı (konum {e.start}) kaynak kod sayfasında "
                             "tanımlı değil") from None
    try:
        out = chars.encode(dst, errors="ctb-c1" if dst == "cp1252" else "strict")
    except UnicodeEncodeError as e:
        ch = e.object[e.start]
        raise ValueError(f"{ch!r} karakteri (konum {e.start}) hedef kod sayfasında yok") from None
    return decode_lossless(out, "ascii")


@functools.lru_cache(maxsize=512)
def ebcdic_letters(block: str, min_len: int = 20, src: str = "cp1252"):
    """İşaret/ham bayt bloğunu yaygın EBCDIC kod sayfalarına çevirir; sonucu YALNIZ harflerden
    (ve boşluk/satır sonundan) oluşan ilk kod sayfasını (kodek, harfler) olarak döndürür, yoksa
    None. Harf dışında karakter içeren sonuç reddedilir (yanlış kod sayfası işaret bırakır)."""
    if len(block) < min_len or len(set(block)) < 6:
        return None
    # salt ASCII noktalama değil: blokta ASCII dışı (ham bayt / Latin-1 işareti) pay olmalı
    if sum(1 for c in block if ord(c) > 127) < 0.2 * len(block):
        return None
    for cp in EBCDIC_TRY:
        try:
            out = transcode(block, src, cp)
        except ValueError:
            continue
        body = out.replace("\n", "").replace("\r", "").replace(" ", "")
        if len(body) >= min_len and body.isascii() and body.isalpha():
            return cp, out
    return None


class TranscodeOp(Operation):
    name = "Kod sayfası dönüştür (EBCDIC…)"
    category = "Dönüşüm"
    description = ("Metnin baytlarını 'Kaynak' kod sayfasıyla okuyup 'Hedef' kod sayfasıyla yazar; "
                   "çıkan baytlar ASCII olarak gösterilir (ASCII dışı baytlar ham bayt). Örnek: "
                   "Windows-1252 → EBCDIC 1141, harfleri Á/Â/… gibi işaretlere dönmüş bir bloğu "
                   "yeniden harflere çevirir; ters yön için kaynak/hedefi değiştirin.")

    def params(self):
        names = list(CODEPAGES)
        return [Param("src", "Kaynak kod sayfası", "choice", default="Windows-1252 (Batı)", choices=names,
                      help="Girdinin baytları bu kod sayfasının karakterleri olarak okunur."),
                Param("dst", "Hedef kod sayfası", "choice", default="EBCDIC 1141 (Almanca, €)",
                      choices=names,
                      help="Okunan karakterler bu kod sayfasıyla bayta yazılır; çıkan baytlar ASCII "
                           "olarak gösterilir.")]

    def run(self, data, p):
        src = CODEPAGES.get(p.get("src"), p.get("src") or "cp1252")
        dst = CODEPAGES.get(p.get("dst"), p.get("dst") or "cp1141")
        return transcode(data, src, dst)


OPERATIONS = [TranscodeOp()]
