"""UX planı Aşama 1 — piksel ölçütleri gerçek "windows" platformunda (windows11 biçemi).

Pencereler ekranda gösterilmez (tests/_env.show_hidden + WA_DontShowOnScreen). Elle çalıştırma::

    $env:QT_QPA_PLATFORM = "windows"; python -m unittest discover -s tests/real -t . -p "layout_*.py" -v
"""
from tests import _env

import base64
import json
import unittest

FIXTURE = _env.ROOT / "tests" / "fixtures" / "v1240_state_windows.json"


@unittest.skipUnless(_env.REAL, "yalnız gerçek 'windows' platformunda (tests/test_real_platform.py çalıştırır)")
class MinimumWidthTest(unittest.TestCase):
    """K1 / K2: pencere 1000 px'e inebilir; Pano kapalıyken 780 px yeter."""

    def setUp(self):
        self.w = _env.make_window()
        _env.show_hidden(self.w)
        self.addCleanup(_env.close_window, self.w)

    def min_width(self):
        _env.pump(5)
        return self.w.minimumSizeHint().width()

    def test_every_tool_keeps_minimum_width_within_1000(self):
        worst = (0, "")
        for op in self.w.registry.all():
            self.w._select_tool_by_name(op.name)
            self.assertIs(self.w.current_op, op)
            m = self.min_width()
            if m > worst[0]:
                worst = (m, op.name)
        self.assertLessEqual(worst[0], 1000, f"en geniş asgari: {worst}")

    def test_spiral_selection_does_not_change_minimum(self):
        self.w._select_tool_by_name("Vigenère")
        before = self.min_width()
        self.w._select_tool_by_name("Spiral kodlama")
        _env.pump(50)
        self.assertTrue(self.w.spiral_btn.isVisible())
        self.assertEqual(self.min_width(), before)

    def test_resize_to_1000x650_and_minimum_without_pinboard(self):
        self.w.resize(1000, 650)
        _env.pump(200)
        self.assertEqual(self.w.width(), 1000)
        self.w.dock.hide()
        _env.pump(100)
        self.assertLessEqual(self.w.minimumSizeHint().width(), 780)

    def labels_min_width(self):
        """Asgari genişlik, etiketler gerçek metinlerini ve ondan da uzun (orta sütundan geniş)
        bir metni taşırken ve tek harfken ölçülür; üçü EŞİT olmalı (bu etiketler asgari
        genişliğe hiç katılmaz). Döner: (gerçek metinle, uzatılmış metinle, tek harfle)."""
        w = self.w
        _env.pump(400)                          # istatistik zamanlayıcıları
        real_w = self.min_width()
        texts = [(lbl, lbl.text()) for lbl in (w.op_title, w.op_desc, w.in_stats, w.out_stats)]
        for lbl, t in texts:
            lbl.setText(t + " · " + "attack at dawn " * 12)
        long_w = self.min_width()
        for lbl, _t in texts:
            lbl.setText("x")
        short_w = self.min_width()
        for lbl, t in texts:
            lbl.setText(t)
        return real_w, long_w, short_w

    def test_long_title_and_full_stats_do_not_raise_minimum(self):
        name = "★ Harf→rakam→büyük tamsayı→bayt (tek adım)"
        self.w.input.setPlainText("attack at dawn " * 400 + "\n1234567890")
        self.w._select_tool_by_name(name)
        _env.pump(400)
        self.assertGreater(len(self.w.in_stats.text()), 60)
        self.assertEqual(self.w.in_stats.toolTip(), self.w.in_stats.text())
        real_w, long_w, short_w = self.labels_min_width()
        self.assertEqual((real_w, long_w), (short_w, short_w),
                         "araç modu: başlık/istatistik asgariyi değiştirmemeli")
        # Adım modu: başlık kırıntı yolu metni 'Reçete › …' (UX planı Aşama 2)
        self.w.recipe_pick.setCurrentText(name)
        self.w._add_picked(as_child=False)
        _env.pump(50)
        self.assertTrue(self.w.op_title.text().startswith("Reçete › "))
        real_w, long_w, short_w = self.labels_min_width()
        self.assertEqual((real_w, long_w), (short_w, short_w),
                         "düğüm modu: başlık asgariyi değiştirmemeli")


@unittest.skipUnless(_env.REAL, "yalnız gerçek 'windows' platformunda (tests/test_real_platform.py çalıştırır)")
class ShortWindowTest(unittest.TestCase):
    """K2 (kullanılabilirlik): 1000×650'de orta sütunun kutuları asgarilerinin altına ezilmez,
    Çıktı'ya okunur yer kalır; geniş pencerede Parametreler önceki sürümdeki yüksekliği alır."""

    def open(self, size):
        self.w = _env.make_window()
        self.w.resize(*size)
        _env.show_hidden(self.w, 300)
        self.addCleanup(_env.close_window, self.w)

    def boxes(self):
        # UX planı Aşama 5: io_split iki bölme (Girdi | Parametreler + Çıktı); bölümler aynı
        return [self.w.in_box, self.w.param_box, self.w.out_box]

    def test_1000x650_boxes_keep_their_minimum(self):
        self.open((1000, 650))
        for tool in ("★ Otomatik analiz (Magic)", "OpenSSL AES (enc -pass)", "ROT13", "AES"):
            self.w._select_tool_by_name(tool)
            _env.pump(150)
            with self.subTest(tool=tool):
                for b in self.boxes():
                    self.assertGreaterEqual(b.height(), b.minimumSizeHint().height(), b.title())
                self.assertGreaterEqual(self.w.output.viewport().height(), 90)
                fm = self.w.op_desc.fontMetrics()
                self.assertLessEqual(self.w.op_desc.height(), 2 * fm.lineSpacing() + 4,
                                     "açıklama en çok iki satır")
                self.assertEqual(self.w.op_desc.toolTip(), self.w.current_op.description or "")

    def test_wide_window_gives_parameters_content_height(self):
        # UX planı Aşama 5: Parametreler sabit yükseklik (190) yerine içerik kadar yer alır
        for size in ((1280, 800), (1680, 1040)):
            with self.subTest(size=size):
                self.open(size)
                self.w._select_tool_by_name("Vigenère")
                _env.pump(100)
                sc = self.w.param_scroll
                self.assertEqual(sc.height(), min(sc.content_height(), sc.cap()),
                                 [b.height() for b in self.boxes()])
                self.assertFalse(sc.verticalScrollBar().isVisible())


@unittest.skipUnless(_env.REAL, "yalnız gerçek 'windows' platformunda (tests/test_real_platform.py çalıştırır)")
class LegacyStateTest(unittest.TestCase):
    """K3: v1.24.0'ın gerçek kaydıyla açılış — saveState sürümü aynı, Pano yerinde ve aynı
    genişlikte, yeni ana araç çubuğu görünür."""

    def setUp(self):
        from PySide6.QtCore import QByteArray
        from gui.main_window import MainWindow
        self.fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
        _env.reset_state()
        st = MainWindow._settings()
        for k, v in self.fx["bytes"].items():
            st.setValue(k, QByteArray(base64.b64decode(v)))
        for k, v in self.fx.get("text", {}).items():
            st.setValue(k, v)
        for k, v in self.fx.get("bool", {}).items():
            st.setValue(k, v)
        st.sync()
        self.w = _env.make_window(fresh=False)
        _env.show_hidden(self.w, 400)
        self.addCleanup(_env.close_window, self.w)

    def test_pinboard_area_width_and_toolbar(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QToolBar
        m = self.fx["measured"]
        self.assertEqual(int(self.w.dockWidgetArea(self.w.dock).value), m["dock_area"])
        self.assertEqual(self.w.dockWidgetArea(self.w.dock), Qt.RightDockWidgetArea)
        self.assertFalse(self.w.dock.isFloating())
        self.assertTrue(self.w.dock.isVisible())
        self.assertLessEqual(abs(self.w.dock.width() - m["dock_width"]), 4,
                             f"Pano genişliği {self.w.dock.width()} ≠ {m['dock_width']}")
        tb = self.w.findChild(QToolBar, "mainToolbar")
        self.assertIsNotNone(tb)
        self.assertTrue(tb.isVisible())
        self.assertEqual(self.w.toolBarArea(tb), Qt.TopToolBarArea)

    def test_saved_left_column_ratio_is_kept(self):
        # Kayıtlı ağaç : reçete oranına dokunulmaz (varsayılan 2 : 3 yalnız kayıt yoksa)
        a, b = self.fx["measured"]["left_split"]
        x, y = self.w.left_split.sizes()
        self.assertAlmostEqual(x / (x + y), a / (a + b), delta=0.03)


@unittest.skipUnless(_env.REAL, "yalnız gerçek 'windows' platformunda (tests/test_real_platform.py çalıştırır)")
class StretchTest(unittest.TestCase):
    """K4: pencere genişleyince sol sütun sabit kalır, fark ortaya gider."""

    def setUp(self):
        self.w = _env.make_window()
        _env.show_hidden(self.w)
        self.addCleanup(_env.close_window, self.w)

    def test_left_column_fixed_when_widening(self):
        self.w.resize(1280, 800)
        _env.pump(200)
        left, mid = self.w.main_split.sizes()
        self.w.resize(1680, 1040)
        _env.pump(200)
        left2, mid2 = self.w.main_split.sizes()
        self.assertEqual(left2, left)
        self.assertGreater(mid2, mid + 300)

    def test_first_start_fills_90_percent_of_screen(self):
        area = self.w.screen().availableGeometry()
        self.assertLessEqual(abs(self.w.width() - int(area.width() * 0.9)), 2)
        self.assertLessEqual(abs(self.w.height() - int(area.height() * 0.9)), 2)
        self.assertTrue(area.contains(self.w.frameGeometry().center()))


if __name__ == "__main__":
    unittest.main()
