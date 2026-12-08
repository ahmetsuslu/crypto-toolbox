"""Piksel ölçütlerini gerçek "windows" platformunda sınayan testleri ayrı süreçte çalıştırır.

Asgari pencere genişliği, bölme yükseklikleri, kart genişlikleri gibi ölçütler biçeme ve yazı
tipine bağlıdır; offscreen (Fusion) ölçümü gerçeği göstermez. tests/real/layout_*.py dosyaları
windows11 biçemiyle, pencereler EKRANDA GÖSTERİLMEDEN (WA_DontShowOnScreen) çalışır.

Elle çalıştırma (proje kökünden, PowerShell)::

    $env:QT_QPA_PLATFORM = "windows"; python -m unittest discover -s tests/real -t . -p "layout_*.py" -v
"""
from tests import _env

import os
import subprocess
import sys
import unittest


class RealPlatformLayoutTest(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "gerçek platform ölçümü yalnız Windows'ta")
    @unittest.skipIf(os.environ.get("CRYPTO_TOOLBOX_SKIP_REAL") == "1", "CRYPTO_TOOLBOX_SKIP_REAL=1")
    def test_layout_suite_passes_on_real_platform(self):
        env = dict(os.environ)
        env["QT_QPA_PLATFORM"] = "windows"
        env.pop("QT_QPA_FONTDIR", None)
        for k in ("CRYPTO_TOOLBOX_HOME",):      # alt süreç kendi geçici klasörünü kurar
            env.pop(k, None)
        env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests/real", "-t", ".",
             "-p", "layout_*.py"],
            cwd=str(_env.ROOT), env=env, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=1200)
        tail = (proc.stdout or "")[-6000:] + "\n" + (proc.stderr or "")[-12000:]
        self.assertEqual(proc.returncode, 0, "gerçek platform yerleşim testleri başarısız:\n" + tail)
        self.assertNotIn("Ran 0 tests", proc.stderr or "", "tests/real altında hiç test çalışmadı")


if __name__ == "__main__":
    unittest.main()
