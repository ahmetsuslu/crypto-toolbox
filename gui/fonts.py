"""Veri kutularının yazı tipi: eş aralıklı (Cascadia Mono → Consolas → sistemin eş aralıklısı)
ve birlikte büyütülüp küçültülen yazı boyutu.

    from gui import fonts
    box.setFont(fonts.mono_font())                     # 10.5 pt
    zoom = fonts.FontZoom([girdi, cikti, pano_metni])  # Ctrl+tekerlek üçünü birlikte büyütür
    zoom.changed.connect(lambda pt: ayarlar.setValue("ioFontPt", pt))
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase, QFontInfo
from PySide6.QtWidgets import QWidget

#: Varsayılan / en küçük / en büyük yazı boyutu (punto)
DEFAULT_PT = 10.5
MIN_PT = 7
MAX_PT = 28
#: Bir yakınlaştırma adımı (punto)
STEP_PT = 1.0
#: Yeğlenen eş aralıklı aileler (sırayla)
MONO_FAMILIES = ("Cascadia Mono", "Consolas")

# Tekerleğin bir "tık"ı (QWheelEvent.angleDelta birimi)
_WHEEL_STEP = 120


def clamp_pt(pt) -> float:
    """Yazı boyutunu MIN_PT–MAX_PT aralığına sınırlar."""
    try:
        pt = float(pt)
    except (TypeError, ValueError):
        pt = DEFAULT_PT
    return float(min(MAX_PT, max(MIN_PT, pt)))


def mono_family() -> str:
    """Kullanılacak eş aralıklı aile adı."""
    families = QFontDatabase.families()
    fams = set(families)
    for fam in MONO_FAMILIES:
        if fam in fams:
            return fam
    # sistemin eş aralıklısı (Windows: Courier New); platform onu çözemiyorsa (ör. offscreen
    # "monospace" adı) yüklü ilk eş aralıklı aile
    sysf = QFontDatabase.systemFont(QFontDatabase.FixedFont)
    if QFontInfo(sysf).fixedPitch():
        return QFontInfo(sysf).family()
    for fam in families:
        if QFontDatabase.isFixedPitch(fam):
            return fam
    return sysf.family()


def mono_font(pt: float | None = None) -> QFont:
    """Eş aralıklı yazı tipi; ``pt`` verilmezse DEFAULT_PT."""
    f = QFont(mono_family())
    f.setStyleHint(QFont.Monospace, QFont.PreferDefault)
    f.setFixedPitch(True)
    f.setPointSizeF(DEFAULT_PT if pt is None else float(pt))
    return f


class FontZoom(QObject):
    """Verilen metin kutularının yazı boyutunu birlikte yönetir.

    Ctrl+tekerlek bu kutularda yakalanır (olay süzgeci) ve bir adım uygulanır; olay tüketildiği
    için kutunun kendi Ctrl+tekerlek yakınlaştırması (salt-okunur QPlainTextEdit) ÇİFT uygulanmaz.
    Ctrl'siz tekerlek dokunulmadan geçer (kaydırma bozulmaz). Yalnız boyut değişir; aile korunur.
    """

    #: Yeni yazı boyutu (punto)
    changed = Signal(float)

    def __init__(self, widgets=(), pt=DEFAULT_PT, parent=None):
        super().__init__(parent)
        self._pt = clamp_pt(pt)
        self._widgets: list[QWidget] = []
        self._acc = 0
        for w in widgets or ():
            self.add(w)

    # --------------------------------------------------------------- kutular
    def add(self, widget: QWidget) -> None:
        """Kutuyu yönetime alır (güncel boyut hemen uygulanır). Aynı kutu ikinci kez eklenmez."""
        self._prune()
        if any(w is widget for w in self._widgets):
            return
        self._widgets.append(widget)
        widget.installEventFilter(self)
        vp = getattr(widget, "viewport", None)
        if callable(vp) and vp() is not None:
            vp().installEventFilter(self)
        self._apply(widget)

    def widgets(self) -> list:
        """Yönetilen (hâlâ var olan) kutular."""
        self._prune()
        return list(self._widgets)

    def _prune(self):
        from shiboken6 import isValid
        self._widgets = [w for w in self._widgets if isValid(w)]

    def _apply(self, widget):
        f = QFont(widget.font())
        f.setPointSizeF(self._pt)
        widget.setFont(f)

    # --------------------------------------------------------------- boyut
    def pt(self) -> float:
        return self._pt

    def set_pt(self, pt) -> None:
        pt = clamp_pt(pt)
        if pt == self._pt:
            return
        self._pt = pt
        for w in self.widgets():
            self._apply(w)
        self.changed.emit(pt)

    def zoom_in(self) -> None:
        self.set_pt(self._pt + STEP_PT)

    def zoom_out(self) -> None:
        self.set_pt(self._pt - STEP_PT)

    def reset(self) -> None:
        self.set_pt(DEFAULT_PT)

    # --------------------------------------------------------------- Ctrl+tekerlek
    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Wheel and (ev.modifiers() & Qt.ControlModifier):
            d = ev.angleDelta()
            self._acc += d.y() or d.x()
            steps = int(self._acc / _WHEEL_STEP)        # sıfıra doğru: yarım adımlar birikir
            if steps:
                self._acc -= steps * _WHEEL_STEP
                self.set_pt(self._pt + steps * STEP_PT)
            ev.accept()
            return True
        return False
