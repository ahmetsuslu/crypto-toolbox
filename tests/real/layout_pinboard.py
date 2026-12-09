"""UX planı Aşama 9 — Pano kartlarının piksel ölçütleri gerçek "windows" platformunda (windows11 biçemi).

240 px Pano'da her kart düğmesinin sağ kenarı görünür alanın içinde, yatay kaydırma çubuğu yok,
metin satırları kutunun görünür genişliğinde (satır sonu çerçevenin altında kalmaz); az kartlı
Pano'da kart içerik boyunda; yinelenen eklemedeki vurgu açık ve koyu temada pikselde görünür.
Pencereler ekranda gösterilmez (tests/_env.show_hidden + WA_DontShowOnScreen). Elle çalıştırma::

    $env:QT_QPA_PLATFORM = "windows"; python -m unittest tests.real.layout_pinboard -v
"""
from tests import _env

import unittest

KEY91 = ("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
         "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklm")
ITEMS = [("LEMON", "örnek anahtar"), (KEY91, "91 kr anahtar"),
         ("attack at dawn", "satır 1\nsatır 2\nsatır 3\nsatır 4"), ("x", ""),
         ("yellowsubmarine " * 12, "uzun metin")]


@unittest.skipUnless(_env.REAL, "yalnız gerçek 'windows' platformunda (tests/test_real_platform.py çalıştırır)")
class PinboardDock240Test(unittest.TestCase):
    def setUp(self):
        self.w = _env.make_window()
        self.w.resize(1280, 800)
        _env.show_hidden(self.w, 300)
        self.addCleanup(_env.close_window, self.w)
        self.p = self.w.pinboard

    def fill(self, items):
        for text, note in items:
            self.p.add_item(text, note)
        _env.pump(300)

    def check_fit(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QCheckBox, QToolButton
        p = self.p
        self.assertLessEqual(self.w.dock.width(), 244, "Pano varsayılan dar genişlikte (240)")
        self.assertEqual(p.scroll.horizontalScrollBarPolicy(), Qt.ScrollBarAlwaysOff)
        self.assertFalse(p.scroll.horizontalScrollBar().isVisible())
        vp = p.scroll.viewport()
        self.assertLessEqual(p.container.width(), vp.width())
        for it in p.items:
            for w in it.findChildren(QToolButton) + it.findChildren(QCheckBox):
                with self.subTest(item=it.text[:10], widget=w.text()):
                    self.assertTrue(w.isVisible())
                    right = w.mapTo(vp, w.rect().topRight()).x()
                    self.assertLessEqual(right, vp.width() - 1, "sağ kenar görünür alanın dışında")
                    self.assertGreaterEqual(w.width(), w.sizeHint().width(), "düğme metni kırpılmış")
            for box in (it.snippet, it.note):
                with self.subTest(item=it.text[:10], box=type(box).__name__):
                    self.assertEqual(box.horizontalScrollBar().maximum(), 0)
                    right = box.mapTo(vp, box.rect().topRight()).x()
                    self.assertLessEqual(right, vp.width() - 1)
                    lay = box.document().firstBlock().layout()
                    want = box.viewport().width() - 2 * box.document().documentMargin()
                    self.assertLessEqual(abs(lay.lineAt(0).width() - want), 0.5,
                                         "satırlar kutunun görünür genişliğinde dizilmeli")

    def test_many_cards_with_vertical_scrollbar(self):
        self.fill(ITEMS * 2)
        self.assertTrue(self.p.scroll.verticalScrollBar().isVisible(), "senaryo: dikey çubuk görünür")
        self.check_fit()

    def test_single_card_without_vertical_scrollbar(self):
        self.fill(ITEMS[:1])
        self.assertFalse(self.p.scroll.verticalScrollBar().isVisible())
        self.check_fit()

    def test_short_texts_show_without_inner_scrollbar(self):
        self.fill([("LEMON", ""), ("a\nb\nc\nd", "bir\niki\nüç")])
        for it in self.p.items:
            self.assertEqual(it.snippet.verticalScrollBar().maximum(), 0)
            self.assertEqual(it.note.verticalScrollBar().maximum(), 0)
        self.assertEqual(self.p.items[1].snippet.visual_lines(), 4)
        self.assertEqual(self.p.items[1].note.visual_lines(), 3)

    def test_wider_dock_has_one_button_row(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QToolButton
        self.w.resizeDocks([self.w.dock], [400], Qt.Horizontal)
        _env.pump(200)
        self.fill(ITEMS[:1])
        self.assertGreaterEqual(self.w.dock.width(), 380)
        it = self.p.items[0]
        rows = {w.mapTo(it, w.rect().center()).y() // 6 for w in it.findChildren(QToolButton) + [it.key_chk]}
        self.assertEqual(len(rows), 1, "geniş Pano'da düğmeler ve işaret tek satırda")
        vp = self.p.scroll.viewport()
        for w in it.findChildren(QToolButton):
            self.assertLessEqual(w.mapTo(vp, w.rect().topRight()).x(), vp.width() - 1)

    def test_few_cards_keep_content_height(self):
        # Az kartlı Pano'da kart uzamaz: düğme satırıyla metin arasında boşluk birikmez
        self.fill(ITEMS[:1])
        it = self.p.items[0]
        self.assertLessEqual(abs(it.height() - it.heightForWidth(it.width())), 1)
        row = it.layout().itemAt(0).geometry()
        self.assertLessEqual(it.snippet.y() - (row.y() + row.height()), it.layout().spacing() + 2)

    def test_more_button_is_as_visible_as_the_other_icons(self):
        self.fill(ITEMS[:1])
        it = self.p.items[0]
        ink = {b.text(): _ink(b) for b in (it.copy_btn, it.del_btn, it.more_btn)}
        self.assertGreaterEqual(ink[it.more_btn.text()], 0.5 * min(ink[it.copy_btn.text()], ink[it.del_btn.text()]),
                                ink)


def _ink(w) -> int:
    """Düğmede zeminden belirgin ayrılan (koyu/açık) piksel sayısı."""
    from PySide6.QtGui import QColor
    img = w.grab().toImage()
    bg = QColor(img.pixel(1, 1)).lightness()
    return sum(1 for y in range(img.height()) for x in range(img.width())
               if abs(QColor(img.pixel(x, y)).lightness() - bg) > 80)


@unittest.skipUnless(_env.REAL, "yalnız gerçek 'windows' platformunda (tests/test_real_platform.py çalıştırır)")
class PinboardHighlightTest(unittest.TestCase):
    """Yinelenen eklemede vurgu windows11 biçeminde GÖRÜNÜR (palet zemini bu biçemde boyanmıyordu)."""

    def setUp(self):
        _env.qapp()
        import gui.pinboard as pb
        self.pb = pb
        for f in pb.STORE.parent.glob(pb.STORE.name + "*"):
            f.unlink()

    def tearDown(self):
        from PySide6.QtGui import QGuiApplication
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "unsetColorScheme"):
            hints.unsetColorScheme()
        _env.pump(50)
        for f in self.pb.STORE.parent.glob(self.pb.STORE.name + "*"):
            f.unlink()

    def check(self, scheme):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QColor, QGuiApplication
        QGuiApplication.styleHints().setColorScheme(scheme)
        _env.pump(100)
        p = self.pb.PinboardPanel()
        self.addCleanup(p.deleteLater)
        p.resize(240, 500)
        _env.show_hidden(p, 100)
        it = p.add_item("LEMON", "not")
        _env.pump(100)
        bg = self.pb.theme.css("info_bg")

        def share():
            img = it.grab().toImage()
            n = sum(1 for y in range(img.height()) for x in range(img.width())
                    if QColor(img.pixel(x, y)).name() == bg)
            return QColor(img.pixel(3, it.height() // 2)).name(), n / (img.width() * img.height())
        spot, part = share()
        self.assertNotEqual(spot, bg)
        p.add_item("LEMON")
        _env.pump(50)
        self.assertTrue(it.is_highlighted())
        spot, part = share()
        self.assertEqual(spot, bg, "kartın kenar boşluğu vurgu renginde")
        self.assertGreater(part, 0.2, "vurgu kartın görünür bir bölümünü kaplar")
        _env.pump(self.pb.HIGHLIGHT_MS + 200)
        self.assertNotEqual(share()[0], bg, "vurgu kalkar")

    def test_light(self):
        from PySide6.QtCore import Qt
        self.check(Qt.ColorScheme.Light)

    def test_dark(self):
        from PySide6.QtCore import Qt
        self.check(Qt.ColorScheme.Dark)


if __name__ == "__main__":
    unittest.main()
