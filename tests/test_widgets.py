"""Bağımsız GUI bileşenleri: RichOutput, SpiralView, FlowDialog."""
from tests import _env

import unittest
from unittest import mock

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QTextCursor
from PySide6.QtWidgets import QApplication

from core.ops.transform import SpiralOp


class RichOutputTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        from gui.rich_output import RichOutput
        self.ro = RichOutput()
        self.addCleanup(QApplication.setDoubleClickInterval, QApplication.doubleClickInterval())
        QApplication.setDoubleClickInterval(60)

    def _settle(self):
        """Olay döngüsünü çift tıklama süresinden uzun çalıştırır: GECİKMELİ bir akış yayımı
        olmadığını göstermek için (akış, puana / "akış ›"ya tıkın bırakışında HEMEN yayılır)."""
        _env.pump(QApplication.doubleClickInterval() + 150)

    def _first_char_format(self):
        cur = self.ro.textCursor()
        cur.setPosition(0)
        cur.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor)
        return cur.charFormat()

    def test_plain_text_after_magic_is_not_underlined(self):
        st = {"input": "x", "profile": ["profil"], "note": "", "top": None,
              "ranked": [(0.9, [("ROT13", {}, "hello")])], "brute": []}
        self.ro.set_magic(st)
        self.assertTrue(self.ro._clicks, "magic görünümü tıklanabilir aralık üretmeli")
        self.ro.setPlainText("duz cikti metni")
        self.assertEqual(self.ro._clicks, [])
        self.assertEqual(self.ro._tips, [])
        self.assertFalse(self._first_char_format().fontUnderline(),
                         "düz metin önceki görünümün altı-çizili formatını devralmamalı")
        self.assertFalse(self.ro.currentCharFormat().fontUnderline())

    def test_failed_render_does_not_freeze_later_output(self):
        with self.assertRaises(KeyError):
            self.ro.set_magic({"input": "x", "profile": ["p"]})     # eksik anahtar → yarıda kalır
        self.ro.setPlainText("duz metin")
        self.assertEqual(self.ro.toPlainText(), "duz metin")
        with self.assertRaises(KeyError):
            self.ro.set_magic({"input": "x", "profile": ["p"]})
        fired = []
        self.ro.textChanged.connect(lambda: fired.append(1))
        self.ro.set_brute_results({"ranked": [(0.5, [("A", "", "ok text")])]})
        self.assertIn("ok text", self.ro.toPlainText())
        self.assertTrue(fired, "çizim bitince textChanged yayılmalı (istatistikler güncellensin)")

    def test_clear_drops_stale_tooltip_and_click_ranges(self):
        # guidiger-13: clear() sonrası eski ipucu/tıklama aralıkları boş belgede asılı kalmamalı
        self.ro.set_brute_results({"ranked": [(0.9, [("ROT13", "", "hello world")])],
                                   "sweep": [("Base64", "abc")]})
        self.assertTrue(self.ro._tips and self.ro._clicks)
        self.ro.clear()
        self.assertEqual(self.ro.toPlainText(), "")
        self.assertEqual(self.ro._tips, [])
        self.assertEqual(self.ro._clicks, [])
        # yarıda kalmış çizimden sonra da güvenli
        with self.assertRaises(KeyError):
            self.ro.set_magic({"input": "x", "profile": ["p"]})
        self.ro.clear()
        self.ro.setPlainText("duz")
        self.assertEqual(self.ro.toPlainText(), "duz")

    def test_magic_view_does_not_need_removed_keys(self):
        # capraz-9: Magic durumundaki 'brute' (hep boş) ve 'top' anahtarları olmadan da çizilmeli
        st = {"input": "x", "profile": ["profil"], "ranked": [(0.9, [("ROT13", {}, "hello")])],
              "sweep": [("Base64", None)]}
        self.ro.set_magic(st)
        text = self.ro.toPlainText()
        self.assertIn("hello", text)
        self.assertIn("uygulanamadı", text)
        self.assertNotIn("BRUTE-FORCE DENEMELERİ", text)
        # eski biçim (anahtarlar dolu) de çalışmaya devam eder; ölü bölüm çizilmez
        st.update(note="bir not", top=1, brute=[("Affine", "a=5", "zzz")],
                  ranked=[(0.9, [("ROT13", {}, "hello")]), (0.8, [("Atbash", {}, "svool")])])
        self.ro.set_magic(st)
        text = self.ro.toPlainText()
        self.assertIn("bir not", text)
        self.assertIn("hello", text)
        self.assertNotIn("svool", text, "'top' verilmişse yine uygulanır")
        self.assertNotIn("BRUTE-FORCE DENEMELERİ", text)

    # ---------------------------------------------------------- fare (guidiger-5)
    def _show_magic(self):
        st = {"input": "x", "profile": ["profil"], "note": "", "top": None,
              "ranked": [(0.9, [("ROT13", {}, "hello world this is a test")])], "brute": []}
        self.ro.resize(900, 400)
        self.ro.show()
        self.ro.set_magic(st)
        _env.pump(20)
        self.got = []
        self.ro.flow_requested.connect(lambda steps, _inp: self.got.append(steps))
        return self._result_range()     # sonuç belirtecinin [başlangıç, bitiş) aralığı

    def _result_range(self, n=0):
        """n. sonuç belirtecinin (ipucu "Algoritma: …") [başlangıç, bitiş) aralığı."""
        return [r[:2] for r in self.ro._tips if r[2].startswith("Algoritma")][n]

    def _click_target(self, label, n=0):
        """n. adayın puanının ("[") ya da "akış ›" belirtecinin üstünde bir nokta."""
        text = self.ro.toPlainText()
        a = [a for a, b, _s in self.ro._clicks if text[a:b].startswith(label)][n]
        x0, x1, y = self._char_box(a + 1)
        return QPoint((x0 + x1) // 2, y)

    def _char_box(self, idx):
        """idx. karakterin görünümdeki (sol x, sağ x, orta y) konumu."""
        a = QTextCursor(self.ro.document())
        a.setPosition(idx)
        b = QTextCursor(self.ro.document())
        b.setPosition(idx + 1)
        ra, rb = self.ro.cursorRect(a), self.ro.cursorRect(b)
        return ra.x(), rb.x(), ra.center().y()

    def _mouse(self, kind, pos, button, buttons, mods=Qt.NoModifier):
        vp = self.ro.viewport()
        ev = QMouseEvent(kind, QPointF(pos), QPointF(vp.mapToGlobal(pos)), button, buttons, mods)
        QApplication.sendEvent(vp, ev)

    def _click(self, pos, button=Qt.LeftButton):
        self._mouse(QEvent.MouseButtonPress, pos, button, button)
        self._mouse(QEvent.MouseButtonRelease, pos, button, Qt.NoButton)

    def test_only_plain_left_click_opens_flow(self):
        a, b = self._show_magic()
        _x0, _x1, y = self._char_box(a + 2)
        pt = self._click_target("[")                    # UX planı Aşama 1: tıklanabilir olan puan
        self._click(pt, Qt.RightButton)
        self._settle()
        self.assertEqual(len(self.got), 0, "sağ tık akış penceresi açmamalı")
        self._click(pt, Qt.MiddleButton)
        self._settle()
        self.assertEqual(len(self.got), 0, "orta tık akış penceresi açmamalı")
        # sürükleyerek metin seçme (puandan sonuç metnine)
        far = QPoint(self._char_box(b - 3)[0], y)
        self._mouse(QEvent.MouseButtonPress, pt, Qt.LeftButton, Qt.LeftButton)
        self.assertEqual(len(self.got), 0, "akış basışta değil bırakışta açılmalı")
        self._mouse(QEvent.MouseMove, far, Qt.NoButton, Qt.LeftButton)
        self._mouse(QEvent.MouseButtonRelease, far, Qt.LeftButton, Qt.NoButton)
        self._settle()
        self.assertTrue(self.ro.textCursor().hasSelection())
        self.assertEqual(len(self.got), 0, "metin seçmek akış penceresi açmamalı")
        # satırın sağındaki boş alan
        self._click(QPoint(self.ro.viewport().width() - 6, y))
        self._settle()
        self.assertEqual(len(self.got), 0, "satır sonundan sonraki boşluk tıklanabilir olmamalı")
        # sonuç metnine düz sol tık: seçilebilir düz metindir, akış açmaz
        x0, x1, _y = self._char_box(a + 2)
        self._click(QPoint((x0 + x1) // 2, y))
        self._settle()
        self.assertEqual(len(self.got), 0, "sonuç metni tıklanınca akış açılmamalı")
        # puana düz sol tık: bırakışta HEMEN açılır
        self._click(pt)
        self.assertEqual(len(self.got), 1)
        self.assertEqual(self.got[0][-1][2], "hello world this is a test")
        self._settle()
        self.assertEqual(len(self.got), 1, "tek tık akışı tam bir kez açmalı")

    def test_double_click_selects_a_word_without_opening_flow(self):
        a, _b = self._show_magic()
        x0, x1, y = self._char_box(a + 2)               # "hello" sözcüğünün içi
        pt = QPoint((x0 + x1) // 2, y)
        # gerçek çift tıklamanın olay dizisi: bas, bırak, çift-tık, bırak
        self._mouse(QEvent.MouseButtonPress, pt, Qt.LeftButton, Qt.LeftButton)
        self._mouse(QEvent.MouseButtonRelease, pt, Qt.LeftButton, Qt.NoButton)
        self.assertEqual(len(self.got), 0, "sonuç metnine tık akış açmamalı")
        self._mouse(QEvent.MouseButtonDblClick, pt, Qt.LeftButton, Qt.LeftButton)
        self._mouse(QEvent.MouseButtonRelease, pt, Qt.LeftButton, Qt.NoButton)
        self._settle()
        self.assertEqual(self.ro.textCursor().selectedText(), "hello")
        self.assertEqual(len(self.got), 0, "çift tıklama (kelime seçme) akış penceresi açmamalı")
        # puana düz tık yine açar (seçim basışta kalkar)
        self._settle()
        self._click(self._click_target("["))
        self.assertEqual(len(self.got), 1)

    def test_click_on_score_or_flow_mark_opens_flow_at_once(self):
        # UX planı Aşama 1: tıklama hedefi seçilebilir metinle çakışmaz → çift tıklama gecikmesi yok
        self._show_magic()
        QApplication.setDoubleClickInterval(250)
        self.assertFalse(hasattr(self.ro, "_flow_timer"), "gecikme düzeneği kaldırıldı")
        self._click(self._click_target("["))
        self.assertEqual(len(self.got), 1, "bırakışta, zamanlayıcı beklemeden açılmalı")
        self._click(self._click_target("akış ›"))
        self.assertEqual(len(self.got), 2)
        self._settle()
        self.assertEqual(len(self.got), 2, "her tık tam bir kez açmalı")

    def test_hit_test_does_not_shift_by_half_a_character(self):
        a, b = self._show_magic()
        for idx in (a, b - 1):                      # belirtecin ilk ve son karakteri
            x0, x1, y = self._char_box(idx)
            w = x1 - x0
            for frac in (0.2, 0.8):
                got = self.ro._index_at(QPoint(int(x0 + w * frac), y))
                self.assertEqual(got, idx, f"karakter {idx}, yatay oran {frac}")
        # belirteçten ÖNCEKİ karakterin sağ yarısı komşunun ipucunu göstermemeli
        x0, x1, y = self._char_box(a - 1)
        self.assertEqual(self.ro._index_at(QPoint(int(x0 + (x1 - x0) * 0.8), y)), a - 1)
        self.assertEqual(self.ro._index_at(QPoint(self.ro.viewport().width() - 6, y)), -1)

    def test_hit_test_on_wrapped_line(self):
        long = "abcdefghij" * 60        # boşluksuz: satır herhangi bir karakterde sarılır
        self.ro.resize(420, 400)
        self.ro.show()
        self.ro.set_brute_results({"ranked": [(0.9, [("ROT13", "", long)])]})
        _env.pump(20)
        a, b = self._result_range()
        ys = sorted({self._char_box(i)[2] for i in range(a, b - 1)})
        self.assertGreater(len(ys), 1, "senaryo: belirteç birden çok görsel satıra sarılmalı")
        # ilk görsel satırın SON karakteri: sağ yarısı da o karaktere ait olmalı
        last = max(i for i in range(a, b - 1) if self._char_box(i)[2] == ys[0])
        x0, _x1, y = self._char_box(last)
        w = x0 - self._char_box(last - 1)[0]
        self.assertEqual(self.ro._index_at(QPoint(int(x0 + w * 0.8), y)), last)
        self.assertEqual(self.ro._index_at(QPoint(int(x0 + w * 0.2), y)), last)
        # her satırdan bir isabet aynı sonuç belirtecini bulmalı
        for yy in ys[:3]:
            tip = self.ro._find(self.ro._tips, self.ro._index_at(QPoint(60, yy)))
            self.assertEqual(tip, "Algoritma: ROT13")

    def test_newline_is_not_clickable(self):
        self._show_magic()
        text = self.ro.toPlainText()
        for a, b, _steps in self.ro._clicks:
            self.assertNotIn("\n", text[a:b])

    # ------------------------------------- brute görünümü (analiz-1, guidiger-3, analiz-11)
    def _res(self, ranked, other=None, **extra):
        res = {"profile": [], "ranked": ranked, "brute": [], "sweep": [], "input": "x",
               "depth": 4, "keys": [""], "truncated": False}
        if other is not None:
            res["other"] = other
        res.update(extra)
        return res

    def _candidate_lines(self):
        """Görünümdeki aday satırları, satır sonundaki "akış ›" belirteci ayıklanmış olarak."""
        from gui.rich_output import FLOW_MARK
        tail = "   " + FLOW_MARK
        return [ln[:-len(tail)] if ln.endswith(tail) else ln
                for ln in self.ro.toPlainText().split("\n") if ln.startswith("  [")]

    def test_other_readable_outputs_are_listed_and_filterable(self):
        res = self._res([(0.9, [("ROT13", "", "hello world text")])],
                        [(0.33, [("Hex", "", "x"), ("Base64", "", "btcseed 9f86d081")]),
                         (0.21, [("Base58", "", "PRIVATE KEY: 5Hue")])])
        self.ro.set_brute_results(res)
        text = self.ro.toPlainText()
        self.assertIn("DİĞER OKUNUR ÇIKTILAR", text)
        self.assertLess(text.index("hello world text"), text.index("DİĞER OKUNUR ÇIKTILAR"))
        self.assertIn("btcseed 9f86d081", text)
        self.assertIn("PRIVATE KEY: 5Hue", text)
        self.assertIn(res["other"][0][1], [s for _a, _b, s in self.ro._clicks],
                      "diğer çıktılar da tıklanınca akışı açabilmeli")

        self.ro.set_brute_results(res, "btc")
        text = self.ro.toPlainText()
        self.assertIn("btcseed 9f86d081", text, "filtre 'diğer okunur çıktılar'da da aramalı")
        self.assertNotIn("hello world text", text)
        self.assertNotIn("PRIVATE KEY", text)

        self.ro.set_brute_results(res, "HELLO")
        text = self.ro.toPlainText()
        self.assertIn("hello world text", text)
        self.assertNotIn("btcseed", text)

        self.ro.set_brute_results(res, "zzzq")
        self.assertIn("eşleşen sonuç yok", self.ro.toPlainText())

    def test_result_without_new_keys_still_renders(self):
        res = self._res([(0.9, [("ROT13", "", "hello world text")])])
        del res["truncated"]
        self.ro.set_brute_results(res)
        self.assertIn("hello world text", self.ro.toPlainText())
        self.assertNotIn("DİĞER OKUNUR", self.ro.toPlainText())
        self.ro.set_brute_results({"ranked": []})
        self.ro.set_brute_results({})

    def test_other_truncation_is_mentioned(self):
        res = self._res([], [(0.3, [("Base64", "", "abc def")])], other_truncated=True)
        self.ro.set_brute_results(res)
        head = next(ln for ln in self.ro.toPlainText().split("\n") if ln.startswith("DİĞER OKUNUR"))
        self.assertIn("üst sınır", head)

    def test_shown_candidate_count_is_capped_in_both_views(self):
        from gui.rich_output import _MAX_SHOWN
        n = _MAX_SHOWN + 1500
        ranked = [(0.9, [("ROT13", "", f"candidate number {i}")]) for i in range(n)]
        other = [(0.3, [("Base64", "", f"other number {i}")]) for i in range(n)]
        res = self._res(ranked, other)
        for filt in ("", "e"):
            with self.subTest(filt=filt):
                self.ro.set_brute_results(res, filt)
                self.assertEqual(len(self._candidate_lines()), 2 * _MAX_SHOWN)
                heads = [ln for ln in self.ro.toPlainText().split("\n")
                         if ln.startswith(("OLASI ÇÖZÜMLER", "DİĞER OKUNUR"))]
                self.assertEqual(len(heads), 2)
                for h in heads:
                    self.assertIn(str(n), h, "toplam sayı başlıkta yazmalı")
                    self.assertIn(f"ilk {_MAX_SHOWN}", h, "sınırlandığı başlıkta belirtilmeli")
        # dar filtre: sınırın altındaysa hepsi gösterilir
        self.ro.set_brute_results(res, "number 77")
        self.assertEqual(len(self._candidate_lines()), 2 * len([i for i in range(n) if "77" == str(i)[:2]]))

    def test_candidate_text_is_never_truncated(self):
        from gui.rich_output import _MAX_SHOWN_CHARS
        size = _MAX_SHOWN_CHARS // 4
        texts = [chr(65 + i) * size + f" end{i}" for i in range(10)]
        res = self._res([(0.9, [("ROT13", "", t)]) for t in texts])
        for filt in ("", "end"):
            with self.subTest(filt=filt):
                self.ro.set_brute_results(res, filt)
                lines = self._candidate_lines()
                self.assertTrue(1 <= len(lines) < len(texts), "çok uzun adaylarda SAYI sınırlanmalı")
                for ln, t in zip(lines, texts):
                    self.assertTrue(ln.endswith(t), "gösterilen adayın metni tam olmalı")
                self.assertNotIn("…", self.ro.toPlainText())
                head = next(ln for ln in self.ro.toPlainText().split("\n") if ln.startswith("OLASI ÇÖZÜMLER"))
                self.assertIn(f"ilk {len(lines)}", head)
        # tek bir dev aday bile olsa en az biri TAM gösterilir
        huge = "Q" * (_MAX_SHOWN_CHARS * 2) + " son"
        self.ro.set_brute_results(self._res([(0.9, [("ROT13", "", huge)])]))
        self.assertTrue(self._candidate_lines()[0].endswith(huge))

    # ------------------------------- sayfa bağlantıları (sınır yüzünden çizilmeyen adaylar)
    def _head(self, title="OLASI ÇÖZÜMLER"):
        return next(ln for ln in self.ro.toPlainText().split("\n") if ln.startswith(title))

    def _page_links(self, label, key=None):
        text = self.ro.toPlainText()
        return [(a, b, pg) for a, b, pg in self.ro._pages
                if label in text[a:b] and (key is None or pg[0] == key)]

    def test_candidates_beyond_the_char_budget_are_reachable_by_paging(self):
        from gui.rich_output import _MAX_SHOWN_CHARS
        size = _MAX_SHOWN_CHARS // 4
        texts = [(chr(65 + i) * 7 + " ") * (size // 8) + f"end{i}" for i in range(10)]
        res = self._res([(0.9, [("ROT13", "", t)]) for t in texts])
        self.ro.resize(900, 500)
        self.ro.show()
        self.got = []
        self.ro.flow_requested.connect(lambda steps, _inp: self.got.append(steps))
        for filt in ("", "end"):
            with self.subTest(filt=filt):
                self.ro.set_brute_results(res, filt)
                _env.pump(20)
                self.assertEqual(self._page_links("öncekiler"), [], "ilk sayfada 'öncekiler' olmaz")
                seen, pages = [], 0
                while True:
                    lines = self._candidate_lines()
                    self.assertTrue(lines)
                    for ln in lines:
                        t = texts[len(seen)]
                        self.assertTrue(ln.endswith(t), "her sayfada aday metni tam olmalı")
                        seen.append(t)
                    pages += 1
                    more = self._page_links("sonrakiler")
                    if not more:
                        break
                    self.assertEqual(len(more), 2, "bağlantı listenin hem başında hem sonunda durur")
                    self.assertIn(f"{len(texts) - len(seen)} ", self.ro.toPlainText()[more[1][0] - 40:more[1][0]],
                                  "listenin sonunda kalan aday sayısı yazmalı")
                    # baştaki bağlantıya FAREYLE tıkla
                    x0, x1, y = self._char_box(more[0][0] + 2)
                    self._click(QPoint((x0 + x1) // 2, y))
                    _env.pump(20)
                    self.assertIn(f"{len(seen) + 1}–", self._head(), "başlık gösterilen aralığı yazmalı")
                self.assertEqual(seen, texts, "sayfalarla TÜM adaylara ulaşılmalı")
                self.assertGreater(pages, 2)
                self.assertNotIn("…", self.ro.toPlainText())
                # geri: son sayfadan bir önceki sayfaya
                first_here = self._candidate_lines()[0]
                x0, x1, y = self._char_box(self._page_links("öncekiler")[0][0] + 2)
                self._click(QPoint((x0 + x1) // 2, y))
                _env.pump(20)
                lines = self._candidate_lines()
                self.assertNotEqual(lines[0], first_here)
                back = texts.index(next(t for t in texts if lines[0].endswith(t)))
                self.assertEqual(back + len(lines), texts.index(next(t for t in texts if first_here.endswith(t))),
                                 "'öncekiler' tam bir önceki sayfayı göstermeli")
        self._settle()
        self.assertEqual(self.got, [], "sayfa bağlantısı akış penceresi açmamalı")

    def test_paging_is_per_section_and_resets_on_new_filter(self):
        from gui.rich_output import _MAX_SHOWN
        n = 2 * _MAX_SHOWN + 500
        ranked = [(0.9, [("ROT13", "", f"candidate number {i}")]) for i in range(n)]
        other = [(0.3, [("Base64", "", f"other number {i}")]) for i in range(n)]
        res = self._res(ranked, other)
        self.ro.resize(900, 500)
        self.ro.show()
        self.ro.set_brute_results(res, "number")
        self.ro._show_page(*self._page_links("sonrakiler", "other")[0][2])
        _env.pump(20)
        lines = self._candidate_lines()
        self.assertEqual(len(lines), 2 * _MAX_SHOWN)
        self.assertTrue(lines[0].endswith("candidate number 0"), "diğer bölümün sayfası değişmemeli")
        self.assertTrue(lines[_MAX_SHOWN].endswith(f"other number {_MAX_SHOWN}"))
        self.assertIn(f"ilk {_MAX_SHOWN}", self._head())
        self.assertIn(f"{_MAX_SHOWN + 1}–{2 * _MAX_SHOWN} gösteriliyor", self._head("DİĞER OKUNUR"))
        # sayfası değişen bölümün başlığı görünümde olmalı (kullanıcı kaybolmasın)
        a = self.ro.toPlainText().index("DİĞER OKUNUR")
        cur = QTextCursor(self.ro.document())
        cur.setPosition(a)
        top = self.ro.cursorRect(cur).top()
        self.assertTrue(0 <= top < self.ro.viewport().height() // 2, f"başlık görünümün üstünde değil: {top}")
        # son sayfa: kalan 500 aday, 'sonrakiler' yok
        self.ro._show_page(*self._page_links("sonrakiler", "other")[0][2])
        self.assertEqual(len(self._candidate_lines()), _MAX_SHOWN + 500)
        self.assertEqual(self._page_links("sonrakiler", "other"), [])
        self.assertTrue(self._candidate_lines()[-1].endswith(f"other number {n - 1}"))
        # yeni filtre (ya da yeni sonuç) her bölümü baştan gösterir
        self.ro.set_brute_results(res, "number 1")
        self.assertTrue(self._candidate_lines()[0].endswith("candidate number 1"))
        self.assertEqual(self._page_links("öncekiler"), [])
        # bağlantılar düz metin / Magic görünümünde asılı kalmaz
        self.ro.setPlainText("duz")
        self.assertEqual(self.ro._pages, [])

    def test_short_lists_have_no_page_links(self):
        self.ro.set_brute_results(self._res([(0.9, [("ROT13", "", "hello world text")])],
                                            [(0.3, [("Base64", "", "abc def")])]))
        self.assertEqual(self.ro._pages, [])
        self.assertNotIn("sonrakiler", self.ro.toPlainText())

    # ------------------------------- sayfa bağlantısına hızlı art arda tık (KG-1)
    def _paged_brute(self, pages=9, per_page=4):
        """Küçük sayfalı (çabuk çizilen) brute görünümü: `pages` sayfa × `per_page` aday."""
        patcher = mock.patch("gui.rich_output._MAX_SHOWN", per_page)
        patcher.start()
        self.addCleanup(patcher.stop)
        res = self._res([(0.9, [("ROT13", "", f"candidate number {i}")]) for i in range(pages * per_page)])
        self.ro.resize(900, 500)
        self.ro.show()
        self.ro.set_brute_results(res)
        _env.pump(20)
        self.got = []
        self.ro.flow_requested.connect(lambda steps, _inp: self.got.append(steps))
        return res

    def _first_shown(self):
        """Gösterilen sayfadaki ilk adayın sıra numarası."""
        return int(self._candidate_lines()[0].rsplit(" ", 1)[1])

    def _link_point(self, label):
        """Listenin başındaki sayfa bağlantısının üstünde bir nokta."""
        x0, x1, y = self._char_box(self._page_links(label)[0][0] + 2)
        return QPoint((x0 + x1) // 2, y)

    def _rapid_clicks(self, pos, n):
        """Aynı noktaya n hızlı tık. Qt, çift tıklama süresi içindeki her ikinci basışı bileşene
        yalnız MouseButtonDblClick olarak yollar: bas, bırak, çift-tık, bırak, bas, bırak, …"""
        for i in range(n):
            kind = QEvent.MouseButtonPress if i % 2 == 0 else QEvent.MouseButtonDblClick
            self._mouse(kind, pos, Qt.LeftButton, Qt.LeftButton)
            self._mouse(QEvent.MouseButtonRelease, pos, Qt.LeftButton, Qt.NoButton)

    def test_rapid_clicks_on_a_page_link_each_turn_a_page(self):
        self._paged_brute(pages=9, per_page=4)
        self._click(self._link_point("sonrakiler"))         # 2. sayfa: bağlantı artık hep aynı yerde
        _env.pump(20)
        self.assertEqual(self._first_shown(), 4)
        pos = self._link_point("sonrakiler")
        self._rapid_clicks(pos, 5)
        _env.pump(20)
        self.assertEqual(self._first_shown(), 6 * 4, "art arda 5 hızlı tık 5 sayfa ilerletmeli")
        self.assertEqual(self._link_point("sonrakiler"), pos, "senaryo: bağlantı aynı noktada durmalı")
        self.assertFalse(self.ro.textCursor().hasSelection(), "bağlantı metni seçilmemeli")
        self.assertIn(f"{6 * 4 + 1}–{7 * 4} gösteriliyor", self._head())
        self._settle()
        self.assertEqual(self.got, [], "sayfa bağlantısı akış penceresi açmamalı")

    def test_rapid_clicks_with_qt_own_double_click_synthesis(self):
        # Olaylar PENCEREYE verilir: çift tıklama süresi içindeki ikinci basışı bileşene
        # MouseButtonDblClick olarak yollayan Qt'nin kendisidir (elle kurulmuş dizi değil).
        from PySide6.QtCore import QObject
        from PySide6.QtTest import QTest
        self._paged_brute(pages=9, per_page=4)
        self.ro._show_page(*self._page_links("sonrakiler")[0][2])        # 2. sayfa
        _env.pump(20)
        seen = []

        class Spy(QObject):
            def eventFilter(self, _obj, ev):
                if ev.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
                    seen.append(ev.type())
                return False

        spy = Spy()
        viewport = self.ro.viewport()
        viewport.installEventFilter(spy)
        self.addCleanup(viewport.removeEventFilter, spy)
        win = self.ro.windowHandle()
        pos = viewport.mapTo(self.ro, self._link_point("sonrakiler"))
        QTest.mouseDClick(win, Qt.LeftButton, Qt.NoModifier, pos)       # 1. ve 2. tık
        QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, pos)        # 3. tık
        QTest.mouseDClick(win, Qt.LeftButton, Qt.NoModifier, pos)       # 4. ve 5. tık
        _env.pump(20)
        press, dbl = QEvent.MouseButtonPress, QEvent.MouseButtonDblClick
        self.assertEqual(seen, [press, dbl, press, press, dbl],
                         "senaryo: Qt hızlı ikinci basışı yalnız çift tıklama olarak yollamalı")
        self.assertEqual(self._first_shown(), 6 * 4, "art arda 5 hızlı tık 5 sayfa ilerletmeli")
        self.assertFalse(self.ro.textCursor().hasSelection(), "bağlantı metni seçilmemeli")

    def test_rapid_clicks_on_the_back_link_stop_at_the_first_page(self):
        self._paged_brute(pages=9, per_page=4)
        for _ in range(4):
            self.ro._show_page(*self._page_links("sonrakiler")[0][2])
        _env.pump(20)
        self.assertEqual(self._first_shown(), 4 * 4)
        pos = self._link_point("öncekiler")
        self._rapid_clicks(pos, 3)
        _env.pump(20)
        self.assertEqual(self._first_shown(), 1 * 4, "her hızlı tık bir sayfa geri götürmeli")
        # ilk sayfaya varınca fazladan tıklar ileri-geri sektirmemeli: aynı noktaya "sonrakiler" gelmez
        for extra in range(1, 6):
            kind = QEvent.MouseButtonPress if extra % 2 == 0 else QEvent.MouseButtonDblClick
            self._mouse(kind, pos, Qt.LeftButton, Qt.LeftButton)
            self._mouse(QEvent.MouseButtonRelease, pos, Qt.LeftButton, Qt.NoButton)
            _env.pump(5)
            self.assertEqual(self._first_shown(), 0, f"ilk sayfada kalmalı (fazladan {extra}. tık)")
        self.assertEqual(self._page_links("öncekiler"), [])
        self.assertFalse(self.ro.textCursor().hasSelection(), "fazladan tıklar gezinme satırını seçmemeli")
        self.assertEqual(self.got, [], "bağlantının eski yerindeki tıklar akış da açmamalı")
        # ileri bağlantısı ilk sayfada da öbür sayfalardaki sütunda durur: oradan da hızlı tıklanabilir
        self._rapid_clicks(self._link_point("sonrakiler"), 3)
        _env.pump(20)
        self.assertEqual(self._first_shown(), 3 * 4)

    def test_rapid_clicks_past_the_last_page_do_nothing(self):
        self._paged_brute(pages=4, per_page=4)
        self.ro._show_page(*self._page_links("sonrakiler")[0][2])        # 2. sayfa
        _env.pump(20)
        pos = self._link_point("sonrakiler")
        self._rapid_clicks(pos, 6)                          # 2 tık son sayfaya götürür, 4'ü fazladan
        _env.pump(20)
        self.assertEqual(self._first_shown(), 3 * 4)
        self.assertEqual(self._page_links("sonrakiler"), [])
        self.assertEqual(len(self._candidate_lines()), 4)
        self.assertFalse(self.ro.textCursor().hasSelection(),
                         "fazladan tıklar kalan bağlantının ('öncekiler') metnini seçmemeli")
        self._settle()
        self.assertEqual(self.got, [])

    def test_double_click_beside_a_page_link_selects_nothing(self):
        self._paged_brute()
        self.ro._show_page(*self._page_links("sonrakiler")[0][2])        # 2. sayfa
        _env.pump(20)
        a, b, _pg = self._page_links("sonrakiler")[0]
        x0, _x1, y = self._char_box(a)
        x_end = self._char_box(b - 1)[1]
        spots = [("bağlantının hemen solu", QPoint(x0 - 3, y)),
                 ("satır sonundan sonraki boşluk", QPoint(x_end + 40, y)),
                 ("iki bağlantının arası", QPoint(x0 - 30, y))]
        for name, pt in spots:
            with self.subTest(spot=name):
                self.assertIsNone(self.ro._find(self.ro._pages, self.ro._index_at(pt)), "senaryo: bağlantı dışı")
                self._rapid_clicks(pt, 3)                   # tık, çift tık, (Qt için üçlü) tık
                self.assertFalse(self.ro.textCursor().hasSelection(), "gezinme satırında kelime/satır seçilmemeli")
                self.assertEqual(self._first_shown(), 4)
        # gezinme satırı DIŞINDA çift tıklama eskisi gibi kelime seçer
        x0, x1, y = self._char_box(self.ro.toPlainText().index("OLASI ÇÖZÜMLER") + 2)
        self._rapid_clicks(QPoint((x0 + x1) // 2, y), 2)
        self.assertEqual(self.ro.textCursor().selectedText(), "OLASI")

    def test_page_link_click_counts_even_when_qt_takes_it_as_a_triple_click(self):
        self._paged_brute()
        self.ro._show_page(*self._page_links("sonrakiler")[0][2])        # 2. sayfa
        _env.pump(20)
        cur = QTextCursor(self.ro.document())
        cur.setPosition(self._page_links("sonrakiler")[0][0] + 2)
        rect = self.ro.cursorRect(cur)
        x = rect.x() + 3
        above, on = QPoint(x, rect.top() - 2), QPoint(x, rect.top() + 3)    # başlık satırının altı / bağlantı
        self.assertIsNone(self.ro._find(self.ro._pages, self.ro._index_at(above)))
        self.assertIsNotNone(self.ro._find(self.ro._pages, self.ro._index_at(on)))
        QApplication.setDoubleClickInterval(5000)           # Qt'nin üçlü tık süresi: yavaş makinede de aynı yol
        # Bağlantının hemen üstündeki satırda çift tık (kelime seçer), ardından birkaç piksel aşağıda
        # bağlantıya tık: Qt bu basışı üçlü tık sayıp satır seçer; tık yine de sayfayı değiştirmeli
        self._mouse(QEvent.MouseButtonDblClick, above, Qt.LeftButton, Qt.LeftButton)
        self._mouse(QEvent.MouseButtonRelease, above, Qt.LeftButton, Qt.NoButton)
        self.assertTrue(self.ro.textCursor().hasSelection(), "senaryo: başlıkta çift tık kelime seçmeli")
        self.assertEqual(self._first_shown(), 4, "bağlantının dışındaki çift tık sayfa değiştirmemeli")
        self._mouse(QEvent.MouseButtonPress, on, Qt.LeftButton, Qt.LeftButton)
        self.assertIn("OLASI ÇÖZÜMLER", self.ro.textCursor().selectedText(),
                      "senaryo: Qt basışı üçlü tık sayıp satırı seçmeli")
        self._mouse(QEvent.MouseButtonRelease, on, Qt.LeftButton, Qt.NoButton)
        _env.pump(20)
        self.assertEqual(self._first_shown(), 8)
        self.assertFalse(self.ro.textCursor().hasSelection())

    def test_double_click_on_page_link_does_not_select_and_drag_does_not_turn_the_page(self):
        self._paged_brute()
        self.ro._show_page(*self._page_links("sonrakiler")[0][2])        # 2. sayfa
        _env.pump(20)
        pos = self._link_point("sonrakiler")
        # yalnız çift tıklama olayı (basışsız): kelime seçmez, bir tık sayılır
        self._mouse(QEvent.MouseButtonDblClick, pos, Qt.LeftButton, Qt.LeftButton)
        self.assertEqual(self._first_shown(), 8)
        self.assertFalse(self.ro.textCursor().hasSelection())
        self._mouse(QEvent.MouseButtonRelease, pos, Qt.LeftButton, Qt.NoButton)
        self.assertEqual(self._first_shown(), 8, "çift tıklamanın bırakışı ikinci kez sayfa değiştirmemeli")
        # sağ / orta tuşla çift tıklama sayfa değiştirmez
        for button in (Qt.RightButton, Qt.MiddleButton):
            self._mouse(QEvent.MouseButtonDblClick, pos, button, button)
            self._mouse(QEvent.MouseButtonRelease, pos, button, Qt.NoButton)
            self.assertEqual(self._first_shown(), 8)
        # bağlantıda basıp sürükleyerek metin seçmek sayfa değiştirmez
        far = QPoint(pos.x() + 60, pos.y() + 40)
        self._mouse(QEvent.MouseButtonPress, pos, Qt.LeftButton, Qt.LeftButton)
        self._mouse(QEvent.MouseMove, far, Qt.NoButton, Qt.LeftButton)
        self._mouse(QEvent.MouseButtonRelease, far, Qt.LeftButton, Qt.NoButton)
        self.assertEqual(self._first_shown(), 8)
        self.assertTrue(self.ro.textCursor().hasSelection())
        # aday üstünde çift tıklama eskisi gibi kelime seçer (akış açmaz)
        a = next(a for a, _b, tip in self.ro._tips if tip.startswith("Algoritma"))
        x0, x1, y = self._char_box(a + 2)
        pt = QPoint((x0 + x1) // 2, y)
        self._rapid_clicks(pt, 2)
        self.assertEqual(self.ro.textCursor().selectedText(), "candidate")
        self.assertEqual(self._first_shown(), 8)
        self._settle()
        self.assertEqual(self.got, [])

    def test_shift_click_on_a_page_link_extends_the_selection_instead(self):
        self._paged_brute()
        self.ro._show_page(*self._page_links("sonrakiler")[0][2])        # 2. sayfa
        _env.pump(20)
        pos = self._link_point("sonrakiler")
        x0, x1, y = self._char_box(self.ro.toPlainText().index("OLASI ÇÖZÜMLER") + 2)
        self._click(QPoint((x0 + x1) // 2, y))              # imleci başlık satırına koy (tıklanabilir değil)
        self.assertEqual(self._first_shown(), 4)
        for kind, buttons in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
            self._mouse(kind, pos, Qt.LeftButton, buttons, Qt.ShiftModifier)
        self.assertEqual(self._first_shown(), 4, "Shift+tık seçimi uzatır; sayfa değiştirmemeli")
        self.assertIn("ÇÖZÜMLER", self.ro.textCursor().selectedText())
        self._mouse(QEvent.MouseButtonDblClick, pos, Qt.LeftButton, Qt.LeftButton, Qt.ShiftModifier)
        self._mouse(QEvent.MouseButtonRelease, pos, Qt.LeftButton, Qt.NoButton, Qt.ShiftModifier)
        self.assertEqual(self._first_shown(), 4)
        # Shift'siz tık yine sayfayı değiştirir
        _env.pump(QApplication.doubleClickInterval() + 100)
        self._click(pos)
        self.assertEqual(self._first_shown(), 8)

    # ------------------------------- tık beklemez: çıktı değişince eski aday için akış açılmaz (KG-2)
    def test_click_is_not_deferred_past_an_output_change(self):
        st = {"input": "x", "profile": ["profil"],
              "ranked": [(0.9, [("ROT13", {}, "hello world this is a test")])]}
        brute = self._res([(0.9, [("ROT13", "", "hello world text")])])
        self._show_magic()
        changes = [("setPlainText", lambda: self.ro.setPlainText("başka bir aracın düz çıktısı")),
                   ("clear", self.ro.clear),
                   ("set_magic", lambda: self.ro.set_magic(st)),
                   ("set_brute_results", lambda: self.ro.set_brute_results(brute))]
        for name, change in changes:
            with self.subTest(change=name):
                self.ro.set_magic(st)
                _env.pump(20)
                del self.got[:]
                self._click(self._click_target("["))
                self.assertEqual(len(self.got), 1, "akış tıkın bırakışında hemen açılır")
                change()
                self._settle()
                self.assertEqual(len(self.got), 1, "çıktı değiştikten sonra gecikmiş bir akış açılmamalı")

    def test_click_is_not_deferred_past_a_page_change(self):
        self._paged_brute()
        self._click(self._click_target("["))
        self.assertEqual(len(self.got), 1)
        self.ro._show_page(*self._page_links("sonrakiler")[0][2])
        self._settle()
        self.assertEqual(len(self.got), 1)

    # ------------------------------- "Sonuçları kopyala" için tam düz metin (KG-3)
    def _plain_candidates(self, text):
        return [ln for ln in text.split("\n") if ln.startswith("  [")]

    def _big_result(self):
        """750 aday (26 + 724): ekranda sayfalanır. Biri çok adımlı, satır sonlu ve 20 000 karakterlik."""
        long = "L" * 20000 + " abc son"
        ranked = [(0.9 - i / 1000, [("ROT13", "", f"ranked text {i}" + (" abc" if i % 5 == 0 else ""))])
                  for i in range(25)]
        ranked.append((0.5, [("Hex", "", "ara\nsonuc"), ("Base64", "", long)]))
        other = [(0.3, [("Base64", "", "X" * 2000 + f" other {i}" + (" ABC" if i % 7 == 0 else ""))])
                 for i in range(724)]
        res = self._res(ranked, other, profile=["Uzunluk: 5 karakter", "Taranan düğüm: 9"],
                        sweep=[("Hex", "abc"), ("Base32", None)], keys=["", "K"])
        return res, long

    def test_brute_plain_text_has_every_candidate_in_full(self):
        res, long = self._big_result()
        self.ro.set_brute_results(res)
        shown = len(self._candidate_lines())
        self.assertLess(shown, 750, "senaryo: ekranda yalnız bir sayfa çizilmeli")
        self.assertIn("sonrakiler ▸", self.ro.toPlainText())
        text = self.ro.brute_plain_text()
        lines = self._plain_candidates(text)
        self.assertEqual(len(lines), 750, "kopya TÜM adayları içermeli")
        want = [st[-1][2] for _sc, st in res["ranked"] + res["other"]]
        for ln, t in zip(lines, want):
            self.assertTrue(ln.endswith(t), "aday sırası ve metni ekrandakiyle aynı, kırpılmadan")
        self.assertIn("\n  [ 50.0%] Hex → Base64:  ara⏎sonuc  →  " + long + "\n", text,
                      "satır biçimi ekrandakiyle aynı (zincir adıyla, \"akış ›\" belirteci olmadan)")
        self.assertEqual(lines[0], "  [ 90.0%] ROT13:  ranked text 0 abc")
        for junk in ("sonrakiler", "öncekiler", " daha", "gösteriliyor", "…"):
            self.assertNotIn(junk, text)
        self.assertTrue(text.startswith("TAM BRUTE-FORCE SONUÇLARI\n  Anahtar havuzu: 2  ·  safha: 4\n"))
        self.assertIn("\n  Uzunluk: 5 karakter\n  Taranan düğüm: 9\n", text)
        self.assertIn("\nOLASI ÇÖZÜMLER (26 aday · puana ya da «akış ›» işaretine tıkla → tüm akış)\n", text)
        self.assertIn("\nDİĞER OKUNUR ÇIKTILAR (724 aday · puana ya da «akış ›» işaretine tıkla → tüm akış)\n", text)
        self.assertIn("\n  • Hex: abc\n", text)
        self.assertIn("\n  • Base32  (bu girdiye uygulanamadı)\n", text)
        self.assertLess(text.index("OLASI ÇÖZÜMLER"), text.index("DİĞER OKUNUR"))
        self.assertLess(text.index("DİĞER OKUNUR"), text.index("İLK TUR"))

    def test_brute_plain_text_applies_the_active_filter(self):
        res, long = self._big_result()
        self.ro.set_brute_results(res, "abc")
        text = self.ro.brute_plain_text()
        lines = self._plain_candidates(text)
        n_ranked = len([i for i in range(25) if i % 5 == 0]) + 1
        n_other = len([i for i in range(724) if i % 7 == 0])
        self.assertEqual(len(lines), n_ranked + n_other, "yalnız filtreyle eşleşen adaylar")
        self.assertTrue(all("abc" in ln.lower() for ln in lines))
        self.assertIn(long, text)
        hint = "puana ya da «akış ›» işaretine tıkla → tüm akış"
        self.assertIn(f"\nOLASI ÇÖZÜMLER — filtre: 'abc'  ({n_ranked} eşleşme · {hint})\n", text)
        self.assertIn(f"\nDİĞER OKUNUR ÇIKTILAR — filtre: 'abc'  ({n_other} eşleşme · {hint})\n", text)
        self.assertNotIn("İLK TUR", text, "filtre varken ilk tur dökümü ekranda da yok")
        for junk in ("sonrakiler", " daha", "gösteriliyor"):
            self.assertNotIn(junk, text)
        self.ro.set_brute_results(res, "zzzq")
        self.assertEqual(self._plain_candidates(self.ro.brute_plain_text()), [])
        self.assertIn("eşleşen sonuç yok", self.ro.brute_plain_text())

    def test_brute_plain_text_equals_the_view_when_nothing_is_paged(self):
        res = self._res([(0.9, [("ROT13", "", "hello world text")]),
                         (0.61, [("Hex", "", "x\ny"), ("Base64", "", "second text")])],
                        [(0.33, [("Base58", "", "PRIVATE KEY: 5Hue")])],
                        profile=["Uzunluk: 3 karakter"], sweep=[("Hex", "ab\ncd"), ("Base32", None)],
                        other_truncated=True)
        for filt in ("", "text", "zzzq"):
            with self.subTest(filt=filt):
                self.ro.set_brute_results(res, filt)
                self.assertEqual(self.ro._pages, [], "senaryo: sayfalama yok")
                # tek fark: ekrandaki satır sonu "akış ›" belirteci kopyada yer almaz
                self.assertEqual(self.ro.brute_plain_text(), self.ro.toPlainText().replace("   akış ›\n", "\n"),
                                 "ekran ve kopya aynı kaynaktan üretilmeli")
        for empty in ({}, {"ranked": []}):
            self.ro.set_brute_results(empty)
            self.assertEqual(self.ro.brute_plain_text(), self.ro.toPlainText())

    def test_brute_plain_text_does_not_depend_on_or_disturb_the_view(self):
        res, _long = self._big_result()
        self.ro.resize(900, 500)
        self.ro.show()
        self.ro.set_brute_results(res)
        _env.pump(20)
        full = self.ro.brute_plain_text()
        self.ro._show_page(*self._page_links("sonrakiler", "other")[0][2])
        _env.pump(20)
        fired = []
        self.ro.textChanged.connect(lambda: fired.append(1))
        before = (self.ro.toPlainText(), list(self.ro._tips), list(self.ro._clicks), list(self.ro._pages),
                  self.ro.verticalScrollBar().value(), self.ro.textCursor().position())
        self.assertEqual(self.ro.brute_plain_text(), full, "gösterilen sayfa kopyayı değiştirmemeli")
        after = (self.ro.toPlainText(), list(self.ro._tips), list(self.ro._clicks), list(self.ro._pages),
                 self.ro.verticalScrollBar().value(), self.ro.textCursor().position())
        self.assertEqual(before, after, "kopya üretmek görünüme dokunmamalı")
        self.assertEqual(fired, [])
        # kopyadan sonra sayfa bağlantıları çalışmaya devam eder
        self.ro._show_page(*self._page_links("öncekiler", "other")[0][2])
        self.assertEqual(self._page_links("öncekiler", "other"), [])

    def test_brute_plain_text_without_brute_results_is_the_shown_text(self):
        self.assertEqual(self.ro.brute_plain_text(), "")
        self.ro.setPlainText("düz çıktı")
        self.assertEqual(self.ro.brute_plain_text(), "düz çıktı")
        res, _long = self._big_result()
        # brute sonucu gösterildikten SONRA başka bir şey gösterilirse eski sonuç kopyalanmaz
        views = [("setPlainText", lambda: self.ro.setPlainText("yeni düz çıktı")),
                 ("clear", self.ro.clear),
                 ("set_magic", lambda: self.ro.set_magic({"input": "x", "profile": ["p"],
                                                          "ranked": [(0.9, [("ROT13", {}, "hello")])]}))]
        for name, show in views:
            with self.subTest(view=name):
                self.ro.set_brute_results(res)
                self.assertEqual(len(self._plain_candidates(self.ro.brute_plain_text())), 750)
                show()
                self.assertEqual(self.ro.brute_plain_text(), self.ro.toPlainText())
                self.assertNotIn("TAM BRUTE-FORCE", self.ro.brute_plain_text())

    # ------------------------------- "diğer okunur çıktılar" yüzdesi olasılık değildir (KG-4)
    _ORDER_NOTE = "(sıra: okunurluğu yüksek ve az adımlı olan önce; yüzde bir olasılık değildir)"

    def _section(self, text, title, nxt=None):
        """Metnin `title` başlığından (varsa) `nxt` başlığına kadarki bölümü."""
        a = text.index(title)
        b = text.index(nxt, a) if nxt else len(text)
        return text[a:b]

    def test_other_section_says_its_percentage_is_not_a_probability(self):
        res, _long = self._big_result()
        for filt in ("", "abc"):
            with self.subTest(filt=filt):
                self.ro.set_brute_results(res, filt)
                for name, text in (("görünüm", self.ro.toPlainText()), ("kopya", self.ro.brute_plain_text())):
                    other = self._section(text, "DİĞER OKUNUR", "İLK TUR" if not filt else None)
                    lines = other.split("\n")
                    self.assertIn("  " + self._ORDER_NOTE, lines[1:4],
                                  f"{name}: not bölüm başlığının altında olmalı")
                    self.assertLess(other.index(self._ORDER_NOTE), other.index("  ["),
                                    f"{name}: not adaylardan önce gelmeli")
                    self.assertEqual(text.count(self._ORDER_NOTE), 1, name)
                    self.assertNotIn(self._ORDER_NOTE, self._section(text, "OLASI ÇÖZÜMLER", "DİĞER OKUNUR"),
                                     f"{name}: 'olası çözümler' yüzdesi gerçek skor; not orada olmamalı")
        # aday satır biçimi değişmez
        self.ro.set_brute_results(res)
        self.assertTrue(self._plain_candidates(self.ro.brute_plain_text())[-1].endswith(" other 723"))
        self.assertTrue(self._plain_candidates(self.ro.brute_plain_text())[-1].startswith("  [ 30.0%] Base64:  X"))
        # 'diğer' listesi yoksa not da yok
        self.ro.set_brute_results(self._res([(0.9, [("ROT13", "", "hello world text")])]))
        self.assertNotIn("yüzde bir olasılık", self.ro.toPlainText())
        self.assertNotIn("yüzde bir olasılık", self.ro.brute_plain_text())


class SpiralViewTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()

    def test_encode_view_matches_spiral_op(self):
        from gui.spiral_view import SpiralView, _CW, _CCW
        text = "ABCDEFGHIJKLMNOP"
        op = SpiralOp()
        cw = op.run(text, {"direction": "Encode", "spin": _CW, "cols": 0, "pad": ""})
        ccw = op.run(text, {"direction": "Encode", "spin": _CCW, "cols": 0, "pad": ""})
        sv = SpiralView(text, {"direction": "Encode", "spin": _CW, "cols": 0, "pad": ""})
        self.assertEqual((sv.table.rowCount(), sv.table.columnCount()), (4, 4))
        self.assertEqual(sv.rm.toPlainText(), text)
        self.assertEqual(sv.sp.toPlainText(), cw)
        sv.spin_pick.setCurrentText(_CCW)
        self.assertEqual(sv.sp.toPlainText(), ccw, "yön değişimi görünüme yansımalı")

    def test_decode_view_matches_spiral_op(self):
        from gui.spiral_view import SpiralView, _CW, _CCW
        op = SpiralOp()
        cases = [("123698745", 3, ""), ("ABCDEFGHI", 3, ""), ("ABCDEFGHIJKLMN", 4, ""),
                 ("HELLOWORLD", 0, ""), ("ABCDEFGHIJ", 4, "x"), ("A", 0, "")]
        for text, cols, pad in cases:
            for spin in (_CW, _CCW):
                with self.subTest(text=text, cols=cols, pad=pad, spin=spin):
                    vals = {"direction": "Decode", "spin": spin, "cols": cols, "pad": pad}
                    expected = op.run(text, vals)
                    sv = SpiralView(text, vals)
                    self.assertEqual(sv.rm.toPlainText(), expected,
                                     "'DECODE çıktısı' kutusu aracın çıktısıyla aynı olmalı")
                    self.assertEqual(sv.sp.toPlainText(), sv._full,
                                     "'DECODE girdisi' kutusu girdinin kendisi olmalı")
                    self.assertTrue(sv._full.startswith(text))
                    grid = ""
                    for r in range(sv.table.rowCount()):
                        for c in range(sv.table.columnCount()):
                            grid += sv.table.item(r, c).text()
                    self.assertEqual(grid, expected, "ızgara çözülmüş yerleşimi göstermeli")

    def test_decode_view_follows_spin_change(self):
        from gui.spiral_view import SpiralView, _CW, _CCW
        op = SpiralOp()
        text = "ABCDEFGHIJKLMNOP"
        sv = SpiralView(text, {"direction": "Decode", "spin": _CW, "cols": 0, "pad": ""})
        self.assertEqual(sv.rm.toPlainText(), op.run(text, {"direction": "Decode", "spin": _CW, "cols": 0, "pad": ""}))
        sv.spin_pick.setCurrentText(_CCW)
        self.assertEqual(sv.rm.toPlainText(), op.run(text, {"direction": "Decode", "spin": _CCW, "cols": 0, "pad": ""}))
        self.assertEqual(sv.sp.toPlainText(), text)

    def test_initial_direction_follows_tool(self):
        from gui.spiral_view import SpiralView, _CCW
        sv = SpiralView("ABCDEFGHIJKLMNOP", {"direction": "Encode", "spin": _CCW, "cols": 0, "pad": ""})
        self.assertEqual(sv.spin_pick.currentText(), _CCW)

    def test_irregular_length_does_not_crash(self):
        from gui.spiral_view import SpiralView
        sv = SpiralView("HELLOWORLD", {"direction": "Encode", "cols": 0, "pad": ""})
        self.assertEqual(sv.table.rowCount() * sv.table.columnCount() >= 10, True)


class FlowDialogTest(unittest.TestCase):
    def test_builds_with_and_without_steps(self):
        _env.qapp()
        from gui.flow import FlowDialog
        FlowDialog([("Base64", "decode", "abc"), ("ROT13", "—", "nop")], "YWJj")
        FlowDialog([], "")


if __name__ == "__main__":
    unittest.main()
