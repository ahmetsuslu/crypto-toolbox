"""UX planı Aşama 3 + 4 + 5 (v1.28.0) — piksel ölçütleri gerçek "windows" platformunda
(windows11 biçemi). Pencereler ekranda gösterilmez. Elle çalıştırma::

    $env:QT_QPA_PLATFORM = "windows"; python -m unittest discover -s tests/real -t . -p "layout_*.py" -v
"""
from tests import _env

import base64
import json
import unittest

FIXTURE = _env.ROOT / "tests" / "fixtures" / "v1240_state_windows.json"
REAL = "yalnız gerçek 'windows' platformunda (tests/test_real_platform.py çalıştırır)"


def _open(size=None):
    w = _env.make_window()
    if size is not None:
        w.resize(*size)
    _env.show_hidden(w, 300)
    return w


@unittest.skipUnless(_env.REAL, REAL)
class HeightTest(unittest.TestCase):
    """A4 ≥ 620, A5 ≥ 700: 1680×1040'ta Vigenère seçiliyken girdi + çıktı yüksekliği."""

    def test_input_plus_output_at_1680x1040(self):
        w = _open((1680, 1040))
        self.addCleanup(_env.close_window, w)
        w._select_tool_by_name("Vigenère")
        _env.pump(150)
        total = w.input.height() + w.output.height()
        self.assertGreaterEqual(total, 700, (w.input.height(), w.output.height(),
                                             w.param_scroll.height()))


@unittest.skipUnless(_env.REAL, REAL)
class MinimumSizeTest(unittest.TestCase):
    """Asgari genişlik ≤ 900 (Pano kapalı ≤ 680), asgari yükseklik ≤ 600 — her araçta."""

    def setUp(self):
        self.w = _open()
        self.addCleanup(_env.close_window, self.w)
        self.w.input.setPlainText("attack at dawn")
        _env.pump(20)

    def worst(self):
        wd, ht = (0, ""), (0, "")
        for op in self.w.registry.all():
            self.w._select_tool_by_name(op.name)
            _env.pump(40)                           # hata bandı yüksekliğini oturtsun
            m = self.w.minimumSizeHint()
            wd = max(wd, (m.width(), op.name))
            ht = max(ht, (m.height(), op.name))
        return wd, ht

    def test_every_tool_within_900_and_600(self):
        wd, ht = self.worst()
        self.assertLessEqual(wd[0], 900, f"en geniş asgari: {wd}")
        self.assertLessEqual(ht[0], 600, f"en yüksek asgari: {ht}")

    def test_without_pinboard_within_680(self):
        self.w.dock.hide()
        _env.pump(50)
        wd, _ht = self.worst()
        self.assertLessEqual(wd[0], 680, f"en geniş asgari (Pano kapalı): {wd}")

    def test_error_band_and_find_bar_do_not_raise_minimum(self):
        w = self.w
        w._select_tool_by_name("Base16 / Hex")
        w.input.setPlainText("ZZZ " * 400)
        w.run_op()
        w.find_bar.open()           # "Çıktıda ara" eylemi boş (hatalı) çıktıda kapalıdır
        _env.pump(100)
        self.assertTrue(w.error_band.isVisible() and w.find_bar.isVisible())
        self.assertLessEqual(w.minimumSizeHint().width(), 900)
        self.assertLessEqual(w.minimumSizeHint().height(), 600)


@unittest.skipUnless(_env.REAL, REAL)
class ParameterSectionTest(unittest.TestCase):
    """A5: gizleme, içerik kadar yükseklik, parametresiz araç, 60 araç değişiminde sabit girdi."""

    def setUp(self):
        self.w = _open((1680, 1040))
        self.addCleanup(_env.close_window, self.w)

    def visible_rows(self):
        p = self.w.params
        return [n for n, (_prm, wd) in p._widgets.items() if p._form.isRowVisible(wd)]

    def test_binary_auto_shows_two_rows(self):
        self.w._select_tool_by_name("İkili dizi → metin (çok yönlü)")
        _env.pump(100)
        shown = [n for n, (_p, wd) in self.w.params._widgets.items() if wd.isVisible()]
        self.assertEqual(shown, ["mode", "bits"])
        sc = self.w.param_scroll
        self.assertEqual(sc.height(), sc.content_height())

    def test_aes_cbc_all_fields_without_scrolling(self):
        # Plan "9 alan" der (o gün); araca sonradan 'strict_pad' eklendi: CBC'de 10 alanın hepsi
        w = self.w
        w._select_tool_by_name("AES")
        _env.pump(100)
        self.assertEqual(w.params.values()["mode"], "CBC")
        shown = [n for n, (_p, wd) in w.params._widgets.items() if wd.isVisible()]
        self.assertEqual(shown, list(w.params._widgets), "CBC'de tüm alanlar etkin")
        sc = w.param_scroll
        self.assertFalse(sc.verticalScrollBar().isVisible())
        self.assertEqual(sc.height(), sc.content_height())
        w.params._widgets["mode"][1].setCurrentText("ECB")
        _env.pump(100)
        self.assertNotIn("iv", self.visible_rows())
        self.assertNotIn("iv_fmt", self.visible_rows())

    def test_parameterless_tool_section_is_the_strip(self):
        self.w._select_tool_by_name("ROT13")
        _env.pump(100)
        box = self.w.param_box
        self.assertEqual(box.height(), box.header.height())

    def test_input_height_constant_over_60_switches(self):
        w = self.w
        names = [o.name for o in w.registry.all()][:60]
        w._select_tool_by_name(names[0])
        _env.pump(50)
        first = w.io_split.sizes()[0]
        for name in names:
            w._select_tool_by_name(name)
            _env.pump(5)
            self.assertEqual(w.io_split.sizes()[0], first, name)

    def test_header_buttons_at_least_24px(self):
        w = self.w
        w._select_tool_by_name("Spiral kodlama")
        _env.pump(100)
        for bar in (w.in_bar, w.out_bar, w.param_box.header.toolbar):
            for a in bar.actions():
                b = bar.widgetForAction(a)
                if b is not None and b.isVisible():
                    self.assertGreaterEqual(b.height(), 24, a.text())

    def test_caesar_shift_survives_tool_switch(self):
        w = self.w
        w._select_tool_by_name("Caesar / ROT-N")
        w.params._widgets["shift"][1].setValue(4)
        _env.pump(20)
        w._select_tool_by_name("ROT13")
        w._select_tool_by_name("Caesar / ROT-N")
        self.assertEqual(w.params.values()["shift"], 4)


@unittest.skipUnless(_env.REAL, REAL)
class LegacyIoSplitTest(unittest.TestCase):
    """A5: v1.24.0'ın üç bölmeli 'ioSplit' kaydıyla açılışta girdi oranı ±%2."""

    def test_input_ratio_kept(self):
        from PySide6.QtCore import QByteArray
        from gui.main_window import MainWindow
        fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
        _env.reset_state()
        st = MainWindow._settings()
        for k, v in fx["bytes"].items():
            st.setValue(k, QByteArray(base64.b64decode(v)))
        st.sync()
        w = _env.make_window(fresh=False)
        self.addCleanup(_env.close_window, w)
        _env.show_hidden(w, 400)
        a, b, c = fx["measured"]["io_split"]
        x, y = w.io_split.sizes()
        self.assertAlmostEqual(x / (x + y), a / (a + b + c), delta=0.02, msg=(x, y))


@unittest.skipUnless(_env.REAL, REAL)
class SettleAndErrorBandTest(unittest.TestCase):
    """Araç seçiminden hemen sonra asgari genişlik kesindir (ara değer yok); hata bandı
    Parametreler'i ezmez ve işaretli alan görünür; dar şeritte başlık sahibini söyler."""

    def test_minimum_has_no_transient_after_selection(self):
        for trial in range(8):
            w = _open()
            try:
                w._select_tool_by_name("Vigenère")
                now = w.minimumSizeHint().width()
                _env.pump(300)
                self.assertEqual(now, w.minimumSizeHint().width(), f"deneme {trial}")
            finally:
                _env.close_window(w)

    def test_minimum_constant_with_stale_badge_and_new_step(self):
        """Bayat rozeti ("Yazarken" kapalı + girdi değişti) asgari genişliği değiştirmez; adım
        eklenince (rozet kalkar) asgari aynı turda kesindir."""
        for trial in range(5):
            w = _open()
            try:
                w._select_tool_by_name("Vigenère")
                _env.pump(100)
                tool_min = w.minimumSizeHint().width()
                w.input.setPlainText("attack at dawn")
                _env.pump(300)
                self.assertTrue(w.out_box.header.badge_text(), f"deneme {trial}")
                self.assertEqual(w.minimumSizeHint().width(), tool_min, f"deneme {trial}")
                w._add_to_recipe("ROT13", as_child=False)
                seq = [w.minimumSizeHint().width()]
                for ms in (0, 0, 0, 5, 50, 300):
                    _env.pump(ms)
                    seq.append(w.minimumSizeHint().width())
                self.assertEqual(len(set(seq)), 1, f"deneme {trial}: {seq}")
            finally:
                _env.close_window(w)

    def aes_error(self, size):
        w = _open(size)
        self.addCleanup(_env.close_window, w)
        w._select_tool_by_name("AES")
        w.input.setPlainText("attack at dawn")
        _env.pump(50)
        w.params.set_values({"key": "short", "direction": "Encrypt"})
        w.run_op()
        _env.pump(200)
        self.assertTrue(w.error_band.isVisible())
        return w

    def test_aes_cbc_without_scrolling_while_band_is_shown(self):
        w = self.aes_error((1680, 1040))
        sc = w.param_scroll
        self.assertFalse(sc.verticalScrollBar().isVisible())
        self.assertEqual(sc.height(), sc.content_height())

    def test_marked_field_visible_at_1000x650(self):
        from PySide6.QtCore import QPoint, QRect
        w = self.aes_error((1000, 650))
        vp = w.param_scroll.viewport()
        f = w.params._widgets["key"][1]
        r = QRect(f.mapTo(vp, QPoint(0, 0)), f.size())
        self.assertTrue(vp.rect().contains(r), (vp.rect(), r))

    def test_narrow_strip_titles_keep_their_owner(self):
        w = _open((1000, 650))
        self.addCleanup(_env.close_window, w)
        w.input.setPlainText("attack at dawn")
        w._add_to_recipe("ROT13", as_child=False)
        w._add_to_recipe("Atbash", as_child=True)
        _env.pump(300)
        self.assertIn("ROT13", w.in_box.shown_title())
        self.assertIn("Atbash", w.out_box.shown_title())
        self.assertTrue(w.in_stats.shown_text() and w.out_stats.shown_text())


if __name__ == "__main__":
    unittest.main()
