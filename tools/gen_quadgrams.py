"""Dörtlü harf (quadgram) sayım modüllerinin üreticisi.

İngilizce: core/ops/_quadgrams.py — Python standart kütüphanesindeki `pydoc_data/topics.py`
metninden (Python belgeleri, PSF lisansı; yerel kurulumdan okunur, indirme yok) HESAPLANIR.

Türkçe: core/ops/_quadgrams_tr.py — verilen Türkçe metin dosyasından hesaplanır. Depodaki tablo
şu kanunların mevzuat.gov.tr'deki resmî metninden üretildi (kanun metinleri FSEK md. 31 gereği
fikrî mülkiyet koruması dışındadır): 4721 Türk Medeni Kanunu, 6098 Türk Borçlar Kanunu,
5237 Türk Ceza Kanunu, 6502 Tüketicinin Korunması Hakkında Kanun, 6102 Türk Ticaret Kanunu.
Yalnız sayımlar depoya girer, metnin kendisi girmez. En az 2 kez görülen dörtlüler tutulur.

Her iki durumda da metin kopyalanmaz; aynı girdiyle iki koşunun çıktısı bayt bayt aynıdır
(sayımlar tamsayı, sıralı yazılır).

Kullanım:
    python tools/gen_quadgrams.py                     # İngilizce → core/ops/_quadgrams.py
    python tools/gen_quadgrams.py --tr METIN.txt      # Türkçe   → core/ops/_quadgrams_tr.py
    (isteğe bağlı son argüman: çıktı yolu)
"""
from __future__ import annotations

import os
import re
import sys
from collections import Counter

_LET = re.compile(r"[a-z]+")
_TR_LET = re.compile(r"[a-zçğıöşü]+")
HERE = os.path.dirname(os.path.abspath(__file__))
OPS = os.path.join(HERE, "..", "core", "ops")


def tr_lower(text):
    """Türkçe küçük harfe çevirme (I→ı, İ→i; şapkalı ünlüler düz)."""
    return (text.replace("I", "ı").replace("İ", "i").lower().replace("i̇", "i")
            .replace("â", "a").replace("î", "i").replace("û", "u"))


def counts_en():
    import pydoc_data.topics as t
    text = " ".join(t.topics[k] for k in sorted(t.topics)).lower()
    stream = "".join(_LET.findall(text))        # boşluksuz akış (kelime sınırını da öğrenir)
    return Counter(stream[i:i + 4] for i in range(len(stream) - 3)), len(stream)


def counts_tr(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    stream = "".join(_TR_LET.findall(tr_lower(text)))
    return Counter(stream[i:i + 4] for i in range(len(stream) - 3)), len(stream)


def render(c, nletters, source, min_count=1):
    total = sum(c.values())
    items = sorted((q, n) for q, n in c.items() if n >= min_count)
    lines, row = [], []
    for q, n in items:
        row.append(f"{q}{n}")
        if len(row) == 12:
            lines.append(" ".join(row))
            row = []
    if row:
        lines.append(" ".join(row))
    kept = f", en az {min_count} kez görülen {len(items)} tanesi tutuldu" if min_count > 1 else ""
    return (
        '"""Dörtlü harf sayımları (tools/gen_quadgrams.py üretir; elle düzenlemeyin).\n\n'
        f"Kaynak: {source}.\n"
        f"{nletters} harf, {len(c)} farklı dörtlü{kept}.\n"
        '"""\n'
        f"TOTAL = {total}\n"
        f"DISTINCT = {len(items)}\n"
        "# Her öğe: dört harf + sayım (ör. 'tion1234'), boşlukla ayrılmış.\n"
        'DATA = """\n' + "\n".join(lines) + '\n"""\n'
    )


def main(argv):
    if argv[:1] == ["--tr"]:
        c, n = counts_tr(argv[1])
        out = argv[2] if len(argv) > 2 else os.path.join(OPS, "_quadgrams_tr.py")
        data = render(c, n, "Türk kanunlarının resmî metni (4721, 6098, 5237, 6502, 6102; "
                            "mevzuat.gov.tr) üzerinden hesaplanmış sayımlar", min_count=2)
    else:
        c, n = counts_en()
        out = argv[0] if argv else os.path.join(OPS, "_quadgrams.py")
        data = render(c, n, "Python standart kütüphanesi pydoc_data/topics.py (Python belgeleri, "
                            "PSF lisansı) üzerinden hesaplanmış sayımlar")
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(data)
    print(f"{out}: {len(data)} bayt")


if __name__ == "__main__":
    main(sys.argv[1:])
