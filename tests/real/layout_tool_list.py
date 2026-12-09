"""Araç listesi parçalarının piksel ölçütleri (UX planı Aşama 7), gerçek platformda:
`+` delegate'li ağaçta satır yüksekliği 24 px, görünüm seçici dar sol sütuna kesmesiz sığar."""
from tests import _env

import unittest

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QApplication, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from core.ops import build_registry
from gui import theme
from gui.quick_add import QuickAdd
from gui.tool_list import FAVORITE_ROLE, ROW_HEIGHT, PlusDelegate, ViewSwitch


@unittest.skipUnless(_env.REAL, "yalnız gerçek 'windows' platformunda (tests/test_real_platform.py çalıştırır)")
class ToolListLayoutTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        self.reg = build_registry()
        self.box = QWidget()
        self.addCleanup(self._close)
        lay = QVBoxLayout(self.box)
        self.switch = ViewSwitch(self.box)
        self.switch.set_counts(29, len(self.reg.all()))
        self.tree = QTreeWidget(self.box)
        self.tree.setColumnCount(2)
        self.tree.setHeaderHidden(True)
        for cat in self.reg.categories():
            top = QTreeWidgetItem([cat])
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            self.tree.addTopLevelItem(top)
            for i, op in enumerate(self.reg.by_category(cat)):
                ch = QTreeWidgetItem([op.name])
                ch.setData(0, Qt.UserRole, op.name)
                ch.setData(0, FAVORITE_ROLE, i % 3 == 0)
                top.addChild(ch)
        self.tree.expandAll()
        PlusDelegate(self.tree).install(self.tree)
        lay.addWidget(self.switch)
        lay.addWidget(self.tree, 1)
        self.box.resize(300, 900)
        _env.show_hidden(self.box)

    def _close(self):
        self.box.close()
        self.box.deleteLater()
        _env.pump(10)

    def test_row_height_is_24(self):
        top = self.tree.topLevelItem(0)
        self.assertEqual(self.tree.visualItemRect(top).height(), ROW_HEIGHT)
        for j in range(min(5, top.childCount())):
            self.assertEqual(self.tree.visualItemRect(top.child(j)).height(), ROW_HEIGHT)

    def test_no_push_buttons_in_tree(self):
        self.assertEqual(len(self.tree.findChildren(QPushButton)), 0)

    def test_view_switch_fits_narrow_column_without_clipping(self):
        for b in (self.switch.fav_btn, self.switch.all_btn):
            self.assertGreaterEqual(b.width(), b.sizeHint().width(), b.text())
        self.assertLessEqual(self.switch.minimumSizeHint().width(), 280)

    def test_tree_renders(self):
        img = self.tree.viewport().grab()
        self.assertFalse(img.isNull())

    def test_faint_plus_drawn_contrast_in_both_schemes(self):
        """windows11 biçeminde çizilen soluk `+`'nın en belirgin pikseli zemine karşı en az 3:1."""
        hints = QGuiApplication.styleHints()
        self.addCleanup(hints.setColorScheme, Qt.ColorScheme.Unknown)
        self.tree.clearSelection()
        self.tree.setCurrentItem(None)
        QApplication.sendEvent(self.tree.viewport(), QEvent(QEvent.Leave))
        item = self.tree.topLevelItem(0).child(1)
        for scheme in (Qt.ColorScheme.Light, Qt.ColorScheme.Dark):
            hints.setColorScheme(scheme)
            _env.pump(80)
            self.assertEqual(theme.is_dark(), scheme == Qt.ColorScheme.Dark)
            self.tree.scrollToItem(item)
            _env.pump(10)
            rect = self.tree.visualRect(self.tree.indexFromItem(item, 1))
            img = self.tree.viewport().grab(rect).toImage()
            bg = img.pixelColor(1, 1)
            br = PlusDelegate.button_rect(img.rect())
            best = max(theme.contrast(img.pixelColor(x, y), bg)
                       for x in range(br.left(), br.right() + 1)
                       for y in range(br.top(), br.bottom() + 1))
            self.assertGreaterEqual(best, 3.0, (scheme, bg.name()))

    def test_quick_add_opens_hidden_and_lists_tools(self):
        qa = QuickAdd({c: [o.name for o in self.reg.by_category(c)] for c in self.reg.categories()})
        self.addCleanup(qa.deleteLater)
        qa.popup_at(self.box.mapToGlobal(QPoint(10, 10)))
        _env.pump(50)
        self.assertTrue(qa.testAttribute(Qt.WA_DontShowOnScreen))
        self.assertEqual(len(qa.visible_names()), len(self.reg.all()))
        # yer tutucu metin arama kutusuna kesmesiz sığar
        fm = qa.edit.fontMetrics()
        self.assertLess(fm.horizontalAdvance(qa.edit.placeholderText()), qa.edit.width() - 40)
        qa.close()


if __name__ == "__main__":
    unittest.main()
