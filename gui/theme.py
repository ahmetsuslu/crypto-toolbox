"""Renk rolleri: açık/koyu temaya göre tek yerden yönetilen arayüz renkleri.

Arayüzde sabit renk (#2d8, #888 …) yazılmaz; rol adı kullanılır::

    from gui import theme
    fmt.setForeground(theme.color("ok"))                       # QTextCharFormat / QPalette
    label.setStyleSheet(f"color:{theme.css('muted')};")        # stil sayfası

Tema sistemin renk düzeninden okunur. Düzen değişince ``theme.notifier().changed`` yayılır;
renkleri stil sayfasına ya da belgeye "pişiren" bileşenler bu sinyalde kendini yeniden boyar.

Her ÖN PLAN rolü, kendi temasının tüm zeminlerinde (``BACKGROUNDS``) en az 4.5:1 kontrast
verir; her ZEMİN rolü üzerinde tema metni ve eşlenen ön plan rolü yine en az 4.5:1'dir
(tests/test_theme.py bunu hesaplayarak denetler).
"""
from __future__ import annotations

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPalette

#: İstatistik satırı ve benzeri ikincil metinlerin yazı boyutu (piksel)
STATS_PX = 12

#: Ön plan (metin) rolleri
LIGHT = {
    "ok": "#0f7b3f",       # başarılı / nihai sonuç / yüksek puan
    "link": "#0b5cad",     # tıklanabilir belirteç, ara adım sonucu
    "key": "#9a5b00",      # anahtar etiketi
    "brute": "#6f42c1",    # brute-force işareti
    "err": "#b3261e",      # hata
    "warn": "#8a5300",     # uyarı
    "muted": "#666666",    # ikincil / soluk metin
    "note": "#00695c",     # analiz notu
    "accent": "#0b5cad",   # birincil eylem vurgusu
    "raw": "#ad1457",      # ham bayt (çözülemeyen bayt; Latin-1 harfiyle gösterilir)
}
DARK = {
    "ok": "#5fd38d",
    "link": "#6cb6ff",
    "key": "#f0b35a",
    "brute": "#c4a5ff",
    "err": "#ff8a80",
    "warn": "#f2c14e",
    "muted": "#b4b4b4",
    "note": "#5fd0c0",
    "accent": "#6cb6ff",
    "raw": "#ff8ac0",
}

#: Zemin rolleri (üzerine tema metni ya da eşlenen ön plan rolü yazılır)
LIGHT_BG = {
    "readonly_bg": "#dde3ea",   # salt-okunur (kilitli) metin kutusu (normal zeminden ≥ 1.25:1 ayrık)
    "err_bg": "#fdecea",        # hata bandı
    "warn_bg": "#fff4e5",       # uyarı bandı / "güncel değil" rozeti
    "info_bg": "#e8f0fe",       # bilgi bandı / mod rozeti
}
DARK_BG = {
    "readonly_bg": "#161b24",
    "err_bg": "#4a2523",
    "warn_bg": "#4a3b1f",
    "info_bg": "#1f3350",
}

#: Zemin rolü → o zeminde kullanılan ön plan rolü (kontrast testi bu çiftleri de ölçer)
BG_PAIRS = {"err_bg": "err", "warn_bg": "warn", "info_bg": "link"}

#: Temanın olağan zeminleri (metin kutusu, pencere, düğme) ve metin rengi — kontrast testinin
#: ölçtüğü değerler; Windows 11 biçeminin açık/koyu paletinden ve Fusion'dan alınmıştır.
BACKGROUNDS = {
    "light": ("#ffffff", "#f3f3f3", "#efefef"),
    "dark": ("#2d2d2d", "#1e1e1e", "#3c3c3c"),
}
TEXT = {"light": "#000000", "dark": "#ffffff"}

ROLES = tuple(LIGHT)
BG_ROLES = tuple(LIGHT_BG)


class _Notifier(QObject):
    #: Renk düzeni (açık/koyu) değişti: rollerden renk okuyan görünümler yeniden boyanmalı
    changed = Signal()


_notifier = None
_hooked = False


def notifier() -> _Notifier:
    """Tema değişimini bildiren tekil nesne (``.changed`` sinyali)."""
    global _notifier, _hooked
    if _notifier is None:
        _notifier = _Notifier()
    if not _hooked:
        app = QGuiApplication.instance()
        if app is not None:
            hints = app.styleHints()
            sig = getattr(hints, "colorSchemeChanged", None)
            if sig is not None:
                sig.connect(lambda *_a: _notifier.changed.emit())
            _hooked = True
    return _notifier


#: Tema kipleri (Görünüm > Tema): sistemi izle / açık / koyu
MODES = ("system", "light", "dark")

_mode = "system"


def get_mode() -> str:
    """Seçili tema kipi: 'system' | 'light' | 'dark'."""
    return _mode


def set_mode(mode: str) -> None:
    """Tema kipini uygular ve ``notifier().changed`` yayar (tek kez).

    'light' / 'dark' renk düzenini zorlar: Qt 6.8+ ``styleHints().setColorScheme`` ile tüm
    pencere (palet dahil) o düzene geçer; bu işlev yoksa ya da platform yok sayarsa (ör.
    offscreen) yalnız rol tablosu zorlanır (``is_dark()`` o kipi döndürür). 'system' zorlamayı
    kaldırır ve sistemin renk düzenine döner."""
    global _mode
    if mode not in MODES:
        raise ValueError(f"bilinmeyen tema kipi: {mode!r}")
    n = notifier()
    fired = []

    def _count():
        fired.append(1)

    n.changed.connect(_count)
    try:
        _mode = mode
        app = QGuiApplication.instance()
        hints = app.styleHints() if app is not None else None
        if hints is not None:
            if mode == "system":
                if hasattr(hints, "unsetColorScheme"):
                    hints.unsetColorScheme()
                elif hasattr(hints, "setColorScheme"):
                    hints.setColorScheme(Qt.ColorScheme.Unknown)
            elif hasattr(hints, "setColorScheme"):
                hints.setColorScheme(Qt.ColorScheme.Dark if mode == "dark" else Qt.ColorScheme.Light)
    finally:
        n.changed.disconnect(_count)
    if not fired:           # platform renk düzeni değişimini bildirmediyse (ya da değişmediyse)
        n.changed.emit()


def is_dark() -> bool:
    """Etkin renk düzeni koyu mu? Kip zorlanmışsa (``set_mode``) o kip; değilse sistemin
    bildirdiği düzen; sistem bildirmiyorsa (ör. offscreen) palet zeminine bakılır."""
    if _mode != "system":
        return _mode == "dark"
    app = QGuiApplication.instance()
    if app is None:
        return False
    scheme = app.styleHints().colorScheme()
    if scheme == Qt.ColorScheme.Dark:
        return True
    if scheme == Qt.ColorScheme.Light:
        return False
    return app.palette().color(QPalette.Base).lightness() < 128


def mode() -> str:
    """'dark' ya da 'light'."""
    return "dark" if is_dark() else "light"


def css(role: str, dark: bool | None = None) -> str:
    """Rolün '#rrggbb' değeri (stil sayfaları için). ``dark`` verilmezse etkin tema."""
    if dark is None:
        dark = is_dark()
    table = (DARK if dark else LIGHT) if role in LIGHT else (DARK_BG if dark else LIGHT_BG)
    return table[role]      # bilinmeyen rol → KeyError (yazım hatası sessiz kalmasın)


def color(role: str, dark: bool | None = None) -> QColor:
    """Rolün QColor değeri (QTextCharFormat, QPalette, boyama için)."""
    return QColor(css(role, dark))


def _luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]


def contrast(fg, bg) -> float:
    """İki rengin WCAG 2 kontrast oranı (1.0 – 21.0). '#rrggbb' ya da QColor kabul eder."""
    a = _luminance(fg.name() if isinstance(fg, QColor) else fg)
    b = _luminance(bg.name() if isinstance(bg, QColor) else bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)
