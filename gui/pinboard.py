"""Sağ taraftaki kalıcı 'Pano': sürükle-bırak ile metin biriktir, not al.

- Girdi/çıktıdan seçilen metni panoya sürükleyip bırakabilir (ya da
  'Panoya' butonuyla ekleyebilirsiniz). Aynı metin ikinci kez eklenmez; var olan kart vurgulanır.
- Her maddenin yanına not yazılır; "anahtar adayı" işaretli maddeler Tam Brute-Force'ta anahtar
  olarak denenir (``key_texts``).
- Maddeler ve notlar diske (JSON) kaydedilir; uygulama kapanıp açılınca durur.
"""
from __future__ import annotations

import json
import math
import os
import re
import time
from functools import partial
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QTimer, QRect, QRectF, QSize, QPoint, QEvent
from PySide6.QtGui import (QFont, QFontMetricsF, QTextLayout, QTextOption, QResizeEvent, QPainter,
                           QPen, QShortcut, QKeySequence)
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPlainTextEdit, QPushButton, QLabel,
    QScrollArea, QFrame, QMessageBox, QApplication, QToolButton, QCheckBox, QMenu, QLayout,
)

from core.appdirs import pinboard_path
from . import theme

STORE = pinboard_path()   # CRYPTO_TOOLBOX_HOME ayarlıysa o klasörde

#: Vurgunun (yinelenen ekleme, geri alma) süresi
HIGHLIGHT_MS = 1000

# Yazdırılabilir ASCII (32–126) ile satır sonu/sekme dışındaki karakterler. Otomatik analizin
# anahtar havuzu ölçütüyle (analysis._printable_ratio / is_keyish) aynı tanım.


def default_key_flag(text: str) -> bool:
    """Yeni maddenin "anahtar adayı" işaretinin varsayılanı: 2–512 karakter ve en az %90'ı
    yazdırılabilir. Sınır geniştir: 91 karakterlik çalışan anahtarlar da aday sayılır.
    Yazdırılabilir = Unicode yazdırılabilir karakter ya da satır sonu/sekme: kullanıcının
    panoya koyduğu Türkçe harfli madde ("çalışkan") sessizce Tam Brute-Force'tan düşmesin."""
    if not 2 <= len(text) <= 512:
        return False
    ok = sum(1 for ch in text if ch.isprintable() or ch in "\r\n\t")
    return ok / len(text) >= 0.9


def _visual_lines(text: str, font: QFont, width: float, cap: int) -> int:
    """`text`in `width` piksel genişlikte kaç görsel satır tuttuğu (en az 1, en çok `cap`).

    Sözcük sınırında, sığmazsa herhangi bir yerde kaydırılır (kutuların kaydırma kipiyle aynı).
    Çok uzun metinde yalnız `cap` satırı dolduracak kadar baş kısım dizilir."""
    width = max(1.0, width)
    char_w = max(1.0, QFontMetricsF(font).horizontalAdvance("i"))
    per_line = int(width / char_w) + 2          # bir satıra sığabilecek en çok karakter
    opt = QTextOption()
    opt.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    n = 0
    for para in text.split("\n"):
        para = para[:per_line * (cap - n) + 1]
        lay = QTextLayout(para, font)
        lay.setTextOption(opt)
        lay.beginLayout()
        while True:
            line = lay.createLine()
            if not line.isValid():
                break
            line.setLineWidth(width)
            n += 1
            if n >= cap:
                break
        lay.endLayout()
        if n >= cap:
            return cap
    return max(1, n)


class _FitHeightMixin:
    """Kutunun yüksekliği içeriği kadar: en az `_min_lines`, en çok `_max_lines` görsel satır.

    Daha uzun içerik kutu içinde dikey kaydırılır (metin kırpılmaz). Genişlik ya da metin
    değişince yeniden ölçülür."""

    _min_lines = 1
    _max_lines = 3

    def _setup_fit(self):
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.textChanged.connect(self._refit)
        self._refit()

    def visual_lines(self) -> int:
        """Gösterilen satır sayısı (`_min_lines`–`_max_lines`)."""
        return self._fit_lines

    def _refit(self):
        margin = self.document().documentMargin()
        # 2 px pay: hesap kutunun kendi dizgisinden erken kaydırsın (fazladan satır zararsız,
        # eksik satır kaydırma çubuğu getirir)
        width = self.width() - 2 * self.frameWidth() - 2 * margin - 2
        n = _visual_lines(self.toPlainText(), self.font(), width, self._max_lines + 1)
        n = max(self._min_lines, min(self._max_lines, n))
        # Kutu satırları tam piksele yuvarlanmış yükseklikle dizer; altta kenar boşluğu + 1 px
        # olmazsa son satır "tam görünmüyor" sayılır ve kaydırma çubuğu çıkar (ölçülmüş).
        line_h = math.ceil(QFontMetricsF(self.font()).height())
        h = int(n * line_h + 2 * margin + 2 * self.frameWidth() + 2)
        self._fit_lines = n
        if self.minimumHeight() != h or self.maximumHeight() != h:
            self.setFixedHeight(h)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if e.oldSize().width() != e.size().width():
            self._refit()
            QTimer.singleShot(0, self, self._sync_wrap)

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self, self._sync_wrap)

    def changeEvent(self, e):
        super().changeEvent(e)
        # Yazı tipi (ya da üst öğeden gelen yazı tipi) değişince satır yüksekliği ve satır sayısı
        # değişir: yeniden ölçülmezse son satırlar kaydırma çubuğu olmadan görünmez kalır.
        if e.type() == QEvent.FontChange and hasattr(self, "_fit_lines"):
            self._refit()
            QTimer.singleShot(0, self, self._sync_wrap)

    def viewportEvent(self, e):
        if e.type() == QEvent.Resize and e.oldSize().width() != e.size().width():
            QTimer.singleShot(0, self, self._sync_wrap)
        return super().viewportEvent(e)

    def _sync_wrap(self):
        """Satırları metin alanının GÜNCEL genişliğinde dizdirir.

        Kart gizliyken (yeni eklenen kart, Pano'nun kaydırma çubuğu belirdiğinde) kutu daralıp
        kendi dikey çubuğu da görünüp kaybolursa QPlainTextEdit satırları eski genişlikte
        bırakabiliyor (ölçülmüş: satır sonu çerçevenin altında kalıp görünmüyor)."""
        lay = self.document().firstBlock().layout()
        if lay is None or lay.lineCount() == 0:
            return
        want = self.viewport().width() - 2 * self.document().documentMargin()
        if abs(lay.lineAt(0).width() - want) > 0.5:
            QPlainTextEdit.resizeEvent(self, QResizeEvent(self.size(), QSize(-1, -1)))


class _NoteEdit(_FitHeightMixin, QPlainTextEdit):
    """Madde notu: başka bir kutudan sürüklenip bırakılan metin nota KOPYALANIR.

    Düzenlenebilir kutudan sürüklemede önerilen eylem "taşı"dır; olduğu gibi kabul edilirse
    Qt seçili metni kaynak kutudan (ör. Girdi) siler. Notun kendi içindeki sürükleme taşıma kalır.

    Tab nota sekme yazmaz, odağı sonraki alana geçirir (klavye zinciri notta takılmasın).
    Çerçevesizdir; 1 satır yükseklikte başlar, içerikle en çok 3 satıra büyür (çok satırlı
    notlar korunur). Sağ tık menüsünde kartın eylemleri de durur (kartın düğmeleri Tab zincirinde
    değil; klavyeyle bu menüden ulaşılır: Menü tuşu / Shift+F10).
    """

    _min_lines = 1
    _max_lines = 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTabChangesFocus(True)
        self.setFrameShape(QFrame.NoFrame)
        self._setup_fit()

    def _copy_if_foreign(self, e):
        if e.isAccepted() and e.source() not in (self, self.viewport()):
            e.setDropAction(Qt.CopyAction)
            e.accept()

    def dragEnterEvent(self, e):
        super().dragEnterEvent(e)
        self._copy_if_foreign(e)

    def dragMoveEvent(self, e):
        super().dragMoveEvent(e)
        self._copy_if_foreign(e)

    def dropEvent(self, e):
        super().dropEvent(e)
        self._copy_if_foreign(e)

    def context_menu(self) -> QMenu:
        """Düzenleme eylemleri + (kart bağlıysa) kartın eylemleri. Gösterilmez, yalnız kurulur."""
        menu = self.createStandardContextMenu()
        card = self.parent()
        if isinstance(card, PinnedItem):
            # Kartın eylemleri ayrı, başlıklı bölümde: notun düzenleme eylemleriyle karışmasın
            menu.addSection("Kart")
            card.menu_requested.emit(menu)
        return menu

    def contextMenuEvent(self, e):
        menu = self.context_menu()
        menu.setAttribute(Qt.WA_DeleteOnClose, True)
        menu.popup(e.globalPos())


class _Snippet(_FitHeightMixin, QPlainTextEdit):
    """Maddenin metni (salt okunur): içerik kadar 1–4 satır; uzunu kart içinde dikey kaydırılır."""

    _min_lines = 1
    _max_lines = 4

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self.setPlainText(text)
        self.setReadOnly(True)
        # Fareyle seçilip kopyalanabilir; Tab zincirinde durak değildir (kartın tek durağı not)
        self.setFocusPolicy(Qt.ClickFocus)
        self._setup_fit()


class _WrapRow(QLayout):
    """Düğme satırı: öğeler soldan dizilir, sığmayan alt satıra iner; SON öğe bulunduğu satırın
    sağına yaslanır. Böylece dar Pano'da hiçbir düğme görünür alanın dışına taşmaz."""

    def __init__(self, parent=None, spacing: int = 4):
        super().__init__(parent)
        self._items = []
        self._gap = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._arrange(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._arrange(rect, apply=True)

    def sizeHint(self):
        vis = [it for it in self._items if not it.isEmpty()]
        if not vis:
            return QSize(0, 0)
        w = sum(it.sizeHint().width() for it in vis) + self._gap * (len(vis) - 1)
        return QSize(w, max(it.sizeHint().height() for it in vis))

    def minimumSize(self):
        vis = [it for it in self._items if not it.isEmpty()]
        if not vis:
            return QSize(0, 0)
        return QSize(max(it.sizeHint().width() for it in vis), max(it.sizeHint().height() for it in vis))

    def _arrange(self, rect: QRect, apply: bool) -> int:
        vis = [it for it in self._items if not it.isEmpty()]
        rows, row, used = [], [], 0
        for it in vis:
            w = it.sizeHint().width()
            need = w if not row else used + self._gap + w
            if row and need > rect.width():
                rows.append(row)
                row, used = [], 0
                need = w
            row.append(it)
            used = need
        if row:
            rows.append(row)
        y = rect.y()
        for r in rows:
            h = max(it.sizeHint().height() for it in r)
            if apply:
                x = rect.x()
                for it in r:
                    sz = it.sizeHint()
                    if it is vis[-1]:
                        x = max(x, rect.x() + rect.width() - sz.width())
                    it.setGeometry(QRect(QPoint(x, y + (h - sz.height()) // 2), sz))
                    x += sz.width() + self._gap
            y += h + self._gap
        return max(0, y - rect.y() - self._gap)


class PinnedItem(QFrame):
    removed = Signal(object)
    edited = Signal()
    to_input = Signal(str)
    to_global_key = Signal(str)
    #: (bool) — "anahtar adayı" işareti değişti
    key_toggled = Signal(bool)
    #: (QMenu) — kartın menüsü kuruluyor; panel kendi eylemlerini ekler ("•••" ve not sağ tık menüsü)
    menu_requested = Signal(object)
    #: (PinnedItem) — "•••" (Diğer) düğmesine basıldı
    more_requested = Signal(object)

    def __init__(self, text: str, note: str = "", parent=None, key: bool = True):
        super().__init__(parent)
        self.setFrameShape(QFrame.StyledPanel)
        self.text = text
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)

        v = QVBoxLayout(self)
        v.setContentsMargins(5, 4, 5, 4)
        v.setSpacing(3)

        # Üst satır: metinli eylemler solda, simgeli olanlar sağda (dar panoda alt satıra iner)
        row = _WrapRow(spacing=2)
        self.send_btn = self._button("Girdiye", "Bu metni girdi kutusuna yazar")
        self.key_btn = self._button("Anahtar yap", "Bu metni genel anahtar yapar")
        self.copy_btn = self._button("⧉", "Metni sistem panosuna kopyala")
        self.del_btn = self._button("✕", "Bu maddeyi sil")
        # "Diğer" menüsü. İnce "⋯" glifi windows11 biçeminde birkaç soluk noktaya iniyor (ölçülmüş):
        # dolu noktalar biraz küçük puntoyla ⧉ ve ✕ kadar belirgin görünür
        self.more_btn = self._button("•••", "Diğer: alana gönder, yukarı / aşağı taşı")
        mf = QFont(self.more_btn.font())
        mf.setPointSizeF(mf.pointSizeF() * 0.8)
        self.more_btn.setFont(mf)
        self.send_btn.clicked.connect(lambda: self.to_input.emit(self.text))
        self.key_btn.clicked.connect(lambda: self.to_global_key.emit(self.text))
        self.copy_btn.clicked.connect(self._copy)
        self.del_btn.clicked.connect(lambda: self.removed.emit(self))
        self.more_btn.clicked.connect(lambda: self.more_requested.emit(self))
        icons = QWidget()
        h = QHBoxLayout(icons)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(2)
        for b in (self.copy_btn, self.del_btn, self.more_btn):
            h.addWidget(b)
        # "anahtar adayı" işareti düğmelerle aynı satırda: dar panoda simgelerle birlikte alt
        # satıra iner, geniş panoda hepsi tek satırdır
        self.key_chk = QCheckBox("anahtar adayı")
        self.key_chk.setToolTip("İşaretli maddeler Tam Brute-Force'ta anahtar adayı olarak denenir")
        self.key_chk.setFocusPolicy(Qt.NoFocus)
        self.key_chk.setChecked(bool(key))
        self.key_chk.toggled.connect(self.key_toggled)
        row.addWidget(self.send_btn)
        row.addWidget(self.key_btn)
        row.addWidget(self.key_chk)
        row.addWidget(icons)
        v.addLayout(row)

        self.snippet = _Snippet(text)
        self.snippet.setFont(mono)
        self.snippet._refit()
        self.snippet.setToolTip(text)
        v.addWidget(self.snippet)

        self.note = _NoteEdit()
        self.note.setPlainText(note)
        self.note.setPlaceholderText("Not ekle…")
        self.note.textChanged.connect(self.edited)
        v.addWidget(self.note)          # üst öğesi kart: sağ tık menüsü kartı buradan bulur

        self._hl_timer = QTimer(self)
        self._hl_timer.setSingleShot(True)
        self._hl_timer.timeout.connect(self._unhighlight)
        self._hl_on = False

    @staticmethod
    def _button(text: str, tip: str) -> QToolButton:
        b = QToolButton()
        b.setText(text)
        b.setToolTip(tip)
        b.setAutoRaise(True)
        b.setToolButtonStyle(Qt.ToolButtonTextOnly)
        # Kartın tek Tab durağı nottur; düğmelere fareyle ya da notun sağ tık menüsünden ulaşılır
        b.setFocusPolicy(Qt.NoFocus)
        return b

    def _copy(self):
        QApplication.clipboard().setText(self.text)

    @property
    def key(self) -> bool:
        """'anahtar adayı' işaretli mi."""
        return self.key_chk.isChecked()

    def set_key(self, on: bool):
        self.key_chk.setChecked(bool(on))

    def data(self) -> dict:
        return {"text": self.text, "note": self.note.toPlainText(), "key": self.key}

    # ------------------------------------------------------------------ vurgu
    def highlight(self, ms: int = HIGHLIGHT_MS):
        """Kartı kısa süre (varsayılan ~1 sn) tema 'info_bg' zemini ve 'link' kenarlığıyla vurgular.

        Zemin kartın kendi `paintEvent`inde boyanır: palet / autoFillBackground windows11 biçeminde
        görünmez (biçem çerçevenin zeminini kendisi boyar; ölçülmüş)."""
        self._hl_on = True
        self._hl_timer.start(ms)
        self.update()

    def is_highlighted(self) -> bool:
        return self._hl_on and self._hl_timer.isActive()

    def _unhighlight(self):
        self._hl_on = False
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self._hl_on:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(theme.color("link"), 1.5))
        p.setBrush(theme.color("info_bg"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75), 4, 4)
        p.end()


class PinboardPanel(QWidget):
    send_to_input = Signal(str)
    send_to_global_key = Signal(str)
    #: (ileti) — pano dosyası okunamadı / kaydedilemedi
    storage_problem = Signal(str)
    #: (alan adı, metin) — "••• › Alana gönder…" menüsünden seçilen parametre alanına
    send_to_field = Signal(str, str)
    #: ({"text", "note", "key", "index"}) — madde silindi; `restore_item` ile geri konur
    item_removed = Signal(dict)
    #: (toplam madde, anahtar adayı) — ekleme / silme / işaret değişiminde
    counts_changed = Signal(int, int)
    #: İşaretli anahtar adaylarının listesi (metin, etiket, SIRA) değişti — 300 ms gecikmeyle,
    #: yalnız gerçekten değiştiyse (işaretsiz kartın düzenlenmesi tetiklemez)
    keys_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.items: list[PinnedItem] = []
        self._load_warn = ""
        self._save_warn = ""
        self._field_provider = None
        self._last_counts = (0, 0)
        # Not yazarken her tuşta tüm dosyayı yeniden yazma: yazma durunca bir kez kaydet
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(500)
        self._save_timer.timeout.connect(self.save)
        # Anahtar adayları değişimi: düzenleme/taşıma/işaret sonrası bir kez denetlenir
        self._keys_digest = ()
        self._keys_timer = QTimer(self)
        self._keys_timer.setSingleShot(True)
        self._keys_timer.setInterval(300)
        self._keys_timer.timeout.connect(self._check_keys)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.flush)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(4)

        # Yalnız pano boşken görünür
        self.hint = QLabel("Seçili metni buraya sürükleyin, kopyaladığınız metni Ctrl+V ile "
                           "yapıştırın\nya da Girdi/Çıktı şeritlerindeki «Pano'ya» düğmesini kullanın.")
        self.hint.setWordWrap(True)
        outer.addWidget(self.hint)

        self.warn = QLabel()     # yalnız kayıt/yükleme sorununda görünür
        self.warn.setWordWrap(True)
        self.warn.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.warn.hide()
        outer.addWidget(self.warn)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setAcceptDrops(True)
        # Kartlar genişliğe uyar (düğmeler alt satıra iner): yatay kaydırma hiç gerekmez
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # Görünmeyen Tab durağı olmasın: odak maddelerin not alanlarına gider, QScrollArea odaklanan
        # çocuğu kendisi görünür kaydırır; tekerlek kaydırması odak istemez.
        self.scroll.setFocusPolicy(Qt.NoFocus)
        self.container = QWidget()
        self.container.setAcceptDrops(True)
        # Boş alana tıklayınca odak panoya gelir (Ctrl+V ile yapıştırma çalışsın)
        self.container.setFocusPolicy(Qt.ClickFocus)
        self.vbox = QVBoxLayout(self.container)
        self.vbox.setContentsMargins(2, 2, 2, 2)
        self.vbox.setSpacing(6)
        # Boşluk tüm fazlayı alır (esneme payı 1): az kartlı panoda kartlar içerik boyunda kalır
        self.vbox.addStretch(1)
        self.scroll.setWidget(self.container)
        outer.addWidget(self.scroll, 1)

        # Sistem arabelleğinden yapıştırma (v1.36.4): düğme + Ctrl+V. Kısayol yalnız panoda
        # (çocukları dahil) odak varken çalışır; düzenlenebilir not kutusunda Ctrl+V kutunun
        # kendi yapıştırmasıdır (Qt'de metin kutusu kısayolu önce alır).
        brow = QHBoxLayout()
        brow.setContentsMargins(0, 0, 0, 0)
        self.paste_btn = QPushButton("Yapıştır")
        self.paste_btn.setToolTip("Kopyaladığınız (arabellekteki) metni yeni madde olarak ekler "
                                  "(Ctrl+V; pano odaktayken)")
        self.paste_btn.clicked.connect(self.paste_clipboard)
        brow.addWidget(self.paste_btn)
        self.clear_btn = QPushButton("Panoyu boşalt…")
        self.clear_btn.setToolTip("Tüm maddeleri ve notları siler (önce sorar; pano dosyası yedeklenir)")
        self.clear_btn.clicked.connect(self._confirm_clear)
        brow.addWidget(self.clear_btn, 1)
        outer.addLayout(brow)
        self.setFocusPolicy(Qt.ClickFocus)
        self._paste_sc = QShortcut(QKeySequence.Paste, self)
        self._paste_sc.setContext(Qt.WidgetWithChildrenShortcut)
        self._paste_sc.activated.connect(self.paste_clipboard)

        self._apply_colors()
        theme.notifier().changed.connect(self._apply_colors)
        self.load()
        self._refresh_counts()

    def _apply_colors(self):
        """Yönerge soluk ('muted'), uyarı hata ('err') renginde; tema değişince yeniden uygulanır."""
        self.hint.setStyleSheet(f"color:{theme.css('muted')};")
        self.warn.setStyleSheet(f"color:{theme.css('err')};")

    # ----------------------------------------------------------- sürükle-bırak
    # Her zaman KOPYALA: düzenlenebilir kutudan sürüklemede önerilen eylem "taşı"dır;
    # kabul edilirse Qt seçili metni kaynak kutudan siler.
    def dragEnterEvent(self, e):
        if e.mimeData().hasText():
            e.setDropAction(Qt.CopyAction)
            e.accept()

    def dragMoveEvent(self, e):
        if e.mimeData().hasText():
            e.setDropAction(Qt.CopyAction)
            e.accept()

    def dropEvent(self, e):
        txt = e.mimeData().text()
        if txt and txt.strip():
            self.add_item(txt.replace("\u2029", "\n"))   # Qt'nin paragraf ayırıcısı → satır sonu
            e.setDropAction(Qt.CopyAction)
            e.accept()

    def paste_clipboard(self):
        """Sistem arabelleğindeki metni yeni madde olarak ekler (boşsa bir şey yapmaz).
        Aynı metin zaten varsa o kart vurgulanır (add_item kuralı). Eklenen/var olan kartı döndürür."""
        txt = QApplication.clipboard().text()
        if not txt or not txt.strip():
            return None
        return self.add_item(txt.replace("\u2029", "\n"), note="Arabellek")

    # -------------------------------------------------------------- madde yönetimi
    def find_item(self, text: str):
        """Metni aynı olan ilk kart (yoksa None)."""
        return next((it for it in self.items if it.text == text), None)

    def add_item(self, text: str, note: str = "", save: bool = True, key=None):
        """Madde ekler ve kartını döndürür. Aynı metin zaten varsa yeni kart eklenmez: var olan
        kart görünür kaydırılıp ~1 sn vurgulanır ve o döndürülür. `key=None` → `default_key_flag`.
        Boş metin → None."""
        text = text.rstrip("\n")
        if not text:
            return None
        same = self.find_item(text)
        if same is not None:
            self.scroll.ensureWidgetVisible(same)
            same.highlight()
            return same
        item = self._insert(text, note, default_key_flag(text) if key is None else bool(key))
        if save:
            self.save()
        return item

    def _insert(self, text: str, note: str, key: bool, index=None) -> PinnedItem:
        item = PinnedItem(text, note, key=key)
        item.removed.connect(self._remove)
        item.edited.connect(self._save_timer.start)
        item.edited.connect(self._keys_timer.start)
        item.to_input.connect(self.send_to_input)
        item.to_global_key.connect(self.send_to_global_key)
        item.key_toggled.connect(self._on_key_toggled)
        item.more_requested.connect(self._show_more)
        item.menu_requested.connect(partial(self._fill_card_menu, item))
        if index is None or not 0 <= index <= len(self.items):
            index = len(self.items)
        self.items.insert(index, item)
        # stretch en sonda kalır
        self.vbox.insertWidget(index, item)
        self._refresh_counts()
        return item

    def _remove(self, item: PinnedItem):
        if item in self.items:
            d = item.data()
            d["index"] = self.items.index(item)
            self.items.remove(item)
            item.setParent(None)
            item.deleteLater()
            self.save()
            self._refresh_counts()
            self.item_removed.emit(d)

    def remove_item(self, item: PinnedItem):
        """Kartı siler (✕ ile aynı): `item_removed` yayılır."""
        self._remove(item)

    def restore_item(self, d: dict):
        """`item_removed` ile yayılan maddeyi aynı konuma, aynı not ve işaretle geri koyar.
        (Geri almadır: aynı metin bu arada yeniden eklenmiş olsa da yeniden konur.)"""
        text = d.get("text") if isinstance(d, dict) else None
        if not isinstance(text, str) or not text:
            return None
        note = d.get("note", "")
        key = d.get("key", True)
        index = d.get("index")
        item = self._insert(text, note if isinstance(note, str) else "",
                            key if isinstance(key, bool) else True,
                            index if isinstance(index, int) else None)
        self.save()
        self.scroll.ensureWidgetVisible(item)
        item.highlight()
        return item

    def move_item(self, item: PinnedItem, delta: int) -> bool:
        """Kartı `delta` sıra kaydırır (uçta durur); sıra kayda yansır. Yer değiştiyse True."""
        if item not in self.items:
            return False
        old = self.items.index(item)
        new = max(0, min(len(self.items) - 1, old + delta))
        if new == old:
            return False
        self.items.insert(new, self.items.pop(old))
        self.vbox.removeWidget(item)
        self.vbox.insertWidget(new, item)
        self._keys_timer.start()
        self.save()
        self.scroll.ensureWidgetVisible(item)
        return True

    def all_texts(self) -> list[str]:
        """Panodaki tüm maddelerin metinleri."""
        return [it.text for it in self.items if it.text.strip()]

    def key_texts(self) -> list[str]:
        """'anahtar adayı' işaretli ve boş olmayan maddelerin metinleri (pano sırasıyla)."""
        return [it.text for it in self.items if it.key and it.text.strip()]

    def key_entries(self) -> list[tuple[str, str]]:
        """İşaretli anahtar adayları (metin, etiket) pano sırasıyla. Etiket kartın notudur;
        not boşsa "Pano #n" (n = kartın panodaki 1'den başlayan sırası)."""
        out = []
        for i, it in enumerate(self.items, 1):
            if it.key and it.text.strip():
                note = it.note.toPlainText().strip()
                out.append((it.text, note or f"Pano #{i}"))
        return out

    def _check_keys(self):
        now = tuple(self.key_entries())
        if now != self._keys_digest:
            self._keys_digest = now
            self.keys_changed.emit()

    def counts(self) -> tuple[int, int]:
        """(toplam madde, anahtar adayı)."""
        return len(self.items), len(self.key_texts())

    def _refresh_counts(self):
        self._keys_timer.start()        # ekleme / silme / işaret: anahtar listesi denetlenir
        self.hint.setHidden(bool(self.items))
        now = self.counts()
        if now != self._last_counts:
            self._last_counts = now
            self.counts_changed.emit(*now)

    def _on_key_toggled(self, _on):
        self.save()
        self._refresh_counts()

    def clear_all(self):
        for item in list(self.items):
            item.setParent(None)
            item.deleteLater()
        self.items.clear()
        self.save()
        self._refresh_counts()

    def _confirm_clear(self):
        """'Panoyu boşalt…' butonu: önce sorar; silmeden önce pano dosyasını yedekler.

        Yedek adı soruda yazar. "Hayır" → hiçbir şey (yedek dahil) değişmez.
        """
        if not self.items:
            return
        self.save()     # bekleyen not dahil: yedek ekrandakinin aynısı olsun
        try:
            raw = STORE.read_bytes()
        except Exception:
            raw = json.dumps([it.data() for it in self.items], ensure_ascii=False, indent=2).encode("utf-8")
        target = self._backup_target(raw)
        where = (f"Silmeden önce pano '{target.name}' adıyla yedeklenir ({target.parent})."
                 if target is not None else "Pano yedeklenemeyecek.")
        ans = QMessageBox.question(
            self, "Panoyu boşalt",
            f"Panodaki {len(self.items)} madde ve notları silinsin mi?\n\n{where}",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ans != QMessageBox.Yes:
            return
        if target is None or self._backup(raw, target) is None:
            self._set_warn(save="Pano yedeklenemediği için boşaltılmadı.")
            return
        self.clear_all()

    # ------------------------------------------------------------ kart menüleri
    def set_field_provider(self, provider):
        """"Alana gönder…" menüsünün alan listesi: çağrılınca `[(etiket, ad), …]` döndüren işlev
        (formda o an görünen metin parametreleri). None → menü öğesi devre dışı."""
        self._field_provider = provider

    def _fields(self) -> list[tuple[str, str]]:
        if self._field_provider is None:
            return []
        try:
            got = list(self._field_provider() or [])
        except Exception:
            return []
        # Biçimsiz öğeler (çift olmayanlar) atlanır: menünün geri kalanı yine açılır
        return [(str(x[0]), str(x[1])) for x in got
                if isinstance(x, (tuple, list)) and len(x) == 2]

    def _field_menu(self, item: PinnedItem, parent=None) -> QMenu:
        """"Alana gönder…" alt menüsü: her alan için bir öğe; seçilince `send_to_field(ad, metin)`.
        Sağlayıcı yoksa ya da alan yoksa menü (ve menü öğesi) devre dışıdır."""
        menu = QMenu("Alana gönder…", parent if parent is not None else item)
        fields = self._fields()
        for label, name in fields:
            act = menu.addAction(label.replace("&", "&&"))
            act.setData(name)
            act.triggered.connect(partial(self._send_field, item, name))
        if not fields:
            menu.setEnabled(False)
            menu.menuAction().setEnabled(False)
            menu.menuAction().setToolTip("Bu araçta metin alanı yok")
        return menu

    def _send_field(self, item: PinnedItem, name: str, *_a):
        if item in self.items:
            self.send_to_field.emit(name, item.text)

    def _fill_card_menu(self, item: PinnedItem, menu: QMenu, full: bool = True):
        """Kartın eylemlerini `menu`ye ekler. `full=False` → yalnız "•••" menüsündekiler
        (Alana gönder…, Yukarı / Aşağı taşı); `True` → düğmelerdekiler de (not sağ tık menüsü)."""
        if full:
            menu.addAction("Girdiye", item.send_btn.click)
            menu.addAction("Anahtar yap", item.key_btn.click)
            menu.addAction("Kart metnini kopyala", item.copy_btn.click)
            mark = menu.addAction("Anahtar adayı")
            mark.setCheckable(True)
            mark.setChecked(item.key)
            mark.toggled.connect(item.set_key)
            menu.addSeparator()
        menu.addMenu(self._field_menu(item, menu))
        i = self.items.index(item) if item in self.items else -1
        up = menu.addAction("Yukarı taşı", lambda: self.move_item(item, -1))
        down = menu.addAction("Aşağı taşı", lambda: self.move_item(item, +1))
        up.setEnabled(i > 0)
        down.setEnabled(0 <= i < len(self.items) - 1)
        if full:
            menu.addSeparator()
            menu.addAction("Kartı sil", lambda: self._remove(item))
        return menu

    def _more_menu(self, item: PinnedItem) -> QMenu:
        """"•••" (Diğer) düğmesinin menüsü (gösterilmez, yalnız kurulur)."""
        return self._fill_card_menu(item, QMenu(item), full=False)

    def _show_more(self, item: PinnedItem):
        menu = self._more_menu(item)
        menu.setAttribute(Qt.WA_DeleteOnClose, True)
        btn = item.more_btn
        menu.popup(btn.mapToGlobal(QPoint(0, btn.height())))

    # ------------------------------------------------------------- kalıcılık
    def _set_warn(self, load=None, save=None):
        if load is not None:
            self._load_warn = load
        if save is not None:
            self._save_warn = save
        msgs = [m for m in (self._load_warn, self._save_warn) if m]
        self.warn.setText("\n".join("⚠ " + m for m in msgs))
        self.warn.setVisible(bool(msgs))
        new = load or save
        if new:
            self.storage_problem.emit(new)

    def save(self):
        self._save_timer.stop()
        try:
            STORE.parent.mkdir(parents=True, exist_ok=True)
            # "key" alanını eski sürümler yok sayar (biçim geriye uyumlu)
            data = [it.data() for it in self.items]
            # Önce geçici dosyaya yaz, sonra atomik değiştir: yazım yarıda kesilirse eski dosya durur
            tmp = STORE.with_name(STORE.name + ".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(json.dumps(data, ensure_ascii=False, indent=2))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, STORE)
        except Exception as ex:
            self._set_warn(save=f"Pano kaydedilemedi: {ex}")
        else:
            if self._save_warn:
                self._set_warn(save="")

    def flush(self):
        """Bekleyen (geciktirilmiş) not kaydını hemen yazar."""
        if self._save_timer.isActive():
            self.save()

    def hideEvent(self, e):
        self.flush()    # pencere kapanırken son yazılan not kaybolmasın
        super().hideEvent(e)

    @staticmethod
    def _backup_target(raw: bytes):
        """`raw` içeriğinin yedekleneceği yol: pinboard.json.bak; o ad başka içerikle doluysa
        zaman damgalı ad. Dosya yazılmaz. Belirlenemezse None."""
        try:
            bak = STORE.with_name(STORE.name + ".bak")
            if bak.exists() and bak.read_bytes() != raw:
                bak = STORE.with_name(f"{STORE.name}.{time.strftime('%Y%m%d-%H%M%S')}.bak")
            return bak
        except Exception:
            return None

    def _backup(self, raw: bytes, target=None):
        """Pano dosyasının içeriğini (okunamayan dosya ya da boşaltılan pano) yedekler; yedeğin
        yolunu döndürür (yazılamazsa None). Aynı içerikli yedek zaten varsa yeniden yazılmaz."""
        try:
            bak = target if target is not None else self._backup_target(raw)
            if bak is None:
                return None
            if not (bak.exists() and bak.read_bytes() == raw):
                bak.write_bytes(raw)
            return bak
        except Exception:
            return None

    def load(self):
        try:
            if not STORE.exists():
                return
            raw = STORE.read_bytes()
        except Exception as ex:
            self._set_warn(load=f"Pano dosyası okunamadı: {ex}")
            return
        if not raw.strip():
            return      # boş dosya = boş pano
        bad = 0
        try:
            data = json.loads(raw.decode("utf-8-sig"))
            if not isinstance(data, list):
                raise ValueError("kök öğe liste değil")
        except Exception:
            data, bad = [], -1
        for entry in data:
            # Kayıtlar tek tek doğrulanır: bozuk bir kayıt diğerlerinin yüklenmesini engellemez
            text = entry.get("text") if isinstance(entry, dict) else None
            if not isinstance(text, str):
                bad += 1
                continue
            text = text.rstrip("\n")
            if not text:
                continue
            note = entry.get("note", "")
            # Eski dosyada "key" alanı yoktur: hepsi anahtar adayı kalır. Dosyadaki yinelenen
            # metinler (eski sürümler izin veriyordu) notlarıyla birlikte AYNEN yüklenir.
            key = entry.get("key", True)
            self._insert(text, note if isinstance(note, str) else "",
                         key if isinstance(key, bool) else True)
        if bad:
            # Sonraki ilk kayıt dosyanın üzerine yazacağı için özgün içerik saklanır
            bak = self._backup(raw)
            what = "Pano dosyası çözülemedi" if bad < 0 else f"Pano dosyasında {bad} bozuk kayıt atlandı"
            self._set_warn(load=what + (f"; özgün dosya '{bak.name}' adıyla yedeklendi ({bak.parent})."
                                        if bak else "; yedeği de alınamadı."))
