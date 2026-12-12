"""Ham bayt karakterlerinin (U+F780–U+F7FF, bkz. core/rawbytes.py) her pencerede okunur çizilmesi.

- ``install(app)``: assets/ctb-raw-bytes.ttf yazı tipini kaydeder ve uygulamanın kullandığı yazı
  ailelerine YEDEK yapar. Metin hiçbir yerde değiştirilmez: ham karakteri hangi pencere çizerse
  çizsin (girdi, çıktı, aday tablosu, akış, Pano…) Latin-1 harfi (0xCE → Î) ya da görünmez baytlar
  için hex kutusu (0x9F → [9F]) görünür; kopyalama/taşıma özgün baytı taşır.
- ``RawHighlighter(document)``: o belgedeki ham karakterleri tema rengiyle ("raw") boyar.
"""
from __future__ import annotations

import os
import sys

from PySide6.QtGui import QFont, QFontDatabase, QSyntaxHighlighter, QTextCharFormat

from core import rawbytes as R

from . import theme

FAMILY = "CTB Raw Bytes"
#: Bir satırda (metin bloğu) boyanacak en çok ham bayt dizisi (QSyntaxHighlighter.setFormat
#: dizi sayısıyla karesel yavaşlar)
_MAX_RUNS = 2000
_installed = False

#: Yedeğin eklendiği aileler (uygulama yazı tipi ayrıca eklenir)
_FAMILIES = ("Consolas", "Cascadia Mono", "Cascadia Code", "Courier New", "Lucida Console",
             "Segoe UI", "Segoe UI Variable", "Arial", "Tahoma", "MS Shell Dlg 2")


def _font_path():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, "assets", "ctb-raw-bytes.ttf")


def install(app=None):
    """Yazı tipini kaydeder ve yedek yapar (bir kez). Başarılıysa True."""
    global _installed
    if _installed:
        return True
    fid = QFontDatabase.addApplicationFont(_font_path())
    if fid < 0:
        return False
    fams = set(_FAMILIES)
    if app is not None:
        fams.add(app.font().family())
    for fam in fams:
        if FAMILY not in QFont.substitutes(fam):
            QFont.insertSubstitution(fam, FAMILY)
    _installed = True
    return True


class RawHighlighter(QSyntaxHighlighter):
    """Belgedeki ham bayt karakterlerini "raw" tema rengiyle boyar (metne dokunmaz)."""

    def __init__(self, document):
        super().__init__(document)
        theme.notifier().changed.connect(self._on_theme)

    def _on_theme(self):
        # yalnız ham bayt varsa yeniden boya (yoksa belge hiç dokunulmadan kalsın)
        doc = self.document()
        if doc is not None and R.has_raw(doc.toPlainText()):
            self.rehighlight()

    def highlightBlock(self, text):
        if not text or not R.has_raw(text):
            return
        runs = R.raw_runs(text)
        if len(runs) > _MAX_RUNS:
            return      # çok uzun tek satır: boyama karesel yavaşlar; glifler yine okunur
        fmt = QTextCharFormat()
        fmt.setForeground(theme.color("raw"))
        for a, b in runs:
            self.setFormat(a, b - a, fmt)
