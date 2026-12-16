"""UX planı Aşama 6 + 7 + 8 + 9 + 10 (v1.29.0) — piksel ölçütleri gerçek "windows" platformunda
(windows11 biçemi). Pencereler ekranda gösterilmez. v1.28'in ölçütleri (girdi + çıktı ≥ 700 px,
asgari genişlik ≤ 900 / Pano kapalı ≤ 680, asgari yükseklik ≤ 600) layout_v128.py'de aynen
sınanır. Elle çalıştırma::

    $env:QT_QPA_PLATFORM = "windows"; python -m unittest discover -s tests/real -t . -p "layout_*.py" -v
"""
from tests import _env

import unittest

REAL = "yalnız gerçek 'windows' platformunda (tests/test_real_platform.py çalıştırır)"


def _open(size=None):
    w = _env.make_window()
    if size is not None:
        w.resize(*size)
    _env.show_hidden(w, 300)
    return w


@unittest.skipUnless(_env.REAL, REAL)
class RecipePositionLayoutTest(unittest.TestCase):
    """A6c: 1680×1040'ta "Yanda" iken reçete ağacı ≥ 850 px; "Altta" ağaç 2:3 oranında."""

    def test_side_recipe_tree_at_least_850(self):
        w = _open((1680, 1040))
        self.addCleanup(_env.close_window, w)
        w.recipe_pos_actions["side"].trigger()
        _env.pump(200)
        self.assertGreaterEqual(w.recipe_tree.height(), 850, w.recipe_tree.height())
        # orta sütun yine kullanılabilir genişlikte
        self.assertGreaterEqual(w.center.width(), 700, w.center.width())

    def test_bottom_recipe_tree_is_taller_than_tool_list(self):
        w = _open((1680, 1040))
        self.addCleanup(_env.close_window, w)
        _env.pump(100)
        self.assertGreater(w.recipe_tree.height(), w.tree.height())

    def test_window_minimum_unchanged_by_side_and_back(self):
        w = _open()
        self.addCleanup(_env.close_window, w)
        w._select_tool_by_name("Vigenère")
        _env.pump(100)
        before = w.minimumSizeHint().width()
        w.recipe_pos_actions["side"].trigger()
        _env.pump(100)
        w.recipe_pos_actions["bottom"].trigger()
        _env.pump(100)
        self.assertEqual(w.minimumSizeHint().width(), before)


@unittest.skipUnless(_env.REAL, REAL)
class ToolListLayoutTest(unittest.TestCase):
    """A7: 1041 px yükseklikte "Tümü" görünümünde 8 kategori başlığı kaydırmasız görünür; satır
    24 px; araç ağacında QPushButton yok."""

    def test_all_view_nine_categories_without_scrolling(self):
        w = _open((1680, 1041))
        self.addCleanup(_env.close_window, w)
        w.view_switch.set_view("all")
        _env.pump(100)
        tree = w.tree
        n = tree.topLevelItemCount()
        self.assertEqual(n, 9)              # v1.40: Kripto para (Bitcoin) kategorisi eklendi
        self.assertEqual(tree.verticalScrollBar().maximum(), 0)
        vp = tree.viewport().rect()
        for i in range(n):
            r = tree.visualItemRect(tree.topLevelItem(i))
            self.assertTrue(vp.contains(r), (i, r, vp))

    def test_rows_24px_and_no_push_buttons(self):
        from PySide6.QtWidgets import QPushButton
        w = _open((1680, 1040))
        self.addCleanup(_env.close_window, w)
        self.assertEqual(w.tree.findChildren(QPushButton), [])
        self.assertEqual(w.tree.visualItemRect(w.tree.topLevelItem(0)).height(), 24)


@unittest.skipUnless(_env.REAL, REAL)
class RecipeColumnsLayoutTest(unittest.TestCase):
    """A6a: uzun çıktı sütunu kesilmez, yatay kaydırılır; sol sütun genişlemez."""

    def test_long_output_scrolls_and_keeps_left_column(self):
        w = _open((1680, 1040))
        self.addCleanup(_env.close_window, w)
        left = w.main_split.sizes()[0]
        w.input.setPlainText("attack at dawn " * 200)
        w._add_to_recipe("ROT13", as_child=False)
        _env.pump(200)
        bar = w.recipe_tree.horizontalScrollBar()
        self.assertGreater(bar.maximum(), 0, "sığmayan çıktı yatay kaydırılır")
        self.assertEqual(w.main_split.sizes()[0], left, "sol sütun genişlemez")

    def test_long_step_summaries_leave_output_column_readable(self):
        """Uzun adım özetleri ve girinti "Çıktı" sütununu görünür alanın dışına itmez."""
        w = _open((1680, 1040))
        self.addCleanup(_env.close_window, w)
        w.input.setPlainText("ATTACKATDAWN")
        w._add_to_recipe("Sütun transpozisyonu", as_child=False)
        for name in ("Beaufort", "OpenSSL AES (enc -pass)", "Bifid", "Hill"):
            w._add_to_recipe(name, as_child=True)
        _env.pump(200)
        rt = w.recipe_tree
        hdr = rt.header()
        vw = rt.viewport().width()
        self.assertLessEqual(hdr.sectionSize(0), int(vw * 0.6) + 1)
        self.assertGreaterEqual(vw - hdr.sectionViewportPosition(1), vw * 0.4 - 1)


def _contrast_of(img, rect, bg):
    """Bölgedeki pikseller arasında zemine en yüksek kontrast (işaret / simge okunur mu?)."""
    from gui import theme
    best = 1.0
    for x in range(rect.left(), rect.right() + 1):
        for y in range(rect.top(), rect.bottom() + 1):
            best = max(best, theme.contrast(img.pixelColor(x, y), bg))
    return best


@unittest.skipUnless(_env.REAL, REAL)
class ThemeLayoutTest(unittest.TestCase):
    """A10-4: koyu tema kayıtlıyken açılış ve çalışırken tema değişimi: işaretli onay kutuları
    ve Pano başlığındaki yüzdür / kapat simgeleri zeminde okunur."""

    def setUp(self):
        from gui import theme
        self.addCleanup(lambda: (theme.set_mode("system"), _env.pump(100)))

    @staticmethod
    def _check_contrast(box):
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QPalette
        img = box.grab().toImage()
        bg = box.palette().color(QPalette.Window)
        side = min(img.height(), 22)
        return _contrast_of(img, QRect(0, 0, side, img.height()), bg)

    def _dock_button_contrast(self, w):
        from PySide6.QtGui import QPalette
        from PySide6.QtWidgets import QAbstractButton
        out = []
        for b in w.dock.findChildren(QAbstractButton):
            if b.objectName().startswith("qt_dockwidget_") and b.isVisible():
                img = b.grab().toImage()
                bg = w.dock.palette().color(QPalette.Window)
                out.append(_contrast_of(img, img.rect(), bg))
        return out

    def test_saved_dark_theme_at_startup_keeps_checks_readable(self):
        w = _open((1280, 800))
        w._set_theme_mode("dark")
        _env.pump(200)
        _env.close_window(w)
        w = _env.make_window(fresh=False)
        w.resize(1280, 800)
        _env.show_hidden(w, 300)
        self.addCleanup(_env.close_window, w)
        from gui import theme
        self.assertTrue(theme.is_dark())
        w.live_box.setChecked(True)
        w.use_global_key.setChecked(True)
        _env.pump(200)
        for box in (w.live_box, w.use_global_key):
            self.assertGreaterEqual(self._check_contrast(box), 3.0, box.text())
        for c in self._dock_button_contrast(w):
            self.assertGreaterEqual(c, 3.0)

    def test_runtime_theme_change_refreshes_checks_and_dock_buttons(self):
        w = _open((1280, 800))
        self.addCleanup(_env.close_window, w)
        w.live_box.setChecked(True)
        for mode in ("dark", "light"):
            with self.subTest(mode=mode):
                w._set_theme_mode(mode)
                _env.pump(300)
                self.assertGreaterEqual(self._check_contrast(w.live_box), 3.0)
                for c in self._dock_button_contrast(w):
                    self.assertGreaterEqual(c, 3.0)


if __name__ == "__main__":
    unittest.main()
