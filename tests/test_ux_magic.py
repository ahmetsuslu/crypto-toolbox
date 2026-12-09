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


# --------------------------------------------------------------------------- B4
from core.ops.classical import VigenereOp  # noqa: E402

PLAIN = "The quick meeting is moved to the north gate at noon tomorrow please bring the documents"
UP = "".join(c for c in PLAIN.upper() if c.isalpha())
VIG = VigenereOp().run(UP, {"direction": "Encode", "key": "LEMON"})


class _Sync(unittest.TestCase):
    """Senkron kipte (sonuç run_op'tan hemen sonra okunur) ana pencere."""

    def setUp(self):
        self.w = _env.make_window()
        self.addCleanup(lambda: _env.close_window(self.w))

    def magic(self):
        self.w._select_tool_by_name(MAGIC)
        _env.pump(20)

    def set_global_key(self, key):
        self.w.use_global_key.setChecked(True)
        self.w.global_key.setText(key)
        _env.pump(5)
        self.w._key_timer.stop()
        self.w._key_fire()            # gecikmeyi beklemeden (sahte saat)
        _env.pump(5)

    def first_candidate(self):
        text = self.w.output.toPlainText()
        return text.split("ADAYLAR", 1)[1] if "ADAYLAR" in text else ""


class GlobalKeyTest(_Sync):
    def test_global_key_runs_the_keyed_layer(self):
        self.magic()
        self.w.input.setPlainText(VIG)
        _env.pump(5)
        self.w.run_op()
        self.assertNotIn(UP, self.first_candidate())
        self.set_global_key("LEMON")
        self.assertIn(UP, self.first_candidate().split("\n\n")[0])

    def test_old_tool_params_record_still_gets_the_global_key(self):
        import json
        from gui.settings import settings
        _env.close_window(self.w)
        st = settings()
        st.setValue("toolParams", json.dumps({MAGIC: {"depth": 5}}))
        st.sync()
        self.w = _env.make_window(fresh=False)
        self.magic()
        vals = self.w.params.values()
        self.assertEqual(vals["depth"], 5)
        self.assertEqual(vals["key_sources"], "Anahtar + işaretli Pano")
        self.w.input.setPlainText(VIG)
        _env.pump(5)
        self.set_global_key("LEMON")
        self.assertIn(UP, self.first_candidate().split("\n\n")[0])

    def test_debounce_ten_keystrokes_run_once(self):
        self.magic()
        self.w.input.setPlainText(VIG)
        _env.pump(5)
        self.w.use_global_key.setChecked(True)
        runs = []
        orig = self.w.run_op
        with mock.patch.object(self.w, "run_op", side_effect=lambda *a: (runs.append(1), orig())):
            for ch in "LEMONLEMON":
                self.w.global_key.setText(self.w.global_key.text() + ch)
                _env.pump(1)
            self.assertEqual(runs, [])           # yazarken hiç çalışmadı
            _env.pump(self.w._LIVE_DELAY_MS + 150)
        self.assertEqual(len(runs), 1)


class PinnedKeysTest(_Sync):
    def setUp(self):
        super().setUp()
        self.magic()
        self.w.input.setPlainText(VIG)
        _env.pump(5)
        self.pb = self.w.pinboard
        self.calls = []
        self.w._key_timer.timeout.disconnect()
        self.w._key_timer.timeout.connect(lambda: self.calls.append(self.w._key_pending))

    def settle(self):
        _env.pump(800)           # pano 300 ms + anahtar gecikmesi 200 ms (+ pay)

    def test_marked_pin_feeds_magic_and_each_change_reruns_once(self):
        it = self.pb.add_item("WRONG", key=True)
        self.settle()
        self.assertEqual(len(self.calls), 1, "işaretli madde ekleme")
        good = self.pb.add_item("LEMON", note="bulmaca anahtarı", key=True)
        self.settle()
        self.assertEqual(len(self.calls), 2)
        vals = self.w._effective_values(self.w.current_op, self.w.params.values(), True)
        self.assertEqual(vals["_pinned_keys"], [("WRONG", "Pano #1"), ("LEMON", "bulmaca anahtarı")])
        st = AutoAnalyzeOp().rich(VIG, vals)
        self.assertEqual(st["ranked"][0][1][-1][2], UP)
        spec = st["ranked"][0][1][-1][3]
        self.assertEqual((spec["key_source"], spec["key_label"]), ("pinned", "bulmaca anahtarı"))
        # not düzenleme, taşıma, işaret kaldırma, silme: her biri tam 1 kez
        good.note.setPlainText("yeni not")
        self.settle()
        self.assertEqual(len(self.calls), 3, "not düzenleme")
        self.pb.move_item(good, -1)
        self.settle()
        self.assertEqual(len(self.calls), 4, "taşıma")
        it.set_key(False)
        self.settle()
        self.assertEqual(len(self.calls), 5, "işaret kaldırma")
        # işaretsiz kartın düzenlenmesi tetiklemez
        it.note.setPlainText("işaretsiz kartın notu")
        self.settle()
        self.assertEqual(len(self.calls), 5, "işaretsiz kart")
        self.pb._remove(good)
        self.settle()
        self.assertEqual(len(self.calls), 6, "silme")

    def test_field_only_source_ignores_the_pinboard(self):
        self.pb.add_item("LEMON", key=True)
        self.settle()
        vals = dict(self.w.params.values(), key_sources="Yalnız anahtar alanı")
        eff = self.w._effective_values(self.w.current_op, vals, True)
        self.assertNotIn("_pinned_keys", eff)


class PersistenceTest(_Sync):
    def test_pinned_keys_never_reach_saved_records(self):
        self.w.pinboard.add_item("LEMON", key=True)
        _env.pump(400)
        self.w._select_tool_by_name(MAGIC)
        _env.pump(20)
        self.w.input.setPlainText(VIG)
        self.w.run_op()
        self.w._add_to_recipe(MAGIC, as_child=False)
        _env.pump(20)
        node = self.w.recipe[-1]
        self.assertEqual(node["values"]["key_sources"], "Yalnız anahtar alanı")
        self.w._run_recipe()
        self.assertNotIn("_pinned_keys", node["values"])
        self.assertNotIn("_key_source", node["values"])
        self.w._save_state()
        st = self.w._settings()
        for name in ("toolParams", "recipe"):
            raw = self.w._text_value(st, name) or ""
            self.assertNotIn("_pinned_keys", raw, name)
            self.assertNotIn("_key_source", raw, name)

    def test_unlinked_manual_key_is_remembered(self):
        self.w._select_tool_by_name(MAGIC)
        _env.pump(20)
        self.w._key_unlinked.add(MAGIC)
        self.w.params.set_values(dict(self.w.params.values(), key="ELLE"))
        _env.close_window(self.w)
        self.w = _env.make_window(fresh=False)
        self.w._select_tool_by_name(MAGIC)
        _env.pump(20)
        self.assertEqual(self.w.params.values()["key"], "ELLE")


class OldRecipeNodeTest(unittest.TestCase):
    def test_old_magic_node_keeps_the_pinboard_off(self):
        from gui import recipe_engine as engine
        from core.ops import build_registry
        reg = build_registry()
        roots = engine.deserialize([{"op": MAGIC, "values": {"depth": 4}}], reg)
        self.assertEqual(roots[0]["values"]["key_sources"], "Yalnız anahtar alanı")
        self.assertEqual(roots[0]["values"]["key"], "")
        self.assertFalse(roots[0]["key_linked"])
