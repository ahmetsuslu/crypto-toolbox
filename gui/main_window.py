"""Ana pencere: araç ağacı + girdi/parametre/çıktı panelleri."""
from __future__ import annotations

import base64
import builtins
import datetime
import hashlib
import html
import json
import os
import re
import unicodedata
from collections import Counter
from pathlib import Path

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTreeWidget,
    QTreeWidgetItem, QPlainTextEdit, QTextEdit, QLineEdit, QLabel,
    QScrollArea, QGroupBox, QCheckBox, QApplication, QDockWidget,
    QHeaderView, QComboBox, QMenu, QToolBar, QToolButton,
    QSizePolicy, QFrame, QAbstractSpinBox, QLayout, QAbstractItemView, QDialog,
    QDialogButtonBox, QListWidget, QListWidgetItem, QToolTip,
    QStyledItemDelegate, QRadioButton, QAbstractButton, QStyle,
)
from PySide6.QtWidgets import QMessageBox
from PySide6.QtCore import (Qt, QTimer, QUrl, QByteArray, QEvent,
                            QSize, QDataStream, QPoint, QObject, Signal)
from PySide6.QtGui import (QFont, QDesktopServices, QAction, QActionGroup, QIcon, QTextCursor,
                           QKeySequence, QPalette, QTextDocument, QFontMetrics)

from core.appdirs import portable_home
from core.operation import key_param
from core.ops import build_registry
from core.ops.textops import ConstantTextOp
from core.ops.transform import BinaryToTextOp
from core.version import APP_VERSION
from . import recipe_engine as engine
from . import fonts, icons, strings, theme
from .compare import CompareWindow, cell_text
from .param_panel import ParamPanel, MENU_LINKED, MENU_UNLINKED, _chain_icon
from .section import SectionHeader, ErrorBand, FindBar, selection_summary
from .pinboard import PinboardPanel
from .quick_add import QuickAdd
from .settings import settings as _app_settings
from .spiral_view import SpiralView
from .tool_list import (PlusDelegate, ViewSwitch, FoldCompleter, FAVORITE_ROLE, resolve_tool,
                        category_hit, fold as _tool_fold)
from .updater import UpdateChecker, RELEASES_URL, REPO_URL
from . import updater as _updater
from core import rawbytes as _raw
from . import rawfont as _rawfont
from .rich_output import RichOutput
from .brute import BruteForceDialog
from .flow import FlowDialog
from .magic_worker import MagicWorker, MagicStrip, MagicCrumb, stop_worker


# ★ GSMG — favori araçların İLK varsayılan listesi. Kullanıcı ağaçta sağ-tıkla
# ekleyip çıkarabilir; seçimi QSettings'te "favorites" altında kalıcıdır.
GSMG_TOOLS = [
    "★ Otomatik analiz (Magic)",
    "OpenSSL AES (enc -pass)", "AES",
    "Beaufort", "Vigenère", "Bifid", "Hill", "Playfair", "ADFGVX",
    "Straddling checkerboard",
    "Spiral kodlama", "Taban / hex çevirici", "Süzme / ayrıştırma (her N'inci)",
    "★ Harf→rakam→büyük tamsayı→bayt (tek adım)", "Harf ↔ rakam eşlemesi",
    "İki sembollü ikili (a/b → metin)", "Büyük tamsayı ↔ bayt",
    "SHA-256", "MD5", "Hash (tüm algoritmalar)", "HMAC",
    "Base64", "Base58 (Bitcoin)", "Base16 / Hex", "A1Z26",
    "XOR (anahtarlı)",
    "Index of Coincidence", "Frekans analizi", "İngilizce skoru (χ²)",
]


#: QWidget'ın azami boyutu (Qt'nin QWIDGETSIZE_MAX'ı: sınırsız)
_WIDGETSIZE_MAX = (1 << 24) - 1


def _fold(s: str) -> str:
    """Arama için katlama: büyük/küçük harf, Türkçe İ/I/ı ve aksanlar yok sayılır
    ('İkili' = 'ikili' = 'IKILI', 'Vigenère' = 'vigenere', 'Kırp' = 'kirp'). Kural araç
    listesiyle ortaktır (gui.tool_list.fold)."""
    return _tool_fold(s)


#: Reçete ağacının "Adım" sütununda değeri tam yazılan parametrenin en uzun boyu (karakter);
#: daha uzun değer ``ad=⟨N kr⟩`` belirteciyle gösterilir, tamamı ipucunda ve formdadır
_PARAM_SHOWN_MAX = 32


def _display_name(name: str) -> str:
    """Araç adının gösterimi: baştaki "★ " öneki yalnız ekranda ayıklanır (kayıt adı aynı)."""
    return name[2:] if name.startswith("★ ") else name


class _PlusDelegate(PlusDelegate):
    """Araç listesindeki `+`: ipucu ekleme hedefini adıyla söyler ("«Atbash» altına ekle")."""

    tip = "Kök adım olarak ekle"

    def helpEvent(self, event, view, option, index):
        if event.type() == QEvent.ToolTip and index.column() == 1 and self.tool_name(index):
            QToolTip.showText(event.globalPos(), self.tip, view)
            return True
        return super().helpEvent(event, view, option, index)


class _CheckAccent(QObject):
    """Onay kutusu / seçim düğmesi işaretinin okunurluğu. Windows platformu, sistemden farklı
    zorlanan koyu renk düzeninde (açık sistemde Görünüm > Tema > Koyu) etkin olmayan pencerenin
    vurgu rengini pencere zemininin rengi yapıyor: işaretli kutu zeminde kaybolur. Vurgusu
    zeminden ayırt edilemeyen kutuya etkin grubun (o da okunmazsa uygulamanın / bağlantı rolünün)
    vurgu rengi verilir; yalnız bu rol. Uygulama düzeyinde süzgeçtir: sonradan açılan pencerelerdeki
    kutular da düzelir. Uygulama paleti değişince ``app_palette_changed`` (bir tur sonra) yayılır."""

    app_palette_changed = Signal()

    _FIXED = "_accentFixed"
    _MIN_CONTRAST = 1.5
    _GROUPS = (QPalette.Active, QPalette.Inactive)

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Polish and isinstance(obj, (QCheckBox, QRadioButton)):
            self.fix(obj)
        elif t == QEvent.ApplicationPaletteChange and obj is QApplication.instance():
            QTimer.singleShot(0, self, self.app_palette_changed.emit)
        return False

    @classmethod
    def _readable(cls, pal, group):
        return theme.contrast(pal.color(group, QPalette.Accent),
                              pal.color(group, QPalette.Window)) >= cls._MIN_CONTRAST

    @classmethod
    def fix(cls, w):
        pal = w.palette()
        if all(cls._readable(pal, g) for g in cls._GROUPS):
            return
        if cls._readable(pal, QPalette.Active):
            good = pal.color(QPalette.Active, QPalette.Accent)
        else:
            good = QApplication.palette().color(QPalette.Accent)
            if theme.contrast(good, pal.color(QPalette.Window)) < cls._MIN_CONTRAST:
                good = theme.color("link")
        own = QPalette()                  # yalnız vurgu rolü açık; diğerleri temayı izler
        for g in cls._GROUPS:
            own.setColor(g, QPalette.Accent, good)
        w.setPalette(own)
        w.setProperty(cls._FIXED, True)

    @classmethod
    def refresh(cls):
        for w in QApplication.allWidgets():
            if isinstance(w, (QCheckBox, QRadioButton)):
                if w.property(cls._FIXED):
                    w.setPalette(QPalette())
                    w.setProperty(cls._FIXED, False)
                cls.fix(w)


class _ClipCellDelegate(QStyledItemDelegate):
    """Reçete ağacının "Adım" sütunu: kesmesiz (ElideNone) metin hücre sınırında kırpılır; sütun
    içerikten darken (görünür alanın %60'ı) metin yandaki "Çıktı" hücresinin üstüne taşmaz.
    Tam metin ipucunda; sütun sürüklenerek genişletilebilir."""

    def paint(self, painter, option, index):
        painter.save()
        painter.setClipRect(option.rect)
        super().paint(painter, option, index)
        painter.restore()


class _MonoCellDelegate(QStyledItemDelegate):
    """Reçete ağacının "Çıktı" sütunu: boyut ipucu eş aralıklı yazının karakter sayısından
    hesaplanır (geniş Doğu Asya karakteri iki hücre). Metin düzeni kurulmaz: 4 096 karakterlik
    hücrelerde hızlıdır ve sonuçtaki seyrek karakterler için yazı tipi taraması yapılmaz."""

    def sizeHint(self, option, index):
        text = index.data(Qt.DisplayRole) or ""
        f = index.data(Qt.FontRole)
        fm = QFontMetrics(f if isinstance(f, QFont) else option.font)
        if text.isascii():
            cells = len(text)
        else:
            cells = sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)
        return QSize(fm.horizontalAdvance("0") * cells + 10, fm.height() + 2)


class _FitLabel(QLabel):
    """Dar alanda kısa biçime geçen tek satırlık arayüz etiketi (araç başlığı ve açıklaması,
    ekleme hedefi). Tam metin text() ve ipucunda durur; ekranda sığan kadarı gösterilir: sözcük
    sınırında kesilip ' …' eklenir. Asgari genişlik dayatmaz. Yalnız arayüz metni içindir;
    veri kısaltmaz."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._full = ""
        sp = self.sizePolicy()
        sp.setHorizontalPolicy(QSizePolicy.Ignored)
        self.setSizePolicy(sp)

    def setText(self, text):
        self._full = text or ""
        self.setToolTip(self._full)
        self._refit()

    def text(self):
        """Tam metin (ekranda kısa biçimi görünüyor olabilir: shown_text)."""
        return self._full

    def shown_text(self):
        return super().text()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._refit()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() in (QEvent.FontChange, QEvent.StyleChange):
            self._refit()

    def _fits(self, s, width):
        return self.fontMetrics().horizontalAdvance(s) <= width

    def _refit(self):
        full = self._full
        width = self.contentsRect().width()
        shown = full
        if full and width > 0 and not self._fits(full, width):
            words = full.split(" ")
            lo, hi = 0, len(words) - 1          # sığan en çok sözcük (ikili arama)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if self._fits(" ".join(words[:mid]) + " …", width):
                    lo = mid
                else:
                    hi = mid - 1
            shown = " ".join(words[:max(lo, 1)]) + " …"
        if super().text() != shown:
            super().setText(shown)

    def copy_full(self):
        """Tam metni panoya kopyalar (ekranda kısa biçimi görünüyor olabilir)."""
        QApplication.clipboard().setText(self._full)

    def context_menu(self):
        """Sağ tık menüsü: seçimi kopyala + tam metni kopyala (ekranda görünen ve fareyle
        seçilebilen kısım dar alanda kısa biçimdir; tam metne buradan ulaşılır)."""
        m = QMenu(self)
        sel = self.selectedText()
        a = m.addAction("Seçimi kopyala")
        a.setEnabled(bool(sel))
        a.triggered.connect(lambda: QApplication.clipboard().setText(sel))
        full = m.addAction("Tam metni kopyala")
        full.setEnabled(bool(self._full))
        full.triggered.connect(self.copy_full)
        return m

    def contextMenuEvent(self, e):
        self.context_menu().exec(e.globalPos())


class _NoteLabel(QLabel):
    """Bağlantıyla başlayan tek satırlık not (bağlam şeridindeki satır içi not).

    Bağlantı her zaman tam görünür; sığmayan açıklayıcı kuyruk sözcük sınırında ' …' ile kısalır
    (kesildiği belli olur). text() ve plain_text() tam notu, shown_text() ekrandakini verir; tam
    metin ipucunda ve sağ tık menüsündedir. Klavye: Tab ile gelince bağlantı odaklanır (vurgulu
    görünür), Enter / Boşluk bağlantıyı çalıştırır. Asgari genişlik dayatmaz. Yalnız arayüz
    metnidir; veri kısaltmaz."""

    _KEYS = (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._href = self._link = self._tail = self._color = self._extra = ""
        self.setTextFormat(Qt.RichText)
        self.setTextInteractionFlags(Qt.LinksAccessibleByMouse | Qt.LinksAccessibleByKeyboard)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def set_note(self, href, link, tail, color, tip, extra=""):
        """Notu yazar: bağlantı metni + açıklayıcı kuyruk. extra: notun yanında gizlenen ek
        metin (ör. araç açıklaması); ipucunda ve sağ tık menüsünde durur."""
        self._href, self._link, self._tail, self._color, self._extra = (
            href, link, tail, color, extra or "")
        self.setToolTip(tip + (f"\n\n{self._extra}" if self._extra else ""))
        self._refit()

    def _html(self, tail):
        return (f"<a href=\"{html.escape(self._href)}\" style=\"color:{self._color};\">"
                f"{html.escape(self._link)}</a>{html.escape(tail)}")

    def text(self):
        """Tam not (zengin metin); ekranda kısa biçimi görünüyor olabilir: shown_text."""
        return self._html(self._tail) if self._href else ""

    def plain_text(self):
        return self._link + self._tail

    def shown_text(self):
        """Ekranda görünen not (düz metin)."""
        doc = QTextDocument()
        doc.setHtml(super().text())
        return doc.toPlainText()

    @staticmethod
    def _cuts(tail):
        """Kesilebilecek boşlukların konumları: sözcük sınırları; yalnız simgeden oluşan parça
        ("=", "—") iki komşusuna yapışıktır ("Girdi = …" gibi yarım ifade kalmaz)."""
        def symbol(tok):
            return bool(tok) and not any(c.isalnum() for c in tok)
        out = []
        for i, c in enumerate(tail):
            if c != " " or i == 0:
                continue
            before = tail[:i].rsplit(" ", 1)[-1]
            after = tail[i + 1:].split(" ", 1)[0]
            if not symbol(before) and not symbol(after):
                out.append(i)
        return out

    def _refit(self):
        if not self._href:
            if super().text():
                super().setText("")
            return
        tail = self._tail
        fm = self.fontMetrics()
        room = self.contentsRect().width() - fm.horizontalAdvance(self._link) - 2
        if self.width() > 0 and fm.horizontalAdvance(tail) > room:
            cuts = self._cuts(tail)
            lo, hi, best = 0, len(cuts) - 1, None     # sığan en uzun baş (ikili arama)
            while lo <= hi:
                mid = (lo + hi) // 2
                if fm.horizontalAdvance(tail[:cuts[mid]] + " …") <= room:
                    best, lo = mid, mid + 1
                else:
                    hi = mid - 1
            tail = tail[:cuts[best]] + " …" if best is not None else " …"
        shown = self._html(tail)
        if super().text() != shown:
            super().setText(shown)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._refit()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() in (QEvent.FontChange, QEvent.StyleChange):
            self._refit()

    def focusInEvent(self, e):
        super().focusInEvent(e)
        # Tab / Shift+Tab ile gelince bağlantının kendisi odaklanır (vurgulu): etiket boş bir
        # sekme durağı olmaz. Tek bağlantı var; ileri arama onu her iki yönden de bulur.
        if self._href and e.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason):
            QLabel.focusNextPrevChild(self, True)

    def focusNextPrevChild(self, next):
        # QLabel Tab/Shift+Tab'ı önce kendi bağlantıları arasında gezinmek için kullanır; tek
        # bağlantı olduğundan geri yönde odak etikette takılırdı. Odak her iki yönde de çıkar.
        return QWidget.focusNextPrevChild(self, next)

    def keyPressEvent(self, e):
        if self._href and e.key() in self._KEYS and not e.modifiers() & ~Qt.KeypadModifier:
            e.accept()
            self.linkActivated.emit(self._href)
            return
        super().keyPressEvent(e)

    def context_menu(self):
        """Sağ tık menüsü: notun ve (varsa) gizlenen ek metnin tamamını kopyala."""
        m = QMenu(self)
        a = m.addAction(self._link)
        a.triggered.connect(lambda: self.linkActivated.emit(self._href))
        m.addSeparator()
        full = m.addAction("Tam metni kopyala")
        full.triggered.connect(lambda: QApplication.clipboard().setText(self.plain_text()))
        if self._extra:
            ex = m.addAction("Araç açıklamasını kopyala")
            ex.triggered.connect(lambda: QApplication.clipboard().setText(self._extra))
        return m

    def contextMenuEvent(self, e):
        self.context_menu().exec(e.globalPos())


class _Crumbs(QWidget):
    """Kırıntı yolu: "Reçete › ROT13 › Atbash". Her adım düz bir düğmedir (eylemi tetiklenince
    o adım seçilir); baş ("Reçete") ve ayırıcılar soluk etikettir. Sığmayınca BAŞTAN kısalır:
    önce baş, sonra ilk adımlar soldaki "…" menüsüne gider; seçili (son) adım her zaman
    görünür. Asgari genişlik dayatmaz (pencerenin asgarisini büyütmez). actions(): baş,
    ayırıcı ve adım eylemleri sırayla."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self._lay = lay
        self.more_btn = QToolButton(self)
        self.more_btn.setObjectName("crumbMore")
        self.more_btn.setText("…")
        self.more_btn.setAutoRaise(True)
        self.more_btn.setPopupMode(QToolButton.InstantPopup)
        self.more_btn.setToolTip("Sığmayan adımlar")
        self.more_btn.setStyleSheet("QToolButton#crumbMore::menu-indicator { image: none; }")
        self.more_menu = QMenu(self.more_btn)
        self.more_btn.setMenu(self.more_menu)
        self.more_btn.setVisible(False)
        lay.addWidget(self.more_btn)
        lay.addStretch(1)
        self._head = None
        self._segs = []                 # [(ayırıcı etiketi, adım düğmesi, eylem)]
        self._muted = ""

    def set_muted(self, css_color):
        self._muted = css_color
        for lbl in self._labels():
            lbl.setStyleSheet(f"color:{css_color};")

    def _labels(self):
        return ([self._head] if self._head is not None else []) + [s for s, _b, _a in self._segs]

    def _label(self, text):
        lbl = QLabel(text, self)
        lbl.setStyleSheet(f"color:{self._muted};" if self._muted else "")
        lbl.setContentsMargins(3, 0, 3, 0)
        return lbl

    def set_path(self, head_text, steps):
        """Yolu yeniden kurar: steps = [(metin, ipucu, tıklanınca çağrılacak işlev)]; son adım
        kalın. Oluşturulan adım eylemlerini sırayla döndürür."""
        for a in self.actions():
            self.removeAction(a)
            a.deleteLater()
        for w in self._labels() + [b for _s, b, _a in self._segs]:
            self._lay.removeWidget(w)
            w.hide()
            w.deleteLater()
        self.more_menu.clear()
        self._head, self._segs = None, []
        head_act = QAction(head_text, self)
        self.addAction(head_act)
        self._head = self._label(head_text)
        self._lay.insertWidget(self._lay.count() - 1, self._head)
        out = []
        for i, (text, tip, slot) in enumerate(steps):
            sep_act = QAction("›", self)
            self.addAction(sep_act)
            act = QAction(text, self)
            act.setToolTip(tip)
            btn = QToolButton(self)
            btn.setAutoRaise(True)
            btn.setToolButtonStyle(Qt.ToolButtonTextOnly)
            if i == len(steps) - 1:
                f = act.font(); f.setBold(True); act.setFont(f)
            btn.setDefaultAction(act)
            btn.setFont(act.font())
            act.triggered.connect(lambda _c=False, s=slot: s())
            self.addAction(act)
            sep = self._label("›")
            self._lay.insertWidget(self._lay.count() - 1, sep)
            self._lay.insertWidget(self._lay.count() - 1, btn)
            self._segs.append((sep, btn, act))
            out.append(act)
        self.updateGeometry()
        self._relayout()
        return out

    def button_for(self, act):
        return next((b for _s, b, a in self._segs if a is act), None)

    def _relayout(self):
        """Sığan kırıntıları gösterir; sığmayan BAŞTAKİLER "…" menüsüne gider."""
        if not self._segs:
            self.more_btn.setVisible(False)
            return
        avail = self.width()
        widths = []
        for sep, btn, act in self._segs:
            btn.setText(act.text().replace("&", "&&"))      # kısaltılmışsa tam ada dön
            widths.append(sep.sizeHint().width() + btn.sizeHint().width())
        head_w = self._head.sizeHint().width()
        clipped = head_w + sum(widths) > avail
        bare = False                    # en dar hâl: yalnız son adım ("…" ve ayırıcısı da yok)
        first = 0
        if clipped:
            used, keep = self.more_btn.sizeHint().width(), 0
            for w in reversed(widths):
                if keep and used + w > avail:
                    break
                used += w
                keep += 1
            first = len(widths) - keep
            if keep == 1 and used > avail:
                # Son adım bile sığmıyor: düğme metni (arayüz etiketi) sığdığı kadar kısalır, tam
                # ad ipucunda. Birkaç harf bile sığmıyorsa "…" ve ayırıcı da çekilir (önceki
                # adımlar reçete ağacında seçilebilir).
                sep, btn, act = self._segs[-1]
                fm = btn.fontMetrics()
                pad = btn.sizeHint().width() - fm.horizontalAdvance(btn.text())
                room = avail - self.more_btn.sizeHint().width() - sep.sizeHint().width() - pad
                if room < fm.horizontalAdvance(act.text()[:4] + "…"):
                    bare, room = True, avail - pad
                btn.setText(fm.elidedText(act.text(), Qt.ElideRight,
                                          max(room, 16)).replace("&", "&&"))
        self._head.setVisible(not clipped)
        self.more_btn.setVisible(clipped and not bare)
        self.more_menu.clear()
        for i, (sep, btn, act) in enumerate(self._segs):
            sep.setVisible(i >= first and not bare)
            btn.setVisible(i >= first)
            if i < first:
                self.more_menu.addAction(act)

    def visible_steps(self):
        """Şeritte görünen adım eylemleri (sınama ve ölçüm için)."""
        return [a for _s, b, a in self._segs if not b.isHidden()]

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._relayout()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() in (QEvent.FontChange, QEvent.StyleChange):
            self._relayout()

    def sizeHint(self):
        h = self.more_btn.sizeHint().height()
        w = self._head.sizeHint().width() if self._head is not None else 0
        for sep, btn, act in self._segs:
            h = max(h, btn.sizeHint().height())
            fm = btn.fontMetrics()              # son adım kısaltılmış olabilir: tam adla ölç
            w += (sep.sizeHint().width() + btn.sizeHint().width()
                  - fm.horizontalAdvance(btn.text()) + fm.horizontalAdvance(act.text()))
        return QSize(w, h)

    def minimumSizeHint(self):
        return QSize(0, self.sizeHint().height())


class _TitleLabel(QLabel):
    """Bölüm şeridinin başlığı (mod ve sahibi söyler: "Girdi ← «ROT13» çıktısı"). Başlık uzun
    araç adı taşıyabilir; pencerenin asgari genişliğini büyütmez: asgarisi ilk sözcük kadardır.
    Dar alanda önce kısa biçime ("Girdi ← «ROT13»": sahibi yine görünür) geçer, o da sığmazsa
    '…' ile kısalır (kesildiği belli olur); text() ve ipucu tam başlıktır (aynı bilgi bağlam
    şeridinde de durur). Şeritteki yer önceliği _Section'dadır. Yalnız arayüz metnidir; veri
    kısaltmaz."""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._full = ""
        self._short = ""
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        self.setText(text)

    def setText(self, text, short=None):
        self._full = text or ""
        self._short = short or self._full
        self.setToolTip(self._full)
        self.updateGeometry()
        self._refit()

    def text(self):
        return self._full

    def short_text(self):
        return self._short

    def shown_text(self):
        return super().text()

    def _pad(self):
        m = self.contentsMargins()
        return m.left() + m.right() + 2

    def width_for(self, text):
        """Metnin bu etikette kesilmeden görünmesi için gereken genişlik."""
        return self.fontMetrics().horizontalAdvance(text) + self._pad()

    def sizeHint(self):
        return QSize(self.width_for(self._full), super().sizeHint().height())

    def minimumSizeHint(self):
        head = self._full.split(" ", 1)[0]
        return QSize(self.width_for(head + "…"), super().minimumSizeHint().height())

    def _refit(self):
        fm = self.fontMetrics()
        room = self.contentsRect().width()
        shown = self._full
        if self.width() > 0 and fm.horizontalAdvance(shown) > room:
            shown = self._short
            if fm.horizontalAdvance(shown) > room:
                shown = fm.elidedText(shown, Qt.ElideRight, max(room, 16))
        if super().text() != shown:
            super().setText(shown)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._refit()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() in (QEvent.FontChange, QEvent.StyleChange):
            self._refit()


class _Section(QWidget):
    """Çerçevesiz bölüm (Girdi / Parametreler / Çıktı): üstte başlık şeridi (SectionHeader:
    başlık, eylemler, rozet, istatistik), altında içerik. Eski kutu adları korunur: title(),
    setTitle(), shown_title(). İçerik add() ile eklenir.

    Şeritte yer önceliği (dar sütunda): başlık (en az kısa biçimi: kutunun sahibi) → istatistiğin
    en kısa biçimi ("11 kr") → eylemlerin asgarisi → rozetin kısa biçimi ("güncel değil"; sığmazsa
    gizlenir) → eylemler (sığmayanlar araç çubuğunun "»" menüsüne taşar) → başlığın tam biçimi →
    rozetin tam biçimi → tam istatistik. Kutu politikasıyla değil, araç çubuğuna, başlığa, rozet
    yuvasına ve istatistiğe verilen AZAMİ genişlikle uygulanır: asgari genişlikler değişmez
    (pencere yine küçülebilir).

    ``badge_slot=True`` (Çıktı): rozet pencerenin asgarisine katılmaz (_wrap_badge); rozeti
    kullanmayan bölümler şeridi olduğu gibi kullanır."""

    def __init__(self, title="", parent=None, badge_slot=False):
        super().__init__(parent)
        self.header = SectionHeader()
        # Şeridin kendi başlık etiketi asgari genişliği tam başlık kadar dayatır: yerine
        # kısalabilen başlık (uzun araç adı pencereyi genişletmesin)
        self.title_label = _TitleLabel(title)
        self.title_label.setFont(self.header.title_label.font())
        self.header.title_label.hide()
        self.header.layout().insertWidget(0, self.title_label)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(2)
        self._lay.addWidget(self.header)
        self._fitting = False
        self._badge_slot = self._badge_box = None
        if badge_slot:
            self._wrap_badge()
        self.header.installEventFilter(self)

    def _wrap_badge(self):
        """Rozet ("güncel değil — Ctrl+Enter") pencerenin asgari genişliğine KATILMAZ: şeritte
        her zaman duran bir yuvadadır (sabit katkı: 1 px + aralık). Rozet yuvanın içindeki
        kutudadır; kutuyu fit_header yalnız rozetin en az kısa biçimi sığdığında gösterir.
        Yoksa çıktı her bayatladığında pencerenin asgarisi rozet kadar büyüyüp küçülürdü.
        Rozetin kendi görünürlüğü (set_badge / badge_text) olduğu gibi kalır."""
        hl = self.header.layout()
        badge = self.header.badge
        at = hl.indexOf(badge)
        hl.removeWidget(badge)
        self._badge_slot = QWidget()
        self._badge_slot.setMinimumWidth(1)
        self._badge_box = QWidget(self._badge_slot)
        for host, child in ((self._badge_slot, self._badge_box), (self._badge_box, badge)):
            lay = QHBoxLayout(host)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(0)
            lay.setSizeConstraint(QLayout.SetNoConstraint)
            lay.addWidget(child)
        hl.insertWidget(at, self._badge_slot)

    def badge_shown(self):
        """Rozet şu an görünür mü (dar şeritte gizlenebilir; metni badge_text'te kalır)?"""
        box = self._badge_box
        return not self.header.badge.isHidden() and (box is None or not box.isHidden())

    def add(self, w, stretch=0):
        self._lay.addWidget(w, stretch)
        return w

    def setTitle(self, title, short=None):
        self.title_label.setText(title, short)
        self.fit_header()

    def title(self):
        return self.title_label.text()

    def shown_title(self):
        return self.title_label.shown_text()

    def eventFilter(self, obj, ev):
        if obj is self.header and ev.type() in (QEvent.Resize, QEvent.LayoutRequest):
            self.fit_header()
        return False

    def _stats_need(self):
        """İstatistiğin en kısa biçiminin genişliği ("11 kr"; "seçim: 6 kr"); boşsa 0."""
        st = self.header.stats
        full = st.text()
        if not full:
            return 0
        short = (st.short_text() or full).split(" · ")[0]
        m = st.contentsMargins()
        return st.fontMetrics().horizontalAdvance(short) + m.left() + m.right() + 2

    def fit_header(self):
        """Başlık ve eylemlere azami genişlik verir (öncelik sırası: sınıf açıklaması)."""
        hdr = self.header
        avail = hdr.contentsRect().width()
        if self._fitting or avail <= 0:
            return
        self._fitting = True
        try:
            title, tb, badge, stats = self.title_label, hdr.toolbar, hdr.badge, hdr.stats
            slot = self._badge_slot
            spacing = max(hdr.layout().spacing(), 0)
            shown = [w for w in (title, tb, slot or badge, stats) if not w.isHidden()]
            gaps = spacing * (len(shown) - 1)
            base = avail - gaps - self._stats_need()
            # Başlık asgarisinin ("Girdi…") altına inmez: kısa başlık bile o kadar yer tutar
            title_min = title.minimumSizeHint().width()
            full_w = max(title.width_for(title.text()), title_min)
            short_w = min(full_w, max(title.width_for(title.short_text()), title_min))
            tb_full = tb.sizeHint().width()
            tb_min = tb.minimumSizeHint().width()
            # Rozet: başlığın kısa biçimi ve eylemlerin asgarisinden sonra, kısa biçimiyle.
            # Yuvadaysa (asgariye katılmaz) sığmadığında gizlenir.
            badge_w = 0
            if not badge.isHidden():
                need = badge.minimumSizeHint().width()
                if slot is None:
                    base -= need
                elif base - need >= title_min + tb_min:
                    badge_w = need
                    base -= need
            if full_w + tb_full <= base:                 # hepsi sığar
                title_max = tb_max = _WIDGETSIZE_MAX
            elif short_w + tb_full <= base:              # tam başlık sığmaz: kalan yer başlığın
                title_max, tb_max = base - tb_full, _WIDGETSIZE_MAX
            else:                                        # eylemler "»" menüsüne taşar
                title_max = max(min(short_w, base - tb_min), title.minimumSizeHint().width())
                tb_max = max(tb_min, base - title_max)
            if title.maximumWidth() != title_max:
                title.setMaximumWidth(title_max)
            if tb.maximumWidth() != tb_max:
                tb.setMaximumWidth(tb_max)
            if slot is not None:
                self._fit_badge(badge_w, avail - gaps - max(min(full_w, title_max), title_min)
                                - min(tb_full, tb_max))
        finally:
            self._fitting = False

    def _fit_badge(self, short_w, room):
        """Rozet yuvasını yerleştirir. ``short_w``: rozete ayrılan kısa biçim genişliği (0: yer
        yok, gizli); ``room``: başlık ve eylemlerden artan, rozet + istatistiğin yeri. Yer varsa
        rozet tam biçimdedir. Yuvanın asgarisi 1 px olduğundan yerleşim onu sıkıştırabilirdi:
        istatistiğe artan yer kadar azami genişlik verilir, rozet kısa biçiminin altına inmez."""
        hdr, box, slot = self.header, self._badge_box, self._badge_slot
        stats_max = _WIDGETSIZE_MAX
        if short_w:
            full = hdr.badge.sizeHint().width()
            bw = full if room - full >= self._stats_need() else short_w
            stats_max = max(hdr.stats.minimumSizeHint().width(), room - bw)
            if slot.maximumWidth() != bw:
                slot.setMaximumWidth(bw)
        if box.isHidden() == bool(short_w):
            box.setVisible(bool(short_w))
        # Rozet sığmayıp gizlendiyse durum kaybolmasın: başlık rozetin renginde, ipucu metninde
        folded = hdr.badge_text() if not short_w else ""
        if folded != getattr(self, "_badge_folded", ""):
            self._badge_folded = folded
            self.title_label.setStyleSheet(f"color: {theme.css('warn')};" if folded else "")
            hdr.setToolTip(folded)
        if hdr.stats.maximumWidth() != stats_max:
            hdr.stats.setMaximumWidth(stats_max)


class FitScroll(QScrollArea):
    """Parametre kaydırma alanı: yüksekliği İÇERİK kadardır (UX planı Aşama 5).

    sizeHint = parametre panelinin içerik yüksekliği (görünen satırlar), üst sınır
    max(120, %40 × başvuru widget'ının — orta sütunun — yüksekliği); sığmayan kaydırılır. Dikey
    politika Maximum: alan önerisinden fazla büyümez, artan yükseklik alttaki Çıktı'ya gider.
    Asgari yükseklik sabittir (en çok _MIN_H): araç değişince pencerenin asgarisi oynamaz.
    Panel görünen satırlarını değiştirince (height_changed) ve başvuru boyut değiştirince
    yerleşim yeniden hesaplanır; bölmeye setSizes çağrılmaz (QSplitter bölmeyi küçültmez)."""

    _MIN_H = 48
    _CAP_MIN = 120
    _CAP_RATIO = 0.40

    def __init__(self, panel, ref, parent=None):
        super().__init__(parent)
        self._panel = panel
        self._ref = ref
        self.setWidgetResizable(True)
        self.setWidget(panel)
        self.setFrameShape(QFrame.NoFrame)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.setFocusPolicy(Qt.NoFocus)      # Tab'da görünmeyen durak olmasın
        panel.height_changed.connect(self.updateGeometry)
        ref.installEventFilter(self)

    def cap(self):
        """Üst sınır: max(120, %40 × orta sütun yüksekliği)."""
        return max(self._CAP_MIN, int(self._ref.height() * self._CAP_RATIO))

    def content_height(self):
        return self._panel.content_height() + 2 * self.frameWidth()

    def sizeHint(self):
        h = self.content_height()
        # Dar sütunda form yatay kaydırılır: kaydırma çubuğunun yüksekliği de istenir (yoksa
        # sığan içerik dikeyde de kaydırılırdı)
        if self._panel.minimumSizeHint().width() > self.viewport().width() > 0:
            h += self.horizontalScrollBar().sizeHint().height()
        return QSize(super().sizeHint().width(), min(h, self.cap()))

    def minimumSizeHint(self):
        return QSize(super().minimumSizeHint().width(), min(self.content_height(), self._MIN_H))

    def eventFilter(self, obj, ev):
        if obj is self._ref and ev.type() == QEvent.Resize:
            self.updateGeometry()
        return False


class MainWindow(QMainWindow):
    #: Sol sütunun (araç listesi + reçete) varsayılan genişliği; pencere genişleyince sabit kalır
    _LEFT_W = 320
    #: Sol sütunda araç listesi : reçete varsayılan oranı (2 : 3)
    _LEFT_RATIO = (2000, 3000)
    #: Girdi : alt kap (Parametreler + Çıktı) varsayılan oranı. Parametreler alt kapta
    #: olduğundan Girdi'ye üçte bir yeter (genelde birkaç satır); kalan Çıktı'nındır. Yalnız
    #: varsayılandır: kayıtlı ('ioSplit2') ya da göç edilen ('ioSplit') oran aynen kalır.
    _IO_RATIO = (1000, 2000)
    #: Çıktı kutusunun asgari yüksekliği (görünür alan ≈ 90 px, ~5 satır). Hata bandı
    #: görünürken çıktı boştur: asgarisi küçülür, bandın yeri Parametreler'den kesilmez.
    _OUTPUT_MIN_H = 96
    _OUTPUT_ERR_MIN_H = 32
    #: Gecikmeler (ms): yazarken çalıştırma ve yazım kaynaklı reçete hesabı (tek atımlık)
    _LIVE_DELAY_MS = 200
    _RECIPE_DELAY_MS = 150
    #: Kayıt boyu sınırı: araç başına son parametreler (toolParams, JSON)
    _TOOL_PARAMS_MAX = 1_000_000
    #: Çıktı başlığındaki bayat çıktı rozeti
    _STALE_BADGE = "güncel değil — Ctrl+Enter"
    #: Aracın sonucunu hata sayan önek ve bu köprünün uygulandığı araç sınıfları (UX planı
    #: Aşama 3: yalnız hatayı sonuç olarak döndüren İkili dizi aracı; başka aracın "[HATA]" ile
    #: başlayan sonucu geçerli bir sonuçtur, ör. ROT13("[UNGN] …"))
    _ERR_PREFIX = "[HATA]"
    _ERR_PREFIX_OPS = (BinaryToTextOp,)
    #: Boş durumdaki "Otomatik analiz ile başla"nın ve Tam Brute-Force'un aracı
    _MAGIC = "★ Otomatik analiz (Magic)"
    #: Durum çubuğu iletilerinin süresi (ms): bilgi / uyarı / hata. Süresiz ileti yoktur.
    _SAY_MS = {"info": 4000, "warn": 6000, "err": 8000}
    #: Ayar yedeğinin dosya adı ve yapıldığını gösteren QSettings anahtarı
    _BACKUP_NAME = "settings_backup.json"
    _BACKUP_FLAG = "settingsBackupDone"
    #: Boş durumdaki yer tutucular (kilitli girdide ve hata bandı varken başka: _set_input_locked,
    #: _sync_error_view)
    _IN_PLACEHOLDER = "Şifreli metni buraya yapıştırın (Ctrl+V)"
    _OUT_PLACEHOLDER = "Sonuç burada görünür — Ctrl+Enter"
    #: Kilitli (üst adımın çıktısı olan) girdiye yazan eylemlerin ipucu
    _LOCKED_TIP = "Bu girdi üst adımın çıktısıdır"
    #: Reçete geri alma kaydı sınırı ve parametre yazımının tek kayıt sayıldığı süre (ms)
    _UNDO_LIMIT = 50
    _PARAM_UNDO_MS = 600
    #: Silinen Pano maddesinin "Geri al" bağlantısının süresi (ms)
    _PIN_UNDO_MS = 6000
    #: "Anahtar adaylarıyla dallandır…"ın en çok kopya sayısı
    _BRANCH_KEYS_MAX = 20
    #: Zengin çıktıda aday seçilmemişken aday eylemlerinin ipucu
    _PICK_CANDIDATE_TIP = "Önce bir aday seçin"
    #: Analiz (rapor) aracının altına adım eklenmek istenince
    _REPORT_TIP = "Rapor zincirlenmez — bir adayı seçip Reçete olarak açın"
    #: Boş reçete ağacının yönergesi ve reçete kılavuzu ("?" düğmesi)
    #: Boş reçete yönergesi: iki cümle iki satır; '+' işaretleri bölünmez boşlukla bağlı
    _RECIPE_EMPTY = ("Araç satırındaki +\u00a0ile adım ekleyin.\n"
                     "Hedef seçiliyken +\u00a0=\u00a0alt\u00a0adım.")
    _RECIPE_GUIDE = (
        "Adıma tıkla → girdi / parametreler / çıktı ortada yüklenir; alt adımın girdisi üst "
        "adımın çıktısıdır.\n"
        "Dallandırmak için adımı seç, üstten araç seçip '⤷ Alt dal' de (aynı adıma 2+ alt adım "
        "= dal).\n"
        "Sağ tık: çoğalt, araya ekle, devre dışı bırak, sil, taşı, karşılaştır.\n"
        "Kısayollar (reçete ağacında): Ctrl+D çoğalt · Ins araya ekle · Del adımı sil · "
        "Shift+Del dalıyla sil · Alt+↑/↓ taşı · Ctrl+Z / Ctrl+Y geri al / yinele.")
    #: Reçete konumları (Görünüm > Reçete konumu; QSettings 'recipePos')
    _RECIPE_POS = ("bottom", "side", "window")
    #: "Yanda" düzeninde sol sütunun (araç listesi + reçete) varsayılan genişliği
    _SIDE_W = 560

    @property
    def current_step(self):
        """Düzenlenen (seçili) reçete adımı ya da None (tek-araç / araç seçilmedi)."""
        return self._current_step

    @current_step.setter
    def current_step(self, node):
        # Bir adım seçilince (düzenlenmeye başlanınca) o adım ekleme hedefi de olur; adım
        # modundan çıkmak (None) hedefi silmez.
        self._current_step = node
        if isinstance(node, dict):
            self.recipe_target = node

    def __init__(self):
        super().__init__()
        # Güvenlik ağı: bu sürümün ilk açılışında, kayıt okunmadan/yazılmadan ÖNCE ayar yedeği
        self._backup_settings()
        self.setWindowTitle(f"Kripto Araç Kutusu — Crypto Toolbox v{APP_VERSION}")
        self.resize(1180, 760)     # kayıtlı boyut yoksa _restore_window_state ekrana göre ayarlar
        self.registry = build_registry()
        self.current_op = None
        # '+' ve "⤷ Alt dal"ın ekleme hedefi (adım dict'i ya da None = kök). current_step'ten
        # ayrıdır: araç ağacından araç seçmek hedefi silmez. Kalıcı değildir.
        self.recipe_target = None
        self.current_step = None   # düzenlenen reçete adımı (dict) ya da None
        self.recipe = []           # kök düğümler: [{op, values, input, result, error, children, parent}]
        self.recipe_src = ""       # reçetenin başlangıç girdisi (girdi kutusundan ayrı)
        self.favorites = self._load_favorites()   # ★ GSMG favori araçları (kullanıcı düzenler)
        self._item_for = {}        # id(node) -> QTreeWidgetItem
        self._node_by_id = {}      # id(node) -> node dict (UserRole'de id saklanır)
        self._manual_check = False
        self._update_label = None
        self._pinboard_msg = ""       # durum çubuğunda en son gösterilen pano uyarısı
        self._update_link = None      # (sürüm, adres): tema değişince bağlantı yeniden boyanır
        self._update_dl = None        # süren otomatik güncelleme indirmesi (UpdateDownloader)
        self._flow_dlg = None         # tek (yeniden kullanılan) çözüm akışı penceresi
        self._tools_sizes = None      # F7 ile daraltılmadan önceki araç listesi : reçete oranı
        self._restore_params = None   # açılışta son araca yüklenecek kayıtlı parametreler
        self._restoring = False       # açılıştaki geri yükleme sürüyor (kayıtlı çıktı silinmesin)
        self._io_defaults_pending = False   # varsayılan girdi/param/çıktı yükseklikleri bekliyor
        self._input_owner = None      # girdi kutusunun sahibi: id(adım) ya da None (kaynak metin)
        self._input_locked = False    # girdi üst adımın çıktısı (salt okunur, soluk zemin)
        self._target_item = None      # ağaçta kalın yazılan ekleme hedefi öğesi
        self._crumb_actions = []      # kırıntı yolundaki (eylem, adım) çiftleri
        # "Tek araca dön"den hemen sonra (araç, hedef adım): satır içi not bu çiftte gizlenir;
        # sonraki araç seçiminde ya da parametre değişince düşer.
        self._note_hold = None
        # Genel anahtar: tek-araç modunda bağı çözülmüş araç adları (kalıcı: 'keyUnlinked') ve
        # en son uygulanan etkin anahtar (değişmediyse hiçbir şey yeniden çalışmaz)
        self._key_unlinked = self._load_key_unlinked()
        self._applied_gkey = None
        # "Tek araca dön": araç, adımın genel anahtar bağıyla açılır (kalıcı 'keyUnlinked'e
        # yazılmaz). _restore_link geçiş sırasında verilir; _link_hold = (araç adı, bağlı mı)
        # sonraki araç seçimine ya da zincir ikonuyla bağ değişene dek geçerlidir.
        self._restore_link = None
        self._link_hold = None
        # Araç başına son parametreler (kalıcı: 'toolParams'); araç yeniden seçilince geri gelir
        self._tool_params = self._load_tool_params()
        # Araç listesi görünümü ("favorites" | "all"; kalıcı: 'toolView') ve Tümü'nde kapalı
        # kategoriler (kalıcı: 'collapsedCats'; kayıt yoksa hepsi kapalı başlar)
        self._tool_view = self._load_tool_view()
        self._collapsed_cats = self._load_collapsed_cats()
        self._shown_view = None       # ağacın o an kurulu olduğu görünüm (arama Tümü'nü açar)
        self._tree_building = False   # ağaç kurulurken aç/kapa olayları kayda yazılmaz
        # Reçete geri alma / yineleme (UX planı Aşama 6b). Kayıt: (ağaç + seçili yol JSON'u,
        # kaynak metin ya da None = kaynak bu eylemle değişmedi). Parametre yazımı 600 ms'de tek
        # kayıt (_param_undo_timer → seal).
        self._undo = engine.UndoStack(self._UNDO_LIMIT)
        self._param_undo_timer = QTimer(self)
        self._param_undo_timer.setSingleShot(True)
        self._param_undo_timer.setInterval(self._PARAM_UNDO_MS)
        self._param_undo_timer.timeout.connect(self._undo.seal)
        self._restoring_undo = False  # geri alma uygulanırken yeni kayıt açılmaz
        self._recipe_pos = "bottom"   # reçete konumu (Görünüm > Reçete konumu)
        self._bottom_split = None     # "Altta" düzeninin bölme kayıtları (main, left) — başka
                                      # konumdayken bellekte; dönünce ve kapanışta kullanılır
        self._quick_add = None        # araç listesi daraltılmışken Ctrl+K açılır penceresi
        self._compare_dlg = None      # açık karşılaştırma penceresi
        self._spiral_dlg = None
        self._brute_dlg = None
        self._vanity_dlg = None
        self._balance_dlg = None
        self._input_sensitive = False   # girdi vanity özel anahtarı taşıyor → ayarlara yazma
        self._stale = False           # çıktı girdiden eski ("güncel değil" rozeti)
        # Girdi YAZIMI sırasında reçeteyi her tuşta değil, yazım durunca bir kez çalıştır
        self._recipe_timer = QTimer(self)
        self._recipe_timer.setSingleShot(True)
        self._recipe_timer.setInterval(self._RECIPE_DELAY_MS)
        self._recipe_timer.timeout.connect(self._run_recipe_deferred)
        # "Yazarken çalıştır": araç her tuşta değil, yazım durunca bir kez çalışır
        self._live_timer = QTimer(self)
        self._live_timer.setSingleShot(True)
        self._live_timer.setInterval(self._LIVE_DELAY_MS)
        self._live_timer.timeout.connect(self._live_fire)
        # Arka planda çalışan araç (Otomatik analiz): nesil sayacı ve genel anahtar gecikmesi.
        # Anahtar yazılırken her tuşta değil, yazım durunca bir kez (_LIVE_DELAY_MS) çalışır.
        self._magic_gen = 0
        self._magic_worker = None
        self._magic_ctx = None        # (nesil, araç, girdi metni) — sonuç bayatsa atılır
        self._magic_partial_n = -1    # son çizilen ara görüntünün aday sayısı
        #: "Bu adaydan Magic'e devam et": (önek adımları, önekin girdisi, önekin sonucu)
        self._magic_prefix = None
        self._key_timer = QTimer(self)
        self._key_timer.setSingleShot(True)
        self._key_timer.setInterval(self._LIVE_DELAY_MS)
        self._key_timer.timeout.connect(self._key_fire)
        self._key_pending = (False, False)  # (tek araç yeniden çalışsın, reçete yeniden çalışsın)
        # Girdi/çıktı istatistikleri de her değişimde değil, değişim durunca bir kez sayılır
        # (çıktı parça parça yazılırken her parçada tüm metni saymak render'ı O(n²) yapar)
        self._in_stats_timer = QTimer(self)
        self._out_stats_timer = QTimer(self)
        for t in (self._in_stats_timer, self._out_stats_timer):
            t.setSingleShot(True)
            t.setInterval(150)
        self._in_stats_timer.timeout.connect(
            lambda: self._set_label(self.in_stats, self._text_stats(self.input.toPlainText())))
        self._out_stats_timer.timeout.connect(self._update_out_stats)
        # Seçim metinleri, arama çubuğu eşleşmeyi seçerken bir tur ertelenir (_on_output_selection)
        self._sel_texts_timer = QTimer(self)
        self._sel_texts_timer.setSingleShot(True)
        self._sel_texts_timer.setInterval(0)
        self._sel_texts_timer.timeout.connect(self._update_selection_texts)
        self._build_actions()
        self._build_ui()
        self._build_menu()
        self._populate_tree()
        # İşaret rengi düzeltmesi (bkz. _CheckAccent): kurulmuş kutular hemen, sonradan
        # açılanlar süzgeçle; pencereyle birlikte silinir (süzgeç kendiliğinden kalkar)
        self._check_accent = _CheckAccent(self)
        QApplication.instance().installEventFilter(self._check_accent)
        self._check_accent.app_palette_changed.connect(self._refresh_palette_followers)
        self._apply_saved_theme()
        self._apply_theme()
        theme.notifier().changed.connect(self._apply_theme)
        self._refresh_undo_actions()

    # ------------------------------------------------------------ eylemler
    def _act(self, text, slot=None, tip="", keys=(), short=None, checkable=False,
             context=Qt.WindowShortcut):
        """Eylem kataloğunun tek kurucusu. text: menüdeki (kapsamı söyleyen) ad; short: şerit
        düğmesindeki kısa ad (iconText); ipucunda kısayol yazar ("… (Ctrl+Shift+C)")."""
        a = QAction(text, self)
        if short:
            a.setIconText(short)
        a.setCheckable(checkable)
        seqs = [QKeySequence(k) for k in ((keys,) if isinstance(keys, str) else keys)]
        if seqs:
            a.setShortcuts(seqs)
            a.setShortcutContext(context)
        tip = tip or text
        if seqs:
            tip += f" ({seqs[-1].toString(QKeySequence.NativeText)})"
        a.setToolTip(tip)
        if slot is not None:
            a.triggered.connect(slot)
        self._actions[text] = a
        return a

    def _build_actions(self):
        """Eylem kataloğu (UX planı Aşama 4): tüm komutlar QAction'dır; menü, şerit, ana araç
        çubuğu, sağ tık ve kısayol AYNI nesneyi kullanır (etkinlik / görünürlük her yerde aynı:
        _refresh_actions). Pencere kısayolları pencereye eklenir (araç çubuğu gizlense de
        çalışır); reçete kısayolları yalnız reçete ağacında odak varken (_build_ui)."""
        self._actions = {}
        act = self._act
        # --- Araç
        self.act_run = act("▶ Çalıştır", self.run_op,
                           "Seçili aracı (ya da reçete adımını) çalıştır",
                           ("Ctrl+Return", "Ctrl+Enter"))
        self.act_live = act("Yazarken çalıştır", None,
                            "Araç/parametre değişince her zaman çalışır; bu seçenek girdi "
                            "yazarken de çalıştırır", "Ctrl+L", checkable=True)
        self.live_chk = self.act_live       # eski ad: isChecked / setChecked / toggled aynı
        self.act_add_step = act("Mevcut aracı adım olarak ekle", self._add_current_as_step,
                                "Seçili aracı şu anki parametreleriyle reçeteye adım olarak "
                                "ekler (ekleme hedefinin altına; hedef yoksa kök)",
                                ("Ctrl+Shift+Return", "Ctrl+Shift+Enter"))
        self.act_brute = act("🔨 Tam Brute-Force", self._run_brute,
                             "Girdiyi tüm algoritmalardan en çok 4 derinlikte, Pano'daki anahtar "
                             "adayı maddelerini anahtar olarak kullanarak geçirir; adaylar ayrı "
                             "pencerede", "Ctrl+B")
        self.act_vanity = act("₿ Özel adres üret (vanity)", self._open_vanity,
                              "Belirli bir önekle başlayan (ör. 1GSMG…) Bitcoin adresi arar; "
                              "ayrı pencerede, ilerleme ve Durdur ile")
        self.act_balance = act("₿ Adres bakiyesi…", self._open_balance,
                               "Adreslerin (ya da WIF/özel anahtardan türetilenlerin) bakiyesini "
                               "dış blok gezgininden sorgular")
        self.act_find_tool = act("Araç ara", self._focus_tool_search,
                                 "Araç listesinin arama kutusuna geçer", "Ctrl+K")
        self.act_focus_key = act("Genel anahtar alanı", self._focus_global_key,
                                 "Genel anahtar alanına geçer", "Ctrl+G")
        self.act_reset_params = act("Parametreleri sıfırla", self._reset_params,
                                    "Tüm parametreleri bu aracın varsayılan değerlerine döndürür "
                                    "(aracın hatırlanan son değerleri de silinir)", short="Sıfırla")
        self.act_spiral = act("🌀 Spiral görünüm", self._open_spiral_view,
                              "Spiral kodlamayı ızgara olarak göster: satır-satır yerleşim + "
                              "spiral okuma yolu (renk sırası) + iki okunuş",
                              short="Spiral görünüm")
        self.act_spiral.setVisible(False)   # yalnız Spiral kodlamada
        # --- Girdi
        self.act_goto_src = act("↑ Kaynağa git", self._goto_source,
                                "Zincirin kök adımını seçer: girdisi düzenlenebilir reçete "
                                "kaynağıdır")
        self.act_goto_src.setVisible(False)  # yalnız girdi kilitliyken (alt adımda)
        self.act_upper = act("BÜYÜK harf", lambda *_: self._set_source_text(
            self.input.toPlainText().upper()), "Girdiyi büyük harfe çevirir", short="BÜYÜK")
        self.act_lower = act("küçük harf", lambda *_: self._set_source_text(
            self.input.toPlainText().lower()), "Girdiyi küçük harfe çevirir", short="küçük")
        self.act_strip_ws = act("Boşlukları sil", lambda *_: self._set_source_text(
            re.sub(r"\s+", "", self.input.toPlainText())),
            "Girdideki tüm boşluk/satır sonlarını siler")
        self.act_pin_in = act("Girdiyi Pano'ya", lambda *_: self._pin_from(self.input),
                              "Seçili (yoksa tüm) girdiyi sağdaki Pano'ya ekler", short="Pano'ya")
        # "Girdiyi temizle": eski "Temizle"nin girdi yarısı (geri alınabilir: Ctrl+Z)
        self.act_clear = act("Girdiyi temizle", self._clear_input,
                             "Girdiyi temizler (Ctrl+Z geri getirir)")
        # --- Çıktı (seçim varken metinleri "Seçimi …" olur: _update_selection_texts)
        self.act_swap = act("Çıktıyı girdiye taşı", self._swap,
                            "Seçili (yoksa tüm) çıktıyı girdiye taşır (Ctrl+Z geri alır)",
                            "Ctrl+Shift+G", short="Girdiye taşı")
        self.act_pin_out = act("Çıktıyı Pano'ya", lambda *_: self._pin_from(self.output),
                               "Seçili (yoksa tüm) çıktıyı sağdaki Pano'ya ekler",
                               "Ctrl+Shift+P", short="Pano'ya")
        self.act_copy = act("Çıktıyı kopyala", self._copy,
                            "Seçili (yoksa tüm) çıktıyı kopyalar (sistem panosu)", "Ctrl+Shift+C",
                            short="Kopyala")
        self.act_find = act("Çıktıda ara", self._open_find, "Çıktıda arar (F3 / Shift+F3: "
                            "sonraki / önceki)", "Ctrl+F", short="Ara")
        self.act_wrap = act("Satır kaydır", None,
                            "Uzun satırları çıktı genişliğinde alt satıra kaydırır; kapalıyken "
                            "yatay kaydırılır", checkable=True)
        self.act_wrap.setChecked(True)
        self.act_wrap.toggled.connect(self._set_wrap)
        self.act_check_balance = act("₿ Bakiye sorgula", self._check_output_balance,
                                     "Çıktıdaki Bitcoin adreslerinin bakiyesini sorgular "
                                     "(Adres bakiyesi penceresi; adresler dış gezgine gönderilir)",
                                     short="Bakiye")
        self.act_clear_out = act("Çıktıyı temizle", self._clear_output,
                                 "Çıktı kutusunu temizler (girdiye ve reçeteye dokunmaz)")
        # --- Reçete (Del ve Alt+Yukarı/Aşağı yalnız reçete ağacında: _build_ui)
        tree_ctx = Qt.WidgetWithChildrenShortcut
        self.act_add_root = act("Kök adım olarak ekle", lambda *_: self._add_picked(False),
                                "Seçili aracı yeni bir KÖK adım olarak ekler.", short="+ Kök")
        self.act_add_child = act("Alt dal olarak ekle", lambda *_: self._add_picked(True),
                                 short="⤷ Alt dal")
        self.act_clear_target = act("Ekleme hedefini kaldır", self._clear_target,
                                    "Ekleme hedefini kaldırır: '+' yeni KÖK adım ekler",
                                    short="kök yap")
        self.act_step_up = act("↑ Yukarı taşı", lambda *_: self._move_node(-1),
                               "Adımı kardeşleri arasında yukarı taşı", "Alt+Up", short="↑",
                               context=tree_ctx)
        self.act_step_down = act("↓ Aşağı taşı", lambda *_: self._move_node(1),
                                 "Adımı kardeşleri arasında aşağı taşı", "Alt+Down", short="↓",
                                 context=tree_ctx)
        # Del: yalnız bu adım (alt adımlar üst adıma bağlanır); Shift+Del: dalıyla (onaylı)
        self.act_step_del = act("Adımı sil (alt adımlar üste bağlanır)", self._step_remove_only,
                                "Yalnız seçili adımı siler; alt adımları üst adıma bağlanır "
                                "(Ctrl+Z geri alır)", "Del", short="Sil", context=tree_ctx)
        self.act_step_del_branch = act("Dalıyla sil…", self._confirm_step_remove,
                                       "Seçili adımı altındaki tüm dalla birlikte siler (alt adımı "
                                       "varsa onay ister; Ctrl+Z geri alır)", "Shift+Del",
                                       context=tree_ctx)
        self.act_step_dup = act("Adımı çoğalt", lambda *_: self._step_duplicate(False),
                                "Seçili adımın kopyasını hemen altına (kardeş olarak) ekler",
                                "Ctrl+D", short="Çoğalt", context=tree_ctx)
        self.act_step_dup_branch = act("Dalıyla çoğalt", lambda *_: self._step_duplicate(True),
                                       "Seçili adımı altındaki dalla birlikte kardeş olarak "
                                       "çoğaltır")
        self.act_step_insert = act("Araya adım ekle", self._step_insert_above,
                                   "Üstteki kutuda seçili aracı, seçili adımın ÜSTÜNE (araya) "
                                   "ekler; seçili adım onun alt adımı olur", "Ins",
                                   context=tree_ctx)
        self.act_step_disable = act("Adımı devre dışı bırak", self._toggle_step_disabled,
                                    "Devre dışı adım girdisini aynen geçirir (etiketi üstü "
                                    "çizili); yeniden seçince etkinleşir", checkable=True)
        self.act_branch_keys = act("Anahtar adaylarıyla dallandır…", self._branch_with_keys,
                                   "Pano'daki anahtar adayı maddeleriyle seçili adımı kardeş "
                                   "olarak çoğaltır (her kopyada anahtar = madde)")
        self.act_cmp_siblings = act("Kardeşleri karşılaştır", self._compare_siblings,
                                    "Seçili adımın ve kardeşlerinin çıktılarını tabloda "
                                    "karşılaştırır")
        self.act_cmp_leaves = act("Bu dalın yapraklarını karşılaştır", self._compare_leaves,
                                  "Seçili adımın altındaki dalların uç adımlarının çıktılarını "
                                  "tabloda karşılaştırır")
        self.act_recipe_run = act("Reçeteyi yenile", self._run_recipe,
                                  "Reçeteyi yeniden hesapla", short="Yenile")
        self.act_recipe_clear = act("Reçeteyi boşalt…", self._confirm_recipe_clear,
                                    "Reçetedeki tüm adımları siler (onay ister; Ctrl+Z geri "
                                    "alır)", short="Boşalt…")
        # Reçete geri alma: yalnız reçete paneli odaktayken (_build_ui: recipe_box'a eklenir);
        # metin alanlarının kendi Ctrl+Z'si etkilenmez
        self.act_undo = act("Geri al", self._recipe_undo, "Reçetedeki son değişikliği geri alır",
                            "Ctrl+Z", context=tree_ctx)
        self.act_redo = act("Yinele", self._recipe_redo, "Geri alınan reçete değişikliğini "
                            "yineler", ("Ctrl+Y", "Ctrl+Shift+Z"), context=tree_ctx)
        # --- Görünüm
        self.act_collapse_tools = act("Araç listesini daralt", None,
                                      "Araç listesini gizler; reçete sol sütunun tamamını alır",
                                      "F7", checkable=True)
        self.act_collapse_tools.toggled.connect(self._collapse_tools)
        self.act_reset_layout = act("Yerleşimi sıfırla", self._reset_layout,
                                    "Pano, araç çubuğu, reçete konumu ve bölme oranlarını "
                                    "varsayılana döndürür")
        # Reçete konumu (UX planı Aşama 6c): Altta (varsayılan) / Yanda / Ayrı pencere
        self.recipe_pos_group = QActionGroup(self)
        self.recipe_pos_actions = {}
        for key, text, tip in (
                ("bottom", "Altta", "Reçete araç listesinin altında (varsayılan)"),
                ("side", "Yanda", "Reçete araç listesinin yanında, tam yükseklikte"),
                ("window", "Ayrı pencere", "Reçete ayrı bir pencerede (ikinci ekran için); "
                                           "pencere kapanınca sol sütuna döner")):
            a = act(f"Reçete konumu: {text}", None, tip, checkable=True)
            a.setText(text)
            a.setData(key)
            a.triggered.connect(lambda _c=False, k=key: self._set_recipe_pos(k))
            self.recipe_pos_group.addAction(a)
            self.recipe_pos_actions[key] = a
        self.recipe_pos_actions["bottom"].setChecked(True)
        # Tema (UX planı Aşama 10): Sistem / Açık / Koyu
        self.theme_group = QActionGroup(self)
        self.theme_actions = {}
        for key, text in (("system", "Sistem"), ("light", "Açık"), ("dark", "Koyu")):
            a = act(f"Tema: {text}", None, f"Renk düzeni: {text.lower()}", checkable=True)
            a.setText(text)
            a.setData(key)
            a.triggered.connect(lambda _c=False, k=key: self._set_theme_mode(k))
            self.theme_group.addAction(a)
            self.theme_actions[key] = a
        self.theme_actions[theme.get_mode()].setChecked(True)
        # Veri kutularının yazı boyutu (girdi, çıktı, Pano, reçete çıktı sütunu)
        self.act_font_in = act("Yazıyı büyüt", lambda *_: self.font_zoom.zoom_in(),
                               "Girdi, çıktı, Pano ve reçete çıktı sütununun yazısını büyütür "
                               "(Ctrl+tekerlek de olur)", ("Ctrl++", "Ctrl+="))
        self.act_font_out = act("Yazıyı küçült", lambda *_: self.font_zoom.zoom_out(),
                                "Veri kutularının yazısını küçültür", "Ctrl+-")
        self.act_font_reset = act("Yazı boyutunu sıfırla", lambda *_: self.font_zoom.reset(),
                                  "Veri kutularının yazı boyutunu varsayılana döndürür", "Ctrl+0")
        # Esc: pencere düzeyinde TEK eylem (aynı tuşa ikinci bir widget kısayolu tanımlanmaz:
        # "Ambiguous shortcut overload" ikisini de çalıştırmaz). Açık menü/diyaloglar ayrı
        # pencere olduğundan kendi Esc davranışları korunur.
        self.act_escape = act("Aramayı temizle / adım modundan çık", self._on_escape, keys="Esc")
        # --- Yardım
        self.act_updates = act("Güncellemeleri denetle", lambda *_: self._check_updates(manual=True))
        self.act_repo = act("GitHub deposu",
                            lambda *_: QDesktopServices.openUrl(QUrl(REPO_URL)))
        self.act_about = act("Hakkında", self._about)
        # Pencere kısayolları menü/araç çubuğu gizlense de etkin (reçete eylemleri hariç)
        self.addActions([a for a in self._actions.values()
                         if a.shortcuts() and a.shortcutContext() == Qt.WindowShortcut])

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        # Veri kutularının ortak yazı boyutu (Ctrl+tekerlek, Ctrl+= / Ctrl+- / Ctrl+0; 'ioFontPt')
        self.font_zoom = fonts.FontZoom(pt=self._load_font_pt(), parent=self)
        self.font_zoom.changed.connect(self._on_font_zoom)

        # Sol: üstte araç listesi, altta (ya da yanda / ayrı pencerede) reçete
        tree_w = self._build_tool_list()
        recipe_box = self._build_recipe_box()
        left = QSplitter(Qt.Vertical)
        left.setObjectName("leftSplit")
        left.addWidget(tree_w)
        left.addWidget(recipe_box)
        # Varsayılan araç listesi : reçete = 2 : 3 (kayıtlı oran _restore_deferred'da geri gelir)
        left.setStretchFactor(0, 2)
        left.setStretchFactor(1, 3)
        left.setCollapsible(0, True)        # Görünüm → "Araç listesini daralt" (F7)
        left.setSizes(list(self._LEFT_RATIO))
        self.tools_w = tree_w
        self.left_split = left

        # Orta: bağlam şeridi + [Girdi] | [Parametreler + Çıktı] (UX planı Aşama 4 / 5)
        center = QWidget()
        self.center = center
        cv = QVBoxLayout(center)
        cv.setContentsMargins(6, 4, 6, 2)
        cv.setSpacing(4)

        # Genel anahtar (ana araç çubuğunda durur)
        self.use_global_key = QCheckBox("Genel anahtar")
        self.use_global_key.setToolTip("İşaretliyse genel anahtar, bağlı (zincir ikonlu) her araç "
                                       "ve reçete adımının anahtar/parola alanı yerine kullanılır. "
                                       "Alanların kendi değerleri değişmez.")
        self.global_key = QLineEdit()
        self.global_key.setPlaceholderText("Tüm anahtarlı araçlarda kullanılacak anahtar / parola")
        self.global_key.setMinimumWidth(120)
        self.global_key.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.use_global_key.toggled.connect(self._apply_global_key)
        self.global_key.textChanged.connect(self._apply_global_key)
        # Genel anahtarın açık araçtaki karşılığı ("bu araçta: Anahtar" / "anahtar almıyor")
        self.key_info = QLabel()
        self.key_info.setObjectName("keyInfo")
        self.key_info.setContentsMargins(4, 0, 4, 0)

        self._build_context_bar()

        # --- Girdi: [başlık] [BÜYÜK küçük Boşlukları sil Pano'ya Girdiyi temizle] … [istatistik]
        in_box = _Section("Girdi")
        self.in_box = in_box
        self.in_bar = in_box.header.toolbar
        self.in_bar.setObjectName("inputToolbar")
        # "Kaynağa git" yalnız girdi kilitliyken (alt adımda) görünür
        in_box.header.add_actions([self.act_goto_src, self.act_upper, self.act_lower,
                                   self.act_strip_ws, self.act_pin_in, self.act_clear])
        # Eski adlar korunur: şeritteki düğmeler (.click / .isEnabled / .text)
        self.goto_src_btn = self.in_bar.widgetForAction(self.act_goto_src)
        self.to_upper_btn = self.in_bar.widgetForAction(self.act_upper)
        self.to_lower_btn = self.in_bar.widgetForAction(self.act_lower)
        self.strip_ws_btn = self.in_bar.widgetForAction(self.act_strip_ws)
        self.pin_in_btn = self.in_bar.widgetForAction(self.act_pin_in)
        self.clear_btn = self.in_bar.widgetForAction(self.act_clear)
        self.input = QPlainTextEdit()
        self.input.setFont(self._symbol_font(fonts.mono_font(self.font_zoom.pt())))
        self._input_raw_hl = _rawfont.RawHighlighter(self.input.document())   # ham baytları boyar
        self.font_zoom.add(self.input)
        self.input.setTabChangesFocus(True)     # Tab sekme yazmaz, sonraki alana geçer
        self.input.setPlaceholderText(self._IN_PLACEHOLDER)
        self.in_stats = in_box.header.stats
        self._set_label(self.in_stats, "boş")
        in_box.add(self.input, 1)

        # --- Parametreler: [başlık] [Sıfırla] [Spiral görünüm] + içerik kadar yükseklik
        param_box = _Section("Parametreler")
        self.param_box = param_box
        param_box.header.add_actions([self.act_reset_params, self.act_spiral])
        self.reset_btn = param_box.header.toolbar.widgetForAction(self.act_reset_params)
        self.spiral_btn = param_box.header.toolbar.widgetForAction(self.act_spiral)
        # İstatistik yok; boş etiket şeridin kalan genişliğini alır (düğmeler solda kalır)
        param_box.header.stats.set_stats("")
        self.params = ParamPanel()
        self.params.changed.connect(self._after_param_edit)
        self.params.key_link_toggled.connect(self._on_key_link_toggled)
        self.param_scroll = param_box.add(FitScroll(self.params, center))

        # --- Çıktı: [başlık] [Girdiye taşı Pano'ya Kopyala Ara Satır kaydır Çıktıyı temizle]
        #     [güncel değil] … [istatistik] + hata bandı + arama satırı
        out_box = _Section("Çıktı", badge_slot=True)
        self.out_box = out_box
        self.out_bar = out_box.header.toolbar
        self.out_bar.setObjectName("outputToolbar")
        out_box.header.add_actions([self.act_swap, self.act_pin_out, self.act_copy, self.act_find,
                                    self.act_check_balance, self.act_wrap, self.act_clear_out])
        # Eski adlar korunur: şeritteki düğmeler (.click / .isEnabled / .setEnabled)
        self.swap_btn = self.out_bar.widgetForAction(self.act_swap)
        self.pin_out_btn = self.out_bar.widgetForAction(self.act_pin_out)
        self.copy_btn = self.out_bar.widgetForAction(self.act_copy)
        self.clear_out_btn = self.out_bar.widgetForAction(self.act_clear_out)
        # Girdi kutusuna yazanlar: alt adımda (kilitli girdi) devre dışı kalır. Şerit
        # eylemlerinde eylemin kendisi kapatılır (düğme ve » menüsündeki kopyası birlikte).
        self._input_writers = (self.act_upper, self.act_lower, self.act_strip_ws,
                               self.act_swap, self.act_clear)
        # Kilit kalkınca geri yazılacak özgün ipuçları
        self._writer_tips = [(wr, wr.toolTip()) for wr in self._input_writers]
        self.output = RichOutput()
        self.output.setFont(self._symbol_font(fonts.mono_font(self.font_zoom.pt())))
        self.font_zoom.add(self.output)
        self.output.setPlaceholderText(self._OUT_PLACEHOLDER)
        # Kısa pencerede çok parametreli araçta da Çıktı'ya okunur yer kalır: parametreler
        # (içerik kadar, en çok %40) sığmazsa kaydırılır, Çıktı asgarisinin altına ezilmez
        self.output.setMinimumHeight(self._OUTPUT_MIN_H)
        self._connect_rich_output()
        self.out_stats = out_box.header.stats
        self._set_label(self.out_stats, "boş")
        # Hata çıktı DEĞİLDİR: şeridin hemen altındaki bantta durur, çıktı boş kalır
        self.error_band = out_box.add(ErrorBand())
        # v1.39: şifre çözme sonucunun doğrulama satırı (dolgu, yazdırılabilirlik, entropi,
        # imza → tesadüf ihtimali); yalnız çözme yapan araçta görünür
        self.verify_band = out_box.add(QLabel())
        self.verify_band.setWordWrap(True)
        self.verify_band.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.verify_band.setToolTip(
            "Bu şifrede doğrulama etiketi (MAC) yok: yanlış anahtar hata vermez, rastgele bayt "
            "üretir. Satır, gözlenen özelliklerin (geçerli dolgu, yazdırılabilir/tek alfabeye "
            "oturan içerik, bilinen imza) yanlış anahtarla TESADÜFEN çıkma ihtimalini yaklaşık "
            "verir. Dolgu = 1 bayt tek başına 1/256'dır; kanıt sayılmaz.")
        self.verify_band.hide()
        self.magic_crumb = out_box.add(MagicCrumb())
        self.magic_crumb.forget_requested.connect(self._forget_magic_prefix)
        self.magic_strip = out_box.add(MagicStrip())
        self.magic_strip.stop_requested.connect(self._stop_magic)
        self.magic_strip.grow_requested.connect(self._grow_magic_budget)
        self.find_bar = out_box.add(FindBar(self.output))
        self._watch_find_navigation()
        out_box.add(self.output, 1)

        # Alt kap: Parametreler (içerik kadar) + Çıktı (kalan yükseklik)
        lower = QWidget()
        self.io_lower = lower
        lov = QVBoxLayout(lower)
        lov.setContentsMargins(0, 0, 0, 0)
        lov.setSpacing(4)
        lov.addWidget(param_box)
        lov.addWidget(out_box, 1)

        cv.addWidget(self.context_bar)
        self.io_split = QSplitter(Qt.Vertical)
        self.io_split.setObjectName("ioSplit")
        self.io_split.addWidget(in_box)
        self.io_split.addWidget(lower)
        self.io_split.setStretchFactor(0, 1)
        self.io_split.setStretchFactor(1, 2)
        cv.addWidget(self.io_split, 1)

        self.main_split = QSplitter(Qt.Horizontal)
        self.main_split.setObjectName("mainSplit")
        self.main_split.addWidget(left)
        self.main_split.addWidget(center)
        # Pencere genişleyince sol sütun sabit kalır, fark ortaya gider
        self.main_split.setStretchFactor(0, 0)
        self.main_split.setStretchFactor(1, 1)
        self.main_split.setSizes([self._LEFT_W, 1000])
        self.setCentralWidget(self.main_split)

        # Sağ taraftaki kalıcı Pano (kapatılabilir: Görünüm → Pano, F9)
        self.pinboard = PinboardPanel()
        self.dock = QDockWidget("📌 Pano", self)
        self.dock.setObjectName("pinboardDock")
        self.dock.setWidget(self.pinboard)
        self.dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable
                              | QDockWidget.DockWidgetClosable)
        self.dock.setMinimumWidth(240)
        self.dock.installEventFilter(self)          # genişlik değişince başlık yeniden sığdırılır
        self.addDockWidget(Qt.RightDockWidgetArea, self.dock)
        pano = self.dock.toggleViewAction()
        pano.setShortcut(QKeySequence("F9"))
        pano.setToolTip(f"{strings.PANO}'yu göster / gizle (F9)")
        self._connect_pinboard()

        self.addAction(pano)                # F9 araç çubuğu gizlense de çalışsın

        self._build_toolbar()

        # Durum çubuğunda kalıcı rozetler: mod ("Tek araç" / "Reçete adımı 2/3"), "Yazarken:
        # açık/kapalı", "Genel anahtar: açık/kapalı"
        self.mode_status = QLabel()
        self.mode_status.setObjectName("modeStatus")
        self.live_status = QLabel()
        self.live_status.setObjectName("liveStatus")
        self.key_status = QLabel()
        self.key_status.setObjectName("keyStatus")
        # Pano madde sayısı ("Pano: 6") ve silinen Pano maddesinin 6 sn'lik "Geri al" bağlantısı
        self.pin_status = QLabel()
        self.pin_status.setObjectName("pinStatus")
        self.pin_undo = QLabel()
        self.pin_undo.setObjectName("pinUndo")
        self.pin_undo.setTextFormat(Qt.RichText)
        self.pin_undo.setTextInteractionFlags(Qt.LinksAccessibleByMouse
                                              | Qt.LinksAccessibleByKeyboard)
        self.pin_undo.linkActivated.connect(self._undo_pin_removal)
        self.pin_undo.setVisible(False)
        self._pin_removed = None
        self._pin_undo_timer = QTimer(self)
        self._pin_undo_timer.setSingleShot(True)
        self._pin_undo_timer.setInterval(self._PIN_UNDO_MS)
        self._pin_undo_timer.timeout.connect(self._hide_pin_undo)
        for lbl in (self.pin_undo, self.mode_status, self.live_status, self.key_status,
                    self.pin_status):
            lbl.setContentsMargins(6, 0, 6, 0)
            self.statusBar().addPermanentWidget(lbl)
        self.act_live.toggled.connect(self._update_status_badges)
        self._on_pin_counts(*self.pinboard.counts())

        # Girdi değişimi (tek araç ya da reçete kaynağı)
        self.input.textChanged.connect(self._on_input_changed)
        self.input.textChanged.connect(self._check_magic_prefix)
        self._chain_tab_order()
        # Girdi/çıktı istatistikleri (karakter/harf/rakam/boşluk/satır + en sık karakter)
        self.input.textChanged.connect(self._in_stats_timer.start)
        self.output.textChanged.connect(self._out_stats_timer.start)
        # Eylem etkinliği ve seçim farkındalığı (UX planı Aşama 4)
        self.input.textChanged.connect(self._refresh_actions)
        self.output.textChanged.connect(self._refresh_actions)
        self.output.selectionChanged.connect(self._on_output_selection)
        self._update_status_badges()
        self._refresh_actions()
        self._say("Hazır")
        # "Yerleşimi sıfırla"nın döneceği durum: kayıt geri yüklenmeden ÖNCE saklanır
        self._default_state = self.saveState()
        self._restore_window_state()
        # Normal çıkışta da kaydet (closeEvent tetiklenmese bile)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._save_state)

        # Güncelleme denetimi
        self.update_checker = UpdateChecker(self)
        self.update_checker.update_available.connect(self._on_update_available)
        self.update_checker.up_to_date.connect(self._on_up_to_date)
        self.update_checker.failed.connect(self._on_update_failed)
        QTimer.singleShot(1500, lambda: self._check_updates(manual=False))

    def _build_tool_list(self):
        """Araç listesi (UX planı Aşama 7): arama kutusu, Favoriler | Tümü seçici, ağaç (`+`
        çizilir: _PlusDelegate; satır başına düğme yok) ve sayaç."""
        tree_w = QWidget()
        lv = QVBoxLayout(tree_w)
        lv.setContentsMargins(6, 6, 6, 2)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Araç ara…  (Ctrl+K)")
        self.search.setToolTip("Araç adında arar (Türkçe harf / aksan duyarsız). Enter: ilk aracı "
                               "aç · Shift+Enter: ilk aracı hedefe ekle · ↓: listeye geç · "
                               "Esc: temizle")
        self.search.textChanged.connect(self._filter_tree)
        self.search.installEventFilter(self)
        self.view_switch = ViewSwitch(view=self._tool_view)
        self.view_switch.changed.connect(self._on_tool_view)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(2)
        self.tree.setHeaderHidden(True)
        self._plus = _PlusDelegate(self.tree).install(self.tree)
        self._plus.add_requested.connect(lambda name: self._add_to_recipe(name))
        self.tree.currentItemChanged.connect(self._on_select)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tool_menu)
        self.tree.itemExpanded.connect(self._on_category_toggled)
        self.tree.itemCollapsed.connect(self._on_category_toggled)
        self.tree.installEventFilter(self)          # Enter: aç · Insert: hedefe ekle
        lv.addWidget(self.search)
        lv.addWidget(self.view_switch)
        lv.addWidget(self.tree)
        self.count_lbl = QLabel()           # renk: _apply_theme
        lv.addWidget(self.count_lbl)
        return tree_w

    def _build_recipe_box(self):
        """Reçete bölümü (UX planı Aşama 6): araç seçici (+ Kök / ⤷ Alt dal), ekleme hedefi,
        iki sütunlu ağaç ("Adım" | "Çıktı"; kesmesiz, yatay kaydırma) ve eylem satırı."""
        recipe_box = QGroupBox("🧪 Reçete / işlem ağacı")
        recipe_box.setObjectName("recipeBox")
        self.recipe_box = recipe_box
        rlv = QVBoxLayout(recipe_box)
        # Sıkı kenar ve aralık: ağaç ("Yanda" iken tam yükseklik) en çok satırı alsın
        rlv.setContentsMargins(6, 2, 6, 4)
        rlv.setSpacing(3)

        # --- araç seç + ekle satırı ---
        addrow = QHBoxLayout()
        addrow.setSpacing(4)
        self.recipe_pick = QComboBox()
        self.recipe_pick.setEditable(True)
        self.recipe_pick.setInsertPolicy(QComboBox.NoInsert)
        # Asgari genişlik en uzun araç adından gelmesin (sol sütunu ~300 px'e kilitlerdi).
        # Politika addItems'tan ÖNCE verilmeli: sonra verilirse Qt önbellekteki asgariyi tutar.
        self.recipe_pick.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.recipe_pick.setMinimumContentsLength(12)
        self.recipe_pick.setMinimumWidth(110)
        names = [o.name for o in self.registry.all()]
        # Tamamlayıcının adları combo öğeleriyle BİREBİR aynıdır (FoldCompleter sözleşmesi)
        self.recipe_pick.addItems(names)
        self.recipe_pick.setCurrentIndex(-1)
        self.recipe_pick.lineEdit().setPlaceholderText("araç ara / seç…")
        # Türkçe harf / aksan duyarsız, adın içinde arar ('vigenere' → Vigenère)
        self.recipe_pick.setCompleter(FoldCompleter(names, self.recipe_pick))
        self.recipe_pick.lineEdit().returnPressed.connect(self._on_pick_return)
        self.recipe_pick.lineEdit().textEdited.connect(lambda *_: self._mark_pick_error(False))
        self.recipe_pick.setToolTip("Araç adını yazın (Türkçe harf / aksan duyarsız). Enter: "
                                    "ekleme hedefinin altına ekler (hedef yoksa kök)")
        # "Bulunamadı" çerçevesi (_mark_pick_error): seçicinin geometrisini değiştirmez
        self.pick_error_frame = QFrame(self.recipe_pick)
        self.pick_error_frame.setObjectName("pickErrorFrame")
        self.pick_error_frame.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.pick_error_frame.hide()
        self.recipe_pick.installEventFilter(self)
        self.add_root_btn = self._tool_button(self.act_add_root)
        self.add_child_btn = self._tool_button(self.act_add_child)
        addrow.addWidget(self.recipe_pick, 1)
        addrow.addWidget(self.add_root_btn)
        addrow.addWidget(self.add_child_btn)
        rlv.addLayout(addrow)

        # --- ekleme hedefi: '+' ve "⤷ Alt dal" yeni adımı nereye ekler ---
        trow = QHBoxLayout()
        trow.setSpacing(4)
        # Uzun araç adı sol sütunu genişletmesin: dar alanda '…' ile kısalır, tam metin ipucunda
        self.target_lbl = _FitLabel()
        self.target_root_btn = self._tool_button(self.act_clear_target)
        # Gizliyken de yerini korur: hedef gelip gidince alttaki reçete ağacı zıplamaz
        sp = self.target_root_btn.sizePolicy(); sp.setRetainSizeWhenHidden(True)
        self.target_root_btn.setSizePolicy(sp)
        # Bölümün üst satırı (UX planı Aşama 6a: "Reçete [Yenile] [?]"): Yenile ve kılavuz sağda
        self.recipe_run = self._tool_button(self.act_recipe_run)
        self.recipe_help = QToolButton()
        self.recipe_help.setText("?")
        self.recipe_help.setAutoRaise(True)
        self.recipe_help.setToolTip(self._RECIPE_GUIDE)
        self.recipe_help.setAccessibleName("Reçete kılavuzu")
        self.recipe_help.clicked.connect(self._show_recipe_guide)
        # Satır yüksekliği metinli düğme kadar kalır (ikonlu Yenile ağaçtan satır yemesin)
        row_h = self.target_root_btn.sizeHint().height()
        for b in (self.recipe_run, self.recipe_help):
            b.setMaximumHeight(row_h)
        trow.addWidget(self.target_lbl, 1)
        trow.addWidget(self.target_root_btn)
        trow.addWidget(self.recipe_run)
        trow.addWidget(self.recipe_help)
        rlv.addLayout(trow)

        # --- ağaç: "Adım" | "Çıktı" (kesmesiz; sığmayan yatay kaydırılır) ---
        rt = QTreeWidget()
        self.recipe_tree = rt
        rt.setColumnCount(2)
        rt.setHeaderLabels(["Adım", "Çıktı"])
        rt.setTextElideMode(Qt.ElideNone)
        rt.setWordWrap(False)
        rt.setUniformRowHeights(True)
        hdr = rt.header()
        hdr.setStretchLastSection(False)
        # Genişlikleri _fit_recipe_columns verir: "Adım" içeriğine göre ama görünür alanın en çok
        # %60'ı (iki sütun birlikte okunur; tam metin ipucunda), "Çıktı" içeriği kadar ve en az
        # kalan alan kadar (başlık boş kalmaz; uzun çıktı yatay kaydırılır). Kullanıcı sürükleyebilir.
        hdr.setSectionResizeMode(0, QHeaderView.Interactive)
        hdr.setSectionResizeMode(1, QHeaderView.Interactive)
        rt.setItemDelegateForColumn(0, _ClipCellDelegate(rt))
        rt.setItemDelegateForColumn(1, _MonoCellDelegate(rt))
        hdr.sectionResized.connect(self._on_step_col_resized)
        rt.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        rt.setMinimumHeight(140)
        rt.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        rt.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        rt.setContextMenuPolicy(Qt.CustomContextMenu)
        rt.customContextMenuRequested.connect(self._recipe_menu)
        rt.currentItemChanged.connect(self._load_node)
        # Reçete kısayolları yalnız ağaçta odak varken: araç seçicinin metin kutusundaki Del
        # karakter siler. Uçta da etkin kalırlar (devre dışı eylemin tuşu ağaçta gezinmeye düşerdi).
        rt.addActions([self.act_step_del, self.act_step_del_branch, self.act_step_up,
                       self.act_step_down, self.act_step_dup, self.act_step_insert])
        # Boş ağaçta soluk yönerge (viewport'un üstünde)
        self.recipe_empty = QLabel(self._RECIPE_EMPTY, rt.viewport())
        self.recipe_empty.setObjectName("recipeEmpty")
        self.recipe_empty.setWordWrap(True)
        self.recipe_empty.setAlignment(Qt.AlignCenter)
        self.recipe_empty.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        rt.viewport().installEventFilter(self)
        rlv.addWidget(rt, 1)

        # --- eylem satırı: [↑][↓][Çoğalt][Sil] … [Boşalt…] ---
        rrow = QHBoxLayout()
        rrow.setSpacing(4)
        self.step_up = self._tool_button(self.act_step_up)
        self.step_down = self._tool_button(self.act_step_down)
        self.step_dup = self._tool_button(self.act_step_dup)
        self.step_del = self._tool_button(self.act_step_del)
        self.recipe_clear = self._tool_button(self.act_recipe_clear)
        for b in (self.step_up, self.step_down, self.step_dup, self.step_del):
            rrow.addWidget(b)
        rrow.addStretch()
        rrow.addWidget(self.recipe_clear)
        rlv.addLayout(rrow)
        # Evrensel eylemler ikonla (UX planı Aşama 10): yukarı / aşağı / sil / yenile
        self._icon_buttons = ((self.step_up, self.act_step_up, "up"),
                              (self.step_down, self.act_step_down, "down"),
                              (self.step_del, self.act_step_del, "delete"),
                              (self.recipe_run, self.act_recipe_run, "refresh"))
        # Reçete geri alma: reçete panelinde (ağaç ya da seçici) odak varken
        recipe_box.addActions([self.act_undo, self.act_redo])
        return recipe_box

    def _apply_icons(self):
        """Evrensel eylemlerin ikonları temanın renginde (tema değişince yeniden). Düğme
        ikon-yalnız; metin erişilebilir ad ve ipucunda kalır."""
        for btn, act, name in getattr(self, "_icon_buttons", ()) + (
                (getattr(self, "copy_btn", None), self.act_copy, "copy"),):
            if btn is None:
                continue
            act.setIcon(self._own_icon(name))
            btn.setToolButtonStyle(Qt.ToolButtonIconOnly)
            btn.setAccessibleName(act.iconText() or act.text())

    @staticmethod
    def _own_icon(name):
        """icons.icon'un AYRI motorlu kopyası: düğmenin devre dışı görünümü için Qt'nin ürettiği
        pikseller ikon motoruna eklenir; paylaşılan (önbellekteki) ikon böylece bozulmaz."""
        src = icons.icon(name)
        own = QIcon()
        for size in icons.SIZES:
            own.addPixmap(src.pixmap(size, size))
        return own

    def _show_recipe_guide(self):
        """"?": reçete kılavuzu (ipucu olarak, düğmenin altında)."""
        b = self.recipe_help
        QToolTip.showText(b.mapToGlobal(QPoint(0, b.height())), self._RECIPE_GUIDE, b)

    def _place_recipe_empty(self):
        """Boş ağaç yönergesi viewport'u kaplar; yalnız reçete boşken görünür."""
        lbl = getattr(self, "recipe_empty", None)
        if lbl is None:
            return
        vp = self.recipe_tree.viewport()
        lbl.setGeometry(vp.rect().adjusted(8, 8, -8, -8))
        lbl.setVisible(not self.recipe)

    @staticmethod
    def _tool_button(action):
        """Reçete bölümünün metinli küçük düğmesi (QPushButton'dan dar); eylem kataloğundaki
        eylemi gösterir (metin = kısa ad, ipucu, etkinlik eylemden gelir)."""
        b = QToolButton()
        b.setToolButtonStyle(Qt.ToolButtonTextOnly)
        b.setDefaultAction(action)
        return b

    def _set_label(self, lbl, text):
        """Etiket metnini yazar; tam metin ipucunda da durur (etiket dar alanda kesilebilir).
        Bölüm istatistiğiyse şeridin yer paylaşımı yenilenir (en kısa biçime yer ayrılır)."""
        lbl.setText(text)
        lbl.setToolTip(text)
        for box in (getattr(self, "in_box", None), getattr(self, "out_box", None)):
            if box is not None and lbl is box.header.stats:
                box.fit_header()

    def _build_context_bar(self):
        """Orta sütunun üstündeki bağlam şeridi (QFrame#contextBar): mod rozeti, başlık ya da
        kırıntı yolu, "Tek araca dön", tek satır açıklama ve satır içi not. İçeriği yalnız
        _update_context yazar. Şeridin hiçbir parçası pencerenin asgari genişliğini büyütmez:
        başlık, kırıntı yolu, açıklama ve not yatayda Ignored'dır (tam metin ipucunda)."""
        bar = QFrame()
        bar.setObjectName("contextBar")
        bl = QVBoxLayout(bar)
        bl.setContentsMargins(0, 0, 0, 2)
        bl.setSpacing(2)
        # Başlık satırı: yüksekliği moddan bağımsız (başlık / kırıntı yolu / "Tek araca dön"
        # gidip gelince altındaki Girdi-Parametreler-Çıktı bloğu zıplamaz: _update_context)
        self._ctx_row = QWidget()
        row = QHBoxLayout(self._ctx_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.mode_badge = QLabel()
        self.mode_badge.setObjectName("modeBadge")
        self.mode_badge.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        # Tek-araç modunda başlık (aracın adı); adım modunda tam kırıntı yolu metnini taşır ama
        # gizlidir (yerine tıklanabilir kırıntı yolu görünür). Eski ad korunur. Dar alanda '…'
        # ile kısalır; tam metin text() ve ipucunda.
        self.op_title = _FitLabel()
        f = self.op_title.font(); f.setBold(True); f.setPointSize(f.pointSize() + 2)
        self.op_title.setFont(f)
        # Kırıntı yolu: "Reçete › ROT13 › Atbash"; her adım düz bir düğme (tıklanınca o adım
        # seçilir). Sığmazsa baştan kısalır ("… › Atbash"): seçili adım her zaman görünür.
        self.crumb_bar = _Crumbs()
        self.crumb_bar.setObjectName("crumbBar")
        self.crumb_bar.setVisible(False)
        self.back_btn = QToolButton()
        self.back_btn.setText("Tek araca dön")
        self.back_btn.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.back_btn.setToolTip(
            "Reçeteden çıkar ve bu aracı, adımın şu anki parametre değerleriyle, kaynak metin "
            "üzerinde TEK ARAÇ olarak açar. Adım ve reçete değişmez.")
        self.back_btn.clicked.connect(self._back_to_tool)
        self.back_btn.setVisible(False)
        # Boş durum (araç seçilmedi): tek tıkla başlangıç önerisi
        self.start_btn = QToolButton()
        self.start_btn.setText("Otomatik analiz ile başla")
        self.start_btn.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.start_btn.setToolTip("Otomatik analiz (Magic) aracını seçer: girdiyi tanır ve "
                                  "adayları sıralar")
        self.start_btn.clicked.connect(lambda: self._select_tool_by_name(self._MAGIC))
        row.addWidget(self.mode_badge)
        row.addWidget(self.op_title, 1)
        row.addWidget(self.crumb_bar, 1)
        row.addWidget(self.back_btn)
        row.addWidget(self.start_btn)
        bl.addWidget(self._ctx_row)
        # Açıklama TEK satır (renk: _apply_theme): sığmayan kısım görünmez, tam metin ipucunda
        # ve sağ tık "Tam metni kopyala"da; uzun açıklama orta sütunu büyütmez.
        self.op_desc = _FitLabel()
        self.op_desc.setTextInteractionFlags(Qt.TextSelectableByMouse)
        bl.addWidget(self.op_desc)
        # Satır içi not (yalnız tek-araç modunda ve ekleme hedefi varken); açıklama satırının
        # YERİNE çıkar (şerit hep iki satır: Girdi bloğu zıplamaz). Bağlantı metnin BAŞINDA
        # durur: dar alanda ' …' ile kısalan, açıklayıcı son kısımdır (tam metin ipucunda).
        # Bağlantıya klavyeyle de ulaşılır (Tab ile odak, Enter ile ekle).
        self.ctx_note = _NoteLabel()
        self.ctx_note.setObjectName("contextNote")
        self.ctx_note.linkActivated.connect(self._on_context_link)
        self.ctx_note.setVisible(False)
        bl.addWidget(self.ctx_note)
        self.context_bar = bar

    def _build_toolbar(self):
        """Ana araç çubuğu: Çalıştır, Yazarken çalıştır, genel anahtar (+ açık araçtaki
        karşılığı), Tam Brute-Force, Pano."""
        tb = QToolBar("Ana araç çubuğu", self)
        tb.setObjectName("mainToolbar")
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextOnly)
        # Gizlenemez: Çalıştır, Yazarken çalıştır, genel anahtar ve Tam Brute-Force buradadır
        # (bağlam menüsünde "Ana araç çubuğu" öğesi çıkmaz; eski kayıt gizli açsa da görünür).
        tb.toggleViewAction().setVisible(False)
        self.main_toolbar = tb
        # "Yazarken çalıştır" araç çubuğunda onay kutusu olarak görünür (aç/kapa olduğu belli
        # olsun); eylemle eşli
        self.live_box = QCheckBox(self.act_live.text())
        self.live_box.setToolTip(self.act_live.toolTip())
        self.live_box.toggled.connect(self.act_live.setChecked)
        self.act_live.toggled.connect(self.live_box.setChecked)
        tb.addAction(self.act_run)
        tb.addWidget(self.live_box)
        tb.addSeparator()
        tb.addWidget(self.use_global_key)
        tb.addWidget(self.global_key)
        tb.addWidget(self.key_info)
        tb.addSeparator()
        tb.addAction(self.act_brute)
        tb.addAction(self.dock.toggleViewAction())
        self.addToolBar(Qt.TopToolBarArea, tb)
        # Eski adlar korunur: araç çubuğundaki düğmeler (.click / .isEnabled)
        self.run_btn = tb.widgetForAction(self.act_run)
        self.brute_btn = tb.widgetForAction(self.act_brute)

    def _build_menu(self):
        """Menüler (UX planı Aşama 4): Araç, Düzen, Reçete, Görünüm, Yardım. Araç çubuğu,
        şeritler ve reçete düğmelerindeki eylemlerin klavyeyle (Alt / F10) erişilen yolu; aynı
        QAction nesneleri (etkinlik/görünürlük her yerde aynı: "Kaynağa git" yalnız girdi
        kilitliyken görünür, kilitliyken girdiye yazanlar devre dışıdır)."""
        bar = self.menuBar()

        def menu(title, items):
            m = bar.addMenu(title)
            for a in items:
                if a is None:
                    m.addSeparator()
                else:
                    m.addAction(a)
            return m

        self.tool_menu = menu("Araç", [
            self.act_run, self.act_live, self.act_brute, self.act_vanity, self.act_balance, None,
            self.act_add_step, None,
            self.act_find_tool, self.act_focus_key, None, self.act_reset_params, self.act_spiral])
        self.edit_menu = menu("Düzen", [
            self.act_goto_src, self.act_upper, self.act_lower, self.act_strip_ws,
            self.act_pin_in, self.act_clear, None,
            self.act_swap, self.act_pin_out, self.act_copy, self.act_find, self.act_clear_out])
        self.recipe_main_menu = menu("Reçete", [
            self.act_undo, self.act_redo, None,
            self.act_add_root, self.act_add_child, self.act_clear_target, None,
            self.act_step_dup, self.act_step_dup_branch, self.act_step_insert,
            self.act_step_disable, None,
            self.act_step_up, self.act_step_down, self.act_step_del, self.act_step_del_branch, None,
            self.act_branch_keys, self.act_cmp_siblings, self.act_cmp_leaves, None,
            self.act_recipe_run, self.act_recipe_clear])
        # Ayırıcı elle sürüklenince işaret gerçek durumu izler (sonraki F7 doğru yöne gider)
        self.left_split.splitterMoved.connect(self._sync_collapse_action)
        self.view_menu = menu("Görünüm", [
            self.dock.toggleViewAction(), self.act_collapse_tools, self.act_wrap, None])
        self.recipe_pos_menu = self.view_menu.addMenu("Reçete konumu")
        self.recipe_pos_menu.addActions(list(self.recipe_pos_actions.values()))
        self.theme_menu = self.view_menu.addMenu("Tema")
        self.theme_menu.addActions(list(self.theme_actions.values()))
        self.view_menu.addSeparator()
        self.view_menu.addActions([self.act_font_in, self.act_font_out, self.act_font_reset])
        self.view_menu.addSeparator()
        self.view_menu.addAction(self.act_reset_layout)
        self.help_menu = menu("Yardım", [self.act_updates, self.act_repo, None, self.act_about])

    # --------------------------------------------------------------- görünüm
    @staticmethod
    def _scaled(total, ratio):
        """total'ı ratio oranında tamsayı parçalara böler (toplam korunur)."""
        s = sum(ratio)
        parts = [total * r // s for r in ratio]
        parts[-1] += total - sum(parts)
        return parts

    def _collapse_tools(self, collapse):
        """F7: araç listesini daraltır (reçete sol sütunun tamamını alır); yeniden basınca
        önceki oran geri gelir."""
        sizes = self.left_split.sizes()
        total = sum(sizes)
        if len(sizes) != 2:                 # reçete ayrı pencerede: sol sütunda yalnız liste
            self._sync_collapse_action()
            return
        if collapse:
            if sizes[0] > 0:
                self._tools_sizes = sizes
            self.left_split.setCollapsible(0, True)
            self.left_split.setSizes([0, total])
        else:
            prev = self._tools_sizes
            if not prev or prev[0] <= 0:
                prev = list(self._LEFT_RATIO)
            self.left_split.setSizes(self._scaled(total, prev) if total > 0 else list(prev))

    def _tools_collapsed(self):
        """Araç listesi gerçekten daraltılmış mı (sol sütunda reçete varken liste 0 px)?"""
        sizes = self.left_split.sizes()
        return len(sizes) == 2 and sizes[0] == 0 and sizes[1] > 0

    def _sync_collapse_action(self, *_):
        """"Araç listesini daralt" işaretini bölmenin gerçek durumuna eşler (sinyalsiz). Reçete
        ayrı penceredeyken sol sütunda yalnız liste vardır: eylem kapalıdır."""
        collapsed = self._tools_collapsed()
        self.act_collapse_tools.setEnabled(self._recipe_pos != "window")
        if self.act_collapse_tools.isChecked() != collapsed:
            self.act_collapse_tools.blockSignals(True)
            self.act_collapse_tools.setChecked(collapsed)
            self.act_collapse_tools.blockSignals(False)

    def _reset_layout(self):
        """Görünüm → Yerleşimi sıfırla: Pano ve araç çubuğu varsayılan yerine, bölmeler
        varsayılan oranlarına döner. Kayıt anahtarları silinmez (çıkışta yeni durum yazılır)."""
        self._set_recipe_pos("bottom")
        self._bottom_split = None
        self._step_col_user = None
        self.restoreState(self._default_state)
        self.dock.setFloating(False)
        self.dock.show()
        self.main_toolbar.show()
        if self.act_collapse_tools.isChecked():
            self.act_collapse_tools.setChecked(False)
        self._tools_sizes = None
        total = sum(self.main_split.sizes())
        left = min(self._LEFT_W, total // 2) if total > 0 else self._LEFT_W
        self.main_split.setSizes([left, max(total - left, 1)])
        lt = sum(self.left_split.sizes())
        self.left_split.setSizes(self._scaled(lt, self._LEFT_RATIO) if lt > 0
                                 else list(self._LEFT_RATIO))
        self._default_io_sizes()
        self._fit_recipe_columns()
        self._say("Yerleşim varsayılana döndürüldü")

    def _default_io_sizes(self):
        """Girdi : alt kap (Parametreler + Çıktı) varsayılan yükseklikleri (ilk açılış ve
        "Yerleşimi sıfırla"): 1 : 2. Parametreler alt kabın içinde içerik kadar yer alır
        (FitScroll); kalan yükseklik Çıktı'nındır."""
        it = sum(self.io_split.sizes())
        if it <= 0:                     # henüz gösterilmemiş pencere: gösterilince uygulanır
            self.io_split.setSizes(list(self._IO_RATIO))
            self._io_defaults_pending = True
            return
        self._io_defaults_pending = False
        self.io_split.setSizes(self._scaled(it, self._IO_RATIO))

    def _apply_theme(self):
        """Renkleri tema rollerinden (açık/koyu) yeniden uygular; tema değişince de çağrılır."""
        muted = theme.css("muted")
        self.count_lbl.setStyleSheet(f"color:{muted};")
        self.op_desc.setStyleSheet(f"color:{muted};")
        self.target_lbl.setStyleSheet(f"color:{muted};")
        self.crumb_bar.set_muted(muted)     # kırıntı başı ve ayırıcılar: soluk ama etkin metin
        self.key_info.setStyleSheet(f"color:{muted};")
        self._fit_key_info_width()
        if getattr(self, "_verify_role", None) and hasattr(self, "verify_band"):
            self.verify_band.setStyleSheet(f"color:{theme.css(self._verify_role)};")
        self._run_btn_css = None            # tema değişti: vurgu yeniden yazılır
        self._style_run_btn()
        self.mode_badge.setStyleSheet(
            f"QLabel#modeBadge {{ background:{theme.css('info_bg')}; color:{theme.css('link')};"
            f" font-weight:bold; border-radius:3px; padding:1px 6px; }}")
        if self._update_label is not None and self._update_link is not None:
            self._paint_update_link(*self._update_link)
        self._apply_input_palette()     # kilitli girdinin zemini temaya göre
        self._style_idle_link()         # panel zincir ikonunu yeniden boyadı (kapalıyken görünüm)
        self._update_context()          # satır içi notun bağlantı rengi
        self._update_tree_labels()      # hatalı / engellenen adımların renkleri
        self.recipe_empty.setStyleSheet(f"color:{muted};")
        self._apply_icons()             # ikonlar temanın metin renginde
        if getattr(self, "_pick_error", False):
            self._mark_pick_error(True)
        if self.pin_undo.isVisible() and self._pin_removed:
            self._on_pin_removed(self._pin_removed)     # bağlantı rengi
        self._refresh_palette_followers()

    def _refresh_palette_followers(self):
        """Paletten bir kez türetilip kendiliğinden yenilenmeyenler (tema / uygulama paleti
        değişince): Pano başlığındaki yüzdür / kapat simgeleri (biçem değişimi olayı QDockWidget'ın
        kendi düğme güncellemesidir) ve onay kutularının işaret rengi (_CheckAccent)."""
        QApplication.sendEvent(self.dock, QEvent(QEvent.StyleChange))
        _CheckAccent.refresh()

    def _style_run_btn(self):
        """Birincil eylem: yalnız Çalıştır düğmesine widget düzeyinde vurgu (accent rengi, yarı
        kalın; uygulama geneli QSS yok). Devre dışıyken biçem verilmez: diğer devre dışı
        düğmeler gibi görünür (kalın koyu gri metin etkin sanılırdı)."""
        btn = getattr(self, "run_btn", None)
        if btn is None:
            return
        css = (f"QToolButton {{ color:{theme.css('accent')}; font-weight:600; }}"
               if self.act_run.isEnabled() else "")
        if css != getattr(self, "_run_btn_css", None):
            self._run_btn_css = css
            btn.setStyleSheet(css)

    def _say(self, msg, kind="info", ms=None):
        """Durum çubuğuna SÜRELİ ileti yazar; dosyadaki tüm durum iletilerinin tek yolu.
        kind: 'info' (4 sn), 'warn' (6 sn), 'err' (8 sn); ms verilirse o süre geçerlidir."""
        if ms is None:
            ms = self._SAY_MS.get(kind, self._SAY_MS["info"])
        self.statusBar().showMessage(msg, ms)

    # ------------------------------------------------------------- Pano (UX planı Aşama 9)
    def _connect_pinboard(self):
        pb = self.pinboard
        pb.send_to_input.connect(self._pin_to_input)
        pb.send_to_global_key.connect(self._set_global_key_from_pin)
        pb.storage_problem.connect(self._on_pinboard_problem)
        pb.send_to_field.connect(self._pin_to_field)
        pb.item_removed.connect(self._on_pin_removed)
        pb.counts_changed.connect(self._on_pin_counts)
        pb.keys_changed.connect(self._on_pin_keys_changed)
        pb.set_field_provider(self._text_fields)
        self._apply_pin_fonts()

    def _on_pin_keys_changed(self):
        """İşaretli Pano anahtarları değişti: Pano kaynağını kullanan Otomatik analiz (tek araç
        ya da reçete düğümü) yazım durunca bir kez yeniden çalışır."""
        def uses(op, values):
            return (getattr(op, "accepts_pinned_keys", False)
                    and str((values or {}).get("key_sources", "")).startswith("Anahtar + "))
        tool = (self.current_op is not None and not isinstance(self.current_step, dict)
                and uses(self.current_op, self.params.values()))
        tree = any(uses(n["op"], n["values"]) for n in engine.walk(self.recipe))
        if not (tool or tree):
            return
        run_tool, run_tree = self._key_pending
        self._key_pending = (run_tool or tool, run_tree or tree)
        self._key_timer.start()

    def _text_fields(self):
        """"Alana gönder…" listesi: formda o an GÖRÜNEN metin parametreleri [(etiket, ad)]."""
        if self.current_op is None:
            return []
        hidden = set(self.params.hidden_names())
        return [(prm.label, name) for name, (prm, _w) in self.params._widgets.items()
                if prm.ptype in ("text", "multiline") and name not in hidden]

    def _pin_to_field(self, name, text):
        """Pano › "Alana gönder…": metin alana yazılır ve araç / adım yeniden çalışır."""
        if name not in self.params._widgets:
            return
        self.params.set_values({name: text})
        prm = self.params._widgets[name][0]
        self._say(f"Pano maddesi «{prm.label}» alanına yazıldı")
        self._after_param_edit()

    def _on_pin_removed(self, d):
        """Tek madde silindi: durum çubuğunda 6 sn "Geri al" bağlantısı (restore_item)."""
        self._pin_removed = dict(d) if isinstance(d, dict) else None
        if self._pin_removed is None:
            return
        text = str(self._pin_removed.get("text", ""))
        shown = text if len(text) <= 24 and "\n" not in text else f"{len(text)} kr"
        self.pin_undo.setText(
            f"«{html.escape(shown)}» {strings.PANO}'dan silindi · "
            f"<a href=\"undo\" style=\"color:{theme.css('link')};\">Geri al</a>")
        self.pin_undo.setToolTip(text if len(text) <= 4096 else cell_text(text))
        self.pin_undo.setVisible(True)
        self._pin_undo_timer.start()

    def _undo_pin_removal(self, *_):
        d, self._pin_removed = self._pin_removed, None
        self._hide_pin_undo()
        if d:
            self.pinboard.restore_item(d)
            self._say(f"{strings.PANO} maddesi geri alındı")

    def _hide_pin_undo(self):
        self._pin_undo_timer.stop()
        self.pin_undo.setVisible(False)

    def _on_pin_counts(self, total, keys):
        """Dock başlığı "📌 Pano · 6 madde · 2 anahtar adayı", durum çubuğu "Pano: 6". Menü /
        araç çubuğundaki aç-kapa eyleminin adı "📌 Pano" kalır. Başlık sığmazsa kısa biçime
        geçer (_fit_dock_title); tam sayılar durum çubuğundaki "Pano: N" ipucunda."""
        self._pin_counts = (total, keys)
        self._fit_dock_title()
        self.dock.toggleViewAction().setText("📌 " + strings.PANO)
        self.pin_status.setText(f"{strings.PANO}: {total}")
        self.pin_status.setToolTip(f"{total} madde · {keys} {strings.ANAHTAR_ADAYI}")
        self._apply_pin_fonts()

    def _dock_titles(self):
        """Pano başlığının uzundan kısaya biçimleri."""
        total, keys = getattr(self, "_pin_counts", (0, 0))
        head = "📌 " + strings.PANO
        if not total:
            return [head]
        return [f"{head} · {total} madde · {keys} {strings.ANAHTAR_ADAYI}",
                f"{head} · {total} madde · {keys} anahtar",
                f"{head} · {total} · {keys} anahtar",
                f"{head} · {total}"]

    def _dock_title_room(self):
        """Pano başlık çubuğunda metne kalan genişlik (yüzdür / kapat düğmelerinin solu)."""
        dock = self.dock
        if not dock.isVisible():
            return 1 << 20              # gösterilmeyen başlık: tam biçim (gösterilince yeniden)
        xs = [b.x() for b in dock.findChildren(QAbstractButton)
              if b.objectName().startswith("qt_dockwidget_") and b.isVisible()
              and b.parentWidget() is dock]
        right = min(xs) if xs else dock.width() - 2 * dock.style().pixelMetric(
            QStyle.PM_TitleBarButtonSize, None, dock)
        return right - 2 * dock.style().pixelMetric(QStyle.PM_DockWidgetTitleMargin, None, dock) - 8

    def _fit_dock_title(self):
        """Başlığın sığan en uzun biçimi (sığmayan başlık "… ad.." diye kesilip düğmeye değerdi)."""
        titles = self._dock_titles()
        room = self._dock_title_room()
        fm = self.dock.fontMetrics()
        title = next((t for t in titles if fm.horizontalAdvance(t) <= room), titles[-1])
        if self.dock.windowTitle() != title:
            self.dock.setWindowTitle(title)

    def _apply_pin_fonts(self):
        """Pano kartlarının metni eş aralıklı, veri kutularıyla aynı boyda (Ctrl+tekerlek ortak)."""
        zoom = getattr(self, "font_zoom", None)
        if zoom is None:
            return
        managed = zoom.widgets()
        for item in self.pinboard.items:
            sn = getattr(item, "snippet", None)
            if sn is not None and not any(w is sn for w in managed):
                sn.setFont(self._symbol_font(fonts.mono_font(zoom.pt())))
                zoom.add(sn)

    # ------------------------------------------------------- yazı boyutu ve tema (Aşama 10)
    def _load_font_pt(self):
        try:
            v = self._settings().value("ioFontPt", fonts.DEFAULT_PT)
            return fonts.clamp_pt(float(v))
        except Exception:
            return fonts.DEFAULT_PT

    def _on_font_zoom(self, pt):
        try:
            self._settings().setValue("ioFontPt", float(pt))
        except Exception:
            pass
        self._update_tree_labels()          # reçete çıktı sütunu
        self._say(f"Yazı boyutu: {pt:g} pt")

    def _apply_saved_theme(self):
        """Açılışta kayıtlı tema kipi ('theme': system | light | dark) uygulanır."""
        mode = self._text_value(self._settings(), "theme")
        if mode in theme.MODES and mode != theme.get_mode():
            theme.set_mode(mode)
        self.theme_actions[theme.get_mode()].setChecked(True)

    def _set_theme_mode(self, mode):
        """Görünüm > Tema (kalıcı: 'theme')."""
        if mode not in theme.MODES:
            return
        if mode != theme.get_mode():
            theme.set_mode(mode)
        self.theme_actions[mode].setChecked(True)
        try:
            self._settings().setValue("theme", mode)
        except Exception:
            pass

    # ------------------------------------------------------- reçete konumu (Aşama 6c)
    def _set_recipe_pos(self, pos):
        """Görünüm > Reçete konumu: Altta (varsayılan) / Yanda (sol sütun yatay bölünür, reçete
        tam yükseklik) / Ayrı pencere (kapatınca sol sütuna döner). Kalıcı: 'recipePos',
        ayrı pencerenin geometrisi 'recipeWin'."""
        if pos not in self._RECIPE_POS:
            pos = "bottom"
        prev = self._recipe_pos
        self.recipe_pos_actions[pos].setChecked(True)
        if pos == prev:
            return
        if prev == "bottom":
            # Kullanıcının "Altta" oranları bellekte kalır: dönünce geri gelir, kapanışta
            # 'mainSplit' / 'leftSplit' bunlarla yazılır (varsayılanı yalnız "Yerleşimi sıfırla" verir)
            self._bottom_split = (self.main_split.saveState(), self.left_split.saveState())
        if prev == "window":
            self._save_recipe_win()
            self._attach_recipe_box()
        self._recipe_pos = pos
        left = self.left_split
        if pos == "window":
            self._detach_recipe_box()
            left.setOrientation(Qt.Vertical)
            # sol sütunda yalnız araç listesi: "Altta" genişliği (Yanda'nın geniş sütunu değil)
            if not self._restore_bottom_split(main_only=True):
                self._set_left_width(self._LEFT_W)
        elif pos == "side":
            left.setOrientation(Qt.Horizontal)
            lt = max(sum(left.sizes()), 1)
            left.setSizes(self._scaled(max(lt, self._SIDE_W), (240, 320)))
            self._set_left_width(self._SIDE_W)
        else:
            left.setOrientation(Qt.Vertical)
            if not self._restore_bottom_split():
                lt = sum(left.sizes())
                left.setSizes(self._scaled(lt, self._LEFT_RATIO) if lt > 0
                              else list(self._LEFT_RATIO))
                self._set_left_width(self._LEFT_W)
        self._sync_collapse_action()
        try:
            self._settings().setValue("recipePos", pos)
        except Exception:
            pass
        self._say("Reçete konumu: " + self.recipe_pos_actions[pos].text())

    def _restore_bottom_split(self, main_only=False):
        """Bellekteki "Altta" bölme oranlarını uygular; kayıt yoksa False."""
        saved = self._bottom_split
        if not saved:
            return False
        ok = self.main_split.restoreState(saved[0])
        if not main_only:
            ok = self.left_split.restoreState(saved[1]) and ok
            self.left_split.setOrientation(Qt.Vertical)
        return ok

    def _set_left_width(self, width):
        total = sum(self.main_split.sizes())
        if total <= 0:
            self.main_split.setSizes([width, 1000])
            return
        left = min(width, max(total // 2, 1))
        self.main_split.setSizes([left, max(total - left, 1)])

    def _detach_recipe_box(self):
        """Reçete bölümü ayrı (üst düzey) pencere olur; geometri 'recipeWin'den."""
        box = self.recipe_box
        box.setParent(None)
        box.setWindowFlags(Qt.Window)
        box.setWindowTitle(f"{strings.RECETE} — Kripto Araç Kutusu")
        if self.testAttribute(Qt.WA_DontShowOnScreen):     # gösterilmeyen pencerenin yardımcısı
            box.setAttribute(Qt.WA_DontShowOnScreen, True)
        box.installEventFilter(self)
        if not self._restore_bytes(box.restoreGeometry,
                                   self._settings().value("recipeWin")):
            box.resize(420, 720)
        box.show()
        box.raise_()

    def _attach_recipe_box(self):
        """Ayrı penceredeki reçete sol sütuna geri takılır (adım seçimi aynen çalışır)."""
        box = self.recipe_box
        if not box.isWindow():
            return
        box.removeEventFilter(self)
        box.hide()
        box.setWindowFlags(Qt.Widget)
        self.left_split.insertWidget(1, box)
        box.show()
        self.left_split.setSizes(self._scaled(max(sum(self.left_split.sizes()), 2),
                                              self._LEFT_RATIO))

    def _save_recipe_win(self):
        box = getattr(self, "recipe_box", None)
        if box is not None and box.isWindow():
            try:
                self._settings().setValue("recipeWin", box.saveGeometry())
            except Exception:
                pass

    # ------------------------------------------------------- hızlı ekle (Aşama 7)
    def _open_quick_add(self):
        """Araç listesi daraltılmışken Ctrl+K: küçük açılır pencere (Enter = aç, Shift+Enter =
        hedefe alt adım)."""
        qa = self._quick_add
        if qa is None:
            qa = QuickAdd(parent=self)
            qa.open_requested.connect(self._quick_open)
            qa.add_requested.connect(lambda name: self._add_to_recipe(name))
            self._quick_add = qa
        qa.set_names({c: [o.name for o in self.registry.by_category(c)]
                      for c in self.registry.categories()})
        anchor = self.centralWidget() or self
        pos = anchor.mapToGlobal(QPoint(8, 8))
        qa.popup_at(pos)

    def _quick_open(self, name):
        self._select_tool_by_name(name)
        self.input.setFocus(Qt.OtherFocusReason)

    # ------------------------------------------------------- dallandır / karşılaştır (Aşama 9)
    def _branch_with_keys(self, *_):
        """"Anahtar adaylarıyla dallandır…": Pano'nun anahtar adayı maddeleri onay kutulu listede;
        seçilenler için seçili adım kardeş olarak çoğaltılır (isteğe bağlı dalıyla), kopyada
        anahtar = madde ve genel anahtar bağı yok. En çok 20 kopya; tek geri alma kaydı."""
        node = self._step_or_warn("Dallandırmak")
        if node is None:
            return
        kname = key_param(node["op"])
        if kname is None:
            self._say(f"«{node['op'].name}» anahtar almıyor — dallandırılamaz", "warn")
            return
        keys = self.pinboard.key_texts()
        if not keys:
            self._say(f"{strings.PANO}'da {strings.ANAHTAR_ADAYI} işaretli madde yok", "warn")
            return
        got = self._pick_branch_keys(keys)
        if not got:
            return
        chosen, with_branch = got
        if not chosen:
            return
        dropped = max(0, len(chosen) - self._BRANCH_KEYS_MAX)
        self._record(f"«{node['op'].name}» {min(len(chosen), self._BRANCH_KEYS_MAX)} anahtarla "
                     f"dallandırıldı")
        made = engine.branch_with_keys(self.recipe, node, chosen, kname,
                                       with_branch=with_branch, limit=self._BRANCH_KEYS_MAX)
        self._rebuild_recipe_tree(select=node)
        self._say(f"{len(made)} kardeş adım eklendi" + (
            f" · {dropped} anahtar atlandı (en çok {self._BRANCH_KEYS_MAX})" if dropped else ""),
            "warn" if dropped else "info")

    def _pick_branch_keys(self, keys):
        """Onay kutulu anahtar listesi; (seçilenler, dalıyla mı) ya da vazgeçilince None."""
        dlg, lst, branch = self._branch_keys_dialog(keys)
        if dlg.exec() != QDialog.Accepted:
            return None
        chosen = [lst.item(i).data(Qt.UserRole) for i in range(lst.count())
                  if lst.item(i).checkState() == Qt.Checked]
        return chosen, branch.isChecked()

    def _branch_keys_dialog(self, keys):
        """"Anahtar adaylarıyla dallandır" kutusu: (pencere, anahtar listesi, "dalıyla" kutusu)."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Anahtar adaylarıyla dallandır")
        v = QVBoxLayout(dlg)
        v.addWidget(QLabel(f"Seçilen her anahtar için adım kardeş olarak çoğaltılır "
                           f"(en çok {self._BRANCH_KEYS_MAX})."))
        lst = QListWidget()
        for k in keys:
            it = QListWidgetItem(k.replace("\n", "⏎"))
            it.setData(Qt.UserRole, k)
            it.setToolTip(cell_text(k))
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked)
            lst.addItem(it)
        v.addWidget(lst, 1)
        branch = QCheckBox("Alt dalıyla birlikte çoğalt")
        v.addWidget(branch)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Dallandır")
        bb.button(QDialogButtonBox.Cancel).setText("Vazgeç")
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        v.addWidget(bb)
        dlg.resize(420, 360)
        return dlg, lst, branch

    def _compare_rows(self, nodes):
        rows = []
        for n in nodes:
            out = n.get("result")
            if n.get("error"):
                out = n.get("error_text") or ""
            _short, full = self._param_summary(n["op"], n["values"], self._uses_global_key(n))
            rows.append({"path": " › ".join(x["op"].name for x in self._chain(n)),
                         "params": full, "output": out or "", "node_id": n})
        return rows

    def _compare_siblings(self, *_):
        node = self._step_or_warn("Karşılaştırmak")
        if node is None:
            return
        sibs = node["parent"]["children"] if node["parent"] is not None else self.recipe
        self._open_compare(list(sibs), f"Kardeşleri karşılaştır — {node['op'].name}")

    def _compare_leaves(self, *_):
        node = self._step_or_warn("Karşılaştırmak")
        if node is None:
            return
        leaves = [n for n in engine.walk([node]) if not n["children"]]
        self._open_compare(leaves, f"Dalın yapraklarını karşılaştır — {node['op'].name}")

    def _open_compare(self, nodes, title):
        """CompareWindow (tek pencere; yeni karşılaştırma açık pencereyi doldurur). Satıra çift
        tık / Enter o adımı seçer."""
        dlg = self._live(self._compare_dlg)
        rows = self._compare_rows(nodes)
        if dlg is None:
            dlg = CompareWindow(rows, title, self)
            dlg.setAttribute(Qt.WA_DeleteOnClose, True)
            dlg.row_activated.connect(self._compare_activated)
            self._compare_dlg = dlg
        else:
            dlg.setWindowTitle(title)
            dlg.set_rows(rows)
        dlg.show()
        dlg.raise_()

    def _compare_activated(self, node):
        if isinstance(node, dict) and self._node_path(node) is not None:
            self._select_step(node)
        else:
            self._say("Bu adım artık reçetede yok", "warn")

    # ------------------------------------------------------------- güncelleme
    def _check_updates(self, manual=False):
        self._manual_check = manual
        if manual:
            self._say("Güncellemeler denetleniyor…")
        self.update_checker.start()

    def _update_status(self, text, ms):
        """Güncelleme denetiminin sonucunu durum çubuğuna yazar. Kendiliğinden (açılıştaki)
        denetimin sonucu, ekranda hâlâ duran pano uyarısını ezmez: uyarı veri kaybıyla ilgilidir,
        denetim sonucu ise istenmeden gelen bir bilgidir (yeni sürüm bağlantısı yine eklenir)."""
        if (not self._manual_check and self._pinboard_msg
                and self.statusBar().currentMessage() == self._pinboard_msg):
            return
        self._say(text, ms=ms)

    def _on_update_available(self, latest, url):
        # Uzak yanıt güvenilmez: sürüm biçiminde değilse (ör. vekil sunucunun HTML sayfası)
        # "yeni sürüm" sayılmaz; biçim uysa bile etikete (zengin metin) kaçışlanarak konur.
        latest = str(latest).strip()
        if len(latest) > 40 or not re.fullmatch(r"v?\d+(\.\d+){0,3}([-+.][0-9A-Za-z.+-]*)?", latest):
            self._on_update_failed("Sunucudan geçersiz sürüm yanıtı geldi")
            return
        latest = latest.lstrip("v")
        if self._update_label is None:
            self._update_label = QLabel()
            # bağlantı tarayıcıda açılmaz: tıklayınca güncelleme sorusu gelir (bkz. _offer_update)
            self._update_label.linkActivated.connect(lambda *_: self._offer_update())
            self.statusBar().addPermanentWidget(self._update_label)
        self._update_link = (latest, url)
        self._paint_update_link(latest, url)
        self._update_status(f"Yeni sürüm mevcut: v{latest}", 6000)
        manual = self._manual_check
        self._manual_check = False
        if manual:
            self._offer_update()

    # ---- otomatik güncelleme (v1.34) ----
    def _offer_update(self):
        """Yeni sürümü indirip kurmayı önerir; kaynaktan çalışırken yalnız bağlantı verir."""
        if not self._update_link or getattr(self, "_update_dl", None) is not None:
            return
        latest, url = self._update_link
        notes = f"{RELEASES_URL}/tag/v{latest}"
        kind = _updater.install_kind()
        box = QMessageBox(self)
        box.setWindowTitle("Güncelleme")
        box.setTextFormat(Qt.PlainText)
        if kind == "source":
            box.setIcon(QMessageBox.Information)
            box.setText(f"Yeni sürüm mevcut: v{latest}\nMevcut sürüm: v{APP_VERSION}\n\n"
                        "Kaynaktan çalıştırıldığı için otomatik güncellenmez; depoyu güncelleyin "
                        f"ya da sürümü indirin:\n{url}")
            b_notes = box.addButton("Sürüm sayfası", QMessageBox.ActionRole)
            box.addButton("Kapat", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is b_notes:
                QDesktopServices.openUrl(QUrl(notes))
            return
        how = ("kurulum dosyasını indirip eskisinin üzerine kuracak" if kind == "installed"
               else "yeni exe'yi indirip bu dosyanın yerine koyacak")
        box.setIcon(QMessageBox.Question)
        box.setText(f"Yeni sürüm mevcut: v{latest}\nMevcut sürüm: v{APP_VERSION}\n\n"
                    f"Şimdi güncellensin mi? Program {how} ve yeniden açılacak. Dosya GitHub'ın "
                    "SHA-256 özetiyle doğrulanır. Ayarlar ve Pano korunur.")
        b_go = box.addButton("Şimdi güncelle", QMessageBox.AcceptRole)
        b_notes = box.addButton("Sürüm notları", QMessageBox.ActionRole)
        box.addButton("Sonra", QMessageBox.RejectRole)
        box.setDefaultButton(b_go)
        box.exec()
        if box.clickedButton() is b_notes:
            QDesktopServices.openUrl(QUrl(notes))
        elif box.clickedButton() is b_go:
            self._start_update(latest, kind)

    def _start_update(self, latest, kind):
        from PySide6.QtWidgets import QProgressDialog
        dl = _updater.UpdateDownloader(latest, kind, self)
        self._update_dl = dl
        prog = QProgressDialog(f"v{latest} indiriliyor…", "İptal", 0, 100, self)
        prog.setWindowTitle("Güncelleme")
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(0)
        prog.setAutoClose(False)
        prog.setAutoReset(False)
        prog.canceled.connect(dl.cancel)
        self._update_prog = prog

        def on_progress(got, total):
            if total > 0:
                prog.setValue(min(100, int(got * 100 / total)))
                prog.setLabelText(f"v{latest} indiriliyor… {got // 1048576} / "
                                  f"{total // 1048576} MB")

        def finish():
            self._update_dl = None
            self._update_prog = None
            prog.close()
            prog.deleteLater()
            dl.deleteLater()

        def on_failed(err):
            cancelled = dl._cancel
            finish()
            if cancelled:
                self._say("Güncelleme iptal edildi", ms=4000)
                return
            QMessageBox.warning(self, "Güncelleme",
                                f"Güncelleme yapılamadı: {err}\n\nSürümü elle indirebilirsiniz:\n"
                                f"{RELEASES_URL}/tag/v{latest}")

        def on_ok(path):
            cancelled = dl._cancel
            finish()
            if cancelled:   # iptal, indirme bittikten sonra ama kurulumdan önce basıldı
                try:
                    os.remove(path)
                except OSError:
                    pass
                self._say("Güncelleme iptal edildi", ms=4000)
                return
            self._install_update(path, kind, latest)

        dl.progress.connect(on_progress)
        dl.failed.connect(on_failed)
        dl.finished_ok.connect(on_ok)
        prog.setValue(0)
        dl.start()

    def report_update_failed(self):
        """Kurulum iptal olup eski program '--update-failed' ile açıldığında gösterilir."""
        QMessageBox.warning(self, "Güncelleme",
                            "Güncelleme kurulamadı; program önceki sürümüyle yeniden açıldı "
                            f"(v{APP_VERSION}).\n\nTekrar denemek için Yardım → Güncellemeleri "
                            f"denetle, ya da sürümü elle indirin:\n{RELEASES_URL}")

    def _install_update(self, path, kind, latest):
        try:
            if kind == "installed":
                _updater.apply_installer(path)
            else:
                _updater.apply_portable(path)
        except _updater.UpdateError as e:
            QMessageBox.warning(self, "Güncelleme",
                                f"Güncelleme kurulamadı: {e}\n\nSürümü elle indirebilirsiniz:\n"
                                f"{RELEASES_URL}/tag/v{latest}")
            return
        except OSError as e:
            QMessageBox.warning(self, "Güncelleme",
                                f"Güncelleme başlatılamadı ({type(e).__name__}).\n\n"
                                f"{RELEASES_URL}/tag/v{latest}")
            return
        self._say(f"v{latest} kuruluyor; program yeniden açılacak…")
        # durum kaydedilir, yardımcı pencereler kapanır; ardından uygulama çıkar
        self.close()
        QApplication.instance().quit()

    def _paint_update_link(self, latest, url):
        """'Yeni sürüm' bağlantısını tema rengiyle yazar (sürüm ve adres kaçışlanır)."""
        self._update_label.setText(
            f'<a href="update" style="color:{theme.css("err")};">'
            f'🔔 Yeni sürüm v{html.escape(latest)} — güncelle</a>')

    def _on_up_to_date(self, cur):
        if self._update_label is not None:
            # Önceki denetimden kalan "yeni sürüm" bağlantısı artık geçerli değil
            self.statusBar().removeWidget(self._update_label)
            self._update_label.deleteLater()
            self._update_label = None
            self._update_link = None
        self._update_status(f"✔ En güncel sürüm (v{cur})", 4000)
        if self._manual_check:
            QMessageBox.information(self, "Güncelleme",
                                    f"En güncel sürümü kullanıyorsunuz (v{cur}).")
        self._manual_check = False

    def _on_update_failed(self, err):
        self._update_status("Güncelleme denetimi başarısız (bağlantı yok?)", 4000)
        if self._manual_check:
            QMessageBox.warning(self, "Güncelleme",
                                f"Güncelleme denetimi başarısız:\n{err}")
        self._manual_check = False

    def _about(self):
        QMessageBox.about(self, "Hakkında",
                          f"<b>Kripto Araç Kutusu</b> v{APP_VERSION}<br><br>"
                          f"PySide6 tabanlı kripto/çözme araç kutusu.<br>"
                          f'<a href="{REPO_URL}">{REPO_URL}</a>')

    # ------------------------------------------------- girdi/çıktı istatistikleri
    @staticmethod
    def _text_stats(s: str) -> str:
        """Metin için tek satırlık özet: karakter/harf/rakam/boşluk/satır + en sık karakter."""
        if not s:
            return "boş"
        n = len(s)
        letters = sum(c.isalpha() for c in s)
        digits = sum(c.isdigit() for c in s)
        spaces = sum(c.isspace() for c in s)
        lines = s.count("\n") + 1
        # en sık görünür karakter (boşluk hariç, büyük/küçük harf duyarsız)
        cnt = Counter(c.lower() for c in s if not c.isspace())
        top = ""
        if cnt:
            ch, k = cnt.most_common(1)[0]
            shown = f"{ch}' (0x{_raw.raw_byte(ch):02X})" if _raw.is_raw(ch) else f"{ch}'"
            top = f"  ·  en sık: '{shown} ×{k}"
        uniq = len(set(s))
        raw = _raw.raw_count(s)
        rawtxt = f"  ·  {raw} ham bayt" if raw else ""
        return (f"{n} karakter  ·  {letters} harf  ·  {digits} rakam  ·  "
                f"{spaces} boşluk  ·  {lines} satır  ·  {uniq} benzersiz{rawtxt}{top}")

    # ------------------------------------------------- pencere durumu kalıcılığı
    @staticmethod
    def _settings():
        """Uygulamanın QSettings nesnesi (gui.settings.settings: yardımcı pencerelerle aynı
        kaynak; CRYPTO_TOOLBOX_HOME ayarlıysa INI dosyası)."""
        return _app_settings()

    @classmethod
    def _backup_path(cls):
        """Ayar yedeğinin yolu: taşınabilir klasör ya da ~/.crypto_toolbox (pano ile aynı yer)."""
        return (portable_home() or Path.home() / ".crypto_toolbox") / cls._BACKUP_NAME

    @staticmethod
    def _json_value(v):
        """QSettings değerini JSON'a yazılabilir biçime çevirir (bayt dizisi → base64)."""
        if isinstance(v, QByteArray):
            return {"__bytes__": base64.b64encode(bytes(v.data())).decode("ascii")}
        if isinstance(v, (bytes, bytearray)):
            return {"__bytes__": base64.b64encode(bytes(v)).decode("ascii")}
        if v is None or isinstance(v, (bool, int, float, str)):
            return v
        if isinstance(v, (list, tuple)):
            return [MainWindow._json_value(x) for x in v]
        if isinstance(v, dict):
            return {str(k): MainWindow._json_value(x) for k, x in v.items()}
        return str(v)

    def _backup_settings(self):
        """Güvenlik ağı: bu sürümün İLK açılışında, kayıt geri yüklenmeden önce tüm QSettings
        anahtarlarını bir kez settings_backup.json'a yazar ({"created", "app_version", "keys"};
        bayt değerleri {"__bytes__": base64}). Yapıldığı 'settingsBackupDone' ile işaretlenir.
        Hiç ayar yoksa (ilk kurulum) dosya yazılmaz, yalnız işaret konur. Önceden kalmış yedek
        dosyası ezilmez (en eski yedek en değerlisidir). Yazılamazsa işaret konmaz (sonraki
        açılışta yeniden denenir); hiçbir hata açılışı durdurmaz."""
        try:
            st = self._settings()
            try:
                if st.value(self._BACKUP_FLAG, False, type=bool):
                    return
            except Exception:
                pass                    # bozuk işaret: yedek yeniden denenir
            keys = [k for k in st.allKeys() if k != self._BACKUP_FLAG]
            if keys:
                data = {}
                for k in keys:
                    try:
                        data[k] = self._json_value(st.value(k))
                    except Exception:
                        data[k] = None
                path = self._backup_path()
                if not path.exists():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    doc = {"created": datetime.datetime.now().isoformat(timespec="seconds"),
                           "app_version": APP_VERSION, "keys": data}
                    tmp = path.with_name(path.name + ".tmp")
                    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1),
                                   encoding="utf-8")
                    os.replace(tmp, path)
            st.setValue(self._BACKUP_FLAG, True)
            st.sync()
        except Exception:
            pass

    @staticmethod
    def _restore_bytes(restore, value):
        """Kayıtlı geometri/bölme durumunu uygular. Bozuk kayıt (QByteArray olmayan değer)
        yok sayılır: tek bir bozuk anahtar açılışı ya da kalan geri yüklemeyi durdurmaz."""
        if isinstance(value, QByteArray):
            try:
                return bool(restore(value))
            except Exception:
                pass
        return False

    @staticmethod
    def _text_value(st, key):
        """Metin ayarını okur; okunamayan (bozuk) kayıt boş sayılır, açılışı durdurmaz."""
        try:
            v = st.value(key, "", type=str)
        except Exception:
            return ""
        return v if isinstance(v, str) else ""

    @staticmethod
    def _bool_value(st, key, default):
        """Doğru/yanlış ayarını okur; okunamayan (bozuk) kayıt varsayılan sayılır."""
        try:
            return bool(st.value(key, default, type=bool))
        except Exception:
            return default

    def _load_name_list(self, key):
        """JSON ad listesi ayarı (ör. 'keyUnlinked') → küme; bozuk kayıt boş sayılır."""
        try:
            data = json.loads(self._text_value(self._settings(), key) or "[]")
        except Exception:
            return set()
        return {x for x in data if isinstance(x, str)} if isinstance(data, list) else set()

    def _load_key_unlinked(self):
        """Bağı çözülmüş araç adları ('keyUnlinked'). Kayıt hiç yoksa (önceki sürümden ilk
        açılış) bir kez göç edilir: önceki sürüm genel anahtarı alana kopyalardı ve kullanıcı
        alanı elle değiştirebilirdi. Genel anahtar açıkken kaydedilmiş son aracın anahtarı genel
        anahtardan farklıysa o araç bağsız başlar (son oturumun sonucu değişmez). Göçün sonucu
        (boş liste de olsa) yazılır: göç bir kez yapılır."""
        st = self._settings()
        try:
            if st.contains("keyUnlinked"):
                return self._load_name_list("keyUnlinked")
        except Exception:
            return set()
        names = set()
        try:
            last = self._text_value(st, "lastTool")
            op = self.registry.get(last) if last else None
            kname = key_param(op) if op is not None else None
            gkey = self._text_value(st, "globalKey")
            if kname and gkey and self._bool_value(st, "useGlobalKey", False):
                saved = json.loads(self._text_value(st, "lastToolParams") or "null")
                if isinstance(saved, dict) and kname in saved and str(saved[kname]) != gkey:
                    names.add(op.name)
        except Exception:
            names = set()
        try:
            st.setValue("keyUnlinked", json.dumps(sorted(names), ensure_ascii=False))
        except Exception:
            pass
        return names

    def _load_tool_params(self):
        """'toolParams' (JSON: araç adı → parametre değerleri); bozuk kayıt / öğe yok sayılır."""
        try:
            data = json.loads(self._text_value(self._settings(), "toolParams") or "{}")
        except Exception:
            return {}
        if not isinstance(data, dict):
            return {}
        return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, dict)}

    def _restore_window_state(self):
        st = self._settings()
        # boyut/konum + maximize; kayıt yoksa (ilk açılış) ekranın %90'ı, ortalanmış
        if not self._restore_bytes(self.restoreGeometry, st.value("geometry")):
            self._fit_to_screen()
        # dock (Pano) ve araç çubuğu konumu/boyutu. saveState sürümü değişmez: araç çubuğu
        # olmayan eski kayıt da yüklenir, Pano yerini ve genişliğini korur.
        state = st.value("windowState")
        self._restore_bytes(self.restoreState, state)
        self.main_toolbar.show()        # gizlenemez (bu sürümün ara derlemesi gizli kaydetmiş olabilir)
        # Kapatılmış Pano windowState'e GÖRÜNÜR yazılır, gizliliği bu isteğe bağlı anahtardadır
        # (_window_state): eski sürüm anahtarı yok sayar ve Pano'yu açık gösterir.
        if self._pinboard_closed_in(st, state):
            self.dock.hide()
        # UI toggle'ları
        self.live_chk.setChecked(st.value("live", False, type=bool))
        self.act_wrap.setChecked(self._bool_value(st, "wrapOutput", True))
        self.use_global_key.setChecked(st.value("useGlobalKey", False, type=bool))
        self.global_key.setText(self._text_value(st, "globalKey"))
        # Girdi/çıktı metni
        self.input.setPlainText(self._text_value(st, "inputText"))
        self.output.setPlainText(self._text_value(st, "outputText"))
        # Bölme oranları + son araç: pencere gösterilip son boyutuna ulaşınca uygula
        QTimer.singleShot(0, self._startup_deferred)

    def _fit_to_screen(self):
        """İlk açılış: pencere bulunduğu ekranın kullanılabilir alanının %90'ı, ortalanmış."""
        scr = self.screen() or QApplication.primaryScreen()
        if scr is None:
            return
        area = scr.availableGeometry()
        w, h = int(area.width() * 0.9), int(area.height() * 0.9)
        self.resize(w, h)
        self.move(area.x() + (area.width() - w) // 2, area.y() + (area.height() - h) // 2)

    def _startup_deferred(self):
        """Açılışın ertelenmiş bölümü: oturumu geri yükler, SONRA pano dosyasının yükleme
        uyarısını (varsa) bir kez durum çubuğunda gösterir. Uyarı, pano kurulurken — sinyal
        bağlanmadan önce — yayıldığı için buradan gösterilir; geri yüklemeden sonra gelir ki
        onun durum iletileri ('Reçete: N adım', '✔ araç …') uyarıyı ezmesin."""
        try:
            self._restore_deferred()
        finally:
            self._on_pinboard_problem(getattr(self.pinboard, "_load_warn", ""))

    def _on_pinboard_problem(self, msg):
        """Pano dosyası okunamadı / kaydedilemedi. Uyarı pano panelinde kalıcı olarak durur;
        gözden kaçmasın diye durum çubuğunda da süreli olarak gösterilir."""
        if msg:
            self._pinboard_msg = f"⚠ {msg}"
            self._say(self._pinboard_msg, "err")

    def _restore_deferred(self):
        st = self._settings()
        self._restore_bytes(self.main_split.restoreState, st.value("mainSplit"))  # sol/orta oranı
        if not self._restore_io_split(st):                                         # girdi | alt kap
            self._default_io_sizes()
        self._restore_bytes(self.left_split.restoreState, st.value("leftSplit"))  # ağaç/reçete
        self._restore_recipe_pos(st)           # Altta / Yanda / Ayrı pencere
        self._sync_collapse_action()           # araç listesi daraltılmış kaydedildiyse F7 işaretli
        self._restore_recipe(run=False)        # reçete ağacını geri yükle
        last = self._text_value(st, "lastTool")
        # Düğüm modunda kapatıldıysa aynı düğüm yeniden seçilir (aynı adlı ARAÇ değil; yoksa
        # araç varsayılan parametrelerle açılıp reçete sonucundan farklı bir çıktı gösterirdi).
        try:
            node = self._node_at(json.loads(self._text_value(st, "lastNode") or "null"))
        except Exception:
            node = None
        if node is not None and node["op"].name == last and id(node) in self._item_for:
            self.recipe_tree.setCurrentItem(self._item_for[id(node)])   # → _load_node → çalıştır
            return
        if self.recipe:
            self._run_recipe()                 # ara/nihai sonuçları taze olarak hesapla
        if last:
            # Son aracın parametreleri de geri yüklenir (_on_select içinde, çalıştırmadan
            # önce); yoksa kayıtlı çıktı varsayılan anahtarla hesaplanan sonuçla ezilirdi.
            try:
                saved = json.loads(self._text_value(st, "lastToolParams") or "null")
            except Exception:
                saved = None
            self._restore_params = saved if isinstance(saved, dict) else None
            self._restoring = True
            try:
                self._select_tool_by_name(last)    # çıktı taze olarak yeniden hesaplanır
            finally:
                self._restore_params = None
                self._restoring = False

    def _restore_recipe_pos(self, st):
        """Kayıtlı reçete konumu ('recipePos'; yoksa Altta). Yanda: 'mainSplitSide' /
        'leftSplitSide' (yoksa varsayılan genişlikler); Ayrı pencere: 'recipeWin'."""
        pos = self._text_value(st, "recipePos")
        if pos not in self._RECIPE_POS or pos == "bottom":
            return
        self._set_recipe_pos(pos)
        if pos == "side":
            self._restore_bytes(self.main_split.restoreState, st.value("mainSplitSide"))
            if self._restore_bytes(self.left_split.restoreState, st.value("leftSplitSide")):
                self.left_split.setOrientation(Qt.Horizontal)

    def _restore_io_split(self, st):
        """Girdi | alt kap bölmesi (UX planı Aşama 5). Yeni kayıt 'ioSplit2'. Yoksa eski üç
        bölmeli 'ioSplit' (Girdi / Parametreler / Çıktı) üç widget'lı geçici bir bölmede
        doğrulanır ve kayıtlı boyları [s0, s1 + s2] olarak uygulanır (eski kaydı iki bölmeye
        doğrudan yüklemek oranı bozar). Eski anahtar silinmez, üzerine de yazılmaz (eski sürüm
        onu okur). Uygulandıysa True."""
        if self._restore_bytes(self.io_split.restoreState, st.value("ioSplit2")):
            return True
        old = st.value("ioSplit")
        tmp = QSplitter(Qt.Vertical)
        for _ in range(3):
            tmp.addWidget(QWidget())
        try:
            if not self._restore_bytes(tmp.restoreState, old):
                return False
        finally:
            tmp.deleteLater()
        sizes = self._splitter_sizes(old)
        if len(sizes) != 3 or min(sizes) < 0 or sum(sizes) <= 0:
            return False
        self.io_split.setSizes([sizes[0], sizes[1] + sizes[2]])
        return True

    @staticmethod
    def _splitter_sizes(state):
        """QSplitter.saveState baytlarındaki kayıtlı bölme boyları (gösterilmemiş bölmenin
        sizes()'ı geri yüklenen boyları vermez); okunamazsa []."""
        try:
            ds = QDataStream(state)
            if ds.readInt32() != 0xff or ds.readInt32() not in (0, 1):   # QSplitter işareti/sürüm
                return []
            n = ds.readUInt32()
            if n > 64:
                return []
            sizes = [ds.readInt32() for _ in range(n)]
            return sizes if ds.status() == QDataStream.Ok else []
        except Exception:
            return []

    # --- reçete ağacı serileştirme (kalıcılık) ---
    def _serialize_recipe(self):
        """Kayıt biçimi (recipe_engine.serialize): adlar + parametreler + yalnız True olan
        bayraklar (key_linked …); sonuç/üst bağı kaydedilmez, yeniden hesaplanır."""
        return engine.serialize(self.recipe)

    def _deserialize_recipe(self, data):
        """recipe_engine.deserialize: bilinmeyen araç dalıyla atlanır; kayıtlı değerler güncel
        parametre varsayılanlarıyla birleşir (eski davranış değerleri: _saved_values). Kayıtta
        'key_linked' yoksa adım genel anahtara bağsızdır (eski reçetenin sonucu değişmez)."""
        return engine.deserialize(data, self.registry)

    def _restore_recipe(self, run=True):
        self._undo.clear()
        self._refresh_undo_actions()
        st = self._settings()
        self.recipe_src = self._text_value(st, "recipeSrc")
        recj = self._text_value(st, "recipe")
        if not recj:
            return
        self.recipe_target = None       # önceki ağacın adımı hedef kalmasın
        try:
            self.recipe = self._deserialize_recipe(json.loads(recj))
        except Exception:
            self.recipe = []
            return
        if self.recipe:
            self._rebuild_recipe_tree()
            if run:
                self._run_recipe()  # ara/nihai sonuçları taze olarak hesapla

    # --- seçili düğümün ağaçtaki konumu (kalıcılık) ---
    def _node_path(self, node):
        """Düğümün kökten itibaren indeks yolu (ör. [0, 2]); ağaçta değilse None."""
        return engine.node_path(self.recipe, node)

    def _node_at(self, path):
        """_node_path'in tersi; yol geçersizse None."""
        return engine.node_at(self.recipe, path)

    def _select_tool_by_name(self, name, prefer_favorites=True):
        """Aracı açar: listede (üst düzey favori satırları ya da kategorilerin altı) görünüyorsa
        o satır seçilir (→ _on_select); kapalı kategorisi açılır. Araç o anki görünümde yoksa
        (Favoriler görünümünde favori olmayan araç) görünüm değişmeden araç açılır, listede
        seçim olmaz. prefer_favorites eski imzadan kalır (favori grubu yok: etkisiz)."""
        if self.registry.get(name) is None:
            return
        item = self._find_tool_item(name)
        if item is not None:
            parent = item.parent()
            if parent is not None and not parent.isExpanded():
                parent.setExpanded(True)
            self.tree.setCurrentItem(item)      # zaten seçiliyse bir şey olmaz (eski davranış)
            return
        if (self.current_op is not None and self.current_op.name == name
                and not isinstance(self.current_step, dict) and self.tree.currentItem() is None):
            return                              # zaten açık (listede satırı yok)
        self.tree.blockSignals(True)
        self.tree.setCurrentItem(None)
        self.tree.blockSignals(False)
        self._open_tool(name)

    def _find_tool_item(self, name):
        """Araç listesinde aracın satırı (üst düzey ya da kategori altı); yoksa None."""
        return next((it for it in self._tool_items() if it.data(0, Qt.UserRole) == name), None)

    def _save_state(self):
        st = self._settings()
        st.setValue("geometry", self.saveGeometry())
        state, pin_hidden = self._window_state()
        st.setValue("windowState", state)
        st.setValue("pinboardHidden", pin_hidden)
        # Bayrağın hangi durum kaydına ait olduğu: kaydı sonradan eski sürüm yazarsa (Pano'yu
        # orada yeniden açmış olabilir) bayrak o kayda uygulanmaz.
        st.setValue("pinboardHiddenState", self._state_digest(state) if pin_hidden else "")
        # Reçete konumu (UX planı Aşama 6c): "Yanda" düzeninin bölmeleri ayrı anahtarlarda
        # ('mainSplitSide', 'leftSplitSide'); 'mainSplit' / 'leftSplit' her zaman "Altta"
        # düzenini taşır (eski sürüm kendi dikey sol sütununu açar). Ayrı penceredeyken sol
        # sütunda yalnız araç listesi vardır: 'leftSplit' yazılmaz.
        pos = self._recipe_pos
        st.setValue("recipePos", pos)
        if pos == "side":
            st.setValue("mainSplitSide", self.main_split.saveState())
            st.setValue("leftSplitSide", self.left_split.saveState())
        if pos == "bottom":
            st.setValue("mainSplit", self.main_split.saveState())
            st.setValue("leftSplit", self.left_split.saveState())
        elif self._bottom_split:            # "Altta" oranları bellekte (başka konumdayken)
            st.setValue("mainSplit", self._bottom_split[0])
            st.setValue("leftSplit", self._bottom_split[1])
        elif pos == "window":
            st.setValue("mainSplit", self.main_split.saveState())
        self._save_recipe_win()
        # İki bölmeli girdi | alt kap (UX planı Aşama 5). Eski üç bölmeli 'ioSplit' silinmez ve
        # üzerine yazılmaz: eski sürüm kendi kaydını okumaya devam eder.
        st.setValue("ioSplit2", self.io_split.saveState())
        # Araç listesi görünümü ve Tümü'nde kapalı kategoriler (UX planı Aşama 7)
        st.setValue("toolView", self._tool_view)
        st.setValue("collapsedCats", json.dumps(sorted(self._collapsed_cats), ensure_ascii=False))
        # Veri kutularının yazı boyutu ve tema (UX planı Aşama 10)
        st.setValue("ioFontPt", float(self.font_zoom.pt()))
        st.setValue("theme", theme.get_mode())
        st.setValue("live", self.live_chk.isChecked())
        st.setValue("wrapOutput", self.act_wrap.isChecked())
        st.setValue("useGlobalKey", self.use_global_key.isChecked())
        st.setValue("globalKey", self.global_key.text())
        st.setValue("lastTool", self.current_op.name if self.current_op else "")
        # Tek-araç modundaki parametreler (düğüm modunda değerler reçeteyle kaydedilir)
        toolp = ""
        if self.current_op is not None and self.current_step is None:
            try:
                toolp = json.dumps(self.params.values(), ensure_ascii=False)
            except Exception:
                toolp = ""
        st.setValue("lastToolParams", toolp)
        # Araç başına son parametreler (araç yeniden seçilince geri gelir)
        st.setValue("toolParams", self._tool_params_json())
        # Düğüm modunda: seçili düğümün ağaçtaki yolu (açılışta aynı düğüm yeniden seçilir)
        path = self._node_path(self.current_step)
        st.setValue("lastNode", json.dumps(path) if path else "")
        # Girdi/çıktı metni (çok büyükse kaydetme — registry şişmesin)
        # Vanity özel anahtarı girdideyse hiçbirini diske yazma (gerçek paraya erişim)
        itext = "" if self._input_sensitive else self.input.toPlainText()
        otext = "" if self._input_sensitive else self.output.toPlainText()
        st.setValue("inputText", itext if len(itext) <= 500_000 else "")
        st.setValue("outputText", otext if len(otext) <= 500_000 else "")
        # Reçete ağacı (op adları + parametreler; sonuç/parent kaydedilmez, yeniden hesaplanır)
        # Reçete kaynağı girdiyle aynı sınıra tabidir (yoksa sınır fiilen işlemez).
        rsrc = "" if self._input_sensitive else self.recipe_src
        st.setValue("recipeSrc", rsrc if len(rsrc) <= 500_000 else "")
        try:
            recj = json.dumps(self._serialize_recipe(), ensure_ascii=False)
        except Exception:
            recj = ""
        st.setValue("recipe", recj if len(recj) <= 1_000_000 else "")
        st.sync()

    def _tool_params_json(self):
        """'toolParams' kaydı (JSON) en çok _TOOL_PARAMS_MAX karakter. Sınırı aşan yalnız EN
        BÜYÜK kayıtlar (ör. dev bir metin parametresi) atlanır; öteki araçların son değerleri
        yazılır. Yazılamayan (JSON'a çevrilemeyen) kayıt da yalnız kendisi atlanır."""
        sizes = {}
        for name, vals in self._tool_params.items():
            try:
                sizes[name] = len(json.dumps({name: vals}, ensure_ascii=False))
            except Exception:
                continue
        keep, total = set(), 2              # "{}"
        for name in sorted(sizes, key=sizes.get):           # küçükten büyüğe
            cost = sizes[name]              # "{…}" yerine ", …": aynı boy
            if total + cost > self._TOOL_PARAMS_MAX:
                break
            keep.add(name)
            total += cost
        return json.dumps({k: v for k, v in self._tool_params.items() if k in keep},
                          ensure_ascii=False)

    def _window_state(self):
        """(saveState baytları, Pano kullanıcı tarafından kapatıldı mı).

        Kapatılmış Pano durum baytlarına GÖRÜNÜR yazılır; gizliliği ayrı 'pinboardHidden'
        anahtarında tutulur. Pano'yu yeniden açacak menüsü olmayan eski sürüm yeni anahtarı yok
        sayar ve Pano'yu açık gösterir (yoksa Pano orada geri açılamazdı). Pano yalnız durum
        okunurken, olay döngüsüne dönmeden görünür sayılır: ekranda belirmez."""
        dock = self.dock
        closed = dock.isHidden() and dock.testAttribute(Qt.WA_WState_ExplicitShowHide)
        if not closed:
            return self.saveState(), False
        floating = dock.isFloating()
        off_screen = dock.testAttribute(Qt.WA_DontShowOnScreen)
        if floating:                    # yüzen Pano ayrı pencere: kısa an da olsa gösterilmesin
            dock.setAttribute(Qt.WA_DontShowOnScreen, True)
        dock.blockSignals(True)
        try:
            dock.show()
            state = self.saveState()
            dock.hide()
        finally:
            dock.blockSignals(False)
            if floating:
                dock.setAttribute(Qt.WA_DontShowOnScreen, off_screen)
        return state, True

    @staticmethod
    def _state_digest(state):
        """Durum baytlarının özeti (SHA-256 onaltılık); bayt dizisi değilse boş."""
        if not isinstance(state, QByteArray):
            return ""
        return hashlib.sha256(bytes(state.data())).hexdigest()

    def _pinboard_closed_in(self, st, state):
        """Kayıtlı durumda Pano kullanıcı tarafından kapatılmış mı. 'pinboardHidden' bayrağı
        yalnız birlikte saklandığı durum kaydına uygulanır: windowState'i sonradan bayrağı
        bilmeyen eski sürüm yazdıysa (Pano orada açıktı) özet tutmaz, Pano açık gelir."""
        try:
            hidden = st.value("pinboardHidden", False, type=bool)
        except Exception:
            return False
        digest = self._text_value(st, "pinboardHiddenState")
        return bool(hidden) and bool(digest) and digest == self._state_digest(state)

    def showEvent(self, e):
        super().showEvent(e)
        if self._io_defaults_pending:   # varsayılan yükseklikler gerçek ölçüyle (bir kez)
            self._default_io_sizes()

    def closeEvent(self, e):
        self._save_state()
        self._shutdown_brute()      # çalışan arama pencereyle birlikte yok edilmesin
        self._magic_gen += 1        # gelecek sonuçlar atılır
        stop_worker(self._magic_worker, 200)
        self._magic_worker = None
        self._close_helpers()
        super().closeEvent(e)

    def _close_helpers(self):
        """Ana pencere kapanırken ebeveynsiz yardımcı pencereler (Tam Brute-Force) kapanır,
        ayrı pencerede duran reçete sol sütuna takılır (pencereyle birlikte yok edilir; konum
        kaydı 'recipePos' değişmez)."""
        self._closing_all = True
        dlg = self._live(self._brute_dlg)
        if dlg is not None:
            try:
                dlg.close()
            except RuntimeError:
                pass
        self._brute_dlg = None
        if self._recipe_pos == "window":
            self._attach_recipe_box()

    @staticmethod
    def _live(dlg):
        """Pencere hâlâ var mı (silinmiş C++ nesnesi RuntimeError verir); varsa kendisi."""
        if dlg is None:
            return None
        try:
            dlg.isVisible()
        except (RuntimeError, AttributeError):
            return None
        return dlg

    def _shutdown_brute(self):
        """Açık Tam Brute-Force penceresi varsa çalışan aramasını güvenle durdurur."""
        dlg = getattr(self, "_brute_dlg", None)
        if dlg is None:
            return
        try:
            stop = getattr(dlg, "shutdown", None)
            if callable(stop):
                stop()
        except Exception:
            pass                    # pencere zaten silinmiş olabilir (WA_DeleteOnClose)

    def _reset_params(self, *_):
        """"Sıfırla": parametreler aracın varsayılanlarına döner; tek-araç modunda aracın
        hatırlanan son değerleri (toolParams) de silinir. Genel anahtar bağı korunur."""
        if not self.current_op:
            return
        self._build_params(self.current_op)
        self._apply_key_link()
        self._after_build()
        self._say("Parametreler varsayılana döndürüldü")
        self._after_param_edit()
        if not isinstance(self.current_step, dict):
            self._tool_params.pop(self.current_op.name, None)

    def _open_flow(self, steps, input_text):
        """Çözüm akışını TEK pencerede gösterir: açık pencere varsa yeni akışla doldurulup öne
        getirilir; kapatılmışsa (WA_DeleteOnClose ile silinir) yenisi açılır. Alt satırın
        eylemleri (Nihai sonucu girdiye, Pano'ya ekle, Reçete olarak aç) pencere GÖSTERİLMEDEN
        önce bağlanır (bağlanmayan düğme gizlidir)."""
        dlg = self._flow_dlg
        if dlg is not None:
            try:
                alive = dlg.isVisible()     # silinmiş C++ nesnesi RuntimeError verir
            except RuntimeError:
                alive = False
            if not alive:
                dlg = None
        if dlg is None:
            dlg = FlowDialog(steps, input_text, self)
            dlg.setAttribute(Qt.WA_DeleteOnClose, True)   # kapatılanlar birikmesin
            self._connect_candidate_signals(dlg)
            dlg.finished.connect(lambda *_a, d=dlg: self._forget_flow(d))
            dlg.destroyed.connect(lambda *_a, d=dlg: self._forget_flow(d))
            self._flow_dlg = dlg
        else:
            dlg.set_flow(steps, input_text)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _forget_flow(self, dlg):
        """Kapatılan (silinecek) akış penceresine başvuru tutulmaz."""
        if self._flow_dlg is dlg:
            self._flow_dlg = None

    def _connect_candidate_signals(self, src):
        """Adaydan sonraki adıma (UX planı Aşama 8): zengin çıktı, akış ve Tam Brute-Force
        pencerelerinin ortak eylemleri — sonucu girdiye (A2 kuralları, geri alınabilir), Pano'ya
        (köken notuyla), reçete olarak aç."""
        for name, slot in (("send_to_input", self._send_text_to_input),
                           ("pin_requested", self._pin_text),
                           ("open_as_recipe", self._open_as_recipe)):
            connect = getattr(getattr(src, name, None), "connect", None)
            if callable(connect):
                connect(slot)

    def _connect_rich_output(self):
        out = self.output
        # Magic'e devam edilmiş adayda akış ve "Reçete olarak aç" önek zinciriyle birlikte kurulur
        out.flow_requested.connect(self._flow_candidate)
        self._connect_candidate_signals(out)
        out.open_as_recipe.disconnect(self._open_as_recipe)
        out.open_as_recipe.connect(self._open_candidate_as_recipe)
        out.continue_magic.connect(self._continue_magic)
        out.make_global_key.connect(self._set_global_key_from_pin)
        out.pin_as_key.connect(self._pin_candidate_as_key)
        out.send_to_tool.connect(self._send_candidate_to_tool)
        out.solve_format.connect(self._solve_format)
        out.tool_provider = self._magic_tools
        out.apply_requested.connect(self._apply_candidate)
        out.candidate_selected.connect(self._refresh_actions)

    def _open_vanity(self):
        """Özel (vanity) adres üretme penceresini açar (tekil; varsa öne getirir)."""
        from .vanity import VanityDialog
        dlg = self._vanity_dlg
        if dlg is not None:
            try:
                dlg.show(); dlg.raise_(); dlg.activateWindow()
                return
            except RuntimeError:
                self._vanity_dlg = None
        dlg = VanityDialog(None)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        if self.testAttribute(Qt.WA_DontShowOnScreen):
            dlg.setAttribute(Qt.WA_DontShowOnScreen, True)
        dlg.send_to_input.connect(self._write_input_from_vanity)
        dlg.destroyed.connect(lambda *_a: setattr(self, "_vanity_dlg", None))
        self._vanity_dlg = dlg
        dlg.show()

    def _open_balance(self, prefill=""):
        """Adres bakiyesi penceresini açar (tekil; varsa öne getirir, verilen metni ekler)."""
        from .balance import BalanceDialog
        dlg = self._balance_dlg
        if dlg is not None:
            try:
                if prefill:
                    cur = dlg.input.toPlainText()
                    dlg.input.setPlainText((cur + "\n" + prefill).strip() if cur else prefill)
                dlg.show(); dlg.raise_(); dlg.activateWindow()
                return dlg
            except RuntimeError:
                self._balance_dlg = None
        dlg = BalanceDialog(None, prefill=prefill)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        if self.testAttribute(Qt.WA_DontShowOnScreen):
            dlg.setAttribute(Qt.WA_DontShowOnScreen, True)
        dlg.destroyed.connect(lambda *_a: setattr(self, "_balance_dlg", None))
        self._balance_dlg = dlg
        dlg.show()
        return dlg

    def _check_output_balance(self):
        """Çıktı şeridi 'Bakiye sorgula': çıktıdaki adresleri çıkarıp Bakiye penceresini açar."""
        from core.btcbalance import extract_addresses
        addrs = extract_addresses(self.output.toPlainText()[:200_000])
        if not addrs:
            self._say("Çıktıda Bitcoin adresi bulunamadı", "warn")
            return
        self._open_balance("\n".join(addrs))
        self._say(f"{len(addrs)} adres Bakiye penceresine aktarıldı")

    def _output_has_btc_address(self):
        # _refresh_actions sık çağrılır: baştan sınırlı tara. Eylemle (extract_addresses) AYNI
        # geçerlilik: sağlaması tutmayan adres-benzeri metinde düğme boşuna etkinleşmesin
        try:
            from core.btcbalance import extract_addresses
            return bool(extract_addresses(self.output.toPlainText()[:200_000]))
        except Exception:
            return False

    def _write_input_from_vanity(self, priv_hex):
        self._write_input(priv_hex, "Vanity")
        # _write_input'in setPlainText'i _on_input_changed'i ZATEN tetikledi (bayrağı sıfırladı);
        # şimdi işaretle: bu oturumda girdi/çıktı diske (QSettings) yazılmaz
        self._input_sensitive = True
        self._say("Özel anahtar girdiye yazıldı — diske kaydedilmez; 'Özel anahtar → adres' "
                  "aracıyla doğrulayın, güvenli saklayın")

    def _run_brute(self):
        """Tam Brute-Force (UX planı Aşama 8): ebeveynsiz pencere (ana pencere kapanınca
        kapanır), son aile seçimiyle kendiliğinden başlar. Anahtarlar: Pano'nun "anahtar adayı"
        işaretli maddeleri (+ genel anahtar). Pencere açıkken arama sürüyor ya da sonuç varsa
        yeni arama onayla başlar (Hayır: açık pencere öne gelir)."""
        text = self.input.toPlainText().strip()
        if not text:
            self._say("Önce girdi kutusuna şifreli metni girin", "warn")
            return
        old = self._live(self._brute_dlg)
        if old is not None:
            busy = False
            try:
                busy = bool(old.has_activity())
            except Exception:
                busy = False
            if busy and not self._ask(
                    "Tam Brute-Force",
                    "Açık Tam Brute-Force penceresinde arama sürüyor ya da sonuçlar var.\n\n"
                    "Yeni arama başlatılsın mı? (Hayır: açık pencere öne gelir)"):
                old.show()
                old.raise_()
                old.activateWindow()
                return
            self._shutdown_brute()
            try:
                old.close()
            except Exception:
                pass
        keys = [""] + self.pinboard.key_texts()
        if self.use_global_key.isChecked() and self.global_key.text().strip():
            keys.append(self.global_key.text())
        seen, ukeys = set(), []
        for k in keys:
            if k not in seen:
                seen.add(k)
                ukeys.append(k)
        node = self.current_step if isinstance(self.current_step, dict) else None
        label = node["parent"]["op"].name if node is not None and node["parent"] else ""
        op = self.registry.get(self._MAGIC)
        # v1.37.1: pencere açılınca başlamaz; kullanıcı algoritmaları/anahtarları gözden geçirip
        # ▶ Başlat'a basar
        dlg = BruteForceDialog(op, text, ukeys, 4, None, target_label=label)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        if self.testAttribute(Qt.WA_DontShowOnScreen):     # gösterilmeyen pencerenin yardımcısı
            dlg.setAttribute(Qt.WA_DontShowOnScreen, True)
        self._connect_candidate_signals(dlg)            # gösterilmeden ÖNCE (düğmeler görünür)
        self._brute_dlg = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        # Listedeki boş anahtar "anahtarsız deneme"dir; aday olarak sayılmaz.
        n_keys = len([k for k in ukeys if k.strip()])
        total, marked = self.pinboard.counts()
        msg = f"Tam Brute-Force penceresi açıldı · {n_keys} {strings.ANAHTAR_ADAYI}"
        if total > marked:
            msg += f" · {total - marked} madde {strings.ANAHTAR_ADAYI} değil"
        self._say(msg + " · ayarları gözden geçirip ▶ Başlat'a basın")

    # --- adaydan sonraki adım ---
    def _send_text_to_input(self, text):
        """Aday / akış sonucu → girdi (A2 kuralları: alt adımda reçete kaynağı onayla değişir;
        tek araçta ve kök adımda girdi geri alınabilir biçimde değişir)."""
        self._write_input(text, "Aday")

    def _pin_text(self, text, note=""):
        """Metni Pano'ya köken notuyla ekler; aynı metin varsa mevcut kart vurgulanır."""
        if not str(text).strip():
            return
        exists = self.pinboard.find_item(text) is not None
        # Önce ileti, sonra ekleme: kayıt başarısız olursa panonun uyarısı bu iletinin yerini alır
        self._say(f"{strings.PANO}'da zaten var — kart vurgulandı" if exists
                  else f"{strings.PANO}'ya eklendi")
        self.pinboard.add_item(text, note=note or "")

    def _apply_candidate(self, apply):
        """Uygulanabilir aday "[Uygula]": ayar sözlüğü panele yazılır ve araç çalışır (ikili
        dizide Mod = Manuel; çıktı adayın tam metni)."""
        if not isinstance(apply, dict) or self.current_op is None:
            return
        self.params.set_values(apply)
        self._say("Aday ayarı uygulandı")
        self._after_param_edit()

    def _selected_candidate(self):
        """Zengin çıktıda seçili aday (yoksa None)."""
        try:
            return self.output.selected_candidate()
        except Exception:
            return None

    def _rich_output(self):
        """Çıktı zengin (aday listeli) görünümde mi?"""
        is_rich = getattr(self.output, "_is_rich", None)
        return bool(is_rich()) if callable(is_rich) else False

    def _open_as_recipe(self, steps, input_text):
        """"Reçete olarak aç" (UX planı Aşama 8): adayın adımları tek zincir olarak reçete olur;
        reçete kaynağı adayın girdisidir. Her adım dördüncü öğedeki kayıttan ({"op", "values"})
        ya da aynı adlı araçtan kurulur ve DOĞRULANIR: aracın önceki metne uygulanışı kayıtlı
        sonucu vermiyorsa (Caesar'da 26 kaydırma denenir) "Sabit metin" adımı kullanılır; son
        adımın sonucu adayın nihai metnidir. Mevcut reçete onayla değişir; tek geri alma kaydı."""
        steps = [st for st in (steps or []) if isinstance(st, (list, tuple)) and len(st) >= 3]
        if not steps:
            return
        if self.recipe and not self._ask(
                "Reçete olarak aç",
                f"Mevcut reçete ({engine.count(self.recipe)} adım) bu adayın {len(steps)} "
                f"adımıyla değiştirilsin mi? (Ctrl+Z geri alır)"):
            return
        src = str(input_text or "")
        built, prev, parent, consts = [], src, None, 0
        for st in steps:
            op, values = self._step_spec(st, prev)
            node = self._new_node(op, parent)
            node["values"].update(self._compatible_values(op, values))
            if isinstance(op, ConstantTextOp):
                consts += 1
                node["key_linked"] = False
            else:
                # Genel anahtardan gelen (türetilmemiş) anahtarlı adım bağlı açılır: "genel anahtar
                # her anahtar alanına gider". Pano / alan anahtarı ve türetilmiş (md5/sha256)
                # anahtar sabit açılır (düğüm değeri aracın gerçek değeridir).
                spec = st[3] if len(st) > 3 and isinstance(st[3], dict) else {}
                node["key_linked"] = (spec.get("key_source") == "global"
                                      and spec.get("derive") in (None, "", "raw")
                                      and key_param(op) is not None)
            if parent is None:
                root = node
            else:
                parent["children"].append(node)
            built.append(node)
            parent, prev = node, str(st[2])
        self._record("Reçete olarak açıldı", with_src=True)
        self.recipe = [root]
        self.recipe_src = src
        self.recipe_target = built[-1]
        self._current_step = None
        self._rebuild_recipe_tree(select=built[-1])
        self._say(f"Reçete olarak açıldı: {len(built)} adım"
                  + (f" · {consts} sabit metin adımı" if consts else ""))

    # ------------------------------------------------ Otomatik analiz adayından ileri taşıma
    def _with_prefix(self, steps, inp):
        """Magic'e devam edilmiş bir adayın adımlarının başına önek zinciri eklenir (girdi önekin
        girdisi olur); önek yoksa ya da aday önekin sonucundan gelmiyorsa olduğu gibi."""
        pre = self._magic_prefix
        if pre and inp == pre[2]:
            return list(pre[0]) + list(steps), pre[1]
        return list(steps), inp

    def _open_candidate_as_recipe(self, steps, inp):
        steps, inp = self._with_prefix(steps, inp)
        self._open_as_recipe(steps, inp)

    def _flow_candidate(self, steps, inp):
        steps, inp = self._with_prefix(steps, inp)
        self._open_flow(steps, inp)

    def _continue_magic(self, steps, inp):
        """Adayın sonucu yeni girdi olur, adımları önek olarak saklanır (kırıntıda görünür)."""
        if not steps:
            return
        full, src = self._with_prefix(steps, inp)
        result = str(steps[-1][2])
        self._magic_prefix = (full, src, result)
        self._prefix_guard = True
        try:
            self.input.setPlainText(result)
        finally:
            self._prefix_guard = False
        self.magic_crumb.set_prefix(full)
        self.run_op()

    def _forget_magic_prefix(self, *_):
        self._magic_prefix = None
        self.magic_crumb.set_prefix(None)

    def _check_magic_prefix(self):
        """Girdi elle değişti: önek artık bu girdiye ait değil → unutulur ve söylenir."""
        if getattr(self, "_prefix_guard", False) or self._magic_prefix is None:
            return
        if self.input.toPlainText() != self._magic_prefix[2]:
            self._forget_magic_prefix()
            self._say("Önceki zincir unutuldu: girdi değişti", "warn")

    def _pin_candidate_as_key(self, text, note):
        self.pinboard.add_item(text, note=note, key=True)
        self._say(f"{strings.PANO}'ya anahtar adayı olarak eklendi")

    def _send_candidate_to_tool(self, steps, inp, tool):
        """Adayın zinciri reçete köküne dönüşür, seçilen araç son adımın ÇOCUĞU olur."""
        steps, inp = self._with_prefix(steps, inp)
        before = self.recipe
        self._open_as_recipe(steps, inp)
        if self.recipe is before:
            return                          # kullanıcı vazgeçti
        self._add_to_recipe(tool, as_child=True)

    def _solve_format(self, block, tool, values):
        """'Bu biçimi çöz': blok girdiye yazılır, çözen araç seçilir ve biçimin parametreleri
        doldurulur (parola alanı aracın bağına göre genel anahtardan gelir)."""
        op = self.registry.get(tool)
        if op is None:
            self._say(f"Araç bulunamadı: {tool}", "warn")
            return
        self._select_tool_by_name(tool)      # reçete adımındaysa tek-araç kipine geçer
        if isinstance(self.current_step, dict):
            self._say("Önce tek-araç kipine geçin (Bu biçimi çöz reçete adımında kullanılamaz)", "warn")
            return
        self._send_text_to_input(block)
        vals = dict(self.params.values())
        vals.update(self._compatible_values(op, values))
        self.params.set_values(vals)
        self._after_param_edit()
        self._say(f"Biçim: {tool} seçildi — parola/anahtarı girip çalıştırın")

    def _magic_tools(self):
        """"Araca gönder" listesi: favoriler, yoksa sık kullanılan kodlama/klasik araçlar."""
        names = []
        try:
            names = list(self.favorites)
        except Exception:
            names = []
        if not names:
            names = ["Vigenère", "Base64", "XOR (anahtarlı)", "AES", "Spiral kodlama"]
        return [n for n in names if self.registry.get(n) is not None
                and not getattr(self.registry.get(n), "background", False)]

    def _step_spec(self, step, prev):
        """Adımın (araç, değerler) çifti: doğrulanan gerçek araç ya da "Sabit metin"."""
        algo, _params, res = step[0], step[1], str(step[2])
        spec = step[3] if len(step) > 3 and isinstance(step[3], dict) else None
        tries = []
        if spec is not None:
            op = self.registry.get(str(spec.get("op", "")))
            vals = spec.get("values")
            if op is not None and isinstance(vals, dict):
                tries.append((op, dict(vals)))      # kayıt salt-okunur: kopya
        if not tries:
            op = self.registry.get(str(algo))
            if op is not None:
                base = engine.default_values(op)
                if any(p.name == "shift" for p in op.params()) and "caesar" in _fold(op.name):
                    tries += [(op, {**base, "shift": k}) for k in range(26)]
                else:
                    tries.append((op, base))
        for op, vals in tries:
            try:
                full = {**engine.default_values(op), **vals}
                if op.run(prev, full) == res:
                    return op, full
            except Exception:
                continue
        const = self.registry.get(ConstantTextOp.name)
        return const, {"text": res}

    def _pin_from(self, widget):
        """Seçili (yoksa tüm) metni Pano'ya köken notuyla ekler ("Vigenère [Decode, key=LEMON]
        çıktısı" / "Reçete: ROT13 › Atbash" / "Girdi"). Çıktıda arama çubuğunun etkin eşleşmesi
        seçim sayılmaz (_has_output_selection); zengin görünümde seçili aday eklenir."""
        if widget is self.output and self._rich_output():
            cand = self._selected_candidate()
            if cand is None:
                self._say(self._PICK_CANDIDATE_TIP, "warn")
                return
            note = (f"{cand['chain']} zinciri" if cand.get("chain") else cand.get("label", ""))
            self._pin_text(cand.get("result", ""), note)
            return
        if widget is self.output:
            sel = self._output_text() if self._has_output_selection() else ""
        else:
            sel = widget.textCursor().selectedText().replace("\u2029", "\n")
        text = sel if sel.strip() else widget.toPlainText()
        if text.strip():
            self._pin_text(text, self._origin_note(widget))

    def _origin_note(self, widget):
        """Pano maddesinin köken notu."""
        if widget is not self.output:
            return strings.GIRDI
        node = self.current_step if isinstance(self.current_step, dict) else None
        if node is None and self.current_op is None and self.recipe:
            node = engine.leaf_of_first_chain(self.recipe)
        if node is not None:
            return "Reçete: " + " › ".join(n["op"].name for n in self._chain(node))
        op = self.current_op
        if op is None:
            return ""
        vals = self._effective_values(op, self.params.values(), self._tool_linked(op))
        _short, full = self._param_summary(op, vals)
        return f"{op.name} [{full}] çıktısı" if full else f"{op.name} çıktısı"

    def _load_favorites(self):
        st = self._settings()
        raw = st.value("favorites", None)
        if raw is None:
            return list(GSMG_TOOLS)          # ilk çalıştırma: varsayılan GSMG listesi
        try:
            fav = json.loads(raw)
            if isinstance(fav, list):
                return [str(x) for x in fav]
        except Exception:
            pass
        return list(GSMG_TOOLS)

    def _save_favorites(self):
        self._settings().setValue("favorites", json.dumps(self.favorites, ensure_ascii=False))

    def _set_favorite(self, name, add):
        """Favori ekler / çıkarır. Ağaç baştan kurulmaz (UX planı Aşama 7): Favoriler
        görünümünde satır eklenir / kaldırılır, Tümü'nde yalnız yıldız işareti değişir; seçim,
        açık / kapalı kategoriler ve kaydırma konumu olduğu gibi kalır. Seçim sinyali
        tetiklenmez (parametre paneli ve reçete adımı modu değişmez)."""
        if add and name not in self.favorites:
            self.favorites.append(name)
        elif not add and name in self.favorites:
            self.favorites.remove(name)
        else:
            return
        self._save_favorites()
        scroll = self.tree.verticalScrollBar().value()
        self.tree.blockSignals(True)
        try:
            if self._shown_view == "favorites":
                if add and self.registry.get(name) is not None:
                    self.tree.addTopLevelItem(self._tool_item(name))
                elif not add:
                    it = self._find_tool_item(name)
                    if it is not None:
                        if self.tree.currentItem() is it:
                            self.tree.setCurrentItem(None)
                        self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(it))
            else:
                for it in self._tool_items():
                    if it.data(0, Qt.UserRole) == name:
                        it.setData(0, FAVORITE_ROLE, bool(add))
        finally:
            self.tree.blockSignals(False)
        self._update_view_counts()
        self.tree.verticalScrollBar().setValue(scroll)
        self.tree.viewport().update()
        self._say(
            ("★ GSMG favorilerine eklendi: " if add else "☆ GSMG favorilerinden çıkarıldı: ") + name)

    def _tool_menu(self, pos):
        it = self.tree.itemAt(pos)
        if it is None:
            return
        name = it.data(0, Qt.UserRole)
        if not name:          # kategori başlığı
            return
        menu = QMenu(self)
        if name in self.favorites:
            menu.addAction("☆ GSMG favorilerinden çıkar", lambda: self._set_favorite(name, False))
        else:
            menu.addAction("★ GSMG favorilerine ekle", lambda: self._set_favorite(name, True))
        menu.addSeparator()
        menu.addAction(self._plus.tip + "  (Insert)", lambda: self._add_to_recipe(name))
        menu.addAction("+ Reçeteye kök adım ekle", lambda: self._add_to_recipe(name, as_child=False))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    # --- araç listesi görünümü (UX planı Aşama 7) ---
    def _load_tool_view(self):
        """'toolView' ("favorites" | "all"); kayıt yoksa ya da bozuksa Favoriler."""
        v = self._text_value(self._settings(), "toolView")
        return v if v in ViewSwitch.VIEWS else "favorites"

    def _load_collapsed_cats(self):
        """'collapsedCats' (JSON ad listesi): Tümü görünümünde kapalı kategoriler. Kayıt yoksa
        (ilk açılış) hepsi kapalıdır: 8 kategori başlığı kaydırmasız görünür."""
        cats = set(self.registry.categories())
        st = self._settings()
        try:
            if not st.contains("collapsedCats"):
                return cats
            data = json.loads(self._text_value(st, "collapsedCats") or "[]")
        except Exception:
            return cats
        return {x for x in data if isinstance(x, str)} if isinstance(data, list) else cats

    def _tool_item(self, name, fav=False):
        """Araç satırı: gösterilen ad (★ öneki ayıklanmış), UserRole = kayıt adı, Tümü'nde
        favori yıldızı (FAVORITE_ROLE), ipucu = tam ad + açıklama."""
        it = QTreeWidgetItem([_display_name(name)])
        it.setData(0, Qt.UserRole, name)
        if fav:
            it.setData(0, FAVORITE_ROLE, True)
        op = self.registry.get(name)
        if op is not None:
            it.setToolTip(0, self._tool_tip(op))
        return it

    def _populate_tree(self):
        """Araç listesini kurar: arama boşken seçili görünüm (Favoriler: düz liste | Tümü: 8
        kategori), arama yazılıyken her zaman Tümü (süzülerek). Seçili araç sinyalsiz yeniden
        seçilir; kategoriler kayıtlı açık / kapalı durumuyla gelir (koşulsuz expandAll yok)."""
        view = "all" if self.search.text().strip() else self._tool_view
        cur = self.tree.currentItem()
        cur_name = cur.data(0, Qt.UserRole) if cur is not None else None
        favs = set(self.favorites)
        self._tree_building = True
        self.tree.blockSignals(True)
        try:
            self.tree.clear()
            if view == "favorites":
                for n in self.favorites:
                    if self.registry.get(n) is not None:
                        self.tree.addTopLevelItem(self._tool_item(n))
            else:
                for cat in self.registry.categories():
                    parent = QTreeWidgetItem([cat])
                    f = parent.font(0); f.setBold(True); parent.setFont(0, f)
                    self.tree.addTopLevelItem(parent)
                    for op in self.registry.by_category(cat):
                        parent.addChild(self._tool_item(op.name, fav=op.name in favs))
                    parent.setExpanded(cat not in self._collapsed_cats)
            self._shown_view = view
            if cur_name:
                it = self._find_tool_item(cur_name)
                if it is not None:
                    if it.parent() is not None:
                        it.parent().setExpanded(True)
                    self.tree.setCurrentItem(it)
        finally:
            self.tree.blockSignals(False)
            self._tree_building = False
        self._update_view_counts()
        self.view_switch.set_view(view, emit=False)
        cats = self.registry.categories()
        total = sum(len(self.registry.by_category(c)) for c in cats)
        self.count_lbl.setText(f"{total} araç · {len(cats)} kategori")
        self._filter_tree(self.search.text())    # yeniden kurulunca arama filtresi düşmesin

    def _update_view_counts(self):
        present = {o.name for o in self.registry.all()}
        total = sum(len(self.registry.by_category(c)) for c in self.registry.categories())
        self.view_switch.set_counts(len([n for n in self.favorites if n in present]), total)

    def _on_tool_view(self, view):
        """Favoriler | Tümü seçildi (kalıcı: 'toolView'). Arama yazılıysa temizlenir: seçilen
        görünüm hemen görünür."""
        self._tool_view = view
        try:
            self._settings().setValue("toolView", view)
        except Exception:
            pass
        if self.search.text():
            self.search.clear()             # → _filter_tree → görünüm kurulur
        if self._shown_view != view:
            self._populate_tree()

    def _on_category_toggled(self, item):
        """Tümü görünümünde kategori elle açıldı / kapandı (kalıcı: 'collapsedCats'). Ağaç
        kurulurken ve arama sürerken (eşleşen kategoriler geçici açılır) kayda yazılmaz."""
        if self._tree_building or self.search.text().strip() or item.data(0, Qt.UserRole):
            return
        cat = item.text(0)
        if item.isExpanded():
            self._collapsed_cats.discard(cat)
        else:
            self._collapsed_cats.add(cat)

    @staticmethod
    def _tool_tip(op):
        """Araç öğesinin ipucu: tam ad (dar sütunda kesilebilir) + açıklama."""
        desc = (op.description or "").strip()
        return f"{op.name}\n{desc}" if desc else op.name

    # ------------------------------------------------------------- olaylar
    def _filter_tree(self, text):
        """Arama: katlanmış ad (ya da en az 3 harflik kelime başı kategori adı) eşleşmesi.
        Arama yazılınca liste kendiliğinden Tümü'nde süzülür (eşleşen kategoriler geçici
        açılır); boşalınca seçili görünüme döner."""
        q = _fold(text).strip()
        want = "all" if q else self._tool_view
        if want != self._shown_view and not self._tree_building:
            self._populate_tree()           # kurulum sonunda bu işlev yeniden çağrılır
            return
        self._tree_building = True
        try:
            for i in range(self.tree.topLevelItemCount()):
                top = self.tree.topLevelItem(i)
                if top.data(0, Qt.UserRole):          # Favoriler: düz araç satırı
                    top.setHidden(bool(q) and q not in _fold(top.data(0, Qt.UserRole)))
                    continue
                cat_hit = self._category_hit(q, top.text(0))
                any_vis = False
                for j in range(top.childCount()):
                    child = top.child(j)
                    vis = not q or cat_hit or q in _fold(child.data(0, Qt.UserRole) or "")
                    child.setHidden(not vis)
                    any_vis = any_vis or vis
                top.setHidden(not any_vis and bool(q))
                top.setExpanded(any_vis if q else top.text(0) not in self._collapsed_cats)
        finally:
            self._tree_building = False

    @staticmethod
    def _category_hit(query, category):
        """Katlanmış sorgu kategori adıyla eşleşiyor mu (gui.tool_list.category_hit: en az 3
        karakter ve kelime başı; 'as' → 'Klasik' eşleşmez)."""
        return category_hit(query, category)

    def _resolve_tool_name(self, text):
        """Yazılan metni araç adına çözer (gui.tool_list.resolve_tool): tam ad; yoksa katlanmış
        eşitlik; yoksa katlanmış 'içerir' eşleşmesi TEK ise o araç. Bulunamazsa/belirsizse None."""
        return resolve_tool([o.name for o in self.registry.all()], text)[0]

    def _compatible_values(self, op, values):
        """Kayıtlı değerlerden aracın güncel parametre türlerine uyanlar
        (recipe_engine.compatible_values: sayılar alan aralığına kırpılır, listede olmayan
        seçenek metni korunur)."""
        return engine.compatible_values(op, values)

    def _saved_values(self, op, saved):
        """Bir kayıttan (reçete düğümü / son araç parametreleri) geri yüklenecek değerler
        (recipe_engine.saved_values: kayıtta olmayan parametreye aracın legacy_defaults
        değeri)."""
        return engine.saved_values(op, saved)

    def _on_select(self, cur, _prev):
        if cur is None:
            return
        name = cur.data(0, Qt.UserRole)
        if not name:
            return
        self._open_tool(name)

    def _open_tool(self, name):
        """Aracı tek-araç modunda açar (listede seçilince ya da _select_tool_by_name)."""
        # Araç seçimi reçete-düğüm düzenleme modundan çıkar (ekleme hedefi KALIR)
        self._note_hold = None
        self._link_hold = (name, self._restore_link) if self._restore_link is not None else None
        self.current_step = None
        self.recipe_tree.blockSignals(True)
        self.recipe_tree.setCurrentItem(None)
        self.recipe_tree.blockSignals(False)
        # girdi kutusunu tek-araç moduna döndür (reçete kaynağı, düzenlenebilir, kilitsiz)
        self._set_input_silent(self.recipe_src)
        self.current_op = self.registry.get(name)
        self._build_params(self.current_op)
        # Aracın bu oturumda (ya da önceki oturumlarda) son kullanılan parametreleri; açılışta
        # son oturumun ya da "Tek araca dön"de adımın parametreleri bunlardan önce gelir
        saved = self._restore_params or self._tool_params.get(name)
        if saved:
            self.params.set_values(self._saved_values(self.current_op, saved))
        self._apply_key_link()
        self._after_build()
        self._update_context()
        self._auto_run()

    def _build_params(self, op):
        """Parametre panelini aracın alanlarıyla kurar (panel kurulum boyunca kendini gizler:
        etkisiz satırlar yeniden görünmez — bkz. ParamPanel.build)."""
        self.params.build(op)

    def _after_build(self):
        """Parametre paneli yeniden kurulunca: Spiral eylemi, kaydırma alanının görünürlüğü
        (parametresiz araçta Parametreler bölümü yalnız şerittir) ve Tab zinciri."""
        self._update_spiral_btn()
        self.param_scroll.setVisible(bool(self.params._widgets))
        self.param_scroll.updateGeometry()
        self._chain_tab_order()
        self._settle_layout()

    #: Bekleyen yerleşim isteklerinin en çok kaç turda işleneceği (bölme içinde bölme: her
    #: tur bir üst düzeye yeni istek gönderir)
    _SETTLE_ROUNDS = 6

    def _settle_layout(self):
        """Bekleyen yerleşim isteklerini (LayoutRequest) HEMEN işler. İç içe bölmelerde
        (orta sütun → ana bölme → pencere) yerleşim aksi halde olay döngüsünün birkaç turunda
        kesinleşir; bu arada pencerenin asgari boyutu bir önceki görünümünkü kalır, işaretlenen
        hatalı alan da henüz küçülmemiş kaydırma alanına göre görünür kılınırdı."""
        if not self.isVisible():
            return
        for _ in range(self._SETTLE_ROUNDS):
            QApplication.sendPostedEvents(None, QEvent.LayoutRequest)

    def _chain_tab_order(self):
        """Tab sırası: girdi → parametre alanları (formdaki sırayla) → çıktı. Şerit düğmeleri
        (Sıfırla, Spiral görünüm…) Tab durağı değildir; klavye yolları menüler ve kısayollardır.
        Çok satırlı parametre alanı Tab'ı sekme olarak yazmaz, sonraki alana geçer (yoksa odak
        orada takılır)."""
        chain = [self.input]
        for _prm, w in self.params._widgets.values():
            t = self._focus_target(w)
            if t is not None:
                if isinstance(t, (QPlainTextEdit, QTextEdit)):
                    t.setTabChangesFocus(True)
                chain.append(t)
        chain.append(self.output)
        for a, b in zip(chain, chain[1:]):
            QWidget.setTabOrder(a, b)

    @staticmethod
    def _focus_target(w):
        """Alanın klavye odağını alan widget'ı (kendisi ya da ilk odaklanabilir çocuğu)."""
        if w.focusPolicy() & Qt.TabFocus:
            return w
        for ch in w.findChildren(QWidget):
            if ch.focusPolicy() & Qt.TabFocus:
                return ch
        return None

    # --------------------------------------------------------------- reçete
    def _default_values(self, op):
        """Aracın parametre varsayılanları (recipe_engine.default_values)."""
        return engine.default_values(op)

    def _new_node(self, op, parent):
        """Yeni adım (recipe_engine.new_node). Anahtar parametresi olan YENİ adım genel anahtara
        bağlı başlar (key_linked); genel anahtar saklı değerlere yazılmaz, çalıştırmada
        _effective_values ile çözülür."""
        node = engine.new_node(op, parent)
        node["key_linked"] = key_param(op) is not None
        if getattr(op, "accepts_pinned_keys", False):
            # Yeni reçete düğümü yalnız kendi anahtarını kullanır: kayıtlı reçete, o anki
            # Pano'ya bağlı olmadan tekrarlanabilir kalsın (Pano kaynağı elle seçilebilir)
            node["values"]["key_sources"] = "Yalnız anahtar alanı"
        return node

    @staticmethod
    def _is_report(op):
        """Analiz (rapor) aracı mı? Reçetede uç adımdır: altına adım eklenmez (UX planı Aşama 8)."""
        return hasattr(op, "rich")

    def _add_to_recipe(self, name, as_child=True, values=None, linked=None):
        """Araç ekler. as_child=True ve bir ekleme hedefi (recipe_target) varsa ona ÇOCUK (dal)
        olarak, aksi halde yeni KÖK adım olarak. values verilirse yeni adım bu parametre
        değerleriyle başlar (varsayılanların üstüne); verilmezse araç o an tek-araç modunda
        açıksa ekrandaki parametreleri, değilse aracın hatırlanan son parametrelerini
        ('toolParams') alır (UX planı Aşama 6b). linked verilirse adımın genel anahtar bağı odur
        (tek araçtan "mevcut parametrelerle" eklenen adım aracın bağını taşır: sonucu ekrandakiyle
        aynı olur). Analiz (rapor) adımının altına ekleme yapılmaz. Eklenen adım seçilir ve
        ekleme hedefi olur; reçete her eklemeden sonra çalıştırılır."""
        op = self.registry.get(self._resolve_tool_name(name) or "")
        if op is None:
            self._say(f"Araç bulunamadı (ya da birden çok araç eşleşiyor): {name}", "warn")
            return
        parent = self._valid_target() if as_child else None
        if parent is not None and self._is_report(parent["op"]):
            self._say(self._REPORT_TIP, "warn")
            return
        from_caller = values is not None
        if values is None:
            if (self.current_op is op and not isinstance(self.current_step, dict)):
                values = self.params.values()
                if linked is None:
                    linked = self._tool_linked(op)
            else:
                saved = self._tool_params.get(op.name)
                if saved:
                    values = self._saved_values(op, saved)
        self._record(f"«{op.name}» eklendi")
        node = self._new_node(op, parent)
        if isinstance(values, dict):
            pick = node["values"].get("key_sources")
            node["values"].update(self._compatible_values(op, values))
            if pick is not None and not from_caller:
                # Yeni Otomatik analiz düğümü Pano'yu kullanmaz (tekrarlanabilir reçete); tek-araç
                # panelindeki / son kayıttaki kaynak seçimi düğüme taşınmaz
                node["values"]["key_sources"] = pick
        if linked is not None:
            node["key_linked"] = bool(linked) and key_param(op) is not None
        if parent is None:
            self.recipe.append(node)
        else:
            parent["children"].append(node)
        self.recipe_target = node
        # Seçim → _load_node → _run_recipe: ağaç burada (eşzamanlı, bir kez) çalışır.
        self._rebuild_recipe_tree(select=node)
        summary, failed = self._recipe_summary()
        self._say(
            f"Eklendi: {_display_name(op.name)}"
            + ("" if parent is None else f" (→ {_display_name(parent['op'].name)} dalı)")
            + f" · {summary}", "err" if failed else "info")

    def _pick_name(self):
        """Seçicideki metnin araç adı (resolve_tool) ya da None; eşleşmeyince seçicide liste
        açılır ve alan hata çerçevesi alır (sessiz başarısızlık yok: UX planı Aşama 6a)."""
        text = self.recipe_pick.currentText().strip()
        if not text:
            self._say("Önce üstteki kutudan bir araç seçin", "warn")
            self._mark_pick_error(True)
            return None
        name, matches = resolve_tool([o.name for o in self.registry.all()], text)
        if name is not None:
            self._mark_pick_error(False)
            return name
        self._mark_pick_error(True)
        comp = self.recipe_pick.completer()
        if matches and comp is not None:
            comp.setCompletionPrefix(text)
            comp.complete()                     # eşleşenlerin listesi
            self._say(f"«{text}» birden çok araçla eşleşiyor ({len(matches)}) — listeden seçin",
                      "warn")
        else:
            self.recipe_pick.showPopup()        # eşleşme yok: tüm araçlar
            self._say(f"«{text}» adında araç yok — listeden seçin", "warn")
        return None

    def _mark_pick_error(self, on):
        """Seçicinin hata çerçevesi (theme.err); yazmaya başlayınca kalkar. Çerçeve seçicinin
        üstünde ayrı, fareye geçirgen bir katmandır: seçiciye biçem sayfası verilseydi kutu
        başka biçemle ve daha alçak çizilir, altındaki satırlar zıplardı."""
        frame = self.pick_error_frame
        if on:
            frame.setStyleSheet(f"QFrame#pickErrorFrame {{ border: 1px solid {theme.css('err')};"
                                f" border-radius: 3px; background: transparent; }}")
            frame.setGeometry(self.recipe_pick.rect())
            frame.raise_()
        frame.setVisible(bool(on))
        self._pick_error = bool(on)

    def _add_picked(self, as_child):
        name = self._pick_name()
        if name is None:
            return
        if as_child and self._valid_target() is None:
            self._say("Alt dal için önce ağaçtan bir düğüm seçin", "warn")
            return
        self._add_to_recipe(name, as_child=as_child)

    def _on_pick_return(self):
        """Seçicide Enter: ekleme hedefinin altına (hedef yoksa kök) ekler. Öneri listesi
        açıkken Enter tamamlayıcıdan ve kutudan iki kez gelebilir: aynı tuş basışı bir kez
        işlenir."""
        if getattr(self, "_pick_return_busy", False):
            return
        self._pick_return_busy = True
        QTimer.singleShot(0, lambda: setattr(self, "_pick_return_busy", False))
        name = self._pick_name()
        if name is not None:
            self._add_to_recipe(name, as_child=self._valid_target() is not None)

    # --- ekleme hedefi ---
    def _valid_target(self):
        """Ekleme hedefi hâlâ reçetede duruyorsa o adım; silinmiş ya da reçete değişmişse
        hedef None'a çekilir."""
        t = self.recipe_target
        if isinstance(t, dict) and self._node_path(t) is not None:
            return t
        self.recipe_target = None
        return None

    def _clear_target(self, *_):
        """"kök yap": ekleme hedefini kaldırır ('+' yeni kök adım ekler)."""
        self.recipe_target = None
        self._update_context()
        self._say("Ekleme hedefi: kök — '+' yeni kök adım ekler")

    def _update_target_ui(self, target):
        """Ekleme hedefini gösteren her şey: seçicinin altındaki etiket ve "kök yap",
        ağaçta kalın hedef öğesi, "⤷ Alt dal" etkinliği, araç satırlarındaki '+' ipucu."""
        if target is None:
            self._set_label(self.target_lbl, "Ekleme hedefi: kök")
            self.target_root_btn.setVisible(False)
            self.act_add_child.setEnabled(False)
            self.act_add_child.setToolTip("Seçili aracı ekleme hedefinin ÇOCUĞU olarak ekler "
                                          "(dallanma). Önce reçeteden bir adım seçin.")
            tip = "Kök adım olarak ekle"
        else:
            tname = _display_name(target["op"].name)
            self._set_label(self.target_lbl, f"Ekleme hedefi: «{tname}» altı")
            self.target_root_btn.setVisible(True)
            self.act_add_child.setEnabled(True)
            self.act_add_child.setToolTip(f"Seçili aracı ekleme hedefinin («{tname}») ÇOCUĞU "
                                          f"olarak ekler (dallanma)")
            tip = f"«{tname}» altına ekle"
        # Ağaçta hedef öğe kalın (ağaç yeniden kurulunca öğeler yenidir: _rebuild_recipe_tree)
        item = self._item_for.get(id(target)) if target is not None else None
        if item is not self._target_item:
            for it, bold in ((self._target_item, False), (item, True)):
                if it is not None:
                    f = self._symbol_font(it.font(0)); f.setBold(bold); it.setFont(0, f)
            self._target_item = item
        self._plus.tip = tip

    #: Hatalı üst adım yüzünden çalışmayan adımın etiket eki
    _BLOCKED_NOTE = "(üst adım hatalı — çalışmadı)"
    #: "Sabit metin" adımının etiket eki (girdiden bağımsız; yeniden hesaplanmaz)
    _CONST_NOTE = "(sabit — yeniden hesaplanmaz)"

    @staticmethod
    def _blocked(node):
        """Üst zincirde hatalı adım var mı (bu adım o yüzden çalışmadı)?"""
        p = node["parent"]
        while p is not None:
            if p.get("error"):
                return True
            p = p["parent"]
        return False

    def _uses_global_key(self, node):
        """Adım çalışırken genel anahtarı mı kullanıyor (bağlı + genel anahtar etkin)?"""
        return (bool(node.get("key_linked")) and self._global_key_value() is not None
                and key_param(node["op"]) is not None)

    @staticmethod
    def _value_text(prm, v):
        """Parametre değerinin özet gösterimi (yön değeri kendisi; doğru/yanlış açık/kapalı)."""
        if prm.ptype == "bool":
            return "açık" if v else "kapalı"
        if v == "":
            return "(boş)"
        return str(v).replace("\n", "⏎")

    def _param_summary(self, op, values, linked_global=False):
        """Adımın parametre özeti ve tam metni: (kısa, tam). Yön her zaman, anahtar her zaman
        (genel anahtar kullanılıyorsa yazılmaz: "(genel)"), diğerleri varsayılandan farklıysa.
        32 karakteri aşan değer kısa özette ``ad=⟨N kr⟩`` olur; tam metinde aynen durur."""
        kname = key_param(op)
        defaults = engine.default_values(op)
        short, full = [], []
        for prm in op.params():
            name = prm.name
            if name not in values:
                continue
            v = values[name]
            always = name == "direction" or name == kname
            if not always and v == defaults.get(name):
                continue
            if name == kname and linked_global:
                continue
            text = self._value_text(prm, v)
            if name == "direction":
                piece = text
            elif len(text) > _PARAM_SHOWN_MAX:
                piece = f"{name}=⟨{len(text)} kr⟩"
            else:
                piece = f"{name}={text}"
            short.append(piece)
            full.append(text if name == "direction" else f"{name}={text}")
        return ", ".join(short), ", ".join(full)

    def _node_cells(self, node):
        """Ağaç satırının iki hücresi ve ipuçları (UX planı Aşama 6a):
        (adım metni, adım ipucu, çıktı metni, çıktı ipucu). Adım sütunu: araç adı (+ "(genel)")
        + parametre özeti; hatalı adımda "⚠ ad", hatalı üst adımın altında ad + not (kesilmez).
        Çıktı sütunu: sonuç (satır sonu ⏎), 4 096 karakteri aşınca "· toplam N kr — tamamı
        ortadaki Çıktı'da" notuyla; ipucu aynı sınırla. Çıktı kısaltılmaz ("…" yok)."""
        op = node["op"]
        glob = self._uses_global_key(node)
        shown = _display_name(op.name)
        name = shown + (" (genel)" if glob else "")
        short, full = self._param_summary(op, node["values"], glob)
        if node.get("error"):
            text = f"⚠ {name}"
            return text, self._node_error_text(node), "", ""
        if self._blocked(node):
            return (f"{name}  {self._BLOCKED_NOTE}",
                    f"Üst adım hata verdiği için «{shown}» çalışmadı.", "", "")
        text = name + (f"  · {short}" if short else "")
        tip = shown + (f"\n{full}" if full else "")
        if isinstance(op, ConstantTextOp):
            text = f"{shown}  {self._CONST_NOTE}"
            tip = "Sabit metin: girdiden bağımsız, yazılan metni verir (yeniden hesaplanmaz)."
        if node.get("disabled"):
            tip += "\nDevre dışı — girdiyi aynen geçirir"
        res = node.get("result")
        out = cell_text(res.replace("\n", "⏎")) if res else ""
        return text, tip, out, out

    def _style_item(self, it, node):
        """Ağaç öğesinin durumu (UX planı Aşama 3 / 6): hatalı adım hata rengi + uyarı işareti +
        ipucunda hata ve ipucu; engellenen alt adım soluk italik; devre dışı adım üstü çizili.
        Çıktı sütunu eş aralıklı ve soluk. Kalın (ekleme hedefi) korunur."""
        blocked = not node.get("error") and self._blocked(node)
        disabled = bool(node.get("disabled"))
        f = self._symbol_font(it.font(0))
        f.setItalic(blocked)
        f.setStrikeOut(disabled)
        if f != it.font(0):
            it.setFont(0, f)
        if node.get("error"):
            it.setForeground(0, theme.color("err"))
        elif blocked or disabled:
            it.setForeground(0, theme.color("muted"))
        else:
            it.setData(0, Qt.ForegroundRole, None)
        mono = self._symbol_font(self._recipe_mono())
        mono.setStrikeOut(disabled)
        it.setFont(1, mono)
        it.setForeground(1, theme.color("muted"))

    #: Simgelerin (⚠, ⏎, ⟨, ★ …) yazı tipinde glifi yoksa önce aranacağı aile. Verilmezse Qt
    #: yedek glifi bulana dek yüklü aileleri tek tek açar (kalın / italik / eş aralıklı biçimde
    #: her biri için ayrı ayrı).
    _SYMBOL_FAMILY = "Segoe UI Symbol"

    @classmethod
    def _symbol_font(cls, f):
        """Aynı yazı tipi; aile listesinin sonunda simge ailesi (reçete ağacı hücreleri, veri
        kutuları ve Pano kartları)."""
        f = QFont(f)
        fams = list(f.families()) or [f.family()]
        extra = [x for x in (cls._SYMBOL_FAMILY, _rawfont.FAMILY) if x not in fams]
        if extra:
            f.setFamilies(fams + extra)      # ham bayt gliflerinin yedeği de (bkz. gui.rawfont)
        return f

    def _recipe_mono(self):
        """Reçete çıktı sütununun eş aralıklı yazı tipi (veri kutularıyla aynı boyda; önbellekli:
        aile araması her öğede yinelenmez)."""
        pt = self.font_zoom.pt()
        cached = getattr(self, "_mono_cache", None)
        if cached is None or cached[0] != pt:
            cached = (pt, fonts.mono_font(pt))
            self._mono_cache = cached
        return cached[1]

    def _fill_item(self, it, node):
        """Öğenin metinlerini, ipuçlarını ve biçimini düğümden yazar."""
        text, tip, out, out_tip = self._node_cells(node)
        it.setText(0, text)
        it.setToolTip(0, tip)
        it.setText(1, out)
        it.setToolTip(1, out_tip)
        self._style_item(it, node)

    #: "Adım" sütununun kendiliğinden alabileceği en büyük pay (görünür alanın oranı)
    _STEP_COL_MAX = 0.6

    def _fit_recipe_columns(self):
        """Reçete ağacının iki sütun genişliği (UX planı Aşama 6a): "Adım" içeriği kadar, en
        çok görünür alanın %60'ı; "Çıktı" içeriği kadar, en az kalan alan kadar."""
        rt = getattr(self, "recipe_tree", None)
        if rt is None:
            return
        hdr = rt.header()
        vw = max(rt.viewport().width(), 1)
        filled = rt.topLevelItemCount() > 0
        w0 = getattr(self, "_step_col_user", None)      # kullanıcı sürüklediyse onun genişliği
        if w0 is None:
            w0 = max(rt.sizeHintForColumn(0) if filled else 0, hdr.sectionSizeHint(0))
            w0 = min(w0, max(int(vw * self._STEP_COL_MAX), hdr.sectionSizeHint(0)))
        w1 = max(rt.sizeHintForColumn(1) if filled else 0, hdr.sectionSizeHint(1), vw - w0)
        self._fitting_cols = True
        try:
            hdr.resizeSection(0, w0)
            hdr.resizeSection(1, w1)
        finally:
            self._fitting_cols = False

    def _on_step_col_resized(self, index, _old, new):
        """Kullanıcı "Adım" sütununu sürükledi: oturum boyunca o genişlik korunur."""
        if index == 0 and not getattr(self, "_fitting_cols", False):
            self._step_col_user = new

    def _rebuild_recipe_tree(self, select=None):
        self.recipe_tree.blockSignals(True)
        self.recipe_tree.clear()
        self._item_for = {}
        self._node_by_id = {}
        self._target_item = None        # eski öğeler silindi (kalın hedef yeniden işaretlenir)

        def add(node, parent_item):
            it = QTreeWidgetItem()
            self._fill_item(it, node)
            # DİKKAT: node dict'i parent<->children döngüsel referanslı; doğrudan
            # saklamak PySide6'da sonsuz QVariant dönüşümüne (stack overflow) yol açar.
            # Bu yüzden yalnız id(node) saklanır, çözüm _node_by_id ile yapılır.
            it.setData(0, Qt.UserRole, id(node))
            self._node_by_id[id(node)] = node
            if parent_item is None:
                self.recipe_tree.addTopLevelItem(it)
            else:
                parent_item.addChild(it)
            it.setExpanded(True)
            self._item_for[id(node)] = it
            for ch in node["children"]:
                add(ch, it)

        for root in self.recipe:
            add(root, None)
        self.recipe_tree.blockSignals(False)
        self._place_recipe_empty()
        self._update_context()          # yapı değişti: kırıntı yolu, adım sırası, hedef
        self._fit_recipe_columns()
        if select is not None and id(select) in self._item_for:
            self.recipe_tree.setCurrentItem(self._item_for[id(select)])

    def _update_tree_labels(self):
        for node_id, it in getattr(self, "_item_for", {}).items():
            node = self._node_by_id.get(it.data(0, Qt.UserRole))
            if isinstance(node, dict):
                self._fill_item(it, node)
        self._fit_recipe_columns()

    def _load_node(self, item, _prev=None):
        if item is None:
            return
        node = self._node_by_id.get(item.data(0, Qt.UserRole))
        if not isinstance(node, dict):
            return
        self.tree.blockSignals(True)
        self.tree.setCurrentItem(None)
        self.tree.blockSignals(False)
        self.current_step = node        # → ekleme hedefi de bu adım
        self.current_op = node["op"]
        self._build_params(node["op"])
        self.params.set_values(node["values"])
        self._apply_key_link()          # adımın genel anahtar bağı (zincir ikonu)
        self._after_build()
        self._update_context()
        # Ağacı baştan çalıştır: ebeveyn sonuçları taze olsun, çocuk girdisi dolsun.
        self._run_recipe()
        self._settle_layout()           # çalıştırma rozeti / bandı değiştirdiyse ara değer kalmasın

    def _sync_node_view(self):
        node = self.current_step
        if not isinstance(node, dict):
            return
        parent = node["parent"]
        if parent is None:
            src = self.recipe_src
        elif parent.get("error"):
            src = ""                # ebeveynin hata metni girdi gibi gösterilmez
        else:
            src = parent.get("result") or ""
        failed = parent is not None and (bool(parent.get("error")) or self._blocked(parent))
        self._set_input_silent(src, read_only=parent is not None,
                               source_name=parent["op"].name if parent is not None else None,
                               source_failed=failed)
        self._show_node_result(node)

    def _set_input_silent(self, text, read_only=False, source_name=None, source_failed=False):
        """Girdi kutusunu sinyal yaymadan (aracı/reçeteyi tetiklemeden) ayarlar ve kilidini
        (_set_input_locked) uygular. Sinyal bloke olduğu için istatistik satırı elle tazelenir.
        Girdinin sahibi (kaynak metin ya da başka bir adım) değiştiyse geri-al yığını sıfırlanır:
        başka adımın metni Ctrl+Z ile reçete kaynağına sızmaz; aynı sahibin yeniden
        eşitlenmesi (yazarken reçetenin çalışması) yığına dokunmaz."""
        self.input.blockSignals(True)
        if self.input.toPlainText() != text:
            self.input.setPlainText(text)
        self.input.blockSignals(False)
        cs = self.current_step
        owner = id(cs) if isinstance(cs, dict) else None
        if owner != self._input_owner:
            self.input.document().clearUndoRedoStacks()
            self._input_owner = owner
        self._set_input_locked(read_only, source_name, source_failed)
        self._in_stats_timer.start()

    def _set_input_locked(self, locked, source_name=None, source_failed=False):
        """Girdi kilidi: alt adımda girdi üst adımın çıktısıdır. Kilitliyken salt okunur,
        zemini soluk (palet Base = theme 'readonly_bg'), girdiye yazan eylemler devre dışı ve
        ipuçları nedenini söyler; "Kaynağa git" görünür; boşken yer tutucu yapıştırmayı değil
        üst adımın boş çıktısını söyler (source_failed: üst adım hatalı ya da çalışmadı). Kilit
        kalkınca hepsi geri döner."""
        locked = bool(locked)
        self._input_locked = locked
        self.input.setReadOnly(locked)
        self._apply_input_palette()
        if locked:
            # Yer tutucu yapıştırmaya değil, üst adımın boş çıktısına işaret eder
            src = f"«{source_name}»" if source_name else "Üst adımın"
            self.input.setPlaceholderText(
                f"{src} çıktısı boş" + (" (üst adım hatalı — çalışmadı)" if source_failed else ""))
        else:
            self.input.setPlaceholderText(self._IN_PLACEHOLDER)
        tip = self._LOCKED_TIP + (f" («{source_name}»)" if source_name else "") + \
            " — değiştirmek için «Kaynağa git»"
        for wr, orig in self._writer_tips:
            wr.setToolTip(tip if locked else orig)
        self.act_goto_src.setVisible(locked)
        self._refresh_actions()         # girdiye yazanların etkinliği kilide ve içeriğe bağlı

    def _apply_input_palette(self):
        """Kilitli girdinin zemini (tema değişince yeniden); kilitsizken palet sıfırlanır."""
        if self._input_locked:
            pal = QPalette(self.input.palette())
            pal.setColor(QPalette.Base, theme.color("readonly_bg"))
            self.input.setPalette(pal)
        else:
            self.input.setPalette(QPalette())

    def _goto_source(self, *_):
        """"Kaynağa git": seçili adımın zincirindeki KÖK adımı seçer."""
        node = self.current_step
        if not isinstance(node, dict):
            return
        while node["parent"] is not None:
            node = node["parent"]
        self._select_step(node)

    def _select_step(self, node):
        """Adımı reçete ağacında seçer (→ _load_node)."""
        it = self._item_for.get(id(node)) if isinstance(node, dict) else None
        if it is not None:
            self.recipe_tree.setCurrentItem(it)

    def _set_source_text(self, text):
        """Girdi kutusuna programatik yazan tüm yollar (BÜYÜK/küçük harf, boşluk sil, çıktıyı
        girdiye taşı, girdiyi temizle, Pano → Girdi) buradan geçer. Alt adımda girdi kutusu
        üst adımın sonucunun salt-okunur aynasıdır: yazılan metin hiçbir yerde kullanılmayacağı
        için işlem reddedilir. Metin, geri-al yığını korunarak değiştirilir (Ctrl+Z).
        Yazıldıysa True döner."""
        if self.input.isReadOnly():
            self._say("Bu girdi üst adımın çıktısıdır (salt-okunur) — girdiyi değiştirmek "
                      "için «Kaynağa git» ya da soldan bir araç seçin", "warn")
            return False
        cur = QTextCursor(self.input.document())
        cur.beginEditBlock()
        cur.select(QTextCursor.Document)
        cur.insertText(text)
        cur.endEditBlock()
        return True

    def _pin_to_input(self, text):
        """Pano → "Girdiye" (_write_input)."""
        self._write_input(text, "Pano maddesi")

    def _write_input(self, text, what="Pano maddesi"):
        """Metni girdiye yazar (Pano → Girdiye, aday / akış sonucunu girdiye). Alt adımda girdi
        kilitlidir: sessizce reddetmek yerine reçete kaynağının değiştirilip değiştirilmeyeceğini
        sorar (Evet → kaynak değişir — geri alınabilir —, reçete yeniden çalışır, seçili adım
        aynı kalır). Kök adımda ve tek-araçta girdi geri alınabilir biçimde değişir (Ctrl+Z)."""
        node = self.current_step
        # "… ile" (Türkçe ek): pano maddesiyle / adayla
        with_ = {"Pano maddesi": "pano maddesiyle", "Aday": "adayla"}.get(what, f"{what} ile")
        if isinstance(node, dict) and node["parent"] is not None:
            if len(text) <= 120 and "\n" not in text:
                desc = f"«{text}» ile"
            else:
                desc = f"{with_} ({len(text)} karakter, {text.count(chr(10)) + 1} satır)"
            if not self._ask("Reçete kaynağı",
                             f"Bu adımın girdisi üst adımın çıktısıdır.\n\n"
                             f"Reçete kaynağı {desc} değiştirilsin mi?"):
                return
            self._record("Reçete kaynağı değişti", with_src=True)
            self.recipe_src = text
            self._run_recipe()          # seçili adım aynı kalır (_sync_node_view)
            self._say(f"Reçete kaynağı {with_} değiştirildi")
            return
        if self._set_source_text(text):
            self._say(f"{what} girdiye aktarıldı (Ctrl+Z geri alır)")

    def _clear_input(self, *_):
        """"Girdiyi temizle" (geri alınabilir: Ctrl+Z)."""
        self._set_source_text("")

    def _clear_output(self, *_):
        """"Çıktıyı temizle": yalnız çıktı kutusu (ve varsa hata bandı)."""
        self._show_output("")

    def _on_input_changed(self):
        # Girdi değişti: önceki vanity özel anahtarı artık geçerli değil → hassas bayrağı kalkar
        # (vanity yazımı bayrağı KENDİ setPlainText'inden SONRA kurar; bkz. _write_input_from_vanity)
        self._input_sensitive = False
        # Girdi kutusu yalnız KÖK bağlamında reçete kaynağıdır (çocuk düğümde salt-okunur).
        # Reçete her tuşta değil, yazım durunca bir kez çalışır (_recipe_timer).
        if self.current_step is None:
            self.recipe_src = self.input.toPlainText()
            self._maybe_live()
            # Tek-araç modu: reçete yalnız "Yazarken" açıkken tazelenir; çıktı araca aittir.
            # Hiçbir araç seçili değilse girdi yalnız reçeteyi besler → her zaman tazelenir.
            if self.recipe and (self.live_chk.isChecked() or self.current_op is None):
                self._recipe_timer.start()
            elif self.recipe:
                self._invalidate_recipe()   # çalışmayacak: etiketler bayat sonucu taşımasın
        elif isinstance(self.current_step, dict) and self.current_step["parent"] is None:
            self.recipe_src = self.input.toPlainText()
            self._recipe_timer.start()

    @staticmethod
    def _clear_node(node):
        """Düğümün ve TÜM alt dalının sonucunu/girdisini siler (recipe_engine.clear_node)."""
        engine.clear_node(node)

    def _invalidate_recipe(self):
        """Reçete kaynağı değişti ama reçete yeniden çalıştırılmayacak (tek-araç modu, Canlı
        kapalı): düğümlerde ÖNCEKİ girdiden kalan sonuçlar silinir; böylece ağaç etiketleri
        bayat '→ sonuç' önizlemesi göstermez. Düğüme tıklamak ya da reçeteyi çalıştırmak
        sonuçları yeniden hesaplar."""
        for root in self.recipe:
            self._clear_node(root)
        self._update_tree_labels()

    def _run_recipe_deferred(self):
        """Girdi yazımı durunca reçeteyi bir kez çalıştırır (zamanlayıcı hedefi)."""
        if self.recipe:
            self._run_recipe(update_output=self._output_is_recipe())

    def _after_param_edit(self):
        # values() bağlı anahtar alanında adımın / aracın KENDİ saklı anahtarını verir: genel
        # anahtar saklı değeri ezmez (çalıştırmada _effective_values ile çözülür)
        if isinstance(self.current_step, dict):
            node = self.current_step
            new = self.params.values()
            if new != node["values"]:
                # Parametre yazımı 600 ms'de tek geri alma kaydı (aynı adımda art arda)
                self._record(f"«{node['op'].name}» parametreleri",
                             coalesce=("param", tuple(self._node_path(node) or ())))
                self._param_undo_timer.start()
            node["values"] = new
            self._run_recipe()
        else:
            if self.current_op is not None:     # araç başına son parametreler (toolParams)
                self._tool_params[self.current_op.name] = self.params.values()
            if self._note_hold is not None:     # "Tek araca dön"den sonra değer değişti:
                self._note_hold = None          # not yeniden önerilir
                self._update_context()
            self._auto_run()

    def _move_node(self, delta):
        """Seçili düğümü kardeşleri arasında yukarı (-1) / aşağı (+1) taşır."""
        node = self.current_step
        if not isinstance(node, dict):
            self._say("Taşımak için ağaçtan bir düğüm seçin", "warn")
            return
        sibs = node["parent"]["children"] if node["parent"] is not None else self.recipe
        i = next((k for k, n in enumerate(sibs) if n is node), None)
        if i is None or not 0 <= i + delta < len(sibs):   # uçta: devre dışı değil, bilgi verir
            self._say("Adım zaten " + ("en üstte" if delta < 0 else "en altta"))
            return
        self._record(f"«{node['op'].name}» taşındı")
        # Kimlikle (is) taşınır (recipe_engine.move): düğüm dict'leri döngüsel
        engine.move(self.recipe, node, delta)
        self._rebuild_recipe_tree(select=node)   # seçim → _load_node → _run_recipe

    def _recipe_menu(self, pos):
        """Reçete ağacının sağ tık menüsü: seçicideki aracı ekle, adım eylemleri (çoğalt, araya
        ekle, devre dışı, sil, taşı), dallandır, karşılaştır."""
        it = self.recipe_tree.itemAt(pos)
        menu = QMenu(self)
        name = self.recipe_pick.currentText().strip()
        if it is not None:
            self.recipe_tree.setCurrentItem(it)  # bağlamı seçili düğüme getir
            if name:
                menu.addAction(f"⤷ '{name}' alt dal ekle",
                               lambda: self._add_to_recipe(name, as_child=True))
            menu.addSeparator()
            menu.addActions([self.act_step_dup, self.act_step_dup_branch, self.act_step_insert,
                             self.act_step_disable])
            menu.addSeparator()
            menu.addActions([self.act_step_up, self.act_step_down, self.act_step_del,
                             self.act_step_del_branch])
            menu.addSeparator()
            menu.addActions([self.act_branch_keys, self.act_cmp_siblings, self.act_cmp_leaves])
        if name:
            menu.addSeparator()
            menu.addAction(f"+ '{name}' kök adım ekle",
                           lambda: self._add_to_recipe(name, as_child=False))
        if not menu.isEmpty():
            self._exec_menu(menu, self.recipe_tree.viewport().mapToGlobal(pos))

    @staticmethod
    def _exec_menu(menu, pos):
        """Menüyü gösterir (testte bu yöntem mock'lanır: QMenu.exec sınıf düzeyinde
        mock'lanamıyor)."""
        menu.exec(pos)

    # --- adım düzenleme eylemleri (UX planı Aşama 6b; saf işlevler: recipe_engine) ---
    def _step_or_warn(self, what):
        node = self.current_step
        if not isinstance(node, dict):
            self._say(f"{what} için ağaçtan bir adım seçin", "warn")
            return None
        return node

    def _step_duplicate(self, with_branch=False):
        """Ctrl+D: seçili adımın (isteğe bağlı dalıyla) kopyası hemen altına kardeş olarak;
        kopyanın değerleri eşit ama ayrı nesnedir. Kopya seçilir."""
        node = self._step_or_warn("Çoğaltmak")
        if node is None:
            return
        self._record(f"«{node['op'].name}» çoğaltıldı")
        cp = engine.duplicate(self.recipe, node, with_branch=with_branch)
        self.recipe_target = cp
        self._rebuild_recipe_tree(select=cp)
        self._say(f"Çoğaltıldı: {node['op'].name}" + (" (dalıyla)" if with_branch else ""))

    def _step_insert_above(self, *_):
        """Ins: seçicideki aracı seçili adımın ÜSTÜNE ekler (seçili adım onun alt adımı olur)."""
        node = self._step_or_warn("Araya eklemek")
        if node is None:
            return
        name = self._pick_name()
        if name is None:
            self.recipe_pick.setFocus(Qt.OtherFocusReason)
            return
        op = self.registry.get(name)
        if self._is_report(op):
            self._say(self._REPORT_TIP, "warn")
            return
        values = None
        saved = self._tool_params.get(op.name)
        if saved:
            values = self._compatible_values(op, self._saved_values(op, saved))
        self._record(f"«{op.name}» araya eklendi")
        new = engine.insert_above(self.recipe, node, op, values)
        new["key_linked"] = key_param(op) is not None
        self.recipe_target = new
        self._rebuild_recipe_tree(select=new)
        self._say(f"Araya eklendi: {op.name} (→ «{node['op'].name}» üstüne)")

    def _step_remove_only(self, *_):
        """Del: yalnız seçili adımı siler; alt adımları aynı yere, üst adıma bağlanır (geri
        alınabilir, onay istemez). Seçim kaldırılır."""
        node = self._step_or_warn("Silmek")
        if node is None:
            return
        self._record(f"«{node['op'].name}» silindi")
        engine.remove_only(self.recipe, node)
        self._after_removal()

    def _toggle_step_disabled(self, *_):
        """Devre dışı bırak / etkinleştir: devre dışı adım girdisini aynen geçirir."""
        node = self._step_or_warn("Devre dışı bırakmak")
        if node is None:
            self.act_step_disable.setChecked(False)
            return
        flag = not node.get("disabled")
        self._record(f"«{node['op'].name}» " + ("devre dışı bırakıldı" if flag
                                                else "etkinleştirildi"))
        engine.set_disabled(node, flag)
        self._run_recipe()
        self._refresh_actions()
        self._say(f"«{node['op'].name}» " + ("devre dışı — girdiyi aynen geçirir" if flag
                                             else "yeniden etkin"))

    def _exit_node_mode(self):
        """Düğüm düzenleme modundan çık: girdi kutusunu düzenlenebilir reçete-kaynağına
        döndür. (Bir çocuk düğüm seçiliyken silme/temizleme sonrası girdinin salt-okunur
        kilitli kalmasını önler.)"""
        was_node = isinstance(self.current_step, dict)
        self.current_step = None
        self._set_input_silent(self.recipe_src)
        if was_node:
            # Orta panel artık var olmayan/seçili olmayan düğümü göstermesin: başlıkta adım ve
            # parametreleri kalırsa, parametre değişimi o aracı tek-araç gibi çalıştırırdı.
            self.current_op = None
            self.params.reset()
            self._after_build()
        self._update_context()

    def _leave_step(self):
        """Esc: adım seçimini kaldırır ve adım modundan çıkar (_exit_node_mode). Araç açılmaz,
        reçete değişmez."""
        if not isinstance(self.current_step, dict):
            return
        self.recipe_tree.blockSignals(True)
        self.recipe_tree.setCurrentItem(None)
        self.recipe_tree.clearSelection()
        self.recipe_tree.blockSignals(False)
        self._exit_node_mode()
        # Çıktı artık reçeteye aittir (araç seçili değil): kutuda adımın bayat sonucu kalmasın,
        # yaprak yazılır (_step_remove ile aynı yol)
        if self.recipe:
            self._run_recipe()
        else:
            self._show_output("")
        self._say("Adım modundan çıkıldı")

    @staticmethod
    def _is_text_editor(w):
        """Odaktaki widget düzenlenebilir bir metin/sayı alanı mı? (Esc orada bir şey yapmaz.)"""
        if isinstance(w, QLineEdit):
            return not w.isReadOnly()
        if isinstance(w, (QPlainTextEdit, QTextEdit)):
            return not w.isReadOnly()
        if isinstance(w, QAbstractSpinBox):
            return not w.isReadOnly()
        if isinstance(w, QComboBox):
            return w.isEditable()
        return False

    def _on_escape(self):
        """Pencere düzeyindeki tek Esc eylemi: arama kutusu odakta ve doluysa aramayı temizler;
        çıktıda odak varken açık "Çıktıda ara" satırını kapatır (satırın kutusundaki Esc'i
        satırın kendisi işler); değilse ve odak düzenlenebilir bir metin alanında DEĞİLSE adım
        modundan çıkar."""
        fw = QApplication.focusWidget()
        if fw is self.search:
            if self.search.text():
                self.search.clear()
            return
        if self.find_bar.is_open() and fw is self.output:
            self.find_bar.close_bar()       # çıktıda ara açıkken önce arama kapanır
            return
        if self._is_text_editor(fw):
            return
        self._leave_step()

    def _back_to_tool(self, *_):
        """"Tek araca dön": adım modundan çıkar ve AYNI aracı, adımın o anki parametre
        değerleriyle, kaynak metin üzerinde tek-araç olarak açar. Adım ve reçete değişmez."""
        node = self.current_step
        if not isinstance(node, dict):
            return
        name = node["op"].name
        self._restore_params = dict(node["values"])
        # Araç adımın bağıyla açılır (bağsız adım → bağsız araç): çıktı adımın sonucudur
        self._restore_link = bool(node.get("key_linked"))
        try:
            self.tree.blockSignals(True)
            self.tree.setCurrentItem(None)      # aynı araç öğesi seçiliyse de yeniden seçilsin
            self.tree.blockSignals(False)
            self._select_tool_by_name(name)     # → _on_select (parametreler: _restore_params)
        finally:
            self._restore_params = None
            self._restore_link = None
        if self.current_step is None and self.current_op is node["op"]:
            # Not, adımı kendi çıktısına yeniden uygulamayı hemen önermesin (_update_context)
            self._note_hold = (node["op"], self._valid_target())
            self._update_context()
            self._say(f"Tek araç: {name} (adımın parametreleriyle) — reçete değişmedi")

    def _on_context_link(self, href):
        """Bağlam şeridindeki satır içi notun bağlantısı."""
        if href == "add-child" and self.current_op is not None \
                and not isinstance(self.current_step, dict) and self._valid_target() is not None:
            self._add_to_recipe(self.current_op.name, as_child=True, values=self.params.values(),
                                linked=self._tool_linked(self.current_op))

    # ---------------------------------------------------------- bağlam şeridi
    def _chain(self, node):
        """Kökten bu adıma kadar adımlar (recipe_engine.chain_to)."""
        return engine.chain_to(node) if isinstance(node, dict) else []

    def _all_nodes(self):
        """Tüm adımlar, derinlik-öncelikli (önce ebeveyn) sırayla (recipe_engine.walk)."""
        return list(engine.walk(self.recipe))

    def _fill_crumbs(self, chain):
        """Kırıntı yolunu yeniden kurar: "Reçete › ROT13 › Atbash"; her adım tıklanabilir,
        seçili adım kalın; sığmazsa baştan kısalır (_Crumbs)."""
        acts = self.crumb_bar.set_path(
            "Reçete",
            [(_display_name(n["op"].name), f"«{_display_name(n['op'].name)}» adımını seç",
              (lambda nd=n: self._select_step(nd))) for n in chain])
        self._crumb_actions = list(zip(acts, chain))

    def _update_context(self):
        """Mod, kaynak ve sahipliği gösteren her şeyi TEK yerden yazar: bağlam şeridi (rozet,
        başlık / kırıntı yolu, açıklama, "Tek araca dön", satır içi not), Girdi ve Çıktı
        kutularının başlıkları, durum çubuğundaki kalıcı mod rozeti ve ekleme hedefi."""
        if not hasattr(self, "mode_status"):
            return                      # arayüz henüz kuruluyor
        node = self.current_step if isinstance(self.current_step, dict) else None
        op = self.current_op
        target = self._valid_target()
        if node is not None:
            chain = self._chain(node)
            names = [_display_name(n["op"].name) for n in chain]
            badge = "REÇETE ADIMI"
            title = "Reçete › " + " › ".join(names)
            parent = node["parent"]
            # Kilit uyarısı başta: dar alanda başlığın kesilen kısmı adın sonu olur, uyarı değil
            in_title = ("Girdi — reçete kaynağı" if parent is None
                        else f"Girdi (salt okunur) ← «{_display_name(parent['op'].name)}» çıktısı")
            # Kısa biçimler (dar şerit): kutunun sahibi görünür kalır
            in_short = ("Girdi — kaynak" if parent is None
                        else f"Girdi ← «{_display_name(parent['op'].name)}»")
            out_title = f"Çıktı — adım: {names[-1]}"
            out_short = f"Çıktı — {names[-1]}"
            order = self._all_nodes()
            k = next((i for i, n in enumerate(order) if n is node), 0) + 1
            status = f"Reçete adımı {k}/{len(order)}"
            self._fill_crumbs(chain)
        elif op is not None:
            badge, title = "TEK ARAÇ", _display_name(op.name)
            in_title, out_title, status = "Girdi", f"Çıktı — {title}", "Tek araç"
            in_short, out_short = in_title, out_title
        else:
            # Boş durum: bağlam şeridi ne yapılacağını söyler (+ Otomatik analiz ile başla)
            badge = "ARAÇ SEÇİLMEDİ"
            title = "Soldan bir araç seçin"
            in_title, out_title, status = "Girdi", "Çıktı", "Araç seçilmedi"
            in_short, out_short = in_title, out_title
        self.mode_badge.setText(badge)
        self._set_label(self.op_title, title)
        self.op_title.setVisible(node is None)
        self.crumb_bar.setVisible(node is not None)
        self.back_btn.setVisible(node is not None)
        self.start_btn.setVisible(node is None and op is None)
        desc = (op.description or "") if op is not None else ""
        self.op_desc.setText(desc)
        # Not yalnız tek-araçta ve hedef varken. Yalnız "Tek araca dön"den hemen sonra (araç
        # ve hedef aynı adım, parametre henüz değişmemiş) not, adımı kendi çıktısına yeniden
        # uygulamayı önermez; aynı aracı bilerek hedefin altına eklemek (ör. ikinci kez
        # Base64 çöz) için not başka her durumda görünür.
        hold = self._note_hold
        note = node is None and op is not None and target is not None \
            and not (hold is not None and hold[0] is op and hold[1] is target)
        if note:
            self.ctx_note.set_note(
                "add-child", "Alt adım olarak ekle",
                f" — bu aracı «{target['op'].name}» çıktısına uygular. Girdi = kaynak metin.",
                theme.css("link"),
                f"«{op.name}» aracını şu anki parametreleriyle «{target['op'].name}» adımının "
                f"altına ekler. Şu an girdi = kaynak metin.",
                extra=desc)
        self.ctx_note.setVisible(note)
        # Açıklama satırı yerini hep korur (boşken de): şerit yüksekliği araçtan araca ve
        # moddan moda oynamaz. Not varsa açıklamanın YERİNE o satıra çıkar; açıklama notun
        # ipucunda ve sağ tık menüsünde durur.
        self.op_desc.setVisible(not note)
        self._ctx_row.setMinimumHeight(max(
            self.op_title.sizeHint().height(), self.crumb_bar.sizeHint().height(),
            self.back_btn.sizeHint().height(), self.mode_badge.sizeHint().height(),
            self.start_btn.sizeHint().height()))
        self.in_box.setTitle(in_title, in_short)
        self.out_box.setTitle(out_title, out_short)
        self.mode_status.setText(status)
        self._update_target_ui(target)
        self._update_key_info()
        self._refresh_actions()
        self._settle_layout()           # mod değişimi pencerenin asgarisini tek adımda değiştirir

    def _output_is_recipe(self):
        """Çıktı kutusu reçeteye mi ait? (düğüm seçili ya da hiçbir araç seçili değil)"""
        return isinstance(self.current_step, dict) or self.current_op is None

    @staticmethod
    def _count_nodes(nodes):
        """Düğümlerin ve tüm alt dallarının toplam sayısı (recipe_engine.count)."""
        return engine.count(nodes)

    def _ask(self, title, text):
        """Evet/Hayır sorusu (varsayılan Hayır); Evet'se True."""
        ans = QMessageBox.question(self, title, text, QMessageBox.Yes | QMessageBox.No,
                                   QMessageBox.No)
        return ans == QMessageBox.Yes

    def _confirm_step_remove(self, *_):
        """Kullanıcı yolu (Shift+Del, "Dalıyla sil…"): alt adımı olan düğüm silinmeden önce
        sorar. Programatik _step_remove() çağrısı soru sormaz."""
        node = self.current_step
        if isinstance(node, dict) and node["children"]:
            n = self._count_nodes(node["children"])
            if not self._ask("Adımı sil",
                             f"«{node['op'].name}» ve altındaki {n} adım silinecek. "
                             f"Devam edilsin mi? (Ctrl+Z geri alır)"):
                return
        self._step_remove()

    def _confirm_recipe_clear(self, *_):
        """Kullanıcı yolu ("Boşalt…" düğmesi): reçete doluysa adım sayısıyla sorar.
        Programatik _recipe_clear() çağrısı soru sormaz."""
        n = self._count_nodes(self.recipe)
        if n and not self._ask("Reçeteyi boşalt",
                               f"Reçetedeki {n} adım silinsin mi? (Ctrl+Z geri alır)"):
            return
        self._recipe_clear()

    def _step_remove(self):
        """Seçili adımı dalıyla siler (geri alınabilir)."""
        node = self.current_step
        if not isinstance(node, dict):
            self._say("Silmek için ağaçtan bir düğüm seçin", "warn")
            return
        self._record(f"«{node['op'].name}» dalıyla silindi")
        engine.remove_branch(self.recipe, node)     # kimlikle (is), == ile değil
        self._after_removal()

    def _after_removal(self):
        self._exit_node_mode()
        self._rebuild_recipe_tree()
        if self.recipe:
            self._run_recipe()
        else:
            self._show_output("")
            self._say("Reçete boşaldı")

    def _recipe_clear(self):
        # Çıktı yalnız reçeteye aitse silinir; tek-araç modunda seçili aracın sonucudur.
        had_recipe_output = bool(self.recipe) and self._output_is_recipe()
        if self.recipe:
            self._record("Reçete boşaltıldı")
        self.recipe = []
        self._exit_node_mode()
        self._rebuild_recipe_tree()
        if had_recipe_output:
            self._show_output("")
        self._say("Reçete boşaltıldı")

    # --- reçete geri alma (UX planı Aşama 6b) ---
    def _snapshot(self, with_src):
        """Geri alma kaydı: (ağaç + seçili adımın yolu JSON'u, kaynak metin ya da None). Kaynak
        metin yalnız eylem onu değiştiriyorsa saklanır ve kopyalanmaz (aynı nesne: büyük
        kaynakta kayıtlar belleği şişirmez)."""
        sel = self.current_step if isinstance(self.current_step, dict) else None
        return (engine.snapshot(self.recipe, "", sel), self.recipe_src if with_src else None)

    def _record(self, label, coalesce=None, with_src=False):
        """Yapısal eylemden ÖNCE çağrılır: o anki durum geri alma yığınına girer."""
        if self._restoring_undo:
            return
        if coalesce is None:
            self._param_undo_timer.stop()
            self._undo.seal()
        self._undo.push(label, self._snapshot(with_src), coalesce=coalesce)
        self._refresh_undo_actions()

    def _recipe_undo(self, *_):
        self._undo_redo(redo=False)

    def _recipe_redo(self, *_):
        self._undo_redo(redo=True)

    def _undo_redo(self, redo):
        """Geri al / yinele: kaydın durumu geri yüklenir, o anki durum karşı yığına girer (kayıt
        kaynak metni taşıyorsa o anki kaynak da saklanır). Seçili adım yolundan yeniden seçilir
        (eski düğüm nesneleri tutulmaz); reçete yeniden hesaplanır."""
        peek = self._undo.peek_redo() if redo else self._undo.peek_undo()
        if peek is None:
            self._say("Yinelenecek değişiklik yok" if redo else "Geri alınacak değişiklik yok")
            return
        self._param_undo_timer.stop()
        current = self._snapshot(peek[1][1] is not None)
        label, (tree_text, src) = (self._undo.redo if redo else self._undo.undo)(current)
        roots, _src, sel_path = engine.restore(tree_text, self.registry)
        self._restoring_undo = True
        try:
            if src is not None:
                self.recipe_src = src
            self.recipe = roots
            self.recipe_target = None
            node = engine.node_at(self.recipe, sel_path) if sel_path else None
            if node is None:
                self._exit_node_mode()
                self._rebuild_recipe_tree()
                if self.recipe:
                    self._run_recipe(update_output=self._output_is_recipe())
                elif self._output_is_recipe():
                    self._show_output("")
                if src is not None and not isinstance(self.current_step, dict):
                    self._set_input_silent(self.recipe_src)
            else:
                self._current_step = None       # eski ağacın adımı tutulmaz
                self._rebuild_recipe_tree(select=node)
        finally:
            self._restoring_undo = False
        self._refresh_undo_actions()
        self._say(("Yinelendi: " if redo else "Geri alındı: ") + label)

    def _refresh_undo_actions(self):
        """Geri al / Yinele eylemlerinin metni neyi geri alacağını söyler; yığın boşken kapalı."""
        if not hasattr(self, "act_undo"):
            return
        for act, label, base in ((self.act_undo, self._undo.undo_label(), "Geri al"),
                                 (self.act_redo, self._undo.redo_label(), "Yinele")):
            text = f"{base}: {label}" if label else base
            if act.text() != text:
                act.setText(text)
                keys = act.shortcuts()
                act.setToolTip(text + (f" ({keys[0].toString(QKeySequence.NativeText)})"
                                       if keys else ""))
            act.setEnabled(bool(label))

    def _run_recipe(self, *_, update_output=True, rich_node=None):
        """Tüm ağacı baştan çalıştırır (recipe_engine.run_tree; genel anahtar bağlı adımlarda
        _effective_values ile çözülür, saklı değerler değişmez). Hatalı adımın sonucu boştur
        (result=None, error_text); hata ÇIKTI DEĞİLDİR: hata bandında gösterilir. Çıktı
        kutusuna yalnız başlığında adı yazan yazar: adım modunda seçili adımın sonucu, hiçbir
        araç seçili değilken ilk-çocuk zincirinin yaprağı; tek-araç modunda reçete YALNIZ ağaç
        etiketlerini günceller (çıktı araca aittir). update_output=False (yalnız anahtar
        sözcükle): ayrıca durum çubuğu da seçili araca ait kalır (yazım sırasında reçete iletisi
        yazılmaz). rich_node verilirse o düğümün zengin (rich) sonucu aynı hesaptan üretilip
        döndürülür (üretilemediyse None)."""
        self._recipe_timer.stop()       # bekleyen gecikmeli çalıştırma artık gereksiz
        if not self.recipe:
            if update_output:
                self._say("Reçete boş — üstten araç seçip '+ Kök' ile ekleyin", "warn")
            return None
        st = engine.run_tree(self.recipe, self.recipe_src, resolve=self._resolve_node,
                             rich_node=rich_node, error_as_result=False)
        self._bridge_errors()
        self._update_tree_labels()
        if isinstance(self.current_step, dict):
            self._sync_node_view()
        elif not update_output:
            return st
        elif self.current_op is None:
            # Araç seçili değil: çıktı reçeteye aittir — ilk-çocuk zincirinin yaprağı; zincirde
            # hata varsa hatalı adım (bantta)
            self._show_node_result(engine.leaf_of_first_chain(self.recipe))
        # Reçete eylemleri (Yenile, ekle, taşı…), adım modu ve araç seçili değilken yazım buraya
        # gelir; yazım sırasında tek-araç iletisi ezilmez (yukarıdaki return).
        msg, failed = self._recipe_summary()
        self._say(msg, "err" if failed else "info")
        return st

    def _bridge_errors(self):
        """'[HATA]' köprüsü: hatayı sonuç olarak döndüren aracın (_ERR_PREFIX_OPS) "[HATA]" ile
        başlayan çıktısı GUI'de hata sayılır: adım hatalı, sonucu boş, alt dalı çalışmamış
        (temizlenir). Çekirdek değişmez."""
        for n in engine.walk(self.recipe):
            res = n.get("result")
            if not n.get("error") and self._error_result(n["op"], res):
                n["error"] = True
                n["error_text"] = res[len(self._ERR_PREFIX):].strip()
                n["result"] = None
                for ch in n["children"]:
                    engine.clear_node(ch)

    @classmethod
    def _error_result(cls, op, result):
        """Aracın sonucu aslında bir hata mı ('[HATA]' köprüsü; yalnız _ERR_PREFIX_OPS)?"""
        return (isinstance(op, cls._ERR_PREFIX_OPS) and isinstance(result, str)
                and result.startswith(cls._ERR_PREFIX))

    def _recipe_summary(self):
        """Durum iletisi 'Reçete: N adım' (hata varsa '· M hatalı (ilk: araç)') ve hatalı
        düğüm sayısı. Düğümler ağaç sırasıyla (önce ebeveyn) gezilir."""
        msg = f"Reçete: {engine.count(self.recipe)} adım"
        errors = engine.error_count(self.recipe)
        if errors:
            msg += f" · {errors} hatalı (ilk: {engine.first_error(self.recipe)['op'].name})"
        return msg, errors

    # ------------------------------------------------------- çıktı ve hata bandı
    def _show_verify(self, op, values, src, out):
        """Çözme aracının sonucu için doğrulama satırı (çözme değilse gizlenir)."""
        from core.verify import assess_step, format_line
        try:
            a = assess_step(op, values, src, out) if out else None
        except Exception:
            a = None
        if a is None:
            self.verify_band.hide()
            return
        role = {"strong": "ok", "good": "ok", "weak": "warn"}.get(a["level"], "err")
        self._verify_role = role        # tema değişince _apply_theme yeniden boyar
        self.verify_band.setText(format_line(a))
        self.verify_band.setStyleSheet(f"color:{theme.css(role)};")
        self.verify_band.show()

    def _show_output(self, text):
        """Çıktı kutusuna sonuç yazar (hata bandı kalkar, çıktı artık güncel)."""
        self.verify_band.hide()         # çözme adımıysa çağıran ayrıca gösterir
        had_band = self.error_band.is_active()
        self.error_band.clear()
        self._set_stale(False)
        self.output.setPlainText(text)
        self._sync_error_view()
        if had_band:
            self._settle_layout()       # bant kalktı: asgari yükseklik hemen kesinleşir

    def _show_error(self, text):
        """Hata ÇIKTI DEĞİLDİR: çıktı boşalır, hata (ipucuyla) çıktının üstündeki bantta durur;
        istatistik "—", Girdiye taşı / Pano'ya / Kopyala devre dışı."""
        self.verify_band.hide()
        self._set_stale(False)
        self.output.clear()
        self.error_band.show_error(text)
        self._sync_error_view()
        # Yerleşim bant için küçülsün: ardından işaretlenen hatalı alan (mark_invalid) küçülmüş
        # Parametreler alanında görünür kılınır
        self._settle_layout()

    def _sync_error_view(self):
        """Hata bandına bağlı her şey: istatistik, eylemler, çıktının asgari yüksekliği ve yer
        tutucusu (bant varken "Sonuç burada görünür" çağrısı yanıltır: çalıştırmak aynı hatayı
        verir)."""
        err = self.error_band.is_active()
        self.output.setMinimumHeight(self._OUTPUT_ERR_MIN_H if err else self._OUTPUT_MIN_H)
        self.output.setPlaceholderText("" if err else self._OUT_PLACEHOLDER)
        self._update_out_stats()
        self._refresh_actions()

    def _show_node_result(self, node):
        """Adımın sonucunu ya da hatasını gösterir. Üst adımı hatalı (çalışmamış) adımda çıktı
        boş kalır ve bant nedenini söyler."""
        if node is None:
            self._show_output("")
        elif node.get("error"):
            self._show_error(self._node_error_text(node))
            if node is self.current_step:
                self.params.mark_invalid(self._error_fields(self._node_error_message(node)))
            return
        elif self._blocked(node):
            p = node["parent"]
            while p is not None and not p.get("error"):
                p = p["parent"]
            name = p["op"].name if p is not None else "?"
            self._show_error(f"⚠ Üst adım «{name}» hata verdi; bu adım çalışmadı.")
        else:
            self._show_output(node.get("result") or "")
            if node.get("result") and not node.get("disabled"):
                try:
                    self._show_verify(node["op"], self._resolve_node(node), node.get("input") or "",
                                      node["result"])
                except Exception:
                    pass
        if node is self.current_step:
            self.params.clear_invalid()

    @staticmethod
    def _node_error_message(node):
        """Adımın hata iletisi (motorun "<Tür>: <ileti>" biçiminden ileti; ileti boşsa tür)."""
        text = node.get("error_text") or ""
        m = re.match(r"([A-Za-z_]\w*): ?(.*)\Z", text, re.S)
        if m and (hasattr(builtins, m.group(1))
                  or m.group(1).endswith(("Error", "Exception", "Warning"))):
            return m.group(2) or m.group(1)
        return text or "Bilinmeyen hata"

    def _node_error_text(self, node):
        """Adımın hatası, bantta / ipucunda gösterilecek biçimde (ipucuyla)."""
        return self._friendly_text(self._node_error_message(node))

    def _set_stale(self, stale):
        """Çıktı başlığındaki "güncel değil — Ctrl+Enter" rozeti ("Yazarken" kapalıyken girdi
        değişti; çalıştırınca kalkar)."""
        stale = bool(stale)
        if stale and hasattr(self, "verify_band"):
            self.verify_band.hide()     # eski çıktının hükmü yeni girdiye ait değil
        if stale != self._stale:
            self._stale = stale
            self.out_box.header.set_badge(self._STALE_BADGE if stale else None, "warn")
            self.out_box.fit_header()     # rozet yuvası (sığıyorsa göster) hemen kesinleşir
            self._settle_layout()

    def _update_out_stats(self):
        """Çıktı istatistiği: hata varken "—"; çıktıda seçim varsa başta "seçim: N kr"."""
        if self.error_band.is_active():
            self._set_label(self.out_stats, "—")
            return
        full = self._text_stats(self.output.toPlainText())
        sel = selection_summary(self.output) if self._has_output_selection() else ""
        self._set_label(self.out_stats, f"{sel}  ·  {full}" if sel else full)

    def _on_output_selection(self):
        """Çıktıda seçim değişti: eylem metinleri ("Seçimi kopyala"…) hemen, istatistik
        ertelenerek (sürükleyerek seçerken her adımda tüm metin sayılmasın).

        Arama çubuğu eşleşmeyi seçerken bu olay, çubuk eşleşmenin konumunu kaydetmeden ÖNCE
        gelir: seçilen metin aranan metne eşitse (ve konum henüz kayıtlı değilse) karar bir tur
        ertelenir; o zaman konum kesindir. Kullanıcının elle seçtiği başka bir eşit parça da
        böylece doğru biçimde seçim sayılır."""
        self._out_stats_timer.start()
        if self._find_may_be_selecting(self.output.textCursor()):
            self._sel_texts_timer.start()
            return
        self._sel_texts_timer.stop()
        self._update_selection_texts()

    def _watch_find_navigation(self):
        """Arama çubuğunda gezinme (F3 / Shift+F3, ◂ ▸, kutuda Enter) seçim metinlerini bir tur
        sonra yeniden değerlendirir: çubuk, kullanıcının seçtiği aralığın AYNISINA giderse seçim
        değişmez (selectionChanged gelmez) ama seçim artık aramanındır."""
        bar = self.find_bar
        for sc in bar.shortcuts():
            sc.activated.connect(self._recheck_selection_texts)
        for b in (bar.prev_btn, bar.next_btn):
            b.clicked.connect(self._recheck_selection_texts)
        bar.edit.installEventFilter(self)

    def _recheck_selection_texts(self, *_):
        self._sel_texts_timer.start()

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.KeyPress:
            if obj is self.find_bar.edit and ev.key() in (Qt.Key_Return, Qt.Key_Enter):
                self._recheck_selection_texts()     # çubuk Enter'ı kendisi işler; olay yutulmaz
            elif obj is getattr(self, "search", None) and self._search_key(ev):
                return True
            elif obj is getattr(self, "tree", None) and self._tool_tree_key(ev):
                return True
        elif (t in (QEvent.Resize, QEvent.Show)
              and getattr(self, "recipe_tree", None) is not None
              and obj is self.recipe_tree.viewport()):
            self._place_recipe_empty()
            if t == QEvent.Resize and ev.size().width() != ev.oldSize().width():
                self._fit_recipe_columns()
        elif t in (QEvent.Resize, QEvent.Show) and obj is getattr(self, "dock", None):
            if t == QEvent.Show or ev.size().width() != ev.oldSize().width():
                self._fit_dock_title()
        elif (t == QEvent.Resize and obj is getattr(self, "recipe_pick", None)
              and self.pick_error_frame.isVisible()):
            self.pick_error_frame.setGeometry(obj.rect())
        elif t == QEvent.Close and obj is getattr(self, "recipe_box", None) \
                and self._recipe_pos == "window" and not getattr(self, "_closing_all", False):
            # Ayrı reçete penceresi kapatıldı: sol sütuna döner (konum "Altta")
            ev.ignore()
            QTimer.singleShot(0, lambda: self._set_recipe_pos("bottom"))
            return True
        return super().eventFilter(obj, ev)

    @staticmethod
    def _plain_key(ev):
        """Değiştiricisiz (tuş takımı hariç) mi?"""
        return not ev.modifiers() & ~Qt.KeypadModifier

    def _search_key(self, ev):
        """Arama kutusu (UX planı Aşama 7): Enter = ilk görünen aracı aç ve girdiye geç;
        Shift+Enter = ilk görünen aracı hedefe alt adım olarak ekle; Aşağı = listeye geç.
        Esc pencere eylemidir (_on_escape: aramayı temizler). Olay işlendiyse True."""
        k = ev.key()
        mods = ev.modifiers() & ~Qt.KeypadModifier
        if k in (Qt.Key_Return, Qt.Key_Enter) and mods in (Qt.NoModifier, Qt.ShiftModifier):
            item = self._first_visible_tool()
            if item is None:
                self._say("Aramayla eşleşen araç yok", "warn")
                return True
            name = item.data(0, Qt.UserRole)
            if mods == Qt.ShiftModifier:
                self._add_to_recipe(name)
            else:
                self.tree.setCurrentItem(item)
                self.input.setFocus(Qt.OtherFocusReason)
            return True
        if k == Qt.Key_Down and mods == Qt.NoModifier:
            item = self._first_visible_tool()
            if item is not None and self.tree.currentItem() is None:
                self.tree.setCurrentItem(item)
            self.tree.setFocus(Qt.OtherFocusReason)
            return True
        return False

    def _tool_tree_key(self, ev):
        """Araç listesi: Enter = seçili aracı aç (odak girdiye); Insert = hedefe ekle."""
        if not self._plain_key(ev):
            return False
        item = self.tree.currentItem()
        name = item.data(0, Qt.UserRole) if item is not None else None
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter):
            if not name:
                return False                    # kategori: Qt aç / kapa
            if self.current_op is None or self.current_op.name != name \
                    or isinstance(self.current_step, dict):
                self.tree.setCurrentItem(None)
                self.tree.setCurrentItem(item)
            self.input.setFocus(Qt.OtherFocusReason)
            return True
        if ev.key() == Qt.Key_Insert and name:
            self._add_to_recipe(name)
            return True
        return False

    def _tool_items(self):
        """Araç listesindeki tüm öğeler, ağaç sırasıyla (kapalı kategorilerin çocukları dahil)."""
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            yield top
            for j in range(top.childCount()):
                yield top.child(j)

    def _first_visible_tool(self):
        """Araç listesinde görünen (süzgeçte gizlenmemiş) ilk araç öğesi; yoksa None."""
        for it in self._tool_items():
            if (it.data(0, Qt.UserRole) and not it.isHidden()
                    and (it.parent() is None or not it.parent().isHidden())):
                return it
        return None

    def _has_output_selection(self):
        """Çıktıda KULLANICININ seçimi var mı? "Çıktıda ara"nın etkin eşleşmeyi göstermek için
        yaptığı seçim sayılmaz: arama açıkken Kopyala / Girdiye taşı tüm çıktıya uygulanır."""
        cur = self.output.textCursor()
        return (cur.hasSelection() and not self.error_band.is_active()
                and not self._find_owns_selection(cur))

    def _find_owns_selection(self, cur):
        """Seçim arama çubuğunun etkin eşleşmesi mi? Çubuk eşleşmeyi seçince KONUMUNU saklar;
        yalnız o konumdaki seçim aramanındır (aynı metnin başka yerdeki kopyası değil)."""
        bar = self.find_bar
        if not bar.is_open():
            return False
        own = getattr(bar, "_own_sel", None)
        if own is None or (cur.selectionStart(), cur.selectionEnd()) != tuple(own[:2]):
            return False
        # Kayıt bayat olabilir (çıktı değişti, arama kutusu boşaldı): metin de eşleşmeli
        sel = _fold(cur.selectedText())
        return bool(sel) and sel == own[2] == _fold(bar.edit.text())

    def _find_may_be_selecting(self, cur):
        """Seçim olayı arama çubuğunun eşleşme seçmesinden mi geliyor olabilir (çubuk açık,
        seçilen metin aranan metne eşit — büyük/küçük harf, Türkçe İ/ı ve aksan duyarsız — ama
        konum henüz kayıtlı değil)?"""
        bar = self.find_bar
        if not (bar.is_open() and cur.hasSelection()) or self._find_owns_selection(cur):
            return False
        needle = _fold(bar.edit.text())
        return bool(needle) and _fold(cur.selectedText()) == needle

    #: Çıktı eylemlerinin (menü adı, şerit adı) çifti: seçim yokken / seçim varken / zengin
    #: görünümde (aday listesi: eylem seçili adayın nihai metnine uygulanır)
    _OUT_TEXTS = (("act_swap", ("Çıktıyı girdiye taşı", "Girdiye taşı"), "Seçimi girdiye",
                   "Adayı girdiye"),
                  ("act_pin_out", ("Çıktıyı Pano'ya", "Pano'ya"), "Seçimi Pano'ya",
                   "Adayı Pano'ya"),
                  ("act_copy", ("Çıktıyı kopyala", "Kopyala"), "Seçimi kopyala",
                   "Adayı kopyala"))

    def _update_selection_texts(self):
        """Seçim farkındalığı: çıktıda seçim varken eylemler "Seçimi kopyala / Pano'ya /
        girdiye", zengin görünümde "Adayı kopyala / Pano'ya / girdiye" adını alır (kapsamı
        adında)."""
        rich = self._rich_output()
        sel = not rich and self._has_output_selection()
        for attr, (text, short), sel_text, cand_text in self._OUT_TEXTS:
            a = getattr(self, attr)
            want = ((cand_text, cand_text) if rich else (sel_text, sel_text) if sel
                    else (text, short))
            if (a.text(), a.iconText()) != want:
                a.setText(want[0])
                a.setIconText(want[1])

    def _output_text(self):
        """Çıktı eylemlerinin metni: kullanıcının seçimi varsa seçim, yoksa tüm çıktı (arama
        çubuğunun etkin eşleşmesi seçim sayılmaz: _has_output_selection)."""
        cur = self.output.textCursor()
        if self._has_output_selection():
            return cur.selectedText().replace("\u2029", "\n")
        return self.output.toPlainText()

    def _refresh_actions(self, *_):
        """Eylemlerin etkinliği TEK yerden (UX planı Aşama 4): araç yoksa Çalıştır; girdi
        boşsa Tam Brute-Force; çıktı boş ya da hatalıysa Girdiye taşı / Pano'ya / Kopyala;
        adım seçili değilse Sil / taşı devre dışı. Yukarı/Aşağı uçta devre dışı BIRAKILMAZ
        (devre dışı eylemin tuşu ağaçta gezinmeye düşerdi). Kilitli girdide girdiye yazanlar
        _set_input_locked'da kapanır."""
        if not hasattr(self, "error_band"):
            return                      # arayüz henüz kuruluyor
        op = self.current_op
        step = isinstance(self.current_step, dict)
        has_in = not self.input.document().isEmpty()
        has_out = not self.output.document().isEmpty() and not self.error_band.is_active()
        writable = not self._input_locked
        self.act_run.setEnabled(op is not None)
        self.act_add_step.setEnabled(op is not None and not step)
        self.act_brute.setEnabled(has_in)
        # Girdi: boşken dönüşümler / Pano'ya / temizle bir şey yapmaz; kilitliyken girdiye
        # yazanlar kapalı (ipucu nedenini söyler: _set_input_locked)
        for a in (self.act_upper, self.act_lower, self.act_strip_ws, self.act_clear):
            a.setEnabled(has_in and writable)
        self.act_pin_in.setEnabled(has_in)
        # Zengin görünüm (aday listesi): eylemler yalnız SEÇİLİ adaya uygulanır; seçim yoksa
        # kapalı ve ipucu "Önce bir aday seçin" (UX planı Aşama 8)
        rich = has_out and self._rich_output()
        cand = self._selected_candidate() is not None if rich else True
        self.act_swap.setEnabled(has_out and writable and cand)
        self.act_pin_out.setEnabled(has_out and cand)
        self.act_copy.setEnabled(has_out and cand)
        tips = getattr(self, "_out_tips", None)
        if tips is None:
            tips = self._out_tips = {a: a.toolTip() for a in (self.act_swap, self.act_pin_out,
                                                              self.act_copy)}
        for a, orig in tips.items():
            if a is self.act_swap and not writable:
                continue                    # kilit ipucu (_set_input_locked) geçerli
            want = self._PICK_CANDIDATE_TIP if (rich and not cand) else orig
            if a.toolTip() != want:
                a.setToolTip(want)
        self.act_find.setEnabled(has_out)
        # Bakiye sorgula: yalnız çıktıda Bitcoin adresi deseni varken (ucuz ön tarama)
        self.act_check_balance.setEnabled(has_out and self._output_has_btc_address())
        # "Çıktıyı temizle" hata bandını da kaldırır
        self.act_clear_out.setEnabled(not self.output.document().isEmpty()
                                      or self.error_band.is_active())
        node = self.current_step if step else None
        for a in (self.act_step_del, self.act_step_del_branch, self.act_step_up,
                  self.act_step_down, self.act_step_dup, self.act_step_dup_branch,
                  self.act_step_insert, self.act_step_disable, self.act_cmp_siblings,
                  self.act_cmp_leaves):
            a.setEnabled(step)
        self.act_step_disable.setChecked(bool(node is not None and node.get("disabled")))
        self.act_branch_keys.setEnabled(node is not None and key_param(node["op"]) is not None)
        self.act_reset_params.setEnabled(op is not None and bool(self.params._widgets))
        self._style_run_btn()
        self._update_selection_texts()

    # ------------------------------------------------------------ genel anahtar
    def _global_key_value(self):
        """Genel anahtar; kutu işaretsizse ya da metin BOŞSA None (boş metin hiçbir alanın
        yerine geçmez: kutuyu anahtar yazmadan işaretlemek anahtarları '' yapmamalı)."""
        if not self.use_global_key.isChecked():
            return None
        return self.global_key.text() or None

    def _effective_values(self, op, values, linked):
        """TEK çözümleyici (UX planı Aşama 3): genel anahtar etkin ve araç/adım bağlıysa
        anahtar parametresine (core.operation.key_param) genel anahtar yazılmış KOPYA; değilse
        değerlerin kendisi. Saklı değerler hiçbir zaman değişmez."""
        gkey = self._global_key_value()
        if getattr(op, "accepts_pinned_keys", False):
            # Otomatik analiz: her zaman KOPYA; genel anahtarın kaynağı ve (seçiliyse) işaretli
            # Pano anahtarları yalnız bu kopyaya yazılır (kalıcılığa / reçete kaydına girmez)
            out = dict(values)
            kname = key_param(op)
            if linked and gkey is not None and kname is not None:
                out[kname] = gkey
                out["_key_source"] = "global"
            if str(values.get("key_sources", "")).startswith("Anahtar + "):
                out["_pinned_keys"] = self.pinboard.key_entries()
            return out
        if not linked or gkey is None:
            return values
        kname = key_param(op)
        if kname is None:
            return values
        out = dict(values)
        out[kname] = gkey
        return out

    def _resolve_node(self, node):
        """run_tree'nin çözümleyicisi: adımın etkin değerleri (bağı düğümde: key_linked)."""
        return self._effective_values(node["op"], node["values"], node.get("key_linked", False))

    def _tool_linked(self, op):
        """Tek-araç modunda araç genel anahtara bağlı mı (varsayılan bağlı; 'keyUnlinked').
        "Tek araca dön"den sonra araç, adımın bağıyla açıktır (_link_hold)."""
        if op is None:
            return False
        hold = self._link_hold
        if hold is not None and hold[0] == op.name:
            return hold[1]
        return op.name not in self._key_unlinked

    def _current_linked(self):
        """Açık araç / adım genel anahtara bağlı mı?"""
        if isinstance(self.current_step, dict):
            return bool(self.current_step.get("key_linked"))
        return self._tool_linked(self.current_op)

    def _apply_key_link(self):
        """Anahtar alanının bağ görünümü: bağlı ve genel anahtar etkinse alan salt-okunur, zincir
        ikonlu ve genel anahtarı gösterir; değilse kendi değeri düzenlenebilir (ikon bağı kurar)."""
        if self.current_op is not None and self.params.has_key():
            gkey = self._global_key_value()
            self.params.set_key_link(gkey if gkey is not None and self._current_linked()
                                     else None)
            self._style_idle_link()
        self._update_key_info()

    #: Genel anahtar kapalı/boşken zincir ikonunun ipucu: (bağlı, bağsız)
    _IDLE_LINK_TIPS = (
        "Genel anahtara bağlı — genel anahtar açılınca bu alanın yerine kullanılır (şu an "
        "kapalı ya da boş: alanın kendi değeri geçerli). Bağı çözmek için tıklayın.",
        "Genel anahtar bağı çözülü — genel anahtar açılsa da alanın kendi değeri kullanılır. "
        "Bağlamak için tıklayın.")

    def _style_idle_link(self):
        """Genel anahtar kapalı ya da boşken panel alanı bağsız gibi gösterir (düzenlenebilir,
        kendi değeri). Bağ durumu yine ayırt edilsin: bağlı adım / araçta zincir ikonu iç içe
        halkalı ama soluk, ipucu ve menü metni gerçek durumu söyler ve tıklama onu tersine
        çevirir (_on_key_link_toggled). Genel anahtar etkinken panelin kendi görünümü geçerlidir."""
        act = getattr(self.params, "_link_action", None)
        if act is None or self._global_key_value() is not None:
            return
        linked = self._current_linked()
        act.setIcon(_chain_icon(linked, theme.color("muted")))
        act.setText(MENU_LINKED if linked else MENU_UNLINKED)
        act.setToolTip(self._IDLE_LINK_TIPS[0 if linked else 1])

    def _on_key_link_toggled(self, linked):
        """Zincir ikonu (ya da anahtar alanının sağ tık menüsü): bağ adımda (key_linked) ya da
        tek-araç modunda araç adıyla ('keyUnlinked') kurulur / çözülür; sonuç yeniden
        hesaplanır. Yazmak bağı koparmaz. Genel anahtar kapalı/boşken panel alanı bağsız
        gösterdiğinden istenen değer her zaman "bağla"dır: o zaman GERÇEK durum tersine
        çevrilir (bağlı adımın bağı genel anahtar açılmadan da çözülebilir)."""
        if self._global_key_value() is None:
            linked = not self._current_linked()
        linked = bool(linked)
        node = self.current_step
        if isinstance(node, dict):
            if bool(node.get("key_linked")) != linked:
                self._record(f"«{node['op'].name}» genel anahtar bağı")
            node["key_linked"] = linked
            self._apply_key_link()
            self._run_recipe()
        elif self.current_op is not None:
            name = self.current_op.name
            self._link_hold = None              # elle verilen bağ kalıcıdır ('keyUnlinked')
            if linked:
                self._key_unlinked.discard(name)
            else:
                self._key_unlinked.add(name)
            self._settings().setValue("keyUnlinked", json.dumps(sorted(self._key_unlinked),
                                                                ensure_ascii=False))
            self._apply_key_link()
            self._auto_run()
        else:
            return
        if linked and self._global_key_value() is None:
            self._say("Genel anahtara bağlandı — genel anahtar açılınca kullanılır")
        else:
            self._say("Genel anahtara bağlandı" if linked else
                      "Genel anahtar bağı çözüldü — alanın kendi değeri kullanılır")

    def _update_key_info(self):
        """Araç çubuğunda genel anahtarın açık araçtaki karşılığı."""
        op = self.current_op
        if op is None:
            text = ""
        else:
            kname = key_param(op)
            if kname is None:
                text = "bu araç anahtar almıyor"
            else:
                prm = next((p for p in op.params() if p.name == kname), None)
                text = f"bu araçta: {prm.label if prm is not None else kname}"
                if not self._current_linked():
                    text += " (bağ çözülü)"
        if self.key_info.text() != text:
            self.key_info.setText(text)

    def _fit_key_info_width(self):
        """Durum metninin genişliği sabit: olası metinlerin (her anahtarlı aracın alan adı,
        "(bağ çözülü)" ekiyle) en uzunu kadar. Araç ya da bağ değişince genel anahtar alanı ve
        sağındaki düğmeler kaymaz; araç seçilmeden de yer ayrılıdır."""
        texts = ["bu araç anahtar almıyor"]
        for op in self.registry.all():
            kname = key_param(op)
            prm = next((p for p in op.params() if p.name == kname), None) if kname else None
            if prm is not None:
                texts.append(f"bu araçta: {prm.label} (bağ çözülü)")
        fm = self.key_info.fontMetrics()
        m = self.key_info.contentsMargins()
        self.key_info.setFixedWidth(max(fm.horizontalAdvance(t) for t in texts)
                                    + m.left() + m.right() + 4)

    def _update_status_badges(self, *_):
        """Durum çubuğunun kalıcı rozetleri: "Yazarken: açık/kapalı", "Genel anahtar: …"."""
        self.live_status.setText("Yazarken: " + ("açık" if self.live_chk.isChecked() else "kapalı"))
        on = self._global_key_value() is not None
        self.key_status.setText("Genel anahtar: " + ("açık" if on else "kapalı"))

    def _apply_global_key(self, *_):
        """Genel anahtar kutusu/metni değişince: bağ görünümü ve rozetler tazelenir; ETKİN
        anahtar (işaretli + boş değil) değiştiyse bağlı araç ve adımlar yeniden hesaplanır.
        Alanların saklı değerleri değişmez; işaretsizken yazmak hiçbir şeyi çalıştırmaz."""
        gkey = self._global_key_value()
        changed = gkey != self._applied_gkey
        self._applied_gkey = gkey
        self._apply_key_link()
        self._update_status_badges()
        if not changed:
            return
        linked_steps = any(n.get("key_linked") and key_param(n["op"]) is not None
                           for n in engine.walk(self.recipe))
        if isinstance(self.current_step, dict):
            if linked_steps:
                if any(n.get("key_linked") and getattr(n["op"], "background", False)
                       for n in engine.walk(self.recipe)):
                    self._key_pending = (False, True)
                    self._key_timer.start()     # Magic düğümlü reçete: yazım durunca bir kez
                else:
                    self._run_recipe()
            return
        tool = self.current_op is not None and self._tool_linked(self.current_op) \
            and key_param(self.current_op) is not None
        bg_tool = tool and getattr(self.current_op, "background", False)
        bg_steps = linked_steps and any(
            n.get("key_linked") and getattr(n["op"], "background", False)
            and key_param(n["op"]) is not None for n in engine.walk(self.recipe))
        if bg_tool or bg_steps:
            # Arka plan aracı (Otomatik analiz) anahtar her tuşta değil, yazım durunca çalışır
            run_tool, run_tree = self._key_pending
            self._key_pending = (run_tool or bg_tool, run_tree or bg_steps)
            self._key_timer.start()
        if tool and not bg_tool:
            self._auto_run()
        if linked_steps and not bg_steps:
            self._run_recipe(update_output=self._output_is_recipe())
        elif not linked_steps:
            self._update_tree_labels()

    def _key_fire(self):
        """Genel anahtar gecikmesinin hedefi: bekleyen tek araç / reçete çalıştırması."""
        run_tool, run_tree = self._key_pending
        self._key_pending = (False, False)
        if isinstance(self.current_step, dict):
            if run_tree:
                self._run_recipe()
            return
        if run_tool and self.current_op is not None:
            self._auto_run()
        if run_tree:
            self._run_recipe(update_output=self._output_is_recipe())

    # ------------------------------------------------- Otomatik analiz (arka plan)
    @staticmethod
    def _magic_sync():
        """Test kancası: CRYPTO_TOOLBOX_MAGIC_SYNC=1 iken arka plan aracı ana iş parçacığında çalışır."""
        return os.environ.get("CRYPTO_TOOLBOX_MAGIC_SYNC") == "1"

    def _start_magic(self, op, text, vals):
        """Arka plan aracını yeni nesille başlatır; önceki nesil durdurulur ve sonucu atılır."""
        self._magic_gen += 1
        gen = self._magic_gen
        old = self._magic_worker
        if old is not None:
            stop_worker(old, 0)         # beklemeden: sonucu nesil denetimiyle atılır
        self._magic_ctx = (gen, op, text)
        self._magic_partial_n = -1
        worker = MagicWorker(gen, type(op)(), text, vals, self)
        worker.progress.connect(self._on_magic_progress)
        worker.done.connect(self._on_magic_done)
        self._magic_worker = worker
        self.magic_strip.set_running(f"Taranıyor · {_display_name(op.name)} …")
        if self.output.toPlainText():
            self.out_box.header.set_badge("güncelleniyor", "link")
        worker.start()

    def _grow_magic_budget(self, reason):
        """Şeritteki "Bütçeyi 2× artır": dolan sınırı (süre en çok 60 sn, düğüm en çok 1 000 000)
        iki katına çıkarır; değer panelde (dolayısıyla kayıtta) kalır ve arama yeniden başlar."""
        vals = self.params.values()
        if reason == "time" and "time_budget" in vals:
            vals["time_budget"] = min(60.0, float(vals["time_budget"]) * 2)
        elif reason == "nodes" and "max_nodes" in vals:
            vals["max_nodes"] = min(1_000_000, int(vals["max_nodes"]) * 2)
        else:
            return
        self.params.set_values(vals)
        self._after_param_edit()        # kayıt (toolParams / düğüm) + yeniden çalıştırma

    def _stop_magic(self):
        """Şeritteki Durdur: arama o ana kadarki sonuçla biter (sonuç yine yazılır)."""
        if self._magic_worker is not None:
            self._magic_worker.requestInterruption()
            self.magic_strip.stop_btn.setEnabled(False)

    def _on_magic_progress(self, gen, snap):
        """Ara görüntü yalnız şerittedir (düğüm, süre, aday sayısı ve en iyi adayın zinciri).
        Aday listesi bitişte bir kez çizilir: uzun adayların ara çizimi ana iş parçacığını
        40–80 ms tutuyor ve arama sürerken arayüzün akıcılığını bozuyordu."""
        if gen != self._magic_gen or not self.magic_strip.is_running():
            return
        n = snap.get("ranked_total", 0)
        part = snap.get("ranked") or []
        best = " → ".join(str(st[0]) for st in part[0][1]) if part else ""
        self.magic_strip.set_running(
            f"Taranıyor · {snap.get('nodes', 0)} düğüm · {snap.get('elapsed', 0.0):.1f} sn · "
            f"{n} aday" + (f" · en iyi: {best}" if best else ""))

    def _on_magic_done(self, gen, st):
        if gen != self._magic_gen:
            return                       # eski nesil: yeni bir çalışma başladı
        ctx = self._magic_ctx
        self._magic_worker = None
        self._magic_ctx = None
        self.out_box.header.set_badge(self._STALE_BADGE if self._stale else None, "warn")
        # Sonuç geldiğinde araç ya da girdi değiştiyse yazılmaz (yeni çalışma zaten başlamıştır)
        if (ctx is None or self.current_op is not ctx[1] or isinstance(self.current_step, dict)
                or self.input.toPlainText() != ctx[2]):
            self.magic_strip.set_finished("")
            return
        if "error" in st:
            self.magic_strip.set_finished("")
            self._show_error(st["error"])
            self._say(f"✖ {st['error']}", "err")
            return
        stats = st.get("stats") or {}
        reason = stats.get("stop_reason", "done")
        n = len(st.get("ranked", []))
        vals = self.params.values()
        left = stats.get("queue_left")
        tail = f", kuyrukta {left}" if left else ""
        self.magic_strip.set_finished(
            {"user": f"Durduruldu: {n} aday (o ana kadar)",
             "time": f"Bütçe doldu (süre): {vals.get('time_budget', 3.0):g} sn, "
                     f"{stats.get('nodes', 0)} düğüm{tail} · {n} aday",
             "nodes": f"Bütçe doldu (düğüm): {stats.get('nodes', 0)} düğüm{tail} · {n} aday"}
            .get(reason, ""), reason)
        self._show_magic(ctx[1], st)

    def _show_magic(self, op, st):
        self.verify_band.hide()
        self.error_band.clear()
        self._set_stale(False)
        self.output.set_magic(st)
        self._sync_error_view()
        n = len(st.get("ranked", [])) + len(st.get("brute", []))
        m = len(st.get("other") or [])
        self._say(f"✔ {_display_name(op.name)} · {n} {strings.ADAY}"
                  + (f" · {m} diğer okunur çıktı" if m else ""))
        self.params.clear_invalid()

    def _set_global_key_from_pin(self, text):
        # İki ayrı sinyal (onay kutusu + metin) yerine anahtarı tek seferde uygula
        self.use_global_key.blockSignals(True)
        self.global_key.blockSignals(True)
        self.use_global_key.setChecked(True)
        self.global_key.setText(text)
        self.global_key.blockSignals(False)
        self.use_global_key.blockSignals(False)
        self._apply_global_key()
        self._say(f"Genel anahtar {strings.PANO}'dan ayarlandı")

    # -------------------------------------------------------------- çalıştırma
    def _maybe_live(self):
        """Girdi metni değişimi: "Yazarken çalıştır" açıksa araç yazım durunca bir kez çalışır
        (_LIVE_DELAY_MS); kapalıysa çıktı "güncel değil" rozeti alır. Araç seçili değilken girdi
        reçeteyi besler (çıktı reçeteye aittir)."""
        if self.current_op is None:
            return
        if self.live_chk.isChecked():
            self._live_timer.start()
        else:
            self._set_stale(True)

    def _live_fire(self):
        """Yazarken çalıştırmanın zamanlayıcı hedefi: yalnız hâlâ tek-araç modundaysa."""
        if (self.live_chk.isChecked() and self.current_op is not None
                and not isinstance(self.current_step, dict)):
            self.run_op()

    def _auto_run(self):
        # Araç seçimi / parametre değişimi: girdi varsa her zaman yeniden çalış
        if not self.current_op:
            return
        if self.input.toPlainText():
            self.run_op()
        elif not self._restoring:
            # Girdi boş: önceki aracın/parametrenin sonucu yeni başlık altında kalmasın
            self._show_output("")
            self.params.clear_invalid()
            self._say("Girdi boş")

    def run_op(self, *_):
        self._live_timer.stop()
        if not self.current_op:
            self._say("Önce bir araç seçin", "warn")
            return
        if isinstance(self.current_step, dict):
            # Düğüm modunda tek doğruluk kaynağı reçetedir: çıktı, düğümün gerçek sonucudur.
            node = self.current_step
            st = self._run_recipe(rich_node=node)
            rich = getattr(node["op"], "rich", None)
            if rich is not None and node.get("result") is not None and not node.get("error"):
                try:                    # Otomatik analiz düğümü: tıklanabilir zengin görünüm
                    if st is None:      # araç tek hesapla üretemiyor → ayrıca hesapla
                        if getattr(node["op"], "background", False):
                            st = engine.cached_rich(node["op"], node["input"],
                                                    self._resolve_node(node))
                        else:
                            st = rich(node["input"], self._resolve_node(node))
                    self.output.set_magic(st)
                except Exception:
                    pass
            elif (self._binary_auto(node["op"], node["values"]) and not node.get("error")
                  and node.get("result") is not None):
                try:                    # İkili dizi otomatik modu: [Uygula]'lı aday listesi
                    self._show_binary_candidates(node["op"], node["input"],
                                                 self._resolve_node(node), node["result"])
                except Exception:
                    pass
            return
        # Hesap ekrandaki değerle yapılır; bağlıysa anahtar genel anahtardan (_effective_values)
        op = self.current_op
        vals = self._effective_values(op, self.params.values(), self._tool_linked(op))
        text = self.input.toPlainText()
        try:
            if getattr(op, "background", False) and not self._magic_sync():
                self._start_magic(op, text, vals)
                return
            if hasattr(op, "rich"):
                self._show_magic(op, op.rich(text, vals))
                return
            elif self._binary_auto(op, vals):
                result = op.run(text, vals)
                n = self._show_binary_candidates(op, text, vals, result)
                self._say(f"✔ {_display_name(op.name)} · {n} {strings.ADAY}")
            else:
                result = op.run(text, vals)
                if self._error_result(op, result):
                    # '[HATA]' köprüsü: aracın sonuç olarak döndürdüğü hata
                    msg = result[len(self._ERR_PREFIX):].strip()
                    self._show_error(self._friendly_text(msg))
                    self.params.mark_invalid(self._error_fields(msg))
                    self._say(f"✖ {_display_name(op.name)}: {msg}", "err")
                    return
                self._show_output(result)
                self._show_verify(op, vals, text, result)
                self._say(f"✔ {_display_name(op.name)} · {len(result)} karakter")
            self.params.clear_invalid()
        except Exception as e:
            self._show_error(self._friendly_error(e))
            self.params.mark_invalid(self._error_fields(str(e)))
            self._say(f"✖ {type(e).__name__}: {e}", "err")

    @staticmethod
    def _binary_auto(op, values):
        """İkili dizi → metin aracı otomatik modda mı (aday listesi gösterilir)?"""
        return (isinstance(op, BinaryToTextOp) and isinstance(values, dict)
                and str(values.get("mode", "")).startswith("Otomatik"))

    def _show_binary_candidates(self, op, text, values, result):
        """İkili dizi otomatik modunun TÜM adayları "[Uygula]"lı listede (BinaryToTextOp
        .candidates → RichOutput.set_candidates; metin kırpılmaz). Başlık aracın metin
        çıktısının "#" satırlarıdır. Aday sayısını döndürür."""
        self.verify_band.hide()
        cands = op.candidates(text, values)
        # Başlık: aracın ilk "#" satırı; ikinci satırı ("ilk 10 aday") tam listede geçersiz
        header = [ln for ln in str(result or "").splitlines() if ln.startswith("#")][:1]
        header.append(f"# skora göre {len(cands)} {strings.ADAY} — [Uygula]: ayarı Manuel "
                      f"modda uygular ve çalıştırır")
        self.error_band.clear()
        self._set_stale(False)
        self.output.set_candidates(header, cands)
        self._sync_error_view()
        return len(cands)

    #: Hata iletisi → ipucu: (desen, ipucu). Desen iletinin küçük harfli biçiminde aranır, İLK
    #: eşleşen geçerlidir (en özgül ifade önce). Desenler belirli ifadeler / sözcük sınırlıdır:
    #: kısa alt-dizge araması yanlış ipucu üretir ('rsa' ⊂ 'varsayılan', 'pad' ⊂ 'Incorrect
    #: padding'). Araçların kendi içinde açıklayıcı Türkçe iletilerine ('Dolgu geçersiz …',
    #: 'Geçersiz hex karakteri …') ipucu eklenmez; ipucu yalnız iletinin söylemediğini söyler.
    _ERROR_HINTS = (
        (r"non-hexadecimal|non-base|odd-length",
         "Girdi/anahtar formatı seçimiyle (Hex/Base64/UTF-8) uyuşmuyor olabilir."),
        (r"invalid base64|\bbinascii\b|\bincorrect padding\b",
         "Base64 girdisi bozuk ya da eksik dolgulu (= işareti)."),
        (r"\bkey length\b|\bkey must be \d+ bytes\b|\bnot a valid tdes key\b|\bkey cannot be\b",
         "Anahtar uzunluğu yanlış. AES: 16/24/32 bayt, DES: 8, 3DES: 16/24, Blowfish: 4–56, "
         "CAST5: 5–16, RC4: 1–256, ChaCha20: 32, Salsa20: 16/32 bayt. Anahtar formatı "
         "(UTF-8/Hex/Base64) seçimi bayt sayısını değiştirir."),
        (r"\bdegenerates to single des\b",
         "3DES anahtarının 8 baytlık parçaları birbirinin aynısı olamaz (K1 ≠ K2, K2 ≠ K3)."),
        (r"\b(?:iv|nonce) (?:must|cannot) be\b|\bincorrect (?:iv|nonce) length\b",
         "IV/Nonce uzunluğu yanlış. AES IV = 16 bayt; DES / 3DES / Blowfish / CAST5 = 8; "
         "ChaCha20 nonce = 8/12; Salsa20 = 8 bayt."),
        (r"\bmust be padded to \d+ byte boundary\b|\bmust be aligned to block boundary\b",
         "Veri blok boyunun katı değil: 'Dolgu (PKCS7)' kutusunu işaretleyin ya da veriyi blok "
         "boyunun (AES: 16, diğerleri: 8 bayt) katına tamamlayın."),
        (r"\bpadding is incorrect\b|\bis not padded\b",
         "Dolgu/çözme hatası: anahtar, IV veya mod yanlış olabilir."),
        (r"tersi yok",
         "Bu anahtar bu şifre için geçersiz (26 ile aralarında asal değil)."),
        (r"boş olamaz",
         "Zorunlu bir alan boş. Örnek değerleri (placeholder) referans alın."),
        (r"\brsa\b|\bpem\b",
         "Geçerli bir PEM anahtar yapıştırın (-----BEGIN ... KEY----- ... -----END-----)."),
    )

    #: Hata kategorisi → hatalı sayılan parametre adları (UX planı Aşama 5; panel bilinmeyen
    #: adı yok sayar). Desenler _ERROR_HINTS'teki kategorilerle aynıdır.
    _ERROR_FIELDS = (
        (r"non-hexadecimal|non-base|odd-length|invalid base64|\bbinascii\b|\bincorrect padding\b",
         ("in_fmt",)),
        (r"\bkey length\b|\bkey must be \d+ bytes\b|\bnot a valid tdes key\b|\bkey cannot be\b"
         r"|\bdegenerates to single des\b", ("key", "key_fmt")),
        (r"\b(?:iv|nonce) (?:must|cannot) be\b|\bincorrect (?:iv|nonce) length\b", ("iv", "iv_fmt")),
    )

    @staticmethod
    def _friendly_text(msg: str) -> str:
        """Hata iletisi → bantta gösterilecek metin ("⚠ Hata: …" + varsa ipucu)."""
        low = msg.lower()
        hint = next((h for pat, h in MainWindow._ERROR_HINTS if re.search(pat, low)), "")
        out = f"⚠ Hata: {msg}"
        if hint:
            out += f"\n\n💡 İpucu: {hint}"
        return out

    @staticmethod
    def _friendly_error(e: Exception) -> str:
        return MainWindow._friendly_text(str(e) or type(e).__name__)

    @staticmethod
    def _error_fields(msg: str):
        """Hatanın işaret ettiği parametre adları (anahtar uzunluğu → key, key_fmt; IV → iv,
        iv_fmt; hex/base64 → in_fmt); kategori yoksa boş."""
        low = (msg or "").lower()
        return next((names for pat, names in MainWindow._ERROR_FIELDS if re.search(pat, low)), ())

    def _update_spiral_btn(self):
        is_spiral = bool(self.current_op and self.current_op.name == "Spiral kodlama")
        self.act_spiral.setVisible(is_spiral)

    def _open_spiral_view(self):
        if not (self.current_op and self.current_op.name == "Spiral kodlama"):
            return
        text = self.input.toPlainText()
        if not text:
            self._say("Spiral görünüm için önce girdi yazın", "warn")
            return
        self._spiral_dlg = SpiralView(text, self.params.values(), self)
        self._spiral_dlg.setAttribute(Qt.WA_DeleteOnClose, True)   # kapatılanlar birikmesin
        self._spiral_dlg.show()

    def _swap(self, *_):
        """"Girdiye taşı": seçim varsa seçim, yoksa tüm çıktı girdiye (Ctrl+Z geri alır);
        zengin görünümde seçili adayın nihai metni (A2 kurallarıyla: _write_input)."""
        if self._rich_output():
            cand = self._selected_candidate()
            if cand is None:
                self._say(self._PICK_CANDIDATE_TIP, "warn")
                return
            self._write_input(cand.get("result", ""), "Aday")
            return
        self._set_source_text(self._output_text())

    def _copy(self, *_):
        if self._rich_output():
            cand = self._selected_candidate()
            if cand is None:
                self._say(self._PICK_CANDIDATE_TIP, "warn")
                return
            QApplication.clipboard().setText(cand.get("result", ""))
            self._say(f"Aday {strings.KOPYALANDI}")
            return
        sel = self._has_output_selection()
        QApplication.clipboard().setText(self._output_text())
        self._say(f"Seçim {strings.KOPYALANDI}" if sel else f"Çıktı {strings.KOPYALANDI}")

    def _open_find(self, *_):
        """Ctrl+F: çıktıda arama satırı (F3 / Shift+F3 çubuk açıkken; Esc kapatır)."""
        self.find_bar.open()

    def _set_wrap(self, on):
        """"Satır kaydır": açıkken uzun satırlar çıktı genişliğinde kaydırılır, kapalıyken yatay
        kaydırma çubuğu çıkar (veri kısaltılmaz). Kalıcı: 'wrapOutput'."""
        self.output.setLineWrapMode(QTextEdit.WidgetWidth if on else QTextEdit.NoWrap)

    def _focus_tool_search(self, *_):
        """Ctrl+K: araç arama kutusu; araç listesi daraltılmışsa (F7) yerine "Hızlı ekle"
        açılır penceresi (UX planı Aşama 7)."""
        if self._tools_collapsed():
            self._open_quick_add()
            return
        self.search.setFocus(Qt.ShortcutFocusReason)
        self.search.selectAll()

    def _focus_global_key(self, *_):
        """Ctrl+G: genel anahtar alanı (ana araç çubuğu gizliyse gösterilir)."""
        self.main_toolbar.show()
        self.global_key.setFocus(Qt.ShortcutFocusReason)
        self.global_key.selectAll()

    def _add_current_as_step(self, *_):
        """Ctrl+Shift+Enter: tek-araç modundaki aracı şu anki parametreleriyle reçeteye adım
        olarak ekler — ekleme hedefinin altına (hedef yoksa kök)."""
        op = self.current_op
        if op is None or isinstance(self.current_step, dict):
            return
        self._add_to_recipe(op.name, as_child=True, values=self.params.values(),
                            linked=self._tool_linked(op))
