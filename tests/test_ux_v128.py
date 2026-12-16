"""UX planı Aşama 3 + 4 + 5 (v1.28.0) — ana pencere kabul senaryoları.

A3: genel anahtar bağı (tek çözümleyici, bağ düğümde / 'keyUnlinked'), hata bandı ve '[HATA]'
köprüsü, reçetede hata görünümü, "Yazarken çalıştır" ve bayat çıktı rozeti, gecikmeler.
A4: eylem kataloğu, tek yerden etkinlik, menüler, başlık şeritleri, çıktıda ara / satır kaydır,
seçim farkındalığı, boş durum, birincil eylem.
A5: etkisiz alanların gizlenmesi, içerik kadar parametre yüksekliği, bölme kaydı göçü, araç başına
son parametreler, hatalı alan işareti. Güvenlik ağı: motor sarmalayıcıları.

Kısayol matrisi: tests/test_shortcuts.py. Piksel ölçütleri: tests/real/layout_v128.py.
"""
from tests import _env

import base64
import json
import unittest
from unittest import mock

from PySide6.QtCore import Qt, QByteArray
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QGroupBox, QMessageBox, QTextEdit, QToolButton

DEBOUNCE = 500
TEXT = "ATTACKATDAWN"
FIXTURE = _env.ROOT / "tests" / "fixtures" / "v1240_state_windows.json"


class _Base(unittest.TestCase):
    def setUp(self):
        self.w = _env.make_window()

    def tearDown(self):
        _env.close_window(self.w)

    def tool(self, name, text, **over):
        """Aracı doğrudan (GUI'siz) çalıştırır: beklenen değer üretmek için."""
        op = self.w.registry.get(name)
        vals = self.w._default_values(op)
        vals.update(over)
        return op.run(text, vals)

    def add(self, name, parent=None):
        self.w.current_step = parent
        self.w.recipe_pick.setCurrentText(name)
        self.w._add_picked(as_child=parent is not None)
        _env.pump(20)
        return (parent["children"] if parent else self.w.recipe)[-1]

    def select_node(self, node):
        self.w.recipe_tree.setCurrentItem(self.w._item_for[id(node)])
        _env.pump(20)

    def field(self, name):
        return self.w.params._widgets[name][1]

    def show(self):
        _env.show_hidden(self.w, 150)
        self.w.activateWindow()
        QApplication.setActiveWindow(self.w)
        _env.pump(50)

    def global_key(self, key, on=True):
        self.w.use_global_key.setChecked(on)
        self.w.global_key.setText(key)
        _env.pump(20)

    def item(self, node):
        return self.w._item_for[id(node)]


# ============================================================== Aşama 3
class GlobalKeyLinkTest(_Base):
    """A3: genel anahtar bağlı adımlara ÇALIŞMADA gider; saklı değerler değişmez."""

    def setUp(self):
        super().setUp()
        self.cipher = self.tool("Vigenère", TEXT, key="LEMON", direction="Encode")
        self.w.input.setPlainText(self.cipher)
        _env.pump(20)

    def two_steps(self):
        a = self.add("Vigenère")
        b = self.add("Vigenère")
        for n in (a, b):
            self.select_node(n)
            self.field("key").setText("KEY")
            _env.pump(20)
        return a, b

    def test_lemon_orange_and_unlinked_step(self):
        a, b = self.two_steps()
        self.assertTrue(a["key_linked"] and b["key_linked"], "yeni anahtarlı adım bağlı başlar")
        self.global_key("LEMON")
        self.assertEqual((a["result"], b["result"]), (TEXT, TEXT))
        self.assertEqual((a["values"]["key"], b["values"]["key"]), ("KEY", "KEY"),
                         "saklı değer değişmez")
        self.w.global_key.setText("ORANGE")
        _env.pump(20)
        orange = self.tool("Vigenère", self.cipher, key="ORANGE")
        self.assertEqual((a["result"], b["result"]), (orange, orange))
        # bir adımın bağı çözülür ve kendi anahtarı ZZZZZ yapılır → yalnız o değişir
        self.select_node(b)
        self.w.params.key_link_toggled.emit(False)
        _env.pump(20)
        self.assertFalse(b["key_linked"])
        self.assertFalse(self.field("key").isReadOnly())
        self.field("key").setText("ZZZZZ")
        _env.pump(20)
        self.assertEqual(b["values"]["key"], "ZZZZZ")
        self.assertEqual(b["result"], self.tool("Vigenère", self.cipher, key="ZZZZZ"))
        self.assertEqual(a["result"], orange)
        self.assertEqual(a["values"]["key"], "KEY")
        # bağ kayda yazılır; eski sürüm alanı yok sayar
        ser = self.w._serialize_recipe()
        self.assertTrue(ser[0]["key_linked"])
        self.assertNotIn("key_linked", ser[1])

    def test_old_recipe_without_key_linked_keeps_its_result(self):
        st = self.w._settings()
        st.setValue("recipe", json.dumps([{"op": "Vigenère", "values": {"key": "KEY"},
                                           "children": []}], ensure_ascii=False))
        st.setValue("recipeSrc", self.cipher)
        st.setValue("useGlobalKey", True)
        st.setValue("globalKey", "LEMON")
        st.sync()
        w = _env.make_window(fresh=False)
        try:
            _env.pump(300)
            node = w.recipe[0]
            self.assertFalse(node["key_linked"])
            self.assertEqual(node["result"], self.tool("Vigenère", self.cipher, key="KEY"))
            self.assertNotIn("(genel)", w._item_for[id(node)].text(0))
        finally:
            w.deleteLater()
            _env.pump(10)

    def test_new_step_link_rule(self):
        self.assertTrue(self.add("Vigenère")["key_linked"])
        self.assertTrue(self.add("OpenSSL AES (enc -pass)")["key_linked"])
        self.assertTrue(self.add("Four-square")["key_linked"])
        self.assertFalse(self.add("MD5")["key_linked"])

    def test_global_key_reaches_key_param_of_every_step(self):
        self.global_key("LEMON")
        n1 = self.add("Vigenère")
        n2 = self.add("Four-square")
        resolved = self.w._resolve_node(n2)
        self.assertEqual(resolved["key1"], "LEMON", "Four-square: key_param = key1")
        self.assertNotEqual(n2["values"]["key1"], "LEMON")
        self.assertEqual(n1["result"], TEXT)

    def test_linked_field_is_read_only_and_keeps_own_value(self):
        self.global_key("LEMON")
        self.w._select_tool_by_name("Vigenère")
        _env.pump(20)
        f = self.field("key")
        own = self.w.params.own_key()
        self.assertTrue(f.isReadOnly())
        self.assertEqual(f.text(), "LEMON")
        self.assertTrue(self.w.params.key_linked())
        self.assertEqual(self.w.output.toPlainText(), TEXT)
        self.assertEqual(self.w.params.values()["key"], own, "values() kendi değeri verir")
        # parametre değişimi düğümün / aracın kendi anahtarını ezmez
        node = self.add("Vigenère")
        self.select_node(node)
        before = node["values"]["key"]
        self.field("direction").setCurrentIndex(1 - self.field("direction").currentIndex())
        _env.pump(20)
        self.assertEqual(node["values"]["key"], before)

    def test_single_tool_unlink_is_persistent(self):
        self.global_key("LEMON")
        self.w._select_tool_by_name("Vigenère")
        self.w.params.key_link_toggled.emit(False)
        _env.pump(20)
        self.assertFalse(self.w.params.key_linked())
        self.field("key").setText("ZZZ")
        _env.pump(20)
        self.assertEqual(self.w.output.toPlainText(), self.tool("Vigenère", self.cipher, key="ZZZ"))
        self.assertIn("Vigenère", json.loads(self.w._settings().value("keyUnlinked")))
        self.assertIn("bağ çözülü", self.w.key_info.text())
        # başka araç bağlı kalır
        self.w._select_tool_by_name("Beaufort")
        self.assertTrue(self.w.params.key_linked())
        _env.close_window(self.w)
        self.w = _env.make_window(fresh=False)
        _env.pump(300)
        self.w._select_tool_by_name("Vigenère")
        self.assertFalse(self.w.params.key_linked())
        self.w.params.key_link_toggled.emit(True)
        _env.pump(20)
        self.assertTrue(self.w.params.key_linked())
        self.assertNotIn("Vigenère", json.loads(self.w._settings().value("keyUnlinked")))

    def test_toolbar_info_label_and_status_badges(self):
        w = self.w
        self.assertEqual(w.live_status.text(), "Yazarken: kapalı")
        self.assertEqual(w.key_status.text(), "Genel anahtar: kapalı")
        w._select_tool_by_name("Vigenère")
        self.assertEqual(w.key_info.text(), "bu araçta: Anahtar")
        w._select_tool_by_name("ROT13")
        self.assertEqual(w.key_info.text(), "bu araç anahtar almıyor")
        w._select_tool_by_name("OpenSSL AES (enc -pass)")
        self.assertEqual(w.key_info.text(), "bu araçta: Parola")
        self.global_key("LEMON")
        self.assertEqual(w.key_status.text(), "Genel anahtar: açık")
        w.live_chk.setChecked(True)
        self.assertEqual(w.live_status.text(), "Yazarken: açık")

    def test_recipe_label_marks_steps_using_global_key(self):
        node = self.add("Vigenère")
        md5 = self.add("MD5")
        self.assertNotIn("(genel)", self.item(node).text(0))
        self.global_key("LEMON")
        self.assertIn("Vigenère (genel)", self.item(node).text(0))
        self.assertNotIn("(genel)", self.item(md5).text(0))
        self.w.use_global_key.setChecked(False)
        _env.pump(20)
        self.assertNotIn("(genel)", self.item(node).text(0))

    def test_load_node_applies_link(self):
        self.global_key("LEMON")
        node = self.add("Vigenère")
        self.add("ROT13")
        self.select_node(node)
        self.assertTrue(self.field("key").isReadOnly())
        self.assertEqual(self.field("key").text(), "LEMON")
        self.assertEqual(self.w.output.toPlainText(), TEXT)

    def test_unchecked_or_empty_global_key_changes_nothing(self):
        node = self.add("Vigenère")
        runs = []
        orig = self.w._run_recipe
        self.w._run_recipe = lambda *a, **k: (runs.append(1), orig(*a, **k))[1]
        try:
            self.w.global_key.setText("ABC")                # işaretsiz: etkisiz
            self.w.global_key.setText("")
            self.w.use_global_key.setChecked(True)          # işaretli ama boş: etkisiz
            _env.pump(20)
        finally:
            del self.w._run_recipe
        self.assertEqual(runs, [])
        self.assertEqual(node["result"], self.tool("Vigenère", self.cipher))


class ErrorBandTest(_Base):
    """A3: hata çıktı değildir — bant, boş çıktı, '—', kapalı eylemler; reçete görünümü."""

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText("ZZZ")
        _env.pump(20)

    def assert_error_state(self):
        w = self.w
        _env.pump(250)
        self.assertTrue(w.error_band.is_active())
        self.assertFalse(w.error_band.isHidden())
        self.assertEqual(w.output.toPlainText(), "")
        self.assertEqual(w.out_stats.text(), "—")
        for act in (w.act_copy, w.act_pin_out, w.act_swap):
            self.assertFalse(act.isEnabled(), act.text())

    def test_single_tool_error_goes_to_band(self):
        self.w._select_tool_by_name("Base16 / Hex")
        self.assert_error_state()
        self.assertIn("⚠ Hata:", self.w.error_band.text())
        self.assertIn("hex", self.w.error_band.text().lower())
        self.w.input.setPlainText("414243")
        self.w.run_op()
        _env.pump(250)
        self.assertFalse(self.w.error_band.is_active())
        self.assertEqual(self.w.output.toPlainText(), "ABC")
        self.assertTrue(self.w.act_copy.isEnabled())

    def test_recipe_error_and_blocked_child(self):
        from gui import theme
        root = self.add("Base16 / Hex")
        child = self.add("ROT13", root)
        grand = self.add("Atbash", child)
        self.assertTrue(root["error"])
        self.assertIsNone(root["result"])
        self.assertTrue(root["error_text"])
        self.select_node(root)
        self.assert_error_state()
        it = self.item(root)
        self.assertTrue(it.text(0).startswith("⚠"))
        self.assertEqual(it.foreground(0).color(), theme.color("err"))
        self.assertIn("Hata", it.toolTip(0))
        for n in (child, grand):
            ci = self.item(n)
            self.assertIn("(üst adım hatalı — çalışmadı)", ci.text(0))
            self.assertTrue(ci.font(0).italic())
        self.select_node(child)
        self.assertEqual(self.w.input.toPlainText(), "", "alt adımın girdisine hata yazılmaz")
        self.assertEqual(self.w.output.toPlainText(), "")
        self.assertTrue(self.w.error_band.is_active())
        self.assertIn("Base16", self.w.error_band.text())
        # hata giderilince bant kalkar, görünüm normale döner
        self.select_node(root)
        self.w.input.setPlainText("414243")
        _env.pump(DEBOUNCE)
        self.assertFalse(self.w.error_band.is_active())
        self.assertEqual(self.w.output.toPlainText(), "ABC")
        self.assertFalse(self.item(child).font(0).italic())
        self.assertFalse(self.item(root).text(0).startswith("⚠"))

    def test_no_tool_selected_shows_leaf_error_in_band(self):
        root = self.add("Base16 / Hex")
        self.add("ROT13", root)
        self.w._leave_step()
        _env.pump(20)
        self.assertIsNone(self.w.current_op)
        self.assert_error_state()

    def test_hata_prefix_result_is_an_error(self):
        # Köprü yalnız hatayı sonuç olarak döndüren İkili dizi aracı (BinaryToTextOp) içindir
        from core.ops.transform import BinaryToTextOp

        class Faulty(BinaryToTextOp):
            name = "Hatalı sonuç döndüren araç"

            def run(self, data, p):
                return "[HATA] geçersiz girdi"

        node = self.w._new_node(Faulty(), None)
        kid = self.w._new_node(self.w.registry.get("ROT13"), node)
        node["children"].append(kid)
        self.w.recipe.append(node)
        self.w._rebuild_recipe_tree(select=node)
        _env.pump(20)
        self.assertTrue(node["error"])
        self.assertIsNone(node["result"])
        self.assertEqual(node["error_text"], "geçersiz girdi")
        self.assertIsNone(kid["result"])
        self.assert_error_state()
        self.assertIn("geçersiz girdi", self.w.error_band.text())
        # tek-araç yolu da aynı
        self.w._leave_step()
        self.w.current_op = Faulty()
        self.w.params.build(self.w.current_op)
        self.w.run_op()
        self.assert_error_state()

    def test_clear_output_and_success_hide_band(self):
        self.w._select_tool_by_name("Base16 / Hex")
        _env.pump(20)
        self.assertTrue(self.w.error_band.is_active())
        self.w.act_clear_out.trigger()
        self.assertFalse(self.w.error_band.is_active())


class LiveAndStaleTest(_Base):
    """A3: "Yazarken çalıştır" adı ve ipucu; bayat çıktı rozeti; gecikmeler."""

    def test_name_and_tooltip(self):
        self.assertEqual(self.w.act_live.text(), "Yazarken çalıştır")
        self.assertEqual(self.w.live_box.text(), "Yazarken çalıştır")
        self.assertIn("Araç/parametre değişince her zaman çalışır; bu seçenek girdi yazarken de "
                      "çalıştırır", self.w.act_live.toolTip())
        self.assertIs(self.w.live_chk, self.w.act_live)

    def test_stale_badge_then_param_change_updates(self):
        w = self.w
        w.input.setPlainText("Hello")
        w._select_tool_by_name("Caesar / ROT-N")
        _env.pump(20)
        out = w.output.toPlainText()
        hdr = w.out_box.header
        self.assertEqual(hdr.badge_text(), "")
        w.input.setPlainText("World")
        _env.pump(DEBOUNCE)
        self.assertEqual(hdr.badge_text(), "güncel değil — Ctrl+Enter")
        self.assertEqual(w.output.toPlainText(), out, "çıktı aynı kalır")
        self.field("shift").setValue(4)
        _env.pump(20)
        self.assertEqual(w.output.toPlainText(), self.tool("Caesar / ROT-N", "World", shift=4))
        self.assertEqual(hdr.badge_text(), "")
        w.input.setPlainText("Again")
        self.assertTrue(hdr.badge_text())
        w.act_run.trigger()
        self.assertEqual(hdr.badge_text(), "", "çalıştırınca rozet kalkar")

    def test_no_badge_when_live_or_in_step_mode(self):
        w = self.w
        w.input.setPlainText("Hello")
        w._select_tool_by_name("ROT13")
        w.live_chk.setChecked(True)
        w.input.setPlainText("World")
        self.assertEqual(w.out_box.header.badge_text(), "")
        _env.pump(DEBOUNCE)
        self.assertEqual(w.output.toPlainText(), "Jbeyq")
        w.live_chk.setChecked(False)
        root = self.add("ROT13")
        self.select_node(root)
        w.input.setPlainText("abc")
        _env.pump(DEBOUNCE)
        self.assertEqual(w.out_box.header.badge_text(), "")
        self.assertEqual(w.output.toPlainText(), "nop")

    def test_delays(self):
        w = self.w
        self.assertEqual(w._live_timer.interval(), 200)
        self.assertEqual(w._recipe_timer.interval(), 150)
        self.assertTrue(w._live_timer.isSingleShot() and w._recipe_timer.isSingleShot())
        w._select_tool_by_name("ROT13")
        w.live_chk.setChecked(True)
        w.input.setPlainText("abc")
        self.assertEqual(w.output.toPlainText(), "", "her tuşta değil")
        self.assertTrue(w._live_timer.isActive())
        _env.pump(300)
        self.assertEqual(w.output.toPlainText(), "nop")
        # yapısal değişiklik ve parametre değişimi anında
        root = self.add("ROT13")
        self.assertEqual(root["result"], "nop")
        w._select_tool_by_name("Caesar / ROT-N")
        self.field("shift").setValue(1)
        self.assertEqual(w.output.toPlainText(), self.tool("Caesar / ROT-N", "abc", shift=1))


# ============================================================== Aşama 4
class ActionCatalogTest(_Base):
    """A4: eylem kataloğu, düğmeler eylemi gösterir, menüler, tek yerden etkinlik."""

    def test_buttons_show_catalog_actions(self):
        w = self.w
        self.assertIs(w.run_btn.defaultAction(), w.act_run)
        for btn, act in ((w.add_root_btn, w.act_add_root), (w.add_child_btn, w.act_add_child),
                         (w.step_up, w.act_step_up), (w.step_down, w.act_step_down),
                         (w.step_del, w.act_step_del), (w.recipe_run, w.act_recipe_run),
                         (w.recipe_clear, w.act_recipe_clear),
                         (w.target_root_btn, w.act_clear_target)):
            self.assertIsInstance(btn, QToolButton)
            self.assertIs(btn.defaultAction(), act)
        for btn, act in ((w.swap_btn, w.act_swap), (w.copy_btn, w.act_copy),
                         (w.clear_btn, w.act_clear), (w.reset_btn, w.act_reset_params)):
            self.assertIs(btn.defaultAction(), act)

    def test_menus(self):
        w = self.w
        self.assertEqual([a.text() for a in w.menuBar().actions()],
                         ["Araç", "Düzen", "Reçete", "Görünüm", "Yardım"])
        help_acts = [a.text() for a in w.help_menu.actions() if not a.isSeparator()]
        self.assertEqual(help_acts, ["Güncellemeleri denetle", "GitHub deposu", "Hakkında"])
        view = [a for a in w.view_menu.actions() if not a.isSeparator()]
        self.assertEqual(view[0], w.dock.toggleViewAction())
        for a in (w.act_collapse_tools, w.act_reset_layout, w.act_wrap):
            self.assertIn(a, view)
        for a in (w.act_run, w.act_live, w.act_brute, w.act_add_step, w.act_find_tool,
                  w.act_focus_key):
            self.assertIn(a, w.tool_menu.actions())
        for a in (w.act_upper, w.act_lower, w.act_strip_ws, w.act_pin_in, w.act_clear,
                  w.act_swap, w.act_pin_out, w.act_copy, w.act_find, w.act_clear_out):
            self.assertIn(a, w.edit_menu.actions())
        for a in (w.act_add_root, w.act_add_child, w.act_step_up, w.act_step_down,
                  w.act_step_del, w.act_recipe_run, w.act_recipe_clear):
            self.assertIn(a, w.recipe_main_menu.actions())

    def test_empty_state_disables_actions(self):
        w = self.w
        for a in (w.act_run, w.act_brute, w.act_swap, w.act_pin_out, w.act_copy, w.act_step_del,
                  w.act_step_up, w.act_step_down, w.act_add_step):
            self.assertFalse(a.isEnabled(), a.text())
        self.assertFalse(w.run_btn.isEnabled())
        self.assertFalse(w.step_del.isEnabled())

    def test_refresh_rules(self):
        w = self.w
        w._select_tool_by_name("ROT13")
        self.assertTrue(w.act_run.isEnabled())
        self.assertFalse(w.act_brute.isEnabled(), "girdi boş")
        w.input.setPlainText("Hello")
        _env.pump(20)
        self.assertTrue(w.act_brute.isEnabled())
        self.assertFalse(w.act_copy.isEnabled(), "çıktı henüz boş")
        w.run_op()
        self.assertTrue(w.act_copy.isEnabled() and w.act_swap.isEnabled())
        w.act_clear_out.trigger()
        self.assertFalse(w.act_copy.isEnabled())
        root = self.add("ROT13")
        self.add("Atbash", root)
        self.assertTrue(w.act_step_del.isEnabled())
        self.select_node(root)                      # tek kök: uçta da Yukarı/Aşağı etkin
        self.assertTrue(w.act_step_up.isEnabled() and w.act_step_down.isEnabled())
        w._move_node(-1)
        self.assertIn("en üstte", w.statusBar().currentMessage())

    def test_add_current_tool_as_step(self):
        w = self.w
        w.input.setPlainText("Hello")
        w._select_tool_by_name("Caesar / ROT-N")
        self.field("shift").setValue(5)
        _env.pump(20)
        w.act_add_step.trigger()
        _env.pump(20)
        self.assertEqual(len(w.recipe), 1)
        self.assertEqual(w.recipe[0]["op"].name, "Caesar / ROT-N")
        self.assertEqual(w.recipe[0]["values"]["shift"], 5)
        # hedef varken hedefin altına
        w._select_tool_by_name("ROT13")
        w.act_add_step.trigger()
        _env.pump(20)
        self.assertEqual([c["op"].name for c in w.recipe[0]["children"]], ["ROT13"])


class SectionStripTest(_Base):
    """A4: Girdi / Parametreler / Çıktı çerçevesiz bölüm + başlık şeridi."""

    def test_sections_are_frameless_with_headers(self):
        from gui.section import SectionHeader, StatsLabel, ErrorBand, FindBar
        w = self.w
        for box in (w.in_box, w.param_box, w.out_box):
            self.assertNotIsInstance(box, QGroupBox)
            self.assertIsInstance(box.header, SectionHeader)
        self.assertEqual(w.in_bar, w.in_box.header.toolbar)
        self.assertEqual(w.out_bar, w.out_box.header.toolbar)
        self.assertEqual(w.in_bar.actions(), [w.act_goto_src, w.act_upper, w.act_lower,
                                              w.act_strip_ws, w.act_pin_in, w.act_clear])
        self.assertEqual(w.out_bar.actions(), [w.act_swap, w.act_pin_out, w.act_copy, w.act_find,
                                               w.act_check_balance, w.act_wrap, w.act_clear_out])
        self.assertEqual(w.param_box.header.toolbar.actions(), [w.act_reset_params, w.act_spiral])
        self.assertEqual([w.in_bar.widgetForAction(a).text() for a in w.in_bar.actions()[1:]],
                         ["BÜYÜK", "küçük", "Boşlukları sil", "Pano'ya", "Girdiyi temizle"])
        self.assertEqual([w.out_bar.widgetForAction(a).text() for a in w.out_bar.actions()],
                         ["Girdiye taşı", "Pano'ya", "Kopyala", "Ara", "Bakiye", "Satır kaydır",
                          "Çıktıyı temizle"])
        self.assertIsInstance(w.in_stats, StatsLabel)
        self.assertIs(w.in_stats, w.in_box.header.stats)
        self.assertIs(w.out_stats, w.out_box.header.stats)
        self.assertIsInstance(w.error_band, ErrorBand)
        self.assertIsInstance(w.find_bar, FindBar)
        lay = w.out_box.layout()
        order = [lay.indexOf(x) for x in (w.out_box.header, w.error_band, w.find_bar, w.output)]
        self.assertEqual(order, sorted(order), "bant şeridin hemen altında, çıktıdan önce")
        self.assertEqual(lay.indexOf(w.error_band), lay.indexOf(w.out_box.header) + 1)

    def test_buttons_are_at_least_24px(self):
        self.show()
        w = self.w
        w._select_tool_by_name("Spiral kodlama")
        _env.pump(50)
        for bar in (w.in_bar, w.out_bar, w.param_box.header.toolbar):
            for a in bar.actions():
                b = bar.widgetForAction(a)
                if b is not None and b.isVisible():
                    self.assertGreaterEqual(b.height(), 24, a.text())

    def test_dynamic_titles_kept(self):
        w = self.w
        w.input.setPlainText("Hello")
        root = self.add("ROT13")
        child = self.add("Atbash", root)
        self.select_node(child)
        self.assertEqual(w.in_box.title(), "Girdi (salt okunur) ← «ROT13» çıktısı")
        self.assertEqual(w.out_box.title(), "Çıktı — adım: Atbash")
        self.assertTrue(w.goto_src_btn.isVisible() or not w.isVisible())
        self.assertTrue(w.act_goto_src.isVisible())

    def test_io_split_has_two_panes(self):
        w = self.w
        self.assertEqual(w.io_split.count(), 2)
        self.assertIs(w.io_split.widget(0), w.in_box)
        self.assertIs(w.io_split.widget(1), w.io_lower)
        self.assertTrue(w.io_lower.isAncestorOf(w.param_box))
        self.assertTrue(w.io_lower.isAncestorOf(w.out_box))


class FindWrapSelectionTest(_Base):
    """A4: çıktıda ara, satır kaydır (kalıcı), seçim farkındalığı."""

    def test_find_bar_opens(self):
        w = self.w
        w._show_output("alpha beta alpha")
        w.act_find.trigger()
        self.assertTrue(w.find_bar.is_open())
        w.find_bar.edit.setText("alpha")
        self.assertEqual(w.find_bar.count(), 2)

    def test_esc_in_output_closes_find_bar_first(self):
        from PySide6.QtTest import QTest
        w = self.w
        self.show()
        w._show_output("alpha beta")
        w.act_find.trigger()
        w.output.setFocus()
        _env.pump(10)
        QTest.keyClick(w.output, Qt.Key_Escape)
        _env.pump(10)
        self.assertFalse(w.find_bar.is_open())

    def test_wrap_toggle_is_persistent(self):
        w = self.w
        self.assertTrue(w.act_wrap.isChecked())
        self.assertEqual(w.output.lineWrapMode(), QTextEdit.WidgetWidth)
        w.act_wrap.trigger()
        self.assertEqual(w.output.lineWrapMode(), QTextEdit.NoWrap)
        _env.close_window(self.w)
        self.assertFalse(self.w._settings().value("wrapOutput", True, type=bool))
        self.w = _env.make_window(fresh=False)
        self.assertFalse(self.w.act_wrap.isChecked())
        self.assertEqual(self.w.output.lineWrapMode(), QTextEdit.NoWrap)

    def test_selection_awareness(self):
        w = self.w
        w.input.setPlainText("Hello World")
        w._select_tool_by_name("ROT13")
        _env.pump(250)
        self.assertEqual(w.act_copy.text(), "Çıktıyı kopyala")
        self.assertEqual(w.copy_btn.text(), "Kopyala")
        cur = w.output.textCursor()
        cur.setPosition(0)
        cur.setPosition(5, QTextCursor.KeepAnchor)
        w.output.setTextCursor(cur)
        _env.pump(250)
        self.assertEqual(w.act_copy.text(), "Seçimi kopyala")
        self.assertEqual(w.act_pin_out.text(), "Seçimi Pano'ya")
        self.assertEqual(w.act_swap.text(), "Seçimi girdiye")
        self.assertEqual(w.copy_btn.text(), "Seçimi kopyala")
        self.assertTrue(w.out_stats.text().startswith("seçim: 5 kr"))
        with mock.patch.object(QApplication, "clipboard") as cb:
            w.act_copy.trigger()
        cb.return_value.setText.assert_called_once_with("Uryyb")
        w.act_swap.trigger()
        self.assertEqual(w.input.toPlainText(), "Uryyb")
        cur = w.output.textCursor()
        cur.clearSelection()
        w.output.setTextCursor(cur)
        _env.pump(250)
        self.assertEqual(w.act_copy.text(), "Çıktıyı kopyala")
        self.assertNotIn("seçim", w.out_stats.text())


class EmptyStateAndPrimaryTest(_Base):
    """A4: boş durum metinleri ve birincil eylem vurgusu."""

    def test_placeholders_and_start_button(self):
        w = self.w
        self.assertEqual(w.input.placeholderText(), "Şifreli metni buraya yapıştırın (Ctrl+V)")
        self.assertEqual(w.output.placeholderText(), "Sonuç burada görünür — Ctrl+Enter")
        self.assertEqual(w.op_title.text(), "Soldan bir araç seçin")
        self.assertFalse(w.start_btn.isHidden())
        self.assertEqual(w.start_btn.text(), "Otomatik analiz ile başla")
        w.start_btn.click()
        _env.pump(20)
        self.assertEqual(w.current_op.name, "★ Otomatik analiz (Magic)")
        self.assertTrue(w.start_btn.isHidden())

    def test_run_button_emphasis_is_widget_level(self):
        from gui import theme
        # Devre dışıyken (araç yok) vurgu yok: diğer devre dışı düğmeler gibi görünür
        self.assertFalse(self.w.run_btn.isEnabled())
        self.assertEqual(self.w.run_btn.styleSheet(), "")
        self.w._select_tool_by_name("ROT13")
        css = self.w.run_btn.styleSheet()
        self.assertIn(theme.css("accent"), css)
        self.assertIn("font-weight:600", css)
        self.assertNotIn(":disabled", css)
        self.assertEqual(QApplication.instance().styleSheet(), "")


# ============================================================== Aşama 5
class ParamPanelBindingTest(_Base):
    """A5: gizleme bağlandı, içerik kadar yükseklik, araç başına son parametreler, hatalı alan."""

    def visible_rows(self):
        p = self.w.params
        return [n for n, (_prm, wd) in p._widgets.items() if p._form.isRowVisible(wd)]

    def test_binary_auto_two_rows_manual_all(self):
        # Plan "Manuel'de 9" der; araca sonradan 'cols' eklendi: Manuel'de TÜM satırlar (10)
        w = self.w
        self.show()
        for _ in range(2):                          # görünür pencerede, gidiş-dönüş
            w._select_tool_by_name("ROT13")
            w._select_tool_by_name("İkili dizi → metin (çok yönlü)")
            _env.pump(50)
            self.assertEqual(self.visible_rows(), ["mode", "bits"])
            shown = [n for n, (_p, wd) in w.params._widgets.items() if wd.isVisible()]
            self.assertEqual(shown, ["mode", "bits"], "gizli satırın alanı ekranda görünmez")
            self.field("mode").setCurrentText("Manuel")
            _env.pump(50)
            self.assertEqual(len(self.visible_rows()), len(w.params._widgets))
            self.field("mode").setCurrentText("Otomatik tespit")
            _env.pump(50)
            self.assertEqual(self.visible_rows(), ["mode", "bits"])

    def test_aes_ecb_hides_iv(self):
        w = self.w
        w._select_tool_by_name("AES")
        self.assertIn("iv", self.visible_rows())
        self.field("mode").setCurrentText("ECB")
        _env.pump(20)
        self.assertNotIn("iv", self.visible_rows())
        self.assertNotIn("iv_fmt", self.visible_rows())
        self.assertIn("iv", w.params.values(), "gizli alanın değeri values()'ta kalır")

    def test_fit_scroll_follows_content(self):
        w = self.w
        self.show()
        w.resize(1280, 800)
        _env.pump(100)
        w._select_tool_by_name("İkili dizi → metin (çok yönlü)")
        _env.pump(50)
        h_auto = w.param_scroll.sizeHint().height()
        self.field("mode").setCurrentText("Manuel")
        _env.pump(50)
        self.assertGreater(w.param_scroll.sizeHint().height(), h_auto,
                           "görünen satırlar artınca öneri büyür (height_changed)")
        self.assertLessEqual(w.param_scroll.sizeHint().height(), w.param_scroll.cap())
        self.assertEqual(w.param_scroll.cap(), max(120, int(w.center.height() * 0.4)))

    def test_parameterless_tool_section_is_header_only(self):
        w = self.w
        self.show()
        w._select_tool_by_name("ROT13")
        _env.pump(50)
        self.assertTrue(w.param_scroll.isHidden())
        self.assertEqual(w.param_box.height(), w.param_box.header.height())
        w._select_tool_by_name("Vigenère")
        _env.pump(50)
        self.assertFalse(w.param_scroll.isHidden())

    def test_input_height_stable_over_60_tool_switches(self):
        w = self.w
        self.show()
        w.resize(1280, 800)
        _env.pump(100)
        names = [o.name for o in w.registry.all()][:60]
        w._select_tool_by_name(names[0])
        _env.pump(30)
        first = w.io_split.sizes()[0]
        for name in names:
            w._select_tool_by_name(name)
            _env.pump(2)
            self.assertEqual(w.io_split.sizes()[0], first, name)

    def test_tool_params_are_remembered(self):
        w = self.w
        w.input.setPlainText("Hello")
        w._select_tool_by_name("Caesar / ROT-N")
        self.field("shift").setValue(4)
        _env.pump(20)
        w._select_tool_by_name("ROT13")
        w._select_tool_by_name("Caesar / ROT-N")
        self.assertEqual(self.field("shift").value(), 4)
        self.assertEqual(w.output.toPlainText(), self.tool("Caesar / ROT-N", "Hello", shift=4))
        _env.close_window(self.w)
        self.assertIn("Caesar / ROT-N", json.loads(self.w._settings().value("toolParams")))
        self.w = w = _env.make_window(fresh=False)
        _env.pump(300)
        w._select_tool_by_name("ROT13")
        w._select_tool_by_name("Caesar / ROT-N")
        self.assertEqual(self.field("shift").value(), 4)
        w.act_reset_params.trigger()
        self.assertEqual(self.field("shift").value(), 3)
        self.assertNotIn("Caesar / ROT-N", w._tool_params, "Sıfırla kaydı siler")
        w._select_tool_by_name("ROT13")
        w._select_tool_by_name("Caesar / ROT-N")
        self.assertEqual(self.field("shift").value(), 3)

    def test_corrupt_tool_params_are_ignored(self):
        st = self.w._settings()
        for bad in ("{bozuk", "[1]", '{"Caesar / ROT-N": 5, "x": {"shift": "abc"}}'):
            st.setValue("toolParams", bad)
            st.sync()
            w = _env.make_window(fresh=False)
            try:
                w._select_tool_by_name("Caesar / ROT-N")
                self.assertEqual(w.params.values()["shift"], 3)
            finally:
                w.deleteLater()
                _env.pump(10)

    def test_invalid_field_marking(self):
        w = self.w
        w.input.setPlainText("00112233445566778899aabbccddeeff")
        w._select_tool_by_name("AES")
        self.field("key").setText("abc")
        _env.pump(20)
        self.assertTrue(w.error_band.is_active())
        self.assertEqual(w.params.invalid_names(), ["key", "key_fmt"])
        self.field("key").setText("0123456789abcdef")
        _env.pump(20)
        self.assertEqual(w.params.invalid_names(), [])
        self.assertEqual(w._error_fields("Incorrect IV length (it must be 16 bytes long)"),
                         ("iv", "iv_fmt"))
        self.assertEqual(w._error_fields("Non-hexadecimal digit found"), ("in_fmt",))
        self.assertEqual(w._error_fields("başka bir hata"), ())


class IoSplitMigrationTest(_Base):
    """A5: 'ioSplit2' yeni anahtar; yoksa eski üç bölmeli 'ioSplit' [s0, s1 + s2] olarak göçer
    ve silinmez."""

    def test_legacy_three_pane_state_migrates(self):
        fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
        old = QByteArray(base64.b64decode(fx["bytes"]["ioSplit"]))
        a, b, c = self.w._splitter_sizes(old)       # kayıtlı boylar
        m = fx["measured"]["io_split"]              # o sürümde ölçülen boylar
        self.assertAlmostEqual(a / (a + b + c), m[0] / sum(m), delta=0.02)
        st = self.w._settings()
        st.setValue("ioSplit", old)
        st.sync()
        self.w.deleteLater()
        _env.pump(10)
        self.w = _env.make_window(fresh=False)
        _env.show_hidden(self.w, 300)
        x, y = self.w.io_split.sizes()
        self.assertAlmostEqual(x / (x + y), a / (a + b + c), delta=0.02)
        _env.close_window(self.w)
        st = self.w._settings()
        self.assertEqual(st.value("ioSplit"), old, "eski anahtar silinmez / değişmez")
        self.assertIsInstance(st.value("ioSplit2"), QByteArray)
        self.w = _env.make_window(fresh=False)

    def test_corrupt_legacy_state_falls_back_to_default(self):
        st = self.w._settings()
        st.setValue("ioSplit", QByteArray(b"\x00\x01bozuk"))
        st.sync()
        self.w.deleteLater()
        _env.pump(10)
        self.w = _env.make_window(fresh=False)
        _env.show_hidden(self.w, 200)
        x, y = self.w.io_split.sizes()
        # varsayılan Girdi : alt kap = 1 : 2
        self.assertAlmostEqual(x / (x + y), 1 / 3, delta=0.05)


class EngineWrapperTest(_Base):
    """Güvenlik ağı (A2 → v1.28.0): pencere yöntemleri recipe_engine'in ince sarmalayıcıları."""

    def test_wrappers_delegate(self):
        from gui import recipe_engine as engine
        w = self.w
        w.input.setPlainText("Hello")
        root = self.add("ROT13")
        self.add("Atbash", root)
        self.assertEqual(w._serialize_recipe(), engine.serialize(w.recipe))
        op = w.registry.get("AES")
        self.assertEqual(w._default_values(op), engine.default_values(op))
        self.assertEqual(w._compatible_values(op, {"key": 5}), engine.compatible_values(op, {"key": 5}))
        with mock.patch.object(engine, "run_tree", wraps=engine.run_tree) as rt:
            w._run_recipe()
        rt.assert_called_once()
        self.assertFalse(rt.call_args.kwargs["error_as_result"])
        self.assertIsNotNone(rt.call_args.kwargs["resolve"])
        with mock.patch.object(engine, "deserialize", wraps=engine.deserialize) as de:
            w._deserialize_recipe(w._serialize_recipe())
        de.assert_called_once()


# ============================================================== doğrulama onarımları
class LinkCarryTest(_Base):
    """A3-2: adım ↔ tek araç geçişlerinde genel anahtar bağı taşınır (sonuç ekrandakiyle aynı);
    genel anahtar kapalıyken de bağ görülür ve değiştirilebilir (A3-3)."""

    def setUp(self):
        super().setUp()
        self.cipher = self.tool("Vigenère", TEXT, key="LEMON", direction="Encode")
        self.w.input.setPlainText(self.cipher)
        _env.pump(20)

    def unlinked_tool(self):
        """Genel anahtar ORANGE açık; Vigenère tek araçta bağsız, kendi anahtarı LEMON."""
        self.global_key("ORANGE")
        self.w._select_tool_by_name("Vigenère")
        self.w.params.key_link_toggled.emit(False)
        self.field("key").setText("LEMON")
        _env.pump(20)
        self.assertEqual(self.w.output.toPlainText(), TEXT)

    def test_add_current_tool_keeps_its_link(self):
        self.unlinked_tool()
        self.w.act_add_step.trigger()               # Ctrl+Shift+Enter
        _env.pump(20)
        node = self.w.recipe[-1]
        self.assertFalse(node["key_linked"])
        self.assertEqual(node["values"]["key"], "LEMON")
        self.assertEqual(node["result"], TEXT, "adımın sonucu tek araçtaki çıktıyla aynı")

    def test_inline_note_add_child_keeps_its_link(self):
        root = self.add("ROT13")
        self.w.input.setPlainText(self.cipher)
        self.unlinked_tool()
        self.assertIs(self.w._valid_target(), root)
        self.w._on_context_link("add-child")
        _env.pump(20)
        kid = root["children"][-1]
        self.assertFalse(kid["key_linked"])
        # bağlı araçtan eklenen adım bağlı kalır
        self.w._select_tool_by_name("Beaufort")
        self.w.act_add_step.trigger()
        _env.pump(20)
        self.assertTrue(self.w.recipe_target["key_linked"])

    def test_back_to_tool_uses_the_step_link(self):
        self.global_key("ORANGE")
        node = self.add("Vigenère")
        self.select_node(node)
        self.w.params.key_link_toggled.emit(False)
        self.field("key").setText("LEMON")
        _env.pump(20)
        self.assertEqual(node["result"], TEXT)
        self.assertNotIn("Vigenère", self.w._key_unlinked, "araç varsayılan olarak bağlı")
        self.w.back_btn.click()
        _env.pump(20)
        self.assertIsNone(self.w.current_step)
        self.assertEqual(self.w.output.toPlainText(), node["result"])
        self.assertFalse(self.w.params.key_linked())
        self.assertIn("bağ çözülü", self.w.key_info.text())
        self.assertNotIn("Vigenère", self.w._key_unlinked, "geçici: 'keyUnlinked'e yazılmaz")
        # başka araca gidip dönünce aracın kendi (kalıcı) bağı geçerlidir
        self.w._select_tool_by_name("ROT13")
        self.w._select_tool_by_name("Vigenère")
        self.assertTrue(self.w.params.key_linked())
        # bağlı adım, bağsız araç: "Tek araca dön" bağlı açar
        self.w.params.key_link_toggled.emit(False)
        self.assertIn("Vigenère", self.w._key_unlinked)
        # UX planı Aşama 6b: açık araç eklenirse ekrandaki değerleri ve bağı taşır; bağlı adım
        # için araç açık değilken eklenir (yeni adım bağlı başlar)
        self.w._select_tool_by_name("ROT13")
        other = self.add("Vigenère")
        self.select_node(other)
        self.assertTrue(other["key_linked"])
        self.w.back_btn.click()
        _env.pump(20)
        self.assertTrue(self.w.params.key_linked())
        self.assertEqual(self.w.output.toPlainText(), other["result"])

    def test_link_icon_works_while_global_key_is_off(self):
        from gui.param_panel import MENU_LINKED, MENU_UNLINKED
        node = self.add("Vigenère")
        self.select_node(node)
        self.assertTrue(node["key_linked"])
        act = self.w.params._link_action
        self.assertIsNotNone(act, "kapalıyken de bağ eylemi var")
        self.assertFalse(self.field("key").isReadOnly(), "kapalıyken alan düzenlenebilir")
        self.assertEqual(act.text(), MENU_LINKED, "bağlı adım 'bağlı' görünür")
        self.assertIn("Genel anahtara bağlı", act.toolTip())
        act.trigger()                                # bağ genel anahtar açılmadan çözülür
        _env.pump(20)
        self.assertFalse(node["key_linked"])
        self.assertEqual(act.text(), MENU_UNLINKED)
        self.assertIn("çözülü", act.toolTip())
        self.global_key("ORANGE")
        self.assertFalse(self.field("key").isReadOnly(), "bağsız adım genel anahtarı kullanmaz")
        self.assertEqual(node["result"], self.tool("Vigenère", self.cipher))
        self.global_key("ORANGE", on=False)
        act = self.w.params._link_action
        act.trigger()
        _env.pump(20)
        self.assertTrue(node["key_linked"])
        self.assertEqual(act.text(), MENU_LINKED)
        # tek araçta da: tıklama gerçek durumu çevirir ve görünür biçimde yansır
        self.w._select_tool_by_name("Beaufort")
        act = self.w.params._link_action
        self.assertEqual(act.text(), MENU_LINKED)
        act.trigger()
        _env.pump(20)
        self.assertIn("Beaufort", self.w._key_unlinked)
        self.assertEqual(self.w.params._link_action.text(), MENU_UNLINKED)
        self.assertIn("bağ çözülü", self.w.key_info.text())
        self.w.params._link_action.trigger()
        _env.pump(20)
        self.assertNotIn("Beaufort", self.w._key_unlinked)

    def test_upgrade_migrates_edited_single_tool_key(self):
        st = self.w._settings()
        st.remove("keyUnlinked")
        st.setValue("useGlobalKey", True)
        st.setValue("globalKey", "LEMON")
        st.setValue("lastTool", "Vigenère")
        st.setValue("lastToolParams", json.dumps({"key": "ZEBRA", "direction": "Decode"}))
        st.setValue("inputText", self.cipher)
        st.setValue("recipeSrc", self.cipher)       # tek-araç girdisi = reçete kaynağı
        st.sync()
        w = _env.make_window(fresh=False)
        try:
            _env.pump(300)
            self.assertEqual(w.current_op.name, "Vigenère")
            self.assertFalse(w.params.key_linked(), "önceki sürümde elle değiştirilmiş anahtar")
            self.assertEqual(w.output.toPlainText(), self.tool("Vigenère", self.cipher, key="ZEBRA"))
            self.assertEqual(json.loads(w._settings().value("keyUnlinked")), ["Vigenère"])
        finally:
            w.deleteLater()
            _env.pump(10)
        # göç bir kez: kayıt artık var; araç kendi değeri genel anahtarla aynıysa bağlı kalır
        st.remove("keyUnlinked")
        st.setValue("lastToolParams", json.dumps({"key": "LEMON"}))
        st.sync()
        w = _env.make_window(fresh=False)
        try:
            _env.pump(300)
            self.assertTrue(w.params.key_linked())
            self.assertEqual(json.loads(w._settings().value("keyUnlinked")), [])
        finally:
            w.deleteLater()
            _env.pump(10)


class ErrorPrefixScopeTest(_Base):
    """A3-6: '[HATA]' köprüsü yalnız İkili dizi aracı içindir; başka aracın '[HATA]' ile başlayan
    sonucu geçerlidir."""

    def test_rot13_result_starting_with_hata_is_valid(self):
        w = self.w
        w.input.setPlainText("[UNGN] sbb")
        w._select_tool_by_name("ROT13")
        _env.pump(20)
        self.assertFalse(w.error_band.is_active())
        self.assertEqual(w.output.toPlainText(), "[HATA] foo")
        root = self.add("ROT13")
        kid = self.add("ROT13", root)
        self.assertFalse(root["error"])
        self.assertEqual(root["result"], "[HATA] foo")
        self.assertEqual(kid["result"], "[UNGN] sbb", "alt adım çalışır")


class ToolParamsBudgetTest(_Base):
    """A5-4: 'toolParams' sınırı aşılınca yalnız en büyük kayıt atlanır."""

    def test_oversized_entry_is_skipped_others_kept(self):
        from gui.main_window import MainWindow
        w = self.w
        w._tool_params = {"Caesar / ROT-N": {"shift": 4}, "Vigenère": {"key": "x" * 5000},
                          "Beaufort": {"key": "KEY"}}
        with mock.patch.object(MainWindow, "_TOOL_PARAMS_MAX", 1000):
            data = json.loads(w._tool_params_json())
        self.assertEqual(data, {"Caesar / ROT-N": {"shift": 4}, "Beaufort": {"key": "KEY"}})
        with mock.patch.object(MainWindow, "_TOOL_PARAMS_MAX", 10):
            self.assertEqual(json.loads(w._tool_params_json()), {})
        self.assertEqual(json.loads(w._tool_params_json()), w._tool_params)


class ErrorViewTest(_Base):
    """A3-5 / A5-2 / A5-5: hata bandı Parametreler'i ezmez, işaretli alan görünür; yer tutucular
    hata ve kilit durumunda yanıltmaz."""

    def aes_error(self, size):
        w = self.w
        self.show()
        w.resize(*size)
        _env.pump(150)
        w._select_tool_by_name("AES")
        w.input.setPlainText("attack at dawn")
        _env.pump(20)
        w.params.set_values({"key": "short", "direction": "Encrypt"})
        w.run_op()
        _env.pump(150)
        self.assertTrue(w.error_band.is_active())

    def test_band_does_not_squeeze_parameters(self):
        w = self.w
        self.aes_error((1680, 1040))
        sc = w.param_scroll
        self.assertEqual(sc.height(), min(sc.content_height(), sc.cap()))
        self.assertFalse(sc.verticalScrollBar().isVisible(), "AES (CBC) kaydırmasız")
        self.assertEqual(w.output.minimumHeight(), w._OUTPUT_ERR_MIN_H)
        w.params.set_values({"key": "0123456789abcdef"})
        w.run_op()
        self.assertFalse(w.error_band.is_active())
        self.assertEqual(w.output.minimumHeight(), w._OUTPUT_MIN_H)

    def test_marked_field_is_visible_in_small_window(self):
        from PySide6.QtCore import QPoint, QRect
        w = self.w
        self.aes_error((1000, 650))
        self.assertEqual(w.params.invalid_names(), ["key", "key_fmt"])
        vp = w.param_scroll.viewport()
        f = self.field("key")
        r = QRect(f.mapTo(vp, QPoint(0, 0)), f.size())
        self.assertTrue(vp.rect().contains(r), (vp.rect(), r))

    def test_placeholders_follow_error_and_lock(self):
        w = self.w
        w.input.setPlainText("ZZZ")
        w._select_tool_by_name("Base16 / Hex")
        _env.pump(20)
        self.assertTrue(w.error_band.is_active())
        self.assertEqual(w.output.placeholderText(), "", "bant varken 'Ctrl+Enter' çağrısı yok")
        w.act_clear_out.trigger()
        self.assertEqual(w.output.placeholderText(), "Sonuç burada görünür — Ctrl+Enter")
        root = self.add("Base16 / Hex")
        kid = self.add("ROT13", root)
        self.select_node(kid)
        self.assertTrue(w.input.isReadOnly())
        self.assertEqual(w.input.placeholderText(),
                         "«Base16 / Hex» çıktısı boş (üst adım hatalı — çalışmadı)")
        self.select_node(root)
        self.assertEqual(w.input.placeholderText(), "Şifreli metni buraya yapıştırın (Ctrl+V)")


class FindSelectionTest(_Base):
    """A4-7 / A4-8: arama çubuğunun etkin eşleşmesi seçim farkındalığını ele geçirmez."""

    def test_find_match_is_not_a_user_selection(self):
        w = self.w
        w.input.setPlainText("Uryyb jbeyq uryyb")
        w._select_tool_by_name("ROT13")
        _env.pump(20)
        out = w.output.toPlainText()
        w.act_find.trigger()
        w.find_bar.edit.setText("l")
        self.assertEqual(w.find_bar.count(), 5)
        self.assertTrue(w.output.textCursor().hasSelection(), "eşleşme seçili gösterilir")
        _env.pump(250)
        self.assertEqual(w.act_copy.text(), "Çıktıyı kopyala")
        self.assertEqual(w.act_swap.text(), "Çıktıyı girdiye taşı")
        self.assertNotIn("seçim", w.out_stats.text())
        with mock.patch.object(QApplication, "clipboard") as cb:
            w.act_copy.trigger()
        cb.return_value.setText.assert_called_once_with(out)
        w.find_bar.find_next()
        self.assertEqual(w.act_copy.text(), "Çıktıyı kopyala")
        # arama açıkken kullanıcının kendi seçimi yine seçimdir
        cur = w.output.textCursor()
        cur.setPosition(0)
        cur.setPosition(5, QTextCursor.KeepAnchor)
        w.output.setTextCursor(cur)
        self.assertEqual(w.act_copy.text(), "Seçimi kopyala")
        self.assertEqual(w._output_text(), "Hello")

    def test_user_selection_equal_to_needle_is_a_selection(self):
        """Arama açıkken kullanıcının elle seçtiği, aranan metne EŞİT ama etkin eşleşme olmayan
        parça da seçimdir (karar metne değil konuma göre)."""
        w = self.w
        w.input.setPlainText("Uryyb jbeyq uryyb")
        w._select_tool_by_name("ROT13")
        _env.pump(20)
        out = w.output.toPlainText()                    # "Hello world hello"
        w.act_find.trigger()
        w.find_bar.edit.setText("l")
        self.assertEqual(w.find_bar.count(), 5)
        _env.pump(30)
        active = w.output.textCursor().selectionStart()
        self.assertEqual(w.act_copy.text(), "Çıktıyı kopyala")
        other = 3 if active != 3 else 2                 # etkin olmayan bir "l"
        cur = w.output.textCursor()
        cur.setPosition(other)
        cur.setPosition(other + 1, QTextCursor.KeepAnchor)
        w.output.setTextCursor(cur)
        _env.pump(250)                                  # istatistik ertelenerek sayılır
        self.assertEqual(cur.selectedText(), "l")
        self.assertTrue(w._has_output_selection())
        self.assertEqual(w.act_copy.text(), "Seçimi kopyala")
        self.assertEqual(w.act_swap.text(), "Seçimi girdiye")
        self.assertIn("seçim", w.out_stats.text())
        with mock.patch.object(QApplication, "clipboard") as cb:
            w.act_copy.trigger()
        cb.return_value.setText.assert_called_once_with("l")
        # çubukta gezinince seçim yine aramanındır: tüm çıktı. Çubuk kullanıcının seçtiği
        # aralığın aynısına gitse de (seçim değişmez, selectionChanged gelmez) metinler döner.
        from PySide6.QtTest import QTest
        self.assertEqual(active, 2, "etkin eşleşme ilk 'l'")
        # kullanıcı çubuğun gideceği eşleşmeyi önceden seçer: Enter (2 → 3), ▸ (3 → 9), ◂ (9 → 3)
        for go, pos in ((lambda: QTest.keyClick(w.find_bar.edit, Qt.Key_Return), 3),
                        (w.find_bar.next_btn.click, 9), (w.find_bar.prev_btn.click, 3)):
            cur = w.output.textCursor()
            cur.setPosition(pos)
            cur.setPosition(pos + 1, QTextCursor.KeepAnchor)
            w.output.setTextCursor(cur)
            _env.pump(30)
            self.assertEqual(w.act_copy.text(), "Seçimi kopyala", pos)
            go()
            self.assertEqual(w.output.textCursor().selectionStart(), pos, "aynı aralık")
            _env.pump(30)
            self.assertFalse(w._has_output_selection())
            self.assertEqual(w.act_copy.text(), "Çıktıyı kopyala")
            self.assertEqual(w._output_text(), out)


class EmptyActionsTest(_Base):
    """A4-2: boş kutuda bir şey yapmayan eylemler kapalı."""

    def test_empty_boxes_disable_their_actions(self):
        w = self.w
        ins = (w.act_upper, w.act_lower, w.act_strip_ws, w.act_pin_in, w.act_clear)
        outs = (w.act_find, w.act_clear_out)
        for a in ins + outs:
            self.assertFalse(a.isEnabled(), a.text())
        w._select_tool_by_name("Atbash")
        self.assertFalse(w.act_reset_params.isEnabled(), "parametresiz araçta Sıfırla kapalı")
        w._select_tool_by_name("Caesar / ROT-N")
        self.assertTrue(w.act_reset_params.isEnabled())
        w.input.setPlainText("Hello")
        _env.pump(20)
        for a in ins:
            self.assertTrue(a.isEnabled(), a.text())
        self.assertFalse(w.act_find.isEnabled(), "çıktı henüz boş (Yazarken kapalı)")
        w.run_op()
        self.assertTrue(w.act_find.isEnabled() and w.act_clear_out.isEnabled())
        # kilitli girdide girdiye yazanlar kapalı, Pano'ya açık
        root = self.add("ROT13")
        kid = self.add("Atbash", root)
        self.select_node(kid)
        for a in (w.act_upper, w.act_lower, w.act_strip_ws, w.act_clear, w.act_swap):
            self.assertFalse(a.isEnabled(), a.text())
        self.assertTrue(w.act_pin_in.isEnabled())
        self.select_node(root)
        self.assertTrue(w.act_upper.isEnabled())


class StripLayoutTest(_Base):
    """A4-6 / ilke 1: dar şeritte başlık sahibini söyler, eylemler önce '»' menüsüne taşar,
    istatistik en kısa biçimde kalır; genel anahtar durum metni sabit genişlikte; varsayılan
    Girdi : alt kap = 1 : 2."""

    def test_narrow_strip_keeps_owner_and_stats(self):
        w = self.w
        self.show()
        w.resize(1000, 650)
        _env.pump(150)
        w.input.setPlainText("Hello World")
        root = self.add("ROT13")
        kid = self.add("Atbash", root)
        self.select_node(kid)
        _env.pump(300)
        self.assertIn("ROT13", w.in_box.shown_title())
        self.assertIn("Atbash", w.out_box.shown_title())
        self.assertEqual(w.in_box.title(), "Girdi (salt okunur) ← «ROT13» çıktısı")
        self.assertTrue(w.in_stats.shown_text(), "istatistik en kısa biçimde görünür")
        self.assertTrue(w.out_stats.shown_text())
        w.resize(1680, 1040)
        _env.pump(300)
        self.assertEqual(w.out_box.shown_title(), "Çıktı — adım: Atbash", "genişte tam başlık")

    def test_key_info_width_is_fixed(self):
        w = self.w
        width = w.key_info.width() or w.key_info.minimumWidth()
        for name in ("Vigenère", "Atbash", "OpenSSL AES (enc -pass)", "AES"):
            w._select_tool_by_name(name)
            self.assertEqual(w.key_info.minimumWidth(), w.key_info.maximumWidth())
            self.assertEqual(w.key_info.minimumWidth(), width, name)
        fm = w.key_info.fontMetrics()
        self.assertGreaterEqual(w.key_info.minimumWidth(),
                                fm.horizontalAdvance("bu araçta: Anahtar (bağ çözülü)"))

    def test_default_io_ratio_favours_output(self):
        w = self.w
        self.show()
        x, y = w.io_split.sizes()
        self.assertAlmostEqual(x / (x + y), 1 / 3, delta=0.05)

    def test_stale_badge_does_not_change_minimum(self):
        """Bayat rozeti pencerenin asgari genişliğine katılmaz; yer varsa görünür, şerittekilerle
        çakışmaz; adım eklenince (rozet kalkar) asgari aynı turda kesinleşir."""
        from PySide6.QtCore import QPoint, QRect
        w = self.w
        self.show()
        w.resize(1000, 650)
        w._select_tool_by_name("Vigenère")
        _env.pump(150)
        before = w.minimumSizeHint().width()
        w.input.setPlainText("attack at dawn")
        _env.pump(DEBOUNCE)
        hdr = w.out_box.header
        self.assertEqual(hdr.badge_text(), "güncel değil — Ctrl+Enter")
        self.assertEqual(w.minimumSizeHint().width(), before, "rozet asgariyi büyütmez")
        self.assertTrue(w.out_box.badge_shown(), "1000 px'te rozete yer var")
        self.assertTrue(hdr.badge.text().startswith("güncel değil"))

        def geo(x):
            return QRect(x.mapTo(hdr, QPoint(0, 0)), x.size())
        b = geo(hdr.badge)
        self.assertGreaterEqual(b.width(), hdr.badge.minimumSizeHint().width(), "kırpılmaz")
        for other in (hdr.toolbar, hdr.stats, w.out_box.title_label):
            self.assertFalse(b.intersects(geo(other)), other)
        # en dar pencerede rozet gizlenir (metni korunur); genişleyince geri gelir
        w.resize(before, 650)
        _env.pump(200)
        self.assertEqual(w.minimumSizeHint().width(), before)
        self.assertEqual(hdr.badge_text(), "güncel değil — Ctrl+Enter")
        if not w.out_box.badge_shown():
            w.resize(1000, 650)
            _env.pump(200)
            self.assertTrue(w.out_box.badge_shown())
        # adım ekleme rozeti kaldırır; asgari ara tur beklemeden kesin
        w._add_to_recipe("ROT13", as_child=False)
        now = w.minimumSizeHint().width()
        self.assertEqual(hdr.badge_text(), "")
        _env.pump(300)
        self.assertEqual(now, w.minimumSizeHint().width(), "adım eklemede ara değer yok")

    def test_minimum_settles_right_after_selection(self):
        w = self.w
        self.show()
        _env.pump(100)
        w._select_tool_by_name("Vigenère")
        now = w.minimumSizeHint().width()
        _env.pump(300)
        self.assertEqual(now, w.minimumSizeHint().width(), "asgari tek adımda kesinleşir")


if __name__ == "__main__":
    unittest.main()
