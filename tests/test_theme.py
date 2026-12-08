"""gui/theme.py: renk rolleri iki temada da okunur (WCAG ≥ 4.5:1) ve tutarlı."""
from tests import _env

import unittest

from PySide6.QtGui import QColor

from gui import theme


class ThemeRolesTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()

    def test_same_roles_in_both_themes(self):
        self.assertEqual(set(theme.LIGHT), set(theme.DARK))
        self.assertEqual(set(theme.LIGHT_BG), set(theme.DARK_BG))
        self.assertEqual(theme.ROLES, tuple(theme.LIGHT))
        self.assertFalse(set(theme.LIGHT) & set(theme.LIGHT_BG), "rol adı iki tabloda birden olmamalı")

    def test_foreground_roles_meet_contrast_on_every_background(self):
        for name, table in (("light", theme.LIGHT), ("dark", theme.DARK)):
            for role, fg in table.items():
                for bg in theme.BACKGROUNDS[name]:
                    with self.subTest(theme=name, role=role, bg=bg):
                        self.assertGreaterEqual(theme.contrast(fg, bg), 4.5)

    def test_background_roles_keep_text_and_paired_role_readable(self):
        for name, fgs, bgs in (("light", theme.LIGHT, theme.LIGHT_BG), ("dark", theme.DARK, theme.DARK_BG)):
            for role, bg in bgs.items():
                with self.subTest(theme=name, role=role):
                    self.assertGreaterEqual(theme.contrast(theme.TEXT[name], bg), 4.5)
                    pair = theme.BG_PAIRS.get(role)
                    if pair:
                        self.assertGreaterEqual(theme.contrast(fgs[pair], bg), 4.5)
                    # zemin rolü, temanın metin kutusu zemininden ayırt edilebilir olmalı
                    self.assertNotEqual(QColor(bg).name(), QColor(theme.BACKGROUNDS[name][0]).name())

    def test_readonly_background_is_distinguishable_from_text_box(self):
        # Kilitli (salt-okunur) girdi, normal metin kutusundan gözle ayırt edilebilmeli
        for name, bgs in (("light", theme.LIGHT_BG), ("dark", theme.DARK_BG)):
            with self.subTest(theme=name):
                self.assertGreaterEqual(theme.contrast(bgs["readonly_bg"], theme.BACKGROUNDS[name][0]), 1.25)

    def test_css_and_color_follow_requested_theme(self):
        for role in theme.ROLES + theme.BG_ROLES:
            for dark in (False, True):
                value = theme.css(role, dark)
                self.assertRegex(value, r"^#[0-9a-f]{6}$")
                self.assertEqual(theme.color(role, dark).name(), value)
        self.assertEqual(theme.css("ok", False), theme.LIGHT["ok"])
        self.assertEqual(theme.css("ok", True), theme.DARK["ok"])
        self.assertEqual(theme.css("ok"), theme.css("ok", theme.is_dark()))
        self.assertIn(theme.mode(), ("light", "dark"))

    def test_unknown_role_is_an_error(self):
        with self.assertRaises(KeyError):
            theme.css("yok-boyle-bir-rol")

    def test_contrast_helper(self):
        self.assertAlmostEqual(theme.contrast("#000000", "#ffffff"), 21.0, places=1)
        self.assertAlmostEqual(theme.contrast("#ffffff", "#ffffff"), 1.0, places=3)
        self.assertAlmostEqual(theme.contrast(QColor("#777777"), "#ffffff"),
                               theme.contrast("#ffffff", "#777777"), places=6)

    def test_notifier_is_singleton_and_emits(self):
        n = theme.notifier()
        self.assertIs(n, theme.notifier())
        got = []
        n.changed.connect(lambda: got.append(1))
        n.changed.emit()
        self.assertEqual(got, [1])


if __name__ == "__main__":
    unittest.main()
