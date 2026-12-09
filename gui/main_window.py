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
    QTreeWidgetItem, QPlainTextEdit, QTextEdit, QLineEdit, QPushButton, QLabel,
    QScrollArea, QGroupBox, QCheckBox, QApplication, QDockWidget,
    QHeaderView, QComboBox, QMenu, QCompleter, QToolBar, QToolButton,
    QSizePolicy, QFrame, QAbstractSpinBox, QLayout,
)
from PySide6.QtWidgets import QMessageBox
from PySide6.QtCore import (Qt, QSettings, QTimer, QUrl, QStringListModel, QByteArray, QEvent,
                            QSize, QDataStream)
from PySide6.QtGui import (QFont, QDesktopServices, QAction, QTextCursor,
                           QKeySequence, QPalette, QTextDocument)

from core.appdirs import portable_home, settings_ini
from core.operation import key_param
from core.ops import build_registry
from core.ops.transform import BinaryToTextOp
from core.version import APP_VERSION
from . import recipe_engine as engine
from . import theme
from .param_panel import ParamPanel, MENU_LINKED, MENU_UNLINKED, _chain_icon
from .section import SectionHeader, ErrorBand, FindBar, selection_summary
from .pinboard import PinboardPanel
from .spiral_view import SpiralView
from .updater import UpdateChecker, RELEASES_URL, REPO_URL
from .rich_output import RichOutput
from .brute import BruteForceDialog
from .flow import FlowDialog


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
    ('İkili' = 'ikili' = 'IKILI', 'Vigenère' = 'vigenere', 'Kırp' = 'kirp')."""
    s = s.replace("İ", "i").replace("I", "i").replace("ı", "i").lower()
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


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
        self._flow_dlg = None         # tek (yeniden kullanılan) çözüm akışı penceresi
        self._tools_sizes = None      # F7 ile daraltılmadan önceki araç listesi : reçete oranı
        self._restore_params = None   # açılışta son araca yüklenecek kayıtlı parametreler
        self._restoring = False       # açılıştaki geri yükleme sürüyor (kayıtlı çıktı silinmesin)
        self._io_defaults_pending = False   # varsayılan girdi/param/çıktı yükseklikleri bekliyor
        self._input_owner = None      # girdi kutusunun sahibi: id(adım) ya da None (kaynak metin)
        self._input_locked = False    # girdi üst adımın çıktısı (salt okunur, soluk zemin)
        self._plus_tip = "Kök adım olarak ekle"   # araç satırlarındaki '+' ipucu (hedefe göre)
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
        self._apply_theme()
        theme.notifier().changed.connect(self._apply_theme)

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
                             "Girdiyi tüm algoritmalardan maksimum zincir derinliğiyle, panodaki "
                             "her nesneyi anahtar olarak kullanarak geçirir; sonucu ayrı pencerede "
                             "gösterir", "Ctrl+B")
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
                            "Seçili (yoksa tüm) çıktıyı panoya kopyalar", "Ctrl+Shift+C",
                            short="Kopyala")
        self.act_find = act("Çıktıda ara", self._open_find, "Çıktıda arar (F3 / Shift+F3: "
                            "sonraki / önceki)", "Ctrl+F", short="Ara")
        self.act_wrap = act("Satır kaydır", None,
                            "Uzun satırları çıktı genişliğinde alt satıra kaydırır; kapalıyken "
                            "yatay kaydırılır", checkable=True)
        self.act_wrap.setChecked(True)
        self.act_wrap.toggled.connect(self._set_wrap)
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
        self.act_step_del = act("✕ Sil (dalıyla)", self._confirm_step_remove,
                                "Seçili adımı (ve altındaki dalı) siler", "Del", short="✕ Sil",
                                context=tree_ctx)
        self.act_recipe_run = act("Reçeteyi yenile", self._run_recipe,
                                  "Reçeteyi yeniden hesapla", short="Yenile")
        self.act_recipe_clear = act("Reçeteyi boşalt…", self._confirm_recipe_clear,
                                    "Reçetedeki tüm adımları siler (onay ister)", short="Boşalt…")
        # --- Görünüm
        self.act_collapse_tools = act("Araç listesini daralt", None,
                                      "Araç listesini gizler; reçete sol sütunun tamamını alır",
                                      "F7", checkable=True)
        self.act_collapse_tools.toggled.connect(self._collapse_tools)
        self.act_reset_layout = act("Yerleşimi sıfırla", self._reset_layout,
                                    "Pano, araç çubuğu ve bölme oranlarını varsayılana döndürür")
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
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)

        # Sol: üstte araç ağacı (+ butonlu), altta reçete listesi
        tree_w = QWidget()
        lv = QVBoxLayout(tree_w)
        lv.setContentsMargins(6, 6, 6, 2)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Araç ara…  (Ctrl+K)")
        self.search.textChanged.connect(self._filter_tree)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(2)
        self.tree.setHeaderHidden(True)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.Fixed)
        self.tree.setColumnWidth(1, 26)
        self.tree.currentItemChanged.connect(self._on_select)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tool_menu)
        lv.addWidget(self.search)
        lv.addWidget(self.tree)
        self.count_lbl = QLabel()           # renk: _apply_theme
        lv.addWidget(self.count_lbl)

        recipe_box = QGroupBox("🧪 Reçete / işlem ağacı")
        rlv = QVBoxLayout(recipe_box)
        rlv.setContentsMargins(6, 4, 6, 6)
        rlv.setSpacing(4)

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
        self.recipe_pick.addItems([o.name for o in self.registry.all()])
        self.recipe_pick.setCurrentIndex(-1)
        self.recipe_pick.lineEdit().setPlaceholderText("araç ara / seç…")
        # Öneri listesi _fold ile (Türkçe harf/aksan duyarsız) burada süzülür;
        # QCompleter'ın yerleşik eşleştirmesi 'ingilizce' → 'İngilizce' katlamasını yapamaz.
        self._pick_model = QStringListModel([o.name for o in self.registry.all()], self)
        comp = QCompleter(self._pick_model, self)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        comp.setCompletionMode(QCompleter.UnfilteredPopupCompletion)
        self.recipe_pick.setCompleter(comp)
        self.recipe_pick.lineEdit().textEdited.connect(self._filter_pick)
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
        trow.addWidget(self.target_lbl, 1)
        trow.addWidget(self.target_root_btn)
        rlv.addLayout(trow)

        # --- ağaç ---
        self.recipe_tree = QTreeWidget()
        self.recipe_tree.setHeaderHidden(True)
        self.recipe_tree.setMinimumHeight(140)
        self.recipe_tree.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.recipe_tree.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.recipe_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.recipe_tree.customContextMenuRequested.connect(self._recipe_menu)
        self.recipe_tree.setToolTip(
            "Düğüme tıkla → girdi/param/çıktı ortada yüklenir; çocuk düğümün girdisi "
            "ebeveyninin çıktısıdır.\nDallandırmak için düğümü seç, üstten araç seçip "
            "'⤷ Alt dal' de (aynı düğüme 2+ çocuk = dal).\nSağ tık: ekle/taşı/sil.")
        self.recipe_tree.currentItemChanged.connect(self._load_node)
        # Reçete kısayolları (Del, Alt+Yukarı/Aşağı) yalnız ağaçta odak varken: araç seçicinin
        # metin kutusundaki Del karakter siler. Uçta da etkin kalırlar (devre dışı eylemin tuşu
        # ağaçta gezinmeye düşerdi).
        self.recipe_tree.addActions([self.act_step_del, self.act_step_up, self.act_step_down])
        rlv.addWidget(self.recipe_tree, 1)

        # --- taşı / sil satırı ---
        rrow = QHBoxLayout()
        rrow.setSpacing(4)
        self.step_up = self._tool_button(self.act_step_up)
        self.step_down = self._tool_button(self.act_step_down)
        self.step_del = self._tool_button(self.act_step_del)
        self.recipe_run = self._tool_button(self.act_recipe_run)
        self.recipe_clear = self._tool_button(self.act_recipe_clear)
        rrow.addWidget(self.step_up); rrow.addWidget(self.step_down)
        rrow.addWidget(self.step_del); rrow.addStretch()
        rrow.addWidget(self.recipe_run); rrow.addWidget(self.recipe_clear)
        rlv.addLayout(rrow)

        left = QSplitter(Qt.Vertical)
        left.setObjectName("leftSplit")
        left.addWidget(tree_w)
        left.addWidget(recipe_box)
        # Varsayılan araç listesi : reçete = 2 : 3 (kayıtlı oran _restore_deferred'da geri gelir)
        left.setStretchFactor(0, 2)
        left.setStretchFactor(1, 3)
        left.setCollapsible(0, True)        # Görünüm → "Araç listesini daralt" (F7)
        left.setSizes(list(self._LEFT_RATIO))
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
        self.input.setFont(mono)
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
                                    self.act_wrap, self.act_clear_out])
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
        self.output.setPlaceholderText(self._OUT_PLACEHOLDER)
        # Kısa pencerede çok parametreli araçta da Çıktı'ya okunur yer kalır: parametreler
        # (içerik kadar, en çok %40) sığmazsa kaydırılır, Çıktı asgarisinin altına ezilmez
        self.output.setMinimumHeight(self._OUTPUT_MIN_H)
        self.output.flow_requested.connect(self._open_flow)
        self.out_stats = out_box.header.stats
        self._set_label(self.out_stats, "boş")
        # Hata çıktı DEĞİLDİR: şeridin hemen altındaki bantta durur, çıktı boş kalır
        self.error_band = out_box.add(ErrorBand())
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
        self.pinboard.send_to_input.connect(self._pin_to_input)
        self.pinboard.send_to_global_key.connect(self._set_global_key_from_pin)
        self.pinboard.storage_problem.connect(self._on_pinboard_problem)
        self.dock = QDockWidget("📌 Pano", self)
        self.dock.setObjectName("pinboardDock")
        self.dock.setWidget(self.pinboard)
        self.dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable
                              | QDockWidget.DockWidgetClosable)
        self.dock.setMinimumWidth(240)
        self.addDockWidget(Qt.RightDockWidgetArea, self.dock)
        pano = self.dock.toggleViewAction()
        pano.setShortcut(QKeySequence("F9"))
        pano.setToolTip("Panoyu göster / gizle (F9)")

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
        for lbl in (self.mode_status, self.live_status, self.key_status):
            lbl.setContentsMargins(6, 0, 6, 0)
            self.statusBar().addPermanentWidget(lbl)
        self.act_live.toggled.connect(self._update_status_badges)

        # Girdi değişimi (tek araç ya da reçete kaynağı)
        self.input.textChanged.connect(self._on_input_changed)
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
        self.start_btn.setToolTip("Otomatik analiz (Magic) aracını seçer: girdiyi tanır ve olası "
                                  "çözümleri sıralar")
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
            self.act_run, self.act_live, self.act_brute, None, self.act_add_step, None,
            self.act_find_tool, self.act_focus_key, None, self.act_reset_params, self.act_spiral])
        self.edit_menu = menu("Düzen", [
            self.act_goto_src, self.act_upper, self.act_lower, self.act_strip_ws,
            self.act_pin_in, self.act_clear, None,
            self.act_swap, self.act_pin_out, self.act_copy, self.act_find, self.act_clear_out])
        self.recipe_main_menu = menu("Reçete", [
            self.act_add_root, self.act_add_child, self.act_clear_target, None,
            self.act_step_up, self.act_step_down, self.act_step_del, None,
            self.act_recipe_run, self.act_recipe_clear])
        # Ayırıcı elle sürüklenince işaret gerçek durumu izler (sonraki F7 doğru yöne gider)
        self.left_split.splitterMoved.connect(self._sync_collapse_action)
        self.view_menu = menu("Görünüm", [
            self.dock.toggleViewAction(), self.act_collapse_tools, self.act_wrap, None,
            self.act_reset_layout])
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

    def _sync_collapse_action(self, *_):
        """"Araç listesini daralt" işaretini bölmenin gerçek durumuna eşler (sinyalsiz)."""
        sizes = self.left_split.sizes()
        collapsed = len(sizes) == 2 and sizes[0] == 0 and sizes[1] > 0
        if self.act_collapse_tools.isChecked() != collapsed:
            self.act_collapse_tools.blockSignals(True)
            self.act_collapse_tools.setChecked(collapsed)
            self.act_collapse_tools.blockSignals(False)

    def _reset_layout(self):
        """Görünüm → Yerleşimi sıfırla: Pano ve araç çubuğu varsayılan yerine, bölmeler
        varsayılan oranlarına döner. Kayıt anahtarları silinmez (çıkışta yeni durum yazılır)."""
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
            self._update_label.setOpenExternalLinks(True)
            self.statusBar().addPermanentWidget(self._update_label)
        self._update_link = (latest, url)
        self._paint_update_link(latest, url)
        self._update_status(f"Yeni sürüm mevcut: v{latest}", 6000)
        if self._manual_check:
            QMessageBox.information(self, "Güncelleme",
                                    f"Yeni sürüm mevcut: v{latest}\n"
                                    f"Mevcut sürüm: v{APP_VERSION}\n\nİndirmek için: {url}")
        self._manual_check = False

    def _paint_update_link(self, latest, url):
        """'Yeni sürüm' bağlantısını tema rengiyle yazar (sürüm ve adres kaçışlanır)."""
        self._update_label.setText(
            f'<a href="{html.escape(str(url), quote=True)}" style="color:{theme.css("err")};">'
            f'🔔 Yeni sürüm v{html.escape(latest)} — indir</a>')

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
            top = f"  ·  en sık: '{ch}' ×{k}"
        uniq = len(set(s))
        return (f"{n} karakter  ·  {letters} harf  ·  {digits} rakam  ·  "
                f"{spaces} boşluk  ·  {lines} satır  ·  {uniq} benzersiz{top}")

    # ------------------------------------------------- pencere durumu kalıcılığı
    @staticmethod
    def _settings():
        ini = settings_ini()        # CRYPTO_TOOLBOX_HOME ayarlıysa INI dosyası (taşınabilir/test)
        if ini is not None:
            return QSettings(str(ini), QSettings.IniFormat)
        return QSettings("CryptoToolbox", "CryptoToolbox")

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
        for i in range(self.tree.topLevelItemCount()):
            parent = self.tree.topLevelItem(i)
            if not prefer_favorites and parent.data(0, Qt.UserRole + 1):
                continue                       # favori grubundaki kopyayı atla
            for j in range(parent.childCount()):
                child = parent.child(j)
                if child.data(0, Qt.UserRole) == name:
                    self.tree.setCurrentItem(child)
                    return

    def _save_state(self):
        st = self._settings()
        st.setValue("geometry", self.saveGeometry())
        state, pin_hidden = self._window_state()
        st.setValue("windowState", state)
        st.setValue("pinboardHidden", pin_hidden)
        # Bayrağın hangi durum kaydına ait olduğu: kaydı sonradan eski sürüm yazarsa (Pano'yu
        # orada yeniden açmış olabilir) bayrak o kayda uygulanmaz.
        st.setValue("pinboardHiddenState", self._state_digest(state) if pin_hidden else "")
        st.setValue("mainSplit", self.main_split.saveState())
        # İki bölmeli girdi | alt kap (UX planı Aşama 5). Eski üç bölmeli 'ioSplit' silinmez ve
        # üzerine yazılmaz: eski sürüm kendi kaydını okumaya devam eder.
        st.setValue("ioSplit2", self.io_split.saveState())
        st.setValue("leftSplit", self.left_split.saveState())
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
        itext = self.input.toPlainText()
        otext = self.output.toPlainText()
        st.setValue("inputText", itext if len(itext) <= 500_000 else "")
        st.setValue("outputText", otext if len(otext) <= 500_000 else "")
        # Reçete ağacı (op adları + parametreler; sonuç/parent kaydedilmez, yeniden hesaplanır)
        # Reçete kaynağı girdiyle aynı sınıra tabidir (yoksa sınır fiilen işlemez).
        st.setValue("recipeSrc", self.recipe_src if len(self.recipe_src) <= 500_000 else "")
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
        super().closeEvent(e)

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
        getirilir; kapatılmışsa (WA_DeleteOnClose ile silinir) yenisi açılır."""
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

    def _run_brute(self):
        text = self.input.toPlainText().strip()
        if not text:
            self._say("Önce girdi kutusuna şifreli metni girin", "warn")
            return
        keys = [""] + self.pinboard.all_texts()
        if self.use_global_key.isChecked() and self.global_key.text().strip():
            keys.append(self.global_key.text())
        seen, ukeys = set(), []
        for k in keys:
            if k not in seen:
                seen.add(k)
                ukeys.append(k)
        # Önceki brute-force penceresi varsa aramasını durdur ve kapat (üst üste birikmesin)
        if getattr(self, "_brute_dlg", None) is not None:
            self._shutdown_brute()
            try:
                self._brute_dlg.close()
            except Exception:
                pass
        op = self.registry.get(self._MAGIC)
        dlg = BruteForceDialog(op, text, ukeys, 4, self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        self._brute_dlg = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        # Pencere aramayı kendiliğinden başlatmaz (önce algoritma aileleri seçilir).
        # Listedeki boş anahtar "anahtarsız deneme"dir; aday olarak sayılmaz.
        n_keys = len([k for k in ukeys if k.strip()])
        self._say(f"Tam brute-force penceresi açıldı · {n_keys} anahtar "
                  f"adayı · 4 safha — aramayı ▶ Başlat ile başlatın")

    def _pin_from(self, widget):
        """Seçili (yoksa tüm) metni panoya ekler. Çıktıda arama çubuğunun etkin eşleşmesi seçim
        sayılmaz (_has_output_selection)."""
        if widget is self.output:
            sel = self._output_text() if self._has_output_selection() else ""
        else:
            sel = widget.textCursor().selectedText().replace("\u2029", "\n")
        text = sel if sel.strip() else widget.toPlainText()
        if text.strip():
            # Önce ileti, sonra ekleme: kayıt başarısız olursa panonun uyarısı bu iletinin
            # yerini alır (ters sırada "Panoya eklendi" uyarıyı ezerdi).
            self._say("Panoya eklendi")
            self.pinboard.add_item(text)

    # ------------------------------------------------- GSMG favorileri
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
        if add and name not in self.favorites:
            self.favorites.append(name)
        elif not add and name in self.favorites:
            self.favorites.remove(name)
        else:
            return
        self._save_favorites()
        # Ağaç yeniden kurulurken seçim sinyali (_on_select) tetiklenmemeli; yoksa parametre
        # paneli varsayılana döner, araç yeniden çalışır ve reçete-düğüm modundan çıkılır.
        tops = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        collapsed = {self._group_key(t) for t in tops if not t.isExpanded()}
        cur = self.tree.currentItem()       # düğüm modunda None'dır → seçim geri yüklenmez
        cur_name = cur.data(0, Qt.UserRole) if cur is not None else None
        cur_fav = bool(cur_name and cur.parent() is not None
                       and cur.parent().data(0, Qt.UserRole + 1))
        scroll = self.tree.verticalScrollBar().value()
        self.tree.blockSignals(True)
        try:
            self._populate_tree()           # arama filtresini de yeniden uygular
            for i in range(self.tree.topLevelItemCount()):
                top = self.tree.topLevelItem(i)
                if self._group_key(top) in collapsed:
                    top.setExpanded(False)
            if cur_name:
                self._select_tool_by_name(cur_name, prefer_favorites=cur_fav)
        finally:
            self.tree.blockSignals(False)
        self.tree.verticalScrollBar().setValue(scroll)
        self._say(
            ("★ GSMG favorilerine eklendi: " if add else "☆ GSMG favorilerinden çıkarıldı: ") + name)

    def _tool_menu(self, pos):
        it = self.tree.itemAt(pos)
        if it is None:
            return
        name = it.data(0, Qt.UserRole)
        if not name:          # kategori / grup başlığı
            return
        menu = QMenu(self)
        if name in self.favorites:
            menu.addAction("☆ GSMG favorilerinden çıkar", lambda: self._set_favorite(name, False))
        else:
            menu.addAction("★ GSMG favorilerine ekle", lambda: self._set_favorite(name, True))
        menu.addSeparator()
        menu.addAction("+ Reçeteye kök adım ekle", lambda: self._add_to_recipe(name, as_child=False))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _populate_tree(self):
        self.tree.clear()
        total = 0
        # ★ GSMG — favori araçların kısayol grubu (sağ-tıkla ekle/çıkar; asıl kategoriler değişmez)
        present = {o.name for o in self.registry.all()}
        gsmg = [n for n in self.favorites if n in present]
        if gsmg:
            g = QTreeWidgetItem([f"★ GSMG favorileri ({len(gsmg)})"])
            g.setData(0, Qt.UserRole + 1, True)      # favori grubu işareti (kategori değil)
            f = g.font(0); f.setBold(True); g.setFont(0, f)
            g.setToolTip(0, "GSMG favori araçları. Araca sağ-tıkla ekle/çıkar. "
                            "Tam Brute-Force: alttaki 🔨 butonu.")
            self.tree.addTopLevelItem(g)
            for n in gsmg:
                ch = QTreeWidgetItem([n])
                ch.setData(0, Qt.UserRole, n)
                ch.setToolTip(0, self._tool_tip(self.registry.get(n)))
                g.addChild(ch)
                self.tree.setItemWidget(ch, 1, self._make_plus(n))
            g.setExpanded(True)
        for cat in self.registry.categories():
            parent = QTreeWidgetItem([cat])
            parent.setExpanded(True)
            f = parent.font(0); f.setBold(True); parent.setFont(0, f)
            self.tree.addTopLevelItem(parent)
            for op in self.registry.by_category(cat):
                child = QTreeWidgetItem([op.name])
                child.setData(0, Qt.UserRole, op.name)
                child.setToolTip(0, self._tool_tip(op))
                parent.addChild(child)
                self.tree.setItemWidget(child, 1, self._make_plus(op.name))
                total += 1
        self.tree.expandAll()
        self.count_lbl.setText(f"{total} araç · {len(self.registry.categories())} kategori")
        self._filter_tree(self.search.text())    # yeniden kurulunca arama filtresi düşmesin

    @staticmethod
    def _tool_tip(op):
        """Araç öğesinin ipucu: tam ad (dar sütunda kesilebilir) + açıklama."""
        desc = (op.description or "").strip()
        return f"{op.name}\n{desc}" if desc else op.name

    @staticmethod
    def _group_key(top):
        """Üst düzey ağaç öğesinin kalıcı anahtarı (favori grubunun başlığı sayaç içerir)."""
        return "★" if top.data(0, Qt.UserRole + 1) else top.text(0)

    # ------------------------------------------------------------- olaylar
    def _filter_tree(self, text):
        text = _fold(text).strip()
        for i in range(self.tree.topLevelItemCount()):
            parent = self.tree.topLevelItem(i)
            # Kategori adı eşleşirse o kategorinin tüm araçları görünür (favori grubu hariç)
            cat_hit = (not parent.data(0, Qt.UserRole + 1)
                       and self._category_hit(text, parent.text(0)))
            any_vis = False
            for j in range(parent.childCount()):
                child = parent.child(j)
                vis = cat_hit or text in _fold(child.text(0))
                child.setHidden(not vis)
                any_vis = any_vis or vis
            parent.setHidden(not any_vis and bool(text))

    @staticmethod
    def _category_hit(query, category):
        """Katlanmış sorgu kategori adıyla eşleşiyor mu? Yalnız en az 3 karakterlik ve
        kategori adındaki bir kelimenin BAŞINA denk gelen sorgu eşleşir ('ozet', 'mod',
        'hash'); kelime ortası ya da 1-2 harflik eşleşme ('as' → 'Klasik') tüm kategoriyi
        açıp araç adı aramasını gürültüye boğardı."""
        if len(query) < 3:
            return False
        return re.search(r"(?<![0-9a-z])" + re.escape(query), _fold(category)) is not None

    def _filter_pick(self, text):
        """Reçete araç seçicisinin öneri listesini yazılan metne göre (katlayarak) süzer."""
        q = _fold(text).strip()
        names = [o.name for o in self.registry.all()]
        self._pick_model.setStringList([n for n in names if q in _fold(n)] if q else names)

    def _resolve_tool_name(self, text):
        """Yazılan metni araç adına çözer: tam ad; yoksa katlanmış eşitlik; yoksa katlanmış
        'içerir' eşleşmesi TEK ise o araç. Bulunamazsa/belirsizse None."""
        if self.registry.get(text) is not None:
            return text
        q = _fold(text).strip()
        if not q:
            return None
        names = [o.name for o in self.registry.all()]
        exact = [n for n in names if _fold(n) == q]
        if exact:
            return exact[0]
        part = [n for n in names if q in _fold(n)]
        return part[0] if len(part) == 1 else None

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
    def _make_plus(self, name):
        b = QPushButton("+")
        b.setFixedSize(20, 18)
        b.setFocusPolicy(Qt.NoFocus)        # 120+ "+" düğmesi Tab zincirine girmesin
        b.setToolTip(self._plus_tip)        # hedefi adıyla söyler (_update_target_ui)
        b.clicked.connect(lambda: self._add_to_recipe(name))
        return b

    def _default_values(self, op):
        """Aracın parametre varsayılanları (recipe_engine.default_values)."""
        return engine.default_values(op)

    def _new_node(self, op, parent):
        """Yeni adım (recipe_engine.new_node). Anahtar parametresi olan YENİ adım genel anahtara
        bağlı başlar (key_linked); genel anahtar saklı değerlere yazılmaz, çalıştırmada
        _effective_values ile çözülür."""
        node = engine.new_node(op, parent)
        node["key_linked"] = key_param(op) is not None
        return node

    def _add_to_recipe(self, name, as_child=True, values=None, linked=None):
        """Araç ekler. as_child=True ve bir ekleme hedefi (recipe_target) varsa ona ÇOCUK (dal)
        olarak, aksi halde yeni KÖK adım olarak. values verilirse yeni adım bu parametre
        değerleriyle başlar (varsayılanların üstüne); linked verilirse adımın genel anahtar bağı
        odur (tek araçtan "mevcut parametrelerle" eklenen adım aracın bağını taşır: sonucu
        ekrandakiyle aynı olur). Eklenen adım seçilir ve ekleme hedefi olur; reçete her
        eklemeden sonra çalıştırılır."""
        op = self.registry.get(self._resolve_tool_name(name) or "")
        if op is None:
            self._say(f"Araç bulunamadı (ya da birden çok araç eşleşiyor): {name}", "warn")
            return
        parent = self._valid_target() if as_child else None
        node = self._new_node(op, parent)
        if isinstance(values, dict):
            node["values"].update(self._compatible_values(op, values))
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
            f"Eklendi: {op.name}" + ("" if parent is None else f" (→ {parent['op'].name} dalı)")
            + f" · {summary}", "err" if failed else "info")

    def _add_picked(self, as_child):
        name = self.recipe_pick.currentText().strip()
        if not name:
            self._say("Önce üstteki kutudan bir araç seçin", "warn")
            return
        if as_child and self._valid_target() is None:
            self._say("Alt dal için önce ağaçtan bir düğüm seçin", "warn")
            return
        self._add_to_recipe(name, as_child=as_child)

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
            tname = target["op"].name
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
                    f = it.font(0); f.setBold(bold); it.setFont(0, f)
            self._target_item = item
        if tip != self._plus_tip:
            self._plus_tip = tip
            for i in range(self.tree.topLevelItemCount()):
                top = self.tree.topLevelItem(i)
                for j in range(top.childCount()):
                    b = self.tree.itemWidget(top.child(j), 1)
                    if b is not None:
                        b.setToolTip(tip)

    #: Hatalı üst adım yüzünden çalışmayan adımın etiket eki
    _BLOCKED_NOTE = "(üst adım hatalı — çalışmadı)"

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

    def _node_label(self, node):
        name = node["op"].name + (" (genel)" if self._uses_global_key(node) else "")
        if node.get("error"):
            return f"⚠ {name}"
        if self._blocked(node):
            return f"{name}  {self._BLOCKED_NOTE}"
        res = node.get("result")
        prev = ""
        if res:
            r = res.replace("\n", "⏎")
            prev = "  → " + (r[:30] + "…" if len(r) > 30 else r)
        return f"{name}{prev}"

    def _style_item(self, it, node):
        """Ağaç öğesinin durumu (UX planı Aşama 3): hatalı adım hata rengi + uyarı işareti +
        ipucunda hata ve ipucu; engellenen alt adım soluk italik. Kalın (ekleme hedefi) korunur."""
        blocked = not node.get("error") and self._blocked(node)
        f = it.font(0)
        if f.italic() != blocked:
            f.setItalic(blocked)
            it.setFont(0, f)
        if node.get("error"):
            it.setForeground(0, theme.color("err"))
            it.setToolTip(0, self._node_error_text(node))
        elif blocked:
            it.setForeground(0, theme.color("muted"))
            it.setToolTip(0, f"Üst adım hata verdiği için «{node['op'].name}» çalışmadı.")
        else:
            it.setData(0, Qt.ForegroundRole, None)
            it.setData(0, Qt.ToolTipRole, None)     # ağacın genel ipucu görünsün

    def _rebuild_recipe_tree(self, select=None):
        self.recipe_tree.blockSignals(True)
        self.recipe_tree.clear()
        self._item_for = {}
        self._node_by_id = {}
        self._target_item = None        # eski öğeler silindi (kalın hedef yeniden işaretlenir)

        def add(node, parent_item):
            it = QTreeWidgetItem([self._node_label(node)])
            self._style_item(it, node)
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
        self._update_context()          # yapı değişti: kırıntı yolu, adım sırası, hedef
        if select is not None and id(select) in self._item_for:
            self.recipe_tree.setCurrentItem(self._item_for[id(select)])

    def _update_tree_labels(self):
        for node_id, it in getattr(self, "_item_for", {}).items():
            node = self._node_by_id.get(it.data(0, Qt.UserRole))
            if isinstance(node, dict):
                it.setText(0, self._node_label(node))
                self._style_item(it, node)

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
        """Pano → "Girdiye". Alt adımda girdi kilitlidir: sessizce reddetmek yerine reçete
        kaynağının değiştirilip değiştirilmeyeceğini sorar (Evet → kaynak değişir, reçete
        yeniden çalışır, seçili adım aynı kalır). Kök adımda ve tek-araçta girdi geri
        alınabilir biçimde değişir."""
        node = self.current_step
        if isinstance(node, dict) and node["parent"] is not None:
            if len(text) <= 120 and "\n" not in text:
                what = f"«{text}» ile"
            else:
                what = f"pano maddesiyle ({len(text)} karakter, {text.count(chr(10)) + 1} satır)"
            if not self._ask("Reçete kaynağı",
                             f"Bu adımın girdisi üst adımın çıktısıdır.\n\n"
                             f"Reçete kaynağı {what} değiştirilsin mi?"):
                return
            self.recipe_src = text
            self._run_recipe()          # seçili adım aynı kalır (_sync_node_view)
            self._say("Reçete kaynağı pano maddesiyle değiştirildi")
            return
        if self._set_source_text(text):
            self._say("Pano maddesi girdiye aktarıldı (Ctrl+Z geri alır)")

    def _clear_input(self, *_):
        """"Girdiyi temizle" (geri alınabilir: Ctrl+Z)."""
        self._set_source_text("")

    def _clear_output(self, *_):
        """"Çıktıyı temizle": yalnız çıktı kutusu (ve varsa hata bandı)."""
        self._show_output("")

    def _on_input_changed(self):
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
            self.current_step["values"] = self.params.values()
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
        # Kimlikle (is) taşınır (recipe_engine.move): düğüm dict'leri döngüsel
        if engine.move(self.recipe, node, delta):
            self._rebuild_recipe_tree(select=node)   # seçim → _load_node → _run_recipe
        else:                                        # uçta: eylem devre dışı değil, bilgi verir
            self._say("Adım zaten " + ("en üstte" if delta < 0 else "en altta"))

    def _recipe_menu(self, pos):
        it = self.recipe_tree.itemAt(pos)
        menu = QMenu(self)
        name = self.recipe_pick.currentText().strip()
        if it is not None:
            node = self._node_by_id.get(it.data(0, Qt.UserRole))
            self.recipe_tree.setCurrentItem(it)  # bağlamı seçili düğüme getir
            if name:
                menu.addAction(f"⤷ '{name}' alt dal ekle",
                               lambda: self._add_to_recipe(name, as_child=True))
            menu.addSeparator()
            menu.addActions([self.act_step_up, self.act_step_down, self.act_step_del])
        if name:
            menu.addSeparator()
            menu.addAction(f"+ '{name}' kök adım ekle",
                           lambda: self._add_to_recipe(name, as_child=False))
        if not menu.isEmpty():
            menu.exec(self.recipe_tree.viewport().mapToGlobal(pos))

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
            [(n["op"].name, f"«{n['op'].name}» adımını seç",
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
            names = [n["op"].name for n in chain]
            badge = "REÇETE ADIMI"
            title = "Reçete › " + " › ".join(names)
            parent = node["parent"]
            # Kilit uyarısı başta: dar alanda başlığın kesilen kısmı adın sonu olur, uyarı değil
            in_title = ("Girdi — reçete kaynağı" if parent is None
                        else f"Girdi (salt okunur) ← «{parent['op'].name}» çıktısı")
            # Kısa biçimler (dar şerit): kutunun sahibi görünür kalır
            in_short = ("Girdi — kaynak" if parent is None
                        else f"Girdi ← «{parent['op'].name}»")
            out_title = f"Çıktı — adım: {node['op'].name}"
            out_short = f"Çıktı — {node['op'].name}"
            order = self._all_nodes()
            k = next((i for i, n in enumerate(order) if n is node), 0) + 1
            status = f"Reçete adımı {k}/{len(order)}"
            self._fill_crumbs(chain)
        elif op is not None:
            badge, title = "TEK ARAÇ", op.name
            in_title, out_title, status = "Girdi", f"Çıktı — {op.name}", "Tek araç"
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
        """Kullanıcı yolu (düğme / sağ tık): alt adımı olan düğüm silinmeden önce sorar.
        Programatik _step_remove() çağrısı soru sormaz."""
        node = self.current_step
        if isinstance(node, dict) and node["children"]:
            n = self._count_nodes(node["children"])
            if not self._ask("Adımı sil",
                             f"«{node['op'].name}» ve altındaki {n} adım silinecek. "
                             f"Devam edilsin mi?"):
                return
        self._step_remove()

    def _confirm_recipe_clear(self, *_):
        """Kullanıcı yolu ("Boşalt…" düğmesi): reçete doluysa adım sayısıyla sorar.
        Programatik _recipe_clear() çağrısı soru sormaz."""
        n = self._count_nodes(self.recipe)
        if n and not self._ask("Reçeteyi boşalt", f"Reçetedeki {n} adım silinsin mi?"):
            return
        self._recipe_clear()

    def _step_remove(self):
        node = self.current_step
        if not isinstance(node, dict):
            self._say("Silmek için ağaçtan bir düğüm seçin", "warn")
            return
        engine.remove_branch(self.recipe, node)     # kimlikle (is), == ile değil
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
        self.recipe = []
        self._exit_node_mode()
        self._rebuild_recipe_tree()
        if had_recipe_output:
            self._show_output("")
        self._say("Reçete boşaltıldı")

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
    def _show_output(self, text):
        """Çıktı kutusuna sonuç yazar (hata bandı kalkar, çıktı artık güncel)."""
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
        if (obj is self.find_bar.edit and ev.type() == QEvent.KeyPress
                and ev.key() in (Qt.Key_Return, Qt.Key_Enter)):
            self._recheck_selection_texts()     # çubuk Enter'ı kendisi işler; olay yutulmaz
        return super().eventFilter(obj, ev)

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

    #: Çıktı eylemlerinin (menü adı, şerit adı) çifti: seçim yokken / seçim varken
    _OUT_TEXTS = (("act_swap", ("Çıktıyı girdiye taşı", "Girdiye taşı"), "Seçimi girdiye"),
                  ("act_pin_out", ("Çıktıyı Pano'ya", "Pano'ya"), "Seçimi Pano'ya"),
                  ("act_copy", ("Çıktıyı kopyala", "Kopyala"), "Seçimi kopyala"))

    def _update_selection_texts(self):
        """Seçim farkındalığı: çıktıda seçim varken eylemler "Seçimi kopyala / Pano'ya /
        girdiye" adını alır (kapsamı adında)."""
        sel = self._has_output_selection()
        for attr, (text, short), sel_text in self._OUT_TEXTS:
            a = getattr(self, attr)
            want = (sel_text, sel_text) if sel else (text, short)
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
        self.act_swap.setEnabled(has_out and writable)
        self.act_pin_out.setEnabled(has_out)
        self.act_copy.setEnabled(has_out)
        self.act_find.setEnabled(has_out)
        # "Çıktıyı temizle" hata bandını da kaldırır
        self.act_clear_out.setEnabled(not self.output.document().isEmpty()
                                      or self.error_band.is_active())
        for a in (self.act_step_del, self.act_step_up, self.act_step_down):
            a.setEnabled(step)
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
                self._run_recipe()
            return
        tool = self.current_op is not None and self._tool_linked(self.current_op) \
            and key_param(self.current_op) is not None
        if tool:
            self._auto_run()
        if linked_steps:
            self._run_recipe(update_output=self._output_is_recipe())
        else:
            self._update_tree_labels()

    def _set_global_key_from_pin(self, text):
        # İki ayrı sinyal (onay kutusu + metin) yerine anahtarı tek seferde uygula
        self.use_global_key.blockSignals(True)
        self.global_key.blockSignals(True)
        self.use_global_key.setChecked(True)
        self.global_key.setText(text)
        self.global_key.blockSignals(False)
        self.use_global_key.blockSignals(False)
        self._apply_global_key()
        self._say("Genel anahtar panodan ayarlandı")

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
                        st = rich(node["input"], self._resolve_node(node))
                    self.output.set_magic(st)
                except Exception:
                    pass
            return
        # Hesap ekrandaki değerle yapılır; bağlıysa anahtar genel anahtardan (_effective_values)
        op = self.current_op
        vals = self._effective_values(op, self.params.values(), self._tool_linked(op))
        text = self.input.toPlainText()
        try:
            if hasattr(op, "rich"):
                st = op.rich(text, vals)
                self.error_band.clear()
                self._set_stale(False)
                self.output.set_magic(st)
                self._sync_error_view()
                n = len(st.get("ranked", [])) + len(st.get("brute", []))
                self._say(f"✔ {op.name} · {n} aday")
            else:
                result = op.run(text, vals)
                if self._error_result(op, result):
                    # '[HATA]' köprüsü: aracın sonuç olarak döndürdüğü hata
                    msg = result[len(self._ERR_PREFIX):].strip()
                    self._show_error(self._friendly_text(msg))
                    self.params.mark_invalid(self._error_fields(msg))
                    self._say(f"✖ {op.name}: {msg}", "err")
                    return
                self._show_output(result)
                self._say(f"✔ {op.name} · {len(result)} karakter")
            self.params.clear_invalid()
        except Exception as e:
            self._show_error(self._friendly_error(e))
            self.params.mark_invalid(self._error_fields(str(e)))
            self._say(f"✖ {type(e).__name__}: {e}", "err")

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
        """"Girdiye taşı": seçim varsa seçim, yoksa tüm çıktı girdiye (Ctrl+Z geri alır)."""
        self._set_source_text(self._output_text())

    def _copy(self, *_):
        sel = self._has_output_selection()
        QApplication.clipboard().setText(self._output_text())
        self._say("Seçim panoya kopyalandı" if sel else "Çıktı panoya kopyalandı")

    def _open_find(self, *_):
        """Ctrl+F: çıktıda arama satırı (F3 / Shift+F3 çubuk açıkken; Esc kapatır)."""
        self.find_bar.open()

    def _set_wrap(self, on):
        """"Satır kaydır": açıkken uzun satırlar çıktı genişliğinde kaydırılır, kapalıyken yatay
        kaydırma çubuğu çıkar (veri kısaltılmaz). Kalıcı: 'wrapOutput'."""
        self.output.setLineWrapMode(QTextEdit.WidgetWidth if on else QTextEdit.NoWrap)

    def _focus_tool_search(self, *_):
        """Ctrl+K: araç arama kutusu (araç listesi daraltılmışsa önce açılır)."""
        if self.act_collapse_tools.isChecked():
            self.act_collapse_tools.setChecked(False)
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
