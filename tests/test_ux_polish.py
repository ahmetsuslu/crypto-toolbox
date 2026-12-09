"""UX planı Aşama 10 (cila) ve Aşama 9'un karşılaştırma penceresi: ana pencereden bağımsız parçalar.

  * gui/spiral_view.py — lejant hücrelerle aynı renk işlevinden, 1 tabanlı ipuçları, hücre boyu
    pencereye göre (22–56), sıra numarası seçeneği, "Dönüş:" etiketi
  * gui/theme.py       — set_mode / get_mode (Sistem / Açık / Koyu)
  * gui/fonts.py       — eş aralıklı yazı tipi, FontZoom (Ctrl+tekerlek)
  * gui/strings.py     — arayüz terimleri, yön gösterimi
  * gui/icons.py       — tema renginde ikonlar (Segoe Fluent → MDL2 → QStyle → yedek)
  * gui/compare.py     — CompareWindow (Yol | Parametreler | Çıktı | Uzunluk)
"""
from tests import _env

import unittest
from unittest import mock

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QFontInfo, QIcon, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QCheckBox, QLabel, QLineEdit, QPlainTextEdit

from core.ops.transform import SpiralOp
from gui import theme


def _opaque_colors(img):
    """Görüntüdeki (neredeyse) opak piksellerin renkleri."""
    out = []
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            if c.alpha() >= 250:
                out.append(c)
    return out


class _ModeReset(unittest.TestCase):
    """Zorlanmış tema kipi modül durumudur: her testten sonra sistem kipine dönülür."""

    def setUp(self):
        _env.qapp()
        theme.notifier()
        self.addCleanup(theme.set_mode, "system")


# ------------------------------------------------------------------ Spiral görünüm
class SpiralLegendTest(_ModeReset):
    def view(self, text="ABCDEFGHIJKLMNOP", **vals):
        from gui.spiral_view import SpiralView
        v = {"direction": "Encode", "cols": 0, "pad": ""}
        v.update(vals)
        sv = SpiralView(text, v)
        self.addCleanup(sv.deleteLater)
        return sv

    def cell_by_order(self, sv, n):
        from gui.spiral_view import ORDER_ROLE
        for r in range(sv.table.rowCount()):
            for c in range(sv.table.columnCount()):
                it = sv.table.item(r, c)
                if it.data(ORDER_ROLE) == n:
                    return it
        self.fail(f"sıra #{n} hücresi yok")

    def test_spiral_color_is_the_cell_gradient(self):
        from gui.spiral_view import spiral_color
        self.assertEqual(spiral_color(0).name(), QColor.fromHsvF(0.0, 0.45, 1.0).name())
        self.assertEqual(spiral_color(1).name(), QColor.fromHsvF(0.62, 0.45, 1.0).name())
        self.assertEqual(spiral_color(0.5).name(), QColor.fromHsvF(0.31, 0.45, 1.0).name())
        self.assertEqual(spiral_color(-3).name(), spiral_color(0).name())      # sınırlanır
        self.assertEqual(spiral_color(7).name(), spiral_color(1).name())

    def test_legend_end_pixels_equal_first_and_last_cell(self):
        for spin in ("Saat yönü (⟳)", "Saat tersi (⟲)"):
            for direction in ("Encode", "Decode"):
                with self.subTest(spin=spin, direction=direction):
                    sv = self.view("HELLOWORLD", spin=spin, direction=direction)
                    n = len("HELLOWORLD")
                    first = self.cell_by_order(sv, 1).background().color().name()
                    last = self.cell_by_order(sv, n).background().color().name()
                    img = sv.legend_bar.pixmap().toImage()
                    self.assertFalse(img.isNull())
                    for y in (0, img.height() // 2, img.height() - 1):
                        self.assertEqual(img.pixelColor(0, y).name(), first)
                        self.assertEqual(img.pixelColor(img.width() - 1, y).name(), last)

    def test_legend_pixmap_function_and_end_labels(self):
        from gui.spiral_view import legend_pixmap, spiral_color, LEGEND_ENDS
        self.assertEqual(LEGEND_ENDS, ("ilk", "son"))
        pm = legend_pixmap(200, 18, dpr=1.0)
        img = pm.toImage()
        self.assertEqual((img.width(), img.height()), (200, 18))
        self.assertEqual(img.pixelColor(0, 9).name(), spiral_color(0).name())
        self.assertEqual(img.pixelColor(199, 9).name(), spiral_color(1).name())
        # ortası da aynı işlevden: x=100 ≈ t=0.5
        mid = img.pixelColor(100, 1)
        ref = spiral_color(99.5 / 199)
        for a, b in ((mid.red(), ref.red()), (mid.green(), ref.green()), (mid.blue(), ref.blue())):
            self.assertLessEqual(abs(a - b), 3)
        # uçlarda "ilk" / "son" yazısı çizilir: uç bölgelerde gradyandan farklı (yazı) pikseller var
        plain = QColor(spiral_color(0)).name()
        left_text = {img.pixelColor(x, y).name() for x in range(4, 40) for y in range(18)}
        self.assertGreater(len(left_text - {plain}), 5)
        sv = self.view()
        self.assertIn("ilk", sv.legend_bar.toolTip())
        self.assertIn("son", sv.legend_bar.toolTip())

    def test_tooltips_are_one_based(self):
        sv = self.view("ABCDEFGHIJ")        # 4 satır × 3 sütun: iki boş hücre
        self.assertEqual((sv.table.rowCount(), sv.table.columnCount()), (4, 3))
        tip = sv.table.item(0, 0).toolTip()
        self.assertIn("satır 1, sütun 1", tip)
        self.assertIn("satır-majör #1", tip)
        self.assertIn("spiral okuma #1", self.cell_by_order(sv, 1).toolTip())
        self.assertIn("spiral okuma #10", self.cell_by_order(sv, 10).toolTip())
        self.assertIn("satır-majör #10", sv.table.item(3, 0).toolTip())
        empty = sv.table.item(3, 2)
        self.assertIn("satır 4, sütun 3", empty.toolTip())
        self.assertIn("boş", empty.toolTip())
        for r in range(sv.table.rowCount()):
            for c in range(sv.table.columnCount()):
                t = sv.table.item(r, c).toolTip()
                self.assertNotIn("#0", t)
                self.assertNotIn("satır 0", t)
                self.assertNotIn("sütun 0", t)

    def test_cell_size_follows_window_and_is_clamped(self):
        from gui.spiral_view import CELL_MIN, CELL_MAX
        self.assertEqual((CELL_MIN, CELL_MAX), (22, 56))
        big = self.view("A" * 196, cols=14)          # 14×14
        _env.show_hidden(big, 50)
        big.resize(420, 520)
        _env.pump(60)
        self.assertEqual(big.cell_size(), 22, "küçük pencerede alt sınır")
        small = self.view("ABCDEFGHI")               # 3×3
        _env.show_hidden(small, 50)
        small.resize(1400, 1300)
        _env.pump(60)
        self.assertEqual(small.cell_size(), 56, "büyük pencerede üst sınır")
        self.assertEqual(small.table.columnWidth(0), 56)
        self.assertEqual(small.table.rowHeight(2), 56)
        big.resize(1000, 1000)
        _env.pump(60)
        vs = big.table.maximumViewportSize()
        expect = max(22, min(56, min(vs.width() // 14, vs.height() // 14)))
        self.assertEqual(big.cell_size(), expect)
        self.assertTrue(22 <= big.cell_size() <= 56)
        self.assertEqual(big.table.columnWidth(13), expect)
        self.assertEqual(big.table.rowHeight(13), expect)

    def test_cell_font_is_proportional(self):
        sv = self.view("ABCDEFGHI")
        _env.show_hidden(sv, 50)
        sv.resize(300, 420)
        _env.pump(60)
        small_cell, small_px = sv.cell_size(), sv.cell_font().pixelSize()
        sv.resize(1400, 1300)
        _env.pump(60)
        big_cell, big_px = sv.cell_size(), sv.cell_font().pixelSize()
        self.assertGreater(big_cell, small_cell)
        self.assertGreater(big_px, small_px)
        self.assertAlmostEqual(big_px / big_cell, small_px / small_cell, delta=0.08)
        self.assertTrue(QFontInfo(sv.cell_font()).fixedPitch())

    def test_order_numbers_option(self):
        from gui.spiral_view import ORDER_ROLE
        sv = self.view("ABCDEFGHI")
        self.assertIsInstance(sv.order_chk, QCheckBox)
        self.assertEqual(sv.order_chk.text(), "Sıra numaralarını göster")
        self.assertFalse(sv.order_chk.isChecked())
        _env.show_hidden(sv, 50)
        sv.resize(700, 760)
        _env.pump(60)
        orders = sorted(sv.table.item(r, c).data(ORDER_ROLE) for r in range(3) for c in range(3))
        self.assertEqual(orders, list(range(1, 10)))
        before = sv.table.viewport().grab().toImage()
        sv.order_chk.setChecked(True)
        _env.pump(60)
        self.assertTrue(sv.show_order())
        after = sv.table.viewport().grab().toImage()
        self.assertNotEqual(before, after, "sıra numaraları çizilmeli")
        # hücre metni değişmez (yalnız görünüm)
        self.assertEqual(sv.table.item(0, 0).text(), "A")
        sv.order_chk.setChecked(False)
        _env.pump(60)
        self.assertEqual(sv.table.viewport().grab().toImage(), before)

    def _bottom_band(self, sv, item):
        """Hücrenin alt bandındaki (karakterin çizilmediği bölge) koyu yazı piksellerinin konumları."""
        img = sv.table.viewport().grab().toImage()
        r = sv.table.visualItemRect(item)
        y0 = r.top() + int(r.height() * 0.74)
        out = set()
        for y in range(y0, r.bottom() - 1):
            for x in range(r.left() + 2, r.right() - 2):
                if img.pixelColor(x, y).lightness() < 110:
                    out.add((x - r.left(), y - r.top()))
        return out

    def test_order_number_is_drawn_under_the_character(self):
        """Sıra numarası hücrenin alt bandına GERÇEKTEN çizilir (yalnız karakterin üste kayması değil)
        ve her hücrede kendi numarasıdır."""
        sv = self.view("ABCDEFGHI")
        _env.show_hidden(sv, 50)
        sv.resize(700, 760)
        _env.pump(60)
        self.assertGreaterEqual(sv.cell_size(), 40)
        first, ninth = self.cell_by_order(sv, 1), self.cell_by_order(sv, 9)
        self.assertEqual(self._bottom_band(sv, first), set(), "kapalıyken alt bant boş")
        sv.order_chk.setChecked(True)
        _env.pump(60)
        one, nine = self._bottom_band(sv, first), self._bottom_band(sv, ninth)
        self.assertGreater(len(one), 4, "'1' alt banda çizilmeli")
        self.assertGreater(len(nine), 4, "'9' alt banda çizilmeli")
        self.assertNotEqual(one, nine, "her hücre kendi sıra numarasını gösterir")

    def test_empty_text_keeps_cell_size_in_range(self):
        from gui.spiral_view import CELL_MIN, CELL_MAX
        sv = self.view("")
        self.assertEqual((sv.table.rowCount(), sv.table.columnCount()), (0, 1))
        self.assertTrue(CELL_MIN <= sv.cell_size() <= CELL_MAX)
        _env.show_hidden(sv, 50)
        sv.resize(900, 900)
        _env.pump(40)
        self.assertEqual(sv.cell_size(), CELL_MIN)
        self.assertEqual(sv.rm.toPlainText(), "")

    def test_legend_pixmap_honours_device_pixel_ratio(self):
        from gui.spiral_view import legend_pixmap, spiral_color
        for dpr in (1.0, 1.5, 2.0):
            with self.subTest(dpr=dpr):
                pm = legend_pixmap(200, 18, dpr=dpr)
                self.assertAlmostEqual(pm.devicePixelRatio(), dpr)
                img = pm.toImage()
                self.assertEqual((img.width(), img.height()), (round(200 * dpr), round(18 * dpr)))
                self.assertEqual((round(pm.deviceIndependentSize().width()),
                                  round(pm.deviceIndependentSize().height())), (200, 18))
                for y in (0, img.height() // 2, img.height() - 1):
                    self.assertEqual(img.pixelColor(0, y).name(), spiral_color(0).name())
                    self.assertEqual(img.pixelColor(img.width() - 1, y).name(), spiral_color(1).name())
        # varsayılan: uygulamanın oranı; pencere etiketin oranında çizer
        self.assertAlmostEqual(legend_pixmap().devicePixelRatio(), _env.qapp().devicePixelRatio())
        sv = self.view()
        _env.show_hidden(sv, 30)
        self.assertAlmostEqual(sv.legend_bar.pixmap().devicePixelRatio(),
                               sv.legend_bar.devicePixelRatioF())

    def test_spin_label_is_donus(self):
        sv = self.view()
        texts = [lbl.text() for lbl in sv.findChildren(QLabel)]
        self.assertIn("Dönüş:", texts)
        self.assertNotIn("Yön:", texts)
        self.assertIs(sv.spin_label.buddy(), sv.spin_pick)

    def test_info_uses_direction_label(self):
        self.assertIn("Şifrele (Encode)", self.view(direction="Encode").info.text())
        self.assertIn("Çöz (Decode)", self.view(direction="Decode").info.text())

    def test_contents_unchanged_for_encode_and_decode(self):
        op = SpiralOp()
        for direction in ("Encode", "Decode"):
            for spin in ("Saat yönü (⟳)", "Saat tersi (⟲)"):
                with self.subTest(direction=direction, spin=spin):
                    vals = {"direction": direction, "spin": spin, "cols": 0, "pad": ""}
                    sv = self.view("attack at dawn", **vals)
                    out = op.run("attack at dawn", vals)
                    if direction == "Encode":
                        self.assertEqual(sv.sp.toPlainText(), out)
                    else:
                        self.assertEqual(sv.rm.toPlainText(), out)

    def test_dark_theme_text_contrast(self):
        """Koyu (ve açık) temada hücre yazısı, lejant yazısı ve boş hücre ≥ 4.5:1 / temadan."""
        from gui.spiral_view import _CELL_TEXT, spiral_color
        for mode in ("dark", "light"):
            with self.subTest(mode=mode):
                theme.set_mode(mode)
                sv = self.view("ABCDEFGHIJ")
                for r in range(sv.table.rowCount()):
                    for c in range(sv.table.columnCount()):
                        it = sv.table.item(r, c)
                        bg = it.background().color()
                        if it.text():
                            self.assertGreaterEqual(theme.contrast(it.foreground().color(), bg), 4.5)
                        else:
                            self.assertEqual(bg.name(), theme.css("readonly_bg"))
                for t in (0.0, 1.0):
                    self.assertGreaterEqual(theme.contrast(_CELL_TEXT, spiral_color(t)), 4.5)
                # açıklama etiketleri sabit renk taşımaz (temanın metin rengi)
                for lbl in sv.findChildren(QLabel):
                    self.assertNotIn("color:", lbl.styleSheet())

    def test_theme_change_repaints_empty_cells(self):
        sv = self.view("ABCDEFGHIJ")                 # (3, 2) boş
        theme.set_mode("dark")
        self.assertEqual(sv.table.item(3, 2).background().color().name(), theme.DARK_BG["readonly_bg"])
        theme.set_mode("light")
        self.assertEqual(sv.table.item(3, 2).background().color().name(), theme.LIGHT_BG["readonly_bg"])

    def test_read_boxes_use_mono_font(self):
        from gui import fonts
        sv = self.view()
        self.assertEqual(sv.rm.font().family(), fonts.mono_family())
        self.assertAlmostEqual(sv.sp.font().pointSizeF(), fonts.DEFAULT_PT)


# ------------------------------------------------------------------ Tema kipi
class ThemeModeTest(_ModeReset):
    def listen(self, cb):
        """``changed``'e yalnız bu alıcıyı bağlar ve temizlikte YALNIZ onu koparır (tekil notifier'a
        bağlı pencerelerin alıcıları korunur)."""
        theme.notifier().changed.connect(cb)
        self.addCleanup(theme.notifier().changed.disconnect, cb)

    def test_listener_cleanup_keeps_other_receivers(self):
        """Testin kendi alıcısını koparması, aynı süreçteki bir pencerenin tema bağlantısını koparmaz."""
        from gui.spiral_view import SpiralView
        sv = SpiralView("ABCDEFGHIJ", {"direction": "Decode", "cols": 0, "pad": ""})
        self.addCleanup(sv.deleteLater)
        cb = lambda: None
        theme.notifier().changed.connect(cb)
        theme.notifier().changed.disconnect(cb)
        theme.set_mode("dark")
        self.assertEqual(sv.table.item(3, 2).background().color().name(), theme.DARK_BG["readonly_bg"])

    def test_platform_signal_is_not_doubled(self):
        """Platform renk düzeni değişimini kendisi bildirirse (colorSchemeChanged → changed)
        set_mode ikinci bir 'changed' yaymaz: her kip geçişinde TAM bir kez."""
        n = theme.notifier()
        hints = mock.Mock(spec=["setColorScheme", "unsetColorScheme", "colorScheme"])
        hints.setColorScheme.side_effect = lambda *_a: n.changed.emit()
        hints.unsetColorScheme.side_effect = lambda *_a: n.changed.emit()
        hints.colorScheme.return_value = Qt.ColorScheme.Light    # yaşayan alıcılar is_dark() sorabilir
        app = mock.Mock()
        app.styleHints.return_value = hints
        got = []
        self.listen(lambda: got.append(1))
        with mock.patch.object(theme.QGuiApplication, "instance", return_value=app):
            for i, m in enumerate(("dark", "light", "system"), 1):
                theme.set_mode(m)
                self.assertEqual(len(got), i, f"{m}: tek 'changed' beklenir")
        # platform bildirmezse set_mode kendisi tek kez yayar
        hints.setColorScheme.side_effect = None
        with mock.patch.object(theme.QGuiApplication, "instance", return_value=app):
            theme.set_mode("dark")
        self.assertEqual(len(got), 4)

    def test_default_mode_is_system(self):
        self.assertEqual(theme.get_mode(), "system")
        self.assertEqual(theme.MODES, ("system", "light", "dark"))

    def test_dark_forces_dark_roles_and_emits(self):
        got = []
        self.listen(lambda: got.append(1))
        theme.set_mode("dark")
        self.assertEqual(theme.get_mode(), "dark")
        self.assertTrue(theme.is_dark())
        self.assertEqual(theme.mode(), "dark")
        self.assertEqual(theme.css("ok"), theme.DARK["ok"])
        self.assertEqual(theme.color("readonly_bg").name(), theme.DARK_BG["readonly_bg"])
        self.assertEqual(len(got), 1, "kip değişimi tek bir 'changed' yaymalı")
        theme.set_mode("light")
        self.assertFalse(theme.is_dark())
        self.assertEqual(theme.css("ok"), theme.LIGHT["ok"])
        self.assertEqual(len(got), 2)

    def test_system_restores_detection(self):
        theme.set_mode("dark")
        got = []
        self.listen(lambda: got.append(1))
        theme.set_mode("system")
        self.assertEqual(theme.get_mode(), "system")
        # offscreen: sistem renk düzeni bildirmez → palet zeminine bakılır (Fusion açık)
        self.assertFalse(theme.is_dark())
        self.assertEqual(got, [1])

    def test_unknown_mode_is_an_error(self):
        with self.assertRaises(ValueError):
            theme.set_mode("sepia")
        self.assertEqual(theme.get_mode(), "system")

    def test_uses_style_hints_when_available(self):
        hints = mock.Mock(spec=["setColorScheme", "unsetColorScheme", "colorScheme"])
        hints.colorScheme.return_value = Qt.ColorScheme.Light    # yaşayan alıcılar is_dark() sorabilir
        app = mock.Mock()
        app.styleHints.return_value = hints
        with mock.patch.object(theme.QGuiApplication, "instance", return_value=app):
            theme.set_mode("dark")
            hints.setColorScheme.assert_called_with(Qt.ColorScheme.Dark)
            theme.set_mode("light")
            hints.setColorScheme.assert_called_with(Qt.ColorScheme.Light)
            theme.set_mode("system")
            hints.unsetColorScheme.assert_called_once_with()

    def test_without_set_color_scheme_only_roles_are_forced(self):
        hints = mock.Mock(spec=["colorScheme"])           # Qt < 6.8: setColorScheme yok
        hints.colorScheme.return_value = Qt.ColorScheme.Light
        app = mock.Mock()
        app.styleHints.return_value = hints
        with mock.patch.object(theme.QGuiApplication, "instance", return_value=app):
            theme.set_mode("dark")                         # istisna atmamalı
            self.assertTrue(theme.is_dark(), "zorlanmış kip sistemin bildirdiğinden önce gelir")
            theme.set_mode("system")
            self.assertFalse(theme.is_dark())


# ------------------------------------------------------------------ Yazı tipi
class FontsTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()

    def test_constants(self):
        from gui import fonts
        self.assertEqual((fonts.DEFAULT_PT, fonts.MIN_PT, fonts.MAX_PT), (10.5, 7, 28))

    def test_mono_font_prefers_cascadia_then_consolas(self):
        from gui import fonts
        f = fonts.mono_font()
        self.assertTrue(QFontInfo(f).fixedPitch())
        self.assertAlmostEqual(f.pointSizeF(), 10.5)
        self.assertAlmostEqual(fonts.mono_font(14).pointSizeF(), 14)
        fams = fonts.QFontDatabase.families()
        if "Cascadia Mono" in fams:
            self.assertEqual(f.family(), "Cascadia Mono")
        with mock.patch.object(fonts.QFontDatabase, "families", return_value=["Consolas", "Arial"]):
            self.assertEqual(fonts.mono_font().family(), "Consolas")
        others = [f for f in fams if not f.startswith(("Cascadia Mono", "Consolas"))]
        with mock.patch.object(fonts.QFontDatabase, "families", return_value=others):
            fb = fonts.mono_font()
            self.assertNotIn(fb.family(), ("Cascadia Mono", "Consolas"))
            self.assertTrue(QFontInfo(fb).fixedPitch(), "sistem eş aralıklısı")

    def boxes(self, n=3):
        from shiboken6 import isValid
        out = []
        for _ in range(n):
            e = QPlainTextEdit()
            self.addCleanup(lambda e=e: isValid(e) and e.deleteLater())
            out.append(e)
        return out

    def test_zoom_changes_all_boxes_together_and_clamps(self):
        from gui.fonts import FontZoom
        a, b, c = self.boxes()
        z = FontZoom([a, b, c])
        got = []
        z.changed.connect(got.append)
        for w in (a, b, c):
            self.assertAlmostEqual(w.font().pointSizeF(), 10.5)
        z.zoom_in()
        self.assertAlmostEqual(z.pt(), 11.5)
        for w in (a, b, c):
            self.assertAlmostEqual(w.font().pointSizeF(), 11.5)
        z.zoom_out(); z.zoom_out()
        self.assertAlmostEqual(z.pt(), 9.5)
        self.assertEqual(got, [11.5, 10.5, 9.5])
        z.set_pt(100)
        self.assertEqual(z.pt(), 28)
        z.zoom_in()
        self.assertEqual(z.pt(), 28)
        z.set_pt(1)
        self.assertEqual(z.pt(), 7)
        n = len(got)
        z.zoom_out()                               # sınırda: değişim yok, sinyal yok
        self.assertEqual(len(got), n)
        z.reset()
        self.assertAlmostEqual(z.pt(), 10.5)
        for w in (a, b, c):
            self.assertAlmostEqual(w.font().pointSizeF(), 10.5)

    def test_initial_pt_and_add(self):
        from gui.fonts import FontZoom
        a, b = self.boxes(2)
        z = FontZoom([a], pt=13)
        self.assertAlmostEqual(a.font().pointSizeF(), 13)
        line = QLineEdit()
        self.addCleanup(line.deleteLater)
        z.add(b); z.add(line); z.add(b)            # ikinci ekleme yok sayılır
        self.assertEqual(len(z.widgets()), 3)
        self.assertAlmostEqual(line.font().pointSizeF(), 13)
        z.zoom_in()
        self.assertAlmostEqual(line.font().pointSizeF(), 14)

    def test_deleted_widget_does_not_break_zoom(self):
        from gui.fonts import FontZoom
        a, b = self.boxes(2)
        z = FontZoom([a, b])
        a.deleteLater()
        _env.pump(20)
        z.zoom_in()                                # istisna atmamalı
        self.assertAlmostEqual(b.font().pointSizeF(), 11.5)
        self.assertEqual(len(z.widgets()), 1)

    def wheel(self, target, dy, ctrl=True):
        pos = QPointF(10, 10)
        ev = QWheelEvent(pos, target.mapToGlobal(pos), QPoint(0, 0), QPoint(0, dy), Qt.NoButton,
                         Qt.ControlModifier if ctrl else Qt.NoModifier, Qt.NoScrollPhase, False)
        from PySide6.QtWidgets import QApplication
        QApplication.sendEvent(target, ev)
        return ev

    def test_ctrl_wheel_applies_once(self):
        from gui.fonts import FontZoom
        a, b, c = self.boxes()
        a.setReadOnly(True)                        # QPlainTextEdit kendi Ctrl+tekerlek yakınlaştırmasını
        a.setPlainText("attack at dawn\n" * 5)    # yalnız salt-okunurda yapar: çift uygulanmamalı
        z = FontZoom([a, b, c])
        _env.show_hidden(a, 30)
        got = []
        z.changed.connect(got.append)
        self.wheel(a.viewport(), 120)
        self.assertEqual(got, [11.5])
        for w in (a, b, c):
            self.assertAlmostEqual(w.font().pointSizeF(), 11.5)
        self.wheel(b.viewport(), -120)
        self.assertEqual(got, [11.5, 10.5])
        # yüksek çözünürlüklü tekerlek: yarım adımlar birikir
        self.wheel(c.viewport(), 60)
        self.assertEqual(len(got), 2)
        self.wheel(c.viewport(), 60)
        self.assertEqual(got[-1], 11.5)
        a.close()

    def test_plain_wheel_still_scrolls(self):
        from gui.fonts import FontZoom
        (a,) = self.boxes(1)
        a.setPlainText("\n".join(f"satır {i}" for i in range(400)))
        a.resize(300, 200)
        z = FontZoom([a])
        _env.show_hidden(a, 50)
        self.assertEqual(a.verticalScrollBar().value(), 0)
        self.wheel(a.viewport(), -120, ctrl=False)
        _env.pump(20)
        self.assertGreater(a.verticalScrollBar().value(), 0, "Ctrl'siz tekerlek kaydırmalı")
        self.assertAlmostEqual(z.pt(), 10.5)
        a.close()


# ------------------------------------------------------------------ Terimler
class StringsTest(unittest.TestCase):
    def test_terms(self):
        from gui import strings as S
        self.assertEqual(S.PANO, "Pano")
        self.assertEqual(S.GENEL_ANAHTAR, "Genel anahtar")
        self.assertEqual(S.KOPYALANDI, "kopyalandı")
        self.assertEqual((S.ADIM, S.ALT_ADIM, S.UST_ADIM), ("adım", "alt adım", "üst adım"))
        self.assertEqual(S.DERINLIK, "derinlik")
        self.assertEqual(S.ADAY, "aday")

    def test_no_retired_terms(self):
        from gui import strings as S
        values = [v for k, v in vars(S).items() if k.isupper() and isinstance(v, str)]
        self.assertTrue(values)
        for old in S.RETIRED:
            for v in values:
                self.assertNotIn(old.lower(), v.lower())
        self.assertIn("safha", S.RETIRED)
        self.assertIn("olası çözüm", S.RETIRED)
        self.assertIn("Gen.anahtar", S.RETIRED)

    def test_direction_label(self):
        from gui.strings import direction_label, direction_value
        self.assertEqual(direction_label("Decode"), "Çöz (Decode)")
        self.assertEqual(direction_label("Encode"), "Şifrele (Encode)")
        self.assertEqual(direction_label("Decrypt"), "Çöz (Decrypt)")
        self.assertEqual(direction_label("Encrypt"), "Şifrele (Encrypt)")
        self.assertEqual(direction_label("Saat tersi"), "Saat tersi")     # bilinmeyen: aynen
        self.assertEqual(direction_label(None), "")
        for v in ("Decode", "Encode", "Decrypt", "Encrypt", "Başka"):
            self.assertEqual(direction_value(direction_label(v)), v)


# ------------------------------------------------------------------ İkonlar
class IconsTest(_ModeReset):
    def test_every_name_gives_a_non_empty_icon_in_both_themes(self):
        from gui import icons
        self.assertEqual(set(icons.NAMES), {"copy", "delete", "up", "down", "refresh", "link", "unlink",
                                            "pin", "search", "close", "undo", "redo", "add"})
        for mode in ("light", "dark"):
            theme.set_mode(mode)
            for name in icons.NAMES:
                with self.subTest(mode=mode, name=name):
                    ic = icons.icon(name)
                    self.assertIsInstance(ic, QIcon)
                    self.assertFalse(ic.isNull())
                    img = ic.pixmap(24, 24).toImage()
                    self.assertFalse(img.isNull())
                    self.assertTrue(_opaque_colors(img), "ikon boş çizilmemeli")

    def test_glyph_icons_follow_theme_text_colour(self):
        from gui import icons
        for mode in ("light", "dark"):
            theme.set_mode(mode)
            want = QColor(theme.TEXT[mode])
            for name in icons.NAMES:
                if icons.icon_source(name) not in icons.GLYPH_FAMILIES:
                    continue
                with self.subTest(mode=mode, name=name):
                    cols = _opaque_colors(icons.icon(name).pixmap(32, 32).toImage())
                    self.assertTrue(cols)
                    for c in cols[:50]:
                        self.assertEqual(c.rgb() & 0xFFFFFF, want.rgb() & 0xFFFFFF)

    def test_new_call_after_theme_change_has_new_colour(self):
        from gui import icons
        if icons.icon_source("copy") not in icons.GLYPH_FAMILIES:
            self.skipTest("yazı tipi ikonu yok")
        theme.set_mode("light")
        light = icons.icon("copy").pixmap(24, 24).toImage()
        theme.set_mode("dark")
        dark = icons.icon("copy").pixmap(24, 24).toImage()
        self.assertNotEqual(light, dark)

    def test_source_order(self):
        from gui import icons
        fams = icons.QFontDatabase.families()
        if "Segoe Fluent Icons" in fams:
            self.assertEqual(icons.icon_source("copy"), "Segoe Fluent Icons")
        with mock.patch.object(icons, "GLYPH_FAMILIES", ("Segoe MDL2 Assets",)):
            icons.clear_cache()
            if "Segoe MDL2 Assets" in fams:
                self.assertEqual(icons.icon_source("delete"), "Segoe MDL2 Assets")
        with mock.patch.object(icons, "GLYPH_FAMILIES", ()):
            icons.clear_cache()
            for name in icons.NAMES:
                with self.subTest(level="style", name=name):
                    self.assertEqual(icons.icon_source(name), "style")
                    self.assertFalse(icons.icon(name).isNull())
            with mock.patch.object(icons, "_style_icon", return_value=QIcon()):
                icons.clear_cache()
                for name in icons.NAMES:
                    with self.subTest(level="fallback", name=name):
                        self.assertEqual(icons.icon_source(name), "fallback")
                        ic = icons.icon(name)
                        self.assertFalse(ic.isNull())
                        self.assertTrue(_opaque_colors(ic.pixmap(24, 24).toImage()))
        icons.clear_cache()

    def test_unknown_name_is_an_error(self):
        from gui import icons
        with self.assertRaises(KeyError):
            icons.icon("yok-boyle-bir-ikon")


# ------------------------------------------------------------------ Karşılaştır penceresi
def _rows():
    return [
        {"path": "ROT13", "params": "", "output": "x" * 100, "node_id": 1},
        {"path": "ROT13 › Atbash", "params": "", "output": "attack at", "node_id": 2},
        {"path": "ROT13 › Vigenère", "params": "key=LEMON", "output": "attack at!", "node_id": 3},
    ]


class CompareWindowTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()

    def make(self, rows=None, **kw):
        from gui.compare import CompareWindow
        w = CompareWindow(_rows() if rows is None else rows, **kw)
        self.addCleanup(w.deleteLater)
        return w

    def column(self, w, col):
        return [w.tree.topLevelItem(i).text(col) for i in range(w.tree.topLevelItemCount())]

    def test_columns_title_and_initial_order(self):
        from PySide6.QtWidgets import QDialog
        w = self.make()
        self.assertIsInstance(w, QDialog)
        self.assertFalse(w.isModal())
        self.assertEqual(w.windowTitle(), "Karşılaştır")
        self.assertEqual(self.make(title="Kardeşleri karşılaştır").windowTitle(), "Kardeşleri karşılaştır")
        hdr = w.tree.headerItem()
        self.assertEqual([hdr.text(i) for i in range(4)], ["Yol", "Parametreler", "Çıktı", "Uzunluk"])
        self.assertEqual(self.column(w, 0), ["ROT13", "ROT13 › Atbash", "ROT13 › Vigenère"])
        self.assertEqual(self.column(w, 3), ["100", "9", "10"])
        self.assertEqual(self.column(w, 1), ["", "", "key=LEMON"])

    def test_length_sorts_numerically(self):
        w = self.make()
        self.assertTrue(w.tree.isSortingEnabled())
        w.tree.sortItems(3, Qt.AscendingOrder)
        self.assertEqual(self.column(w, 3), ["9", "10", "100"], "uzunluk SAYISAL sıralanmalı")
        w.tree.sortItems(3, Qt.DescendingOrder)
        self.assertEqual(self.column(w, 3), ["100", "10", "9"])
        w.tree.sortItems(0, Qt.DescendingOrder)
        self.assertEqual(self.column(w, 0), ["ROT13 › Vigenère", "ROT13 › Atbash", "ROT13"])

    def test_long_output_capped_in_cell_but_full_in_copy(self):
        from gui.compare import CELL_LIMIT
        self.assertEqual(CELL_LIMIT, 4096)
        long = "".join(chr(ord("a") + i % 26) for i in range(10_000))
        w = self.make([{"path": "Vigenère", "params": "key=" + "K" * 91, "output": long, "node_id": "n"}])
        it = w.tree.topLevelItem(0)
        cell = it.text(2)
        self.assertTrue(cell.startswith(long[:4096]))
        self.assertNotIn(long[:4097], cell)
        self.assertIn("toplam 10 000 kr", cell)
        self.assertNotIn("…", cell)
        self.assertEqual(it.text(3), "10000")
        self.assertEqual(it.text(1), "key=" + "K" * 91, "parametre tam gösterilir")
        self.assertIn(long, it.toolTip(2), "ipucunda tam metin")
        text = w.copy_text()
        self.assertIn(long, text)
        self.assertNotIn("toplam 10 000 kr", text)
        lines = text.split("\n")
        self.assertEqual(lines[0], "Yol\tParametreler\tÇıktı\tUzunluk")
        self.assertEqual(lines[1].split("\t"), ["Vigenère", "key=" + "K" * 91, long, "10000"])

    def test_copy_all_button_puts_full_text_on_clipboard(self):
        from gui import compare
        w = self.make()
        w.tree.sortItems(3, Qt.AscendingOrder)
        board = mock.Mock()
        with mock.patch.object(compare.QApplication, "clipboard", return_value=board):
            w.copy_btn.click()
        board.setText.assert_called_once()
        sent = board.setText.call_args[0][0]
        self.assertEqual(sent, w.copy_text())
        self.assertEqual([ln.split("\t")[3] for ln in sent.split("\n")[1:]], ["9", "10", "100"],
                         "kopya görünen sırayı izler")
        self.assertIn("x" * 100, sent)
        self.assertEqual(w.copy_btn.text(), "Tümünü kopyala")
        self.assertIn("kopyalandı", w.status.text())

    def test_no_elide_and_horizontal_scroll(self):
        w = self.make([{"path": "p", "params": "", "output": "attack at dawn " * 200, "node_id": 0}])
        self.assertEqual(w.tree.textElideMode(), Qt.ElideNone)
        self.assertNotEqual(w.tree.horizontalScrollBarPolicy(), Qt.ScrollBarAlwaysOff)
        self.assertFalse(w.tree.header().stretchLastSection())
        w.resize(700, 400)
        _env.show_hidden(w, 60)
        self.assertGreater(w.tree.horizontalScrollBar().maximum(), 0, "sığmayan yatay kaydırılır")
        # Uzunluk görsel olarak Çıktı'dan önce: kaydırmadan görünür
        hdr = w.tree.header()
        self.assertEqual([hdr.logicalIndex(i) for i in range(4)], [0, 1, 3, 2])
        self.assertLessEqual(hdr.sectionViewportPosition(3) + hdr.sectionSize(3), w.tree.viewport().width())
        from gui import compare
        self.assertTrue(compare.LEN_BEFORE_OUTPUT)
        with mock.patch.object(compare, "LEN_BEFORE_OUTPUT", False):     # tek anahtarla sözleşme sırası
            plain = self.make()
        self.assertEqual([plain.tree.header().logicalIndex(i) for i in range(4)], [0, 1, 2, 3])
        from PySide6.QtGui import QFontMetrics
        from gui import fonts
        fm = QFontMetrics(fonts.mono_font())                # Çıktı sütunu eş aralıklı
        self.assertEqual(w.tree.topLevelItem(0).font(2).family(), fonts.mono_family())
        self.assertGreaterEqual(w.tree.columnWidth(2), fm.horizontalAdvance("attack at dawn " * 200) * 0.95)
        w.close()

    def dclick(self, w, pos):
        # gerçek çift tık dizisi: bas-bırak, ardından çift tık olayı (QTest.mouseDClick yalnız ikincisi)
        QTest.mouseClick(w.tree.viewport(), Qt.LeftButton, Qt.NoModifier, pos)
        QTest.mouseDClick(w.tree.viewport(), Qt.LeftButton, Qt.NoModifier, pos)

    def test_double_click_emits_node_id(self):
        node = {"op": "ROT13", "children": []}
        node["children"].append(node)                      # döngüsel sözlük de taşınabilmeli
        rows = _rows()
        rows[1]["node_id"] = node
        w = self.make(rows)
        w.resize(700, 300)
        _env.show_hidden(w, 60)
        got = []
        w.row_activated.connect(got.append)
        it = w.tree.topLevelItem(1)
        rect = w.tree.visualItemRect(it)
        self.dclick(w, rect.center())
        _env.pump(20)
        self.assertEqual(len(got), 1)
        self.assertIs(got[0], node)
        w.tree.sortItems(3, Qt.DescendingOrder)                # sıralama sonrası da doğru düğüm
        it = w.tree.topLevelItem(0)
        rect = w.tree.visualItemRect(it)
        self.dclick(w, rect.center())
        _env.pump(20)
        self.assertEqual(got[-1], 1)
        w.close()

    def test_set_rows_replaces(self):
        w = self.make()
        w.set_rows([{"path": "A", "params": "", "output": "LEMON", "node_id": 9}])
        self.assertEqual(w.tree.topLevelItemCount(), 1)
        self.assertEqual(self.column(w, 2), ["LEMON"])
        self.assertIn("1", w.status.text())
        w.set_rows([])
        self.assertEqual(w.tree.topLevelItemCount(), 0)
        self.assertEqual(w.copy_text(), "Yol\tParametreler\tÇıktı\tUzunluk")

    def test_copy_tsv_round_trips_tabs_newlines_and_quotes(self):
        """Sekme / satır sonu / çift tırnak içeren alan tırnaklanır: elektronik tablo (csv excel-tab)
        ayrıştırması satır ve sütun sayısını korur, metni kırpmadan geri verir."""
        import csv, io
        rows = [
            {"path": "a\tb", "params": 'key="LEMON"', "output": "line1\nline2\tTAB", "node_id": 1},
            {"path": "Hex", "params": "", "output": "41 42\r\n43 44\r\n", "node_id": 2},
            {"path": "ROT13", "params": "", "output": "attack at dawn", "node_id": 3},
            {"path": "Boş", "params": "", "output": "", "node_id": 4},
        ]
        w = self.make(rows)
        text = w.copy_text()
        parsed = list(csv.reader(io.StringIO(text, newline=""), dialect="excel-tab"))
        self.assertEqual(len(parsed), 1 + len(rows))
        self.assertEqual(parsed[0], ["Yol", "Parametreler", "Çıktı", "Uzunluk"])
        for got, r in zip(parsed[1:], rows):
            self.assertEqual(got, [r["path"], r["params"], r["output"], str(len(r["output"]))])
        # özel karakter içermeyen alan tırnaklanmaz (düz TSV aynen kalır)
        self.assertIn("\nROT13\t\tattack at dawn\t14", text)
        from gui.compare import tsv_line
        self.assertEqual(tsv_line(["a", 'b"c', "d\te", 5, None]), 'a\t"b""c"\t"d\te"\t5\t')

    def test_text_columns_sort_turkish_case_insensitive(self):
        rows = [{"path": p, "params": "", "output": "", "node_id": i}
                for i, p in enumerate(["Zeta", "ilk", "Çiğdem", "cam", "Dal", "adım 10", "adım 9", "Öz", "oz"])]
        w = self.make(rows)
        w.tree.sortItems(0, Qt.AscendingOrder)
        col = self.column(w, 0)
        self.assertEqual(col[:3], ["adım 9", "adım 10", "cam"], "sayılar sayı gibi, küçük harf önce değil")
        self.assertLess(col.index("cam"), col.index("Çiğdem"))
        self.assertLess(col.index("Çiğdem"), col.index("Dal"), "Ç, C ile D arasında")
        self.assertLess(col.index("oz"), col.index("Öz"))
        self.assertLess(col.index("Öz"), col.index("Zeta"))
        self.assertEqual(col[-1], "Zeta")
        w.tree.sortItems(0, Qt.DescendingOrder)
        self.assertEqual(self.column(w, 0), col[::-1])

    def test_missing_keys_are_tolerated(self):
        w = self.make([{"path": "A", "output": "abc"}])
        self.assertEqual(self.column(w, 3), ["3"])
        self.assertEqual(self.column(w, 1), [""])


if __name__ == "__main__":
    unittest.main()
