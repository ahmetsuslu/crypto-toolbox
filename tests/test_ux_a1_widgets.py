"""UX planı Aşama 1 — pencereler, zengin çıktı, pano ve tema bağlama (kabul ölçütleri K1–K7).

K1  Tam Brute-Force: filtrede Enter aramayı yeniden başlatmaz; Esc önce filtreyi temizler,
    tarama sürüyor ya da sonuç varsa sorar; X / "Kapat" sormadan kapatır.
K2  Zengin çıktıda altı çizili parça yalnız sayfa bağlantılarıdır.
K3  Akış yalnız puana ya da "akış ›" belirtecine düz sol tıkın BIRAKILIŞINDA, beklemeden açılır.
K4  Aday satırı zincir adını ve tüm adım sonuçlarını tam metin olarak taşır.
K5  Renkler gui.theme rollerinden; tema değişince zengin görünüm ve etiketler yeniden boyanır.
K6  "Panoyu boşalt…" önce yedekler, sonra siler; "Hayır" hiçbir şeyi değiştirmez.
K7  Diyalog düğmeleri Enter'ı kendiliğinden yakalamaz (autoDefault kapalı).
"""
from tests import _env

import json
import re
import unittest
from unittest import mock

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QScrollArea

from gui import theme

HINT = "puana ya da «akış ›» işaretine tıkla → tüm akış"


def _brute_res(ranked, other=None, **extra):
    res = {"profile": [], "ranked": ranked, "sweep": [], "input": "x", "depth": 4, "keys": [""]}
    if other is not None:
        res["other"] = other
    res.update(extra)
    return res


def _underlined(doc):
    """Belgedeki altı çizili parçaların metinleri (tüm bloklar, tüm parçalar taranır)."""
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


class _RichBase(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        from gui.rich_output import RichOutput
        self.ro = RichOutput()
        self.addCleanup(self.ro.deleteLater)
        self.got = []
        self.ro.flow_requested.connect(lambda steps, _inp: self.got.append(steps))

    def _show(self, w=900, h=400):
        self.ro.resize(w, h)
        _env.show_hidden(self.ro, 30)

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

    def _mouse(self, kind, pos, button=Qt.LeftButton, buttons=Qt.LeftButton, mods=Qt.NoModifier):
        vp = self.ro.viewport()
        QApplication.sendEvent(vp, QMouseEvent(kind, QPointF(pos), QPointF(vp.mapToGlobal(pos)),
                                               button, buttons, mods))

    def _click(self, pos, button=Qt.LeftButton):
        self._mouse(QEvent.MouseButtonPress, pos, button, button)
        self._mouse(QEvent.MouseButtonRelease, pos, button, Qt.NoButton)

    def _fmt_at(self, idx):
        cur = QTextCursor(self.ro.document())
        cur.setPosition(idx + 1)          # konumun SOLUNDAKİ karakterin biçimi
        return cur.charFormat()

    def _color_at(self, idx):
        return self._fmt_at(idx).foreground().color().name()


# ------------------------------------------------------------------ K2 / K3 / K4
class RichCandidateLineTest(_RichBase):
    STEPS = [("Base64", "decode", "ara sonuc\nikinci"), ("ROT13", "—", "hello world final")]

    def _magic(self, ranked=None, **extra):
        st = {"input": "aGVsbG8=", "profile": ["profil satırı"], "note": "bir not",
              "ranked": ranked if ranked is not None else [(0.85, self.STEPS), (0.4, [("Hex", "", "abc")])],
              "sweep": [("Base32", None), ("Hex", "çıktı")]}
        st.update(extra)
        self.ro.set_magic(st)
        return st

    def test_line_has_chain_name_full_results_and_flow_mark(self):     # K4
        self._magic()
        lines = [ln for ln in self.ro.toPlainText().split("\n") if ln.startswith("  [")]
        self.assertEqual(lines[0], "  [ 85.0%] Base64 → ROT13:  ara sonuc⏎ikinci  →  hello world final   akış ›")
        self.assertEqual(lines[1], "  [ 40.0%] Hex:  abc   akış ›")
        self.assertIn(f"(2 aday · {HINT})", self.ro.toPlainText())

    def test_key_label_comes_before_the_chain_name(self):            # K4 (anahtarlı aday biçimi)
        self.ro._begin()
        self.ro._render_candidate(0.85, self.STEPS, key="LEMON")
        self.ro._finish()
        self.assertEqual(self.ro.toPlainText(),
                         "  [ 85.0%] [anahtar: LEMON] Base64 → ROT13:  ara sonuc⏎ikinci  →  hello world final"
                         "   akış ›\n")

    def test_twenty_thousand_char_result_is_written_in_full(self):    # K4
        long = "Q" * 20000 + " son"
        steps = [("Hex", "", "x" * 3000), ("Base64", "", long)]
        self._magic(ranked=[(0.9, steps)])
        line = next(ln for ln in self.ro.toPlainText().split("\n") if ln.startswith("  ["))
        self.assertIn("Hex → Base64:  ", line)
        self.assertIn("x" * 3000 + "  →  " + long + "   akış ›", line)
        self.assertNotIn("…", self.ro.toPlainText())
        # brute görünümünde de (ekran + kopya)
        self.ro.set_brute_results(_brute_res([(0.9, steps)]))
        for text in (self.ro.toPlainText(), self.ro.brute_plain_text()):
            self.assertIn("  [ 90.0%] Hex → Base64:  " + "x" * 3000 + "  →  " + long, text)
            self.assertNotIn("…", text)

    def test_only_score_and_flow_mark_are_clickable(self):           # K3 / W4.c
        self._magic()
        text = self.ro.toPlainText()
        clicked = [text[a:b] for a, b, _s in self.ro._clicks]
        self.assertEqual(clicked, ["[ 85.0%]", "akış ›", "[ 40.0%]", "akış ›"])
        tips = {text[a:b]: tip for a, b, tip in self.ro._tips}
        self.assertEqual(tips["[ 85.0%]"], "Tüm akışı göster")
        self.assertEqual(tips["hello world final"], "Algoritma: ROT13")
        self.assertEqual(tips["ara sonuc⏎ikinci"], "Algoritma: Base64")
        self.assertFalse(any("tıkla" in tip for _a, _b, tip in self.ro._tips))
        self.assertEqual(sum(1 for *_r, tip in self.ro._tips if tip == "Tüm akışı göster"), 4)

    def test_plain_copy_has_no_flow_mark_but_same_line_otherwise(self):   # W4.f
        res = _brute_res([(0.85, self.STEPS)], [(0.3, [("Base58", "", "okunur")])], sweep=[("Hex", "ab")])
        self.ro.set_brute_results(res)
        plain = self.ro.brute_plain_text()
        self.assertNotIn("akış ›\n", plain)
        self.assertIn("\n  [ 85.0%] Base64 → ROT13:  ara sonuc⏎ikinci  →  hello world final\n", plain)
        self.assertEqual(plain, self.ro.toPlainText().replace("   akış ›\n", "\n"))
        self.assertIn(f"OLASI ÇÖZÜMLER (1 aday · {HINT})", plain)
        self.assertIn(f"DİĞER OKUNUR ÇIKTILAR (1 aday · {HINT})", plain)

    def test_magic_document_has_no_underline(self):                  # K2
        self._magic()
        self.assertEqual(_underlined(self.ro.document()), [])

    def test_brute_document_underlines_only_page_links(self):        # K2
        with mock.patch("gui.rich_output._MAX_SHOWN", 3):
            res = _brute_res([(0.9, [("ROT13", "", f"candidate {i}")]) for i in range(10)],
                             [(0.3, [("Hex", "", f"other {i}")]) for i in range(2)],
                             sweep=[("Base32", None), ("Hex", "abc")])
            self.ro.set_brute_results(res)
            self.assertEqual(_underlined(self.ro.document()), ["sonrakiler ▸", "sonrakiler ▸"])
            self.ro._show_page(*next(pg for _a, _b, pg in self.ro._pages))
            got = _underlined(self.ro.document())
            self.assertTrue(got)
            self.assertEqual(set(got), {"◂ öncekiler", "sonrakiler ▸"})

    def test_header_hint_looks_the_same_in_magic_and_brute(self):     # W4.e (ipucu ağırlığı)
        """Başlık kalın; parantez içi sayı + tıklama ipucu iki görünümde de soluk ve normal ağırlıkta."""
        def parts(text, title):
            i = text.index(title)
            j = text.index("(", i)
            return self._fmt_at(i), self._fmt_at(text.index(HINT, j))

        self._magic()
        m_title, m_hint = parts(self.ro.toPlainText(), "OLASI ÇÖZÜMLER")
        self.ro.set_brute_results(_brute_res([(0.9, [("ROT13", "", "candidate")])],
                                             [(0.3, [("Hex", "", "other")])]))
        text = self.ro.toPlainText()
        for title in ("OLASI ÇÖZÜMLER", "DİĞER OKUNUR ÇIKTILAR"):
            b_title, b_hint = parts(text, title)
            with self.subTest(title=title):
                self.assertTrue(b_title.font().bold())
                self.assertFalse(b_hint.font().bold(), "brute ipucu kalın olmamalı")
                self.assertEqual(b_hint.font().bold(), m_hint.font().bold())
                self.assertEqual(b_hint.foreground().color().name(), m_hint.foreground().color().name())
        self.assertTrue(m_title.font().bold())
        # filtreli başlıkta da aynı: "— filtre: '…'" kalın, parantez içi normal
        self.ro.set_brute_results(self.ro._brute[0], "cand")
        b_title, b_hint = parts(self.ro.toPlainText(), "OLASI ÇÖZÜMLER — filtre: 'cand'")
        self.assertTrue(b_title.font().bold())
        self.assertFalse(b_hint.font().bold())

    def test_roles_of_line_parts(self):                              # K5 (renk rolleri)
        self._magic()
        text = self.ro.toPlainText()
        light = not theme.is_dark()
        role = lambda r: theme.css(r, not light)
        self.assertEqual(self._color_at(text.index("[ 85.0%]")), role("ok"))
        self.assertEqual(self._color_at(text.index("[ 40.0%]")), role("muted"))
        self.assertEqual(self._color_at(text.index("Base64 → ROT13")), role("muted"))
        self.assertEqual(self._color_at(text.index("ara sonuc")), role("link"))
        self.assertEqual(self._color_at(text.index("hello world final")), role("ok"))
        self.assertEqual(self._color_at(text.index("   akış ›") + 3), role("link"))
        self.assertEqual(self._color_at(text.index("Not: bir not")), role("note"))
        self.assertEqual(self._color_at(text.index("Base32")), role("muted"))
        self.assertEqual(self._color_at(text.index("Hex: çıktı")), role("link"))


class RichClickTest(_RichBase):
    def setUp(self):
        super().setUp()
        self._show()
        self.ro.set_magic({"input": "x", "profile": ["p"],
                           "ranked": [(0.9, [("ROT13", {}, "hello world this is a test")])]})
        _env.pump(20)
        text = self.ro.toPlainText()
        self.score = text.index("[ 90.0%]") + 2
        self.mark = text.index("   akış ›") + 4      # satır sonundaki belirteç (başlıktaki ipucu değil)
        self.result = text.index("hello world") + 2

    def test_press_alone_does_not_emit(self):                        # K3
        self._mouse(QEvent.MouseButtonPress, self._point(self.score))
        _env.pump(QApplication.doubleClickInterval() + 100)
        self.assertEqual(self.got, [])

    def test_click_on_score_and_mark_emits_at_once_exactly_once(self):   # K3
        self.assertFalse(hasattr(self.ro, "_flow_timer"))
        self.assertFalse(hasattr(self.ro, "_pending_flow"))
        for idx in (self.score, self.mark):
            del self.got[:]
            self._mouse(QEvent.MouseButtonPress, self._point(idx))
            self.assertEqual(self.got, [])
            self._mouse(QEvent.MouseButtonRelease, self._point(idx), Qt.LeftButton, Qt.NoButton)
            self.assertEqual(len(self.got), 1, "bırakışta, zamanlayıcı beklemeden")
            self.assertEqual(self.got[0][-1][2], "hello world this is a test")
            _env.pump(QApplication.doubleClickInterval() + 100)
            self.assertEqual(len(self.got), 1)

    def test_click_on_result_text_does_not_emit(self):               # K3
        self._click(self._point(self.result))
        _env.pump(QApplication.doubleClickInterval() + 100)
        self.assertEqual(self.got, [])

    def test_double_click_on_result_selects_a_word(self):            # K3
        pt = self._point(self.result)
        self._mouse(QEvent.MouseButtonPress, pt)
        self._mouse(QEvent.MouseButtonRelease, pt, Qt.LeftButton, Qt.NoButton)
        self._mouse(QEvent.MouseButtonDblClick, pt)
        self._mouse(QEvent.MouseButtonRelease, pt, Qt.LeftButton, Qt.NoButton)
        self.assertEqual(self.ro.textCursor().selectedText(), "hello")
        self.assertEqual(self.got, [])

    def test_right_middle_shift_and_drag_do_not_emit(self):          # K3
        pt = self._point(self.score)
        for button in (Qt.RightButton, Qt.MiddleButton):
            self._click(pt, button)
        for kind, buttons in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
            self._mouse(kind, pt, Qt.LeftButton, buttons, Qt.ShiftModifier)
        self._mouse(QEvent.MouseButtonPress, pt)
        self._mouse(QEvent.MouseMove, self._point(self.result + 6), Qt.NoButton, Qt.LeftButton)
        self._mouse(QEvent.MouseButtonRelease, self._point(self.result + 6), Qt.LeftButton, Qt.NoButton)
        self.assertEqual(self.got, [])
        # satır sonundan sonraki boşluk
        _x0, _x1, y = self._char_box(self.mark)
        self._click(QPoint(self.ro.viewport().width() - 6, y))
        self.assertEqual(self.got, [])


# ------------------------------------------------------------------ K5: tema
class ThemeRepaintTest(_RichBase):
    def _dark(self, on):
        p = mock.patch("gui.theme.is_dark", return_value=on)
        p.start()
        self.addCleanup(p.stop)
        theme.notifier().changed.emit()

    def test_magic_view_is_redrawn_with_the_active_theme(self):
        self.ro.set_magic({"input": "x", "profile": ["p"], "note": "n",
                           "ranked": [(0.9, [("Hex", "", "ab"), ("ROT13", {}, "final")])]})
        before = self.ro.toPlainText()
        tips, clicks = list(self.ro._tips), len(self.ro._clicks)
        text = before
        for dark in (True, False, True):
            with self.subTest(dark=dark):
                self._dark(dark)
                self.assertEqual(self.ro.toPlainText(), before, "metin aynı kalmalı")
                self.assertEqual(self.ro._tips, tips)
                self.assertEqual(len(self.ro._clicks), clicks)
                self.assertEqual(self._color_at(text.index("final")), theme.css("ok", dark))
                self.assertEqual(self._color_at(text.index("ab  →")), theme.css("link", dark))
                self.assertEqual(self._color_at(text.index("   akış ›") + 3), theme.css("link", dark))
                self.assertEqual(self._color_at(text.index("[ 90.0%]")), theme.css("ok", dark))

    def test_brute_view_keeps_its_page_and_filter(self):
        with mock.patch("gui.rich_output._MAX_SHOWN", 3):
            res = _brute_res([(0.9, [("ROT13", "", f"candidate {i}")]) for i in range(10)])
            self.ro.set_brute_results(res, "cand")
            self.ro._show_page(*next(pg for _a, _b, pg in self.ro._pages))
            before = self.ro.toPlainText()
            self.assertIn("4–6 gösteriliyor", before)
            self._dark(True)
            self.assertEqual(self.ro.toPlainText(), before, "gösterilen sayfa ve filtre korunmalı")
            link = before.index("sonrakiler ▸")
            self.assertEqual(self._color_at(link), theme.css("link", True))
            self.assertTrue(self._fmt_at(link).fontUnderline())

    def test_plain_text_view_is_not_touched(self):
        self.ro.set_magic({"input": "x", "profile": ["p"], "ranked": [(0.9, [("ROT13", {}, "final")])]})
        self.ro.setPlainText("düz çıktı")
        fired = []
        self.ro.textChanged.connect(lambda: fired.append(1))
        self._dark(True)
        self.assertEqual(self.ro.toPlainText(), "düz çıktı")
        self.assertEqual(fired, [], "düz metin görünümü yeniden çizilmemeli")

    def test_labels_restyle_on_theme_change(self):
        from gui.param_panel import ParamPanel
        from gui.pinboard import PinboardPanel
        from gui.spiral_view import SpiralView
        pp = ParamPanel()
        pb = PinboardPanel()
        sv = SpiralView("ABCDEFGHIJ", {"direction": "Encode", "cols": 0, "pad": ""})   # 3×4: iki boş hücre
        for w in (pp, pb, sv):
            self.addCleanup(w.deleteLater)
        for dark in (True, False):
            with self.subTest(dark=dark):
                self._dark(dark)
                self.assertIn(theme.css("muted", dark), pp._placeholder.styleSheet())
                self.assertIn(theme.css("muted", dark), pb.hint.styleSheet())
                self.assertIn(theme.css("err", dark), pb.warn.styleSheet())
                empty = sv.table.item(sv.table.rowCount() - 1, sv.table.columnCount() - 1)
                self.assertIn("boş", empty.toolTip())
                self.assertEqual(empty.background().color().name(), theme.css("readonly_bg", dark))

    def test_deleted_widgets_do_not_break_the_notifier(self):
        from gui.rich_output import RichOutput
        from gui.param_panel import ParamPanel
        ro, pp = RichOutput(), ParamPanel()
        ro.deleteLater()
        pp.build(mock.Mock(params=lambda: []))      # yer tutucu formdan kaldırılır
        _env.pump(20)
        theme.notifier().changed.emit()             # istisna atmamalı
        pp.deleteLater()
        _env.pump(20)
        theme.notifier().changed.emit()


class NoHardCodedColorsTest(unittest.TestCase):
    FILES = ("rich_output.py", "spiral_view.py", "param_panel.py", "pinboard.py", "brute.py", "flow.py")
    HEX = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")

    def test_only_theme_and_named_data_colors(self):               # K5
        for name in self.FILES:
            src = (_env.ROOT / "gui" / name).read_text(encoding="utf-8")
            if name == "spiral_view.py":
                # İSTİSNA (veri rengi): spiral sırası gradyanının dolu hücre yazısı ve lejant örnekleri;
                # zemin ve yazı birlikte verildiği için her temada okunur. Lejant UX planı Aşama 10'da yenilenir.
                start = src.index("_CELL_TEXT = ")
                end = src.index("(hücre ipucunda sıra no)", start)
                self.assertEqual(sorted(set(self.HEX.findall(src[start:end]))),
                                 ["#111", "#111111", "#2471a3", "#c0392b", "#ecf0f1", "#fff"])
                src = src[:start] + src[end:]
            with self.subTest(file=name):
                self.assertEqual(self.HEX.findall(src), [], "renk gui.theme rolünden okunmalı")


# ------------------------------------------------------------------ K1: Brute penceresi
class BruteDialogKeysTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        from gui.brute import BruteForceDialog
        self.patch = mock.patch.object(BruteForceDialog, "_start_run", autospec=True)
        self.start = self.patch.start()
        self.addCleanup(self.patch.stop)
        self.dlg = BruteForceDialog(None, "ABCDEF", [""], 4)
        self.addCleanup(self._cleanup)
        _env.show_hidden(self.dlg, 50)

    def _cleanup(self):
        try:
            self.dlg.shutdown()
            self.dlg.deleteLater()
        except RuntimeError:
            pass
        _env.pump(20)

    def _with_result(self):
        res = _brute_res([(0.9, [("ROT13", "", "hello world text")])])
        self.dlg._result = res
        self.dlg.output.set_brute_results(res)
        return res

    def _key(self, target, key):
        from PySide6.QtTest import QTest
        target.setFocus()
        QTest.keyClick(target, key)
        _env.pump(20)

    def _question(self, answer):
        return mock.patch("gui.brute.QMessageBox.question", return_value=answer)

    def test_enter_in_filter_never_starts_a_run(self):
        for has_result in (False, True):
            with self.subTest(result=has_result):
                if has_result:
                    self._with_result()
                self.dlg.filter.setText("hello")
                self._key(self.dlg.filter, Qt.Key_Return)
                self._key(self.dlg.filter, Qt.Key_Enter)
                self.assertEqual(self.start.call_count, 0, "filtrede Enter _start_run çağırmamalı")
                self.assertTrue(self.dlg.isVisible())
        self.assertIn("hello world text", self.dlg.output.toPlainText(), "Enter filtreyi uygular")

    def test_start_stays_default_and_other_buttons_are_not(self):
        btns = self.dlg.findChildren(QPushButton)
        self.assertTrue(btns)
        self.assertEqual([b.text() for b in btns if b.autoDefault()], [])
        self.assertTrue(self.dlg.start_btn.isDefault(), "ilk arama için Başlat varsayılan kalır")

    def test_escape_clears_a_filled_filter_and_stays_open(self):
        self._with_result()
        self.dlg.filter.setText("zzzq")
        with self._question(QMessageBox.Yes) as q:
            self._key(self.dlg.filter, Qt.Key_Escape)
            self.assertEqual(q.call_count, 0)
        self.assertEqual(self.dlg.filter.text(), "")
        self.assertTrue(self.dlg.isVisible())
        self.assertIn("hello world text", self.dlg.output.toPlainText(), "filtresiz liste hemen görünür")

    def test_escape_with_results_asks(self):
        self._with_result()
        with self._question(QMessageBox.No) as q:
            self._key(self.dlg.output, Qt.Key_Escape)
            self.assertEqual(q.call_count, 1)
        self.assertTrue(self.dlg.isVisible(), "Hayır → pencere açık kalır")
        self.assertIn("hello world text", self.dlg.output.toPlainText())
        with self._question(QMessageBox.Yes) as q:
            self._key(self.dlg.output, Qt.Key_Escape)
            self.assertEqual(q.call_count, 1)
        self.assertFalse(self.dlg.isVisible(), "Evet → kapanır")

    def test_escape_while_running_asks_and_shuts_down(self):
        worker = mock.Mock(_detached=False)
        self.dlg.worker = worker
        with self._question(QMessageBox.No) as q:
            self._key(self.dlg, Qt.Key_Escape)
            self.assertEqual(q.call_count, 1)
        self.assertTrue(self.dlg.isVisible())
        self.assertFalse(worker.requestInterruption.called)
        with self._question(QMessageBox.Yes):
            self._key(self.dlg, Qt.Key_Escape)
        self.assertFalse(self.dlg.isVisible())
        self.assertTrue(worker.requestInterruption.called, "kapanışta arama durdurulur (shutdown)")
        self.dlg.worker = None

    def test_escape_when_empty_closes_without_asking(self):
        with self._question(QMessageBox.No) as q:
            self._key(self.dlg, Qt.Key_Escape)
            self.assertEqual(q.call_count, 0)
        self.assertFalse(self.dlg.isVisible())

    def test_close_button_and_x_never_ask(self):
        for how in ("Kapat", "X"):
            with self.subTest(how=how):
                _env.show_hidden(self.dlg, 20)
                self._with_result()
                with self._question(QMessageBox.No) as q:
                    if how == "Kapat":
                        self.dlg.close_btn.click()
                    else:
                        self.dlg.close()
                    _env.pump(20)
                    self.assertEqual(q.call_count, 0)
                self.assertFalse(self.dlg.isVisible())
                self.assertFalse(self.dlg._closing)

    def test_flow_window_is_reused_and_survives_close_and_delete(self):   # W4.g
        from gui.flow import FlowDialog
        self.dlg._open_flow([("ROT13", "", "first")], "in")
        first = self.dlg._flow
        first.close()
        self.dlg._open_flow([("Hex", "", "second")], "in")
        self.assertIs(self.dlg._flow, first)
        self.assertTrue(first.isVisible())
        self.assertEqual(first.final_text(), "second")
        first.deleteLater()
        _env.pump(20)
        self.dlg._open_flow([("Hex", "", "third")], "in")      # silinmiş örnek: yenisi kurulur
        self.assertEqual(self.dlg._flow.final_text(), "third")
        self.assertEqual(len(self.dlg.findChildren(FlowDialog)), 1)


# ------------------------------------------------------------------ K6: pano
class PinboardClearTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        import gui.pinboard as pb
        self.pb = pb
        self.store = pb.STORE
        self._clean()
        self.addCleanup(self._clean)
        self.p = pb.PinboardPanel()
        self.addCleanup(self.p.deleteLater)
        self.p.add_item("LEMON", "anahtar adayı")
        self.p.add_item("attack at dawn")

    def _clean(self):
        for f in self.store.parent.glob(self.store.name + "*"):
            f.unlink()

    def _baks(self):
        return sorted(f.name for f in self.store.parent.glob(self.store.name + "*.bak"))

    def test_button_text(self):
        self.assertEqual(self.p.clear_btn.text(), "Panoyu boşalt…")
        self.assertIn(self.p.clear_btn, self.p.findChildren(QPushButton))

    def test_no_changes_nothing(self):
        before = self.store.read_bytes()
        with mock.patch.object(self.pb.QMessageBox, "question", return_value=QMessageBox.No) as q:
            self.p.clear_btn.click()
            self.assertEqual(q.call_count, 1)
        self.assertEqual([it.text for it in self.p.items], ["LEMON", "attack at dawn"])
        self.assertEqual(self.store.read_bytes(), before)
        self.assertEqual(self._baks(), [], "Hayır → yedek de yazılmaz")

    def test_yes_backs_up_then_clears_and_names_the_backup(self):
        self.p.items[1].note.insertPlainText("bekleyen not")      # henüz diske yazılmamış not da yedeğe girer
        with mock.patch.object(self.pb.QMessageBox, "question", return_value=QMessageBox.Yes) as q:
            self.p.clear_btn.click()
        msg = q.call_args[0][2]
        self.assertIn("2 madde", msg)
        self.assertIn("pinboard.json.bak", msg, "soru yedeğin adını söylemeli")
        self.assertEqual(self.p.items, [])
        self.assertEqual(json.loads(self.store.read_text(encoding="utf-8")), [])
        self.assertEqual(self._baks(), ["pinboard.json.bak"])
        old = json.loads((self.store.parent / "pinboard.json.bak").read_text(encoding="utf-8"))
        self.assertEqual(old, [{"text": "LEMON", "note": "anahtar adayı"},
                               {"text": "attack at dawn", "note": "bekleyen not"}])

    def test_existing_different_backup_is_kept(self):
        other = self.store.parent / "pinboard.json.bak"
        other.write_bytes(b"[eski yedek]")
        with mock.patch.object(self.pb.QMessageBox, "question", return_value=QMessageBox.Yes) as q:
            self.p.clear_btn.click()
        self.assertEqual(other.read_bytes(), b"[eski yedek]", "farklı içerikli yedek ezilmez")
        baks = self._baks()
        self.assertEqual(len(baks), 2)
        stamped = next(b for b in baks if b != "pinboard.json.bak")
        self.assertRegex(stamped, r"^pinboard\.json\.\d{8}-\d{6}\.bak$")
        self.assertIn(stamped, q.call_args[0][2], "soru zaman damgalı yedeğin adını söylemeli")
        self.assertIn("LEMON", (self.store.parent / stamped).read_text(encoding="utf-8"))

    def test_failed_backup_keeps_the_items(self):
        with mock.patch.object(self.pb.QMessageBox, "question", return_value=QMessageBox.Yes), \
                mock.patch.object(self.pb.PinboardPanel, "_backup", return_value=None):
            self.p.clear_btn.click()
        self.assertEqual(len(self.p.items), 2, "yedek alınamazsa pano boşaltılmaz")
        self.assertFalse(self.p.warn.isHidden())

    def test_clear_all_api_still_does_not_prompt(self):
        with mock.patch.object(self.pb.QMessageBox, "question", side_effect=AssertionError("sorulmamalı")):
            self.p.clear_all()
        self.assertEqual(self.p.items, [])


# ------------------------------------------------------------ pano: odak zinciri
class PinboardKeyboardTest(unittest.TestCase):
    """Tab pano notunda takılmaz: nota sekme yazılmaz, zincir pano doluyken de kapanır."""

    def setUp(self):
        _env.qapp()
        import gui.pinboard as pb
        self.pb = pb
        self.store = pb.STORE
        self._clean()
        self.addCleanup(self._clean)

    def _clean(self):
        for f in self.store.parent.glob(self.store.name + "*"):
            f.unlink()

    def _saved_notes(self):
        return [d["note"] for d in json.loads(self.store.read_text(encoding="utf-8"))]

    def test_tab_in_note_moves_focus_and_writes_nothing(self):
        p = self.pb.PinboardPanel()
        self.addCleanup(p.deleteLater)
        p.add_item("LEMON", "anahtar adayı")
        p.resize(240, 500)
        _env.show_hidden(p, 30)
        note = p.items[0].note
        self.assertTrue(note.tabChangesFocus())
        for _ in range(3):
            QTest.keyClick(note, Qt.Key_Tab)        # Tab doğrudan nota: sekme eklenmemeli
            QTest.keyClick(note, Qt.Key_Backtab)
        _env.pump(700)                              # kayıt zamanlayıcısı (500 ms) dolsun
        self.assertEqual(note.toPlainText(), "anahtar adayı")
        self.assertEqual(self._saved_notes(), ["anahtar adayı"])

    def test_empty_pinboard_scroll_is_not_a_tab_stop(self):          # M9 / K5 (pano boş)
        p = self.pb.PinboardPanel()
        self.addCleanup(p.deleteLater)
        p.resize(240, 500)
        _env.show_hidden(p, 30)
        p.activateWindow()
        QApplication.setActiveWindow(p)
        _env.pump(30)
        self.assertEqual(p.scroll.focusPolicy(), Qt.NoFocus)
        p.clear_btn.setFocus()
        _env.pump(10)
        seen = [QApplication.focusWidget()]
        self.assertIs(seen[0], p.clear_btn)
        for _ in range(4):
            QTest.keyClick(QApplication.focusWidget(), Qt.Key_Backtab)
            seen.append(QApplication.focusWidget())
        self.assertTrue(all(s is not None for s in seen), "odak kayboldu")
        self.assertNotIn(p.scroll, seen, "boş panoda kaydırma alanı görünmeyen Tab durağı")

    def test_window_tab_chain_closes_with_pinned_items(self):        # M9 / K5 (pano dolu)
        w = _env.make_window()
        self.addCleanup(_env.close_window, w)
        _env.show_hidden(w, 150)
        w.activateWindow()
        QApplication.setActiveWindow(w)
        _env.pump(50)
        w.pinboard.add_item("LEMON", "not bir")
        w.pinboard.add_item("attack at dawn")
        w._select_tool_by_name("Vigenère")
        _env.pump(30)
        w.input.setFocus()
        _env.pump(10)
        stops = [QApplication.focusWidget()]
        self.assertIs(stops[0], w.input)
        for _ in range(300):
            QTest.keyClick(QApplication.focusWidget(), Qt.Key_Tab)
            cur = QApplication.focusWidget()
            self.assertIsNotNone(cur, "odak kayboldu")
            if cur is stops[0]:
                break
            stops.append(cur)
        else:
            self.fail("Tab zinciri girdiye geri dönmedi: " + type(QApplication.focusWidget()).__name__)
        notes = [it.note for it in w.pinboard.items]
        self.assertTrue(all(n in stops for n in notes), "notlar zincirde yer almalı")
        self.assertNotIn(w.pinboard.scroll, stops, "pano kaydırma alanı görünmeyen Tab durağı olmamalı")
        self.assertEqual([type(s).__name__ for s in stops if isinstance(s, QScrollArea)], [])
        self.assertLessEqual(len(stops), 45, [type(s).__name__ for s in stops])
        self.assertEqual([n.toPlainText() for n in notes], ["not bir", ""])
        self.assertEqual(w.input.toPlainText(), "")
        _env.pump(700)
        self.assertEqual(self._saved_notes(), ["not bir", ""], "nota sekme yazılıp kaydedilmemeli")


# ------------------------------------------------------------------ K7 / W5
class DialogButtonsTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()

    def test_spiral_and_flow_buttons_are_not_auto_default(self):
        from gui.flow import FlowDialog
        from gui.spiral_view import SpiralView
        for dlg in (SpiralView("ABCDEFGHI", {"direction": "Encode", "cols": 0, "pad": ""}),
                    FlowDialog([("ROT13", "", "abc")], "nop")):
            with self.subTest(dialog=type(dlg).__name__):
                btns = dlg.findChildren(QPushButton)
                self.assertGreaterEqual(len(btns), 3)
                for b in btns:
                    self.assertIs(b.autoDefault(), False, b.text())
                    self.assertFalse(b.isDefault(), b.text())
            dlg.deleteLater()
        _env.pump(10)

    def test_copy_final_follows_set_flow(self):
        import gui.flow as gf
        dlg = gf.FlowDialog([("ROT13", "", "old final")], "x")
        self.addCleanup(dlg.deleteLater)
        dlg.set_flow([("Hex", "", "ara"), ("Base64", "", "new final")], "y")
        btn = next(b for b in dlg.findChildren(QPushButton) if b.text() == "Nihai sonucu kopyala")
        clip = mock.Mock()
        with mock.patch.object(gf.QApplication, "clipboard", return_value=clip):
            btn.click()
        clip.setText.assert_called_once_with("new final")


if __name__ == "__main__":
    unittest.main()
