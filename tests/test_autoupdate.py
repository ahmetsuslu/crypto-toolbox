"""v1.34: otomatik güncelleme — dosya bilgisi yalnız bu deponun sürüm kaydından, indirme boyut +
SHA-256 ile doğrulanır, kurulum biçimine göre kurulur. Ağ hep sahtedir."""
from tests import _env

import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import gui.updater as up

PAYLOAD = b"MZ fake exe payload " * 5000
SHA = hashlib.sha256(PAYLOAD).hexdigest()
VER = "9.9.9"
GOOD_URL = f"https://github.com/ahmetsuslu/crypto-toolbox/releases/download/v{VER}/CryptoToolbox.exe"


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _release(**over):
    asset = {"name": "CryptoToolbox.exe", "browser_download_url": GOOD_URL,
             "size": len(PAYLOAD), "digest": f"sha256:{SHA}"}
    asset.update(over)
    setup = {"name": "CryptoToolbox-Setup.exe",
             "browser_download_url": GOOD_URL.replace("CryptoToolbox.exe", "CryptoToolbox-Setup.exe"),
             "size": 10, "digest": "sha256:" + "0" * 64}
    return json.dumps({"tag_name": f"v{VER}", "assets": [setup, asset]}).encode()


def _opener(body):
    seen = []

    def op(req, timeout=None):
        seen.append(req.full_url)
        return _Resp(body)
    op.seen = seen
    return op


class InstallKindTest(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(up.install_kind(frozen=False), "source")
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / "CryptoToolbox.exe"
            exe.write_bytes(b"x")
            self.assertEqual(up.install_kind(frozen=True, exe=exe), "portable")
            (Path(d) / "unins000.exe").write_bytes(b"x")
            self.assertEqual(up.install_kind(frozen=True, exe=exe), "installed")
        self.assertEqual(up.asset_name("installed"), "CryptoToolbox-Setup.exe")
        self.assertEqual(up.asset_name("portable"), "CryptoToolbox.exe")


class FetchAssetTest(unittest.TestCase):
    def test_good_release(self):
        op = _opener(_release())
        a = up.fetch_asset(VER, "portable", opener=op)
        self.assertEqual(a, {"name": "CryptoToolbox.exe", "url": GOOD_URL, "size": len(PAYLOAD),
                             "sha256": SHA, "version": VER})
        self.assertEqual(op.seen, ["https://api.github.com/repos/ahmetsuslu/crypto-toolbox"
                                   f"/releases/tags/v{VER}"])

    def test_rejects(self):
        cases = {
            "foreign url": _release(browser_download_url="https://example.invalid/CryptoToolbox.exe"),
            "other repo": _release(browser_download_url=GOOD_URL.replace("ahmetsuslu", "someone")),
            "other version": _release(browser_download_url=GOOD_URL.replace(VER, "1.0.0")),
            "http": _release(browser_download_url=GOOD_URL.replace("https:", "http:")),
            "no digest": _release(digest=None),
            "md5 digest": _release(digest="md5:" + "0" * 32),
            "bad digest": _release(digest="sha256:XYZ"),
            "zero size": _release(size=0),
            "huge size": _release(size=10 ** 10),
            "str size": _release(size="100"),
            "no asset": json.dumps({"assets": []}).encode(),
            "not json": b"<html>rate limited</html>",
            "assets not list": json.dumps({"assets": "x"}).encode(),
        }
        for name, body in cases.items():
            with self.subTest(name), self.assertRaises(up.UpdateError) as cm:
                up.fetch_asset(VER, "portable", opener=_opener(body))
            self.assertNotIn("<", str(cm.exception))

    def test_bad_version_and_oversized_body(self):
        for v in ("", "9.9.9/../x", "abc", "1.2.3.4.5"):
            with self.subTest(v), self.assertRaises(up.UpdateError):
                up.fetch_asset(v, "portable", opener=_opener(_release()))
        with self.assertRaises(up.UpdateError):
            up.fetch_asset(VER, "portable", opener=_opener(b" " * (up._MAX_API_BODY + 10)))

    def test_network_error(self):
        def boom(req, timeout=None):
            raise OSError("ağ yok")
        with self.assertRaises(up.UpdateError):
            up.fetch_asset(VER, "portable", opener=boom)


class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.asset = {"name": "CryptoToolbox.exe", "url": GOOD_URL, "size": len(PAYLOAD),
                      "sha256": SHA, "version": VER}

    def files(self):
        return list(Path(self.tmp.name).iterdir())

    def test_good_download(self):
        seen = []
        path = up.download(self.asset, self.tmp.name, lambda a, b: seen.append((a, b)),
                           opener=_opener(PAYLOAD))
        self.assertEqual(path.read_bytes(), PAYLOAD)
        self.assertEqual(seen[-1], (len(PAYLOAD), len(PAYLOAD)))

    def test_bad_hash_is_deleted(self):
        bad = PAYLOAD[:-1] + b"!"
        with self.assertRaises(up.UpdateError) as cm:
            up.download(self.asset, self.tmp.name, opener=_opener(bad))
        self.assertIn("SHA-256", str(cm.exception))
        self.assertEqual(self.files(), [])

    def test_too_long_and_too_short(self):
        for body in (PAYLOAD + b"x", PAYLOAD[:-5]):
            with self.subTest(len(body)), self.assertRaises(up.UpdateError):
                up.download(self.asset, self.tmp.name, opener=_opener(body))
            self.assertEqual(self.files(), [])

    def test_cancel_is_deleted(self):
        with self.assertRaises(up.UpdateError):
            up.download(self.asset, self.tmp.name, cancelled=lambda: True, opener=_opener(PAYLOAD))
        self.assertEqual(self.files(), [])


class ApplyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)
        self.exe = self.d / "CryptoToolbox.exe"
        self.exe.write_bytes(b"OLD")
        self.new = self.d / "dl" / "CryptoToolbox.exe"
        self.new.parent.mkdir()
        self.new.write_bytes(b"NEW")

    def test_portable_swap_and_relaunch(self):
        spawned = []
        (self.d / "CryptoToolbox.exe.old").write_bytes(b"stale")
        up.apply_portable(self.new, self.exe, spawn=spawned.append)
        self.assertEqual(self.exe.read_bytes(), b"NEW")
        self.assertEqual((self.d / "CryptoToolbox.exe.old").read_bytes(), b"OLD")
        self.assertEqual(spawned, [[self.exe]])

    def test_portable_from_another_folder_leaves_no_staging(self):
        # indirilen dosya başka klasörde/sürücüde: önce program klasörüne kopyalanır
        spawned = []
        up.apply_portable(self.new, self.exe, spawn=spawned.append)
        self.assertFalse((self.d / "CryptoToolbox.exe.new").exists())
        self.assertFalse(self.new.exists())
        self.assertEqual(self.exe.read_bytes(), b"NEW")

    def test_portable_cross_drive_copy_is_used(self):
        real_replace = os.replace
        def no_cross(src, dst):
            if Path(src).parent != Path(dst).parent:
                raise OSError(17, "cross-device")
            return real_replace(src, dst)
        with mock.patch.object(up.os, "replace", side_effect=no_cross):
            up.apply_portable(self.new, self.exe, spawn=lambda a: None)
        self.assertEqual(self.exe.read_bytes(), b"NEW")

    def test_portable_failure_restores_original(self):
        spawned = []
        with self.assertRaises(up.UpdateError):
            up.apply_portable(self.d / "missing.exe", self.exe, spawn=spawned.append)
        self.assertEqual(self.exe.read_bytes(), b"OLD")
        self.assertEqual(spawned, [])

    def test_installer_waits_for_own_processes_then_runs_silent_setup(self):
        spawned = []
        old = self.d / "O’Brien it's ; $x" / "CryptoToolbox.exe"
        up.apply_installer(self.new, spawn=lambda cmd, cwd=None, env_extra=None:
                           spawned.append((cmd, cwd, env_extra)),
                           wait_pids=[111, 222], old_exe=old)
        cmd, cwd, env = spawned[0]
        self.assertTrue(cmd[0].lower().endswith(r"system32\windowspowershell\v1.0\powershell.exe"),
                        "PowerShell tam yoldan çağrılmalı")
        self.assertIn("-EncodedCommand", cmd)
        script = __import__("base64").b64decode(cmd[-1]).decode("utf-16-le")
        self.assertEqual(script, up._INSTALLER_SCRIPT, "betik sabit: yol gömülmez")
        for flag in ("'/SILENT'", "'/SUPPRESSMSGBOXES'", "'/NORESTART'", "'/RELAUNCH=1'",
                     "Wait-Process", "--update-failed"):
            self.assertIn(flag, script)
        self.assertEqual(env, {"CTB_SETUP": str(self.new), "CTB_OLDEXE": str(old),
                               "CTB_WAIT_PIDS": "111,222"})
        self.assertEqual(cwd, str(self.new.parent))

    def test_installer_refuses_missing_setup(self):
        with self.assertRaises(up.UpdateError):
            up.apply_installer(self.d / "gone.exe", spawn=lambda *a, **k: self.fail("spawned"),
                               wait_pids=[], old_exe=self.exe)

    def test_own_pids_skips_foreign_parent(self):
        with mock.patch.object(up.sys, "frozen", True, create=True), \
                mock.patch.object(up, "_proc_path", return_value=r"C:\Windows\explorer.exe"):
            self.assertEqual(up._own_pids(), [os.getpid()])
        with mock.patch.object(up.sys, "frozen", True, create=True), \
                mock.patch.object(up, "_proc_path", return_value=up.sys.executable):
            self.assertEqual(up._own_pids(), [os.getpid(), os.getppid()])

    def test_spawn_env_drops_pyinstaller_state(self):
        env = up.clean_env({"PATH": "x", "_PYI_APPLICATION_HOME_DIR": "C:/t/_MEI1",
                            "_PYI_ARCHIVE_FILE": "a", "_PYI_PARENT_PROCESS_LEVEL": "1",
                            "_MEIPASS2": "C:/t/_MEI1", "CRYPTO_TOOLBOX_HOME": "h"})
        self.assertEqual(env, {"PATH": "x", "CRYPTO_TOOLBOX_HOME": "h",
                               "PYINSTALLER_RESET_ENVIRONMENT": "1"})

    def test_cleanup(self):
        old = self.d / "CryptoToolbox.exe.old"
        old.write_bytes(b"x")
        dl = self.d / (up.UPDATE_DIR_PREFIX + "abc")
        dl.mkdir()
        (dl / "CryptoToolbox-Setup.exe").write_bytes(b"x")
        up.cleanup_after_update(exe=self.exe, tmp=self.d)
        self.assertFalse(old.exists())
        self.assertFalse(dl.exists())
        self.assertTrue(self.exe.exists())


class OfferUpdateTest(unittest.TestCase):
    """Ana pencere akışı: sor → indir → kur → kapan."""

    def setUp(self):
        from gui.main_window import MainWindow
        _env.qapp()
        self.w = MainWindow()
        self.addCleanup(self.w.deleteLater)
        self.w._update_link = (VER, up.RELEASES_URL)

    def test_source_run_only_offers_the_page(self):
        with mock.patch.object(up, "install_kind", return_value="source"), \
                mock.patch("gui.main_window.QMessageBox.exec", return_value=0), \
                mock.patch.object(self.w, "_start_update") as start:
            self.w._offer_update()
        start.assert_not_called()

    def test_download_then_install_then_quit(self):
        from PySide6.QtCore import QObject, Signal

        class Fake(QObject):
            progress = Signal(int, int)
            finished_ok = Signal(str)
            failed = Signal(str)

            def __init__(self, version, kind, parent=None):
                super().__init__(parent)
                self._cancel = False

            def cancel(self):
                self._cancel = True

            def start(self):
                self.progress.emit(5, 10)
                self.finished_ok.emit("C:/x/CryptoToolbox.exe")

        with mock.patch.object(up, "UpdateDownloader", Fake), \
                mock.patch.object(up, "apply_portable") as ap, \
                mock.patch.object(self.w, "close") as close, \
                mock.patch("gui.main_window.QApplication.quit") as quit_:
            self.w._start_update(VER, "portable")
            _env.pump(20)
        ap.assert_called_once_with("C:/x/CryptoToolbox.exe")
        close.assert_called_once()
        quit_.assert_called_once()
        self.assertIsNone(self.w._update_dl)

    def test_cancel_after_download_does_not_install(self):
        from PySide6.QtCore import QObject, Signal

        class Fake(QObject):
            progress = Signal(int, int)
            finished_ok = Signal(str)
            failed = Signal(str)

            def __init__(self, version, kind, parent=None):
                super().__init__(parent)
                self._cancel = False

            def cancel(self):
                self._cancel = True

            def start(self):
                self._cancel = True          # kullanıcı son anda İptal'e bastı
                self.finished_ok.emit("C:/x/does-not-exist.exe")

        with mock.patch.object(up, "UpdateDownloader", Fake), \
                mock.patch.object(up, "apply_portable") as ap, \
                mock.patch("gui.main_window.QApplication.quit") as quit_:
            self.w._start_update(VER, "portable")
            _env.pump(20)
        ap.assert_not_called()
        quit_.assert_not_called()

    def test_update_failed_report(self):
        with mock.patch("gui.main_window.QMessageBox.warning") as warn:
            self.w.report_update_failed()
        self.assertIn("kurulamadı", warn.call_args[0][2])

    def test_failure_does_not_quit(self):
        from PySide6.QtCore import QObject, Signal

        class Fake(QObject):
            progress = Signal(int, int)
            finished_ok = Signal(str)
            failed = Signal(str)

            def __init__(self, version, kind, parent=None):
                super().__init__(parent)
                self._cancel = False

            def cancel(self):
                self._cancel = True

            def start(self):
                self.failed.emit("indirilen dosyanın SHA-256 özeti uyuşmuyor; dosya silindi")

        with mock.patch.object(up, "UpdateDownloader", Fake), \
                mock.patch("gui.main_window.QMessageBox.warning") as warn, \
                mock.patch.object(up, "apply_portable") as ap, \
                mock.patch("gui.main_window.QApplication.quit") as quit_:
            self.w._start_update(VER, "portable")
            _env.pump(20)
        ap.assert_not_called()
        quit_.assert_not_called()
        self.assertIn("SHA-256", warn.call_args[0][2])


class InstallerScriptTest(unittest.TestCase):
    """v1.34.2: kurulum, açık programı kendi yardımcısıyla kapatır (Restart Manager onefile'ın
    penceresiz başlatıcısını kapatamaz)."""

    def test_iss_runs_close_helper_before_restart_manager(self):
        root = Path(__file__).resolve().parent.parent / "installer"
        iss = (root / "CryptoToolbox.iss").read_text(encoding="utf-8-sig")
        self.assertIn('Source: "close_app.ps1"; Flags: dontcopy', iss)
        self.assertIn("function PrepareToInstall(var NeedsRestart: Boolean): String;", iss)
        self.assertIn("ExtractTemporaryFile('close_app.ps1')", iss)
        self.assertIn("{sys}\\WindowsPowerShell\\v1.0\\powershell.exe", iss)
        ps1 = (root / "close_app.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("ExecutablePath -ieq $Target", ps1, "yalnız kurulum klasöründeki kopya")
        self.assertIn("EnumWindows", ps1, "bütün pencerelere WM_CLOSE")
        self.assertIn("@(Get-Own).Count", ps1)


if __name__ == "__main__":
    unittest.main()
