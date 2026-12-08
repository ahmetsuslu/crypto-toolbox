"""Ana pencere: araç ağacı + girdi/parametre/çıktı panelleri."""
from __future__ import annotations

import base64
import datetime
import hashlib
import html
import json
import math
import os
import re
import unicodedata
from collections import Counter
from pathlib import Path

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTreeWidget,
    QTreeWidgetItem, QPlainTextEdit, QTextEdit, QLineEdit, QPushButton, QLabel,
    QScrollArea, QGroupBox, QCheckBox, QApplication, QDockWidget,
    QListWidget, QHeaderView, QComboBox, QMenu, QCompleter, QToolBar, QToolButton,
    QSizePolicy, QFrame, QAbstractSpinBox,
)
from PySide6.QtWidgets import QMessageBox
from PySide6.QtCore import (Qt, QSettings, QTimer, QUrl, QStringListModel, QByteArray, QEvent,
                            QSize)
from PySide6.QtGui import (QFont, QFontMetrics, QDesktopServices, QAction, QTextCursor,
                           QKeySequence, QPalette, QTextDocument)

from core.appdirs import portable_home, settings_ini
from core.ops import build_registry
from core.version import APP_VERSION
from . import theme
from .param_panel import ParamPanel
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


def _fold(s: str) -> str:
    """Arama için katlama: büyük/küçük harf, Türkçe İ/I/ı ve aksanlar yok sayılır
    ('İkili' = 'ikili' = 'IKILI', 'Vigenère' = 'vigenere', 'Kırp' = 'kirp')."""
    s = s.replace("İ", "i").replace("I", "i").replace("ı", "i").lower()
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


class _FitLabel(QLabel):
    """Dar alanda kısa biçime geçen arayüz etiketi (istatistik satırı, araç açıklaması).

    Tam metin text() ve ipucunda durur; ekranda sığan kadarı gösterilir. sep verilirse metin
    bu ayırıcıdaki parçalardan sığan en uzun baştaki dizi olarak gösterilir (bir parça hiçbir
    zaman ortadan kesilmez); verilmezse sözcük sınırında kesilip '…' eklenir. lines > 1 ise
    metin en çok o kadar satıra sarılır. Yalnız arayüz metni içindir; veri kısaltmaz."""

    def __init__(self, sep=None, lines=1, parent=None):
        super().__init__(parent)
        self._full = ""
        self._sep = sep
        self._lines = max(1, lines)
        if self._lines > 1:
            self.setWordWrap(True)
        sp = self.sizePolicy()           # sarmalı etikette heightForWidth bayrağı korunur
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
        fm = self.fontMetrics()
        if self._lines == 1:
            return fm.horizontalAdvance(s) <= width
        r = fm.boundingRect(0, 0, width, 1 << 20, int(Qt.TextWordWrap), s)
        return r.height() <= fm.lineSpacing() * self._lines

    def _refit(self):
        full = self._full
        width = self.contentsRect().width()
        shown = full
        if full and width > 0 and not self._fits(full, width):
            if self._sep:
                parts = full.split(self._sep)
                shown = parts[0]
                for k in range(len(parts) - 1, 0, -1):
                    cand = self._sep.join(parts[:k])
                    if self._fits(cand, width):
                        shown = cand
                        break
            else:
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


class _OwnerBox(QGroupBox):
    """Başlığı mod ve sahibi söyleyen kutu (Girdi / Çıktı). Başlık uzun araç adı taşıyabilir;
    pencerenin asgari genişliğini büyütmez: asgari genişlik yalnız içerikten gelir. Dar alanda
    başlık '…' ile kısalır (kesildiği belli olur); title() tam başlığı verir (aynı bilgi bağlam
    şeridinde de durur)."""

    def __init__(self, title="", parent=None):
        super().__init__(title, parent)
        self._full_title = title

    def setTitle(self, title):
        self._full_title = title
        self._fit_title()

    def title(self):
        return self._full_title

    def shown_title(self):
        return QGroupBox.title(self)

    def _fit_title(self):
        full = self._full_title
        f = QFont(self.font()); f.setBold(True)     # bazı biçemler başlığı kalın çizer
        fm = QFontMetrics(f)
        avail = self.width() - 24
        shown = full
        if self.width() > 0 and fm.horizontalAdvance(full) > avail:
            shown = fm.elidedText(full, Qt.ElideRight, max(avail, 20))
        if QGroupBox.title(self) != shown:
            QGroupBox.setTitle(self, shown)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_title()

    def minimumSizeHint(self):
        s = super().minimumSizeHint()
        s.setWidth(min(s.width(), QWidget.minimumSizeHint(self).width()))
        return s


class MainWindow(QMainWindow):
    #: Sol sütunun (araç listesi + reçete) varsayılan genişliği; pencere genişleyince sabit kalır
    _LEFT_W = 320
    #: Sol sütunda araç listesi : reçete varsayılan oranı (2 : 3)
    _LEFT_RATIO = (2000, 3000)
    #: Girdi : Parametreler : Çıktı varsayılan oranı
    _IO_RATIO = (2000, 1000, 3000)
    #: Parametre kaydırma alanının asgari yüksekliği (içerik kadar yükseklik UX planı Aşama 5'te)
    _PARAM_MIN_H = 64
    #: Parametreler kutusunun yer varken varsayılan yüksekliği (önceki sürümdeki sabit yükseklik)
    _PARAM_BOX_H = 190
    #: Kısa pencerede Parametreler küçülmeden önce Girdi ve Çıktı'ya asgarilerinin üstünde kalan pay
    _IO_SLACK = 150
    #: Durum çubuğu iletilerinin süresi (ms): bilgi / uyarı / hata. Süresiz ileti yoktur.
    _SAY_MS = {"info": 4000, "warn": 6000, "err": 8000}
    #: Ayar yedeğinin dosya adı ve yapıldığını gösteren QSettings anahtarı
    _BACKUP_NAME = "settings_backup.json"
    _BACKUP_FLAG = "settingsBackupDone"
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
        # Girdi YAZIMI sırasında reçeteyi her tuşta değil, yazım durunca bir kez çalıştır
        self._recipe_timer = QTimer(self)
        self._recipe_timer.setSingleShot(True)
        self._recipe_timer.setInterval(200)
        self._recipe_timer.timeout.connect(self._run_recipe_deferred)
        # Girdi/çıktı istatistikleri de her değişimde değil, değişim durunca bir kez sayılır
        # (çıktı parça parça yazılırken her parçada tüm metni saymak render'ı O(n²) yapar)
        self._in_stats_timer = QTimer(self)
        self._out_stats_timer = QTimer(self)
        for t in (self._in_stats_timer, self._out_stats_timer):
            t.setSingleShot(True)
            t.setInterval(150)
        self._in_stats_timer.timeout.connect(
            lambda: self._set_label(self.in_stats, self._text_stats(self.input.toPlainText())))
        self._out_stats_timer.timeout.connect(
            lambda: self._set_label(self.out_stats, self._text_stats(self.output.toPlainText())))
        self._build_ui()
        self._build_menu()
        self._populate_tree()
        self._apply_theme()
        theme.notifier().changed.connect(self._apply_theme)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)

        # Sol: üstte araç ağacı (+ butonlu), altta reçete listesi
        tree_w = QWidget()
        lv = QVBoxLayout(tree_w)
        lv.setContentsMargins(6, 6, 6, 2)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Araç ara…")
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
        self.add_root_btn = self._tool_button("+ Kök")
        self.add_root_btn.setToolTip("Seçili aracı yeni bir KÖK adım olarak ekler.")
        self.add_root_btn.clicked.connect(lambda: self._add_picked(as_child=False))
        self.add_child_btn = self._tool_button("⤷ Alt dal")
        self.add_child_btn.clicked.connect(lambda: self._add_picked(as_child=True))
        addrow.addWidget(self.recipe_pick, 1)
        addrow.addWidget(self.add_root_btn)
        addrow.addWidget(self.add_child_btn)
        rlv.addLayout(addrow)

        # --- ekleme hedefi: '+' ve "⤷ Alt dal" yeni adımı nereye ekler ---
        trow = QHBoxLayout()
        trow.setSpacing(4)
        # Uzun araç adı sol sütunu genişletmesin: dar alanda '…' ile kısalır, tam metin ipucunda
        self.target_lbl = _FitLabel(lines=1)
        self.target_root_btn = self._tool_button("kök yap")
        self.target_root_btn.setToolTip("Ekleme hedefini kaldırır: '+' yeni KÖK adım ekler")
        self.target_root_btn.clicked.connect(self._clear_target)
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
        rlv.addWidget(self.recipe_tree, 1)

        # --- taşı / sil satırı ---
        rrow = QHBoxLayout()
        rrow.setSpacing(4)
        self.step_up = self._tool_button("↑")
        self.step_up.setToolTip("Düğümü kardeşleri arasında yukarı taşı")
        self.step_up.clicked.connect(lambda: self._move_node(-1))
        self.step_down = self._tool_button("↓")
        self.step_down.setToolTip("Düğümü kardeşleri arasında aşağı taşı")
        self.step_down.clicked.connect(lambda: self._move_node(1))
        self.step_del = self._tool_button("✕ Sil")
        self.step_del.setToolTip("Seçili düğümü (ve altındaki dalı) sil")
        self.step_del.clicked.connect(self._confirm_step_remove)
        self.recipe_run = self._tool_button("Yenile")
        self.recipe_run.setToolTip("Reçeteyi yeniden hesapla")
        self.recipe_run.clicked.connect(self._run_recipe)
        self.recipe_clear = self._tool_button("Boşalt…")
        self.recipe_clear.setToolTip("Reçetedeki tüm adımları siler (onay ister)")
        self.recipe_clear.clicked.connect(self._confirm_recipe_clear)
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

        # Orta: girdi / parametreler / çıktı
        center = QWidget()
        cv = QVBoxLayout(center)
        cv.setContentsMargins(6, 6, 6, 6)

        # Genel anahtar (ana araç çubuğunda durur)
        self.use_global_key = QCheckBox("Genel anahtar")
        self.use_global_key.setToolTip("İşaretliyse, anahtar isteyen araçların 'Anahtar' alanı "
                                       "otomatik bu değerle doldurulur.")
        self.global_key = QLineEdit()
        self.global_key.setPlaceholderText("Tüm anahtarlı araçlarda kullanılacak anahtar / parola")
        self.global_key.setMinimumWidth(120)
        self.global_key.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.use_global_key.toggled.connect(self._apply_global_key)
        self.global_key.textChanged.connect(self._apply_global_key)

        self._build_context_bar()

        in_box = _OwnerBox("Girdi")
        self.in_box = in_box
        inl = QVBoxLayout(in_box)
        # Girdi eylem şeridi (çıktı şeridi gibi): sığmayan eylemler » menüsüne taşar, böylece
        # "Kaynağa git" ve "Girdiyi temizle" pencerenin asgari genişliğini büyütmez.
        self.in_bar = QToolBar("Girdi eylemleri")
        self.in_bar.setObjectName("inputToolbar")
        self.in_bar.setMovable(False)
        self.in_bar.setFloatable(False)
        self.in_bar.setToolButtonStyle(Qt.ToolButtonTextOnly)
        # Yalnız girdi kilitliyken (alt adımda) görünür: zincirin kök adımını seçer
        self.act_goto_src = QAction("↑ Kaynağa git", self)
        self.act_goto_src.setToolTip("Zincirin kök adımını seçer: girdisi düzenlenebilir "
                                     "reçete kaynağıdır")
        self.act_goto_src.triggered.connect(self._goto_source)
        self.act_goto_src.setVisible(False)
        self.act_upper = QAction("BÜYÜK harf", self)
        self.act_upper.setToolTip("Girdiyi büyük harfe çevirir")
        self.act_upper.triggered.connect(
            lambda: self._set_source_text(self.input.toPlainText().upper()))
        self.act_lower = QAction("küçük harf", self)
        self.act_lower.setToolTip("Girdiyi küçük harfe çevirir")
        self.act_lower.triggered.connect(
            lambda: self._set_source_text(self.input.toPlainText().lower()))
        self.act_strip_ws = QAction("Boşlukları sil", self)
        self.act_strip_ws.setToolTip("Girdideki tüm boşluk/satır sonlarını siler")
        self.act_strip_ws.triggered.connect(
            lambda: self._set_source_text(re.sub(r"\s+", "", self.input.toPlainText())))
        self.act_pin_in = QAction("📌 Panoya", self)
        self.act_pin_in.setToolTip("Seçili (yoksa tüm) girdiyi sağdaki panoya ekler")
        self.act_pin_in.triggered.connect(lambda: self._pin_from(self.input))
        # "Girdiyi temizle": eski "Temizle"nin girdi yarısı (geri alınabilir: Ctrl+Z)
        self.act_clear = QAction("Girdiyi temizle", self)
        self.act_clear.setToolTip("Girdiyi temizler (Ctrl+Z geri getirir)")
        self.act_clear.triggered.connect(self._clear_input)
        for a in (self.act_goto_src, self.act_upper, self.act_lower, self.act_strip_ws,
                  self.act_pin_in, self.act_clear):
            self.in_bar.addAction(a)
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
        self.in_stats = self._stats_label()
        inl.addWidget(self.in_bar)
        inl.addWidget(self.input)
        inl.addWidget(self.in_stats)

        param_box = QGroupBox("Parametreler")
        pbl = QVBoxLayout(param_box)
        reset_row = QHBoxLayout()
        reset_row.addStretch()
        self.spiral_btn = QPushButton("🌀 Spiral görünüm")
        self.spiral_btn.setToolTip("Spiral kodlamayı ızgara olarak göster: satır-satır yerleşim + "
                                   "spiral okuma yolu (renk sırası) + iki okunuş")
        self.spiral_btn.clicked.connect(self._open_spiral_view)
        # Yalnız Spiral kodlamada görünür; gizliyken de yerini korur ki araç seçimi pencerenin
        # asgari genişliğini değiştirmesin.
        sp = self.spiral_btn.sizePolicy(); sp.setRetainSizeWhenHidden(True)
        self.spiral_btn.setSizePolicy(sp)
        self.spiral_btn.setVisible(False)
        self.reset_btn = QPushButton("↺ Varsayılana sıfırla")
        self.reset_btn.setToolTip("Tüm parametreleri bu aracın varsayılan değerlerine döndürür")
        self.reset_btn.setMaximumWidth(180)
        self.reset_btn.clicked.connect(self._reset_params)
        reset_row.addWidget(self.spiral_btn)
        reset_row.addWidget(self.reset_btn)
        pbl.addLayout(reset_row)
        self.params = ParamPanel()
        self.params.changed.connect(self._after_param_edit)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.params)
        # Asgari yükseklik dar/kısa pencerede Çıktı'ya yer bırakacak kadar küçük; sığmayan
        # parametreler kaydırılır. Kaydırma alanı odak almaz (Tab'da görünmeyen durak olmasın).
        scroll.setMinimumHeight(self._PARAM_MIN_H)
        scroll.setFocusPolicy(Qt.NoFocus)
        self.param_scroll = scroll
        pbl.addWidget(scroll)

        # Çıktı eylem şeridi: çıktının üstünde; sığmayan eylemler » menüsüne taşar
        out_box = _OwnerBox("Çıktı")
        self.out_box = out_box
        outl = QVBoxLayout(out_box)
        self.out_bar = QToolBar("Çıktı eylemleri")
        self.out_bar.setObjectName("outputToolbar")
        self.out_bar.setMovable(False)
        self.out_bar.setFloatable(False)
        self.out_bar.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.act_swap = QAction("⇅ Çıktıyı girdiye taşı", self)
        self.act_swap.triggered.connect(self._swap)
        self.act_pin_out = QAction("📌 Çıktıyı panoya", self)
        self.act_pin_out.setToolTip("Seçili (yoksa tüm) çıktıyı sağdaki panoya ekler")
        self.act_pin_out.triggered.connect(lambda: self._pin_from(self.output))
        self.act_copy = QAction("⧉ Çıktıyı kopyala", self)
        self.act_copy.triggered.connect(self._copy)
        self.act_clear_out = QAction("Çıktıyı temizle", self)
        self.act_clear_out.setToolTip("Çıktı kutusunu temizler (girdiye ve reçeteye dokunmaz)")
        self.act_clear_out.triggered.connect(self._clear_output)
        for a in (self.act_swap, self.act_pin_out, self.act_copy, self.act_clear_out):
            self.out_bar.addAction(a)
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
        self.output.flow_requested.connect(self._open_flow)
        self.out_stats = self._stats_label()
        outl.addWidget(self.out_bar)
        outl.addWidget(self.output)
        outl.addWidget(self.out_stats)

        cv.addWidget(self.context_bar)
        self.io_split = QSplitter(Qt.Vertical)
        self.io_split.setObjectName("ioSplit")
        self.io_split.addWidget(in_box)
        self.io_split.addWidget(param_box)
        self.io_split.addWidget(out_box)
        self.io_split.setStretchFactor(0, 2)
        self.io_split.setStretchFactor(1, 1)
        self.io_split.setStretchFactor(2, 3)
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

        self._build_toolbar()

        # Durum çubuğunda kalıcı mod rozeti ("Tek araç" / "Reçete adımı 2/3")
        self.mode_status = QLabel()
        self.mode_status.setObjectName("modeStatus")
        self.statusBar().addPermanentWidget(self.mode_status)

        # Esc: pencere düzeyinde TEK eylem (aynı tuşa ikinci bir widget kısayolu tanımlanmaz:
        # "Ambiguous shortcut overload" ikisini de çalıştırmaz). Açık menü/diyaloglar ayrı
        # pencere olduğundan kendi Esc davranışları korunur.
        self.act_escape = QAction("Aramayı temizle / adım modundan çık", self)
        self.act_escape.setShortcut(QKeySequence(Qt.Key_Escape))
        self.act_escape.setShortcutContext(Qt.WindowShortcut)
        self.act_escape.triggered.connect(self._on_escape)
        self.addAction(self.act_escape)

        # Girdi değişimi (tek araç ya da reçete kaynağı)
        self.input.textChanged.connect(self._on_input_changed)
        self._chain_tab_order()
        # Girdi/çıktı istatistikleri (karakter/harf/rakam/boşluk/satır + en sık karakter)
        self.input.textChanged.connect(self._in_stats_timer.start)
        self.output.textChanged.connect(self._out_stats_timer.start)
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
    def _tool_button(text):
        """Reçete bölümünün metinli küçük düğmesi (QPushButton'dan dar)."""
        b = QToolButton()
        b.setText(text)
        b.setToolButtonStyle(Qt.ToolButtonTextOnly)
        return b

    @staticmethod
    def _stats_label():
        """Girdi/çıktı istatistik satırı: soluk, küçük; asgari genişlik dayatmaz. Dar alanda
        sığan parçalar gösterilir (hiçbir parça ortadan kesilmez); tam satır ipucundadır."""
        lbl = _FitLabel(sep="  ·  ")
        lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        MainWindow._set_label(lbl, "boş")
        return lbl

    @staticmethod
    def _set_label(lbl, text):
        """Etiket metnini yazar; tam metin ipucunda da durur (etiket dar alanda kesilebilir)."""
        lbl.setText(text)
        lbl.setToolTip(text)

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
        self.op_title = _FitLabel(lines=1)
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
        row.addWidget(self.mode_badge)
        row.addWidget(self.op_title, 1)
        row.addWidget(self.crumb_bar, 1)
        row.addWidget(self.back_btn)
        bl.addWidget(self._ctx_row)
        # Açıklama TEK satır (renk: _apply_theme): sığmayan kısım görünmez, tam metin ipucunda
        # ve sağ tık "Tam metni kopyala"da; uzun açıklama orta sütunu büyütmez.
        self.op_desc = _FitLabel(lines=1)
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
        """Ana araç çubuğu: Çalıştır, Canlı, genel anahtar, Tam Brute-Force, Pano."""
        tb = QToolBar("Ana araç çubuğu", self)
        tb.setObjectName("mainToolbar")
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextOnly)
        # Gizlenemez: Çalıştır, Canlı, genel anahtar ve Tam Brute-Force yalnız buradadır
        # (bağlam menüsünde "Ana araç çubuğu" öğesi çıkmaz; eski kayıt gizli açsa da görünür).
        tb.toggleViewAction().setVisible(False)
        self.main_toolbar = tb
        self.act_run = QAction("▶ Çalıştır", self)
        self.act_run.setShortcuts([QKeySequence("Ctrl+Return"), QKeySequence("Ctrl+Enter")])
        self.act_run.setToolTip("Seçili aracı (ya da reçete adımını) çalıştır (Ctrl+Enter)")
        self.act_run.triggered.connect(self.run_op)
        self.act_live = QAction("Canlı (otomatik çalıştır)", self)
        self.act_live.setCheckable(True)
        self.act_live.setShortcut(QKeySequence("Ctrl+L"))
        self.act_live.setToolTip("Açıkken girdi her değiştiğinde seçili araç kendiliğinden "
                                 "çalışır (Ctrl+L)")
        self.live_chk = self.act_live       # eski ad: isChecked / setChecked / toggled aynı
        # Araç çubuğunda onay kutusu olarak görünür (aç/kapa olduğu belli olsun); eylemle eşli
        self.live_box = QCheckBox(self.act_live.text())
        self.live_box.setToolTip(self.act_live.toolTip())
        self.live_box.toggled.connect(self.act_live.setChecked)
        self.act_live.toggled.connect(self.live_box.setChecked)
        self.act_brute = QAction("🔨 Tam Brute-Force", self)
        self.act_brute.setShortcut(QKeySequence("Ctrl+B"))
        self.act_brute.setToolTip("Girdiyi tüm algoritmalardan maksimum zincir derinliğiyle, "
                                  "panodaki her nesneyi anahtar olarak kullanarak geçirir; "
                                  "sonucu ayrı pencerede gösterir (Ctrl+B).")
        self.act_brute.triggered.connect(self._run_brute)
        tb.addAction(self.act_run)
        tb.addWidget(self.live_box)
        tb.addSeparator()
        tb.addWidget(self.use_global_key)
        tb.addWidget(self.global_key)
        tb.addSeparator()
        tb.addAction(self.act_brute)
        tb.addAction(self.dock.toggleViewAction())
        self.addToolBar(Qt.TopToolBarArea, tb)
        # Kısayollar araç çubuğundaki düğmeye bağlı kalmasın (pencere düzeyinde de etkin)
        self.addActions([self.act_run, self.act_live, self.act_brute])
        # Eski adlar korunur: araç çubuğundaki düğmeler (.click / .isEnabled)
        self.run_btn = tb.widgetForAction(self.act_run)
        self.brute_btn = tb.widgetForAction(self.act_brute)

    def _build_menu(self):
        bar = self.menuBar()
        # Araç çubuğu, girdi ve çıktı şeritlerindeki eylemlerin klavyeyle (Alt / F10) erişilen
        # yolu; aynı QAction nesneleri (etkinlik/görünürlük her yerde aynı: "Kaynağa git" yalnız
        # girdi kilitliyken görünür, kilitliyken girdiye yazanlar devre dışıdır)
        toolm = bar.addMenu("Araç")
        toolm.addAction(self.act_run)
        toolm.addAction(self.act_live)
        toolm.addAction(self.act_brute)
        toolm.addSeparator()
        for a in (self.act_goto_src, self.act_upper, self.act_lower, self.act_strip_ws,
                  self.act_pin_in, self.act_clear):
            toolm.addAction(a)
        toolm.addSeparator()
        for a in (self.act_swap, self.act_pin_out, self.act_copy, self.act_clear_out):
            toolm.addAction(a)
        self.tool_menu = toolm
        viewm = bar.addMenu("Görünüm")
        viewm.addAction(self.dock.toggleViewAction())           # Pano (F9)
        self.act_collapse_tools = QAction("Araç listesini daralt", self)
        self.act_collapse_tools.setCheckable(True)
        self.act_collapse_tools.setShortcut(QKeySequence("F7"))
        self.act_collapse_tools.setToolTip("Araç listesini gizler; reçete sol sütunun tamamını alır")
        self.act_collapse_tools.toggled.connect(self._collapse_tools)
        # Ayırıcı elle sürüklenince işaret gerçek durumu izler (sonraki F7 doğru yöne gider)
        self.left_split.splitterMoved.connect(self._sync_collapse_action)
        viewm.addAction(self.act_collapse_tools)
        viewm.addSeparator()
        self.act_reset_layout = QAction("Yerleşimi sıfırla", self)
        self.act_reset_layout.setToolTip("Pano, araç çubuğu ve bölme oranlarını varsayılana döndürür")
        self.act_reset_layout.triggered.connect(self._reset_layout)
        viewm.addAction(self.act_reset_layout)
        self.view_menu = viewm
        helpm = bar.addMenu("Yardım")
        act_upd = QAction("Güncellemeleri denetle", self)
        act_upd.triggered.connect(lambda: self._check_updates(manual=True))
        act_repo = QAction("GitHub deposu", self)
        act_repo.triggered.connect(lambda: QDesktopServices.openUrl(QUrl(REPO_URL)))
        act_about = QAction("Hakkında", self)
        act_about.triggered.connect(self._about)
        helpm.addAction(act_upd)
        helpm.addAction(act_repo)
        helpm.addSeparator()
        helpm.addAction(act_about)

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
        """Girdi / Parametreler / Çıktı varsayılan yükseklikleri (ilk açılış ve "Yerleşimi
        sıfırla"). Yer varken Parametreler önceki sürümdeki kadar (_PARAM_BOX_H) alır; kısa
        pencerede Girdi ve Çıktı'ya _IO_SLACK kadar pay kalana dek asgarisine iner. Kalan
        yükseklik Girdi : Çıktı = 2 : 3 bölünür."""
        it = sum(self.io_split.sizes())
        if it <= 0:                     # henüz gösterilmemiş pencere: gösterilince uygulanır
            self.io_split.setSizes(list(self._IO_RATIO))
            self._io_defaults_pending = True
            return
        self._io_defaults_pending = False
        mins = [self.io_split.widget(i).minimumSizeHint().height() for i in range(3)]
        p = min(self._PARAM_BOX_H, max(mins[1], it - mins[0] - mins[2] - self._IO_SLACK))
        a, c = self._scaled(it - p, (self._IO_RATIO[0], self._IO_RATIO[2]))
        self.io_split.setSizes([a, p, c])

    def _apply_theme(self):
        """Renkleri tema rollerinden (açık/koyu) yeniden uygular; tema değişince de çağrılır."""
        muted = theme.css("muted")
        self.count_lbl.setStyleSheet(f"color:{muted};")
        self.op_desc.setStyleSheet(f"color:{muted};")
        self.target_lbl.setStyleSheet(f"color:{muted};")
        self.crumb_bar.set_muted(muted)     # kırıntı başı ve ayırıcılar: soluk ama etkin metin
        for lbl in (self.in_stats, self.out_stats):
            lbl.setStyleSheet(f"color:{muted}; font-size:{theme.STATS_PX}px;")
        self.mode_badge.setStyleSheet(
            f"QLabel#modeBadge {{ background:{theme.css('info_bg')}; color:{theme.css('link')};"
            f" font-weight:bold; border-radius:3px; padding:1px 6px; }}")
        if self._update_label is not None and self._update_link is not None:
            self._paint_update_link(*self._update_link)
        self._apply_input_palette()     # kilitli girdinin zemini temaya göre
        self._update_context()          # satır içi notun bağlantı rengi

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
        if not self._restore_bytes(self.io_split.restoreState, st.value("ioSplit")):  # girdi/param/çıktı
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

    # --- reçete ağacı serileştirme (kalıcılık) ---
    def _serialize_recipe(self):
        def ser(node):
            return {"op": node["op"].name,
                    "values": node["values"],
                    "children": [ser(c) for c in node["children"]]}
        return [ser(r) for r in self.recipe]

    def _deserialize_recipe(self, data):
        def des(d, parent):
            if not isinstance(d, dict):     # bozuk kayıt: düğüm değil
                return None
            name = d.get("op", "")
            op = self.registry.get(name) if isinstance(name, str) else None
            if op is None:          # araç artık yoksa bu düğümü (ve dalını) atla
                return None
            # Kayıtlı değerleri güncel parametre varsayılanlarıyla birleştir; türü uymayan
            # (bozuk ya da sürümler arası değişmiş) değer yerine varsayılan kalır. Kayıtta hiç
            # bulunmayan (kayıttan sonra eklenmiş) parametre için aracın bildirdiği eski
            # davranış değeri geçerlidir (_saved_values).
            merged = self._default_values(op)
            merged.update(self._saved_values(op, d.get("values")))
            node = {"op": op, "values": merged, "input": "", "result": None,
                    "error": False, "children": [], "parent": parent}
            children = d.get("children")
            for cd in (children if isinstance(children, list) else []):
                cn = des(cd, node)
                if cn is not None:
                    node["children"].append(cn)
            return node
        roots = []
        for d in (data if isinstance(data, list) else []):
            n = des(d, None)
            if n is not None:
                roots.append(n)
        return roots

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
        path = []
        while isinstance(node, dict):
            parent = node["parent"]
            siblings = parent["children"] if parent else self.recipe
            i = next((k for k, n in enumerate(siblings) if n is node), None)
            if i is None:
                return None
            path.append(i)
            node = parent
        return path[::-1] or None

    def _node_at(self, path):
        """_node_path'in tersi; yol geçersizse None."""
        if not isinstance(path, list) or not path:
            return None
        nodes, node = self.recipe, None
        for i in path:
            if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < len(nodes):
                return None
            node = nodes[i]
            nodes = node["children"]
        return node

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
        st.setValue("ioSplit", self.io_split.saveState())
        st.setValue("leftSplit", self.left_split.saveState())
        st.setValue("live", self.live_chk.isChecked())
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

    def _reset_params(self):
        if not self.current_op:
            return
        self.params.build(self.current_op)
        gkey = self._global_key_value()
        if gkey is not None:
            self.params.set_key(gkey)
        self._say("Parametreler varsayılana döndürüldü")
        self._after_param_edit()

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
        op = self.registry.get("★ Otomatik analiz (Magic)")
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
        """Seçili (yoksa tüm) metni panoya ekler."""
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
        """Kayıtlı değerleri aracın güncel parametre türlerine göre doğrular/dönüştürür ve
        yalnız kullanılabilir olanları döndürür (kalanlar için çağıran varsayılanı kullanır).
        Sayılar form alanının aralığına kırpılır; böylece panelde görünen değer ile düğümde
        saklanan (çalıştırılan) değer baştan aynıdır. Listede olmayan seçenek METNİ korunur:
        eski sürümün seçenek adı olabilir ve araç onu hâlâ kabul edebilir (panel de gösterir)."""
        out = {}
        if not isinstance(values, dict):
            return out
        for prm in op.params():
            if prm.name not in values:
                continue
            v = values[prm.name]
            if prm.ptype == "bool":
                if isinstance(v, bool):
                    out[prm.name] = v
            elif prm.ptype in ("int", "float"):
                if isinstance(v, bool) or not isinstance(v, (int, float, str)):
                    continue
                try:
                    num = int(v) if prm.ptype == "int" else float(v)
                except (ValueError, OverflowError):
                    continue            # 'abc', NaN, sonsuz → varsayılan
                if not math.isfinite(num):
                    continue
                lo, hi = ParamPanel.num_range(prm)
                out[prm.name] = max(lo, min(hi, num))
            elif prm.ptype == "choice":
                if isinstance(v, str) and v:
                    out[prm.name] = v
            elif isinstance(v, str):
                out[prm.name] = v
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                out[prm.name] = str(v)
        return out

    def _saved_values(self, op, saved):
        """Bir kayıttan (reçete düğümü / son araç parametreleri) geri yüklenecek değerler.
        Kayıtta BULUNAN parametreler kayıtlı değerini alır (_compatible_values). Kayıtta hiç
        bulunmayan — yani kayıttan sonra eklenmiş — parametre için aracın isteğe bağlı
        `legacy_defaults` eşlemesindeki eski davranış değeri kullanılır; böylece eski kayıt,
        params() varsayılanı eski davranıştan farklı olsa da (ör. 'strict_pad') eski çıktısını
        verir. Bildirim ortak sınıf niteliğidir: yalnız okunur, yerinde değiştirilmez; değerleri
        kayıtlı değerlerle aynı doğrulamadan geçer. Yeni düğüm / yeni araç seçimi bu yoldan
        geçmez (params() varsayılanı geçerlidir)."""
        saved = saved if isinstance(saved, dict) else {}
        try:
            legacy = {k: v for k, v in getattr(op, "legacy_defaults", {}).items()
                      if k not in saved}
        except Exception:
            legacy = {}                 # bildirim eşleme değil: yok say, kayıt yine yüklensin
        out = self._compatible_values(op, legacy)
        out.update(self._compatible_values(op, saved))
        return out

    def _on_select(self, cur, _prev):
        if cur is None:
            return
        name = cur.data(0, Qt.UserRole)
        if not name:
            return
        # Araç seçimi reçete-düğüm düzenleme modundan çıkar (ekleme hedefi KALIR)
        self._note_hold = None
        self.current_step = None
        self.recipe_tree.blockSignals(True)
        self.recipe_tree.setCurrentItem(None)
        self.recipe_tree.blockSignals(False)
        # girdi kutusunu tek-araç moduna döndür (reçete kaynağı, düzenlenebilir, kilitsiz)
        self._set_input_silent(self.recipe_src)
        self.current_op = self.registry.get(name)
        self.params.build(self.current_op)
        gkey = self._global_key_value()
        if gkey is not None:
            self.params.set_key(gkey)
        # Açılışta son oturumun ya da "Tek araca dön"de adımın parametreleri
        if self._restore_params:
            self.params.set_values(self._saved_values(self.current_op, self._restore_params))
        self._update_spiral_btn()
        self._chain_tab_order()
        self._update_context()
        self._auto_run()

    def _chain_tab_order(self):
        """Tab sırası: girdi → parametre alanları (formdaki sırayla) → çıktı. Parametre
        kutusunun düğmeleri (Spiral görünüm, Varsayılana sıfırla) girdiden hemen önce gelir:
        çıktıdan sonra yukarı dönülmez. Çok satırlı parametre alanı Tab'ı sekme olarak yazmaz,
        sonraki alana geçer (yoksa odak orada takılır)."""
        chain = [self.spiral_btn, self.reset_btn, self.input]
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
        d = {}
        for prm in op.params():
            if prm.ptype == "bool":
                d[prm.name] = bool(prm.default)
            elif prm.ptype in ("int", "float"):
                d[prm.name] = prm.default or 0
            elif prm.ptype == "choice":
                # Form alanıyla aynı kural: varsayılan listede yoksa ilk seçenek
                choices = prm.choices or []
                d[prm.name] = prm.default if prm.default in choices else (choices[0] if choices else "")
            else:
                d[prm.name] = prm.default if prm.default is not None else ""
        return d

    def _new_node(self, op, parent):
        values = self._default_values(op)
        gkey = self._global_key_value()
        if gkey is not None:                    # genel anahtar yeni düğüme de gider
            kname = ParamPanel.key_field(op)
            if kname is not None:
                values[kname] = gkey
        return {"op": op, "values": values, "input": "", "result": None,
                "error": False, "children": [], "parent": parent}

    def _add_to_recipe(self, name, as_child=True, values=None):
        """Araç ekler. as_child=True ve bir ekleme hedefi (recipe_target) varsa ona ÇOCUK (dal)
        olarak, aksi halde yeni KÖK adım olarak. values verilirse yeni adım bu parametre
        değerleriyle başlar (varsayılanların üstüne). Eklenen adım seçilir ve ekleme hedefi
        olur; reçete her eklemeden sonra çalıştırılır."""
        op = self.registry.get(self._resolve_tool_name(name) or "")
        if op is None:
            self._say(f"Araç bulunamadı (ya da birden çok araç eşleşiyor): {name}", "warn")
            return
        parent = self._valid_target() if as_child else None
        node = self._new_node(op, parent)
        if isinstance(values, dict):
            node["values"].update(self._compatible_values(op, values))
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
            self.add_child_btn.setEnabled(False)
            self.add_child_btn.setToolTip("Seçili aracı ekleme hedefinin ÇOCUĞU olarak ekler "
                                          "(dallanma). Önce reçeteden bir adım seçin.")
            tip = "Kök adım olarak ekle"
        else:
            tname = target["op"].name
            self._set_label(self.target_lbl, f"Ekleme hedefi: «{tname}» altı")
            self.target_root_btn.setVisible(True)
            self.add_child_btn.setEnabled(True)
            self.add_child_btn.setToolTip(f"Seçili aracı ekleme hedefinin («{tname}») ÇOCUĞU "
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

    def _node_label(self, node):
        res = node.get("result")
        prev = ""
        if res:
            r = res.replace("\n", "⏎")
            prev = "  → " + (r[:30] + "…" if len(r) > 30 else r)
        return f"{node['op'].name}{prev}"

    def _rebuild_recipe_tree(self, select=None):
        self.recipe_tree.blockSignals(True)
        self.recipe_tree.clear()
        self._item_for = {}
        self._node_by_id = {}
        self._target_item = None        # eski öğeler silindi (kalın hedef yeniden işaretlenir)

        def add(node, parent_item):
            it = QTreeWidgetItem([self._node_label(node)])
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
        self.params.build(node["op"])
        self.params.set_values(node["values"])
        self._update_spiral_btn()
        self._chain_tab_order()
        self._update_context()
        # Ağacı baştan çalıştır: ebeveyn sonuçları taze olsun, çocuk girdisi dolsun.
        self._run_recipe()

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
        self._set_input_silent(src, read_only=parent is not None,
                               source_name=parent["op"].name if parent is not None else None)
        self.output.setPlainText(node.get("result") or "")

    def _set_input_silent(self, text, read_only=False, source_name=None):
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
        self._set_input_locked(read_only, source_name)
        self._in_stats_timer.start()

    def _set_input_locked(self, locked, source_name=None):
        """Girdi kilidi: alt adımda girdi üst adımın çıktısıdır. Kilitliyken salt okunur,
        zemini soluk (palet Base = theme 'readonly_bg'), girdiye yazan eylemler devre dışı ve
        ipuçları nedenini söyler; "Kaynağa git" görünür. Kilit kalkınca hepsi geri döner."""
        locked = bool(locked)
        self._input_locked = locked
        self.input.setReadOnly(locked)
        self._apply_input_palette()
        tip = self._LOCKED_TIP + (f" («{source_name}»)" if source_name else "") + \
            " — değiştirmek için «Kaynağa git»"
        for wr, orig in self._writer_tips:
            wr.setEnabled(not locked)
            wr.setToolTip(tip if locked else orig)
        self.act_goto_src.setVisible(locked)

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
        """"Çıktıyı temizle": yalnız çıktı kutusu."""
        self.output.clear()

    def _on_input_changed(self):
        # Girdi kutusu yalnız KÖK bağlamında reçete kaynağıdır (çocuk düğümde salt-okunur).
        # Reçete her tuşta değil, yazım durunca bir kez çalışır (_recipe_timer).
        if self.current_step is None:
            self.recipe_src = self.input.toPlainText()
            self._maybe_live()
            # Tek-araç modu: reçete yalnız Canlı açıkken tazelenir; çıktı kutusu araca aittir.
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
        """Düğümün ve TÜM alt dalının sonucunu/girdisini siler (bayat değer kalmasın)."""
        node["input"] = ""
        node["result"] = None
        node["error"] = False
        for ch in node["children"]:
            MainWindow._clear_node(ch)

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
        if isinstance(self.current_step, dict):
            self.current_step["values"] = self.params.values()
            self._run_recipe()
        else:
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
        siblings = node["parent"]["children"] if node["parent"] else self.recipe
        # Kimlikle (is) bul: düğüm dict'leri döngüsel; == özdeş kardeşte yanlış düğümü bulur,
        # özdeş dallarda RecursionError atar.
        i = next(k for k, n in enumerate(siblings) if n is node)
        j = i + delta
        if 0 <= j < len(siblings):
            siblings[i], siblings[j] = siblings[j], siblings[i]
            self._rebuild_recipe_tree(select=node)   # seçim → _load_node → _run_recipe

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
            menu.addAction("↑ Yukarı taşı", lambda: self._move_node(-1))
            menu.addAction("↓ Aşağı taşı", lambda: self._move_node(1))
            menu.addAction("✕ Sil (dalıyla)", self._confirm_step_remove)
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
            self._update_spiral_btn()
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
            self.output.clear()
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
        değilse ve odak düzenlenebilir bir metin alanında DEĞİLSE adım modundan çıkar."""
        fw = QApplication.focusWidget()
        if fw is self.search:
            if self.search.text():
                self.search.clear()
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
        try:
            self.tree.blockSignals(True)
            self.tree.setCurrentItem(None)      # aynı araç öğesi seçiliyse de yeniden seçilsin
            self.tree.blockSignals(False)
            self._select_tool_by_name(name)     # → _on_select (parametreler: _restore_params)
        finally:
            self._restore_params = None
        if self.current_step is None and self.current_op is node["op"]:
            # Not, adımı kendi çıktısına yeniden uygulamayı hemen önermesin (_update_context)
            self._note_hold = (node["op"], self._valid_target())
            self._update_context()
            self._say(f"Tek araç: {name} (adımın parametreleriyle) — reçete değişmedi")

    def _on_context_link(self, href):
        """Bağlam şeridindeki satır içi notun bağlantısı."""
        if href == "add-child" and self.current_op is not None \
                and not isinstance(self.current_step, dict) and self._valid_target() is not None:
            self._add_to_recipe(self.current_op.name, as_child=True, values=self.params.values())

    # ---------------------------------------------------------- bağlam şeridi
    def _chain(self, node):
        """Kökten bu adıma kadar adımlar."""
        chain = []
        while isinstance(node, dict):
            chain.append(node)
            node = node["parent"]
        return chain[::-1]

    def _all_nodes(self):
        """Tüm adımlar, derinlik-öncelikli (önce ebeveyn) sırayla."""
        out, stack = [], list(reversed(self.recipe))
        while stack:
            n = stack.pop()
            out.append(n)
            stack.extend(reversed(n["children"]))
        return out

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
            out_title = f"Çıktı — adım: {node['op'].name}"
            order = self._all_nodes()
            k = next((i for i, n in enumerate(order) if n is node), 0) + 1
            status = f"Reçete adımı {k}/{len(order)}"
            self._fill_crumbs(chain)
        elif op is not None:
            badge, title = "TEK ARAÇ", op.name
            in_title, out_title, status = "Girdi", f"Çıktı — {op.name}", "Tek araç"
        else:
            badge = "ARAÇ SEÇİLMEDİ"
            title = "Soldan bir araç ya da reçeteden bir adım seçin"
            in_title, out_title, status = "Girdi", "Çıktı", "Araç seçilmedi"
        self.mode_badge.setText(badge)
        self._set_label(self.op_title, title)
        self.op_title.setVisible(node is None)
        self.crumb_bar.setVisible(node is not None)
        self.back_btn.setVisible(node is not None)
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
            self.back_btn.sizeHint().height(), self.mode_badge.sizeHint().height()))
        self.in_box.setTitle(in_title)
        self.out_box.setTitle(out_title)
        self.mode_status.setText(status)
        self._update_target_ui(target)

    def _output_is_recipe(self):
        """Çıktı kutusu reçeteye mi ait? (düğüm seçili ya da hiçbir araç seçili değil)"""
        return isinstance(self.current_step, dict) or self.current_op is None

    @staticmethod
    def _count_nodes(nodes):
        """Düğümlerin ve tüm alt dallarının toplam sayısı."""
        return sum(1 + MainWindow._count_nodes(n["children"]) for n in nodes)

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
        parent = node["parent"]
        siblings = parent["children"] if parent else self.recipe
        siblings[:] = [n for n in siblings if n is not node]    # kimlikle (is), == ile değil
        self._exit_node_mode()
        self._rebuild_recipe_tree()
        if self.recipe:
            self._run_recipe()
        else:
            self.output.clear()
            self._say("Reçete boşaldı")

    def _recipe_clear(self):
        # Çıktı yalnız reçeteye aitse silinir; tek-araç modunda seçili aracın sonucudur.
        had_recipe_output = bool(self.recipe) and self._output_is_recipe()
        self.recipe = []
        self._exit_node_mode()
        self._rebuild_recipe_tree()
        if had_recipe_output:
            self.output.clear()
        self._say("Reçete boşaltıldı")

    def _run_recipe(self, *_, update_output=True, rich_node=None):
        """Tüm ağacı baştan çalıştırır. Çıktı kutusuna yalnız başlığında adı yazan yazar:
        adım modunda seçili adımın sonucu, hiçbir araç seçili değilken ilk-çocuk zincirinin
        yaprağı; tek-araç modunda reçete YALNIZ ağaç etiketlerini günceller (çıktı araca
        aittir). update_output=False (yalnız anahtar sözcükle): ayrıca durum çubuğu da seçili
        araca ait kalır (yazım sırasında reçete iletisi yazılmaz). rich_node verilirse o
        düğümün zengin (rich) sonucu aynı hesaptan üretilip döndürülür (üretilemediyse None)."""
        self._recipe_timer.stop()       # bekleyen gecikmeli çalıştırma artık gereksiz
        if not self.recipe:
            if update_output:
                self._say("Reçete boş — üstten araç seçip '+ Kök' ile ekleyin", "warn")
            return None
        rich_state = [None]

        def run_node(node, src):
            node["input"] = src
            try:
                op = node["op"]
                fmt = getattr(op, "_format", None) if node is rich_node else None
                if callable(fmt) and callable(getattr(op, "rich", None)):
                    # Ağır analiz bir kez yapılır: düz metin, zengin sonuçtan biçimlenir
                    # (bu araçlarda run() = _format(rich()) — ör. Otomatik analiz)
                    st = op.rich(src, node["values"])
                    node["result"] = fmt(st)
                    rich_state[0] = st
                else:
                    node["result"] = op.run(src, node["values"])
                node["error"] = False
            except Exception as e:
                node["result"] = f"[HATA] {type(e).__name__}: {e}"
                node["error"] = True
            for ch in node["children"]:
                if node["error"]:
                    self._clear_node(ch)    # hatalı düğümün tüm alt dalı: bayat sonuç kalmasın
                else:
                    run_node(ch, node["result"])

        for root in self.recipe:
            run_node(root, self.recipe_src)
        self._update_tree_labels()
        if isinstance(self.current_step, dict):
            self._sync_node_view()
        elif not update_output:
            return rich_state[0]
        elif self.current_op is None:
            # Araç seçili değil: çıktı reçeteye aittir — ilk-çocuk zincirinin yaprağı; zincirde
            # hata varsa hata metni gösterilir
            n = self.recipe[0]
            while n["children"] and not n.get("error"):
                n = n["children"][0]
            self.output.setPlainText(n.get("result") or "")
        # Reçete eylemleri (Yenile, ekle, taşı…), adım modu ve araç seçili değilken yazım buraya
        # gelir; yazım sırasında tek-araç iletisi ezilmez (yukarıdaki return).
        msg, failed = self._recipe_summary()
        self._say(msg, "err" if failed else "info")
        return rich_state[0]

    def _recipe_summary(self):
        """Durum iletisi 'Reçete: N adım' (hata varsa '· M hatalı (ilk: araç)') ve hatalı
        düğüm sayısı. Düğümler ağaç sırasıyla (önce ebeveyn) gezilir."""
        total, errors = 0, []
        stack = list(reversed(self.recipe))
        while stack:
            n = stack.pop()
            total += 1
            if n.get("error"):
                errors.append(n)
            stack.extend(reversed(n["children"]))
        msg = f"Reçete: {total} adım"
        if errors:
            msg += f" · {len(errors)} hatalı (ilk: {errors[0]['op'].name})"
        return msg, len(errors)

    def _global_key_value(self):
        """Alanlara yazılacak genel anahtar; kutu işaretsizse ya da metin BOŞSA None.
        Boş metin hiçbir alana yazılmaz: yoksa kutuyu (anahtar yazmadan) işaretlemek tüm
        araç/düğüm anahtarlarını geri alınamaz biçimde '' ile ezerdi."""
        if not self.use_global_key.isChecked():
            return None
        return self.global_key.text() or None

    def _apply_global_key(self):
        """Genel anahtar kutusu/metni değişince: kutu işaretliyse (ve anahtar boş değilse)
        anahtarı açık araca ve anahtar/parola alanı olan TÜM reçete düğümlerine yazar;
        işaretsizse ya da metin boşsa hiçbir alana dokunmaz (ve hiçbir şeyi yeniden
        çalıştırmaz)."""
        key = self._global_key_value()
        if key is None:
            return
        changed = []                    # anahtarı değişen düğümler

        def walk(nodes):
            for n in nodes:
                kname = ParamPanel.key_field(n["op"])
                if kname is not None and n["values"].get(kname) != key:
                    n["values"][kname] = key
                    changed.append(n)
                walk(n["children"])

        walk(self.recipe)
        before = self.params.values()
        if self.params.has_key():
            self.params.set_key(key)
        panel_changed = self.params.values() != before
        if isinstance(self.current_step, dict):
            if changed or panel_changed:
                self._after_param_edit()
        else:
            if panel_changed:
                self._auto_run()
            if changed:
                self._run_recipe(update_output=self._output_is_recipe())

    def _maybe_live(self):
        # Girdi metni değişimi: yalnız Canlı modda yeniden çalış (araç seçili değilken girdi
        # reçeteyi besliyorsa "önce bir araç seçin" uyarısı gereksizdir)
        if self.live_chk.isChecked() and not (self.current_op is None and self.recipe):
            self.run_op()

    def _auto_run(self):
        # Araç seçimi / parametre değişimi: girdi varsa her zaman yeniden çalış
        if not self.current_op:
            return
        if self.input.toPlainText():
            self.run_op()
        elif not self._restoring:
            # Girdi boş: önceki aracın/parametrenin sonucu yeni başlık altında kalmasın
            self.output.clear()
            self._say("Girdi boş")

    def run_op(self):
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
                        st = rich(node["input"], node["values"])
                    self.output.set_magic(st)
                except Exception:
                    pass
            return
        # Genel anahtar alanlara set_key ile yazılır; hesap HER ZAMAN ekrandaki değerle yapılır.
        vals = self.params.values()
        try:
            if hasattr(self.current_op, "rich"):
                st = self.current_op.rich(self.input.toPlainText(), vals)
                self.output.set_magic(st)
                n = len(st.get("ranked", [])) + len(st.get("brute", []))
                self._say(f"✔ {self.current_op.name} · {n} aday")
            else:
                result = self.current_op.run(self.input.toPlainText(), vals)
                self.output.setPlainText(result)
                self._say(f"✔ {self.current_op.name} · {len(result)} karakter")
        except Exception as e:
            self.output.setPlainText(self._friendly_error(e))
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

    @staticmethod
    def _friendly_error(e: Exception) -> str:
        msg = str(e) or type(e).__name__
        low = msg.lower()
        hint = next((h for pat, h in MainWindow._ERROR_HINTS if re.search(pat, low)), "")
        out = f"⚠ Hata: {msg}"
        if hint:
            out += f"\n\n💡 İpucu: {hint}"
        return out

    def _update_spiral_btn(self):
        is_spiral = bool(self.current_op and self.current_op.name == "Spiral kodlama")
        self.spiral_btn.setVisible(is_spiral)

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

    def _swap(self):
        self._set_source_text(self.output.toPlainText())

    def _copy(self):
        QApplication.clipboard().setText(self.output.toPlainText())
        self._say("Çıktı panoya kopyalandı")
