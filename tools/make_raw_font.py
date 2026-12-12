"""assets/ctb-raw-bytes.ttf üretir: ham bayt karakterlerini (U+F780–U+F7FF, bkz. core/rawbytes.py)
okunur çizen küçük yardımcı yazı tipi.

- 0xA1–0xFF (0xAD hariç): o baytın Latin-1 harfi (0xCE → Î, 0xF8 → ø …).
- 0x80–0xA0 ve 0xAD (Latin-1'de görünmez: C1 denetim, bölünmez boşluk, yumuşak tire): içinde
  hex değeri yazan küçük kutu (ör. "9F").

Uygulama bu yazı tipini kaydeder ve her yazı ailesinin YEDEĞİ yapar (gui/rawfont.py): metin hiçbir
yerde değiştirilmez; ham karakterleri hangi pencere çizerse çizsin (girdi, çıktı, tablo, Pano…)
bu glifler görünür, kopyalama da özgün baytı taşır.

Kaynak: DejaVu Sans Mono (matplotlib ile gelir). Lisansı (Bitstream Vera + DejaVu değişiklikleri
kamu malı) değiştirmeye izin verir; değiştirilmiş yazı tipinin adında "Bitstream" ya da "Vera"
geçmemeli ve lisans metni birlikte dağıtılmalıdır → ad "CTB Raw Bytes", lisans
assets/ctb-raw-bytes-LICENSE.txt.

Çalıştırma:  python tools/make_raw_font.py
"""
from __future__ import annotations

import os
from pathlib import Path

from fontTools import subset
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "ctb-raw-bytes.ttf"
LICENSE_OUT = ROOT / "assets" / "ctb-raw-bytes-LICENSE.txt"
FAMILY = "CTB Raw Bytes"
RAW_BASE = 0xF700
BOXED = list(range(0x80, 0xA1)) + [0xAD]          # Latin-1'de görünmez baytlar → hex kutusu
HEXCH = "0123456789ABCDEF"


def source_font() -> Path:
    import matplotlib
    return Path(matplotlib.__file__).parent / "mpl-data" / "fonts" / "ttf" / "DejaVuSansMono.ttf"


def main():
    src = source_font()
    font = TTFont(str(src))
    license_text = font["name"].getDebugName(13) or ""
    cmap0 = font.getBestCmap()
    letters = {b: cmap0[b] for b in range(0xA1, 0x100) if b not in BOXED}
    digits = {c: cmap0[ord(c)] for c in HEXCH}

    opts = subset.Options()
    opts.name_IDs = ["*"]
    opts.name_languages = ["*"]
    opts.layout_features = []
    opts.hinting = False
    opts.notdef_outline = True
    opts.glyph_names = True
    sub = subset.Subsetter(opts)
    sub.populate(glyphs=list(letters.values()) + list(digits.values()))
    sub.subset(font)

    glyf, hmtx = font["glyf"], font["hmtx"]
    adv = hmtx[digits["0"]][0]                      # tek aralıklı: bütün glifler aynı genişlik
    asc, desc = font["hhea"].ascent, font["hhea"].descent

    # kutu: dış ve iç dikdörtgen (iç ters yönde → çerçeve)
    pad, stroke = 40, 70
    x0, x1 = pad, adv - pad
    y0, y1 = int(desc * 0.55), int(asc * 0.80)
    pen = TTGlyphPen(None)
    for (a, b, c, d), cw in (((x0, y0, x1, y1), True), ((x0 + stroke, y0 + stroke, x1 - stroke, y1 - stroke), False)):
        pts = [(a, b), (a, d), (c, d), (c, b)] if cw else [(a, b), (c, b), (c, d), (a, d)]
        pen.moveTo(pts[0])
        for p in pts[1:]:
            pen.lineTo(p)
        pen.closePath()
    order = font.getGlyphOrder()
    order.append("ctb.box")
    glyf["ctb.box"] = pen.glyph()
    hmtx["ctb.box"] = (adv, x0)

    # hex kutuları: kutu + yarı boyda iki hex hane
    scale = 0.46
    dw = adv * scale
    gap = (x1 - x0 - 2 * dw) / 3
    base_y = y0 + (y1 - y0 - 1500 * scale) / 2
    new_map = {}
    for b in BOXED:
        name = f"ctb.raw{b:02X}"
        pen = TTGlyphPen(font.getGlyphSet())
        pen.addComponent("ctb.box", (1, 0, 0, 1, 0, 0))
        hx = f"{b:02X}"
        for i, ch in enumerate(hx):
            dx = x0 + gap + i * (dw + gap)
            pen.addComponent(digits[ch], (scale, 0, 0, scale, int(dx), int(base_y)))
        order.append(name)
        glyf[name] = pen.glyph()
        hmtx[name] = (adv, x0)
        new_map[RAW_BASE + b] = name
    for b, gname in letters.items():
        new_map[RAW_BASE + b] = gname
    font.setGlyphOrder(order)

    # cmap: YALNIZ ham bayt karakterleri (normal karakterler başka yazı tipinden gelsin)
    cmap = newTable("cmap")
    cmap.tableVersion = 0
    from fontTools.ttLib.tables._c_m_a_p import cmap_format_4
    sub4 = cmap_format_4(4)
    sub4.platformID, sub4.platEncID, sub4.language = 3, 1, 0
    sub4.cmap = dict(new_map)
    cmap.tables = [sub4]
    font["cmap"] = cmap

    # adlar
    name = font["name"]
    keep = {0, 13, 14}
    name.names = [n for n in name.names if n.nameID in keep]
    for nid, val in ((1, FAMILY), (2, "Regular"), (3, f"{FAMILY} Regular 1.0"), (4, f"{FAMILY} Regular"),
                     (5, "Version 1.0"), (6, "CTBRawBytes-Regular"),
                     (10, "Raw-byte glyphs (U+F780-U+F7FF) for Kripto Arac Kutusu; derived from "
                          "DejaVu Sans Mono. Not affiliated with Bitstream or DejaVu.")):
        name.setName(val, nid, 3, 1, 0x409)
    font["OS/2"].achVendID = "NONE"
    if "post" in font:
        font["post"].formatType = 3.0
    for t in ("GSUB", "GPOS", "GDEF", "kern", "hdmx", "LTSH", "VDMX"):
        if t in font:
            del font[t]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    font.save(str(OUT))
    LICENSE_OUT.write_text(
        "CTB Raw Bytes (assets/ctb-raw-bytes.ttf) — DejaVu Sans Mono'dan türetilmiştir; yalnız\n"
        "U+F780–U+F7FF aralığındaki ham bayt gliflerini içerir (tools/make_raw_font.py üretir).\n"
        "Bitstream ya da DejaVu ile bağlantısı yoktur.\n\n" + license_text + "\n", encoding="utf-8")
    print(f"{OUT} ({OUT.stat().st_size} bayt, {len(new_map)} karakter)")


if __name__ == "__main__":
    main()
