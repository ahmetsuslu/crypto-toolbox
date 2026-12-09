"""Bölüm parçaları: başlık şeridi, istatistik etiketi, hata bandı ve çıktıda arama.

- ``SectionHeader``: tek satır ``[yarı kalın başlık] [QToolBar: eylemler] ……… [rozet] [StatsLabel]``.
  Sığmayan eylemler araç çubuğunun ``»`` taşma menüsüne gider; şerit pencerenin asgari
  genişliğini büyütmez.
- ``StatsLabel``: istatistik satırı; tam satır sığmıyorsa kısa biçime geçer, ipucu her zaman
  tam satırdır (etiketin kısa biçimi veri kısaltması değildir).
- ``ErrorBand``: çıktının üstünde duran, varsayılan gizli hata bandı (``QFrame#errorBand``).
- ``FindBar``: bir metin kutusunda arama satırı (sayaç, önceki/sonraki, tüm eşleşmelerin vurgusu).
- ``selection_summary``: "seçim: 12 kr" özeti.

Renkler ``gui.theme`` rollerinden okunur; tema değişince bileşenler kendini yeniden boyar.
"""
from __future__ import annotations

import bisect
import re

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import (QColor, QFont, QKeySequence, QShortcut, QTextCharFormat, QTextCursor,
                           QTextOption)
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QSizePolicy, QTextEdit, QToolBar, QToolButton,
                               QWidget)

from gui import theme

#: Şerit düğmelerinin asgari yüksekliği (piksel)
BUTTON_MIN_H = 24
#: Hata bandı en çok bu kadar satır yüksekliğe büyür; fazlası kaydırılır
ERROR_MAX_LINES = 6
#: Çıktıda aramada vurgulanan (ve sayaçta tek tek sayılan) eşleşme üst sınırı
MAX_HIGHLIGHT = 2000
#: Yazarken aramanın ertelenme süresi (ms); büyük metinde her tuşta arama yapılmaz
SEARCH_DELAY_MS = 120
SEARCH_DELAY_BIG_MS = 300
BIG_TEXT = 50_000


def _restyle_on_theme_change(widget, slot):
    """Tema değişince ``slot``'u çağırır. ``slot`` bileşenin kendi yöntemidir: bileşen
    silinince bağlantı kendiliğinden kopar."""
    theme.notifier().changed.connect(slot)


def _set_css(widget, css: str):
    """Stil sayfası yalnız değiştiyse yazılır (gereksiz yeniden biçemlemeyi önler)."""
    if widget.styleSheet() != css:
        widget.setStyleSheet(css)


# ----------------------------------------------------------------- istatistik
_STAT_SEP = re.compile(r"\s*·\s*")


def short_stats(text: str) -> str:
    """İstatistik satırının kısa biçimi.

    "11 karakter · 10 harf · … · 8 benzersiz · en sık: 'y' ×3" → "11 kr · 8 benzersiz".
    "seçim: 12 kr" öneki korunur; tanınmayan biçim ("boş", "—") aynen döner.
    """
    if not text:
        return text
    parts = [p for p in _STAT_SEP.split(text.strip()) if p]
    out = [p for p in parts if p.startswith("seçim:")]
    chars = next((m.group(1) for p in parts if (m := re.fullmatch(r"(\d+) karakter", p))), None)
    uniq = next((m.group(1) for p in parts if (m := re.fullmatch(r"(\d+) benzersiz", p))), None)
    if chars is None:
        return text
    out.append(f"{chars} kr")
    if uniq is not None:
        out.append(f"{uniq} benzersiz")
    return " · ".join(out)


class StatsLabel(QLabel):
    """İstatistik satırı: tam satır sığmıyorsa kısa biçim; ipucu HER ZAMAN tam satır.

    Yatay boyut politikası ``Ignored``: etiket asgari genişlik dayatmaz, pencere küçülebilir.
    ``setText`` / ``text`` de çalışır: ``setText`` kısa biçimi ``short_stats`` ile türetir,
    ``text`` (mevcut çağrı yerleri ve testler için) TAM satırı döndürür; ekranda o an görünen
    biçim ``shown_text``'tir."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self._full = ""
        self._short = ""
        f = QFont(self.font())
        f.setPixelSize(theme.STATS_PX)
        self.setFont(f)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._restyle()
        _restyle_on_theme_change(self, self._restyle)
        self.set_stats(text)

    def _restyle(self):
        _set_css(self, f"color:{theme.css('muted')};")

    def set_stats(self, full: str, short: str = ""):
        """Tam satırı ve (verilmezse ``short_stats`` ile türetilen) kısa biçimi ayarlar."""
        self._full = full or ""
        self._short = short or short_stats(self._full)
        self.setToolTip(self._full)
        self._fit()

    def setText(self, text):        # mevcut çağrı yerleri (in_stats.setText(...)) için
        self.set_stats(text)

    def text(self) -> str:          # mevcut çağrı yerleri (in_stats.text()) tam satırı bekler
        return self._full

    def full_text(self) -> str:
        return self._full

    def shown_text(self) -> str:
        """Ekranda o an görünen biçim (tam satır, kısa biçim ya da sığmazsa "")."""
        return QLabel.text(self)

    def short_text(self) -> str:
        return self._short

    def _fits(self, text: str) -> bool:
        return self.fontMetrics().horizontalAdvance(text) <= self.contentsRect().width()

    def _candidates(self):
        """Uzundan kısaya: tam satır, kısa biçim, kısa biçimin sondan kırpılan bölümleri
        ("seçim: 6 kr · 29 kr · 12 benzersiz" → "seçim: 6 kr · 29 kr" → "seçim: 6 kr")."""
        out = [self._full]
        if self._short and self._short != self._full:
            out.append(self._short)
            parts = self._short.split(" · ")
            out += [" · ".join(parts[:k]) for k in range(len(parts) - 1, 0, -1)]
        return out

    def _fit(self):
        # Hiçbiri sığmazsa boş kalır: kırpılmış sayı ("11 kr" → "1 kr") yanıltıcı olurdu;
        # tam satır ipucunda durur.
        shown = next((c for c in self._candidates() if self._fits(c)), "")
        if QLabel.text(self) != shown:
            QLabel.setText(self, shown)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def sizeHint(self):
        m = self.contentsMargins()
        h = super().sizeHint().height()
        return QSize(self.fontMetrics().horizontalAdvance(self._full) + m.left() + m.right() + 2, h)

    def minimumSizeHint(self):
        return QSize(16, super().minimumSizeHint().height())


# --------------------------------------------------------------- başlık şeridi
_BADGE_BG = {fg: bg for bg, fg in theme.BG_PAIRS.items()}    # "warn" → "warn_bg" …


class _Badge(QLabel):
    """Başlık rozeti. Dar şeritte " — " öncesine kısalır ("güncel değil — Ctrl+Enter" →
    "güncel değil"); ipucu her zaman tam metin. Asgari genişlik kısa biçim kadardır."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._full = ""
        self._short = ""
        self.setContentsMargins(6, 1, 6, 1)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    def set_badge_text(self, text: str):
        self._full = text or ""
        self._short = self._full.split(" — ", 1)[0].strip() or self._full
        self.setToolTip(self._full)
        self.updateGeometry()
        self._fit()

    def full_text(self) -> str:
        return self._full

    def _w(self, text: str) -> int:
        m = self.contentsMargins()
        return self.fontMetrics().horizontalAdvance(text) + m.left() + m.right() + 2

    def _fit(self):
        shown = self._full if self._w(self._full) <= self.width() else self._short
        if self.text() != shown:
            self.setText(shown)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def sizeHint(self):
        return QSize(self._w(self._full), super().sizeHint().height())

    def minimumSizeHint(self):
        return QSize(self._w(self._short), super().minimumSizeHint().height())


class SectionHeader(QWidget):
    """Bölüm başlık şeridi: ``[başlık] [araç çubuğu] ……… [rozet] [istatistik]``.

    ``toolbar`` (QToolBar), ``title_label``, ``badge`` (QLabel) ve ``stats`` (StatsLabel)
    nitelikleri doğrudan kullanılabilir."""

    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        self._badge_role = "warn"
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        self.title_label = QLabel(title)
        f = QFont(self.title_label.font())
        f.setWeight(QFont.DemiBold)
        self.title_label.setFont(f)
        self.title_label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)

        self.toolbar = QToolBar()
        self.toolbar.setMovable(False)
        self.toolbar.setFloatable(False)
        self.toolbar.setIconSize(QSize(16, 16))
        self.toolbar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.toolbar.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

        self.badge = _Badge()
        self.badge.hide()

        self.stats = StatsLabel()
        self.stats.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        lay.addWidget(self.title_label)
        lay.addWidget(self.toolbar)
        lay.addWidget(self.badge)
        # Boşluğu istatistik alır (metni sağa yaslı). Boyut ipucu 0 sayıldığından eylemler önce
        # yer bulur; istatistik kalan genişliğe sığmazsa kısa biçime geçer.
        lay.addWidget(self.stats, 1)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        _restyle_on_theme_change(self, self._restyle)

    # ---- başlık
    def set_title(self, text: str):
        self.title_label.setText(text)

    def title(self) -> str:
        return self.title_label.text()

    # ---- eylemler
    def add_action(self, action) -> QToolButton:
        """Eylemi araç çubuğuna ekler; oluşan düğmeyi (en az 24 px yüksek) döndürür."""
        self.toolbar.addAction(action)
        btn = self.toolbar.widgetForAction(action)
        if isinstance(btn, QToolButton):
            btn.setMinimumHeight(BUTTON_MIN_H)
        return btn

    def add_actions(self, actions):
        """Sırayla ekler; listedeki ``None`` ayırıcıdır."""
        for a in actions:
            if a is None:
                self.add_separator()
            else:
                self.add_action(a)

    def add_separator(self):
        return self.toolbar.addSeparator()

    def add_widget(self, w):
        """Araç çubuğuna widget ekler (ör. onay kutusu); dönen QAction ile gizlenebilir."""
        return self.toolbar.addWidget(w)

    # ---- rozet
    def set_badge(self, text=None, role: str = "warn"):
        """Başlıktaki rozet (ör. "güncel değil — Ctrl+Enter"). ``None`` / boş metin gizler.

        ``role`` bir ön plan rolüdür (warn, err, link …); eşlenen zemin rolü varsa zemin olur."""
        self._badge_role = role
        if not text:
            self.badge.set_badge_text("")
            self.badge.hide()
            return
        self.badge.set_badge_text(text)
        self._restyle()
        self.badge.show()

    def badge_text(self) -> str:
        """Rozetin TAM metni (dar şeritte kısa biçim görünse de); gizliyse ""."""
        return self.badge.full_text() if not self.badge.isHidden() else ""

    def _restyle(self):
        role = self._badge_role
        bg = _BADGE_BG.get(role)
        css = f"color:{theme.css(role)}; border-radius:3px;"
        if bg:
            css += f" background-color:{theme.css(bg)};"
        else:
            css += f" border:1px solid {theme.css(role)};"
        _set_css(self.badge, css)


# ------------------------------------------------------------------ hata bandı
class ErrorBand(QFrame):
    """Çıktının üstündeki hata bandı (varsayılan gizli). İleti kırpılmaz: sarılır, en çok
    ~6 satır yüksekliğe büyür, fazlası kaydırılır. Metin seçilebilir; sağda "Hatayı kopyala"."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("errorBand")
        self._active = False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 4, 4, 4)
        lay.setSpacing(6)
        self.view = QTextEdit()
        self.view.setReadOnly(True)
        self.view.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.view.setFrameShape(QFrame.NoFrame)
        self.view.setLineWrapMode(QTextEdit.WidgetWidth)
        self.view.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.view.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.view.document().setDocumentMargin(2)
        self.copy_btn = QToolButton()
        self.copy_btn.setText("Hatayı kopyala")
        self.copy_btn.setToolTip("Hata metninin tamamını panoya kopyalar")
        self.copy_btn.setMinimumHeight(BUTTON_MIN_H)
        self.copy_btn.clicked.connect(self.copy_to_clipboard)
        lay.addWidget(self.view, 1)
        lay.addWidget(self.copy_btn, 0, Qt.AlignTop)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._restyle()
        _restyle_on_theme_change(self, self._restyle)
        self.hide()

    def _restyle(self):
        _set_css(self, "QFrame#errorBand { background-color:%s; border:1px solid %s; border-radius:4px; }"
                 % (theme.css("err_bg"), theme.css("err")))
        _set_css(self.view, "QTextEdit { background:transparent; color:%s; border:0px; }" % theme.css("err"))

    def show_error(self, message: str, hint: str = ""):
        """Bandı gösterir. ``hint`` verilirse iletinin altına "💡 İpucu: …" satırı eklenir."""
        text = message or ""
        if hint:
            text += f"\n\n💡 İpucu: {hint}"
        self._active = True
        self.view.setPlainText(text)
        self.show()
        self._fit_height()

    def clear(self):
        self._active = False
        self.view.clear()
        self.hide()

    def is_active(self) -> bool:
        return self._active

    def text(self) -> str:
        return self.view.toPlainText()

    def copy_to_clipboard(self):
        QApplication.clipboard().setText(self.text())

    def _fit_height(self):
        """Metin kutusu içerik kadar uzar; ERROR_MAX_LINES satırı aşarsa kaydırılır."""
        v = self.view
        doc = v.document()
        width = v.viewport().width()
        if width > 10:
            doc.setTextWidth(width)
        frame = 2 * v.frameWidth()
        line = v.fontMetrics().lineSpacing()
        cap = ERROR_MAX_LINES * line + 2 * doc.documentMargin() + frame
        want = int(doc.size().height() + 0.999) + frame
        h = max(line + frame, min(want, int(cap)))
        if v.height() != h or v.minimumHeight() != h:
            v.setFixedHeight(h)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._active:
            self._fit_height()

    def showEvent(self, e):
        super().showEvent(e)
        if self._active:
            QTimer.singleShot(0, self, self._fit_height)    # genişlik yerleşimden sonra kesinleşir


# ------------------------------------------------------------- çıktıda arama
_ASTRAL = re.compile("[\U00010000-\U0010FFFF]")


def _fold(s: str) -> str:
    """Uzunluğu koruyan katlama: büyük/küçük harf ve Türkçe İ/I/ı yok sayılır
    ('İ' = 'I' = 'ı' = 'i'). Konumlar özgün metinle birebir eşleşir."""
    t = s.replace("İ", "i").replace("I", "i").replace("ı", "i").lower()
    if len(t) == len(s):
        return t
    return "".join(c if len(lc := c.lower()) != 1 else lc
                   for c in s.replace("İ", "i").replace("I", "i").replace("ı", "i"))


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    """a ile b'nin karışımı (t = a'nın payı)."""
    return QColor(round(a.red() * t + b.red() * (1 - t)),
                  round(a.green() * t + b.green() * (1 - t)),
                  round(a.blue() * t + b.blue() * (1 - t)))


def find_colors(dark: bool | None = None):
    """Arama vurgusu renkleri: (tüm eşleşme zemini, metni, etkin eşleşme zemini, metni).

    Tüm eşleşmeler: ``warn`` rolünün tema zeminiyle karışımı + tema metni; etkin eşleşme:
    ``warn`` zemini üzerinde tema zemini rengi (iki temada da ≥ 4.5:1, test edilir)."""
    if dark is None:
        dark = theme.is_dark()
    mode = "dark" if dark else "light"
    base = QColor(theme.BACKGROUNDS[mode][0])
    warn = theme.color("warn", dark)
    all_bg = _mix(warn, base, 0.35 if dark else 0.3)
    return all_bg, QColor(theme.TEXT[mode]), warn, base


class _Matches:
    """Katlanmış metinde eşleşme konumları (Python dizini) ↔ belge konumu (UTF-16) eşlemesi."""

    def __init__(self, text: str):
        self.hay = _fold(text)
        self.astral = [m.start() for m in _ASTRAL.finditer(text)]

    def to_doc(self, i: int) -> int:
        return i + bisect.bisect_left(self.astral, i) if self.astral else i

    def from_doc(self, d: int) -> int:
        if not self.astral:
            return d
        # k. astral karakterin belge konumu astral[k] + k
        lo, hi = 0, len(self.astral)
        while lo < hi:
            mid = (lo + hi) // 2
            if self.astral[mid] + mid < d:
                lo = mid + 1
            else:
                hi = mid
        return d - lo


class FindBar(QWidget):
    """Bir metin kutusunda arama satırı: ``[kutu] [◂] [▸] [3/17] [✕]`` (varsayılan gizli).

    Büyük/küçük harf ve Türkçe İ/ı duyarsız; tüm eşleşmeler ``setExtraSelections`` ile vurgulanır
    (en çok ``MAX_HIGHLIGHT``; aşılırsa sayaç "1/2000+" gösterir, ipucunda toplam yazar).
    Kutuda Enter = sonraki, Shift+Enter = önceki, Esc = kapat. F3 / Shift+F3 yalnız çubuk açıkken,
    çubukta ya da hedef kutuda odak varken çalışır (``Qt.WidgetWithChildrenShortcut``)."""

    def __init__(self, target, parent=None):
        super().__init__(parent)
        self.target = target
        self._needle = ""
        self._m = None              # _Matches (hedef metni değişince yeniden kurulur)
        self._dirty = True
        self._positions = []        # ilk MAX_HIGHLIGHT eşleşmenin Python dizinleri
        self._total = 0
        self._index = 0             # 1 tabanlı etkin eşleşme; yoksa 0
        self._cur = -1              # etkin eşleşmenin Python dizini
        self._sels = []
        self._open = False          # open() ile açık; close_bar() ile kapalı
        self._overlaps = False
        self._anchor = 0            # yeni arama bu belge konumundan sonraki ilk eşleşmeden başlar
        self._own_sel = None        # hedefte aramanın seçtiği eşleşme: (başı, sonu, katlanmış metin)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(4)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Çıktıda ara")
        self.edit.setClearButtonEnabled(True)
        self.edit.setMinimumWidth(80)
        self.edit.installEventFilter(self)
        self.prev_btn = self._button("◂", "Önceki eşleşme (Shift+F3 · Shift+Enter)", self.find_prev)
        self.next_btn = self._button("▸", "Sonraki eşleşme (F3 · Enter)", self.find_next)
        self.counter = QLabel()
        self.counter.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.counter.setMinimumWidth(self.counter.fontMetrics().horizontalAdvance("99/99") + 4)
        self.counter.setAlignment(Qt.AlignCenter)
        self.close_btn = self._button("✕", "Aramayı kapat (Esc)", self.close_bar)
        lay.addWidget(self.edit, 1)
        lay.addWidget(self.prev_btn)
        lay.addWidget(self.next_btn)
        lay.addWidget(self.counter)
        lay.addWidget(self.close_btn)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._search_now)
        self.edit.textChanged.connect(self._on_needle_changed)
        target.textChanged.connect(self._on_target_changed)

        self._shortcuts = []
        for owner in (self, target):
            for key, slot in (("F3", self.find_next), ("Shift+F3", self.find_prev)):
                sc = QShortcut(QKeySequence(key), owner)
                sc.setContext(Qt.WidgetWithChildrenShortcut)
                sc.activated.connect(slot)
                sc.setEnabled(False)
                self._shortcuts.append(sc)
        self._restyle()
        _restyle_on_theme_change(self, self._on_theme)
        self.hide()

    def _button(self, text, tip, slot):
        b = QToolButton()
        b.setText(text)
        b.setToolTip(tip)
        b.setAutoRaise(True)
        b.setMinimumSize(BUTTON_MIN_H, BUTTON_MIN_H)
        b.clicked.connect(slot)
        return b

    # ---- genel arayüz
    def shortcuts(self) -> list:
        """F3 / Shift+F3 kısayolları (çubuk ve hedef için birer çift)."""
        return list(self._shortcuts)

    def open(self):
        """Çubuğu gösterir, hedefteki (tek satırlık) seçimi kutuya alır, kutuyu odaklar."""
        cur = self.target.textCursor()
        self._anchor = cur.selectionStart()
        sel = cur.selectedText() if cur.hasSelection() else ""
        was_open = self._open
        self._open = True
        self.show()
        for sc in self._shortcuts:
            sc.setEnabled(True)
        if sel and " " not in sel and " " not in sel:
            if self.edit.text() != sel:
                self.edit.setText(sel)              # textChanged → arama zamanlanır
            else:                                   # aynı metin: textChanged gelmez
                self._schedule(0)
        elif not was_open and self._needle:
            self._dirty = True
            self._schedule(0)
        self.edit.selectAll()
        self.edit.setFocus(Qt.ShortcutFocusReason)

    def close_bar(self):
        """Çubuğu gizler, vurguları kaldırır ve odağı hedefe verir.

        Hedefte aramanın kendi seçtiği etkin eşleşme hâlâ seçiliyse seçim kaldırılır (imleç
        eşleşmenin sonunda kalır); kullanıcının kendi yaptığı seçime dokunulmaz."""
        self._open = False
        self._timer.stop()
        for sc in self._shortcuts:
            sc.setEnabled(False)
        had_focus = self.isAncestorOf(QApplication.focusWidget()) if QApplication.focusWidget() else False
        self.hide()
        self._release_own_selection()
        self._clear_results()
        if had_focus:
            self.target.setFocus(Qt.OtherFocusReason)

    def _release_own_selection(self):
        own, self._own_sel = self._own_sel, None
        if own is None:
            return
        cur = self.target.textCursor()
        if (cur.hasSelection() and (cur.selectionStart(), cur.selectionEnd()) == own[:2]
                and _fold(cur.selectedText()) == own[2]):
            cur.clearSelection()
            self.target.setTextCursor(cur)

    def find_next(self):
        self._flush()
        if not self._total:
            return
        p = self._m.hay.find(self._needle, self._cur + len(self._needle)) if self._cur >= 0 else -1
        if p == -1:
            self._go(self._positions[0], 1)
        else:
            self._go(p, self._index + 1)

    def find_prev(self):
        self._flush()
        if not self._total:
            return
        if self._index <= 1:                                   # baştan sona sar
            self._go(self._chain_prev(len(self._m.hay)), self._total)
        elif self._index - 1 <= len(self._positions):
            self._go(self._positions[self._index - 2], self._index - 1)
        else:                                                  # vurgu sınırının ötesi
            self._go(self._chain_prev(self._cur), self._index - 1)

    def count(self) -> int:
        """Toplam eşleşme sayısı (bekleyen arama varsa önce tamamlanır)."""
        self._flush()
        return self._total

    def current_index(self) -> int:
        """Etkin eşleşmenin 1 tabanlı sırası; eşleşme yoksa 0."""
        self._flush()
        return self._index

    def search_pending(self) -> bool:
        return self._timer.isActive()

    def is_open(self) -> bool:
        """open() ile açılıp close_bar() ile kapanmadı mı (üst pencere görünmese de)."""
        return self._open

    def hideEvent(self, e):
        # Üst bölme gizlenince (ör. sekme değişti) değil, yalnız doğrudan hide() ile kapanır
        super().hideEvent(e)
        if self._open and self.isHidden():
            self.close_bar()

    # ---- olaylar
    def eventFilter(self, obj, ev):
        if obj is self.edit:
            t = ev.type()
            if t in (QEvent.ShortcutOverride, QEvent.KeyPress):
                key = ev.key()
                mods = ev.modifiers() & ~Qt.KeypadModifier
                # Yalnız düz Esc, Enter ve Shift+Enter kutuda kalır; Ctrl+Enter gibi değiştiricili
                # tuşlar pencere kısayollarına (Çalıştır, adım ekle) ulaşır.
                if key == Qt.Key_Escape:
                    mine = mods == Qt.NoModifier
                else:
                    mine = key in (Qt.Key_Return, Qt.Key_Enter) and mods in (Qt.NoModifier,
                                                                             Qt.ShiftModifier)
                if mine:
                    if t == QEvent.ShortcutOverride:
                        ev.accept()                  # pencere kısayolu (ör. Esc) kutudan çalmasın
                        return True
                    if key == Qt.Key_Escape:
                        self.close_bar()
                    elif ev.modifiers() & Qt.ShiftModifier:
                        self.find_prev()
                    else:
                        self.find_next()
                    return True
        return super().eventFilter(obj, ev)

    def _on_needle_changed(self, text):
        self._needle = _fold(text)
        n = len(self._needle)
        # Desen kendisiyle örtüşebilir mi ("aa", "abab")? Örtüşemiyorsa rfind zincirle uyumludur.
        self._overlaps = any(self._needle[:k] == self._needle[-k:] for k in range(1, n))
        self._schedule()

    def _on_target_changed(self):
        self._dirty = True
        if self._open and self._needle:
            if self._cur >= 0 and self._m is not None:
                self._anchor = self._m.to_doc(self._cur)
            self._schedule()
        elif self._sels or self._total:
            self._clear_results()

    def _schedule(self, delay=None):
        if delay is None:
            big = self.target.document().characterCount() > BIG_TEXT
            delay = SEARCH_DELAY_BIG_MS if big else SEARCH_DELAY_MS
        self._timer.start(delay)

    def _flush(self):
        if self._timer.isActive():
            self._timer.stop()
            self._search_now()

    # ---- arama
    def _clear_results(self):
        self._positions = []
        self._total = 0
        self._index = 0
        self._cur = -1
        self._sels = []
        self.target.setExtraSelections([])
        self._update_counter()

    def _search_now(self):
        if not self._open or not self._needle:
            self._clear_results()
            return
        if self._dirty or self._m is None:
            self._m = _Matches(self.target.document().toPlainText())
            self._dirty = False
        hay, needle, n = self._m.hay, self._needle, len(self._needle)
        pos, p = [], hay.find(needle)
        while p != -1 and len(pos) < MAX_HIGHLIGHT:
            pos.append(p)
            p = hay.find(needle, p + n)
        self._positions = pos
        self._total = hay.count(needle) if p != -1 else len(pos)
        if not pos:
            self._index, self._cur = 0, -1
            self._sels = []
            self.target.setExtraSelections([])
            self._update_counter()
            return
        self._index, self._cur = 0, -1
        self._build_selections()
        # Etkin eşleşme: çapadan (seçimin başı / önceki etkin eşleşme) sonraki ilk eşleşme
        anchor = self._m.from_doc(self._anchor)
        i = bisect.bisect_left(pos, anchor)
        if i < len(pos):
            self._go(pos[i], i + 1)
        elif self._total > len(pos) and (q := self._chain_next(anchor)) != -1:
            self._go(q, len(pos) + 1 + hay.count(needle, pos[-1] + n, q))
        else:
            self._go(pos[0], 1)

    # Eşleşmeler baştan, örtüşmeden (str.find / str.count gibi) sayılır: bu "zincir"dir.
    # Vurgu sınırının ötesinde konum listesi tutulmaz; zincir gerektiğinde metinden bulunur.
    def _chain_next(self, x: int) -> int:
        """Zincirde ``x`` ya da sonrasında başlayan ilk eşleşme (yoksa -1); x > son vurgu."""
        hay, needle, n = self._m.hay, self._needle, len(self._needle)
        if not self._overlaps:
            return hay.find(needle, x)
        p = self._positions[-1]
        while p != -1 and p < x:
            p = hay.find(needle, p + n)
        return p

    def _chain_prev(self, x: int) -> int:
        """Zincirde ``x``'ten önce başlayan son eşleşme; x > ilk eşleşme."""
        hay, needle, n = self._m.hay, self._needle, len(self._needle)
        if x <= self._positions[-1] or self._total <= len(self._positions):
            return self._positions[max(0, bisect.bisect_left(self._positions, x) - 1)]
        if not self._overlaps:
            # örtüşemeyen desende önceki eşleşme x'ten önce biter
            return hay.rfind(needle, 0, x if x < len(hay) else len(hay))
        p = prev = self._positions[-1]
        while p != -1 and p < x:
            prev, p = p, hay.find(needle, p + n)
        return prev

    def _formats(self):
        all_bg, all_fg, act_bg, act_fg = find_colors()
        f_all, f_act = QTextCharFormat(), QTextCharFormat()
        f_all.setBackground(all_bg)
        f_all.setForeground(all_fg)
        f_act.setBackground(act_bg)
        f_act.setForeground(act_fg)
        return f_all, f_act

    def _build_selections(self):
        f_all, _ = self._formats()
        doc = self.target.document()
        n = len(self._needle)
        sels = []
        for p in self._positions:
            c = QTextCursor(doc)
            c.setPosition(self._m.to_doc(p))
            c.setPosition(self._m.to_doc(p + n), QTextCursor.KeepAnchor)
            s = QTextEdit.ExtraSelection()
            s.cursor = c
            s.format = f_all
            sels.append(s)
        self._sels = sels

    def _go(self, p: int, index: int):
        """``p`` (Python dizini) konumundaki eşleşmeyi etkin yapar: vurgu + hedefte seçim."""
        f_all, f_act = self._formats()
        if 0 < self._index <= len(self._sels):
            self._sels[self._index - 1].format = f_all
        self._cur, self._index = p, index
        if 0 < index <= len(self._sels):
            self._sels[index - 1].format = f_act
        n = len(self._needle)
        c = QTextCursor(self.target.document())
        c.setPosition(self._m.to_doc(p))
        c.setPosition(self._m.to_doc(p + n), QTextCursor.KeepAnchor)
        extra = list(self._sels)
        if index > len(self._sels):                  # vurgu sınırının ötesindeki etkin eşleşme
            s = QTextEdit.ExtraSelection()
            s.cursor = QTextCursor(c)
            s.format = f_act
            extra.append(s)
        self.target.setExtraSelections(extra)
        self.target.setTextCursor(c)                 # görünür alana kaydırır; Ctrl+C eşleşmeyi alır
        self._own_sel = (c.selectionStart(), c.selectionEnd(), self._needle)
        self._update_counter()

    def _update_counter(self):
        lab = self.counter
        if not self._needle or not self._open:
            lab.setText("")
            lab.setToolTip("")
        elif not self._total:
            lab.setText("0/0")
            lab.setToolTip("Eşleşme yok")
        elif self._total > MAX_HIGHLIGHT:
            lab.setText(f"{self._index}/{MAX_HIGHLIGHT}+")
            lab.setToolTip(f"Toplam {self._total} eşleşme; vurgu ilk {MAX_HIGHLIGHT} eşleşmeyle sınırlı")
        else:
            lab.setText(f"{self._index}/{self._total}")
            lab.setToolTip(f"{self._total} eşleşme")
        self._restyle()

    def _restyle(self):
        role = "err" if (self._needle and self._open and not self._total) else "muted"
        _set_css(self.counter, f"color:{theme.css(role)};")

    def _on_theme(self):
        self._restyle()
        if self._sels or self._index:
            f_all, f_act = self._formats()
            for i, s in enumerate(self._sels):
                s.format = f_act if i == self._index - 1 else f_all
            extra = list(self._sels)
            if self._index > len(self._sels):
                c = QTextCursor(self.target.document())
                c.setPosition(self._m.to_doc(self._cur))
                c.setPosition(self._m.to_doc(self._cur + len(self._needle)), QTextCursor.KeepAnchor)
                s = QTextEdit.ExtraSelection()
                s.cursor = c
                s.format = f_act
                extra.append(s)
            self.target.setExtraSelections(extra)


# ----------------------------------------------------------------- seçim özeti
def selection_summary(text_edit) -> str:
    """Seçim varsa "seçim: 12 kr" (karakter sayısı; emoji tek karakter), yoksa ""."""
    cur = text_edit.textCursor()
    if not cur.hasSelection():
        return ""
    return f"seçim: {len(cur.selectedText())} kr"
