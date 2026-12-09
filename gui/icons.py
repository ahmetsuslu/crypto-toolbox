"""Evrensel eylem ikonları (kopyala, sil, yukarı/aşağı, yenile …), tema renginde.

    from gui import icons
    btn.setIcon(icons.icon("copy"))

Kaynak sırası: "Segoe Fluent Icons" → "Segoe MDL2 Assets" yazı tipinden çizim (temanın metin
rengiyle) → ``QStyle.standardIcon`` → her durumda boş olmayan yedek çizim. İkon, çağrıldığı andaki
temaya göre çizilir; ``theme.notifier().changed`` sonrası yeni çağrı yeni renkte ikon verir
(ikonu tutan bileşen o sinyalde ``setIcon(icons.icon(...))`` ile yenilemelidir).
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QFont, QFontDatabase, QFontMetrics, QGuiApplication, QIcon, QPainter, QPen, QPixmap,
)
from PySide6.QtWidgets import QApplication, QStyle

from . import theme

#: Desteklenen ikon adları
NAMES = ("copy", "delete", "up", "down", "refresh", "link", "unlink", "pin", "search", "close",
         "undo", "redo", "add")

#: Glif yazı tipleri (sırayla); ikisinde de kod noktaları aynıdır
GLYPH_FAMILIES = ("Segoe Fluent Icons", "Segoe MDL2 Assets")

#: Çizilen boyutlar (mantıksal piksel)
SIZES = (16, 20, 24, 32)

# Segoe Fluent Icons / Segoe MDL2 Assets kod noktaları
_GLYPHS = {
    "copy": 0xE8C8,      # Copy
    "delete": 0xE74D,    # Delete
    "up": 0xE74A,        # Up
    "down": 0xE74B,      # Down
    "refresh": 0xE72C,   # Refresh
    "link": 0xE71B,      # Link
    "unlink": 0xE71B,    # Link + çapraz çizgi
    "pin": 0xE718,       # Pin
    "search": 0xE721,    # Search
    "close": 0xE711,     # Cancel
    "undo": 0xE7A7,      # Undo
    "redo": 0xE7A6,      # Redo
    "add": 0xE710,       # Add
}
_SLASHED = frozenset({"unlink"})

_STANDARD = {
    "copy": QStyle.SP_FileIcon,
    "delete": QStyle.SP_TrashIcon,
    "up": QStyle.SP_ArrowUp,
    "down": QStyle.SP_ArrowDown,
    "refresh": QStyle.SP_BrowserReload,
    "link": QStyle.SP_FileLinkIcon,
    "unlink": QStyle.SP_DirLinkIcon,
    "pin": QStyle.SP_DialogApplyButton,
    "search": QStyle.SP_FileDialogContentsView,
    "close": QStyle.SP_DialogCloseButton,
    "undo": QStyle.SP_ArrowBack,
    "redo": QStyle.SP_ArrowForward,
    "add": QStyle.SP_FileDialogNewFolder,
}

# Son yedek: sıradan yazı tipiyle çizilen işaret
_TEXT = {
    "copy": "⧉", "delete": "✗", "up": "↑", "down": "↓", "refresh": "↻", "link": "∞",
    "unlink": "∞", "pin": "•", "search": "⌕", "close": "×", "undo": "↶", "redo": "↷", "add": "+",
}

_cache: dict = {}


def clear_cache() -> None:
    """Çizilmiş ikon önbelleğini boşaltır."""
    _cache.clear()


def _glyph_family(name: str):
    """Adın glifini içeren ilk yüklü glif yazı tipi (yoksa None)."""
    fams = set(QFontDatabase.families())
    cp = _GLYPHS[name]
    for fam in GLYPH_FAMILIES:
        if fam in fams:
            f = QFont(fam)
            f.setPixelSize(16)
            if QFontMetrics(f).inFontUcs4(cp):
                return fam
    return None


def _style_icon(name: str) -> QIcon:
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        return QIcon()
    return app.style().standardIcon(_STANDARD[name])


def icon_source(name: str) -> str:
    """İkonun kaynağı: glif yazı tipinin adı | "style" | "fallback". Bilinmeyen ad → KeyError."""
    _GLYPHS[name]                                  # yazım hatası sessiz kalmasın
    fam = _glyph_family(name)
    if fam is not None:
        return fam
    if not _style_icon(name).isNull():
        return "style"
    return "fallback"


def _dpr() -> float:
    app = QGuiApplication.instance()
    return float(app.devicePixelRatio()) if app is not None else 1.0


def _canvas(size: int, dpr: float) -> QPixmap:
    pm = QPixmap(round(size * dpr), round(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    return pm


def _draw_glyph(name: str, fam: str, color: QColor, size: int, dpr: float) -> QPixmap:
    pm = _canvas(size, dpr)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.TextAntialiasing, True)
    f = QFont(fam)
    f.setPixelSize(max(8, round(size * 0.8)))
    p.setFont(f)
    p.setPen(color)
    p.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, chr(_GLYPHS[name]))
    if name in _SLASHED:
        _slash(p, color, size)
    p.end()
    return pm


def _slash(p: QPainter, color: QColor, size: int):
    pen = QPen(color, max(1.5, size / 12))
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    m = size * 0.15
    p.drawLine(QPointF(m, m), QPointF(size - m, size - m))


def _draw_text(name: str, color: QColor, size: int, dpr: float) -> QPixmap:
    pm = _canvas(size, dpr)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    # işaretin yazı tipinde bulunmaması ihtimaline karşı ince bir çerçeve: ikon asla boş olmaz
    pen = QPen(color, 1)
    p.setPen(pen)
    p.drawRoundedRect(QRectF(0.5, 0.5, size - 1, size - 1), size * 0.2, size * 0.2)
    f = QFont()
    f.setPixelSize(max(8, round(size * 0.7)))
    p.setFont(f)
    p.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, _TEXT[name])
    if name in _SLASHED:
        _slash(p, color, size)
    p.end()
    return pm


def icon(name: str) -> QIcon:
    """Adın ikonu (etkin temanın renginde). Bilinmeyen ad → KeyError."""
    _GLYPHS[name]
    dark = theme.is_dark()
    dpr = _dpr()
    key = (name, dark, dpr)
    hit = _cache.get(key)
    if hit is not None:
        return QIcon(hit)
    color = QColor(theme.TEXT["dark" if dark else "light"])
    fam = _glyph_family(name)
    if fam is not None:
        ic = QIcon()
        for s in SIZES:
            ic.addPixmap(_draw_glyph(name, fam, color, s, dpr))
    else:
        ic = _style_icon(name)
        if ic.isNull():
            ic = QIcon()
            for s in SIZES:
                ic.addPixmap(_draw_text(name, color, s, dpr))
    _cache[key] = ic
    return QIcon(ic)
