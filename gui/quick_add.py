"""Hızlı ekle: araç listesi daraltılmışken araç bulup açmak ya da reçeteye eklemek için
küçük açılır pencere (``Qt.Popup``).

Yazdıkça liste katlamalı süzülür (Türkçe harf/aksan duyarsız; araç adı ya da en az 3 harflik
kelime başı kategori eşleşmesi). ↑/↓ listede gezer; Enter = aç (``open_requested``),
Shift+Enter = hedefe alt adım (``add_requested``), Esc kapatır. Önek kipi ve eylem araması yoktur.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout

from .tool_list import category_hit, fold

NAME_ROLE = Qt.UserRole


class QuickAdd(QFrame):
    """Araç arama açılır penceresi: ``QLineEdit`` + ``QListWidget``."""

    open_requested = Signal(str)     # Enter: aracı aç
    add_requested = Signal(str)      # Shift+Enter: aracı hedefe alt adım olarak ekle

    def __init__(self, names_by_category=None, parent=None):
        super().__init__(parent, Qt.Popup)
        self.setFrameShape(QFrame.StyledPanel)
        self._entries = []           # [(ad, kategori, katlanmış ad)]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText("Araç ara…  Enter: aç · Shift+Enter: hedefe ekle")
        self.edit.setToolTip("Enter: aracı aç · Shift+Enter: hedefe alt adım olarak ekle · "
                             "↑/↓: listede gez · Esc: kapat")
        self.edit.setClearButtonEnabled(True)
        self.list = QListWidget(self)
        self.list.setFocusPolicy(Qt.NoFocus)          # odak arama kutusunda kalır
        self.list.setUniformItemSizes(True)
        lay.addWidget(self.edit)
        lay.addWidget(self.list, 1)
        self.edit.textChanged.connect(self._refilter)
        self.edit.installEventFilter(self)
        self.list.itemClicked.connect(self._clicked)
        self.resize(380, 320)
        self.set_names(names_by_category or {})

    # --- veri
    def set_names(self, names_by_category):
        """Araç adlarını ``{kategori: [ad, ...]}`` eşlemesinden (sırası korunarak) kurar;
        birden çok kategoride geçen ad bir kez listelenir. ``None`` boş liste demektir."""
        self._entries = []
        seen = set()
        for cat, names in dict(names_by_category or {}).items():
            for n in names:
                if n in seen:
                    continue
                seen.add(n)
                self._entries.append((n, cat, fold(n)))
        self._refilter(self.edit.text())

    def visible_names(self) -> list:
        """Listede şu an görünen araç adları (sırasıyla)."""
        return [self.list.item(i).data(NAME_ROLE) for i in range(self.list.count())]

    def current_name(self) -> str:
        it = self.list.currentItem()
        return it.data(NAME_ROLE) if it is not None else ""

    # --- süzme
    def _refilter(self, text=""):
        q = fold(text).strip()
        self.list.clear()
        for name, cat, fname in self._entries:
            if q and q not in fname and not category_hit(q, cat):
                continue
            it = QListWidgetItem(name)
            it.setData(NAME_ROLE, name)
            it.setToolTip(f"{name}  ·  {cat}")
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)

    # --- gösterim
    def popup_at(self, global_pos: QPoint):
        """Arama kutusu boş olarak ``global_pos`` noktasında açılır (ekran dışına taşmaz)."""
        self.edit.clear()
        self._refilter("")
        screen = QGuiApplication.screenAt(global_pos) or QGuiApplication.primaryScreen()
        pos = QPoint(global_pos)
        if screen is not None:
            avail: QRect = screen.availableGeometry()
            pos.setX(max(avail.left(), min(pos.x(), avail.right() - self.width() + 1)))
            pos.setY(max(avail.top(), min(pos.y(), avail.bottom() - self.height() + 1)))
        self.move(pos)
        self.show()
        self.raise_()
        self.activateWindow()
        self.edit.setFocus(Qt.PopupFocusReason)

    # --- klavye / fare
    def _move(self, step):
        n = self.list.count()
        if not n:
            return
        row = self.list.currentRow()
        row = 0 if row < 0 else max(0, min(n - 1, row + step))
        self.list.setCurrentRow(row)

    def _accept(self, add: bool):
        name = self.current_name()
        if not name:
            return                      # eşleşme yok: pencere açık kalır, sinyal yok
        self.close()
        (self.add_requested if add else self.open_requested).emit(name)

    def _clicked(self, item):
        mods = QGuiApplication.keyboardModifiers()
        self.list.setCurrentItem(item)
        self._accept(add=bool(mods & Qt.ShiftModifier))

    def eventFilter(self, obj, ev):
        if obj is self.edit and ev.type() == QEvent.KeyPress:
            k = ev.key()
            if k in (Qt.Key_Down, Qt.Key_Up):
                self._move(1 if k == Qt.Key_Down else -1)
                return True
            if k in (Qt.Key_PageDown, Qt.Key_PageUp):
                page = max(1, self.list.height() // max(1, self.list.sizeHintForRow(0)) - 1)
                self._move(page if k == Qt.Key_PageDown else -page)
                return True
            if k in (Qt.Key_Return, Qt.Key_Enter):
                self._accept(add=bool(ev.modifiers() & Qt.ShiftModifier))
                return True
            if k == Qt.Key_Escape:
                self.close()
                return True
        return super().eventFilter(obj, ev)

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(ev)
