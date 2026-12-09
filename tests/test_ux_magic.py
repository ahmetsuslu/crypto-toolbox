"""Otomatik analiz (Magic) arka plan işçisi — v1.30 B3.

M1  Tek-araç modunda Magic iş parçacığında çalışır; sonuç senkron `rich()` ile aynıdır.
M2  Her başlatma yeni nesildir: eski neslin sonucu (ve ara görüntüsü) atılır.
M3  Durdur: arama o ana kadarki sonuçla biter, liste kaybolmaz, şerit "Durduruldu" der.
M4  Arama sürerken ana döngü akıcıdır (QTimer sondası) ve iptal kısa sürede döner.
M5  Sonuç geldiğinde girdi ya da araç değişmişse bayat sonuç yazılmaz.
"""
from tests import _env

import os
import random
import statistics
import time
import unittest
from unittest import mock

from PySide6.QtCore import QElapsedTimer, QTimer

from core.ops.analysis import AutoAnalyzeOp

MAGIC = AutoAnalyzeOp.name


def _letters(n, seed=1):
    r = random.Random(seed)
    return "".join(r.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ ") for _ in range(n))


class _Base(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, {"CRYPTO_TOOLBOX_MAGIC_SYNC": "0"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.w = _env.make_window()
        self.addCleanup(_env.close_window, self.w)
        self.w._select_tool_by_name(MAGIC)
        _env.pump(20)

    def wait_done(self, timeout=15.0):
        t0 = time.monotonic()
        while self.w._magic_worker is not None and time.monotonic() - t0 < timeout:
            _env.pump(5)
        self.assertIsNone(self.w._magic_worker, "Magic işçisi zamanında bitmedi")
        _env.pump(5)

    def run_magic(self, text):
        self.w.input.setPlainText(text)
        _env.pump(5)
        self.w.run_op()
        self.wait_done()


class WorkerTest(_Base):
    def test_runs_in_a_worker_and_matches_the_synchronous_result(self):
        text = "U0dWc2JHOGdWMjl5YkdRPQ=="          # b64(b64("Hello World"))
        self.w.input.setPlainText(text)
        _env.pump(5)
        self.w.run_op()
        self.assertIsNotNone(self.w._magic_worker, "Magic arka planda başlamadı")
        self.wait_done()
        shown = self.w.output.toPlainText()
        vals = self.w._effective_values(self.w.current_op, self.w.params.values(),
                                        self.w._tool_linked(self.w.current_op))
        st = AutoAnalyzeOp().rich(text, vals)
        self.w.output.set_magic(st)
        self.assertEqual(shown, self.w.output.toPlainText())
        self.assertIn("Hello World", shown)

    def test_old_generation_results_are_dropped(self):
        self.run_magic("SGVsbG8gV29ybGQ=")
        before = self.w.output.toPlainText()
        old = self.w._magic_gen
        self.w.input.setPlainText("aGk=")
        _env.pump(5)
        self.w.run_op()
        self.assertEqual(self.w._magic_gen, old + 1)
        # eski neslin geç gelen sonucu ve ara görüntüsü yok sayılır
        fake = AutoAnalyzeOp().rich("eHl6", {"depth": 3})
        self.w._on_magic_done(old, fake)
        self.w._on_magic_progress(old, {"nodes": 999, "elapsed": 9.9, "ranked_total": 9, "ranked": []})
        self.assertNotIn("999 düğüm", self.w.magic_strip.label.text())
        self.wait_done()
        self.assertNotEqual(self.w.output.toPlainText(), before)
        self.assertNotIn("xyz", self.w.output.toPlainText().split("İLK TUR")[0])

    def test_stale_result_is_not_written_after_input_changes(self):
        self.w.input.setPlainText("SGVsbG8gV29ybGQ=")
        _env.pump(5)
        self.w.run_op()
        gen = self.w._magic_gen
        st = AutoAnalyzeOp().rich("SGVsbG8gV29ybGQ=", {"depth": 3})
        self.w._magic_worker.requestInterruption()
        self.w.input.blockSignals(True)
        self.w.input.setPlainText("başka girdi")
        self.w.input.blockSignals(False)
        out_before = self.w.output.toPlainText()
        self.w._on_magic_done(gen, st)
        self.assertEqual(self.w.output.toPlainText(), out_before)

    def test_stop_keeps_the_list_and_says_stopped(self):
        text = _letters(20480)
        self.w.params.set_values({"depth": 20})
        self.w.input.setPlainText(text)
        _env.pump(5)
        self.w.run_op()
        _env.pump(30)
        self.w._stop_magic()
        self.wait_done()
        self.assertTrue(self.w.magic_strip.label.text().startswith("Durduruldu")
                        or "aday" in self.w.statusBar().currentMessage())
        self.assertIn("GİRDİ PROFİLİ", self.w.output.toPlainText())


class ThreadSafetyTest(_Base):
    def test_recipe_run_on_the_main_thread_while_the_worker_runs(self):
        """İşçi koşarken ana iş parçacığı aynı girdiyle Magic çalıştırır: iki sonuç birbirine ve
        senkron rich()'e eşit (süresiz kip), istisna yok."""
        text = _letters(4000, 9)
        p = {"depth": 4, "time_budget": None}
        ref = AutoAnalyzeOp().rich(text, p)
        from gui.magic_worker import MagicWorker
        got = {}
        wk = MagicWorker(1, AutoAnalyzeOp(), text, p)
        wk.done.connect(lambda gen, st: got.setdefault("worker", st))
        wk.start()
        main = AutoAnalyzeOp().rich(text, p)
        wk.wait(30000)
        _env.pump(10)

        def sig(st):
            return [(round(sc, 9), [(a, r) for a, _p, r, *_ in steps]) for sc, steps in st["ranked"]]
        self.assertEqual(sig(main), sig(ref))
        self.assertEqual(sig(got["worker"]), sig(ref))


class ResponsivenessTest(_Base):
    """Ana döngü gecikmesi: 5 ms'lik QTimer tiki arama sürerken ne kadar gecikiyor."""

    def probe(self, text, depth):
        self.w.params.set_values({"depth": depth})
        self.w.input.setPlainText(text)
        _env.pump(5)
        delays = []
        clock = QElapsedTimer()
        timer = QTimer()
        timer.setInterval(5)
        last = [None]

        def tick():
            now = clock.elapsed()
            if last[0] is not None:
                delays.append(now - last[0])
            last[0] = now
        timer.timeout.connect(tick)
        clock.start()
        timer.start()
        self.w.run_op()
        self.wait_done(30)
        timer.stop()
        return delays

    def test_main_loop_stays_responsive(self):
        for n in (1024, 20480):
            delays = self.probe(_letters(n, n), 6)
            with self.subTest(n=n):
                if len(delays) < 3:
                    continue                 # arama tik aralığından kısa sürdü
                self.assertLessEqual(statistics.median(delays), 25, delays)
                self.assertLessEqual(max(delays), 50, delays)

    def test_cancel_latency(self):
        for n, limit in ((1024, 0.1), (20480, 0.3), (480 * 1024, 0.5)):
            text = _letters(n, n + 1)
            self.w.params.set_values({"depth": 20})
            self.w.input.setPlainText(text)
            _env.pump(5)
            self.w.run_op()
            worker = self.w._magic_worker
            _env.pump(20)
            t0 = time.monotonic()
            worker.requestInterruption()
            worker.wait(5000)
            dt = time.monotonic() - t0
            self.wait_done()
            with self.subTest(n=n):
                self.assertLessEqual(dt, limit)


if __name__ == "__main__":
    unittest.main()
