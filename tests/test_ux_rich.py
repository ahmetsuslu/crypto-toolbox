"""UX planı Aşama 8b — zengin çıktı: aday seçimi, sağ tık eylemleri, "[Uygula]" adayları, dörtlü adım.

R1  Adım üçlü ``(algo, params, res)`` ya da dörtlü ``(algo, params, res, spec)`` olabilir; sinyaller
    adımları olduğu gibi (dördüncü öğeyle) taşır.
R2  Aday SATIRINA düz sol tık adayı seçer (setExtraSelections vurgusu, candidate_selected);
    aday dışına tık seçimi KALDIRIR; sürükleme / Shift+tık seçimi değiştirmez. Yeniden çizimde
    (sayfa, filtre, tema) aday hâlâ görünüyorsa seçim korunur, görünmüyorsa kalkar.
R3  Sağ tık menüsü: _candidate_menu(aday) eylemleri doğru sinyali doğru veriyle yayar.
R4  set_candidates: "[Uygula]  [ 76.0%] etiket:  tam metin"; "[Uygula]" tıkı apply_requested.
R5  Seçili satır vurgusu her temada okunur.
"""
from tests import _env

import unittest
from unittest import mock

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QContextMenuEvent, QMouseEvent, QTextCharFormat, QTextCursor, QTextFormat
from PySide6.QtWidgets import QApplication, QMenu

from gui import theme

STEPS3 = [("Base64", "decode", "ara sonuc\nikinci"), ("ROT13", "—", "hello world final")]
SPEC = {"op": "ROT13", "values": {"shift": 13}}
STEPS4 = [("Base64", "decode", "ara sonuc\nikinci", {"op": "Base64", "values": {"direction": "Decode"}}),
          ("ROT13", "—", "hello world final", SPEC)]


def _brute_res(ranked, other=None, **extra):
    res = {"profile": [], "ranked": ranked, "sweep": [], "input": "girdi", "depth": 4, "keys": [""]}
    if other is not None:
        res["other"] = other
    res.update(extra)
    return res


def _underlined(doc):
    out = []
    block = doc.begin()
    while block.isValid():
        it = block.begin()
        while not it.atEnd():
            frag = it.fragment()
            if frag.isValid() and frag.charFormat().fontUnderline():
                out.append(frag.text())
            it += 1
        block = block.next()
    return out


class _Base(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        from gui.rich_output import RichOutput
        self.ro = RichOutput()
        self.addCleanup(self.ro.deleteLater)
        self.flows, self.sel_events = [], []
        self.ro.flow_requested.connect(lambda steps, inp: self.flows.append((steps, inp)))
        self.ro.candidate_selected.connect(lambda: self.sel_events.append(self.ro.selected_candidate()))

    def _show(self, w=900, h=500):
        self.ro.resize(w, h)
        _env.show_hidden(self.ro, 30)

    def _magic(self, ranked=None, **extra):
        st = {"input": "aGVsbG8=", "profile": ["profil satırı"], "note": "bir not",
              "ranked": ranked if ranked is not None else [(0.85, STEPS4), (0.4, [("Hex", "", "abc")])],
              "sweep": [("Base32", None), ("Hex", "çıktı")]}
        st.update(extra)
        self.ro.set_magic(st)
        _env.pump(10)
        return st

    def _char_box(self, idx):
        a = QTextCursor(self.ro.document())
        a.setPosition(idx)
        b = QTextCursor(self.ro.document())
        b.setPosition(idx + 1)
        ra, rb = self.ro.cursorRect(a), self.ro.cursorRect(b)
        return ra.x(), rb.x(), ra.center().y()

    def _point(self, idx):
        x0, x1, y = self._char_box(idx)
        return QPoint((x0 + x1) // 2, y)

    def _at(self, text, n=0):
        """Görünümdeki n. `text` geçişinin ortasındaki bir nokta."""
        s = self.ro.toPlainText()
        i = -1
        for _ in range(n + 1):
            i = s.index(text, i + 1)
        return self._point(i + min(2, len(text) - 1))

    def _mouse(self, kind, pos, button=Qt.LeftButton, buttons=Qt.LeftButton, mods=Qt.NoModifier):
        vp = self.ro.viewport()
        QApplication.sendEvent(vp, QMouseEvent(kind, QPointF(pos), QPointF(vp.mapToGlobal(pos)),
                                               button, buttons, mods))

    def _click(self, pos, button=Qt.LeftButton, mods=Qt.NoModifier):
        self._mouse(QEvent.MouseButtonPress, pos, button, button, mods)
        self._mouse(QEvent.MouseButtonRelease, pos, button, Qt.NoButton, mods)

    def _highlight(self):
        """Vurgulanan (extraSelections) aralığın metni ve biçimi; vurgu yoksa None."""
        sels = self.ro.extraSelections()
        if not sels:
            return None
        self.assertEqual(len(sels), 1)
        self._keep = sels               # biçim nesnesi seçim listesiyle birlikte yaşar
        text = sels[0].cursor.selectedText()
        self.assertTrue(text.endswith(" "), "satır sonu da seçimde (tüm genişlik vurgusu)")
        return text[:-1], QTextCharFormat(sels[0].format)

    @staticmethod
    def _texts(menu):
        return [("—" if a.isSeparator() else a.text()) for a in menu.actions()]

    def _trigger(self, menu, text):
        next(a for a in menu.actions() if a.text() == text).trigger()


# ------------------------------------------------------------------ R1: dörtlü adım
class FourTupleStepsTest(_Base):
    def test_magic_line_is_the_same_for_three_and_four_tuples(self):
        self._magic(ranked=[(0.85, STEPS3)])
        three = self.ro.toPlainText()
        self._magic(ranked=[(0.85, STEPS4)])
        self.assertEqual(self.ro.toPlainText(), three)
        self.assertIn("  [ 85.0%] Base64 → ROT13:  ara sonuc⏎ikinci  →  hello world final   akış ›", three)
        tips = {self.ro.toPlainText()[a:b]: t for a, b, t in self.ro._tips}
        self.assertEqual(tips["hello world final"], "Algoritma: ROT13")

    def test_flow_requested_carries_the_fourth_item(self):
        self._show()
        for steps in (STEPS4, STEPS3):
            with self.subTest(n=len(steps[0])):
                del self.flows[:]
                self._magic(ranked=[(0.85, steps)])
                self._click(self._at("[ 85.0%]"))
                self.assertEqual(len(self.flows), 1)
                got, inp = self.flows[0]
                self.assertEqual(got, steps, "adımlar olduğu gibi (dördüncü öğeyle) taşınır")
                self.assertEqual(inp, "aGVsbG8=")
                if len(steps[0]) == 4:
                    self.assertEqual(got[-1][3], SPEC)

    def test_brute_view_filter_cap_and_plain_copy_with_four_tuples(self):
        res = _brute_res([(0.9, STEPS4)], [(0.3, [("Hex", "", "okunur metin", {"op": "Hex", "values": {}})])])
        self.ro.set_brute_results(res)
        text = self.ro.toPlainText()
        self.assertIn("  [ 90.0%] Base64 → ROT13:  ara sonuc⏎ikinci  →  hello world final   akış ›", text)
        self.assertIn("  [ 30.0%] Hex:  okunur metin   akış ›", text)
        self.assertEqual(self.ro.brute_plain_text(), text.replace("   akış ›\n", "\n"))
        self.ro.set_brute_results(res, "okunur")
        self.assertNotIn("hello world final", self.ro.toPlainText())
        self.assertIn("okunur metin", self.ro.toPlainText())
        from gui.rich_output import RichOutput
        self.assertEqual(len(RichOutput._cap([(0.9, STEPS4)] * 3)), 3)

    def test_selected_candidate_keeps_the_fourth_item(self):
        self._show()
        self._magic()
        self._click(self._at("hello world final"))
        cand = self.ro.selected_candidate()
        self.assertIs(cand["steps"], STEPS4)
        self.assertEqual(cand["steps"][1][3], SPEC)


# ------------------------------------------------------------------ R2: aday seçimi
class CandidateSelectionTest(_Base):
    def setUp(self):
        super().setUp()
        self._show()

    def test_click_on_result_text_selects_the_candidate(self):
        self._magic()
        self.assertIsNone(self.ro.selected_candidate())
        self._click(self._at("hello world final"))
        self.assertEqual(self.ro.selected_candidate(),
                         {"score": 0.85, "steps": STEPS4, "key": None, "result": "hello world final",
                          "chain": "Base64 → ROT13", "input": "aGVsbG8="})
        self.assertEqual(len(self.sel_events), 1)
        self.assertEqual(self.flows, [], "sonuç metnine tık akış açmaz")
        text, fmt = self._highlight()
        self.assertEqual(text, "  [ 85.0%] Base64 → ROT13:  ara sonuc⏎ikinci  →  hello world final   akış ›")
        self.assertEqual(fmt.background().color().name(), theme.css("info_bg"))
        self.assertTrue(fmt.property(QTextFormat.FullWidthSelection))

    def test_click_on_score_selects_and_opens_flow_after_selecting(self):
        self._magic()
        seen = []
        self.ro.flow_requested.connect(lambda *_a: seen.append(self.ro.selected_candidate()))
        self._click(self._at("[ 40.0%]"))
        self.assertEqual(len(self.flows), 1)
        self.assertEqual(seen[0]["result"], "abc", "akış yayıldığında aday zaten seçili")
        self._click(self._at("akış ›", 1))         # başlıktaki ipucundan sonraki ilk belirteç: 1. aday
        self.assertEqual(self.ro.selected_candidate()["result"], "hello world final")
        self.assertEqual(len(self.flows), 2)
        self.assertEqual(len(self.sel_events), 2)

    def test_blank_space_right_of_a_row_selects_that_row(self):
        self._magic()
        _x0, _x1, y = self._char_box(self.ro.toPlainText().index("Hex:  abc"))
        self._click(QPoint(self.ro.viewport().width() - 6, y))
        self.assertEqual(self.ro.selected_candidate()["result"], "abc")
        self.assertEqual(self.flows, [])

    def test_click_outside_candidates_clears_the_selection(self):
        self._magic()
        self._click(self._at("hello world final"))
        self.assertIsNotNone(self.ro.selected_candidate())
        for where in ("GİRDİ PROFİLİ", "ADAYLAR", "Not: bir not", "İLK TUR"):
            with self.subTest(where=where):
                self._click(self._at("hello world final"))
                n = len(self.sel_events)
                self._click(self._at(where))
                self.assertIsNone(self.ro.selected_candidate())
                self.assertIsNone(self._highlight())
                self.assertEqual(len(self.sel_events), n + 1)
                self.assertIsNone(self.sel_events[-1])
        # belgenin altındaki boş alan
        self._click(self._at("hello world final"))
        self._click(QPoint(20, self.ro.viewport().height() - 4))
        self.assertIsNone(self.ro.selected_candidate())

    def test_same_row_again_does_not_emit_and_another_row_does(self):
        self._magic()
        self._click(self._at("hello world final"))
        self._click(self._at("ara sonuc"))
        self.assertEqual(len(self.sel_events), 1, "aynı aday yeniden seçilince sinyal yok")
        self._click(self._at("Hex:  abc"))
        self.assertEqual(len(self.sel_events), 2)
        self.assertEqual(self.ro.selected_candidate()["result"], "abc")

    def test_drag_and_shift_click_do_not_change_the_selection(self):
        self._magic()
        self._click(self._at("Hex:  abc"))
        a, b = self._at("hello world final"), self._point(self.ro.toPlainText().index("final"))
        self._mouse(QEvent.MouseButtonPress, a)
        self._mouse(QEvent.MouseMove, b, Qt.NoButton, Qt.LeftButton)
        self._mouse(QEvent.MouseButtonRelease, b, Qt.LeftButton, Qt.NoButton)
        self.assertTrue(self.ro.textCursor().hasSelection(), "sürükleme metin seçer")
        self.assertEqual(self.ro.selected_candidate()["result"], "abc")
        self._click(self._at("hello world final"), mods=Qt.ShiftModifier)
        self.assertEqual(self.ro.selected_candidate()["result"], "abc")
        self._click(self._at("GİRDİ"), Qt.MiddleButton)
        self.assertEqual(self.ro.selected_candidate()["result"], "abc", "orta tık seçimi kaldırmaz")
        self.assertEqual(len(self.sel_events), 1)

    def test_double_click_selects_a_word_and_the_candidate(self):
        self._magic()
        pt = self._at("hello world final")
        self._mouse(QEvent.MouseButtonDblClick, pt)          # basışsız: yalnız çift tık olayı
        self._mouse(QEvent.MouseButtonRelease, pt, Qt.LeftButton, Qt.NoButton)
        self.assertEqual(self.ro.textCursor().selectedText(), "hello")
        self.assertEqual(self.ro.selected_candidate()["result"], "hello world final")
        self.assertEqual(self.flows, [])

    def test_clear_selection_candidate_plain_text_and_clear(self):
        self._magic()
        self.ro.clear_selection_candidate()
        self.assertEqual(self.sel_events, [], "seçim yokken sinyal yok")
        for drop in (self.ro.clear_selection_candidate, lambda: self.ro.setPlainText("düz"), self.ro.clear):
            self._magic()
            self._click(self._at("hello world final"))
            n = len(self.sel_events)
            drop()
            self.assertIsNone(self.ro.selected_candidate())
            self.assertEqual(len(self.sel_events), n + 1)
            self.assertEqual(self.ro.extraSelections(), [])

    def test_plain_text_view_has_no_candidates(self):
        self.ro.setPlainText("  [ 85.0%] Base64 → ROT13:  hello   akış ›\nikinci satır")
        _env.pump(10)
        self._click(self._at("hello"))
        self.assertIsNone(self.ro.selected_candidate())
        self.assertEqual(self.sel_events, [])
        self.assertEqual(self.ro._rows, [])

    def test_theme_change_keeps_the_selection_with_the_new_colour(self):
        self._magic()
        self._click(self._at("Hex:  abc"))
        for dark in (True, False):
            with self.subTest(dark=dark), mock.patch("gui.theme.is_dark", return_value=dark):
                theme.notifier().changed.emit()
                self.assertEqual(self.ro.selected_candidate()["result"], "abc")
                text, fmt = self._highlight()
                self.assertTrue(text.startswith("  [ 40.0%] Hex:  abc"))
                self.assertEqual(fmt.background().color().name(), theme.css("info_bg", dark))
        self.assertEqual(len(self.sel_events), 1, "tema değişimi seçimi değiştirmez")

    def _paged(self):
        p = mock.patch("gui.rich_output._MAX_SHOWN", 3)
        p.start()
        self.addCleanup(p.stop)
        res = _brute_res([(0.9, [("ROT13", "", f"candidate {i}")]) for i in range(7)],
                         [(0.3, [("Hex", "", f"other {i}")]) for i in range(2)])
        self.ro.set_brute_results(res)
        _env.pump(10)
        return res

    def _page_link(self, key):
        text = self.ro.toPlainText()
        return next(pg for a, b, pg in self.ro._pages if pg[0] == key and "sonrakiler" in text[a:b])

    def test_page_change_drops_a_hidden_candidate_and_keeps_a_visible_one(self):
        res = self._paged()
        self._click(self._at("candidate 1"))
        self.assertEqual(self.ro.selected_candidate()["result"], "candidate 1")
        self.ro._show_page(*self._page_link("ranked"))      # 2. sayfa: aday 1 artık görünmüyor
        self.assertIsNone(self.ro.selected_candidate())
        self.assertIsNone(self._highlight())
        self.assertEqual(len(self.sel_events), 2)
        # "diğer" bölümündeki aday, "olası" bölümünün sayfası değişse de görünür kalır
        self._click(self._at("other 1"))
        self.ro._show_page(*self._page_link("ranked"))
        cand = self.ro.selected_candidate()
        self.assertEqual(cand["result"], "other 1")
        self.assertIs(cand["steps"], res["other"][1][1])
        self.assertTrue(self._highlight()[0].startswith("  [ 30.0%] Hex:  other 1"), "vurgu yeni yerinde")
        self.assertEqual(len(self.sel_events), 3)

    def test_filter_keeps_a_matching_candidate_and_drops_others(self):
        res = _brute_res([(0.9, [("ROT13", "", "hello world")]), (0.8, [("Hex", "", "attack at dawn")])])
        self.ro.set_brute_results(res)
        _env.pump(10)
        self._click(self._at("attack at dawn"))
        self.ro.set_brute_results(res, "dawn")
        self.assertEqual(self.ro.selected_candidate()["result"], "attack at dawn")
        self.assertEqual(len(self.sel_events), 1)
        self.ro.set_brute_results(res, "hello")
        self.assertIsNone(self.ro.selected_candidate())
        self.assertEqual(len(self.sel_events), 2)

    def test_plain_copy_does_not_touch_the_selection(self):
        self._paged()
        self._click(self._at("candidate 2"))
        before = (self.ro.selected_candidate(), self._highlight()[0], list(self.ro._rows))
        self.ro.brute_plain_text()
        self.assertEqual((self.ro.selected_candidate(), self._highlight()[0], list(self.ro._rows)), before)

    def test_key_is_part_of_the_candidate(self):
        # bugün key veren genel çağıran yok: magic çizimi tek anahtarlı aday satırına indirgenir
        with mock.patch.object(self.ro, "_write_magic",
                               side_effect=lambda st: self.ro._render_candidate(0.85, STEPS3, key="LEMON")):
            self.ro.set_magic({"input": "girdi"})
        _env.pump(10)
        self._click(self._at("hello world final"))
        self.assertEqual(self.ro.selected_candidate()["key"], "LEMON")


# ------------------------------------------------------------------ R3: sağ tık menüsü
class CandidateMenuTest(_Base):
    def setUp(self):
        super().setUp()
        self.inputs, self.pins, self.recipes, self.applies = [], [], [], []
        self.ro.send_to_input.connect(self.inputs.append)
        self.ro.pin_requested.connect(lambda t, n: self.pins.append((t, n)))
        self.ro.open_as_recipe.connect(lambda s, i: self.recipes.append((s, i)))
        self.ro.apply_requested.connect(self.applies.append)

    def test_candidate_menu_actions_emit_the_right_data(self):
        self._magic()
        cand = self.ro._rows[0][2]
        menu = self.ro._candidate_menu(cand)
        self.addCleanup(menu.deleteLater)
        self.assertIsInstance(menu, QMenu)
        # v1.30: Otomatik analiz adayında ileri taşıma eylemleri (araç listesi verilmemişse
        # "araca gönder" alt menüsü yok)
        # v1.35: adayın sonucu için "Hex olarak kopyala" / "Hex dökümü…" (ham baytlar birebir)
        self.assertEqual(self._texts(menu), ["Sonucu girdiye gönder", "Pano'ya ekle", "Reçete olarak aç",
                                             "Akışı göster", "—", "Hex olarak kopyala", "Hex dökümü…",
                                             "—", "Bu adaydan Magic'e devam et",
                                             "Genel anahtar yap", "Pano'ya anahtar adayı olarak ekle",
                                             "—", "Kopyala", "Tümünü seç", "—",
                                             "Tüm raporu kopyala"])
        self._trigger(menu, "Sonucu girdiye gönder")
        self.assertEqual(self.inputs, ["hello world final"])
        self._trigger(menu, "Pano'ya ekle")
        self.assertEqual(self.pins, [("hello world final", "Base64 → ROT13 zinciri")])
        self._trigger(menu, "Reçete olarak aç")
        self.assertEqual(len(self.recipes), 1)
        self.assertEqual(self.recipes[0][0], STEPS4)
        self.assertEqual(self.recipes[0][1], "aGVsbG8=")
        self._trigger(menu, "Akışı göster")
        self.assertEqual(len(self.flows), 1)
        self.assertEqual(self.flows[0][0], STEPS4)
        self.assertEqual(self.flows[0][1], "aGVsbG8=")
        self.assertEqual(self.applies, [])

    def test_copy_is_enabled_only_with_a_text_selection(self):
        self._magic()
        cand = self.ro._rows[0][2]
        with mock.patch.object(self.ro, "copy") as copy:
            menu = self.ro._candidate_menu(cand)
            act = next(a for a in menu.actions() if a.text() == "Kopyala")
            self.assertFalse(act.isEnabled())
            self.ro.selectAll()
            menu2 = self.ro._candidate_menu(cand)
            act2 = next(a for a in menu2.actions() if a.text() == "Kopyala")
            self.assertTrue(act2.isEnabled())
            act2.trigger()
            copy.assert_called_once_with()
        self.ro.moveCursor(QTextCursor.Start)
        self._trigger(self.ro._candidate_menu(cand), "Tümünü seç")
        self.assertEqual(self.ro.textCursor().selectedText().replace(" ", "\n"), self.ro.toPlainText())

    def _copied(self, menu):
        clip = mock.Mock()
        with mock.patch("gui.rich_output.QApplication.clipboard", return_value=clip):
            self._trigger(menu, "Tüm raporu kopyala")
        clip.setText.assert_called_once()
        return clip.setText.call_args[0][0]

    def test_copy_whole_report(self):
        # brute: tüm adaylar (sayfalamadan), belirteçsiz
        with mock.patch("gui.rich_output._MAX_SHOWN", 2):
            res = _brute_res([(0.9, [("ROT13", "", f"candidate {i}")]) for i in range(5)])
            self.ro.set_brute_results(res)
            got = self._copied(self.ro._report_menu())
        self.assertEqual(got, self.ro.brute_plain_text())
        self.assertIn("candidate 4", got)
        # magic: görünen metin, "akış ›" belirteçleri olmadan
        self._magic()
        got = self._copied(self.ro._candidate_menu(self.ro._rows[0][2]))
        self.assertEqual(got, self.ro.toPlainText().replace("   akış ›\n", "\n"))
        self.assertNotIn("akış ›\n", got)
        self.assertIn("İLK TUR", got)
        # boş girdi
        self.ro.set_magic({"empty": True, "input": ""})
        self.assertEqual(self._copied(self.ro._report_menu()), "(girdi boş)")

    def test_context_menu_event_shows_only_the_built_menu(self):
        self._show()
        self._magic()
        shown = []

        def fake_exec(menu, global_pos):
            shown.append(self._texts(menu))
            self.assertIsInstance(global_pos, QPoint)

        # Menü kutusu testte AÇILMAZ: contextMenuEvent kurulan menüyü yalnız _exec_menu ile gösterir
        with mock.patch.object(self.ro, "_exec_menu", side_effect=fake_exec):
            pt = self._at("Hex:  abc")
            self.ro.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Mouse, pt,
                                                       self.ro.viewport().mapToGlobal(pt)))
            self.assertEqual(shown[-1][0], "Sonucu girdiye gönder")
            self.assertEqual(self.ro.selected_candidate()["result"], "abc", "sağ tık adayı seçer")
            pt = self._at("GİRDİ PROFİLİ")
            self.ro.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Mouse, pt,
                                                       self.ro.viewport().mapToGlobal(pt)))
            self.assertEqual(shown[-1], ["Kopyala", "Tümünü seç", "—", "Tüm raporu kopyala"])
            self.assertEqual(self.ro.selected_candidate()["result"], "abc", "aday dışında sağ tık seçimi bırakır")
        self.assertEqual(len(shown), 2)
        # düz metin görünümü: bizim menümüz kurulmaz (Qt'nin standart menüsü gösterilir)
        self.ro.setPlainText("düz çıktı")
        self.assertIsNone(self.ro._menu_at(self._at("düz")))


# ------------------------------------------------------------------ R4: "[Uygula]" adayları
class ApplyCandidatesTest(_Base):
    HEAD = ["# Otomatik ikili→metin · 16 hane", "# (skora göre en olası 2 / 9 aday)", ""]

    def setUp(self):
        super().setUp()
        self.applies, self.inputs, self.pins = [], [], []
        self.ro.apply_requested.connect(self.applies.append)
        self.ro.send_to_input.connect(self.inputs.append)
        self.ro.pin_requested.connect(lambda t, n: self.pins.append((t, n)))
        self.a1 = {"mode": "Manuel", "zero": "a", "one": "b", "bits": 8}
        self.a2 = {"mode": "Manuel", "zero": "b", "one": "a", "bits": 7}
        self.cands = [(0.76, "'a'=0 'b'=1 · 8bit · MSB · satır-majör", "attack\nat dawn", self.a1),
                      (0.31, "'b'=0 'a'=1 · 7bit · LSB · spiral⟲ 4×4", "yellowsubmarine", self.a2)]

    def _set(self, cands=None, note=""):
        self.ro.set_candidates(self.HEAD, self.cands if cands is None else cands, note)
        _env.pump(10)

    def test_lines_are_full_and_in_order(self):
        self._set(note="manuel modda ayarı gir")
        text = self.ro.toPlainText()
        self.assertTrue(text.startswith("# Otomatik ikili→metin · 16 hane\n# (skora göre en olası 2 / 9 aday)\n\n"))
        self.assertIn("Not: manuel modda ayarı gir\n", text)
        lines = [ln for ln in text.split("\n") if ln.startswith("[Uygula]")]
        self.assertEqual(lines, ["[Uygula]  [ 76.0%] 'a'=0 'b'=1 · 8bit · MSB · satır-majör:  attack⏎at dawn",
                                 "[Uygula]  [ 31.0%] 'b'=0 'a'=1 · 7bit · LSB · spiral⟲ 4×4:  yellowsubmarine"])
        self.assertEqual(_underlined(self.ro.document()), [])
        self.assertEqual(self.ro._clicks, [], "akış belirteci yok")
        self._set(cands=[])
        self.assertIn("(aday yok)", self.ro.toPlainText())

    def test_apply_mark_click_emits_the_apply_dict_and_selects(self):
        self._show()
        self._set()
        self._click(self._at("[Uygula]", 1))
        self.assertEqual(len(self.applies), 1)
        self.assertEqual(self.applies[0], self.a2)
        self.assertEqual(self.ro.selected_candidate(),
                         {"score": 0.31, "label": "'b'=0 'a'=1 · 7bit · LSB · spiral⟲ 4×4",
                          "result": "yellowsubmarine", "apply": self.a2})
        self.assertEqual(self.flows, [])
        # metne tık yalnız seçer, uygulamaz
        self._click(self._at("attack"))
        self.assertEqual(len(self.applies), 1)
        self.assertEqual(self.ro.selected_candidate()["result"], "attack\nat dawn")
        self.assertEqual(len(self.sel_events), 2)
        # başlığa tık seçimi kaldırır
        self._click(self._at("Otomatik"))
        self.assertIsNone(self.ro.selected_candidate())

    def test_twenty_thousand_char_candidate_is_kept_in_full(self):
        self._show()
        long = "Q" * 20000 + " son"
        self._set(cands=[(0.9, "uzun", long, {"bits": 8})])
        self.assertIn("[Uygula]  [ 90.0%] uzun:  " + long + "\n", self.ro.toPlainText())
        self.assertNotIn("…", self.ro.toPlainText())
        self._click(self._at("[Uygula]"))
        self.assertEqual(self.ro.selected_candidate()["result"], long)
        self.assertEqual(self.applies, [{"bits": 8}])

    def test_menu_actions(self):
        self._set()
        cand = self.ro._rows[0][2]
        menu = self.ro._candidate_menu(cand)
        self.addCleanup(menu.deleteLater)
        self.assertEqual(self._texts(menu), ["Bu ayarı uygula", "Sonucu girdiye gönder", "Pano'ya ekle", "—",
                                             "Kopyala", "Tümünü seç", "—", "Tüm raporu kopyala"])
        self._trigger(menu, "Bu ayarı uygula")
        self.assertEqual(self.applies[0], self.a1)
        self._trigger(menu, "Sonucu girdiye gönder")
        self.assertEqual(self.inputs, ["attack\nat dawn"])
        self._trigger(menu, "Pano'ya ekle")
        self.assertEqual(self.pins, [("attack\nat dawn", "'a'=0 'b'=1 · 8bit · MSB · satır-majör")])

    def test_report_has_the_same_information_without_the_marks(self):
        self._set(note="n")
        clip = mock.Mock()
        with mock.patch("gui.rich_output.QApplication.clipboard", return_value=clip):
            self._trigger(self.ro._report_menu(), "Tüm raporu kopyala")
        got = clip.setText.call_args[0][0]
        self.assertEqual(got, self.ro.toPlainText().replace("[Uygula]  ", ""))
        self.assertIn("[ 76.0%] 'a'=0 'b'=1 · 8bit · MSB · satır-majör:  attack⏎at dawn\n", got)

    def test_tip_cursor_and_colours(self):
        self._show()
        self._set()
        text = self.ro.toPlainText()
        tips = {text[a:b]: t for a, b, t in self.ro._tips}
        self.assertEqual(tips["[Uygula]"], "Bu ayarı uygula")
        vp = self.ro.viewport()
        self._mouse(QEvent.MouseMove, self._at("[Uygula]"), Qt.NoButton, Qt.NoButton)
        self.assertEqual(vp.cursor().shape(), Qt.PointingHandCursor)
        self._mouse(QEvent.MouseMove, self._at("attack"), Qt.NoButton, Qt.NoButton)
        self.assertEqual(vp.cursor().shape(), Qt.IBeamCursor)
        self._click(self._at("attack"))
        for dark in (True, False):
            with self.subTest(dark=dark), mock.patch("gui.theme.is_dark", return_value=dark):
                theme.notifier().changed.emit()
                self.assertEqual(self.ro.toPlainText(), text)
                cur = QTextCursor(self.ro.document())
                cur.setPosition(text.index("[Uygula]") + 1)
                self.assertEqual(cur.charFormat().foreground().color().name(), theme.css("link", dark))
                self.assertEqual(self.ro.selected_candidate()["result"], "attack\nat dawn")
                self.assertEqual(self._highlight()[1].background().color().name(), theme.css("info_bg", dark))
        self.assertEqual(len(self.sel_events), 1)

    def test_plain_text_after_candidates_drops_marks(self):
        self._set()
        self.ro.setPlainText("düz")
        self.assertEqual((self.ro._applies, self.ro._rows), ([], []))
        self.assertIsNone(self.ro.selected_candidate())


# ------------------------------------------------------------------ R2/R3: onarımlar
class CandidateRowRobustnessTest(_Base):
    """Blok bölen karakterler, yarıda kalan çizim, eşit içerikli yeniden çizim, adayın girdisi."""

    def setUp(self):
        super().setUp()
        self._show()
        self.recipes = []
        self.ro.open_as_recipe.connect(lambda s, i: self.recipes.append((s, i)))

    def _menu_texts_at(self, pt):
        shown = []
        with mock.patch.object(self.ro, "_exec_menu", side_effect=lambda m, _p: shown.append(self._texts(m))):
            self.ro.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Mouse, pt,
                                                       self.ro.viewport().mapToGlobal(pt)))
        self.assertEqual(len(shown), 1)
        return shown[0]

    def test_block_breaking_chars_keep_the_whole_row_one_candidate(self):
        # insertText "\r" ve U+2029'u blok ayırıcıya çevirir: adayın ikinci parçası da o adaydır
        for ch in ("\r", " "):
            with self.subTest(ch=repr(ch), view="candidates"):
                a = {"bits": 7}
                self.ro.set_candidates(["Başlık"], [(0.76, "etiket", f"attack{ch}AT DAWN", a),
                                                    (0.5, "e2", "yellowsubmarine", {"bits": 8})])
                _env.pump(10)
                self.assertGreater(self.ro.document().blockCount(), 4, "metin gerçekten bloklara bölündü")
                self._click(self._at("attack"))
                self.assertIs(self.ro.selected_candidate()["apply"], a)
                n = len(self.sel_events)
                self._click(self._at("AT DAWN"))
                self.assertIs(self.ro.selected_candidate()["apply"], a, "ikinci parça aynı aday")
                self.assertEqual(len(self.sel_events), n, "aynı aday: sinyal yok")
                self.ro.clear_selection_candidate()
                self.assertEqual(self._menu_texts_at(self._at("AT DAWN"))[0], "Bu ayarı uygula")
                self.assertIs(self.ro.selected_candidate()["apply"], a, "sağ tık adayı seçer")
                self._click(self._at("yellowsubmarine"))
                self.assertEqual(self.ro.selected_candidate()["result"], "yellowsubmarine")
                self._click(self._at("Başlık"))
                self.assertIsNone(self.ro.selected_candidate(), "başlık aday değil")
            with self.subTest(ch=repr(ch), view="magic"):
                self._magic(ranked=[(0.9, [("Hex", "", f"attack{ch}AT DAWN")]), (0.4, [("ROT13", "", "abc")])])
                self._click(self._at("AT DAWN"))
                self.assertEqual(self.ro.selected_candidate()["result"], f"attack{ch}AT DAWN")
                self.ro.clear_selection_candidate()
                self.assertEqual(self._menu_texts_at(self._at("AT DAWN"))[0], "Sonucu girdiye gönder")
                self._click(self._at("ROT13:  abc"))
                self.assertEqual(self.ro.selected_candidate()["result"], "abc", "sonraki aday ayrı kalır")
                self._click(self._at("GİRDİ PROFİLİ"))
                self.assertIsNone(self.ro.selected_candidate())

    def test_failed_draw_drops_the_selection_and_leaves_plain_text(self):
        bad = {
            "magic": lambda: self.ro.set_magic({"input": "x", "ranked": []}),          # 'profile' yok
            "brute": lambda: self.ro.set_brute_results({"ranked": [(0.9, None)]}),     # adım listesi yok
            "candidates": lambda: self.ro.set_candidates(["Başlık"], [(0.5, "eksik")]),  # eksik öğe
        }
        for name, draw in bad.items():
            with self.subTest(view=name):
                self._magic()
                self._click(self._at("hello world final"))
                self.assertIsNotNone(self.ro.selected_candidate())
                n = len(self.sel_events)
                with self.assertRaises((KeyError, TypeError, ValueError)):
                    draw()
                self.assertIsNone(self.ro.selected_candidate())
                self.assertEqual(len(self.sel_events), n + 1)
                self.assertIsNone(self.sel_events[-1], "dinleyici seçimi kalkmış görür")
                self.assertEqual((self.ro._rows, self.ro._clicks, self.ro._applies), ([], [], []))
                self.assertEqual(self.ro.extraSelections(), [])
                # yarım metin düz metindir: tık seçmez, bizim menümüz kurulmaz, tema yeniden çizmez
                text = self.ro.toPlainText()
                if text.strip():
                    self._click(self._point(1))
                    self.assertIsNone(self.ro._menu_at(self._point(1)))
                self.assertIsNone(self.ro.selected_candidate())
                for dark in (True, False):
                    with mock.patch("gui.theme.is_dark", return_value=dark):
                        theme.notifier().changed.emit()
                self.assertEqual(self.ro.toPlainText(), text)
        # yeni bir başarılı çizim normal çalışır
        self._magic()
        self._click(self._at("Hex:  abc"))
        self.assertEqual(self.ro.selected_candidate()["result"], "abc")

    def test_selected_candidate_is_none_outside_the_rich_view(self):
        self._magic()
        self._click(self._at("hello world final"))
        self.ro._magic = None       # görünüm zengin değil (ör. dışarıdan yarıda kalan durum)
        self.assertIsNone(self.ro.selected_candidate())

    def test_equal_content_redraw_keeps_the_selection_without_a_signal(self):
        import copy
        # magic: aynı içerikli YENİ adım nesneleri
        st = self._magic()
        self._click(self._at("hello world final"))
        self.assertEqual(len(self.sel_events), 1)
        st2 = copy.deepcopy(st)
        self.assertIsNot(st2["ranked"][0][1], st["ranked"][0][1])
        self.ro.set_magic(st2)
        cand = self.ro.selected_candidate()
        self.assertIs(cand["steps"], st2["ranked"][0][1], "seçim yeni nesneye taşındı")
        self.assertEqual(len(self.sel_events), 1, "eşit içerik: sinyal yok")
        self.assertTrue(self._highlight()[0].startswith("  [ 85.0%] Base64 → ROT13:"))
        # aynı adımlar ama BAŞKA girdi: başka adaydır, seçim kalkar
        st3 = copy.deepcopy(st)
        st3["input"] = "YWJj"
        self.ro.set_magic(st3)
        self.assertIsNone(self.ro.selected_candidate())
        self.assertEqual(len(self.sel_events), 2)
        # AYNI adım nesneleri ama başka girdi de başka adaydır
        self.ro.set_magic(st)
        self._click(self._at("hello world final"))
        self.ro.set_magic(dict(st, input="YWJj"))
        self.assertIsNone(self.ro.selected_candidate())
        self.assertEqual(len(self.sel_events), 4)
        # [Uygula] adayları: aynı içerikli yeni liste / yeni ayar sözlüğü
        cands = [(0.76, "etiket", "attack at dawn", {"bits": 8}), (0.3, "e2", "abc", {"bits": 7})]
        self.ro.set_candidates(["Başlık"], cands)
        _env.pump(10)
        self._click(self._at("attack at dawn"))
        n = len(self.sel_events)
        new = copy.deepcopy(cands)
        self.ro.set_candidates(["Başlık"], new)
        self.assertIs(self.ro.selected_candidate()["apply"], new[0][3])
        self.assertEqual(len(self.sel_events), n)
        # içerik değişti: seçim kalkar
        self.ro.set_candidates(["Başlık"], [(0.76, "etiket", "attack at dawn", {"bits": 6})])
        self.assertIsNone(self.ro.selected_candidate())
        self.assertEqual(len(self.sel_events), n + 1)

    def test_candidate_carries_its_input(self):
        self._magic()
        self._click(self._at("hello world final"))
        self.assertEqual(self.ro.selected_candidate()["input"], "aGVsbG8=")
        res = _brute_res([(0.9, [("ROT13", "", "attack at dawn")])])
        self.ro.set_brute_results(res)
        _env.pump(10)
        self._click(self._at("attack at dawn"))
        self.assertEqual(self.ro.selected_candidate()["input"], "girdi")
        # menü adayın kendi girdisini taşır (görünümün o anki girdisini değil)
        cand = dict(self.ro._rows[0][2], input="başka girdi")
        self._trigger(self.ro._candidate_menu(cand), "Reçete olarak aç")
        self._trigger(self.ro._candidate_menu(cand), "Akışı göster")
        self.assertEqual(self.recipes[-1][1], "başka girdi")
        self.assertEqual(self.flows[-1][1], "başka girdi")
        # uygulanabilir adayın anahtar kümesi değişmedi
        self.ro.set_candidates(["Başlık"], [(0.5, "etiket", "abc", {"bits": 8})])
        _env.pump(10)
        self._click(self._at("abc"))
        self.assertEqual(set(self.ro.selected_candidate()), {"score", "label", "result", "apply"})


# ------------------------------------------------------------------ R5: okunurluk
class SelectionReadabilityTest(unittest.TestCase):
    def test_every_row_role_reads_on_the_selection_background(self):
        from gui.rich_output import SELECTION_BG
        for dark in (False, True):
            bg = theme.css(SELECTION_BG, dark)
            for role in ("ok", "link", "muted", "key", "note"):
                with self.subTest(dark=dark, role=role):
                    self.assertGreaterEqual(theme.contrast(theme.css(role, dark), bg), 4.5)
            self.assertGreaterEqual(theme.contrast(theme.TEXT["dark" if dark else "light"], bg), 4.5)


if __name__ == "__main__":
    unittest.main()


class RawBytesViewTest(unittest.TestCase):
    """v1.35: ham baytlar çıktıda metin DEĞİŞTİRİLMEDEN gösterilir; kopya/taşıma birebir."""

    def setUp(self):
        _env.qapp()
        from gui.rawfont import install
        from gui.rich_output import RichOutput
        install()
        self.ro = RichOutput()
        self.addCleanup(self.ro.deleteLater)

    def test_plain_text_keeps_raw_chars_and_crlf_does_not_shift(self):
        from core.rawbytes import decode_lossless, encode_lossless
        data = b"a\r\nb\r\nc\xce\xc8d\r\n\xa0\x9f \xc3\xbc"
        t = decode_lossless(data)
        self.ro.setPlainText(t)
        got = self.ro.toPlainText()
        self.assertEqual(encode_lossless(got), data.replace(b"\r\n", b"\n"),
                         "ham baytlar ve geçerli ü korunur (CRLF yalnız satır sonu olur)")
        self.ro.selectAll()
        md = self.ro.createMimeDataFromSelection()
        self.assertEqual(encode_lossless(md.text()), data.replace(b"\r\n", b"\n"))

    def test_raw_tooltip(self):
        from core.rawbytes import decode_lossless
        self.ro.setPlainText(decode_lossless(b"A\xceB"))
        self.assertEqual(self.ro._raw_tip(1), "ham bayt 0xCE (206)")
        self.assertIsNone(self.ro._raw_tip(0))

    def test_raw_glyphs_come_from_the_bundled_font(self):
        from PySide6.QtGui import QFontDatabase, QFont, QFontMetrics
        self.assertIn("CTB Raw Bytes", QFontDatabase.families())
        fm = QFontMetrics(QFont("CTB Raw Bytes"))
        for b in (0x80, 0x9F, 0xA0, 0xAD, 0xCE, 0xFF):
            self.assertTrue(fm.inFontUcs4(0xF700 + b), hex(b))
        # yazı tipi YALNIZ ham bayt karakterlerini içerir: normal harfler uygulamanın yazı tipinden gelir
        try:
            from fontTools.ttLib import TTFont
        except ImportError:
            self.skipTest("fontTools yok")
        from gui.rawfont import _font_path
        cmap = TTFont(_font_path()).getBestCmap()
        self.assertEqual(set(cmap), set(range(0xF780, 0xF800)))
