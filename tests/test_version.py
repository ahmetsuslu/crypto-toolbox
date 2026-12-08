"""Sürüm numarasının iki kaynağı (VERSION dosyası ve core/version.py) eşit olmalı."""
from tests import _env

import re
import unittest

from core.version import APP_VERSION


class VersionConsistencyTest(unittest.TestCase):
    def test_version_file_matches_app_version(self):
        text = (_env.ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(text, APP_VERSION)

    def test_version_is_what_the_update_check_accepts(self):
        # Güncelleme denetimi uzak VERSION dosyasında yalnız sayısal sürüm biçimini kabul eder
        from gui.updater import _VERSION_RE, _parse
        self.assertIsNotNone(_VERSION_RE.fullmatch(APP_VERSION))
        self.assertTrue(re.fullmatch(r"\d+\.\d+\.\d+", APP_VERSION))
        self.assertEqual(_parse(APP_VERSION)[:3], tuple(int(x) for x in APP_VERSION.split(".")))


if __name__ == "__main__":
    unittest.main()
