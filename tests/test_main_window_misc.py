"""Ana pencere: istatistik satırı, GSMG favorileri, araç seçimi, duman testi."""
from tests import _env

import unittest

from PySide6.QtCore import Qt


class MainWindowMiscTest(unittest.TestCase):
    def setUp(self):
        self.w = _env.make_window()

    def tearDown(self):
        _env.close_window(self.w)

    # ------------------------------------------------------------ duman
    def test_every_tool_builds_its_parameter_form(self):
        from gui.param_panel import ParamPanel
        bad = []
        for op in self.w.registry.all():
            try:
                p = ParamPanel()
                p.build(op)
                p.values()
            except Exception as e:      # pragma: no cover - hata mesajı için
                bad.append((op.name, repr(e)))
        self.assertEqual(bad, [])

    def test_select_tool_and_run(self):
        self.w._select_tool_by_name("ROT13")
        self.w.input.setPlainText("Hello")
        self.w.run_op()
        _env.pump(20)
        self.assertEqual(self.w.current_op.name, "ROT13")
        self.assertEqual(self.w.output.toPlainText(), "Uryyb")

    # ------------------------------------------------------ istatistik
    def test_stats_lines(self):
        self.w.input.clear()
        _env.pump(20)
        self.assertEqual(self.w.in_stats.text(), "boş")
        s = "Hello World\nabc ee"
        self.w.input.setPlainText(s)
        _env.pump(400)
        t = self.w.in_stats.text()
        self.assertIn(f"{len(s)} karakter", t)
        self.assertIn("15 harf", t)
        self.assertIn("3 boşluk", t)
        self.assertIn("2 satır", t)
        self.assertIn("'e'", t)
        self.w.output.setPlainText("aaa123   ")
        _env.pump(400)
        t = self.w.out_stats.text()
        for part in ("9 karakter", "3 rakam", "3 boşluk", "'a'"):
            self.assertIn(part, t)

    # -------------------------------------------------------- favoriler
    def _favorite_group(self):
        """Favoriler görünümü (UX planı Aşama 7: düz liste; sayaç görünüm seçicide):
        (seçici metni, satırların kayıt adları)."""
        self.w.view_switch.set_view("favorites")
        tree = self.w.tree
        return (self.w.view_switch.fav_btn.text(),
                [tree.topLevelItem(i).data(0, Qt.UserRole) for i in range(tree.topLevelItemCount())])

    def test_favorites_add_remove_and_counter(self):
        title, kids = self._favorite_group()
        self.assertTrue(title.startswith("Favoriler ("))
        self.assertNotIn("ROT13", kids)
        self.w._set_favorite("ROT13", True)
        title, kids = self._favorite_group()
        self.assertIn("ROT13", kids)
        self.assertEqual(title, f"Favoriler ({len(kids)})")
        self.w._set_favorite("ROT13", False)
        _title, kids = self._favorite_group()
        self.assertNotIn("ROT13", kids)

    def test_empty_favorites_leave_an_empty_favorites_view(self):
        self.w.favorites = []
        self.w._populate_tree()
        self.assertEqual(self.w.tree.topLevelItemCount(), 0)
        self.assertEqual(self.w.view_switch.fav_btn.text(), "Favoriler (0)")

    def test_favorites_persist_across_restart(self):
        self.w._set_favorite("ROT13", True)
        _env.close_window(self.w)
        self.w = _env.make_window(fresh=False)
        self.assertIn("ROT13", self.w.favorites)


if __name__ == "__main__":
    unittest.main()
