"""UX planı Aşama 1 — ana pencere: araç çubuğu, çıktı şeridi, Görünüm menüsü, odak zinciri,
süreli durum iletileri, onaylar, renk rolleri, tek akış penceresi.

Piksel ölçütleri (asgari genişlik, Pano genişliği, esneme) gerçek platformda sınanır:
tests/real/layout_a1.py.
"""
from tests import _env

import ast
import base64
import json
import unittest
from unittest import mock

from PySide6.QtCore import Qt, QByteArray
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QApplication, QComboBox, QDockWidget, QPushButton, QSizePolicy,
                               QToolBar, QToolButton)

DEBOUNCE = 500
SRC = _env.ROOT / "gui" / "main_window.py"
FIXTURE = _env.ROOT / "tests" / "fixtures" / "v1240_state_windows.json"


class _Base(unittest.TestCase):
    def setUp(self):
        self.w = _env.make_window()

    def tearDown(self):
        _env.close_window(self.w)

    def add(self, name, parent=None):
        self.w.current_step = parent
        self.w.recipe_pick.setCurrentText(name)
        self.w._add_picked(as_child=parent is not None)
        _env.pump(20)
        return (parent["children"] if parent else self.w.recipe)[-1]

    def select_node(self, node):
        self.w.recipe_tree.setCurrentItem(self.w._item_for[id(node)])
        _env.pump(20)

    def show(self):
        _env.show_hidden(self.w, 150)
        self.w.activateWindow()
        QApplication.setActiveWindow(self.w)
        _env.pump(50)

    def msg(self):
        return self.w.statusBar().currentMessage()


# --------------------------------------------------------------------------
class RecipeControlsTest(_Base):
    """M1 / M2: reçete seçicisinin asgarisi ve metinli küçük düğmeler."""

    def test_recipe_pick_minimum_does_not_follow_longest_tool_name(self):
        p = self.w.recipe_pick
        self.assertEqual(p.sizeAdjustPolicy(), QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.assertEqual(p.minimumContentsLength(), 12)
        self.assertEqual(p.minimumWidth(), 110)
        longest = max((o.name for o in self.w.registry.all()), key=len)
        self.assertLess(p.minimumSizeHint().width(), p.fontMetrics().horizontalAdvance(longest))

    def test_recipe_buttons_are_text_tool_buttons(self):
        w = self.w
        for b in (w.add_root_btn, w.add_child_btn, w.step_up, w.step_down, w.step_del,
                  w.recipe_run, w.recipe_clear):
            self.assertIsInstance(b, QToolButton)
            self.assertTrue(b.text())
        self.assertEqual(w.recipe_run.text(), "Yenile")
        self.assertEqual(w.recipe_run.toolTip(), "Reçeteyi yeniden hesapla")
        self.assertEqual(w.recipe_clear.text(), "Boşalt…")


# --------------------------------------------------------------------------
class MainToolbarTest(_Base):
    """M3: btn_row yerine ana araç çubuğu; eski adlar korunur."""

    def toolbar(self):
        return self.w.findChild(QToolBar, "mainToolbar")

    def test_order_and_properties(self):
        tb = self.toolbar()
        self.assertIsNotNone(tb)
        self.assertFalse(tb.isMovable())
        acts = tb.actions()
        self.assertIs(acts[0], self.w.act_run)
        self.assertIs(tb.widgetForAction(acts[1]), self.w.live_box, "Yazarken onay kutusu olarak")
        self.assertTrue(acts[2].isSeparator())
        self.assertIs(tb.widgetForAction(acts[3]), self.w.use_global_key)
        self.assertIs(tb.widgetForAction(acts[4]), self.w.global_key)
        # UX planı Aşama 3: genel anahtarın yanında açık araçtaki karşılığı ("bu araçta: …")
        self.assertIs(tb.widgetForAction(acts[5]), self.w.key_info)
        self.assertTrue(acts[6].isSeparator())
        self.assertIs(acts[7], self.w.act_brute)
        self.assertIs(acts[8], self.w.dock.toggleViewAction())
        self.assertEqual(len(acts), 9)
        self.assertGreaterEqual(self.w.global_key.minimumWidth(), 120)
        self.assertEqual(self.w.global_key.sizePolicy().horizontalPolicy(), QSizePolicy.Expanding)

    def test_run_shortcuts(self):
        keys = [k.toString() for k in self.w.act_run.shortcuts()]
        self.assertIn(QKeySequence("Ctrl+Return").toString(), keys)
        self.assertIn(QKeySequence("Ctrl+Enter").toString(), keys)
        self.assertEqual(self.w.act_live.shortcut(), QKeySequence("Ctrl+L"))
        self.assertEqual(self.w.act_brute.shortcut(), QKeySequence("Ctrl+B"))

    def test_live_checkbox_mirrors_action(self):
        from PySide6.QtWidgets import QCheckBox
        box = self.w.live_box
        self.assertIsInstance(box, QCheckBox)
        self.assertEqual(box.text(), self.w.act_live.text())
        box.setChecked(True)
        self.assertTrue(self.w.live_chk.isChecked())
        self.w.live_chk.setChecked(False)
        self.assertFalse(box.isChecked())
        self.w.act_live.trigger()                   # menü / Ctrl+L yolu
        self.assertTrue(box.isChecked())

    def test_toolbar_cannot_be_hidden_from_context_menu(self):
        menu = self.w.createPopupMenu()
        shown = [a.text() for a in menu.actions() if a.isVisible() and not a.isSeparator()]
        self.assertNotIn("Ana araç çubuğu", shown)
        self.assertIn(self.w.dock.toggleViewAction().text(), shown)
        self.assertFalse(self.w.main_toolbar.toggleViewAction().isVisible())

    def test_toolbar_hidden_in_saved_state_comes_back(self):
        # Bu sürümün ara derlemesi araç çubuğunu gizli kaydetmiş olabilir: açılışta görünür
        _env.show_hidden(self.w)
        self.w.main_toolbar.hide()
        _env.close_window(self.w)
        self.w = _env.make_window(fresh=False)
        self.show()
        self.assertTrue(self.w.main_toolbar.isVisible())
        self.assertTrue(self.w.use_global_key.isVisible())

    def test_shortcuts_work_without_the_toolbar(self):
        self.show()
        self.w._select_tool_by_name("ROT13")
        self.w.input.setPlainText("abc")
        self.w.main_toolbar.hide()                  # kısayollar pencere düzeyinde de bağlı
        _env.pump(20)
        self.w.output.clear()
        self.w.input.setFocus()
        _env.pump(20)
        QTest.keyClick(self.w.input, Qt.Key_Return, Qt.ControlModifier)
        _env.pump(20)
        self.assertEqual(self.w.output.toPlainText(), "nop")
        QTest.keyClick(self.w.input, Qt.Key_L, Qt.ControlModifier)
        _env.pump(20)
        self.assertTrue(self.w.live_chk.isChecked())
        self.assertEqual(self.w.input.toPlainText(), "abc")
        self.w.input.clear()
        # UX planı Aşama 4: girdi boşken Tam Brute-Force devre dışı; tuş alana bir şey yazmaz
        self.assertFalse(self.w.act_brute.isEnabled())
        before = self.msg()
        QTest.keyClick(self.w.input, Qt.Key_B, Qt.ControlModifier)
        _env.pump(20)
        self.assertEqual(self.w.input.toPlainText(), "")
        self.assertEqual(self.msg(), before)
        self.assertIsNone(getattr(self.w, "_brute_dlg", None))

    def test_tool_menu_gives_keyboard_path_to_actions(self):
        menus = [a.text() for a in self.w.menuBar().actions()]
        self.assertLess(menus.index("Araç"), menus.index("Görünüm"))
        acts = self.w.tool_menu.actions()
        for a in (self.w.act_run, self.w.act_live, self.w.act_brute):
            self.assertIn(a, acts)
        # UX planı Aşama 4: girdi/çıktı eylemleri Düzen menüsünde
        acts = self.w.edit_menu.actions()
        for a in (self.w.act_swap, self.w.act_pin_out, self.w.act_copy, self.w.act_clear,
                  self.w.act_clear_out):
            self.assertIn(a, acts)

    def test_old_names_live_in_the_toolbar(self):
        tb = self.toolbar()
        self.assertIs(self.w.live_chk, self.w.act_live)
        self.assertTrue(self.w.live_chk.isCheckable())
        self.assertIs(self.w.run_btn, tb.widgetForAction(self.w.act_run))
        self.assertIs(self.w.brute_btn, tb.widgetForAction(self.w.act_brute))
        self.assertEqual(self.w.run_btn.text(), "▶ Çalıştır")
        self.assertEqual(self.w.live_chk.text(), "Yazarken çalıştır")    # UX planı Aşama 3
        self.assertEqual(self.w.brute_btn.text(), "🔨 Tam Brute-Force")

    def test_bottom_button_row_is_gone(self):
        texts = {b.text() for b in self.w.findChildren(QPushButton)}
        for t in ("▶ Çalıştır", "🔨 Tam Brute-Force", "⇅ Çıktıyı girdiye taşı", "⧉ Çıktıyı kopyala"):
            self.assertNotIn(t, texts, "alt düğme satırı kalkmalı")

    def test_run_button_and_live_action_work(self):
        self.w._select_tool_by_name("ROT13")
        self.w.input.setPlainText("Hello")
        self.w.output.clear()
        self.w.run_btn.click()
        self.assertEqual(self.w.output.toPlainText(), "Uryyb")
        self.w.live_chk.setChecked(True)
        self.w.input.setPlainText("World")
        _env.pump(DEBOUNCE)                 # UX planı Aşama 3: yazım durunca (200 ms) çalışır
        self.assertEqual(self.w.output.toPlainText(), "Jbeyq", "Yazarken açıkken çalışır")

    def test_ctrl_enter_runs_the_tool(self):
        self.show()
        self.w._select_tool_by_name("ROT13")
        self.w.input.setPlainText("Hello")
        self.w.output.clear()
        self.w.input.setFocus()
        _env.pump(20)
        QTest.keyClick(self.w.input, Qt.Key_Return, Qt.ControlModifier)
        _env.pump(20)
        self.assertEqual(self.w.output.toPlainText(), "Uryyb")
        self.w.output.clear()
        QTest.keyClick(self.w.input, Qt.Key_Enter, Qt.ControlModifier | Qt.KeypadModifier)
        _env.pump(20)
        self.assertEqual(self.w.output.toPlainText(), "Uryyb")
        self.assertEqual(self.w.input.toPlainText(), "Hello", "kısayol girdiye satır eklememeli")


# --------------------------------------------------------------------------
class OutputStripTest(_Base):
    """M4: çıktı eylemleri çıktının üstündeki şeritte; Spiral düğmesi Parametreler'de."""

    def test_strip_sits_above_output_with_old_names(self):
        bar = self.w.out_bar
        self.assertIsInstance(bar, QToolBar)
        # UX planı Aşama 4: şerit Çıktı bölümünün başlık şeridindedir (çıktının üstünde)
        lay = self.w.output.parentWidget().layout()
        self.assertIs(bar.parentWidget(), self.w.out_box.header)
        self.assertLess(lay.indexOf(self.w.out_box.header), lay.indexOf(self.w.output))
        # UX planı Aşama 2: tek "Temizle" ikiye bölündü — şeritte "Çıktıyı temizle", girdi
        # satırında "Girdiyi temizle" (clear_btn)
        for b in (self.w.swap_btn, self.w.pin_out_btn, self.w.copy_btn, self.w.clear_out_btn):
            self.assertIs(b.parentWidget(), bar)
        # UX planı Aşama 4: çıktı boşken taşı/Pano'ya/kopyala devre dışı, çıktı varken etkin
        self.assertFalse(self.w.copy_btn.isEnabled())
        self.w.input.setPlainText("Hello")
        self.w._select_tool_by_name("ROT13")
        for b in (self.w.swap_btn, self.w.pin_out_btn, self.w.copy_btn, self.w.clear_out_btn):
            self.assertTrue(b.isEnabled())
        self.assertEqual([a.text() for a in bar.actions()],
                         ["Çıktıyı girdiye taşı", "Çıktıyı Pano'ya", "Çıktıyı kopyala",
                          "Çıktıda ara", "₿ Bakiye sorgula", "Satır kaydır", "Çıktıyı temizle"])

    def test_strip_buttons_still_work(self):
        self.w.input.setPlainText("Hello")
        self.w._select_tool_by_name("ROT13")
        self.assertEqual(self.w.output.toPlainText(), "Uryyb")
        self.w.swap_btn.click()
        self.assertEqual(self.w.input.toPlainText(), "Uryyb")
        with mock.patch.object(QApplication, "clipboard") as cb:
            self.w.copy_btn.click()
        cb.return_value.setText.assert_called_once()
        self.w.pin_out_btn.click()
        self.assertIn(self.w.output.toPlainText(), self.w.pinboard.all_texts())
        self.w.clear_btn.click()                    # "Girdiyi temizle"
        self.assertEqual(self.w.input.toPlainText(), "")
        self.w.clear_out_btn.click()                # "Çıktıyı temizle"
        self.assertEqual(self.w.output.toPlainText(), "")

    def test_input_writers_disabled_in_child_node(self):
        self.w.input.setPlainText("Hello")
        root = self.add("ROT13")
        child = self.add("Atbash", root)
        self.select_node(child)
        self.assertFalse(self.w.swap_btn.isEnabled())
        self.assertFalse(self.w.clear_btn.isEnabled())
        self.assertFalse(self.w.act_swap.isEnabled(), "» menüsündeki kopya da kapalı")
        self.assertTrue(self.w.copy_btn.isEnabled())
        self.select_node(root)
        self.assertTrue(self.w.swap_btn.isEnabled())
        self.w.swap_btn.setEnabled(False)           # eski ad: setEnabled çalışır
        self.assertFalse(self.w.swap_btn.isEnabled())

    def test_strip_overflows_into_extension_menu(self):
        _env.show_hidden(self.w)
        bar = self.w.out_bar
        bar.parentWidget().setFixedWidth(160)
        _env.pump(100)
        hidden = [a for a in bar.actions() if not bar.widgetForAction(a).isVisible()]
        self.assertTrue(hidden, "dar alanda eylemler » menüsüne taşmalı")
        ext = [b for b in bar.findChildren(QToolButton) if b.objectName() == "qt_toolbar_ext_button"]
        self.assertTrue(ext and ext[0].isVisible())

    def test_spiral_button_beside_reset(self):
        # UX planı Aşama 4: ikisi de Parametreler şeridinde (şerit eylemleri » menüsüne taşar,
        # pencerenin asgarisini değiştirmez)
        bar = self.w.param_box.header.toolbar
        self.assertIs(self.w.spiral_btn.parentWidget(), bar)
        self.assertIs(self.w.reset_btn.parentWidget(), bar)
        self.assertEqual(bar.actions(), [self.w.act_reset_params, self.w.act_spiral])
        self.w._select_tool_by_name("Spiral kodlama")
        self.assertTrue(self.w.act_spiral.isVisible())
        self.w._select_tool_by_name("ROT13")
        self.assertFalse(self.w.act_spiral.isVisible())


# --------------------------------------------------------------------------
class HiddenMinimumSourcesTest(_Base):
    """M5: başlık/istatistik etiketleri asgari genişlik dayatmaz; tam metin ipucunda."""

    def test_policies_and_tooltips(self):
        for lbl in (self.w.in_stats, self.w.out_stats, self.w.op_title):
            self.assertEqual(lbl.sizePolicy().horizontalPolicy(), QSizePolicy.Ignored)
        self.w.input.setPlainText("attack at dawn")
        self.w._select_tool_by_name("ROT13")
        _env.pump(300)
        for lbl in (self.w.in_stats, self.w.out_stats, self.w.op_title):
            self.assertTrue(lbl.text())
            self.assertEqual(lbl.toolTip(), lbl.text())
        self.assertIn("14 karakter", self.w.in_stats.toolTip())
        root = self.add("Atbash")
        self.select_node(root)
        self.assertEqual(self.w.op_title.toolTip(), "Reçete › Atbash")

    def test_narrow_stats_show_whole_parts_only(self):
        # UX planı Aşama 4: istatistik şeritteki StatsLabel'da; dar alanda kısa biçim
        # ("611 kr · 19 benzersiz"), sayı hiçbir zaman ortadan kesilmez; tam satır ipucunda
        self.show()                                 # yeniden boyut olayı görünür etikette gelir
        self.w.input.setPlainText("attack at dawn " * 40 + "\n1234567890")
        _env.pump(300)
        lbl = self.w.in_stats
        full = lbl.text()
        self.assertGreater(len(full.split("  ·  ")), 5)
        self.assertEqual(lbl.toolTip(), full)
        allowed = {full, lbl.short_text(), lbl.short_text().split(" · ")[0], ""}
        self.assertEqual(lbl.short_text(), "611 kr · 19 benzersiz")
        lbl.resize(lbl.fontMetrics().horizontalAdvance(full) + 20, lbl.height())
        self.assertEqual(lbl.shown_text(), full, "geniş alanda tam satır")
        for width in (400, 120, 60, 10):
            lbl.resize(width, lbl.height())
            shown = lbl.shown_text()
            self.assertIn(shown, allowed, "parça ortadan kesilmez")
            self.assertLessEqual(lbl.fontMetrics().horizontalAdvance(shown),
                                 lbl.contentsRect().width())
            self.assertEqual(lbl.text(), full, "text() ve ipucu tam metni taşır")
            self.assertEqual(lbl.toolTip(), full)

    def test_description_is_at_most_two_lines(self):
        # UX planı Aşama 2: açıklama tek satır (iki satır sınırını da karşılar)
        self.show()
        self.w._select_tool_by_name("★ Otomatik analiz (Magic)")
        d = self.w.op_desc
        full = self.w.current_op.description
        self.assertEqual(d.text(), full)
        self.assertEqual(d.toolTip(), full)
        d.resize(420, d.height())
        shown = d.shown_text()
        self.assertTrue(shown.endswith(" …"))
        self.assertTrue(full.startswith(shown[:-2]))
        fm = d.fontMetrics()
        r = fm.boundingRect(0, 0, d.contentsRect().width(), 10000, int(Qt.TextWordWrap), shown)
        self.assertLessEqual(r.height(), 2 * fm.lineSpacing())
        d.resize(4000, d.height())
        self.assertEqual(d.shown_text(), full)

    def test_tool_items_have_full_name_tooltips(self):
        self.w.view_switch.set_view("all")          # UX planı Aşama 7: kategoriler Tümü'nde
        it = self.w.tree.topLevelItem(0).child(0)
        name = it.data(0, Qt.UserRole)
        op = self.w.registry.get(name)
        self.assertTrue(it.toolTip(0).startswith(name))
        if op.description:
            self.assertIn(op.description.strip(), it.toolTip(0))
        cat = self.w.tree.topLevelItem(self.w.tree.topLevelItemCount() - 1)
        for j in range(cat.childCount()):
            self.assertTrue(cat.child(j).toolTip(0).startswith(cat.child(j).data(0, Qt.UserRole)))

    def test_stats_use_theme_size_and_color(self):
        from gui import theme
        # UX planı Aşama 4: StatsLabel yazı boyunu fontla, rengi tema rolüyle verir
        self.assertEqual(self.w.in_stats.font().pixelSize(), theme.STATS_PX)
        self.assertIn(theme.css("muted"), self.w.in_stats.styleSheet())


# --------------------------------------------------------------------------
class ViewMenuTest(_Base):
    """M6 / K9: Görünüm menüsü — Pano (F9), araç listesini daralt (F7), yerleşimi sıfırla."""

    def test_menu_order_and_items(self):
        menus = [a.text() for a in self.w.menuBar().actions()]
        self.assertLess(menus.index("Görünüm"), menus.index("Yardım"))
        acts = [a for a in self.w.view_menu.actions() if not a.isSeparator()]
        self.assertEqual(acts[0], self.w.dock.toggleViewAction())
        self.assertEqual(self.w.dock.toggleViewAction().shortcut(), QKeySequence("F9"))
        self.assertEqual(self.w.act_collapse_tools.shortcut(), QKeySequence("F7"))
        self.assertTrue(self.w.act_collapse_tools.isCheckable())
        self.assertIn(self.w.act_reset_layout, acts)
        self.assertTrue(self.w.dock.features() & QDockWidget.DockWidgetClosable)

    def test_default_left_ratio_is_2_to_3(self):
        _env.show_hidden(self.w)
        a, b = self.w.left_split.sizes()
        self.assertAlmostEqual(a / (a + b), 0.4, delta=0.03)

    def test_f9_toggles_pinboard(self):
        self.show()
        self.assertTrue(self.w.dock.isVisible())
        QTest.keyClick(self.w, Qt.Key_F9)
        _env.pump(30)
        self.assertFalse(self.w.dock.isVisible())
        QTest.keyClick(self.w, Qt.Key_F9)
        _env.pump(30)
        self.assertTrue(self.w.dock.isVisible())

    def test_f7_collapses_and_restores_tool_list(self):
        self.show()
        before = self.w.left_split.sizes()
        self.assertGreater(before[0], 0)
        QTest.keyClick(self.w, Qt.Key_F7)
        _env.pump(30)
        self.assertTrue(self.w.act_collapse_tools.isChecked())
        self.assertEqual(self.w.left_split.sizes()[0], 0)
        self.assertEqual(sum(self.w.left_split.sizes()), sum(before))
        QTest.keyClick(self.w, Qt.Key_F7)
        _env.pump(30)
        self.assertFalse(self.w.act_collapse_tools.isChecked())
        after = self.w.left_split.sizes()
        self.assertLessEqual(abs(after[0] - before[0]), 2, (before, after))

    def test_reset_layout_brings_back_pinboard_and_toolbar(self):
        self.show()
        self.w.resize(1280, 800)
        _env.pump(50)
        self.w.dock.close()
        self.w.main_toolbar.hide()
        self.w.act_collapse_tools.setChecked(True)
        _env.pump(30)
        self.assertFalse(self.w.dock.isVisible())
        self.w.act_reset_layout.trigger()
        _env.pump(50)
        self.assertTrue(self.w.dock.isVisible())
        self.assertEqual(self.w.dockWidgetArea(self.w.dock), Qt.RightDockWidgetArea)
        self.assertTrue(self.w.main_toolbar.isVisible())
        self.assertFalse(self.w.act_collapse_tools.isChecked())
        a, b = self.w.left_split.sizes()
        self.assertAlmostEqual(a / (a + b), 0.4, delta=0.03)
        self.assertEqual(self.w.main_split.sizes()[0], self.w._LEFT_W)

    def test_manual_split_drag_keeps_collapse_action_in_sync(self):
        self.show()
        QTest.keyClick(self.w, Qt.Key_F7)
        _env.pump(30)
        self.assertTrue(self.w.act_collapse_tools.isChecked())
        self.w.left_split.setSizes([200, 400])      # ayırıcıyı elle sürüklemeye denk
        self.w.left_split.splitterMoved.emit(200, 1)
        self.assertFalse(self.w.act_collapse_tools.isChecked(), "liste açıkken ✓ kalmamalı")
        QTest.keyClick(self.w, Qt.Key_F7)
        _env.pump(30)
        self.assertEqual(self.w.left_split.sizes()[0], 0, "tek F7 daraltır")
        self.w.left_split.setSizes([0, 600])        # elle sonuna dek sürüklendi
        self.w.left_split.setSizes([150, 450])
        self.w.left_split.setSizes([0, 600])
        self.w.left_split.splitterMoved.emit(0, 1)
        self.assertTrue(self.w.act_collapse_tools.isChecked())

    def test_default_state_is_taken_before_restore(self):
        # Pano sola / yüzen konuma taşınıp kaydedilse de "Yerleşimi sıfırla" sağa döndürür
        for move in ("left", "float"):
            with self.subTest(move=move):
                _env.close_window(self.w)
                self.w = _env.make_window()
                self.show()
                if move == "left":
                    self.w.addDockWidget(Qt.LeftDockWidgetArea, self.w.dock)
                else:
                    self.w.dock.setFloating(True)
                _env.pump(30)
                _env.close_window(self.w)
                self.w = _env.make_window(fresh=False)
                self.show()
                if move == "left":
                    self.assertEqual(self.w.dockWidgetArea(self.w.dock), Qt.LeftDockWidgetArea)
                else:
                    self.assertTrue(self.w.dock.isFloating())
                self.w._reset_layout()
                _env.pump(50)
                self.assertEqual(self.w.dockWidgetArea(self.w.dock), Qt.RightDockWidgetArea)
                self.assertFalse(self.w.dock.isFloating())
                self.assertTrue(self.w.dock.isVisible())

    def test_closed_pinboard_is_saved_visible_for_older_versions(self):
        # Kapatılan Pano windowState'e görünür yazılır; gizliliği yeni 'pinboardHidden'
        # anahtarındadır. Anahtarı bilmeyen eski sürüm Pano'yu açık gösterir.
        from gui.main_window import MainWindow
        self.show()
        self.w.dock.close()
        _env.pump(20)
        _env.close_window(self.w)
        st = MainWindow._settings()
        self.assertTrue(st.value("pinboardHidden", False, type=bool))
        raw = st.value("windowState")
        self.w = _env.make_window(fresh=False)
        self.show()
        self.assertFalse(self.w.dock.isVisible(), "bu sürüm kapalı Pano'yu kapalı açar")
        self.assertFalse(self.w.dock.toggleViewAction().isChecked())
        old = _env.make_window()                    # eski sürüm: yalnız restoreState
        try:
            self.assertTrue(old.restoreState(raw))
            _env.show_hidden(old, 100)
            self.assertTrue(old.dock.isVisible())
            self.assertEqual(old.dockWidgetArea(old.dock), Qt.RightDockWidgetArea)
        finally:
            _env.close_window(old)

    def test_pinboard_flag_ignored_after_older_version_saved_state(self):
        # Pano bu sürümde kapatıldı; ardından eski sürüm (bayrağı bilmez, Pano orada açık)
        # windowState'i yeniden yazdı, 'pinboardHidden' ise true kaldı. Bayrak o kayda ait
        # olmadığından bu sürüm Pano'yu AÇIK göstermeli.
        from gui.main_window import MainWindow
        self.show()
        self.w.dock.close()
        _env.pump(20)
        _env.close_window(self.w)
        st = MainWindow._settings()
        self.assertTrue(st.value("pinboardHidden", False, type=bool))
        self.assertTrue(st.value("pinboardHiddenState", "", type=str))
        fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
        st.setValue("windowState", QByteArray(base64.b64decode(fx["bytes"]["windowState"])))
        st.sync()
        del st
        self.w = _env.make_window(fresh=False)
        self.show()
        self.assertTrue(self.w.dock.isVisible(), "eski sürümün kaydında Pano açıktı")
        self.assertTrue(self.w.dock.toggleViewAction().isChecked())
        self.assertEqual(self.w.dockWidgetArea(self.w.dock), Qt.RightDockWidgetArea)

    def test_pinboard_flag_without_state_digest_is_ignored(self):
        # Özeti olmayan bayrak hangi kayda ait olduğu bilinmediğinden uygulanmaz.
        from gui.main_window import MainWindow
        self.show()
        self.w.dock.close()
        _env.pump(20)
        _env.close_window(self.w)
        st = MainWindow._settings()
        st.remove("pinboardHiddenState")
        st.sync()
        del st
        self.w = _env.make_window(fresh=False)
        self.show()
        self.assertTrue(self.w.dock.isVisible())

    def test_open_pinboard_is_not_flagged_hidden(self):
        from gui.main_window import MainWindow
        self.show()
        _env.close_window(self.w)
        self.assertFalse(MainWindow._settings().value("pinboardHidden", True, type=bool))
        self.w = _env.make_window(fresh=False)
        self.show()
        self.assertTrue(self.w.dock.isVisible())

    def test_reset_after_restart_with_closed_pinboard(self):
        # Varsayılan durum kayıt geri yüklenmeden ÖNCE alınır: Pano kapalı kaydedilse de geri gelir
        self.w.dock.close()
        _env.close_window(self.w)
        self.w = _env.make_window(fresh=False)
        self.show()
        self.assertFalse(self.w.dock.isVisible(), "kapalı Pano kapalı açılır")
        self.w._reset_layout()
        _env.pump(50)
        self.assertTrue(self.w.dock.isVisible())


# --------------------------------------------------------------------------
class FirstStartAndStretchTest(_Base):
    """M7 / M8: ilk açılış boyutu, sol sütunun esnememesi, eski kayıtla uyum."""

    def test_first_start_uses_90_percent_of_screen(self):
        area = self.w.screen().availableGeometry()
        self.assertEqual(self.w.width(), int(area.width() * 0.9))
        self.assertEqual(self.w.height(), int(area.height() * 0.9))

    def test_saved_geometry_is_restored(self):
        self.w.resize(700, 520)                     # offscreen ekranı 800×600: içine sığan boyut
        _env.close_window(self.w)
        self.w = _env.make_window(fresh=False)
        self.assertEqual((self.w.width(), self.w.height()), (700, 520))

    def test_left_column_does_not_stretch(self):
        self.assertEqual(self.w.main_split.widget(0).sizePolicy().horizontalStretch(), 0)
        self.assertEqual(self.w.main_split.widget(1).sizePolicy().horizontalStretch(), 1)

    def test_old_window_state_loads_and_toolbar_is_visible(self):
        fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
        old = QByteArray(base64.b64decode(fx["bytes"]["windowState"]))
        self.assertTrue(self.w.restoreState(old), "saveState sürümü değişmemeli")
        self.show()
        self.assertTrue(self.w.main_toolbar.isVisible())
        self.assertEqual(self.w.dockWidgetArea(self.w.dock), Qt.RightDockWidgetArea)

    def test_new_state_round_trips(self):
        _env.show_hidden(self.w)
        self.w.main_toolbar.hide()
        state = self.w.saveState()
        self.w.main_toolbar.show()
        self.assertTrue(self.w.restoreState(state))
        _env.pump(20)
        self.assertFalse(self.w.main_toolbar.isVisible())


# --------------------------------------------------------------------------
class FocusChainTest(_Base):
    """M9 / K5: Tab zinciri kısa; girdiden sonra ilk parametre alanı gelir."""

    def tab_stops(self, start, limit=300):
        start.setFocus()
        _env.pump(10)
        stops = [QApplication.focusWidget()]
        for _ in range(limit):
            QTest.keyClick(QApplication.focusWidget(), Qt.Key_Tab)
            cur = QApplication.focusWidget()
            if cur is stops[0]:
                break
            stops.append(cur)
        return stops

    def test_plus_buttons_take_no_focus(self):
        # UX planı Aşama 7: '+' çizilir (PlusDelegate); satırda odak alan düğme yoktur
        from PySide6.QtWidgets import QPushButton
        self.assertEqual(self.w.tree.findChildren(QPushButton), [])
        it = self.w.tree.topLevelItem(0)
        self.assertIsNone(self.w.tree.itemWidget(it, 1))
        self.assertTrue(self.w.input.tabChangesFocus())

    def test_chain_is_short_and_input_leads_to_first_param(self):
        self.show()
        self.w._select_tool_by_name("Vigenère")
        _env.pump(30)
        first_field = next(iter(self.w.params._widgets.values()))
        self.assertEqual(first_field[0].label, "Yön")
        stops = self.tab_stops(self.w.input)
        self.assertIs(stops[0], self.w.input)
        self.assertIs(stops[1], first_field[1], "girdiden sonra ilk parametre alanı (Yön)")
        self.assertLessEqual(len(stops), 45, [type(s).__name__ for s in stops])
        fields = [w for _p, w in self.w.params._widgets.values()]
        pos = [stops.index(f) for f in fields if f in stops]
        self.assertEqual(pos, sorted(pos), "parametre alanları form sırasıyla")
        self.assertEqual(stops[pos[-1] + 1], self.w.output, "son parametreden sonra çıktı")
        self.assertEqual(self.w.input.toPlainText(), "", "Tab girdiye sekme yazmamalı")

    def test_every_tool_chain_is_short_and_never_traps_tab(self):
        # Çok satırlı parametre alanı (RSA 'PEM anahtar') Tab'ı sekme olarak yutmamalı
        from PySide6.QtWidgets import QPlainTextEdit, QScrollArea, QTextEdit
        self.show()
        for op in self.w.registry.all():
            self.w._select_tool_by_name(op.name)
            _env.pump(2)
            before = {n: v for n, v in self.w.params.values().items()}
            stops = self.tab_stops(self.w.input, limit=60)
            with self.subTest(tool=op.name):
                self.assertLessEqual(len(stops), 45, [type(s).__name__ for s in stops])
                # UX planı Aşama 5: etkisiz (gizli) satırların alanları durak değildir
                fields = [self.w._focus_target(w) for _p, w in self.w.params._widgets.values()
                          if not w.isHidden()]
                fields = [f for f in fields if f is not None]
                self.assertIs(stops[1], fields[0] if fields else self.w.output)
                if fields:
                    i = stops.index(fields[-1])
                    self.assertIs(stops[i + 1], self.w.output, "son parametreden sonra çıktı")
                self.assertEqual(self.w.params.values(), before, "Tab parametreye sekme yazmamalı")
                self.assertEqual(self.w.input.toPlainText(), "")
                for f in fields:
                    if isinstance(f, (QPlainTextEdit, QTextEdit)):
                        self.assertTrue(f.tabChangesFocus())
                # Görünmeyen durak yok: kaydırma alanları yalnız metin alanıysa odak alır
                bare = [s for s in stops if isinstance(s, QScrollArea)]
                self.assertEqual(bare, [], "ana penceredeki kaydırma alanı Tab durağı olmamalı")

    def test_param_buttons_come_before_input_not_after_output(self):
        # UX planı Aşama 4: Sıfırla / Spiral görünüm şerit düğmesidir (Tab durağı değil);
        # klavye yolu Araç menüsü. Çıktıdan sonra yukarı dönen durak yok.
        self.show()
        self.w._select_tool_by_name("Spiral kodlama")
        _env.pump(20)
        stops = self.tab_stops(self.w.input)
        self.assertEqual(self.w.param_scroll.focusPolicy(), Qt.NoFocus)
        self.assertNotIn(self.w.param_scroll, stops)
        self.assertNotIn(self.w.reset_btn, stops)
        self.assertNotIn(self.w.spiral_btn, stops)
        for a in (self.w.act_reset_params, self.w.act_spiral):
            self.assertIn(a, self.w.tool_menu.actions())

    def test_chain_follows_node_selection(self):
        self.show()
        self.w.input.setPlainText("attack at dawn")
        node = self.add("Vigenère")
        self.select_node(node)
        stops = self.tab_stops(self.w.input)
        first = next(iter(self.w.params._widgets.values()))[1]
        self.assertIs(stops[1], first)


# --------------------------------------------------------------------------
class TimedMessagesTest(_Base):
    """M10 / K6 / K7: tüm iletiler süreli; reçete iletisi içerikli ve araç iletisini ezmez."""

    def test_say_expires(self):
        self.w._say("x")
        self.assertEqual(self.msg(), "x")
        _env.pump(4600)
        self.assertEqual(self.msg(), "")

    def test_kinds_have_durations(self):
        sb = self.w.statusBar()
        with mock.patch.object(sb, "showMessage") as sm:
            self.w._say("a")
            self.w._say("b", "warn")
            self.w._say("c", "err")
            self.w._say("d", ms=1234)
        self.assertEqual([c.args for c in sm.call_args_list],
                         [("a", 4000), ("b", 6000), ("c", 8000), ("d", 1234)])

    def test_source_has_no_show_message_outside_say(self):
        tree = ast.parse(SRC.read_text(encoding="utf-8"))
        owners = []
        for fn in ast.walk(tree):
            if isinstance(fn, ast.FunctionDef):
                for node in ast.walk(fn):
                    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                            and node.func.attr == "showMessage"):
                        owners.append(fn.name)
        self.assertEqual(owners, ["_say"])
        self.assertEqual(SRC.read_text(encoding="utf-8").count("showMessage("), 1)

    def test_typing_does_not_overwrite_tool_message(self):
        self.w.live_chk.setChecked(True)
        self.w.input.setPlainText("Hello")
        self.add("Atbash")
        self.add("ROT13")
        self.w._select_tool_by_name("ROT13")
        self.w.input.setPlainText("World")
        _env.pump(DEBOUNCE)
        self.assertEqual(self.msg(), "✔ ROT13 · 5 karakter")
        self.assertEqual(self.w.recipe[0]["result"], "Dliow", "reçete yine tazelenir")

    def test_recipe_action_message_has_counts(self):
        self.w.input.setPlainText("Hello")
        root = self.add("ROT13")
        self.add("Atbash", root)
        self.add("MD5")
        self.assertEqual(self.msg(), "Eklendi: MD5 · Reçete: 3 adım")
        self.w._exit_node_mode()
        self.w.recipe_run.click()
        self.assertEqual(self.msg(), "Reçete: 3 adım")
        bad = self.add("Base64", root)              # 'Uryyb' geçersiz base64
        self.assertEqual(self.msg(), "Eklendi: Base64 (→ ROT13 dalı) · Reçete: 4 adım · 1 hatalı "
                                     "(ilk: Base64)")
        self.add("SHA-256", bad)
        self.assertTrue(bad["error"])
        self.select_node(root)
        self.assertEqual(self.msg(), "Reçete: 5 adım · 1 hatalı (ilk: Base64)")

    def test_pinboard_warning_still_wins_over_automatic_update(self):
        self.w.pinboard.storage_problem.emit("Pano kaydedilemedi: deneme")
        warn = self.msg()
        self.w._on_up_to_date("1.0.0")
        self.assertEqual(self.msg(), warn)


# --------------------------------------------------------------------------
class ConfirmTest(_Base):
    """M11 / K8: toplu silmeler yalnız kullanıcı yolunda onay ister."""

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText("Hello")
        self.root = self.add("ROT13")
        self.child = self.add("Atbash", self.root)
        self.grand = self.add("MD5", self.child)
        self.other = self.add("Base64")

    def ask(self, answer):
        from PySide6.QtWidgets import QMessageBox
        return mock.patch.object(QMessageBox, "question", return_value=answer)

    def test_clear_button_no_keeps_recipe(self):
        from PySide6.QtWidgets import QMessageBox
        with self.ask(QMessageBox.No) as q:
            self.w.recipe_clear.click()
        self.assertEqual(q.call_count, 1)
        self.assertIn("Reçetedeki 4 adım silinsin mi?", q.call_args.args[2])
        self.assertEqual(q.call_args.args[4], QMessageBox.No, "varsayılan Hayır")
        self.assertEqual(len(self.w.recipe), 2)

    def test_clear_button_yes_clears(self):
        from PySide6.QtWidgets import QMessageBox
        with self.ask(QMessageBox.Yes):
            self.w.recipe_clear.click()
        self.assertEqual(self.w.recipe, [])
        self.assertEqual(self.msg(), "Reçete boşaltıldı", "düğmeyle aynı fiil")

    def test_clear_button_on_empty_recipe_does_not_ask(self):
        from PySide6.QtWidgets import QMessageBox
        self.w._recipe_clear()
        with self.ask(QMessageBox.No) as q:
            self.w.recipe_clear.click()
        self.assertEqual(q.call_count, 0)

    def test_delete_button_with_subtree_asks(self):
        # UX planı Aşama 6b: "Dalıyla sil…" (Shift+Del) sorar; "Sil" (Del) yalnız adımı siler
        from PySide6.QtWidgets import QMessageBox
        self.select_node(self.root)
        with self.ask(QMessageBox.No) as q:
            self.w.act_step_del_branch.trigger()
        self.assertEqual(q.call_count, 1)
        self.assertIn("«ROT13» ve altındaki 2 adım silinecek", q.call_args.args[2])
        self.assertIn(self.root, self.w.recipe)
        self.select_node(self.root)
        with self.ask(QMessageBox.Yes):
            self.w.act_step_del_branch.trigger()
        self.assertNotIn(self.root, self.w.recipe)

    def test_delete_leaf_does_not_ask(self):
        from PySide6.QtWidgets import QMessageBox
        self.select_node(self.grand)
        with self.ask(QMessageBox.No) as q:
            self.w.step_del.click()
        self.assertEqual(q.call_count, 0)
        self.assertEqual(self.child["children"], [])

    def test_context_menu_delete_asks(self):
        import gui.main_window as mw
        from PySide6.QtWidgets import QMessageBox
        menus = []

        class FakeMenu(mw.QMenu):
            def exec(self, *a, **k):
                menus.append(self)

        pos = self.w.recipe_tree.visualItemRect(self.w._item_for[id(self.root)]).center()
        with mock.patch.object(mw, "QMenu", FakeMenu):
            self.w._recipe_menu(pos)
        self.assertEqual(len(menus), 1)
        act = next(a for a in menus[0].actions() if a.text().startswith("Dalıyla sil"))
        with self.ask(QMessageBox.No) as q:
            act.trigger()
        self.assertEqual(q.call_count, 1)
        self.assertIn(self.root, self.w.recipe)

    def test_programmatic_calls_never_ask(self):
        from PySide6.QtWidgets import QMessageBox
        with self.ask(QMessageBox.No) as q:
            self.select_node(self.root)
            self.w._step_remove()
            self.w._recipe_clear()
        self.assertEqual(q.call_count, 0)
        self.assertEqual(self.w.recipe, [])


# --------------------------------------------------------------------------
class ThemeColorsTest(_Base):
    """M12: sabit renk yok; tema değişince stil sayfaları yeniden uygulanır."""

    def test_no_hard_coded_colors_in_source(self):
        import re
        src = SRC.read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?\b(?=[;\"' ])", src), [])

    def test_theme_change_repaints(self):
        from gui import theme
        light = theme.css("muted", dark=False)
        dark = theme.css("muted", dark=True)
        self.w._on_update_available("9.9.9", "https://example.org/r")
        with mock.patch.object(theme, "is_dark", return_value=True):
            theme.notifier().changed.emit()
            self.assertIn(dark, self.w.count_lbl.styleSheet())
            self.assertIn(dark, self.w.op_desc.styleSheet())
            self.assertIn(dark, self.w.out_stats.styleSheet())
            self.assertIn(theme.css("err", dark=True), self.w._update_label.text())
        with mock.patch.object(theme, "is_dark", return_value=False):
            theme.notifier().changed.emit()
            self.assertIn(light, self.w.in_stats.styleSheet())
            self.assertIn(theme.css("err", dark=False), self.w._update_label.text())


# --------------------------------------------------------------------------
class SingleFlowWindowTest(_Base):
    """M13 / K10: tek akış penceresi yeniden kullanılır; kapatılınca çökme yok."""

    def flows(self):
        from gui.flow import FlowDialog
        return self.w.findChildren(FlowDialog)

    def test_second_call_reuses_the_window(self):
        self.w._open_flow([("ROT13", "—", "Uryyb")], "Hello")
        first = self.w._flow_dlg
        self.w._open_flow([("Atbash", "—", "Svool")], "Hello")
        _env.pump(20)
        self.assertIs(self.w._flow_dlg, first)
        self.assertEqual(len(self.flows()), 1)
        text = first.view.toPlainText()
        self.assertIn("Atbash", text)
        self.assertIn("Svool", text)
        self.assertNotIn("Uryyb", text)

    def test_reopen_after_close_does_not_crash(self):
        self.w._open_flow([("ROT13", "—", "Uryyb")], "Hello")
        self.w._flow_dlg.close()
        _env.pump(30)                               # WA_DeleteOnClose → silinir
        self.assertIsNone(self.w._flow_dlg)
        self.w._open_flow([("Atbash", "—", "Svool")], "Hello")
        _env.pump(20)
        self.assertEqual(len(self.flows()), 1)
        self.assertTrue(self.w._flow_dlg.isVisible())
        self.assertIn("Svool", self.w._flow_dlg.view.toPlainText())

    def test_close_then_reopen_before_deletion(self):
        # Kapatılmış ama henüz silinmemiş pencere yeniden kullanılmaz (sonra silinecektir)
        self.w._open_flow([("ROT13", "—", "Uryyb")], "Hello")
        old = self.w._flow_dlg
        old.close()
        self.w._open_flow([("Atbash", "—", "Svool")], "Hello")
        self.assertIsNot(self.w._flow_dlg, old)
        _env.pump(30)
        self.assertEqual(len(self.flows()), 1)
        self.assertTrue(self.w._flow_dlg.isVisible())


# --------------------------------------------------------------------------
class OldNamesClickableTest(_Base):
    """K11: test altyapısının ve kullanıcının alıştığı adlar çözülür ve tıklanabilir."""

    #: v1.28.0: girdi boşken girdi dönüşümleri ve "Girdiyi temizle" kapalıdır; bu yüzden girdiyi
    #: boşaltan "Girdiyi temizle" en sonda tıklanır
    NAMES = ("run_btn", "brute_btn", "swap_btn", "pin_out_btn", "copy_btn",
             "clear_out_btn", "recipe_run", "recipe_clear",
             "add_root_btn", "add_child_btn", "to_upper_btn", "to_lower_btn", "strip_ws_btn",
             "pin_in_btn", "reset_btn", "target_root_btn", "clear_btn")
    #: UX planı Aşama 4: yalnız adım seçiliyken etkin (tek yerden etkinlik: _refresh_actions)
    STEP_NAMES = ("step_up", "step_down", "step_dup", "step_del")

    def test_names_resolve_and_click(self):
        from PySide6.QtWidgets import QMessageBox
        # UX planı Aşama 2: "⤷ Alt dal" ekleme hedefi yokken kapalıdır; "Kaynağa git",
        # "Tek araca dön" ve "kök yap" yalnız ilgili modda görünür — hepsi o moda getirilir.
        self.w.input.setPlainText("Hello")
        self.w._add_to_recipe("ROT13", as_child=False)
        self.w._add_to_recipe("Atbash", as_child=True)
        _env.pump(20)
        self.assertTrue(self.w.act_goto_src.isVisible())
        self.assertFalse(self.w.back_btn.isHidden())
        for n in ("goto_src_btn", "back_btn"):     # yalnız adım modunda görünenler
            b = getattr(self.w, n)
            self.assertTrue(callable(getattr(b, "click", None)), n)
            self.assertTrue(b.isEnabled(), n)
            b.click()
            _env.pump(5)
        self.assertIsNone(self.w.current_step, "kök adım → Tek araca dön")
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            self.w._select_step(self.w.recipe[0])
            for n in self.STEP_NAMES:
                b = getattr(self.w, n)
                self.assertTrue(b.isEnabled(), n)
                b.click()
                _env.pump(5)
        # "Spiral görünüm" yalnız Spiral kodlamada görünür ve etkindir
        self.w._select_tool_by_name("Spiral kodlama")
        self.assertTrue(self.w.spiral_btn.isEnabled())
        self.w._select_tool_by_name("ROT13")
        self.assertFalse(self.w.spiral_btn.isEnabled())
        # v1.28.0: parametresiz araçta "Sıfırla" kapalıdır; parametreli araçla sınanır
        self.assertFalse(self.w.reset_btn.isEnabled())
        # "Sil" (Del) çoğaltılan adımı sildi: ekleme hedefi yeniden bir adım olsun
        self.w._select_step(self.w.recipe[0])
        self.w._select_tool_by_name("Caesar / ROT-N")
        self.assertFalse(self.w.target_root_btn.isHidden())
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.No), \
                mock.patch.object(QApplication, "clipboard"):
            for n in self.NAMES:
                b = getattr(self.w, n)
                self.assertTrue(callable(getattr(b, "click", None)), n)
                self.assertTrue(b.isEnabled(), n)
                b.click()                           # boş girdi/reçete: yalnız ileti
                _env.pump(5)
        self.assertTrue(self.w.live_chk.isCheckable())
        self.w.live_chk.setChecked(True)
        self.assertTrue(self.w.live_chk.isChecked())

    def test_brute_button_without_input_is_disabled(self):
        # UX planı Aşama 4: girdi boşken Tam Brute-Force devre dışı (eskiden yalnız uyarırdı)
        self.assertFalse(self.w.brute_btn.isEnabled())
        self.w.brute_btn.click()
        self.assertIsNone(getattr(self.w, "_brute_dlg", None))
        self.w._run_brute()                         # doğrudan çağrı yine yalnız uyarır
        self.assertIn("Önce girdi", self.msg())
        self.assertIsNone(getattr(self.w, "_brute_dlg", None))


if __name__ == "__main__":
    unittest.main()
