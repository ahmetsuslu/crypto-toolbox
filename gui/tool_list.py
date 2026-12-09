"""Araç listesi parçaları: katlamalı arama, katlamalı tamamlayıcı, `+` delegate, görünüm seçici.

- ``fold`` / ``resolve_tool`` / ``category_hit``: araç adı aramasının ortak kuralları
  (Türkçe İ/I/ı ve aksanlar yok sayılır: 'vigenere' = 'Vigenère', 'IKILI' = 'İkili').
- ``FoldCompleter``: yazılanı katlayarak araç adının İÇİNDE arar; açılır listede ve seçilince
  alana yazılan, aracın gerçek adıdır.
- ``PlusDelegate``: araç ağacının ikinci sütununda satır başına bir QPushButton yerine çizilen
  `+`. Basış seçimi değiştirmez; bırakışta ``add_requested`` yayılır.
- ``ViewSwitch``: "Favoriler (N)" | "Tümü (N)" görünüm seçici.
"""
from __future__ import annotations

import re
import unicodedata

from PySide6.QtCore import QEvent, QModelIndex, QPersistentModelIndex, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor, QFont, QIcon, QPainter, QPalette, QPen, QStandardItem, QStandardItemModel,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QCompleter, QHBoxLayout, QHeaderView, QSizePolicy, QStyle,
    QStyledItemDelegate, QStyleOptionViewItem, QToolButton, QToolTip, QWidget,
)

from . import theme

#: Satır yüksekliği (piksel): `+` düğmesi ve dokunma alanı için
ROW_HEIGHT = 24
#: `+` sütununun genişliği (piksel)
PLUS_COLUMN_WIDTH = 28
#: Araç satırındaki soluk `+`'nın saydamlığı (0-1): zeminde en az 3:1 kontrast kalır
FAINT_ALPHA = 0.76
#: Favori yıldızının veri rolü (sütun 0 öğesinde)
FAVORITE_ROLE = Qt.UserRole + 2
PLUS_TIP = "Reçeteye ekle (seçili düğüme çocuk; yoksa kök)"


# ------------------------------------------------------------------ arama kuralları
def fold(s: str) -> str:
    """Arama için katlama: büyük/küçük harf, Türkçe İ/I/ı ve aksanlar yok sayılır
    ('İkili' = 'ikili' = 'IKILI', 'Vigenère' = 'vigenere', 'Kırp' = 'kirp')."""
    s = s.replace("İ", "i").replace("I", "i").replace("ı", "i").lower()
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


def resolve_tool(names, text):
    """Yazılan metni araç adına çözer: tam ad; yoksa katlanmış eşitlik; yoksa katlanmış
    'içerir' eşleşmesi TEK ise o araç. Döndürür: ``(ad ya da None, eşleşmeler)``;
    ``eşleşmeler`` katlanmış 'içerir' eşleşmelerinin tümüdür (belirsizlikte liste göstermek
    için; sorgu boşsa boş liste)."""
    names = list(names)
    q = fold(text).strip()
    part = [n for n in names if q in fold(n)] if q else []
    if text in names:
        return text, part
    if not q:
        return None, part
    exact = [n for n in names if fold(n) == q]
    if exact:
        return exact[0], part
    return (part[0] if len(part) == 1 else None), part


def category_hit(query, category) -> bool:
    """Katlanmış sorgu kategori adıyla eşleşiyor mu? Yalnız en az 3 karakterlik ve kategori
    adındaki bir kelimenin BAŞINA denk gelen sorgu eşleşir ('ozet', 'mod', 'hash'); kelime
    ortası ya da 1-2 harflik eşleşme ('as' → 'Klasik') tüm kategoriyi açıp araç adı aramasını
    gürültüye boğardı. ``query`` çağıranda katlanmış olmalıdır."""
    if len(query) < 3:
        return False
    return re.search(r"(?<![0-9a-z])" + re.escape(query), fold(category)) is not None


# ------------------------------------------------------------------ tamamlayıcı
class FoldCompleter(QCompleter):
    """Türkçe harf/aksan duyarsız tamamlayıcı. Yazılan katlanır ve araç adının katlanmış
    biçiminin İÇİNDE aranır ('sutun' → 'Sütun transpozisyonu'); açılır listede gerçek ad
    görünür, seçilince alana gerçek ad yazılır.

    Düzenlenebilir bir ``QComboBox``'a takılırsa adlar combo ÖĞELERİYLE BİREBİR aynı olmalıdır:
    combo seçilen önerinin satırını ``findText(ad)`` ile arar; bulamazsa ``setCurrentIndex(-1)``
    yapar ve alan boşalır (ör. combo'da '★ Vigenère', tamamlayıcıda 'Vigenère' varsa)."""

    FOLDED_ROLE = Qt.UserRole

    def __init__(self, names=(), parent=None):
        super().__init__(parent)
        self._model = QStandardItemModel(self)
        self.setModel(self._model)
        self.setCompletionRole(self.FOLDED_ROLE)
        self.setCaseSensitivity(Qt.CaseInsensitive)
        self.setFilterMode(Qt.MatchContains)
        self.setMaxVisibleItems(12)
        self.set_names(names)

    def set_names(self, names):
        """Öneri listesini verilen araç adlarıyla (sırası korunarak) yeniden kurar."""
        self._model.clear()
        for n in names:
            it = QStandardItem(n)
            it.setData(fold(n), self.FOLDED_ROLE)
            it.setEditable(False)
            self._model.appendRow(it)

    def names(self) -> list:
        return [self._model.item(i).text() for i in range(self._model.rowCount())]

    def splitPath(self, path):
        return [fold(path).strip()]

    def pathFromIndex(self, index):
        return index.data(Qt.DisplayRole) or ""

    def matches(self, text) -> list:
        """``text`` yazıldığında açılır listede görünecek gerçek adlar (sırasıyla)."""
        self.setCompletionPrefix(text)
        cm = self.completionModel()
        return [cm.index(i, 0).data(Qt.DisplayRole) for i in range(cm.rowCount())]


# ------------------------------------------------------------------ `+` delegate
class PlusDelegate(QStyledItemDelegate):
    """Araç ağacının sütun 1'inde çizilen `+`.

    - Araç satırı (sütun 0 öğesinin ``Qt.UserRole`` verisi aracın adı): `+` her zaman soluk
      görünür; fare altındaki ya da seçili satırda düğme görünümüne geçer. Kategori satırında
      (veri yok) çizilmez.
    - Sütun 0 öğesinin ``Qt.UserRole + 2`` verisi True ise `+`'nın solunda küçük bir yıldız
      (favori) çizilir.
    - Sütun 1'deki basış YUTULUR (seçim ve geçerli öğe değişmez); aynı hücrede bırakınca
      ``add_requested(ad)`` yayılır. Basıp başka yere sürükleyip bırakmak bir şey yapmaz.
    """

    add_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._view = None
        self._viewport = None
        self._hover = QPersistentModelIndex()     # fare altındaki satırın sütun 1 hücresi
        self._pressed = QPersistentModelIndex()   # basılı tutulan `+` hücresi
        self._mouse = None                        # imlecin son viewport konumu (dışarıdaysa None)

    # --- kurulum
    def install(self, tree):
        """Delegate'i ``tree``'nin sütun 1'ine takar: fare izleme açık, sütun 1 sabit 28 px,
        girinti 14 px. Satırlara düğme (widget) eklenmez. Kaydırınca fare altındaki satır
        yeniden hesaplanır. ``self`` döndürür."""
        if tree.columnCount() < 2:
            tree.setColumnCount(2)
        tree.setItemDelegateForColumn(1, self)
        tree.setMouseTracking(True)
        tree.viewport().setMouseTracking(True)
        header = tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.Fixed)
        tree.setColumnWidth(1, PLUS_COLUMN_WIDTH)
        tree.setIndentation(14)
        if self._view is tree:
            return self
        if self._view is not None:
            self._viewport.removeEventFilter(self)
            for bar in (self._view.verticalScrollBar(), self._view.horizontalScrollBar()):
                try:
                    bar.valueChanged.disconnect(self._rehover)
                except (RuntimeError, TypeError):
                    pass
        self._view = tree
        self._viewport = tree.viewport()
        self._mouse = None
        self._viewport.installEventFilter(self)
        # tekerle kaydırınca imleç yerinde kalır ama altındaki satır değişir
        tree.verticalScrollBar().valueChanged.connect(self._rehover)
        tree.horizontalScrollBar().valueChanged.connect(self._rehover)
        tree.destroyed.connect(self._forget_view)
        return self

    def _forget_view(self, *_a):
        # ağaç yok edilirken (yıkıcı sürerken) ona çağrı yapılmasın
        self._view = None
        self._viewport = None
        self._mouse = None

    def _rehover(self, *_a):
        """Kaydırmadan sonra düğme görünümünü imlecin ŞU AN altındaki satıra taşır."""
        if self._view is not None and self._mouse is not None:
            self._set_hover(self._view.indexAt(self._mouse))

    @staticmethod
    def tool_name(index) -> str:
        """Satırın araç adı (sütun 0 ``Qt.UserRole``); kategori satırında boş dize."""
        if not index.isValid():
            return ""
        name = index.siblingAtColumn(0).data(Qt.UserRole)
        return name if isinstance(name, str) else ""

    @staticmethod
    def is_favorite(index) -> bool:
        return bool(index.isValid() and index.siblingAtColumn(0).data(FAVORITE_ROLE))

    def hovered_index(self) -> QModelIndex:
        """Fare altındaki satırın sütun 1 hücresi (yoksa geçersiz indeks)."""
        return QModelIndex(self._hover) if self._hover.isValid() else QModelIndex()

    # --- ölçü
    def sizeHint(self, option, index):
        s = super().sizeHint(option, index)
        s.setHeight(ROW_HEIGHT)
        return s

    # --- geometri
    @staticmethod
    def button_rect(rect: QRect) -> QRect:
        """Hücre içinde `+` düğmesinin dikdörtgeni (sağa dayalı, dikeyde ortalı)."""
        w = h = 18
        x = rect.right() - 2 - w + 1
        y = rect.top() + (rect.height() - h) // 2
        return QRect(x, y, w, h)

    @classmethod
    def star_rect(cls, rect: QRect) -> QRect:
        """Favori yıldızının dikdörtgeni (`+`'nın hemen solunda)."""
        b = cls.button_rect(rect)
        w = min(10, max(0, b.left() - rect.left()))
        return QRect(b.left() - w, rect.top(), w, rect.height())

    # --- boyama
    def _is_hover(self, option, index) -> bool:
        if self._hover.isValid():
            return (self._hover.row() == index.row()
                    and self._hover.parent() == index.parent())
        return bool(option.state & QStyle.State_MouseOver)

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""                       # hücrenin kendi metni/ikonu çizilmez; yalnız zemin
        opt.icon = QIcon()
        widget = option.widget
        style = widget.style() if widget is not None else None
        if style is not None:
            style.drawControl(QStyle.CE_ItemViewItem, opt, painter, widget)
        name = self.tool_name(index)
        if not name:
            return
        rect = option.rect
        selected = bool(option.state & QStyle.State_Selected)
        active = selected or self._is_hover(option, index)
        pressed = (self._pressed.isValid() and self._pressed.row() == index.row()
                   and self._pressed.parent() == index.parent())
        painter.save()
        try:
            if self.is_favorite(index):
                sr = self.star_rect(rect)
                if sr.width() > 0:
                    f = QFont(option.font)
                    f.setPixelSize(10)
                    painter.setFont(f)
                    painter.setPen(theme.color("key"))
                    painter.drawText(sr, Qt.AlignCenter, "★")
            br = self.button_rect(rect)
            f = QFont(option.font)
            f.setPixelSize(15)
            if active:
                # düğme görünümü: palet zemini + ince çerçeve, yuvarlatılmış köşe (biçem
                # bağımsız; windows11 biçeminin PE_PanelButtonCommand'ı klasik kabartma çizer)
                pal = option.palette
                fill = QColor(pal.color(QPalette.Button))
                if pressed:
                    fill = fill.darker(115)
                painter.setRenderHint(QPainter.Antialiasing, True)
                painter.setPen(QPen(pal.color(QPalette.Mid), 1))
                painter.setBrush(fill)
                painter.drawRoundedRect(QRectF(br).adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)
                f.setBold(True)
                pen = theme.color("accent")
            else:
                pen = QColor(theme.color("muted"))
                pen.setAlphaF(FAINT_ALPHA)
            painter.setFont(f)
            painter.setPen(pen)
            painter.drawText(br, Qt.AlignCenter, "+")
        finally:
            painter.restore()

    # --- olaylar
    def _set_hover(self, index):
        new = QPersistentModelIndex(index.siblingAtColumn(1)) if index.isValid() \
            else QPersistentModelIndex()
        if new == self._hover:
            return
        self._hover = new
        if self._viewport is not None:
            self._viewport.update()

    def eventFilter(self, obj, ev):
        view = self._view
        if view is None or obj is not self._viewport:
            return False
        t = ev.type()
        if t == QEvent.MouseMove:
            self._mouse = ev.position().toPoint()
            self._set_hover(view.indexAt(self._mouse))
        elif t in (QEvent.Leave, QEvent.HoverLeave):
            self._mouse = None
            self._set_hover(QModelIndex())
        elif t == QEvent.MouseButtonRelease and self._pressed.isValid():
            # başka hücrede bırakıldı: basılı görünüm temizlenir (sinyal yok)
            if view.indexAt(ev.position().toPoint()) != QModelIndex(self._pressed):
                self._pressed = QPersistentModelIndex()
                self._viewport.update()
        return False

    def editorEvent(self, event, model, option, index):
        if index.column() != 1 or not self.tool_name(index):
            return super().editorEvent(event, model, option, index)
        t = event.type()
        if t in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
            self._pressed = QPersistentModelIndex(index) \
                if event.button() == Qt.LeftButton else QPersistentModelIndex()
            self._update(option)
            return True                     # seçim / geçerli öğe değişmez
        if t == QEvent.MouseButtonRelease:
            hit = (event.button() == Qt.LeftButton and self._pressed.isValid()
                   and QModelIndex(self._pressed) == index
                   and option.rect.contains(event.position().toPoint()))
            self._pressed = QPersistentModelIndex()
            self._update(option)
            if hit:
                self.add_requested.emit(self.tool_name(index))
            return True
        return super().editorEvent(event, model, option, index)

    def _update(self, option):
        w = option.widget
        if isinstance(w, QAbstractItemView):
            w.viewport().update(option.rect)

    def helpEvent(self, event, view, option, index):
        if event.type() == QEvent.ToolTip and index.column() == 1 and self.tool_name(index):
            QToolTip.showText(event.globalPos(), PLUS_TIP, view)
            return True
        return super().helpEvent(event, view, option, index)


# ------------------------------------------------------------------ görünüm seçici
class ViewSwitch(QWidget):
    """İki işaretlenebilir düğme (tekli seçim): "Favoriler (N)" | "Tümü (N)".

    ``changed(ad)`` kullanıcı görünümü değiştirince (ya da ``set_view`` görünümü gerçekten
    değiştirince) yayılır; ad "favorites" ya da "all"dır."""

    changed = Signal(str)
    VIEWS = ("favorites", "all")

    def __init__(self, parent=None, view: str = "favorites"):
        super().__init__(parent)
        self._fav = 0
        self._total = 0
        self._quiet = False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.fav_btn = self._button("Yalnız favori araçlar (düz liste)")
        self.all_btn = self._button("Tüm araçlar, kategorilere göre")
        self.group.addButton(self.fav_btn, 0)
        self.group.addButton(self.all_btn, 1)
        lay.addWidget(self.fav_btn)
        lay.addWidget(self.all_btn)
        self.set_counts(0, 0)
        self.set_view(view, emit=False)
        self.group.idToggled.connect(self._toggled)

    def _button(self, tip):
        b = QToolButton(self)
        b.setCheckable(True)
        b.setToolButtonStyle(Qt.ToolButtonTextOnly)
        b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        b.setToolTip(tip)
        return b

    def _toggled(self, bid, checked):
        if checked and not self._quiet:
            self.changed.emit(self.VIEWS[bid])

    def set_counts(self, fav: int, total: int):
        """Düğme metinlerindeki sayaçları günceller."""
        self._fav, self._total = int(fav), int(total)
        self.fav_btn.setText(f"Favoriler ({self._fav})")
        self.all_btn.setText(f"Tümü ({self._total})")
        self.fav_btn.setAccessibleName(self.fav_btn.text())
        self.all_btn.setAccessibleName(self.all_btn.text())

    def counts(self) -> tuple:
        return self._fav, self._total

    def set_view(self, name: str, emit: bool = True):
        """Görünümü seçer ("favorites" | "all"). Görünüm değişirse ve ``emit`` doğruysa
        ``changed`` yayılır; zaten seçili görünüm için sinyal yoktur."""
        if name not in self.VIEWS:
            raise ValueError(f"bilinmeyen görünüm: {name!r}")
        btn = self.fav_btn if name == "favorites" else self.all_btn
        if btn.isChecked():
            return
        self._quiet = not emit
        try:
            btn.setChecked(True)
        finally:
            self._quiet = False

    def view(self) -> str:
        return "all" if self.all_btn.isChecked() else "favorites"
