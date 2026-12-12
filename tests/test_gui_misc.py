"""Tam Brute-Force penceresi (iş parçacığı ömrü, filtre), Pano (sürükle-bırak, kalıcılık),
güncelleme denetimi ve giriş noktasındaki hata kancası."""
from tests import _env

import json
import os
import subprocess
import sys
import time
import unittest
from unittest import mock

from PySide6.QtCore import QMimeData, QPointF, Qt
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtWidgets import QMessageBox, QPlainTextEdit, QPushButton


# --------------------------------------------------------------- brute-force
def _fake_brute(hold=0.0, tag="x", wait_stop=True):
    """unified_brute yerine geçer.

    `hold` sn boyunca durdurma isteğini YOK SAYAR (büyük girdide uzun süren tek
    adımın benzetimi); sonra (wait_stop ise) durdurulana dek bekler.
    """
    def fake(s, keys, depth=4, emit=None, should_stop=None, enabled=None, **_kw):
        end = time.monotonic() + hold
        while time.monotonic() < end:
            time.sleep(0.01)
        limit = time.monotonic() + 30          # emniyet: test asla sonsuza dek asılı kalmasın
        while wait_stop and time.monotonic() < limit and not (should_stop and should_stop()):
            time.sleep(0.005)
        return {"profile": [], "ranked": [(0.9, [(tag, "", tag)])], "brute": [], "sweep": [],
                "input": s, "depth": depth, "keys": keys, "truncated": True}
    return fake


def _ensure_running(dlg):
    if dlg.worker is None or not dlg.worker.isRunning():
        dlg._start_run()
    _env.pump(120)


def _scenario(name):
    """ALT SÜREÇTE çalışır: hatalı sürümde Qt 'QThread: Destroyed while thread is still
    running' ile tüm süreci öldürdüğü için bu yollar ayrı süreçte denenir."""
    import core.ops.analysis as an
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QWidget
    from gui.brute import BruteForceDialog

    _env.qapp()
    # eski kod durmayı 3 sn bekleyip pencereyi yine de siliyordu → 3 sn'den uzun "tek adım"
    hold = {"close_slow": 3.5, "rerun_slow": 3.5, "exit_slow": 1.2, "exit_alive": 1.2}.get(name, 0.0)
    an.unified_brute = _fake_brute(hold=hold)
    parent = QWidget()
    parent.show()
    dlg = BruteForceDialog(None, "ABCDEF", [""], 4, parent)
    dlg.setAttribute(Qt.WA_DeleteOnClose, True)     # ana pencere de böyle açıyor
    dlg.show()
    _ensure_running(dlg)
    worker = dlg.worker
    assert worker.isRunning(), "arama çalışıyor olmalı"

    if name == "esc":
        # Tarama sürerken Esc önce sorar (UX planı Aşama 1): "Evet" → reject() → done(); closeEvent ÇAĞRILMAZ
        with mock.patch("gui.brute.QMessageBox.question", return_value=QMessageBox.Yes) as q:
            QTest.keyClick(dlg, Qt.Key_Escape)
        assert q.call_count == 1, "tarama sürerken Esc sormalı"
        assert not dlg.isVisible()
    elif name == "close_slow":
        t0 = time.monotonic()
        dlg.close()
        took = time.monotonic() - t0
        assert took < 1.5, f"kapatma arayüzü {took:.2f} sn bloke etti"
        assert worker.isRunning(), "senaryo: iş parçacığı kapanışta hâlâ çalışıyor olmalı"
    elif name == "rerun_slow":
        t0 = time.monotonic()
        dlg._start_run()
        took = time.monotonic() - t0
        assert took < 1.5, f"yeniden başlatma arayüzü {took:.2f} sn bloke etti"
        assert dlg.worker is not worker
        dlg.close()
    elif name == "parent_gone":
        parent.close()                              # çocuk diyaloğa closeEvent GELMEZ
        parent.deleteLater()
    elif name == "exit_slow":
        dlg.shutdown()                              # ana pencere kapanışı: durdur ve hemen çık
    elif name == "exit_alive":
        print("SURVIVED", flush=True)               # pencere açık, arama sürerken süreç biter
        return dlg                                  # (çağıran -c betiği sonlanır)
    del dlg
    _env.pump(250)                                  # ertelenmiş silme: pencere yok edilir
    if name in ("esc", "parent_gone"):
        assert worker.wait(10000), "pencere gidince arama durmalı"
    print("SURVIVED", flush=True)
    # 'slow' senaryolarda süreç, iş parçacığı hâlâ çalışırken sonlanır → çıkışta da çökmemeli


class BruteThreadLifetimeTest(unittest.TestCase):
    """guidiger-1 / guidiger-2 / analiz-4: çalışan QThread pencereyle birlikte yok edilmemeli."""

    def _run(self, name):
        p = subprocess.run(
            [sys.executable, "-c", f"from tests.test_gui_misc import _scenario; keep = _scenario({name!r})"],
            cwd=str(_env.ROOT), capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=120)
        self.assertIn("SURVIVED", p.stdout, f"rc={p.returncode:#x}\n{p.stdout}\n{p.stderr}")
        self.assertEqual(p.returncode, 0, f"rc={p.returncode:#x}\n{p.stdout}\n{p.stderr}")
        self.assertNotIn("Destroyed while thread", p.stderr)

    def test_escape_while_running(self):
        self._run("esc")

    def test_close_while_step_ignores_stop(self):
        self._run("close_slow")

    def test_restart_while_step_ignores_stop(self):
        self._run("rerun_slow")

    def test_parent_window_destroyed_while_running(self):
        self._run("parent_gone")

    def test_process_exit_while_thread_still_running(self):
        self._run("exit_slow")

    def test_process_exit_with_open_dialog(self):
        self._run("exit_alive")


class BruteDialogTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        self._dialogs = []

    def tearDown(self):
        for d in self._dialogs:
            d.shutdown()
            if d.worker is not None:
                d.worker.wait(10000)
            try:
                d.deleteLater()
            except RuntimeError:
                pass        # test içinde zaten silindi
        _env.pump(30)
        from gui.brute import FAMILIES_KEY
        from gui.settings import settings
        settings().remove(FAMILIES_KEY)     # kalıcı aile seçimi sonraki teste taşınmasın

    def _dialog(self, fake):
        from gui.brute import BruteForceDialog
        patcher = mock.patch("core.ops.analysis.unified_brute", fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        dlg = BruteForceDialog(None, "ABCDEF", [""], 4)
        self._dialogs.append(dlg)
        _ensure_running(dlg)
        return dlg

    def _finished_dialog(self, res=None):
        dlg = self._dialog(_fake_brute(wait_stop=False))
        self.assertTrue(dlg.worker.wait(10000))
        for _ in range(100):
            _env.pump(30)
            if dlg._result is not None and not dlg._flush.isActive():
                break
        self.assertIsNotNone(dlg._result)
        if res is not None:
            dlg._result = res
        return dlg

    def test_shutdown_stops_search_and_is_idempotent(self):
        dlg = self._dialog(_fake_brute())
        w = dlg.worker
        self.assertTrue(w.isRunning())
        dlg.shutdown()
        dlg.shutdown()
        self.assertTrue(w.wait(10000), "shutdown aramayı durdurmalı")
        self.assertFalse(dlg._flush.isActive())
        self.assertFalse(dlg._clock.isActive())
        dlg.deleteLater()
        _env.pump(30)
        dlg.shutdown()      # pencere (C++) silindikten sonra da istisna atmamalı

    def test_finished_worker_is_released(self):
        import gui.brute as gb
        dlg = self._dialog(_fake_brute())
        w = dlg.worker
        self.assertIn(w, gb._LIVE, "çalışan iş parçacığı pencereden bağımsız yaşatılmalı")
        self.assertIsNone(w.parent(), "worker diyaloğun çocuğu olmamalı")
        dlg.shutdown()
        self.assertTrue(w.wait(10000))
        _env.pump(50)
        self.assertNotIn(w, gb._LIVE)

    def test_restart_ignores_result_of_previous_run(self):
        dlg = self._dialog(_fake_brute(hold=0.3, tag="old"))
        old = dlg.worker
        with mock.patch("core.ops.analysis.unified_brute", _fake_brute(tag="new")):
            dlg._start_run()                # (arayüzde Başlat çalışırken kapalı; yine de güvenli olmalı)
            self.assertIsNot(dlg.worker, old)
            self.assertTrue(old.wait(10000))
            _env.pump(200)
            self.assertIsNone(dlg._result, "eski aramanın sonucu yeni çalışmanın yerine geçmemeli")
            dlg.shutdown()
            self.assertTrue(dlg.worker.wait(10000))

    def test_filter_is_debounced(self):
        # UX planı Aşama 8c: filtre aday tablosunun süzgecidir (250 ms gecikmeli)
        dlg = self._finished_dialog()
        proxy = dlg.table.proxy
        with mock.patch.object(proxy, "set_text", wraps=proxy.set_text) as spy:
            for txt in ("t", "th", "the"):
                dlg.filter.setText(txt)
            self.assertEqual(spy.call_count, 0, "her tuşta yeniden süzme olmamalı")
            _env.pump(600)
            self.assertEqual(spy.call_count, 1)
            self.assertEqual(spy.call_args[0][0], "the")

    def test_status_line_mentions_other_readable_outputs(self):
        res = {"profile": [], "ranked": [], "brute": [], "sweep": [], "input": "x", "depth": 4,
               "keys": [""], "other": [(0.3, [("Base64", "", "btcseed 9f86")])]}
        dlg = self._dialog(lambda *a, **k: dict(res))
        self.assertTrue(dlg.worker.wait(10000))
        for _ in range(100):
            _env.pump(30)
            if dlg._result is not None and not dlg._flush.isActive():
                break
        self.assertIn("1 diğer okunur", dlg.status.text())
        self.assertIn("btcseed 9f86", dlg.table.plain_text())
        self.assertEqual(dlg.table.model.candidate(0)["kind"], "other")

    def test_flow_window_is_reused_not_piled_up(self):
        # UX planı Aşama 1: tek FlowDialog örneği set_flow ile yeniden doldurulur
        from gui.flow import FlowDialog
        dlg = self._finished_dialog()
        for i in range(3):
            dlg._open_flow([("ROT13", "", f"hello {i}")], "uryyb")
            self.assertTrue(dlg._flow.isVisible(), "kapatılan pencere yeniden açılmalı")
            self.assertEqual(dlg._flow.final_text(), f"hello {i}", "yeni akış gösterilmeli")
            dlg._flow.close()
            _env.pump(20)
        self.assertEqual(len(dlg.findChildren(FlowDialog)), 1, "kapatılan akış pencereleri birikmemeli")


    # -- guidiger-7: otomatik başlamaz; aile seçimi Başlat'ta uygulanır
    def _idle_dialog(self, fake=None):
        from gui.brute import BruteForceDialog
        patcher = mock.patch("core.ops.analysis.unified_brute", fake or _fake_brute())
        patcher.start()
        self.addCleanup(patcher.stop)
        dlg = BruteForceDialog(None, "ABCDEF", [""], 4)
        self._dialogs.append(dlg)
        return dlg

    def _wait_results(self, dlg, ms=3000):
        end = time.monotonic() + ms / 1000.0
        while time.monotonic() < end and (dlg._result is None or dlg._flush.isActive()):
            _env.pump(20)

    def test_dialog_waits_for_start_button(self):
        dlg = self._idle_dialog()
        dlg.show()
        _env.pump(150)
        self.assertIsNone(dlg.worker, "pencere açılır açılmaz arama başlamamalı")
        self.assertIn("Başlat", dlg.status.text())
        self.assertTrue(dlg.start_btn.isEnabled())
        self.assertTrue(dlg.start_btn.isDefault(), "Başlat birincil (varsayılan) buton olmalı")
        self.assertFalse(dlg.stop_btn.isEnabled())
        self.assertTrue(all(cb.isEnabled() for cb in dlg._fam_checks.values()))
        dlg.start_btn.click()
        _env.pump(100)
        self.assertTrue(dlg.worker.isRunning())

    def test_family_selection_is_applied_and_locked_while_running(self):
        dlg = self._idle_dialog()
        fam = list(dlg._fam_checks)
        for cb in dlg._fam_checks.values():
            cb.setChecked(True)
        dlg._fam_checks[fam[0]].setChecked(False)
        dlg.start_btn.click()
        _env.pump(100)
        self.assertTrue(dlg.worker.isRunning())
        self.assertFalse(dlg.worker.enabled[fam[0]])
        self.assertTrue(all(dlg.worker.enabled[k] for k in fam[1:]))
        self.assertFalse(any(cb.isEnabled() for cb in dlg._fam_checks.values()),
                         "çalışan aramaya etkisi olmayan kutular arama sırasında kilitli olmalı")
        dlg._stop()
        self.assertTrue(dlg.worker.wait(10000))
        self._wait_results(dlg)
        self.assertTrue(all(cb.isEnabled() for cb in dlg._fam_checks.values()))

    def test_family_boxes_unlocked_after_shutdown(self):
        dlg = self._dialog(_fake_brute())
        self.assertFalse(any(cb.isEnabled() for cb in dlg._fam_checks.values()))
        dlg.shutdown()
        self.assertTrue(all(cb.isEnabled() for cb in dlg._fam_checks.values()))
        self.assertTrue(dlg.start_btn.isEnabled())

    def test_family_selection_is_remembered_for_next_window(self):
        dlg = self._idle_dialog()
        fam = list(dlg._fam_checks)
        for cb in dlg._fam_checks.values():
            cb.setChecked(True)
        dlg._fam_checks[fam[1]].setChecked(False)
        dlg.start_btn.click()
        _env.pump(50)
        dlg.shutdown()
        other = self._idle_dialog()
        self.assertFalse(other._fam_checks[fam[1]].isChecked())
        self.assertTrue(other._fam_checks[fam[0]].isChecked())
        self.assertIsNone(other.worker, "hatırlanan seçimle açılan pencere de kendiliğinden başlamaz")

    def test_results_appear_right_after_stop(self):
        def fake(s, keys, depth=4, emit=None, should_stop=None, enabled=None, **_kw):
            for i in range(900):
                emit(f"satir {i}")
            limit = time.monotonic() + 30
            while time.monotonic() < limit and not should_stop():
                time.sleep(0.005)
            return {"profile": [], "ranked": [(0.9, [("t", "", "sonuc metni")])], "sweep": [],
                    "input": s, "depth": depth, "keys": keys, "truncated": True, "stop_reason": "user"}
        dlg = self._dialog(fake)
        dlg._stop()
        self.assertTrue(dlg.worker.wait(10000))
        _env.pump(300)
        self.assertFalse(dlg._flush.isActive(), "kalan döküm tek seferde basılıp sonuçlar hemen gösterilmeli")
        self.assertIn("sonuc metni", dlg.table.plain_text())
        self.assertEqual(dlg.tabs.currentIndex(), 0, "durdurulunca Sonuçlar sekmesine geçilir")
        self.assertTrue(dlg.start_btn.isEnabled())
        self.assertIn("satir 899", dlg.log_view.toPlainText(), "dökümün sonu kaybolmamalı")
        self.assertIn("Durduruldu", dlg.log_view.toPlainText())

    def test_stopping_message_is_not_overwritten_by_the_clock(self):
        dlg = self._dialog(_fake_brute(hold=1.3))        # durdurma isteği 1.3 sn yok sayılır
        dlg._stop()
        _env.pump(800)                                   # saat (500 ms) en az bir kez çalışır
        self.assertTrue(dlg.worker.isRunning(), "senaryo: arama hâlâ duruyor olmalı")
        self.assertIn("Durduruluyor", dlg.status.text())
        self.assertFalse(dlg.stop_btn.isEnabled())

    # -- analiz-13: durum satırı durma nedenini doğru söylemeli
    def _status_for(self, **extra):
        res = {"profile": [], "ranked": [], "sweep": [], "input": "x", "depth": 4, "keys": [""]}
        res.update(extra)
        dlg = self._dialog(lambda *a, **k: dict(res))
        self.assertTrue(dlg.worker.wait(10000))
        self._wait_results(dlg)
        return dlg.status.text(), dlg.log_view.toPlainText()

    def test_status_line_tells_why_the_search_ended(self):
        cases = [("done", False, "tam tarandı"), ("user", True, "kullanıcı durdurdu"),
                 ("nodes", True, "düğüm"), ("time", True, "süre")]
        for reason, trunc, expect in cases:
            with self.subTest(reason=reason):
                status, log = self._status_for(stop_reason=reason, truncated=trunc)
                self.assertIn(expect, status)
                self.assertNotIn("bellek sınırı/Durdur", status)
                if reason != "done":
                    self.assertNotIn("tam tarandı", status)
                    self.assertNotIn("Tamamlandı", log)

    def test_status_line_without_stop_reason_key(self):
        # stop_reason anahtarı olmayan (eski biçim) sonuçlar da doğru raporlanmalı
        status, _log = self._status_for(truncated=False)
        self.assertIn("tam tarandı", status)
        status, _log = self._status_for(truncated=True)
        self.assertIn("düğüm", status)
        self.assertNotIn("kullanıcı", status)
        dlg = self._dialog(_fake_brute())                # truncated=True, kullanıcı Durdur'a bastı
        dlg._stop()
        self.assertTrue(dlg.worker.wait(10000))
        self._wait_results(dlg)
        self.assertIn("kullanıcı durdurdu", dlg.status.text())
        self.assertIn("Durduruldu", dlg.log_view.toPlainText())

    def test_engine_error_is_not_reported_as_complete(self):
        def boom(*a, **k):
            raise RuntimeError("patladi")
        dlg = self._dialog(boom)
        self.assertTrue(dlg.worker.wait(10000))
        self._wait_results(dlg)
        self.assertIn("patladi", dlg.log_view.toPlainText())
        self.assertNotIn("tam tarandı", dlg.status.text())
        self.assertNotIn("Tamamlandı", dlg.log_view.toPlainText())

    # -- guidiger-13 / capraz-9: ölü üyeler ve ölü modül
    def test_dead_members_are_gone(self):
        import inspect
        import gui.brute as gb
        self.assertFalse(hasattr(gb.BruteWorker, "progress"), "hiç yayılmayan sinyal")
        self.assertFalse(hasattr(gb.BruteForceDialog, "_on_progress"), "hiçbir yere bağlı olmayan slot")
        sig = inspect.signature(gb.BruteWorker.__init__)
        self.assertNotIn("op", sig.parameters, "kullanılmayan parametre")
        self.assertEqual(sig.parameters["depth"].default, 4, "diyalogla aynı varsayılan")
        # ana pencerenin çağrı biçimi çalışmaya devam etmeli: (op, text, keys, depth, parent);
        # UX planı Aşama 8a'nın yenileri yalnız anahtar sözcükle verilir
        params = inspect.signature(gb.BruteForceDialog.__init__).parameters
        self.assertEqual(list(params)[1:6], ["op", "text", "keys", "depth", "parent"])
        self.assertEqual(list(params)[6:], ["target_label", "autostart"])
        self.assertTrue(all(params[n].kind is inspect.Parameter.KEYWORD_ONLY
                            for n in ("target_label", "autostart")))
        self.assertIs(params["autostart"].default, False)

    def test_recipe_dialog_module_is_removed(self):
        self.assertFalse((_env.ROOT / "gui" / "recipe.py").exists())
        for f in list((_env.ROOT / "gui").glob("*.py")) + list((_env.ROOT / "core").rglob("*.py")) \
                + [_env.ROOT / "app.py"]:
            src = f.read_text(encoding="utf-8")
            self.assertNotIn("RecipeDialog", src, f.name)
            self.assertNotIn("from .recipe import", src, f.name)

    def test_workers_do_not_pile_up_as_children(self):
        from gui.brute import BruteWorker
        dlg = self._dialog(_fake_brute(wait_stop=False))
        self.assertTrue(dlg.worker.wait(10000))
        self._wait_results(dlg)
        dlg._start_run()
        self.assertTrue(dlg.worker.wait(10000))
        self._wait_results(dlg)
        self.assertEqual(dlg.findChildren(BruteWorker), [])

    def test_enter_in_filter_does_not_restart_search(self):
        from PySide6.QtTest import QTest
        dlg = self._finished_dialog()
        dlg.show()
        dlg.filter.setFocus()
        done_worker = dlg.worker
        dlg.filter.setText("zzzq")
        self.assertEqual(dlg.table.visible_count(), 1, "senaryo: filtre henüz uygulanmadı")
        QTest.keyClick(dlg.filter, Qt.Key_Return)
        self.assertEqual(dlg.table.visible_count(), 0, "Enter filtreyi beklemeden uygulamalı")
        self.assertFalse(dlg._filter_timer.isActive(), "bekleyen gecikmeli filtre kalmamalı")
        _env.pump(400)
        self.assertIs(dlg.worker, done_worker, "Enter aramayı yeniden başlatıp sonuçları silmemeli")
        self.assertIsNotNone(dlg._result)
        self.assertIn("eşleşen sonuç yok", dlg.table.plain_text())
        # arama bir kez yapıldıktan sonra pencerenin başka yerinde Enter de yeniden başlatmamalı
        for target in (dlg, dlg.log_view, dlg.table.view, dlg.start_btn.parentWidget()):
            target.setFocus()
            QTest.keyClick(target, Qt.Key_Return)
            _env.pump(30)
            self.assertIs(dlg.worker, done_worker)
        self.assertIsNotNone(dlg._result)

    def test_enter_starts_the_first_search_only(self):
        from PySide6.QtTest import QTest
        dlg = self._idle_dialog()
        dlg.show()
        dlg.filter.setFocus()
        QTest.keyClick(dlg.filter, Qt.Key_Return)
        _env.pump(30)
        self.assertIsNone(dlg.worker, "filtre kutusundaki Enter aramayı başlatmamalı")
        # (UX planı Aşama 8a: açılışta görünen sekme Sonuçlar tablosudur)
        dlg.table.view.setFocus()
        QTest.keyClick(dlg.table.view, Qt.Key_Return)
        _env.pump(60)
        self.assertIsNotNone(dlg.worker, "Başlat varsayılan buton: Enter ilk aramayı başlatır")
        self.assertTrue(dlg.worker.isRunning())
        self.assertFalse(dlg.start_btn.isDefault())

    # -- KG-3: "Sonuçları kopyala" çizilen sayfayı değil TÜM adayları kopyalar
    def _copy(self, dlg):
        """Kopyala butonuna basar; panoya verilen metni döndürür (gerçek panoya dokunmadan)."""
        import gui.brute as gb
        clip = mock.Mock()
        with mock.patch.object(gb.QApplication, "clipboard", return_value=clip):
            dlg.copy_btn.click()
        self.assertEqual(clip.setText.call_count, 1)
        return clip.setText.call_args[0][0]

    def _candidates(self, text):
        return [ln for ln in text.split("\n") if ln.startswith("  [")]

    def _big_result(self):
        """750 aday (26 + 724): görünümde sayfalanır; biri 20 000 karakterlik."""
        long = "L" * 20000 + " abc son"
        ranked = [(0.9, [("ROT13", "", f"ranked text {i}" + (" abc" if i % 5 == 0 else ""))]) for i in range(25)]
        ranked.append((0.5, [("Hex", "", "ara\nsonuc"), ("Base64", "", long)]))
        other = [(0.3, [("Base64", "", "X" * 2000 + f" other {i}")]) for i in range(724)]
        res = {"profile": ["Uzunluk: 5 karakter"], "ranked": ranked, "other": other,
               "sweep": [("Hex", "abc")], "input": "x", "depth": 4, "keys": [""], "stop_reason": "done"}
        return res, long

    def _dialog_showing(self, res):
        dlg = self._dialog(lambda *a, **k: dict(res))
        self.assertTrue(dlg.worker.wait(10000))
        self._wait_results(dlg)
        self.assertIsNotNone(dlg._result)
        return dlg

    def test_copy_button_copies_every_candidate_not_only_the_drawn_page(self):
        # UX planı Aşama 8c: sonuçlar aday tablosundadır (sayfa yok); kopya TÜM adaylar, tam metin
        res, long = self._big_result()
        dlg = self._dialog_showing(res)
        self.assertEqual(dlg.table.visible_count(), 750)
        self.assertEqual(dlg.tabs.tabText(0), "Sonuçlar (750)")
        text = self._copy(dlg)
        lines = self._candidates(text)
        self.assertEqual(len(lines), 750, "panoya TÜM adaylar gitmeli")
        self.assertEqual([ln for ln in lines if not ln.startswith(("  [ 90.0%] ", "  [ 50.0%] ", "  [ 30.0%] "))], [])
        self.assertTrue(lines[-1].endswith(" other 723"))
        self.assertIn("\n  [ 50.0%] Hex → Base64:  ara⏎sonuc  →  " + long + "\n", text, "uzun aday metni tam olmalı")
        for junk in ("sonrakiler", "öncekiler", " daha", "gösteriliyor"):
            self.assertNotIn(junk, text)
        self.assertIn("TAM BRUTE-FORCE SONUÇLARI", text)
        self.assertIn("Uzunluk: 5 karakter", text)
        self.assertIn("İLK TUR", text)
        # KG-4: 'diğer okunur çıktılar' yüzdesinin olasılık olmadığı notu kopyada da bölüm başlığının altında
        note = "\n  (sıra: okunurluğu yüksek ve az adımlı olan önce; yüzde bir olasılık değildir)\n"
        self.assertIn(note, text)
        self.assertLess(text.index("DİĞER OKUNUR"), text.index(note))
        self.assertLess(text.index(note), text.index(" other 0"))
        # tablo sıralaması kopyanın sırasını değiştirir, kapsamını değiştirmez
        from gui.candidates import COL_LEN
        dlg.table.view.sortByColumn(COL_LEN, Qt.DescendingOrder)
        resorted = self._copy(dlg)
        self.assertEqual(sorted(self._candidates(resorted)), sorted(lines))
        self.assertTrue(self._candidates(resorted)[0].endswith(long), "en uzun aday önde")

    def test_copy_button_applies_the_active_filter(self):
        res, long = self._big_result()
        dlg = self._dialog_showing(res)
        dlg.filter.setText("abc")
        dlg._filter_timer.stop()
        dlg._apply_filter()
        text = self._copy(dlg)
        lines = self._candidates(text)
        self.assertEqual(len(lines), 6, "yalnız filtreyle eşleşen adaylar kopyalanmalı")
        self.assertTrue(all("abc" in ln for ln in lines))
        self.assertIn(long, text)
        self.assertNotIn("sonrakiler", text)
        dlg.filter.setText("")
        dlg._filter_timer.stop()
        dlg._apply_filter()
        self.assertEqual(len(self._candidates(self._copy(dlg))), 750)

    def test_copy_button_never_copies_results_that_are_no_longer_shown(self):
        res, _long = self._big_result()
        dlg = self._idle_dialog(lambda *a, **k: dict(res))
        self.assertEqual(self._copy(dlg), "", "arama yapılmadan kopyalanacak sonuç yok")
        dlg.start_btn.click()
        self.assertTrue(dlg.worker.wait(10000))
        self._wait_results(dlg)
        self.assertEqual(len(self._candidates(self._copy(dlg))), 750)
        with mock.patch("core.ops.analysis.unified_brute", _fake_brute()):
            dlg._start_run()                # yeni arama sürüyor: görünüm boşaltıldı
            _env.pump(60)
            self.assertTrue(dlg.worker.isRunning())
            self.assertEqual(dlg.table.plain_text(), "")
            self.assertEqual(dlg.table.total_count(), 0)
            self.assertEqual(self._copy(dlg), "", "silinen eski sonuçlar kopyalanmamalı")
            dlg.shutdown()
            self.assertTrue(dlg.worker.wait(10000))

    def test_copied_text_is_not_cut_by_an_embedded_nul(self):
        res = {"profile": [], "ranked": [(0.9, [("XOR", "", "first\x00half")]),
                                         (0.8, [("ROT13", "", "candidate after the nul")])],
               "sweep": [], "input": "x", "depth": 4, "keys": [""]}
        dlg = self._dialog_showing(res)
        text = self._copy(dlg)
        self.assertNotIn("\x00", text, "pano metninde NUL metnin sonu sayılır: ardındakiler yapıştırılmaz")
        self.assertIn("first␀half", text)
        self.assertIn("candidate after the nul", text)

    # -- KG-2: sonuçlar silinince (Başlat) eski adayın yerine akış penceresi açılmaz
    def test_flow_after_the_search_restarts_opens_no_flow_window(self):
        from PySide6.QtTest import QTest
        from gui.flow import FlowDialog
        dlg = self._finished_dialog()
        dlg.show()
        _env.pump(50)
        dlg.table.select_row(0)
        dlg.table.flow_btn.click()
        flows = dlg.findChildren(FlowDialog)
        self.assertEqual(len(flows), 1, "senaryo: seçili adayın akışı HEMEN açılır")
        self.assertTrue(flows[0].isVisible())
        flows[0].close()
        _env.pump(50)
        dlg._start_run()                    # Başlat: tablo boşaltılır, yeni arama başlar
        self.assertFalse(dlg.table.flow_btn.isEnabled())
        dlg.table.flow_btn.click()
        dlg.table.view.setFocus()
        QTest.keyClick(dlg.table.view, Qt.Key_Return)
        _env.pump(300)
        self.assertFalse(flows[0].isVisible(), "silinen sonucun yerine akış penceresi açılmamalı")


# ------------------------------------------------------------ güncelleme denetimi
class _FakeResponse:
    def __init__(self, body):
        self._body = body
        self.asked = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=-1):
        self.asked.append(n)
        return self._body if n is None or n < 0 else self._body[:n]


class UpdaterTest(unittest.TestCase):
    """capraz-10 / guidiger-10: uzak sürüm doğrulanmadan kullanılmamalı. v1.34.2'den beri sürüm
    GitHub API'deki en son yayın kaydının `tag_name` alanından okunur; `_check(etiket)` etiketi
    sahte bir yayın JSON'una koyar, `raw=True` gövdeyi olduğu gibi verir."""

    def _check(self, body, current="1.24.0", raw=False):
        import gui.updater as up
        _env.qapp()
        chk = up.UpdateChecker()
        chk.current = current
        got = []
        chk.update_available.connect(lambda v, url: got.append(("update", v)))
        chk.up_to_date.connect(lambda v: got.append(("current", v)))
        chk.failed.connect(lambda err: got.append(("failed", err)))
        if not raw:
            body = json.dumps({"tag_name": body.decode("utf-8") if isinstance(body, bytes) else body,
                               "assets": []})
        self.resp = _FakeResponse(body if isinstance(body, bytes) else body.encode("utf-8"))
        with mock.patch.object(up.urllib.request, "urlopen", return_value=self.resp):
            chk._run()
        self.assertEqual(len(got), 1, got)
        return got[0]

    def test_non_version_body_is_a_failure(self):
        bodies = [
            '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01//EN"><html><body>Erisim engellendi</body></html>',
            "<html><head><title>404 Not Found</title></head><body>error 2026</body></html>",
            '9.9.9</a> <a href="https://example.invalid/x.exe">buradan indir',
            "2024-01-01 maintenance", "no digits here", "", "   \n", "404: Not Found",
            "1.25.0-rc1", "1.2.3.4.5", "9" * 5000, "1..2", "1.25.0 extra", "<b>9.9.9</b>",
            "9.9.9" + " " * 300 + "<a href='https://example.invalid'>x</a>",   # okuma sınırında kesilen gövde
            "v2", "1.25.0\n9.9.9", "９.９.９",                    # son: tam genişlikli rakamlar
        ]
        for body in bodies:
            with self.subTest(body=body[:30]):
                kind, err = self._check(body)
                self.assertEqual(kind, "failed")
                self.assertNotIn("<", err, "uzak içerik hata iletisine gömülmemeli")
                self.assertLess(len(err), 200)

    def test_non_json_or_missing_tag_is_a_failure(self):
        for body in ("<html>rate limit</html>", "1.25.0", "", json.dumps({"name": "x"}),
                     json.dumps({"tag_name": 125}), json.dumps(["v1.25.0"]),
                     json.dumps({"tag_name": "v9.9.9", "pad": "x" * 1_100_000})):
            with self.subTest(body=body[:30]):
                kind, err = self._check(body, raw=True)
                self.assertEqual(kind, "failed")
                self.assertNotIn("<", err)

    def test_uses_latest_release_api_not_raw_version_file(self):
        import gui.updater as up
        self.assertEqual(up.LATEST_RELEASE_URL,
                         "https://api.github.com/repos/ahmetsuslu/crypto-toolbox/releases/latest")
        seen = []
        chk = up.UpdateChecker()
        chk.failed.connect(lambda e: None)
        with mock.patch.object(up.urllib.request, "urlopen",
                               side_effect=lambda req, timeout=None: seen.append(req.full_url) or
                               _FakeResponse(b'{"tag_name": "v1.0.0"}')):
            chk._run()
        self.assertEqual(seen, [up.LATEST_RELEASE_URL])

    def test_valid_versions(self):
        self.assertEqual(self._check("1.25.0\n"), ("update", "1.25.0"))
        self.assertEqual(self._check("1.24.0"), ("current", "1.24.0"))
        self.assertEqual(self._check("1.23.9"), ("current", "1.24.0"))
        self.assertEqual(self._check("v2.0.0"), ("update", "2.0.0"))
        self.assertEqual(self._check("1.24.0.1"), ("update", "1.24.0.1"), "4. bileşen yok sayılmamalı")
        self.assertEqual(self._check(" v1.25.0 \n"), ("update", "1.25.0"))

    def test_versions_of_different_length_compare_equal(self):
        self.assertEqual(self._check("1.24.0", current="1.24"), ("current", "1.24"))
        self.assertEqual(self._check("1.24", current="1.24.0"), ("current", "1.24.0"))
        self.assertEqual(self._check("1.24.0.0", current="1.24.0"), ("current", "1.24.0"))
        self.assertEqual(self._check("1.24.1", current="1.24"), ("update", "1.24.1"))

    def test_response_read_is_bounded(self):
        self._check("1.25.0")
        import gui.updater as up
        self.assertTrue(self.resp.asked and all(n is not None and 0 < n <= up._MAX_LATEST + 1
                                                for n in self.resp.asked),
                        f"yanıt sınırsız okunmamalı: {self.resp.asked}")

    def test_http_error_is_a_failure(self):
        import gui.updater as up
        chk = up.UpdateChecker()
        got = []
        chk.failed.connect(got.append)
        with mock.patch.object(up.urllib.request, "urlopen", side_effect=OSError("ağ yok")):
            chk._run()
        self.assertEqual(got, ["ağ yok"])


# --------------------------------------------------------- yakalanmamış istisnalar
class ExceptHookTest(unittest.TestCase):
    """guidiger-14: slot içi hatalar günlüğe yazılmalı ve kullanıcıya bildirilmeli."""

    def setUp(self):
        _env.qapp()
        import app
        self.app = app
        self.log = _env.HOME / "error.log"
        self._clean()
        self.addCleanup(self._clean)
        self.shown = []
        app._last_report = ("", 0.0)                     # testler birbirinin "yinelenen hata"sı sayılmasın
        self.real_show_error = getattr(app, "_show_error", None)
        p = mock.patch.object(app, "_show_error", side_effect=lambda *a: self.shown.append(a))
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(sys, "stderr", None)       # pencereli exe: stderr yok
        q.start()
        self.addCleanup(q.stop)

    def _clean(self):
        for f in _env.HOME.glob("error.log*"):
            f.unlink()

    def _raise(self, exc):
        try:
            raise exc
        except Exception:
            return sys.exc_info()

    def test_main_installs_the_hook(self):
        old = sys.excepthook
        self.addCleanup(setattr, sys, "excepthook", old)
        with mock.patch.object(self.app, "MainWindow"), \
                mock.patch.object(self.app, "QApplication") as qa, \
                mock.patch.object(self.app.sys, "exit"):
            qa.return_value.exec.return_value = 0
            self.app.main()
            self.assertIs(sys.excepthook, self.app._excepthook)

    def test_error_log_lives_in_the_data_folder(self):
        self.assertEqual(self.app._error_log_path(), self.log)
        with mock.patch.dict("os.environ", {"CRYPTO_TOOLBOX_HOME": ""}):
            p = self.app._error_log_path()
            self.assertEqual(p.name, "error.log")
            self.assertEqual(p.parent.name, ".crypto_toolbox")

    def test_exception_is_logged_and_reported(self):
        self.app._excepthook(*self._raise(TypeError("boom in slot")))
        text = self.log.read_text(encoding="utf-8")
        self.assertIn("TypeError: boom in slot", text)
        self.assertIn("Traceback", text)
        self.assertIn("test_gui_misc.py", text, "yığın izi günlükte olmalı")
        self.assertEqual(len(self.shown), 1)
        summary, path = self.shown[0]
        self.assertIn("boom in slot", summary)
        self.assertEqual(path, self.log)

    def test_log_is_appended(self):
        self.app._excepthook(*self._raise(ValueError("birinci")))
        self.app._excepthook(*self._raise(ValueError("ikinci")))
        text = self.log.read_text(encoding="utf-8")
        self.assertLess(text.index("birinci"), text.index("ikinci"))
        self.assertEqual(len(self.shown), 2)

    def test_slot_exception_reaches_the_hook_and_app_survives(self):
        old = sys.excepthook
        self.addCleanup(setattr, sys, "excepthook", old)
        sys.excepthook = self.app._excepthook
        btn = QPushButton("x")

        def slot():
            raise KeyError("slot hatası")
        btn.clicked.connect(slot)
        btn.click()
        _env.pump(20)
        self.assertEqual(len(self.shown), 1)
        self.assertIn("slot hatası", self.log.read_text(encoding="utf-8"))

    def test_hook_never_raises(self):
        # günlük yazılamıyor + bildirim de patlıyor → kanca yine de sessizce dönmeli
        blocker = _env.HOME / "error.blk"
        blocker.write_text("x", encoding="utf-8")
        self.addCleanup(blocker.unlink)
        with mock.patch.object(self.app, "_error_log_path", return_value=blocker / "error.log"), \
                mock.patch.object(self.app, "_show_error", side_effect=RuntimeError("kutu açılamadı")) as show:
            self.app._excepthook(*self._raise(ValueError("x")))
            self.assertEqual(show.call_count, 1)
            self.assertIsNone(show.call_args[0][1], "günlük yazılamadıysa yol bildirilmemeli")

    def test_errors_while_a_report_is_open_are_only_logged(self):
        # açık bildirim kutusunun iç olay döngüsünde (ör. zamanlayıcı slotu) yinelenen hata:
        # kutular üst üste yığılmamalı
        def nested(*a):
            self.shown.append(a)
            if len(self.shown) == 1:
                self.app._excepthook(*self._raise(ValueError("iç hata")))
        with mock.patch.object(self.app, "_show_error", side_effect=nested):
            self.app._excepthook(*self._raise(ValueError("dış hata")))
        self.assertEqual(len(self.shown), 1)
        text = self.log.read_text(encoding="utf-8")
        self.assertIn("dış hata", text)
        self.assertIn("iç hata", text)
        self.app._excepthook(*self._raise(ValueError("sonraki")))
        self.assertEqual(len(self.shown), 2, "kutu kapandıktan sonraki hata yine bildirilmeli")

    def test_repeating_error_does_not_flood_with_dialogs(self):
        # sürekli patlayan bir zamanlayıcı slotu: her kayıt günlüğe girer, kutu ise arka arkaya açılmaz
        info = self._raise(ValueError("zamanlayıcı hatası"))
        for _ in range(5):
            self.app._excepthook(*info)
        self.assertEqual(len(self.shown), 1)
        self.assertEqual(self.log.read_text(encoding="utf-8").count("zamanlayıcı hatası"), 5)
        self.app._excepthook(*self._raise(ValueError("başka hata")))
        self.assertEqual(len(self.shown), 2, "farklı bir hata hemen bildirilmeli")
        self.app._excepthook(*info)
        self.assertEqual(len(self.shown), 3, "araya başka hata girdiyse yeniden bildirilir")
        # sessizlik süresi geçtikten sonra aynı hata yeniden bildirilir
        self.app._excepthook(*info)
        self.assertEqual(len(self.shown), 3)
        self.app._last_report = (self.app._last_report[0], time.monotonic() - self.app._REPEAT_QUIET_S - 1)
        self.app._excepthook(*info)
        self.assertEqual(len(self.shown), 4)

    def test_error_in_worker_thread_does_not_open_a_dialog(self):
        import threading
        info = self._raise(ValueError("iş parçacığı hatası"))
        t = threading.Thread(target=lambda: self.app._excepthook(*info))
        t.start()
        t.join(10)
        self.assertEqual(self.shown, [], "arayüz dışı iş parçacığından pencere açılmamalı")
        self.assertIn("iş parçacığı hatası", self.log.read_text(encoding="utf-8"))

    def test_keyboard_interrupt_is_not_swallowed(self):
        with mock.patch.object(self.app.sys, "__excepthook__") as orig:
            self.app._excepthook(KeyboardInterrupt, KeyboardInterrupt(), None)
            self.assertEqual(orig.call_count, 1)
        self.assertEqual(self.shown, [])
        self.assertFalse(self.log.exists())

    def test_log_does_not_grow_without_bound(self):
        self.log.write_text("x" * (self.app._MAX_LOG_BYTES + 10), encoding="utf-8")
        self.app._excepthook(*self._raise(ValueError("yeni kayıt")))
        self.assertLess(self.log.stat().st_size, self.app._MAX_LOG_BYTES)
        self.assertIn("yeni kayıt", self.log.read_text(encoding="utf-8"))
        self.assertTrue((_env.HOME / "error.log.old").exists(), "eski günlük saklanmalı")

    def test_message_box_shows_plain_text(self):
        seen = []

        def fake_exec(box):                 # gerçek kutu kurulur; yalnız (engelleyen) exec atlanır
            seen.append((box.textFormat(), box.text(), box.icon()))
            return 0

        with mock.patch.object(QMessageBox, "exec", fake_exec):
            self.real_show_error("ValueError: <b>kalın</b> <a href='x'>bağ</a>", self.log)
            self.real_show_error("ValueError: x", None)
        self.assertEqual(len(seen), 2)
        fmt, text, icon = seen[0]
        self.assertEqual(fmt, Qt.PlainText, "hata metni HTML olarak yorumlanmamalı")
        self.assertIn("<b>kalın</b>", text)
        self.assertIn(str(self.log), text)
        self.assertEqual(icon, QMessageBox.Warning)
        self.assertIn("yazılamadı", seen[1][1])


# ---------------------------------------------------------------------- pano
class _FakeDrop:
    """Düzenlenebilir metin kutusundan başlayan sürüklemenin olayı: önerilen eylem MoveAction.

    (Gerçek QDropEvent'te önerilen eylem dışarıdan ayarlanamıyor; offscreen'de sürükleme de yok.)
    """

    def __init__(self, mime):
        self._mime = mime
        self.action = Qt.MoveAction
        self.accepted = False

    def mimeData(self):
        return self._mime

    def acceptProposedAction(self):
        self.action = Qt.MoveAction
        self.accepted = True

    def setDropAction(self, action):
        self.action = action

    def dropAction(self):
        return self.action

    def accept(self):
        self.accepted = True


def _real_drag(win, edit, sel, target, tpos):
    """`edit` içindeki [sel) aralığını seçip `target`ın `tpos` noktasına sürükler (gerçek drag.exec)."""
    from PySide6.QtCore import QEvent, QPoint, QTimer
    from PySide6.QtGui import QMouseEvent, QTextCursor
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    cur = edit.textCursor()
    cur.setPosition(sel[0])
    cur.setPosition(sel[1], QTextCursor.MoveMode.KeepAnchor)
    edit.setTextCursor(cur)
    mid = edit.textCursor()
    mid.setPosition((sel[0] + sel[1]) // 2)
    press = edit.cursorRect(mid).center()
    vp = edit.viewport()
    goal = target.mapToGlobal(tpos)
    handle = win.windowHandle()

    def ev(kind, gpos, button, buttons):
        return QMouseEvent(kind, QPointF(win.mapFromGlobal(gpos)), QPointF(gpos), button, buttons, Qt.NoModifier)

    def release():
        QApplication.sendEvent(handle, ev(QEvent.MouseButtonRelease, goal, Qt.LeftButton, Qt.NoButton))

    def move():     # sürükleme döngüsü içinden: hedefin üstüne gel, sonra bırak
        QApplication.sendEvent(handle, ev(QEvent.MouseMove, goal + QPoint(2, 2), Qt.NoButton, Qt.LeftButton))
        QApplication.sendEvent(handle, ev(QEvent.MouseMove, goal, Qt.NoButton, Qt.LeftButton))
        QTimer.singleShot(150, release)

    QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, press)
    QTimer.singleShot(200, move)
    far = press + QPoint(40, 0)
    # eşiği aşan hareket: Qt burada drag.exec'e girer, bırakılana dek dönmez
    QApplication.sendEvent(vp, QMouseEvent(QEvent.MouseMove, QPointF(far), QPointF(vp.mapToGlobal(far)),
                                           Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    _env.pump(200)


def _drag_scenarios():
    """ALT SÜREÇTE, Qt'nin 'minimal' platformuyla çalışır: offscreen'de gerçek sürükle-bırak
    yoktur; 'minimal'de uygulama içi sürükleme (drag.exec) uçtan uca işler.

    Düzenlenebilir bir kutudaki 'SECRETWORD' seçimini panonun değişik yerlerine sürükler.
    """
    import threading
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QHBoxLayout, QWidget
    import gui.pinboard as pb

    dog = threading.Timer(60, lambda: os._exit(3))      # sürükleme döngüsü asılı kalırsa
    dog.daemon = True
    dog.start()
    _env.qapp()
    out = {"platform": QGuiApplication.platformName()}
    keep = []
    for name in ("panel", "snippet", "note", "within_note"):
        _env.reset_state()
        win = QWidget()
        lay = QHBoxLayout(win)
        src = QPlainTextEdit()
        panel = pb.PinboardPanel()
        lay.addWidget(src, 1)
        lay.addWidget(panel, 1)
        win.resize(1000, 600)
        win.show()
        if name != "panel":
            panel.add_item("EXISTING", "old note")
        src.setPlainText("alpha SECRETWORD omega")
        _env.pump(250)
        if name == "panel":
            target = panel.scroll.viewport()
            _real_drag(win, src, (6, 16), target, QPoint(target.width() // 2, target.height() - 40))
        elif name == "snippet":
            target = panel.items[0].snippet.viewport()
            _real_drag(win, src, (6, 16), target, QPoint(40, target.height() // 2))
        elif name == "note":
            target = panel.items[0].note.viewport()
            _real_drag(win, src, (6, 16), target, QPoint(40, target.height() // 2))
        else:       # notun kendi içinde: 'old' sözcüğünü notun sonuna taşı
            note = panel.items[0].note
            end = note.textCursor()
            end.setPosition(len("old note"))
            _real_drag(win, note, (0, 3), note.viewport(), note.cursorRect(end).center())
        out[name] = {"src": src.toPlainText(),
                     "items": [[it.text, it.note.toPlainText()] for it in panel.items]}
        win.hide()
        keep.append(win)
    dog.cancel()
    print("RESULT " + json.dumps(out), flush=True)


class PinboardTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        import gui.pinboard as pb
        self.pb = pb
        self.store = pb.STORE
        self._clean()
        self.addCleanup(self._clean)
        self._panels = []

    def tearDown(self):
        for p in self._panels:
            p.deleteLater()
        _env.pump(20)

    def _clean(self):
        for f in self.store.parent.glob(self.store.name + "*"):
            f.unlink()

    def _panel(self):
        p = self.pb.PinboardPanel()
        self._panels.append(p)
        return p

    def _texts(self, p):
        return [it.text for it in p.items]

    def test_paste_from_clipboard(self):
        # v1.36.4: arabellekteki metin Ctrl+V / "Yapıştır" ile yeni madde olur
        from PySide6.QtWidgets import QApplication, QPushButton
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt
        p = self._panel()
        cb = QApplication.clipboard()
        cb.setText("kopyalanan metin")
        btn = next(b for b in p.findChildren(QPushButton) if b.text() == "Yapıştır")
        btn.click()
        self.assertEqual(self._texts(p), ["kopyalanan metin"])
        self.assertEqual(p.items[0].note.toPlainText(), "Arabellek")
        btn.click()                                   # aynı metin ikinci kez eklenmez
        self.assertEqual(self._texts(p), ["kopyalanan metin"])
        cb.setText("   ")
        self.assertIsNone(p.paste_clipboard())        # boş arabellek: bir şey olmaz
        # Ctrl+V: panoda (çocukları dahil) odak varken çalışan kısayol (görünmeyen test
        # penceresinde Qt kısayolu tetiklemediği için kısayolun kendisi sınanır)
        from PySide6.QtGui import QKeySequence
        self.assertEqual(p._paste_sc.key(), QKeySequence(QKeySequence.Paste))
        self.assertEqual(p._paste_sc.context(), Qt.WidgetWithChildrenShortcut)
        cb.setText("ikinci")
        p._paste_sc.activated.emit()
        self.assertEqual(self._texts(p), ["kopyalanan metin", "ikinci"])

    def test_ctrl_v_in_note_pastes_into_the_note(self):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt
        p = self._panel()
        it = p.add_item("madde")
        _env.show_hidden(p, 50)
        QApplication.clipboard().setText("not metni")
        note = it.note
        note.setFocus()
        _env.pump(20)
        QTest.keyClick(note, Qt.Key_V, Qt.ControlModifier)
        _env.pump(20)
        self.assertEqual(self._texts(p), ["madde"], "not kutusunda Ctrl+V yeni madde açmaz")
        self.assertIn("not metni", note.toPlainText())

    def _disk(self):
        return json.loads(self.store.read_text(encoding="utf-8"))

    def _backups(self):
        return [f for f in self.store.parent.glob(self.store.name + "*") if f.name.endswith(".bak")]

    # -- sürükle-bırak (guidiger-9)
    def _mime(self, text="SECRETWORD"):
        m = QMimeData()
        m.setText(text)
        return m

    def test_drop_is_copy_not_move(self):
        p = self._panel()
        for handler in (p.dragEnterEvent, p.dragMoveEvent, p.dropEvent):
            e = _FakeDrop(self._mime())
            handler(e)
            self.assertTrue(e.accepted)
            self.assertEqual(e.action, Qt.CopyAction,
                             "Move kabul edilirse Qt metni kaynak kutudan SİLER")
        self.assertEqual(self._texts(p), ["SECRETWORD"])

    def test_drop_on_note_box_is_copy_not_move(self):
        # Not kutusu düzenlenebilir bir QPlainTextEdit: olayı panelden ÖNCE kendisi kabul eder.
        # Shift = "taşı" önerisi (offscreen'de önerilen eylemi Move yapmanın yolu).
        mime = self._mime()                             # olaylar yalnız işaretçi tutar: canlı kalmalı

        def events():
            args = (QPointF(5, 5), Qt.CopyAction | Qt.MoveAction, mime, Qt.LeftButton, Qt.ShiftModifier)
            return [("dragEnterEvent", QDragEnterEvent(*args)), ("dragMoveEvent", QDragMoveEvent(*args)),
                    ("dropEvent", QDropEvent(*args))]

        plain = QPlainTextEdit()                        # senaryo denetimi: sıradan kutu Move'u kabul eder
        for name, e in events():
            self.assertEqual(e.proposedAction(), Qt.MoveAction)
            getattr(plain, name)(e)
            self.assertEqual(e.dropAction(), Qt.MoveAction)

        p = self._panel()
        p.add_item("EXISTING", "old note")
        note = p.items[0].note
        for name, e in events():
            with self.subTest(event=name):
                getattr(note, name)(e)
                self.assertTrue(e.isAccepted())
                self.assertEqual(e.dropAction(), Qt.CopyAction,
                                 "Move kabul edilirse Qt metni kaynak kutudan SİLER")
        self.assertIn("SECRETWORD", note.toPlainText(), "bırakılan metin nota eklenir")
        self.assertIn("old note", note.toPlainText())
        self.assertEqual(self._texts(p), ["EXISTING"])

    def test_note_box_still_refuses_non_text_drops(self):
        p = self._panel()
        p.add_item("EXISTING", "old note")
        m = QMimeData()
        m.setData("application/x-bilinmeyen", b"abc")
        e = QDragEnterEvent(QPointF(5, 5), Qt.CopyAction | Qt.MoveAction, m, Qt.LeftButton, Qt.NoModifier)
        p.items[0].note.dragEnterEvent(e)
        self.assertFalse(e.isAccepted())

    def test_real_drag_from_editable_box_never_cuts_the_source(self):
        # guidiger-9: uçtan uca gerçek sürükleme; pano doluyken not kutusu da bırakma yüzeyidir
        p = subprocess.run(
            [sys.executable, "-c", "from tests.test_gui_misc import _drag_scenarios; _drag_scenarios()"],
            cwd=str(_env.ROOT), env=dict(os.environ, QT_QPA_PLATFORM="minimal"),
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        line = next((ln for ln in p.stdout.splitlines() if ln.startswith("RESULT ")), None)
        if line is None and "platform plugin" in p.stderr:
            self.skipTest("Qt 'minimal' platform eklentisi yok")
        self.assertIsNotNone(line, f"rc={p.returncode:#x}\n{p.stdout}\n{p.stderr}")
        got = json.loads(line[len("RESULT "):])
        self.assertEqual(got.pop("platform"), "minimal")
        for name, r in got.items():
            with self.subTest(target=name):
                self.assertEqual(r["src"], "alpha SECRETWORD omega", "sürüklenen metin kaynaktan silinmemeli")
        self.assertEqual(got["panel"]["items"], [["SECRETWORD", ""]])
        self.assertEqual(got["snippet"]["items"], [["EXISTING", "old note"], ["SECRETWORD", ""]])
        self.assertEqual([it[0] for it in got["note"]["items"]], ["EXISTING"])
        note = got["note"]["items"][0][1]
        self.assertIn("SECRETWORD", note, "not kutusuna bırakılan metin nota kopyalanır")
        self.assertEqual(note.replace("SECRETWORD", ""), "old note")
        # notun kendi içindeki sürükleme taşıma olarak kalır (kopyalanıp çoğalmaz)
        self.assertEqual(got["within_note"]["items"], [["EXISTING", " noteold"]])

    def test_paragraph_separator_becomes_newline(self):
        p = self._panel()
        p.dropEvent(_FakeDrop(self._mime("a\u2029b")))
        self.assertEqual(self._texts(p), ["a\nb"])
        src = (_env.ROOT / "gui" / "pinboard.py").read_text(encoding="utf-8")
        self.assertNotIn("\u2029", src, "kaynakta görünmez U+2029 yerine kaçış dizisi kullanılmalı")

    # -- kalıcılık (guidiger-6)
    def test_roundtrip(self):
        p = self._panel()
        p.add_item("alpha")
        p.add_item("beta", "not")
        # UX planı Aşama 9: kayıtta "anahtar adayı" işareti de durur (eski sürüm alanı yok sayar)
        self.assertEqual(self._disk(), [{"text": "alpha", "note": "", "key": True},
                                        {"text": "beta", "note": "not", "key": True}])
        q = self._panel()
        self.assertEqual(self._texts(q), ["alpha", "beta"])
        self.assertEqual(q.items[1].note.toPlainText(), "not")
        self.assertTrue(q.warn.isHidden())
        self.assertEqual(self._backups(), [])

    def test_corrupt_file_is_backed_up_before_overwrite(self):
        good = json.dumps([{"text": t, "note": "n"} for t in ("A", "B", "C")], indent=2)
        broken = good[:40].encode("utf-8")
        self.store.write_bytes(broken)
        p = self._panel()
        self.assertEqual(self._texts(p), [])
        self.assertFalse(p.warn.isHidden(), "kullanıcı uyarılmalı")
        p.add_item("NEW")
        baks = self._backups()
        self.assertEqual(len(baks), 1, "bozuk dosya üzerine yazılmadan önce yedeklenmeli")
        self.assertEqual(baks[0].read_bytes(), broken)
        # aynı bozuk içerik için her açılışta yeni yedek birikmemeli
        self.store.write_bytes(broken)
        self._panel()
        self.assertEqual(len(self._backups()), 1)
        # farklı bir bozuk içerik eski yedeği EZMEMELİ
        self.store.write_bytes(b"{oops")
        self._panel()
        self.assertEqual(sorted(b.read_bytes() for b in self._backups()), sorted([broken, b"{oops"]))

    def test_bad_entry_does_not_drop_the_rest(self):
        raw = json.dumps([{"text": "A"}, {"text": 123}, "x", {"text": "C", "note": "keep me"},
                          {"text": "D", "note": 5}])
        self.store.write_text(raw, encoding="utf-8")
        p = self._panel()
        self.assertEqual(self._texts(p), ["A", "C", "D"])
        self.assertEqual(p.items[1].note.toPlainText(), "keep me")
        self.assertFalse(p.warn.isHidden())
        self.assertEqual([b.read_text(encoding="utf-8") for b in self._backups()], [raw])

    def test_null_text_entry_is_skipped_not_fatal(self):
        # capraz-12: text=None olan kayıt sonrakilerin yüklenmesini kesmemeli, sonraki kayıt onları silmemeli
        raw = json.dumps([{"text": None, "note": "n"}, {"text": "z", "note": "zn"}])
        self.store.write_text(raw, encoding="utf-8")
        p = self._panel()
        self.assertEqual(self._texts(p), ["z"])
        self.assertFalse(p.warn.isHidden())
        p.items[0].note.insertPlainText("!")
        p.flush()
        # "z" tek karakter ama eski kayıttan gelir: "key" alanı yoksa anahtar adayıdır
        self.assertEqual(self._disk(), [{"text": "z", "note": "!zn", "key": True}])
        self.assertEqual([b.read_text(encoding="utf-8") for b in self._backups()], [raw],
                         "atlanan kaydın bulunduğu özgün dosya yedekte durmalı")

    def test_non_list_root_and_wrong_encoding_are_backed_up(self):
        for raw in (b'{"text": "A"}', json.dumps([{"text": "A"}]).encode("utf-16")):
            with self.subTest(raw=raw[:12]):
                self._clean()
                self.store.write_bytes(raw)
                p = self._panel()
                self.assertEqual(self._texts(p), [])
                self.assertFalse(p.warn.isHidden())
                self.assertEqual([b.read_bytes() for b in self._backups()], [raw])

    def test_utf8_bom_file_loads(self):
        self.store.write_bytes(b"\xef\xbb\xbf" + json.dumps([{"text": "A", "note": "n"}]).encode("utf-8"))
        p = self._panel()
        self.assertEqual(self._texts(p), ["A"])
        self.assertTrue(p.warn.isHidden())
        self.assertEqual(self._backups(), [])

    def test_empty_file_is_an_empty_board(self):
        self.store.write_bytes(b"")
        p = self._panel()
        self.assertEqual(self._texts(p), [])
        self.assertTrue(p.warn.isHidden())
        self.assertEqual(self._backups(), [])

    def test_save_is_atomic(self):
        p = self._panel()
        p.add_item("keep")
        before = self.store.read_bytes()
        with mock.patch.object(self.pb.os, "replace", side_effect=OSError("disk dolu")):
            p.add_item("lost?")
        self.assertEqual(self.store.read_bytes(), before, "yarım yazım eski dosyayı bozmamalı")
        self.assertFalse(p.warn.isHidden(), "kayıt hatası sessizce yutulmamalı")
        p.save()
        self.assertEqual([d["text"] for d in self._disk()], ["keep", "lost?"])
        self.assertTrue(p.warn.isHidden(), "başarılı kayıttan sonra uyarı kalkmalı")

    def test_unwritable_store_is_reported(self):
        blocker = self.store.parent / (self.store.name + ".blk")
        blocker.write_text("x", encoding="utf-8")       # dosya → altına klasör açılamaz
        p = self._panel()
        got = []
        p.storage_problem.connect(got.append)
        with mock.patch.object(self.pb, "STORE", blocker / "pinboard.json"):
            p.add_item("X")
        self.assertEqual(self._texts(p), ["X"])
        self.assertFalse(p.warn.isHidden())
        self.assertEqual(len(got), 1)

    def test_note_edits_are_saved_once_after_a_pause(self):
        p = self._panel()
        p.add_item("item")
        with mock.patch.object(self.pb.os, "replace", wraps=self.pb.os.replace) as rep:
            for ch in "sixteen keypress":
                p.items[0].note.insertPlainText(ch)
            self.assertEqual(rep.call_count, 0, "her tuşta tüm dosya yeniden yazılmamalı")
            _env.pump(900)
            self.assertEqual(rep.call_count, 1)
        self.assertEqual(self._disk()[0]["note"], "sixteen keypress")

    def test_pending_note_is_flushed(self):
        p = self._panel()
        p.add_item("item")
        p.items[0].note.insertPlainText("abc")
        p.flush()
        self.assertEqual(self._disk()[0]["note"], "abc")
        p.show()
        p.items[0].note.insertPlainText("def")
        p.hide()                                        # pencere kapanırken bekleyen not yazılmalı
        self.assertEqual(self._disk()[0]["note"], "abcdef")

    def test_pending_note_survives_main_window_close(self):
        w = _env.make_window()
        w.show()
        w.pinboard.add_item("item")
        w.pinboard.items[0].note.insertPlainText("son not")
        _env.close_window(w)
        self.assertEqual(self._disk()[0]["note"], "son not")

    def test_clear_button_asks_first(self):
        p = self._panel()
        p.add_item("a")
        p.add_item("b")
        btn = next(b for b in p.findChildren(QPushButton) if b.text() == "Panoyu boşalt…")
        with mock.patch.object(self.pb.QMessageBox, "question", return_value=QMessageBox.No) as q:
            btn.click()
            self.assertEqual(q.call_count, 1)
        self.assertEqual(self._texts(p), ["a", "b"])
        with mock.patch.object(self.pb.QMessageBox, "question", return_value=QMessageBox.Yes):
            btn.click()
        self.assertEqual(self._texts(p), [])
        self.assertEqual(self._disk(), [])
        with mock.patch.object(self.pb.QMessageBox, "question", return_value=QMessageBox.Yes) as q:
            btn.click()                                 # boş panoda sorulmaz
            self.assertEqual(q.call_count, 0)

    def test_clear_all_api_does_not_prompt(self):
        p = self._panel()
        p.add_item("a")
        with mock.patch.object(self.pb.QMessageBox, "question", side_effect=AssertionError("soru sorulmamalı")):
            p.clear_all()
        self.assertEqual(self._texts(p), [])


if __name__ == "__main__":
    unittest.main()
