"""UX planı Aşama 2 — mod doğruluğu ve çıktı sahipliği (ana pencere).

Çıktı sahipliği, bağlam şeridi, dinamik başlıklar ve durum rozeti, Esc, kilitli girdi, geri
alınabilir girdi ve "Temizle"nin bölünmesi, Pano → Girdiye sorusu, ekleme hedefi, satır içi
not, ayar yedeği. Piksel ölçütü (asgari genişlik) gerçek platformda: tests/real/layout_a2.py.
"""
from tests import _env

import base64
import datetime
import json
import unittest
from unittest import mock

from PySide6.QtCore import Qt, QByteArray
from PySide6.QtGui import QAction, QKeySequence, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFrame, QMessageBox

from gui import theme

DEBOUNCE = 500


class _Base(unittest.TestCase):
    def setUp(self):
        self.w = _env.make_window()

    def tearDown(self):
        _env.close_window(self.w)

    def add(self, name, parent=None):
        """Reçeteye araç ekler: parent verilirse onun çocuğu, yoksa kök."""
        self.w.current_step = parent
        self.w.recipe_pick.setCurrentText(name)
        self.w._add_picked(as_child=parent is not None)
        _env.pump(20)
        return (parent["children"] if parent else self.w.recipe)[-1]

    def select_node(self, node):
        self.w.recipe_tree.setCurrentItem(self.w._item_for[id(node)])
        _env.pump(20)

    def select_tool(self, name):
        self.w._select_tool_by_name(name)
        _env.pump(20)

    def run_tool(self, name, text, **over):
        op = self.w.registry.get(name)
        vals = self.w._default_values(op)
        vals.update(over)
        return op.run(text, vals)

    def plus(self, name):
        """Araç listesindeki '+' (UX planı Aşama 7: çizilen `+`, PlusDelegate): ipucu ve tık.
        Tık delegate'in sinyaliyle verilir (gerçek fare tıkı test_ux_v129'da)."""
        if self.w.registry.get(name) is None:
            raise AssertionError(name)
        w = self.w

        class _Plus:
            def toolTip(self):
                return w._plus.tip

            def click(self):
                w._plus.add_requested.emit(name)
        return _Plus()

    def show(self):
        _env.show_hidden(self.w, 150)
        self.w.activateWindow()
        QApplication.setActiveWindow(self.w)
        _env.pump(50)

    def msg(self):
        return self.w.statusBar().currentMessage()

    def ask(self, answer):
        return mock.patch.object(QMessageBox, "question", return_value=answer)


# --------------------------------------------------------------------------
class OutputOwnershipTest(_Base):
    """M2 / K1: çıktı kutusuna yalnız başlığında adı yazan araç ya da adım yazar."""

    def test_k1_selected_tool_owns_output_recipe_labels_still_refresh(self):
        self.w.input.setPlainText("attack at dawn")
        root = self.add("Vigenère")
        self.add("Beaufort", root)
        self.select_tool("Base64")
        self.w.live_chk.setChecked(True)
        self.w.input.setPlainText("SEVMTE8=")
        _env.pump(DEBOUNCE)
        self.assertEqual(self.w.output.toPlainText(), "HELLO")
        self.assertEqual(self.w.out_box.title(), "Çıktı — Base64")
        expect = self.run_tool("Vigenère", "SEVMTE8=")
        self.assertEqual(root["result"], expect, "reçete yine hesaplanır")
        self.assertIn(expect[:10], self.w._item_for[id(root)].text(1), "kök etiketi güncellenir")

    def test_refresh_in_tool_mode_updates_labels_only(self):
        self.w.input.setPlainText("Hello")
        root = self.add("Atbash")
        self.select_tool("ROT13")
        self.assertEqual(self.w.output.toPlainText(), "Uryyb")
        self.w.recipe_run.click()                   # "Yenile"
        _env.pump(20)
        self.assertEqual(self.w.output.toPlainText(), "Uryyb", "çıktı ROT13'e ait kalır")
        self.assertEqual(root["result"], "Svool")
        self.assertIn("Svool", self.w._item_for[id(root)].text(1))
        self.assertEqual(self.msg(), "Reçete: 1 adım")

    def test_run_action_runs_recipe_in_step_mode_and_tool_in_tool_mode(self):
        self.w.input.setPlainText("Hello")
        root = self.add("Atbash")
        self.select_node(root)
        runs = []
        orig = self.w._run_recipe
        self.w._run_recipe = lambda *a, **k: (runs.append(1), orig(*a, **k))[1]
        self.w.act_run.trigger()
        self.assertEqual(len(runs), 1, "adım modunda Çalıştır reçeteyi çalıştırır")
        self.assertEqual(self.w.output.toPlainText(), "Svool")
        self.select_tool("ROT13")
        runs.clear()
        self.w.output.clear()
        self.w.act_run.trigger()
        self.assertEqual(runs, [], "tek araçta Çalıştır yalnız aracı çalıştırır")
        self.assertEqual(self.w.output.toPlainText(), "Uryyb")

    def test_remove_and_clear_touch_output_only_when_leaving_step_mode(self):
        self.w.input.setPlainText("Hello")
        root = self.add("Atbash")
        child = self.add("ROT13", root)
        self.select_tool("ROT13")
        self.w._recipe_clear()                      # tek araç: çıktı araca ait
        self.assertEqual(self.w.output.toPlainText(), "Uryyb")
        root = self.add("Atbash")
        child = self.add("ROT13", root)
        self.select_node(child)
        self.w._step_remove()                       # adım modundan çıkıldı: kalan reçete
        self.assertEqual(self.w.output.toPlainText(), "Svool")
        self.select_node(root)
        self.w._recipe_clear()
        self.assertEqual(self.w.output.toPlainText(), "")


# --------------------------------------------------------------------------
class ContextBarTest(_Base):
    """M3 / K5: bağlam şeridi — rozet, kırıntı yolu, tek satır açıklama, "Tek araca dön"."""

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText("attack at dawn")
        _env.pump(20)

    def test_bar_replaces_title_and_keeps_old_names(self):
        bar = self.w.findChild(QFrame, "contextBar")
        self.assertIs(bar, self.w.context_bar)
        for lbl in (self.w.op_title, self.w.op_desc, self.w.mode_badge):
            self.assertTrue(bar.isAncestorOf(lbl))
        self.assertEqual(self.w.mode_badge.text(), "ARAÇ SEÇİLMEDİ")
        self.assertEqual(self.w.mode_status.text(), "Araç seçilmedi")

    def test_tool_mode(self):
        self.select_tool("ROT13")
        self.assertEqual(self.w.mode_badge.text(), "TEK ARAÇ")
        self.assertEqual(self.w.op_title.text(), "ROT13")
        self.assertFalse(self.w.op_title.isHidden())
        self.assertTrue(self.w.crumb_bar.isHidden())
        self.assertTrue(self.w.back_btn.isHidden(), "Tek araca dön yalnız adım modunda")

    def test_step_mode_breadcrumb_in_order_and_clickable(self):
        root = self.add("ROT13")
        child = self.add("Atbash", root)
        self.select_node(child)
        self.assertEqual(self.w.mode_badge.text(), "REÇETE ADIMI")
        self.assertEqual(self.w.op_title.text(), "Reçete › ROT13 › Atbash")
        self.assertFalse(self.w.crumb_bar.isHidden())
        self.assertTrue(self.w.op_title.isHidden())
        self.assertFalse(self.w.back_btn.isHidden())
        self.assertEqual([a.text() for a in self.w.crumb_bar.actions()],
                         ["Reçete", "›", "ROT13", "›", "Atbash"])
        self.assertEqual([n for _a, n in self.w._crumb_actions], [root, child])
        self.w._crumb_actions[0][0].trigger()        # kırıntıdaki ROT13
        _env.pump(20)
        self.assertIs(self.w.current_step, root)
        self.assertEqual(self.w.op_title.text(), "Reçete › ROT13")

    def test_description_is_one_line_with_full_tooltip(self):
        self.show()
        self.select_tool("★ Otomatik analiz (Magic)")
        d = self.w.op_desc
        full = self.w.current_op.description
        self.assertEqual(d.text(), full)
        self.assertEqual(d.toolTip(), full)
        self.assertTrue(d.textInteractionFlags() & Qt.TextSelectableByMouse)
        d.resize(300, d.height())
        fm = d.fontMetrics()
        self.assertLessEqual(fm.horizontalAdvance(d.shown_text()), d.contentsRect().width())
        self.assertNotIn("\n", d.shown_text())

    def test_description_full_text_can_be_copied(self):
        self.show()
        self.select_tool("★ Otomatik analiz (Magic)")
        d = self.w.op_desc
        d.resize(300, d.height())
        full = self.w.current_op.description
        self.assertNotEqual(d.shown_text(), full, "dar alanda kısa biçim görünür")
        menu = d.context_menu()
        acts = {a.text(): a for a in menu.actions()}
        self.assertIn("Tam metni kopyala", acts)
        with mock.patch.object(QApplication, "clipboard") as cb:
            acts["Tam metni kopyala"].trigger()
        cb.return_value.setText.assert_called_once_with(full)

    def chain(self, names):
        node = self.add(names[0])
        for n in names[1:]:
            node = self.add(n, node)
        return node

    def test_breadcrumb_head_is_enabled_muted_text(self):
        self.chain(["ROT13", "Atbash"])
        head = self.w.crumb_bar._head
        self.assertTrue(head.isEnabled(), "baş devre dışı (gri) görünmemeli")
        self.assertIn(theme.css("muted"), head.styleSheet())
        for sep, _b, _a in self.w.crumb_bar._segs:
            self.assertTrue(sep.isEnabled())

    def test_breadcrumb_overflow_keeps_selected_step_visible(self):
        self.show()
        last = self.chain(["ROT13", "Atbash", "Vigenère", "Base64", "Base32", "Atbash", "MD5"])
        bar = self.w.crumb_bar
        acts = [a for a, _n in self.w._crumb_actions]
        self.assertIs(self.w._crumb_actions[-1][1], last)
        self.w.resize(1800, 900)
        _env.pump(100)
        self.assertGreaterEqual(bar.width(), bar.sizeHint().width())
        self.assertEqual(bar.visible_steps(), acts, "yer varken tüm adımlar")
        self.assertFalse(bar._head.isHidden())
        self.assertTrue(bar.more_btn.isHidden())
        self.w.dock.hide()
        self.w.resize(self.w.minimumSizeHint().width(), 650)
        _env.pump(100)
        self.assertLess(bar.width(), bar.sizeHint().width())
        vis = bar.visible_steps()
        self.assertTrue(vis and vis[-1] is acts[-1], "seçili (son) adım her zaman görünür")
        self.assertLess(len(vis), len(acts))
        self.assertTrue(bar._head.isHidden(), "önce 'Reçete' başı kısalır")
        self.assertFalse(bar.more_btn.isHidden())
        self.assertEqual(bar.more_menu.actions(), acts[:len(acts) - len(vis)],
                         "sığmayan BAŞTAKİ adımlar … menüsünde, sırayla")
        self.assertEqual(bar.minimumSizeHint().width(), 0, "kırıntı asgariyi büyütmez")
        bar.more_menu.actions()[0].trigger()       # menüden ilk adım seçilebilir
        _env.pump(20)
        self.assertIs(self.w.current_step, self.w.recipe[0])

    def test_header_row_height_does_not_jump_between_modes(self):
        self.show()
        root = self.add("ROT13")
        self.add("Atbash", root)
        heights = {}
        self.select_tool("Vigenère")                # tek araç + hedef notu
        heights["tek+not"] = (self.w._ctx_row.height(), self.w.context_bar.height())
        self.select_node(root)
        heights["adım"] = (self.w._ctx_row.height(), self.w.context_bar.height())
        self.select_tool("★ Otomatik analiz (Magic)")   # açıklamalı araç + hedef notu
        self.assertFalse(self.w.ctx_note.isHidden())
        heights["tek+açıklama+not"] = (self.w._ctx_row.height(), self.w.context_bar.height())
        self.w._clear_target()
        self.select_tool("Atbash")
        heights["tek"] = (self.w._ctx_row.height(), self.w.context_bar.height())
        self.select_tool("★ Otomatik analiz (Magic)")
        heights["tek+açıklama"] = (self.w._ctx_row.height(), self.w.context_bar.height())
        self.assertEqual(len(set(heights.values())), 1, heights)
        sp = self.w.target_root_btn.sizePolicy()
        self.assertTrue(sp.retainSizeWhenHidden(), "'kök yap' gizlenince ağaç zıplamasın")

    def test_note_takes_the_description_row(self):
        """Not açıklama satırının YERİNE çıkar (şerit hep iki satır); açıklama notun ipucunda
        ve sağ tık menüsünde durur."""
        root = self.add("ROT13")
        self.select_tool("Vigenère")
        self.assertEqual(self.w.current_op.description or "", "")
        self.assertFalse(self.w.ctx_note.isHidden())
        self.assertTrue(self.w.op_desc.isHidden(), "boş açıklama satırı not ile başlık arasında kalmaz")
        self.select_tool("★ Otomatik analiz (Magic)")
        full = self.w.current_op.description
        self.assertFalse(self.w.ctx_note.isHidden())
        self.assertTrue(self.w.op_desc.isHidden(), "açıklama + not iki satır olmaz (blok zıplar)")
        self.assertEqual(self.w.op_desc.text(), full)
        self.assertIn(full, self.w.ctx_note.toolTip())
        acts = {a.text(): a for a in self.w.ctx_note.context_menu().actions()}
        with mock.patch.object(QApplication, "clipboard") as cb:
            acts["Araç açıklamasını kopyala"].trigger()
        cb.return_value.setText.assert_called_once_with(full)
        self.w._clear_target()
        self.assertTrue(self.w.ctx_note.isHidden())
        self.assertFalse(self.w.op_desc.isHidden(), "not yokken açıklama yine görünür")
        self.assertTrue(root)

    def test_narrow_labels_show_cut_mark(self):
        self.show()
        # UX planı Aşama 8: rapor (Magic) uç adımdır; uzun adlı başka bir araç
        self.chain(["İkili dizi → metin (çok yönlü)", "Base58 (Bitcoin)"])
        box = self.w.in_box
        full = box.title()
        self.assertTrue(full.startswith("Girdi (salt okunur) ← «"), "kilit uyarısı başta")
        box.resize(200, box.height())
        self.assertTrue(box.shown_title().endswith("…"))
        self.assertEqual(box.title(), full, "title() tam başlığı verir")
        lbl = self.w.target_lbl
        lbl.resize(120, lbl.height())
        self.assertTrue(lbl.shown_text().endswith("…"))
        self.assertEqual(lbl.text(), "Ekleme hedefi: «Base58 (Bitcoin)» altı")
        self.assertEqual(lbl.toolTip(), lbl.text())

    def test_back_to_tool_opens_same_tool_with_step_values(self):
        root = self.add("ROT13")
        vig = self.add("Vigenère", root)
        self.select_node(vig)
        self.w.params._widgets["key"][1].setText("LEMON")
        _env.pump(20)
        self.assertEqual(vig["values"]["key"], "LEMON")
        before = json.dumps(self.w._serialize_recipe(), ensure_ascii=False)
        values = dict(vig["values"])
        self.w.back_btn.click()
        _env.pump(20)
        self.assertIsNone(self.w.current_step)
        self.assertEqual(self.w.current_op.name, "Vigenère")
        self.assertEqual(self.w.mode_badge.text(), "TEK ARAÇ")
        self.assertEqual(self.w.params.values()["key"], "LEMON")
        self.assertEqual(self.w.input.toPlainText(), "attack at dawn", "kaynak metin üzerinde")
        self.assertFalse(self.w.input.isReadOnly())
        self.assertEqual(self.w.output.toPlainText(),
                         self.run_tool("Vigenère", "attack at dawn", key="LEMON"))
        self.assertEqual(json.dumps(self.w._serialize_recipe(), ensure_ascii=False), before,
                         "reçete değişmez")
        self.assertEqual(vig["values"], values, "adım değişmez")
        self.assertIn("adımın", self.w.back_btn.toolTip())


# --------------------------------------------------------------------------
class TitlesAndStatusBadgeTest(_Base):
    """M4 / K6: dinamik kutu başlıkları; durum çubuğunda kalıcı mod rozeti."""

    def test_titles_follow_mode(self):
        self.w.input.setPlainText("Hello")
        self.assertEqual((self.w.in_box.title(), self.w.out_box.title()), ("Girdi", "Çıktı"))
        self.select_tool("Base64")
        self.assertEqual((self.w.in_box.title(), self.w.out_box.title()), ("Girdi", "Çıktı — Base64"))
        root = self.add("ROT13")
        child = self.add("Atbash", root)
        self.select_node(root)
        self.assertEqual(self.w.in_box.title(), "Girdi — reçete kaynağı")
        self.assertEqual(self.w.out_box.title(), "Çıktı — adım: ROT13")
        self.select_node(child)
        self.assertEqual(self.w.in_box.title(), "Girdi (salt okunur) ← «ROT13» çıktısı")
        self.assertEqual(self.w.out_box.title(), "Çıktı — adım: Atbash")

    def test_long_titles_do_not_raise_box_minimum(self):
        for box in (self.w.in_box, self.w.out_box):
            box.setTitle("x")
            short = box.minimumSizeHint().width()
            box.setTitle("Girdi (salt okunur) ← «" + "attack at dawn " * 10 + "» çıktısı")
            self.assertEqual(box.minimumSizeHint().width(), short, box.objectName())

    def test_permanent_badge_follows_mode(self):
        lbl = self.w.mode_status
        self.assertIs(lbl.parentWidget(), self.w.statusBar())
        self.w.input.setPlainText("Hello")
        self.select_tool("ROT13")
        self.assertEqual(lbl.text(), "Tek araç")
        root = self.add("ROT13")
        child = self.add("Atbash", root)
        self.add("MD5")
        self.select_node(child)
        self.assertEqual(lbl.text(), "Reçete adımı 2/3", "derinlik-öncelikli sıra / toplam")
        self.select_node(self.w.recipe[1])
        self.assertEqual(lbl.text(), "Reçete adımı 3/3")
        self.w._say("geçici ileti")
        self.assertEqual(lbl.text(), "Reçete adımı 3/3", "süreli ileti rozeti silmez")
        self.assertFalse(lbl.isHidden())
        self.select_tool("SHA-256")
        self.assertEqual(lbl.text(), "Tek araç")


# --------------------------------------------------------------------------
class EscapeTest(_Base):
    """M5 / K5: Esc pencere düzeyinde tek eylem."""

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText("Hello")
        self.root = self.add("ROT13")
        self.child = self.add("Atbash", self.root)
        self.show()

    def esc(self, widget):
        widget.setFocus()
        _env.pump(20)
        QTest.keyClick(QApplication.focusWidget() or widget, Qt.Key_Escape)
        _env.pump(20)

    def test_single_escape_shortcut_in_window(self):
        esc = QKeySequence(Qt.Key_Escape)
        owners = [a for a in self.w.findChildren(QAction)
                  if any(k == esc for k in a.shortcuts())]
        self.assertEqual(owners, [self.w.act_escape])
        self.assertIn(self.w.act_escape, self.w.actions())
        self.assertEqual(self.w.act_escape.shortcutContext(), Qt.WindowShortcut)

    def test_escape_leaves_step_mode(self):
        self.select_node(self.child)
        self.esc(self.w.recipe_tree)
        self.assertIsNone(self.w.current_step)
        self.assertIsNone(self.w.recipe_tree.currentItem())
        self.assertFalse(self.w.input.isReadOnly())
        self.assertEqual(self.w.input.toPlainText(), "Hello")
        self.assertEqual(self.w.mode_badge.text(), "ARAÇ SEÇİLMEDİ")
        self.assertEqual(len(self.w.recipe), 1, "reçete değişmez")

    def test_escape_from_root_step_writes_recipe_leaf_to_output(self):
        # Esc'ten sonra çıktının sahibi reçetedir (araç seçili değil): kutuda kök adımın bayat
        # sonucu kalmaz, yaprak (ROT13 → Atbash) yazılır
        self.select_node(self.root)
        self.assertEqual(self.w.output.toPlainText(), self.run_tool("ROT13", "Hello"))
        self.esc(self.w.recipe_tree)
        self.assertIsNone(self.w.current_step)
        self.assertTrue(self.w._output_is_recipe())
        self.assertEqual(self.w.out_box.title(), "Çıktı")
        self.assertEqual(self.w.output.toPlainText(), self.child["result"])
        self.assertEqual(self.w.output.toPlainText(),
                         self.run_tool("Atbash", self.run_tool("ROT13", "Hello")))

    def test_escape_in_filled_search_only_clears_search(self):
        self.select_node(self.child)
        self.w.search.setText("rot")
        self.esc(self.w.search)
        self.assertEqual(self.w.search.text(), "")
        self.assertIs(self.w.current_step, self.child, "adım modu sürer")

    def test_escape_in_editable_input_does_nothing(self):
        self.select_node(self.root)                 # kök adımda girdi düzenlenebilir
        self.esc(self.w.input)
        self.assertIs(self.w.current_step, self.root)
        self.assertEqual(self.w.input.toPlainText(), "Hello")

    def test_escape_in_locked_input_leaves_step_mode(self):
        self.select_node(self.child)
        self.esc(self.w.input)                      # salt okunur: düzenlenebilir alan değil
        self.assertIsNone(self.w.current_step)


# --------------------------------------------------------------------------
class LockedInputTest(_Base):
    """M6 / M8 / K2: alt adımda girdi kilitli görünür; Pano "Girdiye" sorar."""

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText("Hello")
        _env.pump(20)
        self.root = self.add("ROT13")
        self.child = self.add("Atbash", self.root)
        self.select_node(self.child)

    def writers(self):
        w = self.w
        return [w.to_upper_btn, w.to_lower_btn, w.strip_ws_btn, w.act_swap, w.act_clear,
                w.act_upper, w.act_lower, w.act_strip_ws]

    def base(self):
        return self.w.input.palette().color(QPalette.Base)

    def test_k2_locked_look_and_disabled_actions(self):
        from gui import theme
        self.assertTrue(self.w.input.isReadOnly())
        self.assertEqual(self.base(), theme.color("readonly_bg"))
        self.assertNotEqual(self.base(), QApplication.palette(self.w.input).color(QPalette.Base))
        for wr in self.writers() + [self.w.clear_btn, self.w.swap_btn]:
            self.assertFalse(wr.isEnabled(), wr.text())
            self.assertIn("Bu girdi üst adımın çıktısıdır", wr.toolTip())
        self.assertIn("ROT13", self.w.in_box.title())
        self.assertTrue(self.w.act_goto_src.isVisible())

    def test_goto_source_selects_root_and_unlocks(self):
        tips = {id(wr): None for wr in self.writers()}
        grand = self.add("MD5", self.child)
        self.select_node(grand)
        self.w.goto_src_btn.click()
        _env.pump(20)
        self.assertIs(self.w.current_step, self.root)
        self.assertFalse(self.w.input.isReadOnly())
        self.assertFalse(self.w.act_goto_src.isVisible())
        self.assertEqual(self.base(), QApplication.palette(self.w.input).color(QPalette.Base),
                         "kilit kalkınca palet sıfırlanır")
        for wr in self.writers():
            self.assertTrue(wr.isEnabled())
            self.assertNotIn("Bu girdi üst adımın çıktısıdır", wr.toolTip())
        self.assertEqual(self.w.to_upper_btn.toolTip(), "Girdiyi büyük harfe çevirir")
        self.assertTrue(tips)

    def test_theme_change_reapplies_locked_background(self):
        from gui import theme
        with mock.patch.object(theme, "is_dark", return_value=True):
            theme.notifier().changed.emit()
            self.assertEqual(self.base(), theme.color("readonly_bg", dark=True))
        with mock.patch.object(theme, "is_dark", return_value=False):
            theme.notifier().changed.emit()
            self.assertEqual(self.base(), theme.color("readonly_bg", dark=False))

    def test_pin_to_input_asks_no_keeps_everything(self):
        with self.ask(QMessageBox.No) as q:
            self.w.pinboard.send_to_input.emit("PINNED")
        _env.pump(DEBOUNCE)
        self.assertEqual(q.call_count, 1)
        self.assertIn("Reçete kaynağı «PINNED» ile değiştirilsin mi?", q.call_args.args[2])
        self.assertEqual(q.call_args.args[4], QMessageBox.No, "varsayılan Hayır")
        self.assertEqual(self.w.recipe_src, "Hello")
        self.assertEqual(self.w.input.toPlainText(), "Uryyb")
        self.assertEqual(self.w.output.toPlainText(), "Fibby")
        self.assertIs(self.w.current_step, self.child)

    def test_pin_to_input_asks_yes_changes_source_keeps_step(self):
        with self.ask(QMessageBox.Yes):
            self.w.pinboard.send_to_input.emit("PINNED")
        _env.pump(20)
        self.assertEqual(self.w.recipe_src, "PINNED")
        self.assertIs(self.w.current_step, self.child, "seçili adım aynı kalır")
        self.assertEqual(self.root["result"], "CVAARQ")
        self.assertEqual(self.w.input.toPlainText(), "CVAARQ")
        self.assertEqual(self.w.output.toPlainText(), self.run_tool("Atbash", "CVAARQ"))
        self.assertTrue(self.w.input.isReadOnly())

    def test_pin_long_text_question_does_not_cut_data(self):
        long = "attack at dawn\n" * 30
        with self.ask(QMessageBox.No) as q:
            self.w._pin_to_input(long)
        self.assertNotIn("…", q.call_args.args[2])
        self.assertIn(f"{len(long)} karakter", q.call_args.args[2])

    def test_pin_in_root_step_and_tool_mode_does_not_ask(self):
        with self.ask(QMessageBox.No) as q:
            self.select_node(self.root)
            self.w.pinboard.send_to_input.emit("PINNED")
            _env.pump(DEBOUNCE)
            self.assertEqual(self.w.recipe_src, "PINNED")
            self.select_tool("ROT13")
            self.w.pinboard.send_to_input.emit("World")
            _env.pump(20)
        self.assertEqual(q.call_count, 0)
        self.assertEqual(self.w.recipe_src, "World")
        self.w.input.undo()
        self.assertEqual(self.w.input.toPlainText(), "PINNED", "geri alınabilir")


# --------------------------------------------------------------------------
class UndoAndClearTest(_Base):
    """M7 / K4: girdi dönüşümleri Ctrl+Z ile döner; "Temizle" ikiye bölünür."""

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText("attack at dawn")
        _env.pump(20)
        self.select_tool("ROT13")

    def test_upper_then_ctrl_z(self):
        self.show()
        self.w.to_upper_btn.click()
        self.assertEqual(self.w.input.toPlainText(), "ATTACK AT DAWN")
        self.w.input.setFocus()
        _env.pump(10)
        QTest.keyClick(self.w.input, Qt.Key_Z, Qt.ControlModifier)
        _env.pump(10)
        self.assertEqual(self.w.input.toPlainText(), "attack at dawn")
        self.assertEqual(self.w.recipe_src, "attack at dawn")

    def test_swap_then_undo_restores_text_and_recipe_source(self):
        self.assertEqual(self.w.output.toPlainText(), "nggnpx ng qnja")
        self.w.swap_btn.click()
        self.assertEqual(self.w.recipe_src, "nggnpx ng qnja")
        self.w.input.undo()
        self.assertEqual(self.w.input.toPlainText(), "attack at dawn")
        self.assertEqual(self.w.recipe_src, "attack at dawn")

    def test_step_change_resets_undo(self):
        self.w.to_upper_btn.click()
        self.assertTrue(self.w.input.document().isUndoAvailable())
        root = self.add("ROT13")                    # kök adım seçildi: metin aynı, sahip değişti
        self.assertEqual(self.w.input.toPlainText(), "ATTACK AT DAWN")
        self.assertFalse(self.w.input.document().isUndoAvailable())
        child = self.add("Atbash", root)
        self.select_node(root)
        self.assertFalse(self.w.input.document().isUndoAvailable())
        self.w.to_lower_btn.click()
        _env.pump(DEBOUNCE)                         # reçete yeniden çalışır (aynı sahip)
        self.assertTrue(self.w.input.document().isUndoAvailable(),
                        "aynı adımda yazım geri alınabilir kalır")
        self.select_node(child)
        self.assertFalse(self.w.input.document().isUndoAvailable())
        self.select_node(root)
        self.assertFalse(self.w.input.document().isUndoAvailable())
        self.select_tool("ROT13")
        self.assertFalse(self.w.input.document().isUndoAvailable())

    def test_clear_split_into_input_and_output(self):
        self.assertEqual(self.w.clear_btn.text(), "Girdiyi temizle")
        self.assertTrue(self.w.in_box.isAncestorOf(self.w.clear_btn))
        self.assertEqual(self.w.act_clear.text(), "Girdiyi temizle")
        self.assertEqual(self.w.act_clear_out.text(), "Çıktıyı temizle")
        self.assertIs(self.w.clear_out_btn, self.w.out_bar.widgetForAction(self.w.act_clear_out))
        self.assertNotIn("Temizle", [a.text() for a in self.w.out_bar.actions()])
        self.w.clear_btn.click()
        self.assertEqual(self.w.input.toPlainText(), "")
        self.assertEqual(self.w.output.toPlainText(), "nggnpx ng qnja", "çıktıya dokunmaz")
        self.w.input.undo()
        self.assertEqual(self.w.input.toPlainText(), "attack at dawn")
        self.w.clear_out_btn.click()
        self.assertEqual(self.w.output.toPlainText(), "")
        self.assertEqual(self.w.input.toPlainText(), "attack at dawn", "girdiye dokunmaz")
        acts = self.w.edit_menu.actions()               # UX planı Aşama 4: Düzen menüsü
        self.assertIn(self.w.act_clear, acts)
        self.assertIn(self.w.act_clear_out, acts)

    def test_input_actions_have_keyboard_path_in_edit_menu(self):
        acts = self.w.edit_menu.actions()               # UX planı Aşama 4: Düzen menüsü
        for a in (self.w.act_goto_src, self.w.act_upper, self.w.act_lower,
                  self.w.act_strip_ws, self.w.act_pin_in, self.w.act_clear):
            self.assertIn(a, acts, a.text())
        self.assertFalse(self.w.act_goto_src.isVisible(), "Kaynağa git yalnız kilitliyken")


# --------------------------------------------------------------------------
class InsertTargetTest(_Base):
    """M9 / K3: ekleme hedefi current_step'ten ayrı; görünür ve '+' ipucunda adıyla."""

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText("Hello")
        _env.pump(20)

    def test_initially_root(self):
        self.assertIsNone(self.w.recipe_target)
        self.assertEqual(self.w.target_lbl.text(), "Ekleme hedefi: kök")
        self.assertTrue(self.w.target_root_btn.isHidden())
        self.assertFalse(self.w.add_child_btn.isEnabled())
        self.assertEqual(self.plus("Base32").toolTip(), "Kök adım olarak ekle")

    def test_k3_plus_after_looking_at_another_tool_adds_under_target(self):
        self.select_tool("ROT13")
        self.plus("ROT13").click()
        _env.pump(20)
        rot = self.w.recipe[0]
        self.plus("Atbash").click()
        _env.pump(20)
        atb = rot["children"][0]
        self.assertIs(self.w.recipe_target, atb, "eklenen adım hedef olur")
        self.select_tool("Base64")                  # araç ağacından başka araca bakmak
        self.assertIsNone(self.w.current_step)
        self.assertIs(self.w.recipe_target, atb, "araç seçimi hedefi silmez")
        self.assertEqual(self.w.target_lbl.text(), "Ekleme hedefi: «Atbash» altı")
        self.assertEqual(self.plus("Base32").toolTip(), "«Atbash» altına ekle")
        self.assertTrue(self.w._item_for[id(atb)].font(0).bold(), "hedef öğe kalın")
        self.assertFalse(self.w._item_for[id(rot)].font(0).bold())
        self.plus("Base32").click()
        _env.pump(20)
        self.assertEqual(len(self.w.recipe), 1, "kök sayısı 1")
        self.assertEqual([c["op"].name for c in atb["children"]], ["Base32"])
        # "kök yap" → '+' kök ekler
        self.w.target_root_btn.click()
        self.assertIsNone(self.w.recipe_target)
        self.assertEqual(self.plus("MD5").toolTip(), "Kök adım olarak ekle")
        self.assertFalse(self.w.add_child_btn.isEnabled())
        self.assertFalse(any(it.font(0).bold() for it in self.w._item_for.values()))
        self.plus("MD5").click()
        _env.pump(20)
        self.assertEqual([r["op"].name for r in self.w.recipe], ["ROT13", "MD5"])

    def test_selecting_step_sets_target_and_alt_branch(self):
        root = self.add("ROT13")
        other = self.add("MD5")
        self.select_node(root)
        self.assertIs(self.w.recipe_target, root)
        self.assertTrue(self.w.add_child_btn.isEnabled())
        self.assertIn("ROT13", self.w.add_child_btn.toolTip())
        self.w.recipe_pick.setCurrentText("Atbash")
        self.w.add_child_btn.click()
        _env.pump(20)
        self.assertEqual([c["op"].name for c in root["children"]], ["Atbash"])
        self.assertEqual(other["children"], [])

    def test_deleting_target_resets_it(self):
        root = self.add("ROT13")
        child = self.add("Atbash", root)
        self.select_node(child)
        self.w._step_remove()
        self.assertIsNone(self.w.recipe_target)
        self.assertEqual(self.w.target_lbl.text(), "Ekleme hedefi: kök")
        self.select_node(root)
        self.w._recipe_clear()
        self.assertIsNone(self.w.recipe_target)

    def test_target_inside_removed_branch_resets(self):
        root = self.add("ROT13")
        child = self.add("Atbash", root)
        self.select_node(root)
        self.w.recipe_target = child                # hedef, silinecek dalın içinde
        self.w._step_remove()
        self.assertIsNone(self.w.recipe_target)
        self.assertEqual(self.w.target_lbl.text(), "Ekleme hedefi: kök")

    def test_target_is_not_persisted(self):
        root = self.add("ROT13")
        self.select_node(root)
        self.select_tool("ROT13")
        self.assertIs(self.w.recipe_target, root)
        _env.close_window(self.w)
        st = self.w._settings()
        self.assertFalse([k for k in st.allKeys() if "arget" in k])
        self.w = _env.make_window(fresh=False)
        _env.pump(50)
        self.assertIsNone(self.w.recipe_target)


# --------------------------------------------------------------------------
class InlineNoteTest(_Base):
    """M10: tek-araç modunda hedef varken bağlam şeridinde "Alt adım olarak ekle"."""

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText("attack at dawn")
        _env.pump(20)

    def test_note_visibility(self):
        self.select_tool("Vigenère")
        self.assertTrue(self.w.ctx_note.isHidden(), "hedef yok")
        root = self.add("ROT13")
        self.assertTrue(self.w.ctx_note.isHidden(), "adım modunda yok")
        self.select_tool("Vigenère")
        self.assertFalse(self.w.ctx_note.isHidden())
        self.assertIn("Girdi = kaynak metin", self.w.ctx_note.text())
        self.assertIn("«ROT13» çıktısına", self.w.ctx_note.text())
        self.assertIn("Alt adım olarak ekle", self.w.ctx_note.text())
        self.w.target_root_btn.click()
        self.assertTrue(self.w.ctx_note.isHidden())
        self.assertTrue(root)

    def test_link_comes_first_and_is_keyboard_accessible(self):
        self.add("ROT13")
        self.select_tool("Vigenère")
        txt = self.w.ctx_note.text()
        self.assertTrue(txt.startswith("<a href=\"add-child\""), "dar alanda kesilen bağlantı olmasın")
        flags = self.w.ctx_note.textInteractionFlags()
        self.assertTrue(flags & Qt.LinksAccessibleByKeyboard)
        self.assertTrue(self.w.ctx_note.focusPolicy() & Qt.TabFocus)

    def test_tab_to_note_then_enter_adds_child(self):
        """Tab ile nota gelince bağlantı odaklanır (boş sekme durağı yok); Enter çocuk ekler."""
        self.show()
        root = self.add("ROT13")
        self.select_tool("Vigenère")
        note = self.w.ctx_note
        fired = []
        note.linkActivated.connect(fired.append)
        self.w.search.setFocus()
        _env.pump(20)
        for _ in range(80):
            fw = QApplication.focusWidget()
            if fw is note:
                break
            QTest.keyClick(fw, Qt.Key_Tab)
            _env.pump(5)
        self.assertIs(QApplication.focusWidget(), note, "not Tab zincirinde")
        self.assertEqual(note.selectedText(), "Alt adım olarak ekle", "bağlantı odakta (vurgulu)")
        QTest.keyClick(note, Qt.Key_Return)
        _env.pump(20)
        self.assertEqual(fired, ["add-child"], "tek Enter yeter, tek kez eklenir")
        self.assertEqual(len(root["children"]), 1)
        self.assertEqual(root["children"][0]["op"].name, "Vigenère")
        # Shift+Tab ile geri gelince de bağlantı odaklanır
        self.select_tool("Base64")
        note.setFocus(Qt.BacktabFocusReason)
        _env.pump(20)
        self.assertEqual(note.selectedText(), "Alt adım olarak ekle")
        QTest.keyClick(note, Qt.Key_Enter)
        _env.pump(20)
        self.assertEqual(len(fired), 2)
        # Nottan iki yönde de çıkılır (geri yönde klavye tuzağı yok)
        for key in (Qt.Key_Backtab, Qt.Key_Tab):
            note.setFocus(Qt.TabFocusReason)
            _env.pump(10)
            QTest.keyClick(note, key)
            _env.pump(10)
            self.assertIsNot(QApplication.focusWidget(), note, f"{key}: odak notta takıldı")

    def test_narrow_note_tail_cut_at_word_with_mark(self):
        """Dar alanda bağlantı tam kalır; açıklayıcı kuyruk sözcük sınırında ' …' ile kısalır."""
        self.show()
        self.add("ROT13")
        self.add("Base58 (Bitcoin)", self.w.recipe[0])
        self.select_tool("Vigenère")
        note = self.w.ctx_note
        full = note.plain_text()
        self.assertEqual(full, "Alt adım olarak ekle — bu aracı «Base58 (Bitcoin)» çıktısına "
                               "uygular. Girdi = kaynak metin.")
        fm = note.fontMetrics()
        for width in (fm.horizontalAdvance(full) - 10, 360, 260, 200):
            with self.subTest(width=width):
                note.resize(width, note.height())
                shown = note.shown_text()
                self.assertTrue(shown.startswith("Alt adım olarak ekle"), shown)
                self.assertTrue(shown.endswith(" …"), shown)
                head = shown[:-2]
                self.assertTrue(full.startswith(head), shown)
                self.assertEqual(full[len(head)], " ", "sözcük ortasından kesilmez")
                self.assertFalse(head.endswith(("=", "—")), "yarım ifade kalmaz")
                self.assertLessEqual(fm.horizontalAdvance(shown), note.contentsRect().width())
                self.assertTrue(note.text().endswith("Girdi = kaynak metin."), "text() tam not")
        note.resize(fm.horizontalAdvance(full) + 40, note.height())
        self.assertEqual(note.shown_text(), full)

    def test_no_note_suggesting_tool_on_its_own_step_after_back_to_tool(self):
        root = self.add("ROT13")
        atb = self.add("Atbash", root)
        self.select_node(atb)
        self.w.back_btn.click()
        _env.pump(20)
        self.assertEqual(self.w.mode_badge.text(), "TEK ARAÇ")
        self.assertIs(self.w.recipe_target, atb)
        self.assertTrue(self.w.ctx_note.isHidden(), "Atbash'ı «Atbash» çıktısına uygula önerilmez")
        self.select_tool("Vigenère")
        self.assertFalse(self.w.ctx_note.isHidden(), "başka araçta not yine görünür")
        self.select_tool("Atbash")
        self.assertFalse(self.w.ctx_note.isHidden(), "yalnız 'Tek araca dön'den hemen sonra gizli")

    def test_back_to_tool_note_returns_after_param_change(self):
        root = self.add("ROT13")
        vig = self.add("Vigenère", root)
        self.select_node(vig)
        self.w.back_btn.click()
        _env.pump(20)
        self.assertTrue(self.w.ctx_note.isHidden())
        self.w.params._widgets["key"][1].setText("LEMON")     # farklı anahtarla ikinci Vigenère
        _env.pump(20)
        self.assertFalse(self.w.ctx_note.isHidden())
        self.assertIn("«Vigenère» çıktısına", self.w.ctx_note.text())

    def test_same_tool_as_target_shows_note(self):
        """M10: aynı aracı hedefin çıktısına yeniden uygulamak (ör. iki kez Base64 çöz)."""
        root = self.add("Base64")
        self.select_tool("Base64")
        self.assertIs(self.w.recipe_target, root)
        self.assertFalse(self.w.ctx_note.isHidden())
        self.assertIn("«Base64» çıktısına", self.w.ctx_note.text())
        self.w.ctx_note.linkActivated.emit("add-child")
        _env.pump(20)
        self.assertEqual([n["op"].name for n in root["children"]], ["Base64"])

    def test_link_adds_current_tool_with_current_params_under_target(self):
        root = self.add("ROT13")
        self.select_tool("Vigenère")
        self.w.params._widgets["key"][1].setText("LEMON")
        _env.pump(20)
        self.w.ctx_note.linkActivated.emit("add-child")
        _env.pump(20)
        self.assertEqual(len(self.w.recipe), 1)
        self.assertEqual(len(root["children"]), 1)
        node = root["children"][0]
        self.assertEqual(node["op"].name, "Vigenère")
        self.assertEqual(node["values"]["key"], "LEMON")
        self.assertIs(self.w.current_step, node)
        self.assertEqual(node["result"],
                         self.run_tool("Vigenère", root["result"], key="LEMON"))


# --------------------------------------------------------------------------
class SettingsBackupTest(unittest.TestCase):
    """M1 / K7: ilk açılışta (kayıt geri yüklenmeden önce) bir kez ayar yedeği."""

    def setUp(self):
        from gui.main_window import MainWindow
        self.MW = MainWindow
        _env.qapp()
        _env.reset_state()
        self.path = _env.HOME / "settings_backup.json"
        self.path.unlink(missing_ok=True)
        self.addCleanup(self.path.unlink, missing_ok=True)
        self.addCleanup(_env.reset_state)
        self.windows = []

    def tearDown(self):
        for w in self.windows:
            _env.close_window(w)

    def open(self, fresh=False):
        w = _env.make_window(fresh=fresh)
        self.windows.append(w)
        return w

    def seed(self):
        st = self.MW._settings()
        st.setValue("inputText", "attack at dawn")
        st.setValue("live", True)
        st.setValue("mainSplit", QByteArray(b"\x00\x01binary\xff"))
        st.sync()
        del st

    def test_written_once_with_bytes_as_base64(self):
        self.seed()
        w = self.open()
        self.assertTrue(self.path.exists())
        doc = json.loads(self.path.read_text(encoding="utf-8"))
        from core.version import APP_VERSION
        self.assertEqual(doc["app_version"], APP_VERSION)
        datetime.datetime.fromisoformat(doc["created"])
        keys = doc["keys"]
        self.assertEqual(keys["inputText"], "attack at dawn", "kayıt geri yüklenmeden önceki hali")
        self.assertIn(keys["live"], (True, "true"))
        self.assertEqual(base64.b64decode(keys["mainSplit"]["__bytes__"]), b"\x00\x01binary\xff")
        self.assertNotIn("settingsBackupDone", keys)
        self.assertTrue(self.MW._settings().value("settingsBackupDone", False, type=bool))
        _env.close_window(w)
        self.windows.remove(w)
        self.path.unlink()
        self.open()                                  # ikinci açılış: yeniden yazılmaz
        self.assertFalse(self.path.exists())

    def test_first_install_writes_no_file_but_sets_flag(self):
        self.open(fresh=True)
        self.assertFalse(self.path.exists())
        self.assertTrue(self.MW._settings().value("settingsBackupDone", False, type=bool))

    def test_existing_backup_is_not_overwritten(self):
        self.path.write_text('{"keys": {"eski": 1}}', encoding="utf-8")
        self.seed()
        self.open()
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), {"keys": {"eski": 1}})

    def test_write_failure_does_not_block_startup(self):
        self.seed()
        blocker = _env.HOME / "engel"
        blocker.write_text("x", encoding="utf-8")
        self.addCleanup(blocker.unlink, missing_ok=True)
        with mock.patch.object(self.MW, "_backup_path", return_value=blocker / "y.json"):
            w = self.open()
        self.assertIsNotNone(w.registry)
        self.assertFalse(self.MW._settings().value("settingsBackupDone", False, type=bool),
                         "yazılamadıysa sonraki açılışta yeniden denenir")


if __name__ == "__main__":
    unittest.main()
