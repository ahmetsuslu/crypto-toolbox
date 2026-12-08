"""UX planı Aşama 2 — piksel ölçütleri gerçek "windows" platformunda (windows11 biçemi).

Bağlam şeridi (rozet, kırıntı yolu, "Tek araca dön", satır içi not), ekleme hedefi etiketi,
"Kaynağa git" / "Girdiyi temizle" ve durum çubuğu rozeti pencerenin asgari genişliğini
A1 sınırlarının üstüne çıkarmaz. Pencereler ekranda gösterilmez. Elle çalıştırma::

    $env:QT_QPA_PLATFORM = "windows"; python -m unittest discover -s tests/real -t . -p "layout_*.py" -v
"""
from tests import _env

import unittest

LONG = "★ Harf→rakam→büyük tamsayı→bayt (tek adım)"


@unittest.skipUnless(_env.REAL, "yalnız gerçek 'windows' platformunda (tests/test_real_platform.py çalıştırır)")
class ModeMinimumWidthTest(unittest.TestCase):
    """K8: asgari pencere genişliği her araçta ve her modda ≤ 1000; Pano kapalı ≤ 780."""

    def setUp(self):
        self.w = _env.make_window()
        _env.show_hidden(self.w)
        self.addCleanup(_env.close_window, self.w)
        self.w.input.setPlainText("attack at dawn")
        _env.pump(20)

    def min_width(self):
        _env.pump(5)
        return self.w.minimumSizeHint().width()

    def deep_chain(self, n=6):
        """Uzun adlı araçlardan n adımlı zincir; son adım seçili (kilitli girdi)."""
        self.w._add_to_recipe(LONG, as_child=False)
        for _ in range(n - 1):
            self.w._add_to_recipe(LONG, as_child=True)
        _env.pump(50)
        return self.w.current_step

    def test_every_tool_with_target_note_within_1000(self):
        self.deep_chain(2)                          # hedef var → tek araçta satır içi not
        worst = (0, "")
        for op in self.w.registry.all():
            self.w._select_tool_by_name(op.name)
            self.assertIs(self.w.current_op, op)
            # Hedef varken not her araçta görünür (hedefin kendi aracında da: aynı aracı
            # hedefin çıktısına yeniden uygulamak); yalnız "Tek araca dön"den hemen sonra gizli
            self.assertFalse(self.w.ctx_note.isHidden(), op.name)
            m = self.min_width()
            if m > worst[0]:
                worst = (m, op.name)
        self.assertLessEqual(worst[0], 1000, f"en geniş asgari: {worst}")

    def test_step_mode_breadcrumb_and_lock_within_1000(self):
        node = self.deep_chain(6)
        self.assertTrue(self.w.input.isReadOnly())
        self.assertFalse(self.w.crumb_bar.isHidden())
        self.assertTrue(self.w.act_goto_src.isVisible())
        self.assertEqual(len(self.w._crumb_actions), 6)
        deep = self.min_width()
        self.assertLessEqual(deep, 1000)
        # Kırıntı yolu ve hedef etiketi uzunluğu asgariyi değiştirmez
        self.w._goto_source()
        _env.pump(20)
        self.assertEqual(len(self.w._crumb_actions), 1)
        self.assertEqual(self.min_width(), deep, "kırıntı yolu asgariyi büyütmemeli")
        self.assertIsNotNone(node)

    def test_without_pinboard_within_780(self):
        self.deep_chain(4)
        self.w.resize(1000, 650)
        _env.pump(200)
        self.assertEqual(self.w.width(), 1000)
        self.w.dock.hide()
        _env.pump(100)
        self.assertLessEqual(self.min_width(), 780)
        self.w._select_tool_by_name("Vigenère")
        _env.pump(50)
        self.assertLessEqual(self.min_width(), 780)

    def test_selected_breadcrumb_visible_at_1000(self):
        """Kırıntı yolu sığmayınca baştan kısalır: seçili (son) adım 1000×650'de görünür."""
        self.w.resize(1000, 650)
        _env.pump(200)
        self.assertEqual(self.w.width(), 1000)
        names = ["ROT13", "Vigenère", "Atbash", "Base64", "MD5", "Base32", "Base58 (Bitcoin)"]
        for n in (2, 3, 5, 7):
            with self.subTest(adim=n):
                self.w._recipe_clear()
                self.w._add_to_recipe(names[0], as_child=False)
                for name in names[1:n]:
                    self.w._add_to_recipe(name, as_child=True)
                _env.pump(100)
                bar = self.w.crumb_bar
                vis = bar.visible_steps()
                self.assertTrue(vis and vis[-1] is self.w._crumb_actions[-1][0],
                                [a.text() for a in vis])
                btn = bar.button_for(vis[-1])
                self.assertEqual(btn.text(), names[n - 1], "son adım tam adıyla")
                self.assertLessEqual(btn.geometry().right(), bar.width())
                hidden = len(self.w._crumb_actions) - len(vis)
                self.assertEqual(bar.more_btn.isVisible(), hidden > 0)
                self.assertEqual(len(bar.more_menu.actions()), hidden)

    def test_note_link_visible_at_1000_and_at_minimum(self):
        """Satır içi notun bağlantısı metnin başında: dar pencerede de görünür, tıklanabilir."""
        from PySide6.QtGui import QFontMetrics
        self.w._add_to_recipe(LONG, as_child=False)
        self.w._select_tool_by_name("Vigenère")
        for pin, size in ((True, (1000, 650)), (False, None)):
            with self.subTest(pano=pin):
                if not pin:
                    self.w.dock.hide()
                    _env.pump(50)
                    size = (self.w.minimumSizeHint().width(), 650)
                self.w.resize(*size)
                _env.pump(200)
                note = self.w.ctx_note
                self.assertTrue(note.isVisible())
                link_w = QFontMetrics(note.font()).horizontalAdvance("Alt adım olarak ekle")
                self.assertLessEqual(link_w, note.width(), (note.width(), size))

    def test_note_tail_cut_at_word_with_mark_at_1000(self):
        """1000×650'de (Pano açık) notun açıklayıcı kuyruğu sözcük sınırında ' …' ile kısalır."""
        self.w.resize(1000, 650)
        _env.pump(200)
        self.w._add_to_recipe("ROT13", as_child=False)
        self.w._add_to_recipe("Base58 (Bitcoin)", as_child=True)
        self.w._select_tool_by_name("Vigenère")
        _env.pump(200)
        note = self.w.ctx_note
        self.assertTrue(note.isVisible())
        full, shown = note.plain_text(), note.shown_text()
        fm = note.fontMetrics()
        self.assertLessEqual(fm.horizontalAdvance(shown), note.contentsRect().width(), shown)
        if shown != full:
            self.assertTrue(shown.endswith(" …"), shown)
            head = shown[:-2]
            self.assertTrue(full.startswith(head) and full[len(head)] == " ", shown)
            self.assertFalse(head.endswith(("=", "—")), shown)

    def test_tab_to_note_then_enter_adds_child(self):
        """Tab ile nota gelince bağlantı odaklanır; tek Enter alt adımı ekler."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        self.w.resize(1280, 800)
        self.w.activateWindow()
        _env.pump(100)
        self.w._add_to_recipe("ROT13", as_child=False)
        self.w._select_tool_by_name("Vigenère")
        _env.pump(50)
        note, fired = self.w.ctx_note, []
        note.linkActivated.connect(fired.append)
        self.w.search.setFocus()
        _env.pump(20)
        for _ in range(80):
            fw = QApplication.focusWidget()
            if fw is note or fw is None:
                break
            QTest.keyClick(fw, Qt.Key_Tab)
            _env.pump(10)
        self.assertIs(QApplication.focusWidget(), note)
        self.assertEqual(note.selectedText(), "Alt adım olarak ekle")
        QTest.keyClick(note, Qt.Key_Return)
        _env.pump(50)
        self.assertEqual(fired, ["add-child"])
        self.assertEqual([n["op"].name for n in self.w.recipe[0]["children"]], ["Vigenère"])

    def test_context_rows_do_not_jump_between_modes(self):
        """Başlık satırı ve Girdi kutusu tek araç / adım / tek araç + not arasında kaymaz."""
        self.w.resize(1280, 800)
        _env.pump(200)
        root = self.deep_chain(2)["parent"]
        ys = {}

        def y(tag):
            _env.pump(60)
            ys[tag] = self.w.in_box.mapTo(self.w, self.w.in_box.rect().topLeft()).y()

        y("adım")
        self.w._select_tool_by_name("Vigenère")       # tek araç + not (Vigenère açıklamasız)
        y("tek+not")
        self.w._select_tool_by_name("★ Otomatik analiz (Magic)")
        self.assertFalse(self.w.ctx_note.isHidden())
        y("tek (açıklamalı) + not")                  # not açıklama satırının yerine çıkar
        self.w._clear_target()
        y("tek")
        self.w._select_tool_by_name("★ Otomatik analiz (Magic)")
        y("tek (açıklamalı)")
        self.w._select_step(root)
        y("kök adım")
        self.assertEqual(len(set(ys.values())), 1, ys)

if __name__ == "__main__":
    unittest.main()
