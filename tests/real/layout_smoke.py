"""Gerçek platform duman testi: pencere windows11 biçemiyle kurulur ve ölçülebilir."""
from tests import _env

import unittest


@unittest.skipUnless(_env.REAL, "yalnız gerçek 'windows' platformunda (tests/test_real_platform.py çalıştırır)")
class RealPlatformSmokeTest(unittest.TestCase):
    def setUp(self):
        self.w = _env.make_window()
        _env.show_hidden(self.w)
        self.addCleanup(_env.close_window, self.w)

    def test_runs_on_the_real_platform_with_system_fonts(self):
        app = _env.qapp()
        self.assertEqual(app.platformName(), "windows")
        self.assertIn("Segoe UI", app.font().family())

    def test_hidden_show_gives_real_layout_and_image(self):
        self.assertTrue(self.w.isVisible())             # yerleşim hesaplandı (ekranda görünmez)
        self.assertGreater(self.w.minimumSizeHint().width(), 300)
        img = self.w.grab()
        self.assertGreater(img.width(), 300)
        self.assertFalse(img.isNull())

    def test_windows_opened_by_the_app_never_reach_the_screen(self):
        # Uygulamanın kendi show() çağrıları (ör. Tam Brute-Force penceresi) da ekranda belirmez
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QDialog, QMenu
        dlg = QDialog(self.w)
        dlg.show()
        _env.pump(50)
        self.assertTrue(dlg.testAttribute(Qt.WA_DontShowOnScreen))
        self.assertTrue(dlg.isVisible())
        dlg.close()
        self.w.input.setPlainText("VGhlIHNlZWQgaXMgcGxhbnRlZA==")
        self.w._run_brute()
        _env.pump(100)
        self.assertTrue(self.w._brute_dlg.testAttribute(Qt.WA_DontShowOnScreen))
        self.w._brute_dlg.close()
        menu = QMenu(self.w)
        menu.addAction("x")
        menu.popup(self.w.mapToGlobal(self.w.rect().center()))
        _env.pump(50)
        self.assertTrue(menu.testAttribute(Qt.WA_DontShowOnScreen))
        menu.close()

    def test_settings_are_isolated(self):
        from core.appdirs import settings_ini
        self.assertTrue(str(settings_ini()).startswith(str(_env.HOME)))


if __name__ == "__main__":
    unittest.main()
