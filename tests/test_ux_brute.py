"""UX planı Aşama 8a / 8b (akış) / 8c: ortak pencere tabanı, akış metni ve penceresi,
aday tablosu (model, süzgeç, tablo) ve Tam Brute-Force penceresi."""
from tests import _env

import json
import time
import unittest
from unittest import mock

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

KEY91 = "LEMON" * 18 + "K"          # 91 karakterlik anahtar


def _settings():
    from gui.settings import settings
    return settings()


def _clear_settings():
    s = _settings()
    s.remove("dlg")
    s.remove("brute/families")
    s.remove("brute/options")
    s.sync()


def _fake_result(n_ranked=3, n_other=2, extra_ranked=(), extra_other=()):
    ranked = [(0.9 - i / 100.0, [("Base64", "—", f"ara {i}"), ("ROT13", "—", f"attack at dawn {i}")])
              for i in range(n_ranked)] + list(extra_ranked)
    other = [(0.3 - i / 1000.0, [("Hex", "", f"readable token {i}")]) for i in range(n_other)] + list(extra_other)
    return {"profile": ["Uzunluk: 5 karakter", "Taranan düğüm: 7", "Anahtar havuzu (son): 1"],
            "ranked": ranked, "other": other, "sweep": [("Base64", "abc"), ("Hex", None)],
            "input": "abcde", "depth": 4, "keys": [""], "nodes": 7, "stop_reason": "done"}


def _big_result(n):
    """n sahte aday: yarısı aday, yarısı diğer okunur çıktı."""
    half = n // 2
    ranked = [(0.99 - i / n, [("Base64", "—", f"ara metin {i}"),
                              ("Vigenère", f"anahtar=KEY{i % 97}", f"attack at dawn number {i} " + "x" * (i % 300))])
              for i in range(half)]
    other = [(0.5 - i / n / 2, [("Hex", "", f"other readable {i}")]) for i in range(n - half)]
    return {"profile": [], "ranked": ranked, "other": other, "sweep": [], "input": "abc", "depth": 4, "keys": [""]}


def _best_of(fn, runs=3):
    """Makine yüküne dayanıklı ölçüm: en iyi süre (sn)."""
    best = None
    for _ in range(runs):
        t = time.perf_counter()
        fn()
        dt = time.perf_counter() - t
        best = dt if best is None else min(best, dt)
    return best


# ------------------------------------------------------------------ ayarlar + ToolWindow
class SettingsTest(unittest.TestCase):
    def test_same_rule_as_main_window(self):
        _env.qapp()
        from core.appdirs import settings_ini
        from gui.main_window import MainWindow
        from gui.settings import settings
        a, b = settings(), MainWindow._settings()
        self.assertEqual(a.fileName(), b.fileName())
        self.assertEqual(a.format(), b.format())
        self.assertEqual(a.fileName().replace("\\", "/"), str(settings_ini()).replace("\\", "/"))


class ToolWindowTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        _clear_settings()
        self.addCleanup(_clear_settings)

    def _window(self, name="t_geo"):
        from gui.tool_window import ToolWindow
        w = ToolWindow(name, "Deneme")
        w.resize(400, 300)
        self.addCleanup(lambda: (w.deleteLater(), _env.pump(5)))
        return w

    def test_flags_have_min_max_and_close_without_help(self):
        w = self._window()
        f = w.windowFlags()
        self.assertTrue(f & Qt.WindowMaximizeButtonHint)
        self.assertTrue(f & Qt.WindowMinimizeButtonHint)
        self.assertTrue(f & Qt.WindowCloseButtonHint)
        self.assertFalse(f & Qt.WindowContextHelpButtonHint)
        self.assertEqual(w.windowTitle(), "Deneme")

    def test_geometry_survives_close_and_reopen(self):
        for how in ("close", "accept", "reject"):
            with self.subTest(how=how):
                w = self._window()
                _env.show_hidden(w, 30)
                w.resize(733, 511)
                _env.pump(30)
                getattr(w, how)()
                _env.pump(20)
                self.assertTrue(_settings().contains("dlg/t_geo/geometry"))
                again = self._window()
                self.assertEqual(again.size().width(), 400, "kurucudaki varsayılan boyut")
                _env.show_hidden(again, 30)
                self.assertEqual((again.width(), again.height()), (733, 511))
                again.close()
                _settings().remove("dlg/t_geo")

    def test_corrupt_geometry_is_ignored(self):
        _settings().setValue("dlg/t_geo/geometry", "bozuk")
        w = self._window()
        _env.show_hidden(w, 30)
        self.assertEqual((w.width(), w.height()), (400, 300))
        w.close()

    def test_buttons_never_auto_default_and_roles_order(self):
        from gui.tool_window import ToolWindow
        w = self._window()
        a = w.add_button("A", role="start")
        b = w.add_button("B", role="start")
        c = w.add_button("C")
        d = w.add_button("D", role="end")
        extra = QPushButton("body", w)          # sonradan, alt satır dışında eklenen düğme
        w.body.addWidget(extra)
        for btn in (a, b, c, d):
            self.assertIs(btn.autoDefault(), False)
        _env.show_hidden(w, 20)
        self.assertEqual([x.autoDefault() for x in w.findChildren(QPushButton)], [False] * 5)
        order = [w.buttons.itemAt(i).widget() for i in range(w.buttons.count())]
        self.assertEqual([x.text() if x else "|" for x in order], ["A", "B", "|", "C", "D"])
        with self.assertRaises(ValueError):
            w.add_button("x", role="middle")
        self.assertTrue(issubclass(ToolWindow, __import__("PySide6.QtWidgets", fromlist=["QDialog"]).QDialog))
        w.close()

    def test_add_button_connects_slot(self):
        w = self._window()
        hits = []
        btn = w.add_button("Tık", lambda: hits.append(1), tip="ipucu")
        btn.click()
        self.assertEqual(hits, [1])
        self.assertEqual(btn.toolTip(), "ipucu")


# ------------------------------------------------------------------ akış
class FormatFlowTest(unittest.TestCase):
    def test_triple_and_quadruple_steps(self):
        from gui.flow import format_flow
        triple = [("Base64", "—", "abc"), ("ROT13", "", "nop")]
        quad = [("Base64", "—", "abc", {"op": "Base64", "values": {"direction": "Decode"}}),
                ("ROT13", "", "nop", {"op": "ROT13", "values": {}})]
        a, b = format_flow(triple, "YWJj"), format_flow(quad, "YWJj")
        self.assertEqual(a, b, "dördüncü öğe parametre metninde zaten görünenleri yinelemez")
        self.assertTrue(a.startswith("Tam akış — 2 adım\n\nGİRDİ:\n  YWJj\n"))
        self.assertIn("ADIM 1 — Base64\n  ↳ abc", a)
        self.assertTrue(a.endswith("NİHAİ SONUÇ:\n  nop"))

    def test_91_character_key_is_shown_in_full(self):
        from gui.flow import format_flow
        text = format_flow([("Vigenère", f"anahtar={KEY91}", "attack at dawn")], "LXFOPV")
        self.assertIn(f"[anahtar={KEY91}]", text)
        self.assertNotIn("…", text)
        # eski biçimde kısaltılmış parametre: dördüncü öğedeki tam anahtar ayrıca yazılır
        short = KEY91[:16] + "…"
        text = format_flow([("Vigenère", f"anahtar={short}", "attack at dawn",
                             {"op": "Vigenère", "values": {"direction": "Decode", "key": KEY91}})], "x")
        self.assertIn(f"  tam parametreler: direction=Decode, key={KEY91}\n", text)

    def test_nothing_is_cut_and_newlines_are_marked(self):
        from gui.flow import format_flow
        long = "L" * 20000
        text = format_flow([("Hex", "", "a\nb"), ("Base64", "", long)], "x\ny")
        self.assertIn("  x⏎y", text)
        self.assertIn("↳ a⏎b", text)
        self.assertIn(long, text)
        self.assertEqual(format_flow([], ""), "Tam akış — 0 adım\n\nNİHAİ SONUÇ:\n  ")

    def test_chain_name(self):
        from gui.flow import chain_name
        self.assertEqual(chain_name([("Base64", "", "a"), ("ROT13", "", "b", {})]), "Base64 → ROT13")
        self.assertEqual(chain_name([]), "")


class FlowWindowTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        _clear_settings()
        from gui.flow import FlowDialog
        self.steps = [("Base64", "—", "ara"), ("Vigenère", f"anahtar={KEY91}", "attack at dawn")]
        self.dlg = FlowDialog(self.steps, "YXJh")
        self.addCleanup(lambda: (self.dlg.deleteLater(), _env.pump(5), _clear_settings()))

    def test_is_a_tool_window_with_the_standard_buttons(self):
        from gui.tool_window import ToolWindow
        self.assertIsInstance(self.dlg, ToolWindow)
        self.assertEqual(self.dlg.settings_key(), "dlg/flow/geometry")
        texts = [b.text() for b in self.dlg.findChildren(QPushButton)]
        self.assertEqual(texts, ["Nihai sonucu girdiye", "Pano'ya ekle", "Reçete olarak aç",
                                 "Nihai sonucu kopyala", "Tüm akışı kopyala", "Kapat"])
        self.assertIn(KEY91, self.dlg.view.toPlainText())

    def _btn(self, text):
        return next(b for b in self.dlg.findChildren(QPushButton) if b.text() == text)

    def test_signals(self):
        got = []
        self.dlg.send_to_input.connect(lambda t: got.append(("input", t)))
        self.dlg.pin_requested.connect(lambda t, n: got.append(("pin", t, n)))
        self.dlg.open_as_recipe.connect(lambda s, i: got.append(("recipe", s, i)))
        for t in ("Nihai sonucu girdiye", "Pano'ya ekle", "Reçete olarak aç"):
            self._btn(t).click()
        self.assertEqual(got[0], ("input", "attack at dawn"))
        self.assertEqual(got[1], ("pin", "attack at dawn", "Base64 → Vigenère"))
        self.assertEqual(got[2][0], "recipe")
        self.assertEqual([tuple(s) for s in got[2][1]], self.steps)
        self.assertEqual(got[2][2], "YXJh")

    def test_empty_flow_disables_the_signal_buttons(self):
        self.dlg.set_flow([], "")
        for t in ("Nihai sonucu girdiye", "Pano'ya ekle", "Reçete olarak aç"):
            self.assertFalse(self._btn(t).isEnabled(), t)
        self.dlg.set_flow(self.steps[:1], "z")
        self.assertTrue(self._btn("Nihai sonucu girdiye").isEnabled())
        self.assertEqual(self.dlg.final_text(), "ara")
        self.assertEqual(self.dlg.input_text(), "z")

    def test_action_buttons_without_listener_are_hidden(self):
        _env.show_hidden(self.dlg, 20)
        self.assertFalse(any(self._btn(t).isVisible()
                             for t in ("Nihai sonucu girdiye", "Pano'ya ekle", "Reçete olarak aç")))
        self.assertTrue(self._btn("Tüm akışı kopyala").isVisible())
        self.dlg.hide()
        self.dlg.pin_requested.connect(lambda *_a: None)
        _env.show_hidden(self.dlg, 20)
        self.assertEqual([self._btn(t).isVisible() for t in ("Nihai sonucu girdiye", "Pano'ya ekle",
                                                              "Reçete olarak aç")], [False, True, False])

    def test_copy_all_copies_the_full_flow(self):
        import gui.flow as gf
        clip = mock.Mock()
        with mock.patch.object(gf.QApplication, "clipboard", return_value=clip):
            self._btn("Tüm akışı kopyala").click()
        self.assertEqual(clip.setText.call_args[0][0], gf.format_flow(self.steps, "YXJh"))


# ------------------------------------------------------------------ hücre metni
class CellTextTest(unittest.TestCase):
    def test_limit_note_and_newlines(self):
        from gui.candidates import CELL_LIMIT, cell_text
        self.assertEqual(CELL_LIMIT, 4096)
        self.assertEqual(cell_text("a\nb"), "a⏎b")
        self.assertEqual(cell_text("x" * 4096), "x" * 4096)
        long = "y" * 10000
        self.assertEqual(cell_text(long), "y" * 4096 + " · toplam 10000 kr — tamamı ayrıntıda")
        self.assertNotIn("…", cell_text(long))
        self.assertEqual(cell_text(None), "")


# ------------------------------------------------------------------ model + süzgeç
class CandidateModelTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        from gui.candidates import CandidateFilter, CandidateModel
        self.model = CandidateModel()
        self.proxy = CandidateFilter()
        self.proxy.setSourceModel(self.model)

    def _rows(self):
        return [self.proxy.index(r, 3).data(Qt.UserRole) for r in range(self.proxy.rowCount())]

    def test_columns_kinds_and_candidate(self):
        from gui.candidates import HEADERS, KIND_ROLE
        self.assertEqual(HEADERS, ("Puan", "Zincir", "Anahtar", "Sonuç", "Uzunluk"))
        res = _fake_result(extra_ranked=[(0.95, [("Vigenère", f"anahtar={KEY91}", "attack at noon")])])
        self.model.set_result(res)
        self.assertEqual(self.model.rowCount(), 6)
        self.assertEqual([self.model.headerData(c, Qt.Horizontal) for c in range(5)], list(HEADERS))
        kinds = [self.model.index(r, 0).data(KIND_ROLE) for r in range(6)]
        self.assertEqual(kinds, ["ranked"] * 4 + ["other"] * 2)
        c = self.model.candidate(3)
        self.assertEqual(set(c), {"score", "steps", "key", "chain", "result", "kind"})
        self.assertEqual((c["key"], c["chain"], c["result"], c["kind"]),
                         (KEY91, "Vigenère", "attack at noon", "ranked"))
        self.assertEqual(self.model.candidate(4)["kind"], "other")
        idx = lambda col: self.model.index(3, col)      # noqa: E731
        self.assertEqual(idx(0).data(Qt.UserRole), 0.95)
        self.assertEqual(idx(0).data(), "95.0%")
        self.assertEqual(idx(2).data(), KEY91, "anahtar hücresi tam")
        self.assertEqual(idx(4).data(Qt.UserRole), len("attack at noon"))
        self.model.set_result(None)
        self.assertEqual(self.model.rowCount(), 0)

    def test_long_result_cell_is_capped_but_user_role_is_full(self):
        long = "z" * 10000
        self.model.set_result(_fake_result(0, 0, extra_ranked=[(0.5, [("Hex", "", long)])]))
        cell = self.model.index(0, 3)
        self.assertEqual(cell.data(), "z" * 4096 + " · toplam 10000 kr — tamamı ayrıntıda")
        self.assertEqual(cell.data(Qt.UserRole), long)
        self.assertEqual(self.model.index(0, 4).data(), "10000")

    def test_filter_matches_chain_key_and_result(self):
        res = _fake_result(0, 0, extra_ranked=[
            (0.8, [("Bifid", "anahtar=LEMON", "attack at dawn")]),         # zincirde
            (0.7, [("Vigenère", "anahtar=BIFIDKEY", "hello there")]),      # anahtarda
            (0.6, [("ROT13", "", "the bifid square")]),                   # sonuçta
            (0.5, [("Atbash", "", "nothing here")]),
        ])
        self.model.set_result(res)
        self.proxy.set_text("Bifid")
        self.assertEqual(self._rows(), ["attack at dawn", "hello there", "the bifid square"])
        self.proxy.set_text("  ")
        self.assertEqual(self.proxy.rowCount(), 4)

    def test_filter_is_case_and_turkish_i_insensitive(self):
        res = _fake_result(0, 0, extra_ranked=[(0.9, [("ROT13", "", "İSTANBUL ışık")]),
                                               (0.8, [("ROT13", "", "istanbul")]),
                                               (0.7, [("ROT13", "", "other")])])
        self.model.set_result(res)
        for needle in ("istanbul", "İSTANBUL", "ıstanbul", "Istanbul"):
            with self.subTest(needle=needle):
                self.proxy.set_text(needle)
                self.assertEqual(self.proxy.rowCount(), 2)
        self.proxy.set_text("IŞIK")
        self.assertEqual(self._rows(), ["İSTANBUL ışık"])

    def test_min_score_and_kinds(self):
        self.model.set_result(_fake_result(3, 2))       # puanlar 0.9 0.89 0.88 | 0.3 0.299
        self.proxy.set_min_score(0.885)
        self.assertEqual(self.proxy.rowCount(), 2)
        self.proxy.set_min_score(0)
        self.assertEqual(self.proxy.rowCount(), 5)
        self.proxy.set_kinds({"other"})
        self.assertEqual(self.proxy.rowCount(), 2)
        self.proxy.set_kinds({"ranked", "other"})
        self.proxy.set_text("dawn 1")
        self.assertEqual(self._rows(), ["attack at dawn 1"])

    def test_sorting_is_numeric_and_textual(self):
        res = _fake_result(0, 0, extra_ranked=[
            (0.5, [("b", "", "x" * 10)]), (0.95, [("A", "", "x" * 9)]), (0.1, [("c", "", "x" * 100)])],
            extra_other=[(0.99, [("B2", "", "yy")])])
        self.model.set_result(res)
        p = self.proxy
        p.sort(0, Qt.DescendingOrder)
        self.assertEqual([p.index(r, 0).data(Qt.UserRole) for r in range(4)], [0.95, 0.5, 0.1, 0.99],
                         "puan: adaylar önce, sonra diğer okunur çıktılar")
        p.sort(4, Qt.AscendingOrder)
        self.assertEqual([p.index(r, 4).data(Qt.UserRole) for r in range(4)], [2, 9, 10, 100],
                         "uzunluk sayısal sıralanır (metinsel değil)")
        p.sort(1, Qt.AscendingOrder)
        self.assertEqual([p.index(r, 1).data() for r in range(4)], ["A", "b", "B2", "c"],
                         "metinsel, büyük/küçük harf duyarsız")
        p.sort(-1, Qt.AscendingOrder)
        self.assertEqual([p.index(r, 0).data(Qt.UserRole) for r in range(4)], [0.5, 0.95, 0.1, 0.99])
        p.set_text("x")
        p.sort(4, Qt.DescendingOrder)
        self.assertEqual([p.index(r, 4).data(Qt.UserRole) for r in range(p.rowCount())], [100, 10, 9])

    def test_key_with_commas_is_kept_whole(self):
        from gui.candidates import _step_key
        cases = {
            "anahtar=a,b,c": "a,b,c",
            "anahtar=attack, dawn": "attack, dawn",
            "anahtar=1,2, boş=26": "1,2",                       # Straddling: sonraki parametre
            "anahtar=md5(LEMON) [hex], Hex girdi": "md5(LEMON) [hex]",
            "mod=CBC, anahtar=LEMON, Base64, IV=0": "LEMON",
            "anahtar×2=LEMON": "LEMON",
            "—": "",
        }
        for params, key in cases.items():
            with self.subTest(params=params):
                self.assertEqual(_step_key(("Vigenère", params, "x")), key)
        # dördüncü öğedeki tam değer etiketten önce gelir
        self.assertEqual(_step_key(("Vigenère", "anahtar=a", "x", {"values": {"key": "a,b,c"}})), "a,b,c")
        self.model.set_result(_fake_result(0, 0, extra_ranked=[
            (0.9, [("Vigenère", "anahtar=a,b,c", "attack at dawn")])]))
        self.assertEqual(self.model.index(0, 2).data(), "a,b,c")
        self.assertEqual(self.model.index(0, 2).data(Qt.UserRole), "a,b,c")

    def test_broken_candidate_rows_are_skipped(self):
        res = _fake_result(1, 0, extra_ranked=[
            ("x", [("Hex", "", "a")]),            # puan sayı değil
            (None, [("Hex", "", "b")]),           # puan yok
            (0.5, [("Hex",)]),                    # eksik adım
            (0.5, ["abc"]),                       # adım demet değil
            (0.4,),                               # adım listesi yok
            None,
            (float("nan"), [("Hex", "", "c")]),
            (0.3, []),                            # adımsız aday (geçerli)
        ])
        res["other"] = "liste değil"
        self.model.set_result(res)
        self.assertEqual(self.model.rowCount(), 2)
        self.assertEqual(self.model.candidate(0)["result"], "attack at dawn 0")
        self.assertEqual(self.model.candidate(1)["result"], "")

    def test_40000_candidates_load_under_1s_and_filter_under_150ms(self):
        res = _big_result(40000)
        load = _best_of(lambda: (self.model.set_result(res), self.proxy.rowCount()))
        self.assertEqual(self.proxy.rowCount(), 40000)
        self.assertLess(load, 1.0, f"yükleme {load:.3f} sn")
        texts = iter(["dawn number 1234", "readable 39", "zzzq"] * 2)
        filt = _best_of(lambda: (self.proxy.set_text(next(texts)), self.proxy.rowCount()))
        self.assertLess(filt, 0.150, f"süzme {filt * 1000:.0f} ms")
        self.proxy.set_text("dawn number 1234")
        self.assertEqual(self.proxy.rowCount(), 11)
        srt = _best_of(lambda: self.proxy.sort(4, Qt.DescendingOrder), runs=1)
        self.assertLess(srt, 1.0, f"sıralama {srt:.3f} sn")


# ------------------------------------------------------------------ aday tablosu
class CandidateTableTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        from gui.candidates import CandidateTable
        self.t = CandidateTable()
        self.t.resize(1000, 700)
        self.addCleanup(lambda: (self.t.deleteLater(), _env.pump(5)))

    def test_view_setup(self):
        from PySide6.QtWidgets import QAbstractItemView, QHeaderView
        v = self.t.view
        self.assertEqual(v.textElideMode(), Qt.ElideNone)
        self.assertEqual(v.selectionBehavior(), QAbstractItemView.SelectRows)
        self.assertTrue(v.isSortingEnabled())
        self.assertEqual(v.horizontalScrollMode(), QAbstractItemView.ScrollPerPixel)
        self.t.set_result(_fake_result(), "abcde")
        hdr = v.horizontalHeader()
        self.assertEqual(hdr.resizeContentsPrecision(), 200)
        self.assertTrue(all(hdr.sectionResizeMode(c) == QHeaderView.Interactive for c in range(5)))
        self.assertEqual(self.t._filter_timer.interval(), 250)

    def test_filter_is_debounced_and_counts(self):
        counts = []
        self.t.count_changed.connect(lambda v, t: counts.append((v, t)))
        self.t.set_result(_fake_result(3, 2), "abcde")
        self.assertEqual((self.t.visible_count(), self.t.total_count()), (5, 5))
        self.t.filter_edit.setText("token")
        self.assertEqual(self.t.visible_count(), 5, "her tuşta değil")
        _env.pump(400)
        self.assertEqual(self.t.visible_count(), 2)
        self.assertEqual(self.t.filter_text(), "token")
        self.assertEqual(self.t.counter.text(), "2 / 5 aday")
        self.assertEqual(counts[-1], (2, 5))
        self.t.min_score.setValue(50)
        self.assertEqual(self.t.visible_count(), 0)
        self.t.min_score.setValue(0)
        self.t.kind_pick.setCurrentIndex(1)
        self.assertEqual(self.t.visible_count(), 0)       # "token" yalnız diğer okunurlarda
        self.t.set_filter_text("")
        self.assertEqual(self.t.visible_count(), 3)

    def test_detail_panel_and_plain_text_hold_the_full_text(self):
        long = "q" * 10000 + " end"
        res = _fake_result(1, 1, extra_ranked=[(0.5, [("Hex", "", "ara\nsatır"),
                                                      ("Vigenère", f"anahtar={KEY91}", long)])])
        self.t.set_result(res, "abcde")
        self.assertIn("İLK TUR", self.t.detail.toPlainText(), "seçim yokken genel bakış")
        self.t.select_row(1)
        self.assertEqual(self.t.current_candidate()["result"], long)
        detail = self.t.detail.toPlainText()
        self.assertIn(long, detail)
        self.assertIn(KEY91, detail)
        self.assertIn("ara⏎satır", detail)
        plain = self.t.plain_text()
        self.assertIn(f"  [ 50.0%] [anahtar: {KEY91}] Hex → Vigenère:  ara⏎satır  →  {long}\n", plain)
        self.assertIn("TAM BRUTE-FORCE SONUÇLARI", plain)
        self.assertIn("DİĞER OKUNUR ÇIKTILAR", plain)
        self.assertNotIn("…", plain)

    def test_plain_text_applies_the_filter(self):
        self.t.set_result(_fake_result(3, 2), "abcde")
        self.t.set_filter_text("dawn 2")
        plain = self.t.plain_text()
        lines = [ln for ln in plain.split("\n") if ln.startswith("  [")]
        self.assertEqual(len(lines), 1)
        self.assertIn("filtre: 'dawn 2'", plain)
        self.assertNotIn("İLK TUR", plain)
        self.t.set_filter_text("nothing matches")
        self.assertIn("(eşleşen sonuç yok)", self.t.plain_text())
        self.t.clear()
        self.assertEqual(self.t.plain_text(), "")

    def test_actions_need_a_selection_and_emit_signals(self):
        got = []
        self.t.send_to_input.connect(lambda s: got.append(("input", s)))
        self.t.pin_requested.connect(lambda s, n: got.append(("pin", s, n)))
        self.t.open_as_recipe.connect(lambda st, i: got.append(("recipe", len(st), i)))
        self.t.flow_requested.connect(lambda st, i: got.append(("flow", len(st), i)))
        self.t.set_result(_fake_result(2, 0), "abcde")
        btns = (self.t.to_input_btn, self.t.pin_btn, self.t.recipe_btn, self.t.flow_btn)
        self.assertEqual([b.text() for b in btns],
                         ["Girdiye gönder", "Pano'ya ekle", "Reçete olarak aç", "Akışı aç"])
        self.assertFalse(any(b.isEnabled() for b in btns))
        self.t.select_row(1)
        self.assertTrue(all(b.isEnabled() for b in btns))
        for b in btns:
            b.click()
        self.assertEqual(got, [("input", "attack at dawn 1"), ("pin", "attack at dawn 1", "Base64 → ROT13"),
                               ("recipe", 2, "abcde"), ("flow", 2, "abcde")])
        self.assertFalse(any(b.autoDefault() for b in btns))

    def test_candidate_to_input_in_two_clicks(self):
        from PySide6.QtTest import QTest
        got = []
        self.t.send_to_input.connect(got.append)
        self.t.set_result(_fake_result(3, 0), "abcde")
        _env.show_hidden(self.t, 50)
        v = self.t.view
        rect = v.visualRect(self.t.proxy.index(2, 3))
        QTest.mouseClick(v.viewport(), Qt.LeftButton, Qt.NoModifier, rect.center())        # 1. tık
        QTest.mouseClick(self.t.to_input_btn, Qt.LeftButton)                               # 2. tık
        self.assertEqual(got, ["attack at dawn 2"])

    def test_enter_and_double_click_open_the_flow(self):
        from PySide6.QtTest import QTest
        got = []
        self.t.flow_requested.connect(lambda st, i: got.append(st[-1][2]))
        self.t.set_result(_fake_result(3, 0), "abcde")
        _env.show_hidden(self.t, 50)
        self.t.select_row(1)
        self.t.view.setFocus()
        QTest.keyClick(self.t.view, Qt.Key_Return)
        rect = self.t.view.visualRect(self.t.proxy.index(0, 1))
        QTest.mouseClick(self.t.view.viewport(), Qt.LeftButton, Qt.NoModifier, rect.center())
        QTest.mouseDClick(self.t.view.viewport(), Qt.LeftButton, Qt.NoModifier, rect.center())
        self.assertEqual(got, ["attack at dawn 1", "attack at dawn 0"])

    def test_copy_shortcut_copies_the_full_cell(self):
        import gui.candidates as gc
        from PySide6.QtGui import QKeySequence
        from PySide6.QtTest import QTest
        long = "w" * 6000
        self.t.set_result(_fake_result(0, 0, extra_ranked=[(0.5, [("Hex", "", long)])]), "x")
        _env.show_hidden(self.t, 30)
        self.t.view.setCurrentIndex(self.t.proxy.index(0, 3))
        clip = mock.Mock()
        with mock.patch.object(gc.QApplication, "clipboard", return_value=clip):
            QTest.keySequence(self.t.view, QKeySequence.Copy)
        clip.setText.assert_called_once_with(long)

    def test_header_click_sorts(self):
        from PySide6.QtTest import QTest
        self.t.set_result(_fake_result(0, 0, extra_ranked=[(0.5, [("b", "", "xx")]), (0.4, [("a", "", "x")])]), "")
        _env.show_hidden(self.t, 30)
        hdr = self.t.view.horizontalHeader()
        x = hdr.sectionViewportPosition(4) + hdr.sectionSize(4) // 2
        QTest.mouseClick(hdr.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(x, hdr.height() // 2))
        _env.pump(20)
        lens = [self.t.proxy.index(r, 4).data(Qt.UserRole) for r in range(2)]
        self.assertEqual(sorted(lens), lens if hdr.sortIndicatorOrder() == Qt.AscendingOrder else sorted(lens)[::-1])
        self.assertEqual(hdr.sortIndicatorSection(), 4)

    def test_long_cell_text_never_paints_over_the_neighbour_cell(self):
        # windows11 biçemi kısaltma kapalıyken metni hücre dışına taşırır (Fusion taşırmaz)
        from PySide6.QtWidgets import QStyleFactory
        from gui.candidates import COL_KEY, COL_RESULT
        if "windows11" not in [k.lower() for k in QStyleFactory.keys()]:
            self.skipTest("windows11 biçemi yok")
        style = QStyleFactory.create("windows11")
        self.addCleanup(style.deleteLater)
        long_chain = [(f"Algoritma{i}", "", f"ara{i}") for i in range(12)]
        res = _fake_result(0, 0, extra_ranked=[
            (0.9, [("Vigenère", f"anahtar={KEY91}", "")]),          # Anahtar dolu, Sonuç boş
            (0.8, long_chain[:-1] + [("Son", "", "z")]),            # Zincir uzun, Anahtar boş
            (0.7, [("Hex", "", "attack at dawn " * 60)])])
        self.t.view.setStyle(style)
        self.t.resize(1000, 600)
        _env.show_hidden(self.t, 50)
        self.t.set_result(res, "x")
        _env.pump(50)
        hdr = self.t.view.horizontalHeader()
        self.assertGreater(len(KEY91) * self.t.view.fontMetrics().averageCharWidth(), hdr.sectionSize(COL_KEY),
                           "anahtar sütuna sığmıyor (sınanan durum)")
        vp = self.t.view.viewport()
        img = vp.grab().toImage()
        for row, col in ((0, COL_RESULT), (1, COL_KEY)):
            r = self.t.view.visualRect(self.t.proxy.index(row, col)).adjusted(2, 2, -2, -2) & vp.rect()
            self.assertGreater(r.width(), 40)
            colours = {img.pixel(x, y) for x in range(r.left(), r.right()) for y in range(r.top(), r.bottom())}
            self.assertEqual(len(colours), 1, f"satır {row} sütun {col}: komşu hücrenin metni taşıyor")
        # uzun Sonuç ilk görünümde Uzunluk sütununu ekran dışına itmez
        right = hdr.sectionViewportPosition(4) + hdr.sectionSize(4)
        self.assertLessEqual(right, self.t.view.viewport().width())

    def test_columns_follow_the_window_until_the_user_resizes_one(self):
        from gui.candidates import COL_LEN, COL_RESULT
        res = _fake_result(0, 0, extra_ranked=[(0.9, [("Vigenère", f"anahtar={KEY91}", "attack at dawn " * 80)])])
        self.t.resize(700, 500)
        self.t.set_result(res, "x")                     # gösterilmeden önce yüklenir
        hdr, vp = self.t.view.horizontalHeader(), self.t.view.viewport()

        def len_right():
            return hdr.sectionViewportPosition(COL_LEN) + hdr.sectionSize(COL_LEN)
        for w in (900, 1200):
            self.t.resize(w, 500)
            _env.show_hidden(self.t, 30)
            self.assertLessEqual(len_right(), vp.width(), f"{w} px: Uzunluk görünür")
        wide = hdr.sectionSize(COL_RESULT)
        hdr.resizeSection(COL_RESULT, wide + 500)        # kullanıcı Sonuç'u genişletir
        self.t.resize(900, 500)
        _env.pump(30)
        self.assertEqual(hdr.sectionSize(COL_RESULT), wide + 500, "elle verilen genişliğe dokunulmaz")

    def test_hidden_selection_is_dropped_not_moved(self):
        items = [(0.9 - i / 100, [("ROT13", "", f"r{i}" + "x" * i)]) for i in range(10)]
        self.t.set_result(_fake_result(0, 0, extra_ranked=items), "x")
        _env.show_hidden(self.t, 30)
        self.t.select_row(3)
        self.assertEqual(self.t.current_candidate()["result"], "r3xxx")
        self.t.set_filter_text("x")                     # r3 görünür kalır → seçim aynı
        self.assertEqual(self.t.current_candidate()["result"], "r3xxx")
        btns = (self.t.to_input_btn, self.t.pin_btn, self.t.recipe_btn, self.t.flow_btn)
        self.t.set_filter_text("r7")                    # r3 gizlenir → seçim kalkar, başka adaya kaymaz
        self.assertIsNone(self.t.current_candidate())
        self.assertFalse(any(b.isEnabled() for b in btns))
        self.assertFalse(self.t.view.currentIndex().isValid())
        self.t.set_filter_text("")
        self.assertIsNone(self.t.current_candidate(), "filtre temizlenince de kendiliğinden seçim yok")
        self.t.select_row(2)
        self.t.min_score.setValue(89)                   # asgari puan da aynı kurala uyar
        self.assertIsNone(self.t.current_candidate())
        self.t.min_score.setValue(0)
        self.t.select_row(0)
        self.t.kind_pick.setCurrentIndex(2)             # tür süzgeci de
        self.assertIsNone(self.t.current_candidate())

    def test_clear_filters_resets_all_three(self):
        self.t.set_result(_fake_result(3, 2), "x")
        self.assertFalse(self.t.has_filter())
        self.t.filter_edit.setText("dawn")              # henüz uygulanmamış metin de sayılır
        self.assertTrue(self.t.has_filter())
        self.t.filter_edit.clear()
        self.t.apply_filter_now()
        self.t.min_score.setValue(50)
        self.t.kind_pick.setCurrentIndex(1)
        self.assertTrue(self.t.has_filter())
        self.t.clear_filters()
        self.assertFalse(self.t.has_filter())
        self.assertEqual((self.t.filter_text(), self.t.min_score.value(), self.t.kind_pick.currentIndex()),
                         ("", 0, 0))
        self.assertEqual(self.t.visible_count(), 5)

    def test_action_buttons_without_listener_are_hidden(self):
        self.t.set_result(_fake_result(2, 0), "x")
        btns = {"send_to_input": self.t.to_input_btn, "pin_requested": self.t.pin_btn,
                "open_as_recipe": self.t.recipe_btn, "flow_requested": self.t.flow_btn}
        _env.show_hidden(self.t, 20)
        self.assertEqual([b.isVisible() for b in btns.values()], [False] * 4, "dinleyen yok: ölü düğme yok")
        self.t.hide()
        self.t.send_to_input.connect(lambda _s: None)
        self.t.flow_requested.connect(lambda *_a: None)
        _env.show_hidden(self.t, 20)
        self.assertEqual([b.isVisible() for b in btns.values()], [True, False, False, True])

    def test_compat_names_used_by_the_brute_window(self):
        self.t.set_brute_results(_fake_result(2, 0), "dawn 1")
        self.assertEqual(self.t.filter_text(), "dawn 1")
        self.assertEqual(self.t.visible_count(), 1)
        self.assertEqual(self.t.toPlainText(), self.t.plain_text())
        self.assertEqual(self.t.brute_plain_text(), self.t.plain_text())


# ------------------------------------------------------------------ Tam Brute-Force penceresi
def _fake_brute(res=None, wait_stop=False):
    def fake(s, keys, depth=4, emit=None, should_stop=None, enabled=None, **_kw):
        if emit:
            emit("Base64 denendi")
        limit = time.monotonic() + 30
        while wait_stop and time.monotonic() < limit and not (should_stop and should_stop()):
            time.sleep(0.005)
        out = dict(res or _fake_result())
        out["input"] = s
        return out
    return fake


class BruteWindowTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        _clear_settings()
        self._dialogs = []

    def tearDown(self):
        for d in self._dialogs:
            try:
                d.shutdown()
                if d.worker is not None:
                    d.worker.wait(10000)
                d.deleteLater()
            except RuntimeError:
                pass
        _env.pump(30)
        _clear_settings()

    def _dialog(self, fake=None, **kw):
        from gui.brute import BruteForceDialog
        patcher = mock.patch("core.ops.analysis.unified_brute", fake or _fake_brute())
        patcher.start()
        self.addCleanup(patcher.stop)
        dlg = BruteForceDialog(None, "attack at dawn text", ["", "LEMON", KEY91, ""], 4, **kw)
        self._dialogs.append(dlg)
        return dlg

    def _wait(self, dlg, ms=5000):
        end = time.monotonic() + ms / 1000.0
        while time.monotonic() < end and (dlg._result is None or dlg._flush.isActive()):
            _env.pump(20)
        self.assertIsNotNone(dlg._result)

    def test_is_a_tool_window(self):
        from gui.tool_window import ToolWindow
        dlg = self._dialog()
        self.assertIsInstance(dlg, ToolWindow)
        self.assertEqual(dlg.settings_key(), "dlg/brute/geometry")
        self.assertEqual(dlg.windowTitle(), "Tam Brute-Force")

    def test_target_line(self):
        dlg = self._dialog()
        self.assertEqual(dlg.target.text(), "Hedef: kaynak metin (19 kr)")
        other = self._dialog(target_label="Vigenère")
        self.assertEqual(other.target.text(), "Hedef: «Vigenère» çıktısı (19 kr)")

    def test_key_candidates_section_counts_real_keys_only(self):
        dlg = self._dialog()
        self.assertEqual(dlg.keys_toggle.text(), "Anahtar adayları (2)")
        self.assertEqual(dlg.keys_view.toPlainText(), "LEMON\n" + KEY91)
        self.assertFalse(dlg.keys_view.isVisibleTo(dlg), "başlangıçta daraltılmış")
        dlg.keys_toggle.setChecked(True)
        self.assertTrue(dlg.keys_view.isVisibleTo(dlg))

    def test_edited_key_list_is_used_on_start(self):
        # v1.36.2: anahtar listesi düzenlenebilir; Başlat düzenlenmiş listeyi kullanır
        dlg = self._dialog()
        self.assertFalse(dlg.keys_view.isReadOnly())
        dlg.keys_view.setPlainText("LEMON\n\n   \nHARBOR KEY\nsatır⏎iki\n")
        self.assertEqual(dlg.edited_keys(), ["LEMON", "HARBOR KEY", "satır\niki"])
        self.assertEqual(dlg.keys_toggle.text(), "Anahtar adayları (3)")
        captured, opts = [], []
        import gui.brute as B

        class FakeWorker:
            def __init__(self, text, keys, depth, enabled, combos=None):
                captured.append(list(keys))
                opts.append((depth, combos))
                self.log = self.done = _Sig()

            def start(self):
                pass

            def requestInterruption(self):
                pass

            def wait(self, *_a):
                return True

            def isRunning(self):
                return False

        class _Sig:
            def connect(self, *_a):
                pass

        with mock.patch.object(B, "BruteWorker", FakeWorker), mock.patch.object(B, "_LIVE", set()):
            dlg._start_run()
        self.assertEqual(captured, [["LEMON", "HARBOR KEY", "satır\niki"]])
        self.assertTrue(dlg.keys_view.isReadOnly(), "arama sürerken liste kilitli")
        dlg._set_families_enabled(True)
        self.assertFalse(dlg.keys_view.isReadOnly())
        dlg.worker = None

    def test_combos_toggle_and_depth_are_used_and_saved(self):
        # v1.36.3: "Anahtarları birleştir" ve zincir derinliği (1–9) Başlat'ta okunur, kalıcıdır
        import gui.brute as B
        dlg = self._dialog()
        self.assertEqual((dlg.depth_spin.minimum(), dlg.depth_spin.maximum()), (1, 9))
        dlg.combos_check.setChecked(False)
        dlg.depth_spin.setValue(7)
        got = []

        class FakeWorker:
            def __init__(self, text, keys, depth, enabled, combos=None):
                got.append((depth, combos))
                self.log = self.done = type("S", (), {"connect": lambda *a: None})()

            def start(self):
                pass

            def requestInterruption(self):
                pass

            def wait(self, *_a):
                return True

            def isRunning(self):
                return False

        with mock.patch.object(B, "BruteWorker", FakeWorker), mock.patch.object(B, "_LIVE", set()):
            dlg._start_run()
        dlg.worker = None
        self.assertEqual(got, [(7, False)])
        self.assertFalse(dlg.depth_spin.isEnabled(), "arama sürerken kilitli")
        self.assertEqual(B.load_options(), {"combos": False, "depth": 7})
        again = self._dialog()
        self.assertEqual((again.combos_check.isChecked(), again.depth_spin.value()), (False, 7))

    def test_unified_brute_combos_switch(self):
        from core.ops import analysis as A
        lines = []
        A.unified_brute("abc", ["ab", "cd"], depth=1, emit=lines.append, combos=False)
        self.assertFalse(any("İpucu birleştirme" in ln for ln in lines))
        lines = []
        A.unified_brute("abc", ["ab", "cd"], depth=1, emit=lines.append, combos=True)
        self.assertTrue(any("İpucu birleştirme" in ln for ln in lines))

    def test_without_autostart_waits_for_start(self):
        dlg = self._dialog()
        _env.show_hidden(dlg, 100)
        self.assertIsNone(dlg.worker)
        self.assertIn("Başlat", dlg.status.text())
        self.assertTrue(dlg.start_btn.isDefault())
        self.assertFalse(dlg.has_activity())
        self.assertTrue(dlg.fam_box.isVisible(), "Başlat beklenirken aile seçimi açık")

    def test_autostart_runs_and_switches_to_results(self):
        from gui.brute import TAB_LOG, TAB_RESULTS
        dlg = self._dialog(autostart=True)
        self.assertIsNotNone(dlg.worker, "kendiliğinden başlar")
        self.assertEqual(dlg.tabs.currentIndex(), TAB_LOG, "arama sürerken canlı döküm")
        self.assertFalse(any(cb.isEnabled() for cb in dlg._fam_checks.values()))
        self.assertFalse(dlg.fam_box.isVisibleTo(dlg), "kendiliğinden başlayınca aileler daraltılmış")
        self.assertTrue(dlg.has_activity())
        self.assertTrue(dlg.worker.wait(10000))
        self._wait(dlg)
        self.assertEqual(dlg.tabs.currentIndex(), TAB_RESULTS)
        self.assertEqual(dlg.tabs.tabText(TAB_RESULTS), "Sonuçlar (5)")
        self.assertEqual(dlg.tabs.tabText(TAB_LOG), "Canlı döküm")
        self.assertIs(dlg.tabs.widget(TAB_RESULTS), dlg.table)
        status = dlg.status.text()
        for part in ("3 aday", "2 diğer okunur", "anahtar havuzu 1", "4 derinlik", "7 düğüm", "tam tarandı"):
            self.assertIn(part, status)
        self.assertIn("Taranan düğüm: 7", dlg.status.toolTip())
        self.assertIn("Base64 denendi", dlg.log_view.toPlainText())
        self.assertTrue(dlg.has_activity())
        self.assertTrue(all(cb.isEnabled() for cb in dlg._fam_checks.values()))

    def test_results_tab_after_stop(self):
        from gui.brute import TAB_RESULTS
        dlg = self._dialog(_fake_brute(dict(_fake_result(), stop_reason="user"), wait_stop=True), autostart=True)
        _env.pump(50)
        dlg._stop()
        self.assertTrue(dlg.worker.wait(10000))
        self._wait(dlg)
        self.assertEqual(dlg.tabs.currentIndex(), TAB_RESULTS)
        self.assertIn("kullanıcı durdurdu", dlg.status.text())

    def test_family_selection_persists_across_close_and_reopen(self):
        from gui.brute import FAMILIES_KEY
        from core.ops.analysis import family_default
        dlg = self._dialog()
        fam = list(dlg._fam_checks)
        on = sum(family_default(f) for f in fam)       # v1.38: isteğe bağlı aileler kapalı
        self.assertLess(on, len(fam))
        self.assertEqual(dlg.fam_toggle.text(), f"Algoritmalar {on}/{len(fam)}")
        dlg._fam_checks[fam[2]].setChecked(False)
        self.assertEqual(dlg.fam_toggle.text(), f"Algoritmalar {on - 1}/{len(fam)}")
        dlg.close()
        stored = json.loads(_settings().value(FAMILIES_KEY))
        self.assertIs(stored[fam[2]], False)
        again = self._dialog(autostart=True)
        self.assertFalse(again._fam_checks[fam[2]].isChecked())
        self.assertFalse(again.worker.enabled[fam[2]], "kendiliğinden başlayan arama kalıcı seçimi kullanır")
        self.assertTrue(again.worker.enabled[fam[0]])

    def test_corrupt_family_setting_means_all_on(self):
        from gui.brute import FAMILIES_KEY
        for bad in ("{bozuk", "[1, 2]", '{"encoding": "evet"}'):
            with self.subTest(bad=bad):
                _settings().setValue(FAMILIES_KEY, bad)
                dlg = self._dialog()
                # bozuk kayıt = varsayılanlar (v1.38: isteğe bağlı aileler kapalı, gerisi açık)
                from core.ops.analysis import family_default
                self.assertEqual({k: cb.isChecked() for k, cb in dlg._fam_checks.items()},
                                 {k: family_default(k) for k in dlg._fam_checks})

    def test_geometry_survives_close_and_reopen(self):
        dlg = self._dialog()
        _env.show_hidden(dlg, 50)
        dlg.resize(711, 577)       # (offscreen ekranı 800×800: geri yükleme ekrana sığdırır)
        _env.pump(30)
        dlg.close()
        again = self._dialog()
        _env.show_hidden(again, 50)
        self.assertEqual((again.width(), again.height()), (711, 577))

    def test_signals_from_table_and_flow_window(self):
        dlg = self._dialog(autostart=True)
        self._wait(dlg)
        got = []
        dlg.send_to_input.connect(lambda s: got.append(("input", s)))
        dlg.pin_requested.connect(lambda s, n: got.append(("pin", s, n)))
        dlg.open_as_recipe.connect(lambda st, i: got.append(("recipe", st[-1][2], i)))
        dlg.table.select_row(0)
        dlg.table.to_input_btn.click()
        dlg.table.pin_btn.click()
        dlg.table.recipe_btn.click()
        dlg.table.flow_btn.click()
        flow = dlg._flow
        self.assertEqual(flow.final_text(), "attack at dawn 0")
        flow.to_input_btn.click()
        flow.pin_btn.click()
        flow.recipe_btn.click()
        expected = [("input", "attack at dawn 0"), ("pin", "attack at dawn 0", "Base64 → ROT13"),
                    ("recipe", "attack at dawn 0", "attack at dawn text")]
        self.assertEqual(got, expected * 2)

    def test_copy_results_is_the_table_plain_text(self):
        import gui.brute as gb
        dlg = self._dialog(autostart=True)
        self._wait(dlg)
        clip = mock.Mock()
        with mock.patch.object(gb.QApplication, "clipboard", return_value=clip):
            dlg.copy_btn.click()
        clip.setText.assert_called_once_with(dlg.table.plain_text())

    def test_escape_clears_filter_then_asks(self):
        from PySide6.QtTest import QTest
        dlg = self._dialog(autostart=True)
        self._wait(dlg)
        _env.show_hidden(dlg, 30)
        dlg.filter.setText("dawn 1")
        with mock.patch("gui.brute.QMessageBox.question", return_value=QMessageBox.No) as q:
            dlg.filter.setFocus()
            QTest.keyClick(dlg.filter, Qt.Key_Escape)
            self.assertEqual(q.call_count, 0)
            self.assertEqual(dlg.filter.text(), "")
            self.assertEqual(dlg.table.visible_count(), 5, "filtresiz liste hemen")
            QTest.keyClick(dlg.table.view, Qt.Key_Escape)
            self.assertEqual(q.call_count, 1, "sonuç varken sorar")
        self.assertTrue(dlg.isVisible())

    def test_escape_clears_min_score_and_kind_filters_first(self):
        dlg = self._dialog(autostart=True)
        self._wait(dlg)
        _env.show_hidden(dlg, 30)
        for setup in (lambda: dlg.table.min_score.setValue(50), lambda: dlg.table.kind_pick.setCurrentIndex(2)):
            setup()
            self.assertLess(dlg.table.visible_count(), 5)
            with mock.patch("gui.brute.QMessageBox.question", return_value=QMessageBox.No) as q:
                dlg.reject()
                self.assertEqual(q.call_count, 0, "süzgeç etkinken önce süzgeç temizlenir")
            self.assertEqual((dlg.table.min_score.value(), dlg.table.kind_pick.currentIndex()), (0, 0))
            self.assertEqual(dlg.table.visible_count(), 5)
            self.assertTrue(dlg.isVisible())

    def test_action_buttons_follow_the_window_listeners(self):
        dlg = self._dialog(autostart=True)
        self._wait(dlg)
        t = dlg.table
        _env.show_hidden(dlg, 30)
        self.assertEqual([b.isVisible() for b in (t.to_input_btn, t.pin_btn, t.recipe_btn, t.flow_btn)],
                         [False, False, False, True], "ana pencere bağlamadıkça ölü düğme gösterilmez")
        t.select_row(0)
        t.flow_btn.click()
        flow = dlg._flow
        self.assertFalse(any(b.isVisible() for b in (flow.to_input_btn, flow.pin_btn, flow.recipe_btn)))
        dlg.hide()
        flow.hide()
        dlg.send_to_input.connect(lambda _s: None)
        dlg.open_as_recipe.connect(lambda *_a: None)
        _env.show_hidden(dlg, 30)
        self.assertEqual([b.isVisible() for b in (t.to_input_btn, t.pin_btn, t.recipe_btn)], [True, False, True])
        t.flow_btn.click()
        self.assertEqual([b.isVisible() for b in (flow.to_input_btn, flow.pin_btn, flow.recipe_btn)],
                         [True, False, True])

    def test_enter_in_filter_never_restarts(self):
        from PySide6.QtTest import QTest
        dlg = self._dialog(autostart=True)
        self._wait(dlg)
        _env.show_hidden(dlg, 30)
        worker = dlg.worker
        dlg.filter.setFocus()
        dlg.filter.setText("token")
        QTest.keyClick(dlg.filter, Qt.Key_Return)
        self.assertEqual(dlg.table.visible_count(), 2, "Enter filtreyi hemen uygular")
        self.assertIs(dlg.worker, worker)

    def test_shutdown_is_idempotent_with_autostart(self):
        dlg = self._dialog(_fake_brute(wait_stop=True), autostart=True)
        w = dlg.worker
        self.assertTrue(w.isRunning())
        dlg.shutdown()
        dlg.shutdown()
        self.assertTrue(w.wait(10000))
        self.assertTrue(dlg.start_btn.isEnabled())
        dlg.deleteLater()
        _env.pump(30)
        dlg.shutdown()

    def test_at_least_18_rows_fit_in_1060x820(self):
        res = _big_result(200)
        dlg = self._dialog(_fake_brute(res), autostart=True)
        self._wait(dlg)
        dlg.resize(1060, 820)
        _env.show_hidden(dlg, 100)
        v = dlg.table.view
        rows = v.viewport().height() // v.verticalHeader().defaultSectionSize()
        self.assertGreaterEqual(rows, 18)
        self.assertLessEqual(dlg.minimumSizeHint().width(), 1060)
        self.assertLessEqual(dlg.minimumSizeHint().height(), 820)


if __name__ == "__main__":
    unittest.main()
