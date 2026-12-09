"""UX planı Aşama 10 (cila) — gerçek "windows" platformunda (windows11 biçemi, sistem yazı tipleri).

Offscreen'de sistem renk düzeni uygulanmaz (``setColorScheme`` etkisiz) ve palet hep açıktır; koyu
temada metin kontrastı, ikon yazı tipi ve hücre ölçüleri burada ölçülür. Pencereler ekranda
gösterilmez (tests/_env.show_hidden + WA_DontShowOnScreen). Elle çalıştırma::

    $env:QT_QPA_PLATFORM = "windows"; python -m unittest tests.real.layout_polish -v
"""
from tests import _env

import unittest

from PySide6.QtGui import QFontInfo, QPalette
from PySide6.QtWidgets import QAbstractButton, QGroupBox, QLabel

from gui import theme

MATRIX = "01" * 98          # 14×14 nötr ızgara


def _fg_bg(w):
    """Bileşenin metin ve zemin rengi (düğmede ButtonText/Button, etikette WindowText/Window)."""
    pal = w.palette()
    return pal.color(w.foregroundRole()), pal.color(w.backgroundRole())


@unittest.skipUnless(_env.REAL, "yalnız gerçek 'windows' platformunda (tests/test_real_platform.py çalıştırır)")
class ThemeModeRealTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        theme.notifier()
        self.addCleanup(self._restore)

    def _restore(self):
        theme.set_mode("system")
        _env.pump(50)

    def test_forced_dark_and_light_change_the_palette(self):
        from PySide6.QtCore import Qt
        app = _env.qapp()
        hints = app.styleHints()
        if not hasattr(hints, "setColorScheme"):
            self.skipTest("Qt < 6.8: yalnız rol tablosu zorlanır")
        theme.set_mode("dark")
        _env.pump(80)
        self.assertEqual(hints.colorScheme(), Qt.ColorScheme.Dark)
        self.assertTrue(theme.is_dark())
        self.assertLess(app.palette().color(QPalette.Base).lightness(), 128)
        theme.set_mode("light")
        _env.pump(80)
        self.assertEqual(hints.colorScheme(), Qt.ColorScheme.Light)
        self.assertGreaterEqual(app.palette().color(QPalette.Base).lightness(), 128)

    def test_each_mode_change_emits_changed_exactly_once(self):
        """Gerçek platform colorSchemeChanged'i de yayar: set_mode ikinci bir 'changed' eklememeli
        (olay döngüsü boşaltıldıktan sonra da her geçişte TAM bir kez)."""
        n = theme.notifier()
        got = []
        cb = lambda: got.append(1)
        n.changed.connect(cb)
        self.addCleanup(n.changed.disconnect, cb)
        for m in ("dark", "light", "dark", "system"):
            got.clear()
            theme.set_mode(m)
            _env.pump(150)
            with self.subTest(mode=m):
                self.assertEqual(len(got), 1)

    def test_spiral_text_contrast_in_dark_theme(self):
        """Kabul ölçütü: koyu temada Spiral penceresindeki tüm metin ≥ 4.5:1."""
        from gui.spiral_view import SpiralView, _CELL_TEXT, spiral_color
        theme.set_mode("dark")
        _env.pump(80)
        sv = SpiralView(MATRIX, {"direction": "Decode", "spin": "Saat tersi (⟲)", "cols": 14, "pad": ""})
        self.addCleanup(sv.deleteLater)
        _env.show_hidden(sv, 150)
        checked = 0
        for w in sv.findChildren(QLabel) + sv.findChildren(QGroupBox) + sv.findChildren(QAbstractButton):
            if not w.isVisible() or w is sv.legend_bar:
                continue
            fg, bg = _fg_bg(w)
            label = w.title() if isinstance(w, QGroupBox) else w.text()
            with self.subTest(widget=type(w).__name__, text=label):
                self.assertGreaterEqual(theme.contrast(fg, bg), 4.5)
                checked += 1
        self.assertGreater(checked, 6)
        for t in (0.0, 0.5, 1.0):
            self.assertGreaterEqual(theme.contrast(_CELL_TEXT, spiral_color(t)), 4.5)
        pal = sv.rm.palette()
        self.assertGreaterEqual(theme.contrast(pal.color(QPalette.Text), pal.color(QPalette.Base)), 4.5)
        for r in range(sv.table.rowCount()):
            for c in range(sv.table.columnCount()):
                it = sv.table.item(r, c)
                if it.text():
                    self.assertGreaterEqual(
                        theme.contrast(it.foreground().color(), it.background().color()), 4.5)


@unittest.skipUnless(_env.REAL, "yalnız gerçek 'windows' platformunda (tests/test_real_platform.py çalıştırır)")
class PolishLayoutRealTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()

    def test_14x14_grid_fits_default_spiral_window(self):
        from gui.spiral_view import SpiralView, CELL_MIN, CELL_MAX
        sv = SpiralView(MATRIX, {"direction": "Decode", "spin": "Saat tersi (⟲)", "cols": 14, "pad": ""})
        self.addCleanup(sv.deleteLater)
        _env.show_hidden(sv, 150)
        cell = sv.cell_size()
        self.assertTrue(CELL_MIN <= cell <= CELL_MAX)
        self.assertGreater(cell, CELL_MIN, "760×800 pencerede 14×14 alt sınırdan büyük çizilmeli")
        self.assertFalse(sv.table.horizontalScrollBar().isVisible())
        self.assertFalse(sv.table.verticalScrollBar().isVisible())
        sv.resize(1000, 1000)
        _env.pump(100)
        self.assertGreaterEqual(sv.cell_size(), cell)
        self.assertFalse(sv.table.horizontalScrollBar().isVisible())

    def test_legend_is_drawn_at_device_pixel_ratio(self):
        from gui.spiral_view import SpiralView, spiral_color
        sv = SpiralView(MATRIX, {"direction": "Decode", "spin": "Saat tersi (⟲)", "cols": 14, "pad": ""})
        self.addCleanup(sv.deleteLater)
        _env.show_hidden(sv, 100)
        dpr = sv.legend_bar.devicePixelRatioF()
        pm = sv.legend_bar.pixmap()
        self.assertAlmostEqual(pm.devicePixelRatio(), dpr)
        img = pm.toImage()
        self.assertEqual((img.width(), img.height()), (round(220 * dpr), round(18 * dpr)))
        self.assertEqual(img.pixelColor(0, img.height() // 2).name(), spiral_color(0).name())
        self.assertEqual(img.pixelColor(img.width() - 1, img.height() // 2).name(), spiral_color(1).name())

    def test_mono_font_on_windows(self):
        from gui import fonts
        f = fonts.mono_font()
        self.assertIn(QFontInfo(f).family(), fonts.MONO_FAMILIES)
        self.assertTrue(QFontInfo(f).fixedPitch())

    def test_icons_come_from_icon_font(self):
        from gui import icons
        for name in icons.NAMES:
            with self.subTest(name=name):
                self.assertIn(icons.icon_source(name), icons.GLYPH_FAMILIES)
                self.assertFalse(icons.icon(name).isNull())

    def test_compare_cells_are_not_elided(self):
        from gui.compare import CompareWindow
        long = "attack at dawn " * 120
        w = CompareWindow([{"path": "ROT13", "params": "", "output": long, "node_id": 1}])
        self.addCleanup(w.deleteLater)
        w.resize(800, 400)
        _env.show_hidden(w, 100)
        from PySide6.QtGui import QFontMetrics
        from gui import fonts
        fm = QFontMetrics(fonts.mono_font())
        self.assertGreaterEqual(w.tree.columnWidth(2), fm.horizontalAdvance(long))
        self.assertTrue(w.tree.horizontalScrollBar().isVisible())


if __name__ == "__main__":
    unittest.main()
