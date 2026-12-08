"""gui/section.py piksel ölçütleri gerçek "windows" platformunda (windows11 biçemi, Segoe UI)."""
from tests import _env

import unittest

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QHBoxLayout, QPlainTextEdit, QToolButton, QVBoxLayout, QWidget

FULL = ("11 karakter  ·  10 harf  ·  0 rakam  ·  1 boşluk  ·  1 satır  ·  "
        "8 benzersiz  ·  en sık: 'l' ×3")
SIX = ("BÜYÜK", "küçük", "Boşlukları sil", "Pano'ya", "Girdiyi temizle", "Kopyala")


@unittest.skipUnless(_env.REAL, "yalnız gerçek 'windows' platformunda (tests/test_real_platform.py çalıştırır)")
class SectionRealLayoutTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        from gui.section import ErrorBand, FindBar, SectionHeader
        self.host = QWidget()
        lay = QVBoxLayout(self.host)
        self.hdr = SectionHeader("Girdi")
        self.acts = [QAction(t, self.hdr) for t in SIX]
        self.buttons = [self.hdr.add_action(a) for a in self.acts]
        self.hdr.stats.set_stats(FULL)
        self.band = ErrorBand()
        self.out = QPlainTextEdit()
        self.bar = FindBar(self.out)
        for w in (self.hdr, self.band, self.bar, self.out):
            lay.addWidget(w)
        self.host.resize(900, 500)
        _env.show_hidden(self.host)
        self.addCleanup(self._close)

    def _close(self):
        self.host.close()
        self.host.deleteLater()
        _env.pump(5)

    def test_buttons_at_least_24px(self):
        for b in self.buttons:
            self.assertGreaterEqual(b.height(), 24, b.text())
        self.bar.open()
        _env.pump(30)
        for b in (self.bar.prev_btn, self.bar.next_btn, self.bar.close_btn):
            self.assertGreaterEqual(b.height(), 24)
        self.band.show_error("x")
        _env.pump(30)
        self.assertGreaterEqual(self.band.copy_btn.height(), 24)

    def test_stats_label_and_header_do_not_force_width(self):
        self.assertLessEqual(self.hdr.stats.minimumSizeHint().width(), 40)
        self.assertLessEqual(self.hdr.minimumSizeHint().width(), 200)

    def test_six_actions_overflow_at_150px(self):
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        from gui.section import SectionHeader
        hdr = SectionHeader("Girdi")
        acts = [QAction(t, hdr) for t in SIX]
        hdr.add_actions(acts)
        lay.addWidget(hdr)
        box.resize(150, 40)
        _env.show_hidden(box)
        self.addCleanup(box.deleteLater)
        ext = hdr.toolbar.findChild(QToolButton, "qt_toolbar_ext_button")
        self.assertTrue(ext is not None and ext.isVisible())
        self.assertGreaterEqual(ext.height(), 20)
        shown = {a for a in acts if hdr.toolbar.widgetForAction(a).isVisible()}
        hidden = set(ext.menu().actions()) if ext.menu() else set()
        self.assertEqual(shown | (hidden & set(acts)), set(acts))
        box.close()

    def test_stats_full_when_wide_short_when_narrow(self):
        self.host.resize(1400, 500)
        _env.pump(80)
        self.assertEqual(self.hdr.stats.shown_text(), FULL)
        # eylemler tam sığar, istatistiğe kısa biçim kadar yer kalır
        fm = self.hdr.stats.fontMetrics()
        w = (self.hdr.title_label.width() + self.hdr.toolbar.sizeHint().width()
             + fm.horizontalAdvance("11 kr · 8 benzersiz") + 60)
        self.host.resize(w, 500)
        _env.pump(80)
        self.assertLess(self.hdr.stats.width(), fm.horizontalAdvance(FULL))
        self.assertEqual(self.hdr.stats.shown_text(), "11 kr · 8 benzersiz")
        # eylemler önceliklidir: hiçbir biçim sığmazsa istatistik kırpık sayı yerine boş kalır
        self.host.resize(260, 500)
        _env.pump(80)
        self.assertIn(self.hdr.stats.shown_text(), ("", "11 kr", "11 kr · 8 benzersiz"))
        self.assertEqual(self.hdr.stats.toolTip(), FULL)
        self.assertEqual(self.hdr.stats.toolTip(), FULL)

    def test_error_band_grows_to_about_six_lines(self):
        self.band.show_error("kısa")
        _env.pump(50)
        line = self.band.view.fontMetrics().lineSpacing()
        self.assertLessEqual(self.band.view.height(), 2 * line + 10)
        self.band.show_error("uzun ileti " * 800)
        _env.pump(50)
        self.assertGreaterEqual(self.band.view.height(), 5 * line)
        self.assertLessEqual(self.band.view.height(), 7 * line + 20)
        self.assertGreater(self.band.view.verticalScrollBar().maximum(), 0)


if __name__ == "__main__":
    unittest.main()
