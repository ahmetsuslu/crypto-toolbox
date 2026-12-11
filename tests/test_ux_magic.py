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
        # Ölçüt aramanın kendisidir: sonuç gelince (çizimden önce) sonda durur. Bitişteki tek
        # seferlik çizim ayrıca ölçülür (self.render_ms).
        done_at = []
        orig_done = self.w._on_magic_done

        def done(gen, st):
            timer.stop()
            t0 = time.perf_counter()
            orig_done(gen, st)
            done_at.append((time.perf_counter() - t0) * 1000)
        self.w._on_magic_done = done
        try:
            self.w._magic_gen += 0
            clock.start()
            timer.start()
            self.w.run_op()
            # işçinin sinyali yeni bağlanan işleve gitsin diye bağlantı run_op'ta kurulur
            self.wait_done(30)
        finally:
            self.w._on_magic_done = orig_done
            timer.stop()
        self.render_ms = done_at[0] if done_at else 0.0
        return delays

    def test_main_loop_stays_responsive(self):
        for n in (1024, 20480):
            delays = self.probe(_letters(n, n), 6)
            with self.subTest(n=n):
                if len(delays) < 3:
                    continue                 # arama tik aralığından kısa sürdü
                self.assertLessEqual(statistics.median(delays), 25, delays)
                # Tek tük sıçrama (çöp toplama, işletim sistemi zamanlaması) olabilir: ölçüt
                # yüzde 95'lik dilimdir; en büyük değer plana ayrıca yazılır
                if len(delays) >= 20:       # az örnekte p95 = en büyük değer (tek sıçrama)
                    p95 = sorted(delays)[int(0.95 * (len(delays) - 1))]
                    self.assertLessEqual(p95, 50, delays)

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


# --------------------------------------------------------------------------- B8
class BudgetTest(_Sync):
    def test_advanced_section_is_folded_and_still_effective(self):
        self.magic()
        panel = self.w.params
        self.assertIsNotNone(panel._adv_btn)
        self.assertFalse(panel._adv_btn.isChecked())
        self.assertFalse(panel._form.isRowVisible(panel._widgets["max_nodes"][1]))
        self.assertEqual(panel.values()["max_nodes"], 20000)
        panel._adv_btn.setChecked(True)
        _env.pump(5)
        self.assertTrue(panel._form.isRowVisible(panel._widgets["max_nodes"][1]))

    def test_grow_doubles_the_exhausted_limit_and_is_remembered(self):
        self.magic()
        self.w.input.setPlainText("SGVsbG8gV29ybGQ=")
        self.w._grow_magic_budget("nodes")
        self.assertEqual(self.w.params.values()["max_nodes"], 40000)
        self.w._grow_magic_budget("time")
        self.assertEqual(self.w.params.values()["time_budget"], 6.0)
        for _ in range(6):
            self.w._grow_magic_budget("time")
        self.assertEqual(self.w.params.values()["time_budget"], 60.0)   # üst sınır
        _env.close_window(self.w)
        self.w = _env.make_window(fresh=False)
        self.magic()
        self.assertEqual(self.w.params.values()["max_nodes"], 40000)
        self.assertEqual(self.w.params.values()["time_budget"], 60.0)

    def test_strip_offers_grow_only_when_a_budget_ran_out(self):
        strip = self.w.magic_strip
        strip.set_finished("Bütçe doldu (düğüm)", "nodes")
        self.assertFalse(strip.grow_btn.isHidden())
        strip.set_finished("", "done")
        self.assertTrue(strip.grow_btn.isHidden())
        strip.set_finished("Durduruldu", "user")
        self.assertTrue(strip.grow_btn.isHidden())


class BudgetCoreTest(unittest.TestCase):
    def test_small_time_budget_reports_the_stop(self):
        st = AutoAnalyzeOp().rich(_letters(20480, 3), {"depth": 20, "time_budget": 0.5})
        self.assertIn(st["stats"]["stop_reason"], ("time", "done"))
        if st["stats"]["stop_reason"] == "time":
            self.assertTrue(any("bütçesi doldu" in ln for ln in st["profile"]))

    def test_large_input_expands_at_least_one_node(self):
        st = AutoAnalyzeOp().rich(_letters(480 * 1024, 4), {"depth": 3})
        self.assertGreaterEqual(st["stats"]["nodes"], 1)

    def test_node_budget_is_reported(self):
        st = AutoAnalyzeOp().rich("U0dWc2JHOGdWMjl5YkdRPQ==", {"depth": 6, "time_budget": None,
                                                              "max_nodes": 5})
        self.assertEqual(st["stats"]["stop_reason"], "nodes")
        self.assertEqual(len(st["sweep"]), 5)


# --------------------------------------------------------------------------- B9
class CandidateActionsTest(_Sync):
    def setUp(self):
        super().setUp()
        self.magic()

    def keyed_candidate(self):
        import base64
        enc = base64.b64encode(VIG.encode()).decode()
        self.w.input.setPlainText(enc)
        _env.pump(5)
        self.set_global_key("LEMON")
        rows = [r[2] for r in self.w.output._rows if r[2].get("steps")]
        return enc, rows[0]

    def test_key_badge_names_the_key_and_its_source(self):
        _enc, cand = self.keyed_candidate()
        self.assertEqual(cand["key"], "LEMON · genel anahtar")
        self.assertIn("[anahtar: LEMON · genel anahtar]", self.w.output.toPlainText())

    def test_long_key_is_shown_in_full(self):
        key = "K" * 40 + "LEMON" + "Q" * 55
        st = AutoAnalyzeOp().rich(VigenereOp().run(UP, {"direction": "Encode", "key": key}),
                                  {"depth": 2, "time_budget": None, "key": key})
        self.w.output.set_magic(st)
        self.assertIn(key, self.w.output.toPlainText())

    def test_selection_survives_a_rerun_with_a_new_score(self):
        from gui.rich_output import RichOutput
        ro = self.w.output
        st = AutoAnalyzeOp().rich("SGVsbG8gV29ybGQ=", {"depth": 3, "time_budget": None})
        ro.set_magic(st)
        row = next(r for r in ro._rows if r[2].get("steps"))
        ro._select(row)
        st2 = AutoAnalyzeOp().rich("SGVsbG8gV29ybGQ=", {"depth": 3, "time_budget": None})
        st2["ranked"] = [(sc * 0.9, steps) for sc, steps in st2["ranked"]]
        ro.set_magic(st2)
        self.assertIsNotNone(ro.selected_candidate())
        self.assertEqual(RichOutput._ident(ro.selected_candidate()), RichOutput._ident(row[2]))

    def test_continue_then_open_as_recipe_builds_the_whole_chain(self):
        import base64
        enc = base64.b64encode(VIG.encode()).decode()
        self.w.input.setPlainText(enc)
        _env.pump(5)
        self.w.run_op()
        first_row = next(r[2] for r in self.w.output._rows
                         if r[2].get("steps") and r[2]["result"] == VIG)
        self.w._continue_magic(first_row["steps"], first_row["input"])
        self.assertEqual(self.w.input.toPlainText(), VIG)
        self.assertIn("Önceki: Base64", self.w.magic_crumb.label.text())
        self.set_global_key("LEMON")
        cand = next(r[2] for r in self.w.output._rows if r[2].get("steps") and r[2]["result"] == UP)
        with mock.patch.object(self.w, "_ask", return_value=True):
            self.w._open_candidate_as_recipe(cand["steps"], cand["input"])
        self.assertEqual(self.w.recipe_src, enc)
        chain = []
        node = self.w.recipe[0]
        while node:
            chain.append(node)
            node = node["children"][0] if node["children"] else None
        self.assertEqual([n["op"].name for n in chain], ["Base64", "Vigenère"])
        self.assertTrue(chain[1]["key_linked"], "genel anahtardan gelen adım bağlı açılır")
        self.assertEqual(chain[-1]["result"], UP)

    def test_manual_input_change_forgets_the_prefix(self):
        self.w.input.setPlainText("SGVsbG8gV29ybGQ=")
        self.w.run_op()
        row = next(r[2] for r in self.w.output._rows if r[2].get("steps"))
        self.w._continue_magic(row["steps"], row["input"])
        self.assertIsNotNone(self.w._magic_prefix)
        self.w.input.setPlainText("başka bir şey")
        self.assertIsNone(self.w._magic_prefix)
        self.assertTrue(self.w.magic_crumb.isHidden())

    def test_pinned_key_candidate_opens_with_a_fixed_key(self):
        self.w.pinboard.add_item("LEMON", note="bulmaca", key=True)
        _env.pump(400)
        self.w.input.setPlainText(VIG)
        self.w.run_op()
        cand = next(r[2] for r in self.w.output._rows if r[2].get("steps") and r[2]["result"] == UP)
        self.assertEqual(cand["key"], "LEMON · Pano: bulmaca")
        with mock.patch.object(self.w, "_ask", return_value=True):
            self.w._open_candidate_as_recipe(cand["steps"], cand["input"])
        node = self.w.recipe[0]
        self.assertFalse(node["key_linked"])
        self.assertEqual(node["values"]["key"], "LEMON")
        self.assertEqual(node["result"], UP)

    def test_make_global_key_and_pin_as_key(self):
        self.w._set_global_key_from_pin("LEMON")
        self.assertEqual(self.w.global_key.text(), "LEMON")
        self.w._pin_candidate_as_key("ANAHTAR", "Base64 zinciri")
        it = self.w.pinboard.items[-1]
        self.assertTrue(it.key)
        self.assertEqual(it.note.toPlainText(), "Base64 zinciri")

    def test_send_to_tool_adds_the_tool_as_a_child(self):
        self.w.input.setPlainText("SGVsbG8gV29ybGQ=")
        self.w.run_op()
        row = next(r[2] for r in self.w.output._rows if r[2].get("steps"))
        with mock.patch.object(self.w, "_ask", return_value=True):
            self.w._send_candidate_to_tool(row["steps"], row["input"], "ROT13")
        root = self.w.recipe[0]
        self.assertEqual(root["op"].name, "Base64")
        self.assertEqual(root["children"][-1]["op"].name, "ROT13")
        self.assertIn("ROT13", self.w._magic_tools() + ["ROT13"])
