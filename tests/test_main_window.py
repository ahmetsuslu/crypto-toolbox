"""Ana pencere regresyon testleri: tek-araç/reçete etkileşimi, genel anahtar,
arama katlaması, favoriler, kalıcılık, alt pencerelerin ömrü."""
from tests import _env

import unittest
from pathlib import Path

from PySide6.QtCore import Qt

DEBOUNCE = 500      # girdi yazımı sonrası reçetenin yeniden çalışması için bekleme (ms)
TEXT = "ATTACKATDAWN"


class _Base(unittest.TestCase):
    def setUp(self):
        self.w = _env.make_window()

    def tearDown(self):
        _env.close_window(self.w)

    # ------------------------------------------------------------ yardımcılar
    def run_tool(self, name, text, **over):
        """Aracı doğrudan (GUI'siz) çalıştırır: beklenen değer üretmek için."""
        op = self.w.registry.get(name)
        vals = self.w._default_values(op)
        vals.update(over)
        return op.run(text, vals)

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

    def field(self, name):
        return self.w.params._widgets[name][1]

    def count_calls(self, attr):
        """self.w.<attr> çağrılarını sayar (örnek üzerinde sarmalar)."""
        calls = []
        orig = getattr(self.w, attr)

        def wrapper(*a, **k):
            calls.append((a, k))
            return orig(*a, **k)
        setattr(self.w, attr, wrapper)
        return calls

    def visible_tools(self):
        """Araç listesinde görünen araçların kayıt adları (UX planı Aşama 7: Favoriler
        görünümünde düz satırlar, Tümü'nde kategorilerin altı)."""
        out = []
        for i in range(self.w.tree.topLevelItemCount()):
            top = self.w.tree.topLevelItem(i)
            if top.isHidden():
                continue
            if top.data(0, Qt.UserRole):
                out.append(top.data(0, Qt.UserRole))
                continue
            out += [top.child(j).data(0, Qt.UserRole) for j in range(top.childCount())
                    if not top.child(j).isHidden()]
        return out


# --------------------------------------------------------------------------
class BruteShutdownTest(_Base):
    """guidiger-1 / guidiger-2: brute penceresi kapanışta güvenle durdurulur."""

    class FakeDialog:
        instances = []

        def __init__(self, *a, **k):
            self.calls = []
            type(self).instances.append(self)

        def shutdown(self):
            self.calls.append("shutdown")

        def close(self):
            self.calls.append("close")

        def __getattr__(self, name):          # setAttribute/show/raise_/activateWindow…
            if name.startswith("__"):
                raise AttributeError(name)
            return lambda *a, **k: None

    def test_close_event_shuts_down_running_brute_dialog(self):
        dlg = self.FakeDialog()
        self.w._brute_dlg = dlg
        self.w.close()
        self.assertIn("shutdown", dlg.calls)

    def test_close_event_tolerates_dialog_without_shutdown(self):
        class Old:
            pass
        self.w._brute_dlg = Old()
        self.w.close()                      # istisna atmamalı
        self.w._brute_dlg = None

    def test_close_event_tolerates_failing_shutdown(self):
        class Dead:
            def shutdown(self):
                raise RuntimeError("Internal C++ object already deleted.")
        self.w._brute_dlg = Dead()
        self.w.close()
        self.w._brute_dlg = None

    def test_second_brute_click_shuts_down_previous_dialog(self):
        import gui.main_window as mw
        real = mw.BruteForceDialog
        self.FakeDialog.instances = []
        mw.BruteForceDialog = self.FakeDialog
        try:
            self.w.input.setPlainText("SGVsbG8gV29ybGQ=")
            self.w._run_brute()
            first = self.w._brute_dlg
            self.assertIsInstance(first, self.FakeDialog)
            self.w._run_brute()
            self.assertIsNot(self.w._brute_dlg, first)
            self.assertEqual(first.calls[:2], ["shutdown", "close"],
                             "eski pencere önce durdurulmalı, sonra kapatılmalı")
        finally:
            mw.BruteForceDialog = real
            self.w._brute_dlg = None


# --------------------------------------------------------------------------
class SingleToolVsRecipeTest(_Base):
    """anapencere-1 / anapencere-9: tek-araç modunda reçete çıktıyı ezmez."""

    def _setup(self, live):
        self.w.live_chk.setChecked(live)
        self.w.input.setPlainText("Hello")
        self.root = self.add("Atbash")
        self.w._select_tool_by_name("ROT13")
        _env.pump(20)
        self.assertIsNone(self.w.current_step)
        self.assertEqual(self.w.output.toPlainText(), "Uryyb")

    def test_live_on_output_stays_with_selected_tool(self):
        self._setup(live=True)
        self.w.input.setPlainText("World")
        _env.pump(DEBOUNCE)
        self.assertEqual(self.w.output.toPlainText(), "Jbeyq", "çıktı seçili araca (ROT13) ait olmalı")
        self.assertIn("ROT13", self.w.statusBar().currentMessage())
        self.assertEqual(self.root["result"], "Dliow", "reçete (ağaç etiketleri) yine tazelenmeli")
        self.assertIn("Dliow", self.w._item_for[id(self.root)].text(1))

    def test_live_off_output_and_recipe_untouched(self):
        self._setup(live=False)
        runs = self.count_calls("_run_recipe")
        self.w.input.setPlainText("World")
        _env.pump(DEBOUNCE)
        self.assertEqual(self.w.output.toPlainText(), "Uryyb", "Canlı kapalıyken çıktı değişmemeli")
        self.assertEqual(runs, [], "Canlı kapalıyken tek-araç modunda reçete çalışmamalı")

    def test_swap_does_not_show_recipe_result(self):
        self._setup(live=True)
        self.w._swap()                       # girdi = 'Uryyb'
        _env.pump(DEBOUNCE)
        self.assertEqual(self.w.output.toPlainText(), "Hello")

    def test_recipe_run_button_refreshes_recipe_but_output_stays_with_tool(self):
        # UX planı Aşama 2: tek-araç modunda reçete YALNIZ ağaç etiketlerini günceller; çıktı
        # başlığında adı yazan araca (ROT13) aittir. Reçete sonucu adım seçilince görünür.
        self._setup(live=False)
        self.w.recipe_run.click()
        _env.pump(20)
        self.assertEqual(self.w.output.toPlainText(), "Uryyb")
        self.assertEqual(self.root["result"], "Svool")
        self.assertIn("Svool", self.w._item_for[id(self.root)].text(1))
        self.assertEqual(self.w.statusBar().currentMessage(), "Reçete: 1 adım")
        self.select_node(self.root)
        self.assertEqual(self.w.output.toPlainText(), "Svool")

    def test_node_selected_after_stale_input_is_fresh(self):
        self._setup(live=False)
        self.w.input.setPlainText("World")
        _env.pump(DEBOUNCE)
        self.select_node(self.root)
        self.assertEqual(self.root["result"], "Dliow")
        self.assertEqual(self.w.output.toPlainText(), "Dliow")


class RecipeRunCountTest(_Base):
    """anapencere-9: gereksiz çift çalıştırma yok; girdi yazımı geciktirilir."""

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText("Hello")
        _env.pump(20)

    def test_add_root_child_and_move_run_once_and_synchronously(self):
        runs = self.count_calls("_run_recipe")
        self.w.recipe_pick.setCurrentText("ROT13")
        self.w._add_picked(as_child=False)
        self.assertEqual(len(runs), 1, "kök ekleme reçeteyi bir kez çalıştırmalı")
        root = self.w.recipe[0]
        self.assertEqual(root["result"], "Uryyb", "sonuç ekleme anında hazır olmalı")
        self.w.recipe_pick.setCurrentText("Atbash")
        self.w._add_picked(as_child=True)
        self.assertEqual(len(runs), 2, "alt dal ekleme reçeteyi bir kez çalıştırmalı")
        self.assertEqual(root["children"][0]["result"], "Fibby")
        self.w.recipe_pick.setCurrentText("Atbash")
        self.w._add_picked(as_child=False)
        del runs[:]
        self.w._move_node(-1)
        self.assertEqual(len(runs), 1, "taşıma reçeteyi bir kez çalıştırmalı")
        self.assertEqual([r["op"].name for r in self.w.recipe], ["Atbash", "ROT13"])
        self.assertEqual(self.w.recipe[0]["result"], "Svool")

    def test_typing_in_root_node_is_debounced(self):
        root = self.add("ROT13")
        self.select_node(root)
        runs = self.count_calls("_run_recipe")
        for t in ("A", "AB", "ABC"):
            self.w.input.setPlainText(t)
        self.assertEqual(runs, [], "her tuşta eşzamanlı çalışmamalı")
        _env.pump(DEBOUNCE)
        self.assertEqual(len(runs), 1, "yazım durunca tek kez çalışmalı")
        self.assertEqual(self.w.recipe_src, "ABC")
        self.assertEqual(root["result"], "NOP")
        self.assertEqual(self.w.output.toPlainText(), "NOP")

    def test_pending_run_is_dropped_when_recipe_cleared(self):
        root = self.add("ROT13")
        self.select_node(root)
        self.w.input.setPlainText("ABC")
        self.w._recipe_clear()
        _env.pump(DEBOUNCE)
        self.assertEqual(self.w.statusBar().currentMessage(), "Reçete boşaltıldı")
        self.assertEqual(self.w.output.toPlainText(), "")

    def test_dead_helper_removed(self):
        self.assertFalse(hasattr(self.w, "_maybe_recipe_live"))


# --------------------------------------------------------------------------
class RecipeErrorTest(_Base):
    """anapencere-2: hata veren düğümün alt ağacı bayat sonuç göstermez."""

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText("aGVsbG8=")
        _env.pump(20)
        self.root = self.add("Base64")              # varsayılan yön: Decode
        self.child = self.add("MD5", self.root)
        self.grand = self.add("SHA-256", self.child)
        self.assertEqual(self.root["result"], "hello")
        self.good = self.grand["result"]
        self.assertTrue(self.good)
        self.select_node(self.root)
        self.w.input.setPlainText("hello")          # geçersiz base64
        _env.pump(DEBOUNCE)

    def test_whole_subtree_is_cleared(self):
        # UX planı Aşama 3: hata sonuç alanına yazılmaz (result=None, error_text)
        self.assertTrue(self.root["error"])
        self.assertIsNone(self.root["result"])
        self.assertTrue(self.root["error_text"])
        self.assertIsNone(self.child["result"])
        self.assertIsNone(self.grand["result"], "torunun eski sonucu sıfırlanmalı")
        self.assertEqual(self.grand["input"], "")
        self.assertNotIn(self.good[:20], self.w._item_for[id(self.grand)].text(1))

    def test_output_shows_error_not_stale_result(self):
        self.w._exit_node_mode()
        self.w._run_recipe()
        out = self.w.output.toPlainText()
        self.assertNotEqual(out, self.good)
        # UX planı Aşama 3: hata çıktı değildir — çıktı boş, hata bantta
        self.assertEqual(out, "")
        self.assertTrue(self.w.error_band.is_active())
        self.assertEqual(self.w.error_band.text(), self.w._node_error_text(self.root))
        msg = self.w.statusBar().currentMessage()
        self.assertIn("hata", msg.lower())
        self.assertIn("Base64", msg)
        self.w.recipe_run.click()
        self.assertEqual(self.w.output.toPlainText(), "")
        self.assertTrue(self.w.error_band.is_active())

    def test_child_of_failed_parent_gets_blank_input(self):
        self.select_node(self.child)
        self.assertEqual(self.w.input.toPlainText(), "", "hata metni girdi gibi yüklenmemeli")
        self.assertEqual(self.w.output.toPlainText(), "")
        self.select_node(self.grand)
        self.assertEqual(self.w.output.toPlainText(), "")
        self.assertEqual(self.w.input.toPlainText(), "")

    def test_recovers_when_input_is_valid_again(self):
        self.w.input.setPlainText("aGVsbG8=")
        _env.pump(DEBOUNCE)
        self.assertEqual(self.grand["result"], self.good)
        self.assertEqual(self.w.statusBar().currentMessage(), "Reçete: 3 adım")

    def test_error_in_middle_of_chain(self):
        # kök başarılı, ortadaki düğüm hata verir → yaprak temizlenir, çıktı hatayı gösterir
        self.w._recipe_clear()
        self.w.input.setPlainText("Hello")
        _env.pump(DEBOUNCE)
        root = self.add("ROT13")
        mid = self.add("Base64", root)              # 'Uryyb' geçersiz base64
        leaf = self.add("MD5", mid)
        self.assertEqual(root["result"], "Uryyb")
        self.assertTrue(mid["error"])
        self.assertIsNone(mid["result"])
        self.assertIsNone(leaf["result"])
        self.w._exit_node_mode()
        self.w._run_recipe()
        self.assertEqual(self.w.output.toPlainText(), "")
        self.assertEqual(self.w.error_band.text(), self.w._node_error_text(mid))


# --------------------------------------------------------------------------
class NodeIdentityTest(_Base):
    """anapencere-3: taşıma/silme kimlik (is) ile yapılır."""

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText("Hello")
        _env.pump(20)

    def test_move_second_of_identical_siblings_down(self):
        a = self.add("MD5")
        b = self.add("MD5")
        c = self.add("SHA-256")
        self.select_node(b)
        self.w._move_node(1)
        self.assertIs(self.w.recipe[2], b, "seçili düğüm SHA-256'nın altına geçmeli")
        self.assertIs(self.w.recipe[0], a)
        self.assertIs(self.w.recipe[1], c)
        self.assertIs(self.w.current_step, b)
        self.w._move_node(-1)
        self.w._move_node(-1)
        self.assertIs(self.w.recipe[0], b)

    def test_identical_branches_can_be_moved_and_removed(self):
        a = self.add("MD5")
        self.add("Base16 / Hex", a)
        b = self.add("MD5")
        self.add("Base16 / Hex", b)
        self.select_node(b)
        self.w._move_node(-1)                       # RecursionError atmamalı
        self.assertIs(self.w.recipe[0], b)
        self.select_node(b)
        self.w._step_remove()
        self.assertEqual(len(self.w.recipe), 1)
        self.assertIs(self.w.recipe[0], a)

    def test_remove_second_identical_leaf_removes_that_one(self):
        root = self.add("ROT13")
        c1 = self.add("MD5", root)
        c2 = self.add("MD5", root)
        self.select_node(c2)
        self.w._step_remove()
        self.assertEqual(len(root["children"]), 1)
        self.assertIs(root["children"][0], c1)


# --------------------------------------------------------------------------
class GlobalKeyTest(_Base):
    """anapencere-4 (+P4): genel anahtar tutarlı uygulanır."""

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText(TEXT)
        _env.pump(20)

    def _global(self, key, checked=True):
        self.w.use_global_key.setChecked(checked)
        self.w.global_key.setText(key)
        _env.pump(20)

    def test_manual_edit_of_key_field_is_honoured(self):
        self._global("LEMON")
        self.w._select_tool_by_name("Vigenère")
        self.assertEqual(self.field("key").text(), "LEMON")
        self.assertEqual(self.w.output.toPlainText(), self.run_tool("Vigenère", TEXT, key="LEMON"))
        # UX planı Aşama 3: bağlı alan salt-okunur; elle anahtar için bağ çözülür (zincir ikonu)
        self.assertTrue(self.field("key").isReadOnly())
        self.w.params.key_link_toggled.emit(False)
        self.field("key").setText("ZZZ")
        _env.pump(20)
        self.assertEqual(self.w.output.toPlainText(), self.run_tool("Vigenère", TEXT, key="ZZZ"),
                         "ekrandaki anahtar ile hesap uyuşmalı")
        self.w.run_op()
        self.assertEqual(self.w.output.toPlainText(), self.run_tool("Vigenère", TEXT, key="ZZZ"))
        # bağı çözülmüş araç genel anahtar değişince kendi değerinde kalır; bağlanınca izler
        self.w.global_key.setText("ORANGE")
        self.assertEqual(self.field("key").text(), "ZZZ")
        self.assertEqual(self.w.output.toPlainText(), self.run_tool("Vigenère", TEXT, key="ZZZ"))
        self.w.params.key_link_toggled.emit(True)
        self.assertEqual(self.field("key").text(), "ORANGE")
        self.assertEqual(self.w.output.toPlainText(), self.run_tool("Vigenère", TEXT, key="ORANGE"))

    def test_unchecked_global_key_touches_nothing(self):
        self.w._select_tool_by_name("Vigenère")
        self.field("key").setText("MYKEY")
        root = self.add("Vigenère")
        root_key = root["values"]["key"]
        self.w._select_tool_by_name("Vigenère")
        self.field("key").setText("MYKEY")
        _env.pump(20)
        runs = self.count_calls("run_op")
        rruns = self.count_calls("_run_recipe")
        self.w.global_key.setText("ABC")
        _env.pump(DEBOUNCE)
        self.assertEqual(runs, [], "kutu işaretsizken genel anahtar yazımı aracı çalıştırmamalı")
        self.assertEqual(rruns, [])
        self.assertEqual(self.field("key").text(), "MYKEY")
        self.assertEqual(root["values"]["key"], root_key)

    def test_unchecking_returns_to_own_values(self):
        # UX planı Aşama 3: genel anahtar alana yazılmaz; kutu kalkınca alanın kendi değeri
        # (değişmemiş) yeniden geçerli olur
        self.w._select_tool_by_name("Vigenère")
        own = self.field("key").text()
        self._global("LEMON")
        self.assertEqual(self.field("key").text(), "LEMON")
        self.w.use_global_key.setChecked(False)
        self.assertEqual(self.field("key").text(), own)
        self.assertFalse(self.field("key").isReadOnly())
        self.assertEqual(self.w.output.toPlainText(), self.run_tool("Vigenère", TEXT, key=own))

    def test_new_nodes_receive_global_key(self):
        # UX planı Aşama 3: yeni anahtarlı adım bağlı başlar; anahtar çalıştırmada çözülür,
        # saklı değere yazılmaz
        self._global("LEMON")
        default = self.w._default_values(self.w.registry.get("Vigenère"))["key"]
        n1 = self.add("Vigenère")
        self.assertTrue(n1["key_linked"])
        self.assertEqual(n1["values"]["key"], default)
        self.assertEqual(n1["result"], self.run_tool("Vigenère", TEXT, key="LEMON"))
        n2 = self.add("Vigenère", n1)
        self.assertTrue(n2["key_linked"])
        self.assertEqual(n2["result"], self.run_tool("Vigenère", n1["result"], key="LEMON"))
        n3 = self.add("OpenSSL AES (enc -pass)")
        self.assertTrue(n3["key_linked"])
        self.assertEqual(self.w._resolve_node(n3)["password"], "LEMON")
        n4 = self.add("MD5")
        self.assertFalse(n4["key_linked"])
        self.assertNotIn("LEMON", [str(v) for v in self.w._resolve_node(n4).values()])

    def test_global_key_change_reaches_all_nodes(self):
        self._global("LEMON")
        n1 = self.add("Vigenère")
        n2 = self.add("Vigenère", n1)
        n3 = self.add("OpenSSL AES (enc -pass)")
        self.select_node(n2)
        stored = [dict(n["values"]) for n in (n1, n2, n3)]
        self.w.global_key.setText("ORANGE")
        _env.pump(20)
        # UX planı Aşama 3: saklı değerler değişmez, çalıştırmada genel anahtar kullanılır
        self.assertEqual([n["values"] for n in (n1, n2, n3)], stored)
        self.assertEqual(self.w._resolve_node(n3)["password"], "ORANGE")
        self.assertEqual(self.field("key").text(), "ORANGE")
        r1 = self.run_tool("Vigenère", TEXT, key="ORANGE")
        self.assertEqual(n1["result"], r1)
        self.assertEqual(n2["result"], self.run_tool("Vigenère", r1, key="ORANGE"))

    def test_checking_box_applies_to_existing_nodes_in_single_tool_mode(self):
        n1 = self.add("Vigenère")
        self.w._select_tool_by_name("ROT13")
        _env.pump(20)
        tool_out = self.w.output.toPlainText()
        self.w.global_key.setText("LEMON")
        self.w.use_global_key.setChecked(True)
        _env.pump(20)
        self.assertEqual(n1["result"], self.run_tool("Vigenère", TEXT, key="LEMON"))
        self.assertEqual(self.w.output.toPlainText(), tool_out, "tek-araç çıktısı ezilmemeli")

    def test_manual_edit_in_node_survives_reselect(self):
        self._global("LEMON")
        n1 = self.add("Vigenère")
        n2 = self.add("Vigenère")
        self.select_node(n1)
        self.w.params.key_link_toggled.emit(False)      # UX planı Aşama 3: elle anahtar = bağsız
        self.field("key").setText("ZZZ")
        _env.pump(20)
        self.select_node(n2)
        self.select_node(n1)
        self.assertEqual(self.field("key").text(), "ZZZ")
        self.assertEqual(n1["result"], self.run_tool("Vigenère", TEXT, key="ZZZ"))
        self.assertEqual(n2["result"], self.run_tool("Vigenère", TEXT, key="LEMON"))

    def test_run_button_in_node_mode_matches_node_result(self):
        self._global("LEMON")
        n1 = self.add("Vigenère")
        n2 = self.add("Vigenère", n1)
        self.select_node(n1)
        self.w.params.key_link_toggled.emit(False)      # UX planı Aşama 3: elle anahtar = bağsız
        self.field("key").setText("KEY")
        _env.pump(20)
        self.select_node(n2)
        self.select_node(n1)
        self.w.run_btn.click()
        _env.pump(20)
        self.assertEqual(self.w.output.toPlainText(), n1["result"])
        self.assertEqual(n1["result"], self.run_tool("Vigenère", TEXT, key="KEY"))
        self.assertIn(n1["result"][:20], self.w._item_for[id(n1)].text(1))

    def test_run_button_in_node_mode_keeps_rich_view_for_rich_tools(self):
        from core.operation import Operation

        class FakeRich(Operation):
            name = "Sahte zengin araç"

            def run(self, data, p):
                return "duz:" + data

            def rich(self, data, p):
                return {"girdi": data}

        node = self.w._new_node(FakeRich(), None)
        self.w.recipe.append(node)
        self.w._rebuild_recipe_tree(select=node)
        seen = []
        self.w.output.set_magic = seen.append
        try:
            self.w.run_btn.click()
        finally:
            del self.w.output.set_magic
        self.assertEqual(node["result"], "duz:" + TEXT)
        self.assertEqual(seen, [{"girdi": TEXT}], "zengin görünüm düğümün kendi girdisiyle çizilmeli")

    def test_key_from_pinboard_runs_recipe_once(self):
        n1 = self.add("Vigenère")
        self.select_node(n1)
        runs = self.count_calls("_run_recipe")
        self.w._set_global_key_from_pin("PINKEY")
        _env.pump(20)
        self.assertEqual(len(runs), 1)
        self.assertTrue(self.w.use_global_key.isChecked())
        self.assertEqual(self.w.global_key.text(), "PINKEY")
        self.assertEqual(n1["result"], self.run_tool("Vigenère", TEXT, key="PINKEY"))
        self.assertEqual(self.field("key").text(), "PINKEY")

    def test_reset_params_reapplies_global_key(self):
        self._global("LEMON")
        self.w._select_tool_by_name("Vigenère")
        self.field("key").setText("ZZZ")
        self.w._reset_params()
        self.assertEqual(self.field("key").text(), "LEMON")
        self.assertEqual(self.w.output.toPlainText(), self.run_tool("Vigenère", TEXT, key="LEMON"))


# --------------------------------------------------------------------------
class PersistToolParamsTest(_Base):
    """capraz-2: tek-araç parametreleri oturumlar arasında korunur."""

    def test_single_tool_params_survive_restart(self):
        cipher = self.run_tool("Vigenère", TEXT, key="LEMON", direction="Encode")
        self.w._select_tool_by_name("Vigenère")
        self.w.input.setPlainText(cipher)
        self.field("key").setText("LEMON")
        _env.pump(20)
        self.assertEqual(self.w.output.toPlainText(), TEXT)
        _env.close_window(self.w)
        self.w = _env.make_window(fresh=False)
        _env.pump(300)
        self.assertEqual(self.w.current_op.name, "Vigenère")
        self.assertEqual(self.w.params.values()["key"], "LEMON")
        self.assertEqual(self.w.output.toPlainText(), TEXT)

    def test_restored_params_do_not_leak_into_other_tools(self):
        self.w._select_tool_by_name("Vigenère")
        self.field("key").setText("LEMON")
        _env.close_window(self.w)
        self.w = _env.make_window(fresh=False)
        _env.pump(300)
        self.w._select_tool_by_name("Beaufort")
        self.assertNotEqual(self.field("key").text(), "LEMON")
        # UX planı Aşama 5: aracın son parametreleri (toolParams) yeniden seçimde de gelir
        self.w._select_tool_by_name("Vigenère")
        self.assertEqual(self.field("key").text(), "LEMON")

    def test_corrupt_saved_params_are_ignored(self):
        self.w._select_tool_by_name("Vigenère")
        _env.close_window(self.w)
        st = self.w._settings()
        for bad in ("{bozuk", "[1, 2]", '{"key": ["x"], "direction": 5, "yok": 1}'):
            st.setValue("lastToolParams", bad)
            st.sync()
            w = _env.make_window(fresh=False)
            _env.pump(200)
            self.assertEqual(w.current_op.name, "Vigenère")
            self.assertIn("key", w.params.values())
            w.deleteLater()                 # kapatmadan (kaydetmeden) at → bozuk kayıt kalsın
            _env.pump(10)
        self.w = _env.make_window(fresh=False)

    def test_node_mode_does_not_save_tool_params(self):
        self.w.input.setPlainText(TEXT)
        n = self.add("Vigenère")
        self.select_node(n)
        self.field("key").setText("DUGUM")
        _env.close_window(self.w)
        self.assertEqual(self.w._settings().value("lastToolParams", "x", type=str), "",
                         "düğüm değerleri tek-araç parametresi olarak kaydedilmemeli")
        self.w = _env.make_window(fresh=False)
        _env.pump(300)
        self.assertEqual(self.w.recipe[0]["values"]["key"], "DUGUM")
        # anapencere-13: düğüm modu geri yüklenir → panel DÜĞÜMÜN değerini gösterir …
        self.assertIs(self.w.current_step, self.w.recipe[0])
        self.assertEqual(self.w.params.values().get("key"), "DUGUM")
        # … ama aynı adlı ARAÇ seçilince düğümün anahtarı araca sızmaz
        self.w._select_tool_by_name("Vigenère")
        self.assertIsNone(self.w.current_step)
        self.assertNotEqual(self.w.params.values().get("key"), "DUGUM")


# --------------------------------------------------------------------------
class FavoriteToggleTest(_Base):
    """anapencere-7: favori değişimi oturum durumunu bozmaz."""

    def _collapsed(self):
        return [self.w.tree.topLevelItem(i).text(0)
                for i in range(self.w.tree.topLevelItemCount())
                if not self.w.tree.topLevelItem(i).isExpanded()]

    def test_toggle_keeps_params_output_filter_and_collapse(self):
        # UX planı Aşama 7: Tümü görünümü; kategoriler kayıtlı açık / kapalı durumuyla gelir
        self.w.view_switch.set_view("all")
        self.w.input.setPlainText(TEXT)
        self.w._select_tool_by_name("Vigenère")
        self.field("key").setText("MYKEY")
        _env.pump(20)
        out = self.w.output.toPlainText()
        self.assertEqual(out, self.run_tool("Vigenère", TEXT, key="MYKEY"))
        for i in range(self.w.tree.topLevelItemCount()):
            top = self.w.tree.topLevelItem(i)
            top.setExpanded(top.text(0) != "Analiz")
        self.assertEqual(self._collapsed(), ["Analiz"])
        self.w.search.setText("vig")
        vis = self.visible_tools()
        self.assertTrue(0 < len(vis) < 10)
        searching = self._collapsed()
        runs = self.count_calls("run_op")
        self.w._set_favorite("Base64", False)       # İLGİSİZ bir araç
        _env.pump(20)
        self.assertEqual(self.field("key").text(), "MYKEY", "parametreler sıfırlanmamalı")
        self.assertEqual(self.w.output.toPlainText(), out)
        self.assertEqual(runs, [], "araç yeniden çalıştırılmamalı")
        self.assertEqual(self.visible_tools(), vis, "arama filtresi korunmalı")
        self.assertEqual(self._collapsed(), searching)
        self.assertEqual(self.w.current_op.name, "Vigenère")
        cur = self.w.tree.currentItem()
        self.assertIsNotNone(cur, "ağaç seçimi korunmalı")
        self.assertEqual(cur.data(0, Qt.UserRole), "Vigenère")
        self.w.search.setText("")
        self.assertEqual(self._collapsed(), ["Analiz"], "daraltılmış kategori korunmalı")
        self.w._set_favorite("Base64", True)
        self.assertEqual(self.field("key").text(), "MYKEY")

    def test_toggle_on_selected_favorite_keeps_state(self):
        from gui.tool_list import FAVORITE_ROLE
        self.w.input.setPlainText(TEXT)
        self.w.view_switch.set_view("all")
        self.w._select_tool_by_name("Vigenère")
        self.field("key").setText("MYKEY")
        cur = self.w.tree.currentItem()
        self.assertTrue(cur.data(0, FAVORITE_ROLE), "Tümü'nde favori yıldızı")
        self.w._set_favorite("Vigenère", False)
        self.assertEqual(self.field("key").text(), "MYKEY")
        cur = self.w.tree.currentItem()
        self.assertIsNotNone(cur)
        self.assertEqual(cur.data(0, Qt.UserRole), "Vigenère")
        self.assertEqual(cur.parent().text(0), "Klasik")
        self.assertFalse(cur.data(0, FAVORITE_ROLE))
        # Favoriler görünümünde seçili favori çıkarılınca satırı kalkar; araç açık kalır
        self.w._set_favorite("Vigenère", True)
        self.w.view_switch.set_view("favorites")
        self.w._select_tool_by_name("Vigenère")
        self.assertEqual(self.w.tree.currentItem().data(0, Qt.UserRole), "Vigenère")
        self.w._set_favorite("Vigenère", False)
        self.assertNotIn("Vigenère", self.visible_tools())
        self.assertEqual(self.w.current_op.name, "Vigenère")
        self.assertEqual(self.field("key").text(), "MYKEY")

    def test_toggle_in_node_mode_stays_in_node_mode(self):
        self.w.input.setPlainText(TEXT)
        root = self.add("Vigenère")
        child = self.add("MD5", root)
        self.select_node(child)
        self.assertTrue(self.w.input.isReadOnly())
        self.w._set_favorite("MD5", False)
        _env.pump(20)
        self.assertIs(self.w.current_step, child)
        self.assertIsNotNone(self.w.recipe_tree.currentItem())
        self.assertTrue(self.w.input.isReadOnly())
        self.assertEqual(self.w.mode_badge.text(), "REÇETE ADIMI")
        self.assertEqual(self.w.op_title.text(), "Reçete › Vigenère › MD5")
        self.assertIsNone(self.w.tree.currentItem())


# --------------------------------------------------------------------------
class TurkishSearchTest(_Base):
    """capraz-4: arama Türkçe harfleri/aksanları katlar."""

    def test_filter_tree_folds_turkish_letters(self):
        cases = {
            "ikili": ["İkili (Binary)", "İki sembollü ikili (a/b → metin)"],
            "IKILI": ["İkili (Binary)", "İki sembollü ikili (a/b → metin)"],
            "İkili": ["İkili (Binary)", "İki sembollü ikili (a/b → metin)"],
            "ingilizce": ["İngilizce skoru (χ²)"],
            "İNGİLİZCE": ["İngilizce skoru (χ²)"],
            "kirp": ["Kırp (trim)"],
            "KIRP": ["Kırp (trim)"],
            "kırp": ["Kırp (trim)"],
            "SUTUN": ["Sütun transpozisyonu"],
            "vigenere": ["Vigenère"],
            "Vigenère": ["Vigenère"],
        }
        for query, expect in cases.items():
            self.w.search.setText(query)
            vis = self.visible_tools()
            for name in expect:
                self.assertIn(name, vis, f"'{query}' → {name} bulunmalı")
        self.w.search.setText("zzzyokboyle")
        self.assertEqual(self.visible_tools(), [])
        self.w.search.setText("")                   # arama boşalınca seçili görünüme döner
        self.assertEqual(self.visible_tools(), [n for n in self.w.favorites
                                                if self.w.registry.get(n) is not None])
        self.w.view_switch.set_view("all")
        self.assertEqual(len(self.visible_tools()), len(self.w.registry.all()))

    def test_filter_matches_category_name(self):
        self.w.search.setText("ozet")
        vis = self.visible_tools()
        self.assertIn("SHA-256", vis)
        self.assertIn("MD5", vis)
        self.assertNotIn("ROT13", vis)

    def test_recipe_picker_completions_fold(self):
        le = self.w.recipe_pick.lineEdit()
        comp = self.w.recipe_pick.completer()

        def offered(text):
            # UX planı Aşama 6a: FoldCompleter yazılanı katlayıp adın İÇİNDE arar
            le.setText(text)
            comp.setCompletionPrefix(text)
            m = comp.completionModel()
            return [m.data(m.index(r, 0)) for r in range(m.rowCount())]

        self.assertIn("İngilizce skoru (χ²)", offered("ingilizce"))
        ikili = offered("ikili")
        for name in ("İkili (Binary)", "İki sembollü ikili (a/b → metin)"):
            self.assertIn(name, ikili)
        self.assertNotIn("ROT13", ikili)
        self.assertIn("Kırp (trim)", offered("KIRP"))
        self.assertIn("Vigenère", offered("vigenere"))
        self.assertEqual(offered("zzzyokboyle"), [])

    def test_add_picked_resolves_folded_name(self):
        self.w.input.setPlainText("Hello")
        self.w.recipe_pick.setCurrentIndex(-1)
        self.w.recipe_pick.setEditText("vigenere")
        self.w._add_picked(as_child=False)
        self.assertEqual([r["op"].name for r in self.w.recipe], ["Vigenère"])
        self.w.recipe_pick.setEditText("ingilizce")      # tek eşleşme (içerir)
        self.w._add_picked(as_child=False)
        self.assertEqual(self.w.recipe[-1]["op"].name, "İngilizce skoru (χ²)")
        n = len(self.w.recipe)
        self.w.recipe_pick.setEditText("ikili")          # belirsiz → eklenmez
        self.w._add_picked(as_child=False)
        self.assertEqual(len(self.w.recipe), n)
        self.w.recipe_pick.setEditText("zzzyokboyle")
        self.w._add_picked(as_child=False)
        self.assertEqual(len(self.w.recipe), n)


# --------------------------------------------------------------------------
class ChildDialogLifetimeTest(_Base):
    """guidiger-5 (ana pencere payı): kapatılan alt pencereler birikmez."""

    def test_flow_dialogs_are_deleted_on_close(self):
        from gui.flow import FlowDialog
        for _ in range(3):
            self.w._open_flow([("ROT13", "—", "Uryyb")], "Hello")
            self.w._flow_dlg.close()
            _env.pump(30)
        self.assertEqual(self.w.findChildren(FlowDialog), [])

    def test_spiral_views_are_deleted_on_close(self):
        from gui.spiral_view import SpiralView
        self.w._select_tool_by_name("Spiral kodlama")
        self.w.input.setPlainText("ABCDEFGHIJKLMNOP")
        for _ in range(2):
            self.w._open_spiral_view()
            self.w._spiral_dlg.close()
            _env.pump(30)
        self.assertEqual(self.w.findChildren(SpiralView), [])


class PinFromTest(_Base):
    """guidiger-9 (ana pencere payı): paragraf ayırıcı kaçış dizisiyle yazılı, davranış aynı."""

    def test_source_has_no_invisible_paragraph_separator(self):
        src = (Path(_env.ROOT) / "gui" / "main_window.py").read_text(encoding="utf-8")
        self.assertNotIn(chr(0x2029), src)
        self.assertIn("\\u2029", src)

    def test_multiline_selection_is_pinned_with_newlines(self):
        self.w.input.setPlainText("satir1\nsatir2")
        self.w.input.selectAll()
        before = len(self.w.pinboard.all_texts())
        self.w._pin_from(self.w.input)
        texts = self.w.pinboard.all_texts()
        self.assertEqual(len(texts), before + 1)
        self.assertIn("satir1\nsatir2", texts)


# --------------------------------------------------------------------------
class ChildNodeInputGuardTest(_Base):
    """anapencere-6 / guidiger-8: çocuk düğümde (salt-okunur girdi) girdiye yazılamaz."""

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText("Hello")
        _env.pump(20)
        self.root = self.add("ROT13")
        self.child = self.add("Atbash", self.root)
        self.select_node(self.child)
        self.assertTrue(self.w.input.isReadOnly())
        self.assertEqual(self.w.input.toPlainText(), "Uryyb")

    def _writers(self):
        w = self.w
        return [w.to_upper_btn, w.to_lower_btn, w.strip_ws_btn, w.swap_btn, w.clear_btn]

    def _assert_untouched(self):
        self.assertEqual(self.w.input.toPlainText(), "Uryyb")
        self.assertEqual(self.w.output.toPlainText(), "Fibby")
        self.assertEqual(self.w.recipe_src, "Hello")
        self.assertEqual(self.child["result"], "Fibby")

    def test_writer_buttons_disabled_in_child_node(self):
        for b in self._writers():
            self.assertFalse(b.isEnabled(), b.text())
            b.click()
        _env.pump(DEBOUNCE)
        self._assert_untouched()

    def test_writer_buttons_enabled_again_outside_child_node(self):
        self.select_node(self.root)
        self.assertTrue(all(b.isEnabled() for b in self._writers()))
        self.select_node(self.child)
        self.assertFalse(any(b.isEnabled() for b in self._writers()))
        self.w._select_tool_by_name("ROT13")
        self.assertTrue(all(b.isEnabled() for b in self._writers()))
        self.select_node(self.child)
        self.w._step_remove()
        self.assertTrue(all(b.isEnabled() for b in self._writers()))

    def test_direct_slots_are_rejected_in_child_node(self):
        self.w._swap()
        _env.pump(DEBOUNCE)
        self._assert_untouched()
        self.assertIn("salt-okunur", self.w.statusBar().currentMessage())

    def test_pinboard_to_input_is_not_silent_in_child_node(self):
        # UX planı Aşama 2: reddetmek yerine reçete kaynağının değişip değişmeyeceğini sorar;
        # Hayır → hiçbir şey değişmez (Evet yolu: tests/test_modes.py).
        from unittest import mock
        from PySide6.QtWidgets import QMessageBox
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.No) as q:
            self.w.pinboard.send_to_input.emit("PINNED")
        _env.pump(DEBOUNCE)
        self.assertEqual(q.call_count, 1)
        self._assert_untouched()

    def test_pinboard_to_input_updates_recipe_source_in_root_node(self):
        self.select_node(self.root)
        self.w.pinboard.send_to_input.emit("PINNED")
        _env.pump(DEBOUNCE)
        self.assertEqual(self.w.input.toPlainText(), "PINNED")
        self.assertEqual(self.w.recipe_src, "PINNED")
        self.assertEqual(self.root["result"], "CVAARQ")
        self.assertEqual(self.w.output.toPlainText(), "CVAARQ")

    def test_pinboard_to_input_keeps_undo_history(self):
        self.w._recipe_clear()
        self.w.live_chk.setChecked(True)
        self.w._select_tool_by_name("ROT13")
        self.w.input.setPlainText("")
        self.w.input.insertPlainText("ilk metin")       # kullanıcı yazımı gibi (geri alınabilir)
        _env.pump(20)
        self.w.pinboard.send_to_input.emit("PINNED")
        _env.pump(DEBOUNCE)
        self.assertEqual(self.w.input.toPlainText(), "PINNED")
        self.assertEqual(self.w.output.toPlainText(), "CVAARQ")
        self.assertTrue(self.w.input.document().isUndoAvailable(), "Ctrl+Z eski girdiyi geri getirmeli")
        self.w.input.undo()
        self.assertEqual(self.w.input.toPlainText(), "ilk metin")

    def test_writer_buttons_work_in_single_tool_mode(self):
        self.w._recipe_clear()
        self.w.live_chk.setChecked(True)
        self.w._select_tool_by_name("ROT13")
        self.w.input.setPlainText("He llo\nWor ld")
        _env.pump(20)
        self.w.to_upper_btn.click()
        self.assertEqual(self.w.input.toPlainText(), "HE LLO\nWOR LD")
        self.w.to_lower_btn.click()
        self.assertEqual(self.w.input.toPlainText(), "he llo\nwor ld")
        self.w.strip_ws_btn.click()
        self.assertEqual(self.w.input.toPlainText(), "helloworld")
        self.assertEqual(self.w.recipe_src, "helloworld")
        _env.pump(DEBOUNCE)
        self.assertEqual(self.w.output.toPlainText(), "uryybjbeyq")
        self.w.swap_btn.click()
        self.assertEqual(self.w.input.toPlainText(), "uryybjbeyq")
        self.w.clear_btn.click()
        self.assertEqual(self.w.input.toPlainText(), "")
        _env.pump(DEBOUNCE)
        self.assertEqual(self.w.output.toPlainText(), "")
        self.assertEqual(self.w.recipe_src, "")


# --------------------------------------------------------------------------
class StatsTest(_Base):
    """anapencere-8 / anapencere-10: istatistik satırı geciktirilir ve bayat kalmaz."""

    def _count_stats(self):
        calls = []
        orig = type(self.w)._text_stats

        def wrapper(s):
            calls.append(len(s))
            return orig(s)
        self.w._text_stats = wrapper
        return calls

    def test_output_stats_not_recomputed_per_chunk(self):
        _env.pump(400)
        calls = self._count_stats()
        cur = self.w.output.textCursor()
        for i in range(60):                     # RichOutput gibi parça parça yazım
            cur.insertText(f"parca {i}\n")
        self.assertLessEqual(len(calls), 1, "her parçada tüm metin yeniden sayılmamalı")
        _env.pump(400)
        self.assertLessEqual(len(calls), 2)
        self.assertEqual(self.w.out_stats.text(),
                         type(self.w)._text_stats(self.w.output.toPlainText()))

    def test_input_stats_not_recomputed_per_keystroke(self):
        _env.pump(400)
        calls = self._count_stats()
        for i in range(30):
            self.w.input.insertPlainText("x")
        self.assertLessEqual(len(calls), 1)
        _env.pump(400)
        self.assertLessEqual(len(calls), 2)
        self.assertIn("30 karakter", self.w.in_stats.text())

    def test_input_stats_follow_node_switches(self):
        self.w.input.setPlainText("hello3")
        _env.pump(400)
        self.assertIn("6 karakter", self.w.in_stats.text())
        root = self.add("MD5")
        child = self.add("ROT13", root)
        self.select_node(child)
        _env.pump(400)
        shown = self.w.input.toPlainText()
        self.assertEqual(len(shown), 32)
        self.assertEqual(self.w.in_stats.text(), type(self.w)._text_stats(shown),
                         "çocuk düğümde istatistik ebeveyn sonucuna ait olmalı")
        self.w._step_remove()                   # _exit_node_mode yolu
        _env.pump(400)
        self.assertEqual(self.w.in_stats.text(), type(self.w)._text_stats("hello3"))
        self.select_node(self.add("ROT13", root))
        _env.pump(400)
        self.assertIn("32 karakter", self.w.in_stats.text())
        self.w._select_tool_by_name("ROT13")    # _on_select yolu
        _env.pump(400)
        self.assertEqual(self.w.in_stats.text(), type(self.w)._text_stats("hello3"))

    def test_text_stats_content(self):
        ts = type(self.w)._text_stats
        self.assertEqual(ts(""), "boş")
        self.assertIn("en sık: 'a' ×1", ts("\t\t\ta"))
        self.assertIn("3 boşluk", ts("\t\t\ta"))
        self.assertNotIn("en sık", ts(" \t\n"))


# --------------------------------------------------------------------------
class ExitNodeModeTest(_Base):
    """anapencere-11: düğüm silinince/reçete temizlenince orta panel silinen düğümde kalmaz;
    boş girdide araç seçmek önceki aracın çıktısını bırakmaz."""

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText("Hello")
        _env.pump(20)

    def _assert_no_tool(self):
        self.assertIsNone(self.w.current_step)
        self.assertIsNone(self.w.current_op)
        self.assertEqual(self.w.mode_badge.text(), "ARAÇ SEÇİLMEDİ")
        self.assertEqual(self.w.op_title.text(), "Soldan bir araç seçin")
        self.assertFalse(self.w.start_btn.isHidden())
        self.assertEqual(self.w.op_desc.text(), "")
        self.assertEqual(self.w.params.values(), {})
        self.assertFalse(self.w.input.isReadOnly())

    def test_removing_node_leaves_no_stale_node_panel(self):
        root = self.add("ROT13")
        child = self.add("Vigenère", root)
        self.select_node(child)
        self.assertEqual(self.w.op_title.text(), "Reçete › ROT13 › Vigenère")
        self.w._step_remove()
        _env.pump(20)
        self._assert_no_tool()
        self.assertEqual(self.w.output.toPlainText(), "Uryyb", "kalan reçetenin sonucu gösterilir")
        runs = self.count_calls("run_op")
        self.w._after_param_edit()              # silinen düğümün aracı artık çalıştırılmaz
        self.assertEqual(self.w.output.toPlainText(), "Uryyb")
        self.assertEqual(len(runs), 0)

    def test_typing_after_removal_refreshes_recipe_output(self):
        root = self.add("ROT13")
        child = self.add("Atbash", root)
        self.select_node(child)
        self.w._step_remove()
        self.w.input.setPlainText("World")
        _env.pump(DEBOUNCE)
        self.assertEqual(root["result"], "Jbeyq")
        self.assertEqual(self.w.output.toPlainText(), "Jbeyq")
        self.w.live_chk.setChecked(True)        # Canlı açıkken de "önce araç seçin" uyarısı yok
        self.w.input.setPlainText("Hello")
        self.assertNotIn("araç seçin", self.w.statusBar().currentMessage())
        _env.pump(DEBOUNCE)
        self.assertEqual(self.w.output.toPlainText(), "Uryyb")
        self.assertEqual(self.w.statusBar().currentMessage(), "Reçete: 1 adım")

    def test_clearing_recipe_in_node_mode_resets_panel(self):
        root = self.add("ROT13")
        self.select_node(root)
        self.w._recipe_clear()
        _env.pump(20)
        self._assert_no_tool()
        self.assertEqual(self.w.output.toPlainText(), "")
        self.assertEqual(self.w.statusBar().currentMessage(), "Reçete boşaltıldı")

    def test_no_tool_state_is_not_saved_as_last_tool(self):
        root = self.add("ROT13")
        self.select_node(root)
        self.w._step_remove()
        _env.close_window(self.w)
        self.assertEqual(self.w._settings().value("lastTool", "x", type=str), "")
        self.w = _env.make_window(fresh=False)

    def test_clearing_recipe_keeps_single_tool_state(self):
        self.w._select_tool_by_name("ROT13")
        _env.pump(20)
        self.assertEqual(self.w.output.toPlainText(), "Uryyb")
        self.w._recipe_clear()                  # reçete zaten boş
        self.assertEqual(self.w.output.toPlainText(), "Uryyb", "tek-araç çıktısı silinmemeli")
        self.assertEqual(self.w.current_op.name, "ROT13")
        self.assertEqual(self.w.op_title.text(), "ROT13")
        self.add("Atbash")
        self.w._select_tool_by_name("ROT13")
        _env.pump(20)
        self.w._recipe_clear()                  # reçete dolu ama çıktı araca ait
        self.assertEqual(self.w.recipe, [])
        self.assertEqual(self.w.output.toPlainText(), "Uryyb")
        self.assertEqual(self.w.current_op.name, "ROT13")
        self.assertEqual(self.w.statusBar().currentMessage(), "Reçete boşaltıldı")

    def test_selecting_tool_with_empty_input_clears_stale_output(self):
        self.w._select_tool_by_name("MD5")
        _env.pump(20)
        md5 = self.w.output.toPlainText()
        self.assertEqual(len(md5), 32)
        self.w.input.setPlainText("")           # Canlı kapalı: çıktı yerinde kalır
        _env.pump(20)
        self.assertEqual(self.w.output.toPlainText(), md5)
        self.w._select_tool_by_name("SHA-256")
        _env.pump(20)
        self.assertEqual(self.w.op_title.text(), "SHA-256")
        self.assertEqual(self.w.output.toPlainText(), "", "önceki aracın çıktısı kalmamalı")
        self.assertIn("Girdi boş", self.w.statusBar().currentMessage())

    def test_whitespace_only_input_still_runs_tool(self):
        self.w._select_tool_by_name("MD5")
        _env.pump(20)
        self.w.input.setPlainText(" \t \n")
        _env.pump(20)
        self.w._select_tool_by_name("SHA-256")
        _env.pump(20)
        self.assertEqual(self.w.output.toPlainText(), self.run_tool("SHA-256", " \t \n"))


# --------------------------------------------------------------------------
class PersistenceRobustnessTest(_Base):
    """anapencere-13 / guidiger-11: kalıcılık tutarlı ve bozuk kayda dayanıklı."""

    def reopen(self, ms=300):
        _env.close_window(self.w)
        self.w = _env.make_window(fresh=False)
        _env.pump(ms)

    def seed(self, **values):
        """Pencereyi kapatır, ayar dosyasına değer yazar, yeniden açar."""
        _env.close_window(self.w)
        st = self.w._settings()
        for k, v in values.items():
            st.setValue(k, v)
        st.sync()
        self.w = _env.make_window(fresh=False)
        _env.pump(300)

    # (a) ---------------------------------------------------------------
    def test_oversized_recipe_source_is_not_saved(self):
        big = "A" * 500_001
        self.w.input.setPlainText(big)
        self.w._select_tool_by_name("MD5")
        _env.pump(20)
        md5 = self.w.output.toPlainText()
        self.assertEqual(len(md5), 32)
        self.assertEqual(len(self.w.recipe_src), len(big))
        _env.close_window(self.w)
        st = self.w._settings()
        self.assertEqual(st.value("inputText", "x", type=str), "")
        self.assertEqual(st.value("recipeSrc", "x", type=str), "",
                         "500k sınırı reçete kaynağı için de geçerli olmalı")
        ini = Path(_env.HOME) / "settings.ini"
        self.assertLess(ini.stat().st_size, 100_000)
        self.w = _env.make_window(fresh=False)
        _env.pump(300)
        self.assertEqual(self.w.recipe_src, "")
        self.assertEqual(self.w.input.toPlainText(), "")
        self.assertEqual(self.w.current_op.name, "MD5")
        self.assertEqual(self.w.output.toPlainText(), md5,
                         "açılışta girdi boş diye KAYITLI çıktı silinmemeli")

    def test_normal_recipe_source_is_saved(self):
        self.w.input.setPlainText("Hello")
        self.add("ROT13")
        self.reopen()
        self.assertEqual(self.w.recipe_src, "Hello")
        self.assertEqual(self.w.recipe[0]["result"], "Uryyb")

    # (b) ---------------------------------------------------------------
    def test_child_node_mode_is_restored(self):
        self.w.input.setPlainText("hello")
        root = self.add("Atbash")
        child = self.add("Vigenère", root)
        self.select_node(child)
        self.field("key").setText("NODEKEY")
        _env.pump(20)
        out = self.w.output.toPlainText()
        self.assertEqual(out, self.run_tool("Vigenère", "svool", key="NODEKEY"))
        self.reopen()
        node = self.w.recipe[0]["children"][0]
        self.assertIs(self.w.current_step, node, "kapanıştaki düğüm yeniden seçilmeli")
        self.assertEqual(self.w.op_title.text(), "Reçete › Atbash › Vigenère")
        self.assertEqual(self.field("key").text(), "NODEKEY")
        self.assertTrue(self.w.input.isReadOnly())
        self.assertEqual(self.w.input.toPlainText(), "svool")
        self.assertEqual(self.w.output.toPlainText(), out)
        self.assertIs(self.w.recipe_tree.currentItem(), self.w._item_for[id(node)])
        self.assertIsNone(self.w.tree.currentItem())
        self.assertEqual(self.w.recipe_src, "hello")

    def test_root_node_mode_is_restored_and_runs_recipe_once(self):
        self.w.input.setPlainText("hello")
        self.add("Atbash")
        second = self.add("ROT13")
        self.select_node(second)
        _env.close_window(self.w)
        from gui.main_window import MainWindow
        runs = []
        orig = MainWindow._run_recipe

        def counted(win, *a, **k):
            runs.append(1)
            return orig(win, *a, **k)
        MainWindow._run_recipe = counted
        try:
            self.w = _env.make_window(fresh=False)
            _env.pump(300)
        finally:
            MainWindow._run_recipe = orig
        self.assertIs(self.w.current_step, self.w.recipe[1])
        self.assertFalse(self.w.input.isReadOnly())
        self.assertEqual(self.w.output.toPlainText(), "uryyb")
        self.assertEqual(len(runs), 1, "açılışta reçete bir kez çalışmalı")

    def test_stale_node_path_falls_back_to_tool(self):
        self.w.input.setPlainText("hello")
        root = self.add("Atbash")
        self.select_node(root)
        for bad in ("[5]", "[0, 3]", "[true]", '"x"', "{bozuk", "[]", '[0, "a"]'):
            self.seed(lastNode=bad, lastTool="Atbash")
            self.assertIsNone(self.w.current_step, bad)
            self.assertEqual(self.w.current_op.name, "Atbash", bad)
            self.assertEqual(self.w.op_title.text(), "Atbash", bad)
            self.w.recipe_tree.setCurrentItem(self.w._item_for[id(self.w.recipe[0])])
        # yol geçerli ama o konumda artık başka araç var → araç adına göre seç
        self.seed(lastNode="[0]", lastTool="ROT13")
        self.assertIsNone(self.w.current_step)
        self.assertEqual(self.w.current_op.name, "ROT13")

    # (c) ---------------------------------------------------------------
    def test_corrupt_window_state_does_not_block_startup(self):
        self.w.input.setPlainText("Hello")
        self.add("ROT13")
        self.w._select_tool_by_name("Atbash")
        for key in ("geometry", "windowState", "mainSplit", "ioSplit", "leftSplit"):
            for bad in ("garbage", 12345):
                self.seed(**{key: bad})         # istisna atmamalı
                self.assertEqual([r["op"].name for r in self.w.recipe], ["ROT13"], (key, bad))
                self.assertEqual(self.w.recipe_src, "Hello", (key, bad))
                self.assertEqual(self.w.current_op.name, "Atbash", (key, bad))
        # bozuk kayıt, kapanışta reçeteyi de silmemeli
        self.reopen()
        self.assertEqual([r["op"].name for r in self.w.recipe], ["ROT13"])

    def test_corrupt_text_settings_do_not_block_startup(self):
        from PySide6.QtCore import QByteArray
        self.w.input.setPlainText("Hello")
        self.add("ROT13")
        self.w._select_tool_by_name("Atbash")
        junk = QByteArray(b"\xff\xfe\x00")              # UTF-8 olarak çözülemeyen bayt dizisi
        for key in ("outputText", "globalKey", "lastToolParams", "lastNode"):
            self.seed(**{key: junk})                    # istisna atmamalı
            self.assertEqual([r["op"].name for r in self.w.recipe], ["ROT13"], key)
            self.assertEqual(self.w.current_op.name, "Atbash", key)
            self.assertEqual(self.w.output.toPlainText(), "Svool", key)
        for key in ("inputText", "recipeSrc", "recipe", "lastTool"):
            self.seed(**{key: junk})                    # içerik kaybolabilir ama pencere açılır
            self.assertIsNotNone(self.w.registry, key)

    # (d) ---------------------------------------------------------------
    def _spiral_recipe(self, **values):
        import json
        return json.dumps([{"op": "Spiral kodlama", "values": values, "children": []}])

    def test_recipe_values_are_coerced_to_parameter_types(self):
        self.w.input.setPlainText("ABCDEFGHI")
        cases = [
            ({"cols": "abc"}, {"cols": 0}),
            ({"cols": "3"}, {"cols": 3}),
            ({"cols": 3.0}, {"cols": 3}),
            ({"cols": 99999999999}, {"cols": 1000}),
            ({"cols": -7}, {"cols": 0}),
            ({"cols": [1]}, {"cols": 0}),
            ({"cols": True}, {"cols": 0}),
            ({"cols": None}, {"cols": 0}),
            ({"pad": None}, {"pad": ""}),
            ({"pad": 7}, {"pad": "7"}),
            ({"pad": ["x"]}, {"pad": ""}),
            ({"direction": 5}, {"direction": "Decode"}),
            ({"direction": ""}, {"direction": "Decode"}),
            ({"direction": "Encode", "cols": 3, "pad": "X"},
             {"direction": "Encode", "cols": 3, "pad": "X"}),
        ]
        for saved, expect in cases:
            self.seed(recipe=self._spiral_recipe(**saved), recipeSrc="ABCDEFGHI",
                      lastTool="", lastNode="")
            node = self.w.recipe[0]
            for k, v in expect.items():
                self.assertEqual(node["values"][k], v, saved)
                self.assertIs(type(node["values"][k]), type(v), saved)
            self.select_node(node)              # istisna atmamalı
            self.assertIs(self.w.current_step, node)
            self.assertEqual(self.w.params.values(), node["values"],
                             f"gösterilen ≠ çalıştırılan: {saved}")
            self.assertEqual(self.w.output.toPlainText(), node["result"] or "", saved)

    def test_unknown_choice_text_is_kept_and_shown(self):
        # Eski sürümden kalan seçenek metni: araç eski metni kabul edebilir (geriye uyum);
        # düğüm değeri değişmez ve panel de çalışan değeri gösterir.
        self.w.input.setPlainText("ABCDEFGHI")
        self.seed(recipe=self._spiral_recipe(direction="Encode", spin="Saat tersi", cols=3),
                  recipeSrc="ABCDEFGHI", lastTool="", lastNode="")
        node = self.w.recipe[0]
        self.assertEqual(node["values"]["spin"], "Saat tersi")
        before = node["result"]
        self.select_node(node)
        self.assertEqual(self.field("spin").currentText(), "Saat tersi")
        self.assertEqual(self.w.params.values(), node["values"])
        self.field("pad").setText("X")          # ilgisiz alan düzenlenince sonuç habersiz değişmemeli
        self.field("pad").setText("")
        _env.pump(20)
        self.assertEqual(node["values"]["spin"], "Saat tersi")
        self.assertEqual(node["result"], before)

    def test_malformed_recipe_structure_is_tolerated(self):
        import json
        self.w.input.setPlainText("Hello")
        data = [
            "dizgi", 5, None,
            {"op": "ROT13", "values": ["liste"], "children": None},
            {"op": "Atbash", "values": None, "children": ["x", {"op": "ROT13"}]},
            {"values": {}},
        ]
        self.seed(recipe=json.dumps(data), recipeSrc="Hello", lastTool="", lastNode="")
        self.assertEqual([r["op"].name for r in self.w.recipe], ["ROT13", "Atbash"])
        self.assertEqual([c["op"].name for c in self.w.recipe[1]["children"]], ["ROT13"])
        self.assertEqual(self.w.recipe[1]["children"][0]["result"], "Fibby")
        for whole in ('{"op": "ROT13"}', "7", '"x"', "null"):
            self.seed(recipe=whole, recipeSrc="Hello", lastTool="", lastNode="")
            self.assertEqual(self.w.recipe, [], whole)

    def test_default_values_match_panel_defaults(self):
        from gui.param_panel import ParamPanel
        for op in self.w.registry.all():
            pp = ParamPanel()
            pp.build(op)
            self.assertEqual(self.w._default_values(op), pp.values(), op.name)


# --------------------------------------------------------------------------
class UpdateLabelTest(_Base):
    """capraz-10 / guidiger-10 (ana pencere payı): sürüm metni etikete güvenle konur."""

    URL = "https://github.com/ornek/depo/releases"

    def _links(self):
        from PySide6.QtGui import QTextDocument
        doc = QTextDocument()
        doc.setHtml(self.w._update_label.text())
        hrefs, blk = set(), doc.begin()
        while blk.isValid():
            it = blk.begin()
            while not it.atEnd():
                fmt = it.fragment().charFormat()
                if fmt.isAnchor():
                    hrefs.add(fmt.anchorHref())
                it += 1
            blk = blk.next()
        return hrefs, doc.toPlainText()

    def test_valid_version_shows_single_release_link(self):
        for ver in ("9.9.9", "v2", "1.25.0-rc1", "1.24.0.1"):
            self.w._on_update_available(ver, self.URL)
            hrefs, text = self._links()
            # bağlantı tarayıcıya gitmez; tıklayınca güncelleme sorusu açılır (v1.34)
            self.assertEqual(hrefs, {"update"}, ver)
            self.assertIn(ver, text)
            self.assertIn(ver, self.w.statusBar().currentMessage())

    def test_html_body_is_not_treated_as_version(self):
        bodies = [
            '9.9.9</a> <a href="https://example.invalid/x.exe">buradan indir',
            '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01//EN"><html><body>Erisim engellendi</body></html>',
            "2024-01-01 maintenance",
            "9" * 5000,
            "",
        ]
        for body in bodies:
            self.w._update_label = None
            self.w._on_update_available(body, self.URL)
            self.assertNotIn("Yeni sürüm", self.w.statusBar().currentMessage(), body[:30])
            if self.w._update_label is not None:
                self.assertNotIn("example.invalid", self.w._update_label.text())
                self.assertNotIn("<html", self.w._update_label.text().lower())

    def test_stale_label_is_not_overwritten_with_garbage(self):
        self.w._on_update_available("9.9.9", self.URL)
        good = self.w._update_label.text()
        self.w._on_update_available('9.9.9</a><a href="https://example.invalid/">x', self.URL)
        self.assertEqual(self.w._update_label.text(), good)
        hrefs, _ = self._links()
        self.assertEqual(hrefs, {"update"})

    def test_url_is_escaped(self):
        self.w._on_update_available("9.9.9", 'https://ornek.invalid/a"><b>x</b>')
        hrefs, text = self._links()
        self.assertEqual(len(hrefs), 1)
        self.assertNotIn("<b>", self.w._update_label.text())


# --------------------------------------------------------------------------
class AlreadyFixedRegressionTest(_Base):
    """Önceki turda düzeltilen bulguların bu turdaki eşleri (capraz-3, anapencere-12,
    capraz-11, anapencere-14) için ek kenar durumları."""

    def test_capraz3_favorite_toggle_of_selected_tool_keeps_output(self):
        cipher = self.run_tool("Vigenère", TEXT, key="LEMON", direction="Encode")
        self.w.input.setPlainText(cipher)
        self.w._select_tool_by_name("Vigenère", prefer_favorites=False)
        self.field("key").setText("LEMON")
        _env.pump(20)
        self.assertEqual(self.w.output.toPlainText(), TEXT)
        for add in (False, True):
            self.w._set_favorite("Vigenère", add)
            _env.pump(20)
            self.assertEqual(self.w.params.values()["key"], "LEMON")
            self.assertEqual(self.w.output.toPlainText(), TEXT)
            self.assertIsNone(self.w.current_step)

    def test_anapencere12_dotless_i_query(self):
        for q in ("ındex", "INDEX", "İNDEX", "index"):
            self.w.search.setText(q)
            self.assertIn("Index of Coincidence", self.visible_tools(), q)

    def test_capraz11_node_selected_later_has_global_key(self):
        cipher = "LXFOPVEFRNHR"
        self.w.input.setPlainText(cipher)
        vig = self.add("Vigenère")
        bea = self.add("Beaufort")
        self.select_node(bea)
        self.w.use_global_key.setChecked(True)
        self.w.global_key.setText("LEMON")
        _env.pump(20)
        self.assertEqual(vig["result"], "ATTACKATDAWN")
        self.select_node(vig)
        self.assertEqual(self.field("key").text(), "LEMON")
        self.assertEqual(self.w.output.toPlainText(), "ATTACKATDAWN")
        third = self.add("Vigenère")
        self.assertTrue(third["key_linked"])                    # UX planı Aşama 3
        self.assertEqual(third["result"], "ATTACKATDAWN")


# --------------------------------------------------------------------------
class EmptyGlobalKeyTest(_Base):
    """Boş genel anahtar hiçbir alana yazılmaz (yoksa tüm anahtarlar '' ile ezilirdi)."""

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText(TEXT)
        _env.pump(20)

    def _three_nodes(self):
        n1 = self.add("Vigenère")
        n2 = self.add("Vigenère", n1)
        n3 = self.add("Beaufort")
        for node, key in ((n1, "AAA"), (n2, "BBB"), (n3, "CCC")):
            self.select_node(node)
            self.field("key").setText(key)
            _env.pump(20)
        return n1, n2, n3

    def test_checking_box_with_empty_text_keeps_all_node_keys(self):
        n1, n2, n3 = self._three_nodes()
        self.assertEqual(self.w.global_key.text(), "")
        runs = self.count_calls("_run_recipe")
        self.w.use_global_key.setChecked(True)
        _env.pump(20)
        self.assertEqual([n["values"]["key"] for n in (n1, n2, n3)], ["AAA", "BBB", "CCC"])
        self.assertEqual(n1["result"], self.run_tool("Vigenère", TEXT, key="AAA"))
        self.assertFalse(any(n["error"] for n in (n1, n2, n3)))
        self.assertEqual(self.field("key").text(), "CCC", "açık düğümün alanı da ezilmemeli")
        self.assertEqual(runs, [], "hiçbir şey değişmedi → reçete yeniden çalışmamalı")

    def test_checking_box_with_empty_text_keeps_selected_tool_key(self):
        self.w._select_tool_by_name("Vigenère")
        self.field("key").setText("MYKEY")
        _env.pump(20)
        out = self.w.output.toPlainText()
        self.w.use_global_key.setChecked(True)
        _env.pump(20)
        self.assertEqual(self.field("key").text(), "MYKEY")
        self.assertEqual(self.w.output.toPlainText(), out)

    def test_clearing_text_returns_to_own_keys(self):
        # UX planı Aşama 3: genel anahtar alanlara yazılmaz; metin silinince adımlar kendi
        # (hiç değişmemiş) anahtarlarıyla çalışır
        n1, n2, n3 = self._three_nodes()
        self.w.use_global_key.setChecked(True)
        self.w.global_key.setText("LEMON")
        _env.pump(20)
        self.assertEqual(n1["result"], self.run_tool("Vigenère", TEXT, key="LEMON"))
        self.w.global_key.setText("")
        _env.pump(20)
        self.assertEqual([n["values"]["key"] for n in (n1, n2, n3)], ["AAA", "BBB", "CCC"])
        self.assertEqual(n1["result"], self.run_tool("Vigenère", TEXT, key="AAA"))
        self.assertFalse(any(n["error"] for n in (n1, n2, n3)))

    def test_empty_key_is_not_written_to_new_nodes_or_selected_tools(self):
        self.w.use_global_key.setChecked(True)          # metin boş
        default = self.w._default_values(self.w.registry.get("Vigenère"))["key"]
        self.assertTrue(default)
        node = self.add("Vigenère")
        self.assertEqual(node["values"]["key"], default)
        self.assertFalse(node["error"])
        self.w._select_tool_by_name("Vigenère")
        _env.pump(20)
        self.assertEqual(self.field("key").text(), default)
        self.field("key").setText("ZZZ")
        self.w._reset_params()
        self.assertEqual(self.field("key").text(), default)

    def test_non_empty_key_reaches_all_linked_steps(self):  # P4 korunur (UX planı Aşama 3)
        n1, n2, n3 = self._three_nodes()
        self.w.global_key.setText("LEMON")
        self.w.use_global_key.setChecked(True)
        _env.pump(20)
        self.assertEqual([self.w._resolve_node(n)["key"] for n in (n1, n2, n3)], ["LEMON"] * 3)
        self.assertEqual([n["values"]["key"] for n in (n1, n2, n3)], ["AAA", "BBB", "CCC"])


# --------------------------------------------------------------------------
class CategorySearchNoiseTest(_Base):
    """Kategori adı eşleşmesi: yalnız kelime başı + en az 3 karakter."""

    def by_name(self, query):
        from gui.main_window import _fold
        q = _fold(query)
        return sorted(o.name for o in self.w.registry.all() if q in _fold(o.name))

    def test_short_or_mid_word_queries_match_tool_names_only(self):
        # 'as'/'si'/'ik' → 'Klasik', 'et' → 'Özet'/'Metin', 'od' → 'Kodlama'/'Modern',
        # 'las' → 'Klasik' (kelime ortası), 'mo'/'ko' → kelime başı ama 2 harf
        for q in ("as", "si", "ik", "et", "od", "las", "mo", "ko", "k"):
            self.w.search.setText(q)
            self.assertEqual(sorted(self.visible_tools()), self.by_name(q), q)

    def test_word_prefix_of_category_still_opens_category(self):
        cases = {"ozet": "SHA-256", "hash": "MD5", "HASH": "MD5", "mod": "AES",
                 "sifre": "AES", "klasik": "Atbash", "duzenleme": "Kırp (trim)",
                 "ozet / hash": "SHA-256"}
        for q, tool in cases.items():
            self.w.search.setText(q)
            self.assertIn(tool, self.visible_tools(), q)
        self.w.search.setText("mod")
        self.assertNotIn("ROT13", self.visible_tools())

    def test_search_filters_tool_names_in_all_view(self):
        # UX planı Aşama 7: favori grubu yok; aramada liste kendiliğinden Tümü'nde süzülür
        self.assertEqual(self.w.view_switch.view(), "favorites")
        self.w.search.setText("gsmg")
        self.assertEqual(self.w.view_switch.view(), "all")
        self.assertEqual(self.visible_tools(), [])
        self.w.search.setText("")
        self.assertEqual(self.w.view_switch.view(), "favorites", "seçili görünüme döner")


# --------------------------------------------------------------------------
class BruteStatusMessageTest(_Base):
    """UX planı Aşama 8 (v1.37.1'den beri): pencere açılır ama kendiliğinden başlamaz; durum
    çubuğu ▶ Başlat'ı söyler. Anahtarlar Pano'nun "anahtar adayı" işaretli maddeleridir; işaretsiz madde sayısı
    iletide yazar."""

    def test_status_matches_dialog_state(self):
        self.w.pinboard.add_item("ANAHTAR")
        self.w.pinboard.add_item("isaretsiz", key=False)
        self.w.input.setPlainText("SGVsbG8gV29ybGQ=")
        self.w._run_brute()
        _env.pump(50)
        dlg = self.w._brute_dlg
        try:
            self.assertIsNone(dlg.parent(), "Brute penceresi ebeveynsiz açılır")
            # v1.37.1: pencere kendiliğinden BAŞLAMAZ; kullanıcı ▶ Başlat'a basar
            self.assertIsNone(dlg.worker, "pencere açılınca arama başlamaz")
            self.assertEqual(dlg.edited_keys(), ["ANAHTAR"], "işaretsiz madde anahtar değil")
            msg = self.w.statusBar().currentMessage()
            self.assertIn("açıldı", msg)
            self.assertIn("Başlat", msg)
            self.assertIn("1 anahtar adayı", msg)       # panodaki 1 madde ('' aday sayılmaz)
            self.assertNotIn("safha", msg)
            self.assertIn("1 madde anahtar adayı değil", msg)
        finally:
            dlg.close()
            _env.pump(50)
            self.w._brute_dlg = None


# --------------------------------------------------------------------------
class StaleRecipeLabelTest(_Base):
    """Tek-araç modu + Canlı kapalı: reçete çalışmaz, ama etiketler de ÖNCEKİ girdinin
    sonucunu taşımaz."""

    def _setup(self):
        self.w.live_chk.setChecked(False)
        self.w.input.setPlainText("Hello")
        self.root = self.add("Atbash")
        self.child = self.add("ROT13", self.root)
        self.w._select_tool_by_name("ROT13")
        _env.pump(20)
        self.assertIsNone(self.w.current_step)
        self.assertIn("Svool", self.label(self.root))

    def label(self, node):
        """Satırın iki hücresi (UX planı Aşama 6a: "Adım" | "Çıktı"); çıktı boşsa yalnız ad."""
        it = self.w._item_for[id(node)]
        return " ".join(t for t in (it.text(0), it.text(1)) if t)

    def test_labels_drop_stale_preview_without_running_recipe(self):
        self._setup()
        runs = self.count_calls("_run_recipe")
        self.w.input.setPlainText("World")
        _env.pump(DEBOUNCE)
        self.assertEqual(runs, [], "Canlı kapalıyken reçete çalışmamalı")
        self.assertEqual(self.label(self.root), "Atbash")
        self.assertEqual(self.label(self.child), "ROT13")
        self.assertIsNone(self.root["result"])
        self.assertIsNone(self.child["result"])
        self.assertEqual(self.w.output.toPlainText(), "Uryyb", "çıktı kutusuna dokunulmamalı")
        self.w.run_btn.click()                       # tek-araç çalıştırması
        _env.pump(DEBOUNCE)
        self.assertEqual(self.w.output.toPlainText(), "Jbeyq")
        self.assertEqual(self.label(self.root), "Atbash", "bayat sonuç geri gelmemeli")

    def test_selecting_node_or_running_recipe_recomputes(self):
        self._setup()
        self.w.input.setPlainText("World")
        _env.pump(DEBOUNCE)
        self.w.recipe_run.click()
        _env.pump(20)
        self.assertIn("Dliow", self.label(self.root))
        self.assertEqual(self.child["result"], "Qyvbj")
        self.w.input.setPlainText("Hello")
        _env.pump(DEBOUNCE)
        self.assertEqual(self.label(self.child), "ROT13")
        self.select_node(self.child)
        self.assertIn("Svool", self.label(self.root))
        self.assertEqual(self.w.output.toPlainText(), "Fibby")
        self.assertEqual(self.w.input.toPlainText(), "Svool")

    def test_live_on_keeps_labels_fresh(self):
        self._setup()
        self.w.live_chk.setChecked(True)
        self.w.input.setPlainText("World")
        _env.pump(DEBOUNCE)
        self.assertIn("Dliow", self.label(self.root))
        self.assertIn("Qyvbj", self.label(self.child))


# --------------------------------------------------------------------------
class RichNodeSingleComputeTest(_Base):
    """Düğüm modunda ▶ Çalıştır, zengin (rich) araçta ağır hesabı bir kez yapar."""

    MAGIC = "★ Otomatik analiz (Magic)"
    B64 = "SGVsbG8gV29ybGQgdGhpcyBpcyBhIHRlc3Q="

    def _count(self, op):
        cls = type(op)
        calls = {"run": 0, "rich": 0}
        orig = (cls.run, cls.rich)

        def run(this, d, p):
            calls["run"] += 1
            return orig[0](this, d, p)

        def rich(this, d, p):
            calls["rich"] += 1
            return orig[1](this, d, p)
        cls.run, cls.rich = run, rich
        self.addCleanup(lambda: (setattr(cls, "run", orig[0]), setattr(cls, "rich", orig[1])))
        from gui import recipe_engine
        recipe_engine.clear_magic_cache()      # sayım önbellekten etkilenmesin
        return calls

    def test_magic_node_run_computes_once(self):
        self.w.input.setPlainText(self.B64)
        node = self.add(self.MAGIC)
        # UX planı Aşama 8: rapor adımının altına arayüzden adım eklenmez; ESKİ kayıtlı reçetede
        # bulunabilir ve yine çalışır (motorla kurulur)
        from gui import recipe_engine as engine
        child = engine.add(self.w.recipe, self.w.registry.get("ROT13"), parent=node)
        self.w._rebuild_recipe_tree()
        self.select_node(node)
        calls = self._count(node["op"])
        seen = []
        self.w.output.set_magic = seen.append
        try:
            self.w.run_btn.click()
        finally:
            del self.w.output.set_magic
        # v1.30 (B10): reçetedeki Otomatik analiz düğümü her zaman tek zengin hesapla (düğüm
        # bütçeli, önbellekli) çalışır; düz metin run() hiç çağrılmaz
        self.assertEqual(calls, {"run": 0, "rich": 1})
        self.assertEqual(len(seen), 1)
        self.assertEqual(node["result"], node["op"]._format(seen[0]),
                         "düğüm sonucu (metin) ile zengin görünüm aynı hesaptan gelmeli")
        self.assertIn("GİRDİ PROFİLİ", node["result"])
        self.assertEqual(child["input"], node["result"])
        self.assertEqual(child["result"], self.run_tool("ROT13", node["result"]))
        self.assertEqual(self.w.statusBar().currentMessage(), "Reçete: 2 adım")

    def test_magic_run_equals_formatted_rich(self):
        # Tek hesap yolunun dayandığı varsayım: run() = _format(rich())
        op = self.w.registry.get(self.MAGIC)
        vals = self.w._default_values(op)
        vals["depth"] = 1
        self.assertEqual(op.run(self.B64, vals), op._format(op.rich(self.B64, vals)))

    def test_only_the_selected_node_takes_the_rich_path(self):
        self.w.input.setPlainText(self.B64)
        first = self.add(self.MAGIC)
        second = self.add(self.MAGIC)
        self.select_node(second)
        calls = self._count(second["op"])
        self.w.run_btn.click()
        # v1.30 (B10): iki düğüm de aynı girdi + değerle → bir hesap, ikincisi önbellekten
        self.assertEqual(calls, {"run": 0, "rich": 1})
        self.assertIsNotNone(first["result"])
        self.assertEqual(first["result"], second["result"])

    def test_other_recipe_runs_do_not_call_rich(self):
        self.w.input.setPlainText(self.B64)
        node = self.add(self.MAGIC)
        calls = self._count(node["op"])
        self.w.recipe_run.click()
        self.select_node(node)
        # v1.30 (B10): reçete yeniden çalıştırmaları aynı girdide önbellekten döner
        self.assertEqual(calls["run"], 0)
        self.assertLessEqual(calls["rich"], 1)
        self.assertIn("GİRDİ PROFİLİ", self.w.output.toPlainText())

    def test_failing_rich_marks_node_as_error(self):
        from core.operation import Operation

        class Broken(Operation):
            name = "Bozuk zengin araç"

            def run(self, data, p):
                return "duz"

            def rich(self, data, p):
                raise ValueError("patladı")

            @staticmethod
            def _format(st):
                return "bicimli"

        node = self.w._new_node(Broken(), None)
        self.w.recipe.append(node)
        self.w._rebuild_recipe_tree(select=node)
        self.w.run_btn.click()
        self.assertTrue(node["error"])
        # UX planı Aşama 3: hata sonuç değil (error_text) ve çıktı değil (bant)
        self.assertIsNone(node["result"])
        self.assertIn("patladı", node["error_text"])
        self.assertEqual(self.w.output.toPlainText(), "")
        self.assertIn("patladı", self.w.error_band.text())
        self.assertEqual(self.w.statusBar().currentMessage(),
                         "Reçete: 1 adım · 1 hatalı (ilk: Bozuk zengin araç)")


# --------------------------------------------------------------------------
class LegacyDefaultsTest(_Base):
    """KA-1: bir parametre eklenmeden ÖNCE kaydedilmiş reçete düğümü / son araç parametreleri o
    anahtarı içermez. Eksik anahtar params() varsayılanıyla değil, aracın `legacy_defaults` ile
    bildirdiği eski davranış değeriyle dolar; böylece eski kayıt eski çıktısını verir. Yeni
    düğüm / yeni araç seçimi güncel varsayılanı kullanır."""

    OSL = "OpenSSL AES (enc -pass)"
    RAW = "101112131415161718191a1b1c1d1e1f"        # dolgusuz şifrelenmiş ham blok (hex)
    CT = "cada65093bdfede24f6df5db60ae4e18"         # AES-128-ECB('0123456789abcdef', RAW)
    # 'strict_pad' eklenmeden önceki sürümün kaydettiği düğüm değerleri (anahtar YOK)
    OLD_AES = {"direction": "Decrypt", "key": "0123456789abcdef", "key_fmt": "UTF-8",
               "mode": "ECB", "iv": "", "iv_fmt": "Hex", "padding": True,
               "in_fmt": "Hex", "out_fmt": "Hex"}
    # openssl enc -aes-256-cbc -md sha256 biçimli zarf (sabit salt); parola = sha256hex(ANSWER)
    ANSWER = "theseedisplanted"
    PLAIN = "gizli mesaj burada"
    ENC = "U2FsdGVkX18BAgMEBQYHCFXgwuleJW/PDfoEy/DZrH7wP3Wo8eijms3ymijGGJHU"
    OLD_OSL = {"direction": "Decrypt", "password": ANSWER, "pw_sha256": True,
               "cipher": "aes-256-cbc", "md": "sha256", "in_fmt": "Base64", "out_fmt": "UTF-8"}
    # ENC'in yanlış parolayla ('yanlis') çözülen ham blokları — dolgusu geçersiz
    WRONG_RAW = "4210ff7f6dbf94684d481796d63c925e188f93e7ebb60d619373f7ecc56de7aa"

    def open_saved(self, **settings):
        """Pencereyi kapatır, ayar dosyasını YALNIZ verilen (eski sürümden kalma) kayıtlarla
        baştan yazar ve gerçek pencereyi bu kayıtla açar."""
        from gui.main_window import MainWindow
        _env.close_window(self.w)
        _env.reset_state()
        st = MainWindow._settings()
        for k, v in settings.items():
            st.setValue(k, v)
        st.sync()
        self.w = _env.make_window(fresh=False)
        _env.pump(300)

    @staticmethod
    def recipe(*nodes):
        import json
        return json.dumps(list(nodes), ensure_ascii=False)

    @staticmethod
    def node(op, values, *children):
        return {"op": op, "values": values, "children": list(children)}

    # ------------------------------------------------------ reçete düğümleri
    def test_old_aes_node_keeps_lenient_output_and_feeds_child(self):
        self.open_saved(recipe=self.recipe(self.node("AES", self.OLD_AES, self.node("ROT13", {}))),
                        recipeSrc=self.CT)
        root = self.w.recipe[0]
        self.assertIs(root["values"]["strict_pad"], False)
        self.assertFalse(root["error"], root["result"])
        self.assertEqual(root["result"], self.RAW)
        child = root["children"][0]
        self.assertEqual(child["input"], self.RAW, "alt düğüm girdisiz kalmamalı")
        self.assertEqual(child["result"], self.run_tool("ROT13", self.RAW))
        self.select_node(root)                      # gösterilen = çalıştırılan
        self.assertFalse(self.field("strict_pad").isChecked())
        self.assertEqual(self.w.params.values(), root["values"])
        self.assertEqual(self.w.output.toPlainText(), self.RAW)

    def test_restored_legacy_value_is_saved_and_survives_restart(self):
        self.open_saved(recipe=self.recipe(self.node("AES", self.OLD_AES)), recipeSrc=self.CT)
        self.assertIs(self.w._serialize_recipe()[0]["values"]["strict_pad"], False)
        _env.close_window(self.w)                   # artık anahtar kayıtta: False olarak
        self.w = _env.make_window(fresh=False)
        _env.pump(300)
        root = self.w.recipe[0]
        self.assertIs(root["values"]["strict_pad"], False)
        self.assertEqual(root["result"], self.RAW)

    def test_old_node_is_restored_at_any_depth(self):
        self.open_saved(recipe=self.recipe(
            self.node("ROT13", {}, self.node("ROT13", {}, self.node("AES", self.OLD_AES)))),
            recipeSrc=self.CT)
        leaf = self.w.recipe[0]["children"][0]["children"][0]
        self.assertEqual(leaf["input"], self.CT)    # ROT13 iki kez = özdeşlik
        self.assertIs(leaf["values"]["strict_pad"], False)
        self.assertEqual(leaf["result"], self.RAW)

    def test_node_saved_with_the_key_keeps_its_value(self):
        for strict in (True, False):
            self.open_saved(recipe=self.recipe(self.node("AES", {**self.OLD_AES, "strict_pad": strict})),
                            recipeSrc=self.CT)
            root = self.w.recipe[0]
            self.assertIs(root["values"]["strict_pad"], strict)
            self.assertIs(root["error"], strict)
            if strict:
                self.assertIn("Dolgu geçersiz", root["error_text"])     # UX planı Aşama 3
            else:
                self.assertEqual(root["result"], self.RAW)

    def test_corrupt_saved_value_falls_back_to_current_default(self):
        # Anahtar kayıtta VAR (parametreyi bilen sürüm yazmış) ama değeri bozuk → güncel varsayılan
        for bad in ("evet", 1, None, ["x"]):
            self.open_saved(recipe=self.recipe(self.node("AES", {**self.OLD_AES, "strict_pad": bad})),
                            recipeSrc=self.CT)
            self.assertIs(self.w.recipe[0]["values"]["strict_pad"], True, repr(bad))

    def test_new_node_and_newly_selected_tool_stay_strict(self):
        self.w.input.setPlainText(self.CT)
        for name in ("AES", "DES", self.OSL):
            self.w._add_to_recipe(name, as_child=False)
            self.assertIs(self.w.recipe[-1]["values"]["strict_pad"], True, name)
            self.w._select_tool_by_name(name)
            self.assertTrue(self.field("strict_pad").isChecked(), name)
            self.field("strict_pad").setChecked(False)
            self.w._reset_params()
            self.assertTrue(self.field("strict_pad").isChecked(), name)

    def test_old_openssl_nodes_keep_their_output(self):
        wrong = {**self.OLD_OSL, "password": "yanlis", "out_fmt": "Hex"}
        self.open_saved(recipe=self.recipe(self.node(self.OSL, wrong), self.node(self.OSL, self.OLD_OSL)),
                        recipeSrc=self.ENC)
        bad, good = self.w.recipe
        self.assertIs(bad["values"]["strict_pad"], False)
        self.assertFalse(bad["error"], bad["result"])
        self.assertEqual(bad["result"], self.WRONG_RAW, "yanlış parola: eski ham çıktı, hata değil")
        self.assertIs(good["values"]["strict_pad"], False)
        self.assertFalse(good["error"], good["result"])
        self.assertEqual(good["result"], self.PLAIN)        # P3: parola = sha256hex(cevap)

    # --------------------------------------------- son araç parametreleri
    def test_last_tool_params_without_the_key_restore_lenient(self):
        import json
        self.open_saved(lastTool="AES", lastToolParams=json.dumps(self.OLD_AES),
                        recipeSrc=self.CT, inputText=self.CT)
        self.assertEqual(self.w.current_op.name, "AES")
        self.assertIsNone(self.w.current_step)
        self.assertFalse(self.field("strict_pad").isChecked())
        self.assertIs(self.w.params.values()["strict_pad"], False)
        self.assertEqual(self.w.params.values()["key"], "0123456789abcdef")
        self.assertEqual(self.w.output.toPlainText(), self.RAW)
        self.w._select_tool_by_name("ROT13")        # yalnız açılışta: yeniden seçimde varsayılan
        self.w._select_tool_by_name("AES")
        self.assertTrue(self.field("strict_pad").isChecked())

    def test_last_tool_params_with_the_key_keep_it(self):
        import json
        for strict in (True, False):
            self.open_saved(lastTool="AES",
                            lastToolParams=json.dumps({**self.OLD_AES, "strict_pad": strict}),
                            recipeSrc=self.CT, inputText=self.CT)
            self.assertIs(self.w.params.values()["strict_pad"], strict)
            out = self.w.output.toPlainText()
            if strict:
                self.assertEqual(out, "")                       # UX planı Aşama 3: bantta
                self.assertIn("Dolgu geçersiz", self.w.error_band.text())
            else:
                self.assertEqual(out, self.RAW)

    # ----------------------------------------------------- bildirim sözleşmesi
    def test_declaration_is_not_mutated_and_other_tools_unaffected(self):
        import json
        self.open_saved(recipe=self.recipe(
            self.node("AES", {**self.OLD_AES, "strict_pad": True}),
            self.node("AES", self.OLD_AES),
            self.node("Vigenère", {"key": "LEMON"}),
            self.node("Base64", {})),
            recipeSrc=self.CT, lastTool="AES", lastToolParams=json.dumps(self.OLD_AES))
        aes = self.w.registry.get("AES")
        self.assertEqual(dict(aes.legacy_defaults.items()), {"strict_pad": False})
        old = self.w.recipe[1]
        self.select_node(old)                       # düğümü düzenlemek bildirimi değiştirmez
        self.field("strict_pad").setChecked(True)
        _env.pump(20)
        self.assertIs(old["values"]["strict_pad"], True)
        self.assertEqual(dict(aes.legacy_defaults.items()), {"strict_pad": False})
        self.assertEqual(dict(self.w.registry.get(self.OSL).legacy_defaults.items()),
                         {"strict_pad": False})
        # bildirimi olmayan araçlar: değerler = güncel varsayılanlar + kayıt
        vig, b64 = self.w.recipe[2], self.w.recipe[3]
        self.assertEqual(vig["values"], {**self.w._default_values(vig["op"]), "key": "LEMON"})
        self.assertEqual(b64["values"], self.w._default_values(b64["op"]))

    def _fake_tool(self, legacy=None):
        from core.operation import Operation, Param

        class Fake(Operation):
            name = "Sahte eski-varsayılanlı araç"
            category = "Sahte"

            def params(self):
                return [Param("yeni", "Yeni", "bool", default=True),
                        Param("n", "N", "int", default=5, minimum=0, maximum=9),
                        Param("mod", "Mod", "choice", default="b", choices=["a", "b"]),
                        Param("eski", "Eski", "text", default="x")]

            def run(self, data, p):
                return data

        op = Fake()
        if legacy is not None:
            op.legacy_defaults = legacy
        self.w.registry.register(op)
        return op

    def _restored(self, op, saved):
        (node,) = self.w._deserialize_recipe([{"op": op.name, "values": saved, "children": []}])
        return node["values"]

    def test_generic_contract_only_missing_known_valid_values_are_taken(self):
        legacy = {"yeni": False, "n": 2, "mod": "a", "yok": 1}
        op = self._fake_tool(legacy)
        self.assertEqual(self._restored(op, {"eski": "kayıt", "n": 7}),
                         {"yeni": False, "n": 7, "mod": "a", "eski": "kayıt"})
        # kayıt sözlük değilse (bozuk) hiçbir anahtar "kayıtta" sayılmaz
        for saved in (None, ["x"], "dizgi"):
            self.assertEqual(self._restored(op, saved),
                             {"yeni": False, "n": 2, "mod": "a", "eski": "x"}, repr(saved))
        self.assertEqual(legacy, {"yeni": False, "n": 2, "mod": "a", "yok": 1}, "bildirim değişmemeli")

    def test_generic_contract_bad_declarations_are_ignored(self):
        default = {"yeni": True, "n": 5, "mod": "b", "eski": "x"}
        op = self._fake_tool()                      # bildirim yok: varsayılanlar + kayıt
        self.assertEqual(dict(getattr(op, "legacy_defaults", {})), {})
        self.assertEqual(self._restored(op, {"eski": "kayıt"}), {**default, "eski": "kayıt"})
        # türü uymayan / aralık dışı eski değer: kayıtlı değerlerle aynı doğrulamadan geçer
        op.legacy_defaults = {"yeni": "evet", "n": "abc", "mod": 3}
        self.assertEqual(self._restored(op, {}), default)
        op.legacy_defaults = {"n": 99}
        self.assertEqual(self._restored(op, {})["n"], 9)
        # eşleme olmayan bildirim reçetenin yüklenmesini engellemez
        for bad in (None, 5, ["yeni"], "yeni"):
            op.legacy_defaults = bad
            self.assertEqual(self._restored(op, {"eski": "kayıt"}), {**default, "eski": "kayıt"},
                             repr(bad))

    def test_generic_contract_applies_to_last_tool_params(self):
        op = self._fake_tool({"yeni": False, "n": 2})
        self.w._populate_tree()
        for saved, expect in (({"eski": "kayıt"}, {"yeni": False, "n": 2, "mod": "b", "eski": "kayıt"}),
                              ({"eski": "kayıt", "yeni": True, "n": 7},
                               {"yeni": True, "n": 7, "mod": "b", "eski": "kayıt"})):
            self.w._select_tool_by_name("ROT13")
            self.w._restore_params = saved
            try:
                self.w._select_tool_by_name(op.name)
            finally:
                self.w._restore_params = None
            self.assertEqual(self.w.params.values(), expect, saved)
        self.assertEqual(op.legacy_defaults, {"yeni": False, "n": 2})


# --------------------------------------------------------------------------
class FriendlyErrorTest(_Base):
    """KA-2: hata ipucu belirli ifadeyle / sözcük sınırıyla seçilir (kısa alt-dizgeyle değil);
    kendi içinde açıklayıcı araç iletilerine yanlış ipucu eklenmez."""

    FMT = "Girdi/anahtar formatı seçimiyle"
    B64 = "Base64 girdisi bozuk"
    KEYLEN = "Anahtar uzunluğu yanlış"
    DES3 = "3DES anahtarının"
    IV = "IV/Nonce uzunluğu"
    BLOCK = "Veri blok boyunun katı değil"
    PAD = "Dolgu/çözme hatası"
    TERSI = "26 ile aralarında asal değil"
    BOS = "Zorunlu bir alan boş"
    PEM = "Geçerli bir PEM anahtar"

    CT = "cada65093bdfede24f6df5db60ae4e18"
    ENC = "U2FsdGVkX18BAgMEBQYHCFXgwuleJW/PDfoEy/DZrH7wP3Wo8eijms3ymijGGJHU"
    OSL = "OpenSSL AES (enc -pass)"
    RSA = "RSA (PKCS1-OAEP)"
    BIGINT = "Büyük tamsayı ↔ bayt"

    def hint_of(self, e):
        """İstisnanın ipucunu döndürür (yoksa None); çıktının biçimini de denetler."""
        out = type(self.w)._friendly_error(e)
        head = f"⚠ Hata: {str(e) or type(e).__name__}"
        self.assertTrue(out.startswith(head), out)
        rest = out[len(head):]
        if not rest:
            return None
        self.assertTrue(rest.startswith("\n\n💡 İpucu: "), out)
        return rest[len("\n\n💡 İpucu: "):]

    def assert_hint(self, e, expect, where):
        hint = self.hint_of(e)
        if expect is None:
            self.assertIsNone(hint, f"{where}: ipucu beklenmiyordu — {e}")
        else:
            self.assertIsNotNone(hint, f"{where}: '{expect}…' ipucu bekleniyordu — {e}")
            self.assertIn(expect, hint, f"{where} — {e}")

    def test_real_tool_errors_get_the_right_hint(self):
        # (araç, girdi, parametreler, iletide geçmesi gereken sözcük, beklenen ipucu | None)
        rows = [
            # anahtar uzunluğu (kütüphanenin İngilizce iletileri)
            ("AES", self.CT, {"key": "kisa"}, "key length", self.KEYLEN),
            ("DES", "0011223344556677", {"key": "kisa"}, "key length", self.KEYLEN),
            ("Blowfish", "0011223344556677", {"key": "abc"}, "key length", self.KEYLEN),
            ("CAST5 (CAST-128)", "0011223344556677", {"key": "abc"}, "key length", self.KEYLEN),
            ("RC4 (ARC4)", "merhaba", {"key": ""}, "key length", self.KEYLEN),
            ("Salsa20", "merhaba", {"key": "kisa"}, "key length", self.KEYLEN),
            ("ChaCha20", "merhaba", {"key": "kisa"}, "key must be", self.KEYLEN),
            ("3DES (Triple DES)", "0011223344556677", {"key": "kisa"}, "TDES key", self.KEYLEN),
            ("3DES (Triple DES)", "0011223344556677", {"key": "A" * 16}, "degenerates", self.DES3),
            # IV / nonce uzunluğu
            ("AES", self.CT, {"iv": "0001"}, "IV length", self.IV),
            ("DES", "0011223344556677", {"iv": "00"}, "IV length", self.IV),
            ("ChaCha20", "merhaba", {"nonce": "00"}, "Nonce must be", self.IV),
            ("Salsa20", "merhaba", {"nonce": "00"}, "nonce length", self.IV),
            # dolgusuz şifrelemede blok sınırı ('padded' sözcüğü dolgu/çözme ipucunu tetiklemez)
            ("AES", "Hello", {"direction": "Encrypt", "padding": False}, "padded to", self.BLOCK),
            ("AES", "Hello", {"direction": "Encrypt", "padding": False, "mode": "ECB"},
             "aligned to", self.BLOCK),
            ("DES", "Hello", {"direction": "Encrypt", "padding": False}, "padded to", self.BLOCK),
            # ipucu gereken Türkçe iletiler
            ("Vigenère", "HELLO", {"key": ""}, "boş olamaz", self.BOS),
            ("Gronsfeld", "HELLO", {"key": "abc"}, "boş olamaz", self.BOS),
            ("XOR (anahtarlı)", "Hello", {"key": ""}, "boş olamaz", self.BOS),
            ("Hill", "HELLO", {"matrix": ""}, "boş olamaz", self.BOS),
            ("Affine", "HELLO", {"a": 13}, "tersi yok", self.TERSI),
            ("Hill", "HELLO", {"matrix": "2 4 6 8"}, "tersi yok", self.TERSI),
            (self.RSA, "x", {"pem": ""}, "PEM", self.PEM),
            (self.RSA, "x", {"pem": "bozuk"}, "RSA", self.PEM),
            (self.RSA, "x", {"pem": "-----BEGIN PUBLIC KEY-----\nAAAA"}, "PEM", self.PEM),
            # kendi içinde açıklayıcı iletiler: ipucu YOK
            ("AES", self.CT, {"key": "0123456789abcdeX", "mode": "ECB", "in_fmt": "Hex",
                              "strict_pad": True}, "Dolgu geçersiz", None),
            (self.OSL, self.ENC, {"password": "yanlis"}, "Dolgu geçersiz", None),
            ("AES", "Hello!", {}, "Hex ya da Base64", None),
            ("AES", "cada65", {"in_fmt": "Hex"}, "Şifreli metin", None),
            ("AES", self.CT, {"iv": "zz"}, "IV alanı", None),
            ("AES", self.CT, {"mode": "CTR", "iv": "00"}, "CTR", None),
            ("AES", "0011223344556677", {"mode": "GCM", "in_fmt": "Hex"}, "GCM", None),
            ("AES", self.CT * 2, {"mode": "GCM", "in_fmt": "Hex"}, "GCM", None),
            (self.RSA, "x", {"pem": "-----BEGIN ENCRYPTED PRIVATE KEY-----\nAAAA\n"
                                    "-----END ENCRYPTED PRIVATE KEY-----"}, "ENCRYPTED", None),
            ("Base64", "SGVs!bG8=", {}, "Base64", None),
            ("Base64", "SGVsb", {}, "Base64", None),
            ("Base16 / Hex", "4g41", {}, "hex", None),
            ("Base16 / Hex", "48656", {}, "hex", None),
            ("SHA-256", "zz", {"in_fmt": "Hex"}, "hex", None),
            (self.BIGINT, "", {}, "rakam", None),           # 'bulunamadı' ≠ "zorunlu alan boş"
            ("★ Harf→rakam→büyük tamsayı→bayt (tek adım)", "", {}, "rakam", None),
            ("Hill", "HELLO", {"matrix": "1 2 3"}, "kare", None),
            ("Basit yerine koyma", "HELLO", {"key": "ABC"}, "26 harf", None),
            ("Polybius karesi", "99", {}, "Polybius", None),
        ]
        for name, text, over, needle, expect in rows:
            where = f"{name} {over}"
            op = self.w.registry.get(name)
            self.assertIsNotNone(op, where)
            unknown = set(over) - set(self.w._default_values(op))
            self.assertFalse(unknown, f"{where}: bilinmeyen parametre")
            with self.assertRaises(Exception, msg=where) as cm:
                self.run_tool(name, text, **over)
            self.assertIn(needle.lower(), str(cm.exception).lower(), where)
            self.assert_hint(cm.exception, expect, where)

    def test_substring_lookalikes_get_no_wrong_hint(self):
        rows = [
            # 'rsa' ⊂ 'varsayılan', 'pem' ⊂ 'pembe', 'import' sözcüğü: PEM ipucu değil
            ("Parametre varsayılan değerinde bırakıldı", None),
            ("Varsayılana dönülemedi: pembe alan kapadı", None),
            ("cannot import name 'ChaCha20' from 'Crypto.Cipher'", None),
            ("Bu araç 'pycryptodome' gerektiriyor. Kurulum: python -m pip install pycryptodome  "
             "(No module named 'Crypto')", None),
            # 'bulunamadı' zorunlu alanın boş olduğu anlamına gelmez
            ("Geçerli rakam bulunamadı", None),
            ("Araç bulunamadı", None),
            # 'pad' alt-dizgesi: Base64'ün 'Incorrect padding' iletisi Base64 ipucunu alır
            ("Incorrect padding", self.B64),
            ("Invalid base64-encoded string: number of data characters (5) cannot be 1 more "
             "than a multiple of 4", self.B64),
            ("binascii.Error: Incorrect padding", self.B64),
            ("Padding is incorrect.", self.PAD),
            ("PKCS#7 padding is incorrect.", self.PAD),
            ("Input data is not padded", self.PAD),
            ("Data must be padded to 16 byte boundary in CBC mode", self.BLOCK),
            ("Data must be aligned to block boundary in ECB mode", self.BLOCK),
            ("Dolgu geçersiz — anahtar, IV ya da mod büyük olasılıkla yanlış. (Veri dolgusuz "
             "şifrelendiyse 'Dolgu (PKCS7)' kutusunu kapatın.)", None),
            # anahtar / IV
            ("Incorrect AES key length (5 bytes)", self.KEYLEN),
            ("Incorrect key length for Salsa20 (5 bytes)", self.KEYLEN),
            ("ChaCha20/XChaCha20 key must be 32 bytes long", self.KEYLEN),
            ("Not a valid TDES key", self.KEYLEN),
            ("Triple DES key degenerates to single DES", self.DES3),
            ("Incorrect IV length (it must be 16 bytes long)", self.IV),
            ("Nonce must be 8/12 bytes(ChaCha20) or 24 bytes (XChaCha20)", self.IV),
            ("Incorrect nonce length for Salsa20 (1 bytes)", self.IV),
            ("CTR: IV (başlangıç sayacı) 16 bayt olmalı; verilen 1 bayt.", None),
            ("Nonce alanı çözümlenemedi (Nonce formatı: Hex)", None),
            # biçim
            ("non-hexadecimal number found in fromhex() arg at position 0", self.FMT),
            ("Odd-length string", self.FMT),
            ("Non-base32 digit found", self.FMT),
            ("Geçersiz hex karakteri 'g': yalnızca 0-9 / a-f haneleri kabul edilir. Seçili format "
             "(Hex) veriyle uyuşmuyor olabilir", None),
            # PEM
            ("RSA key format is not supported", self.PEM),
            ("PEM anahtar alanı boş.", self.PEM),
            ("Decrypt için özel anahtar gerekir; yapıştırılan anahtar açık anahtar.", None),
        ]
        for msg, expect in rows:
            self.assert_hint(ValueError(msg), expect, repr(msg))

    def test_signature_and_format_are_unchanged(self):
        import inspect
        cls = type(self.w)
        self.assertIsInstance(inspect.getattr_static(cls, "_friendly_error"), staticmethod)
        self.assertEqual(cls._friendly_error(ValueError("x")), "⚠ Hata: x")
        self.assertEqual(cls._friendly_error(KeyError()), "⚠ Hata: KeyError")      # boş ileti
        self.assertEqual(cls._friendly_error(ValueError("Anahtar boş olamaz")),
                         "⚠ Hata: Anahtar boş olamaz\n\n💡 İpucu: Zorunlu bir alan boş. "
                         "Örnek değerleri (placeholder) referans alın.")

    def test_key_length_hint_lists_every_cipher(self):
        hint = self.hint_of(ValueError("Incorrect AES key length (5 bytes)"))
        for part in ("AES: 16/24/32", "DES: 8", "3DES: 16/24", "ChaCha20: 32", "Salsa20: 16/32"):
            self.assertIn(part, hint)

    def test_gui_shows_hint_under_the_error(self):
        self.w._select_tool_by_name("ChaCha20")
        self.field("key").setText("kisa")
        self.w.input.setPlainText("merhaba")
        self.w.run_op()
        # UX planı Aşama 3: hata ve ipucu çıktının üstündeki bantta; çıktı boş
        self.assertEqual(self.w.output.toPlainText(), "")
        out = self.w.error_band.text()
        self.assertTrue(out.startswith("⚠ Hata: "), out)
        self.assertIn("\n\n💡 İpucu: " + self.KEYLEN, out)
        self.assertTrue(self.w.statusBar().currentMessage().startswith("✖ ValueError: "))
        # açıklayıcı ileti: yalnız ileti, ipucu satırı yok
        self.w._select_tool_by_name(self.BIGINT)
        self.w.input.setPlainText("   ")
        self.w.run_op()
        out = self.w.error_band.text()
        self.assertTrue(out.startswith("⚠ Hata: "), out)
        self.assertNotIn("💡", out)


# --------------------------------------------------------------------------
class BruteKeyCountTest(_Base):
    """KA-3: durum çubuğu boş anahtarı (anahtarsız deneme) aday diye saymaz; pencereye giden
    anahtar listesi değişmez."""

    def open_brute(self):
        """Tam Brute-Force'u sahte pencereyle açar; (pencereye giden anahtarlar, durum iletisi)."""
        import gui.main_window as mw
        seen = []

        class Fake(BruteShutdownTest.FakeDialog):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                seen.append(a)

        real = mw.BruteForceDialog
        mw.BruteForceDialog = Fake
        try:
            self.w._run_brute()
        finally:
            mw.BruteForceDialog = real
            self.w._brute_dlg = None
        self.assertEqual(len(seen), 1)
        return seen[0][2], self.w.statusBar().currentMessage()

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText("SGVsbG8gV29ybGQ=")

    def test_no_keys_counts_zero(self):
        keys, msg = self.open_brute()
        self.assertEqual(keys, [""], "anahtarsız deneme pencereye yine gider")
        self.assertEqual(msg, "Tam Brute-Force penceresi açıldı · 0 anahtar adayı · "
                              "ayarları gözden geçirip ▶ Başlat'a basın")

    def test_pinboard_items_are_counted_without_the_blank_key(self):
        for t in ("K1", "K2", "K3"):
            self.w.pinboard.add_item(t)
        keys, msg = self.open_brute()
        self.assertEqual(keys, ["", "K1", "K2", "K3"])
        self.assertIn("· 3 anahtar adayı ·", msg)
        self.assertNotIn("temel anahtar", msg)
        self.w.pinboard.add_item("K2")              # yinelenen madde tek aday
        keys, msg = self.open_brute()
        self.assertEqual(keys, ["", "K1", "K2", "K3"])
        self.assertIn("· 3 anahtar adayı ·", msg)

    def test_global_key_is_counted_once(self):
        for t in ("K1", "K2", "K3"):
            self.w.pinboard.add_item(t)
        self.w.use_global_key.setChecked(True)
        self.w.global_key.setText("GENEL")
        keys, msg = self.open_brute()
        self.assertEqual(keys, ["", "K1", "K2", "K3", "GENEL"])
        self.assertIn("· 4 anahtar adayı ·", msg)
        self.w.global_key.setText("K2")             # panoda zaten var → yinelenmez
        keys, msg = self.open_brute()
        self.assertEqual(keys, ["", "K1", "K2", "K3"])
        self.assertIn("· 3 anahtar adayı ·", msg)
        self.w.global_key.setText("   ")            # yalnız boşluk → anahtar değil
        keys, msg = self.open_brute()
        self.assertEqual(keys, ["", "K1", "K2", "K3"])
        self.assertIn("· 3 anahtar adayı ·", msg)


# --------------------------------------------------------------------------
class UpdateLabelCleanupTest(_Base):
    """KA-4 (1): 'en güncel sürüm' yanıtı, önceki denetimden kalan 'yeni sürüm' etiketini kaldırır."""

    URL = "https://github.com/ornek/depo/releases"

    def _labels(self):
        from PySide6.QtWidgets import QLabel
        return [x for x in self.w.statusBar().findChildren(QLabel) if "Yeni sürüm" in x.text()]

    def test_up_to_date_removes_stale_new_version_label(self):
        self.w._on_update_available("9.9.9", self.URL)
        self.assertEqual(self._labels(), [self.w._update_label])
        self.w._on_up_to_date("1.24.0")
        self.assertIsNone(self.w._update_label)
        _env.pump(30)                               # deleteLater
        self.assertEqual(self._labels(), [], "bayat 'yeni sürüm' bağlantısı durum çubuğunda kalmamalı")
        self.assertIn("En güncel sürüm", self.w.statusBar().currentMessage())
        self.w._on_up_to_date("1.24.0")             # etiket yokken de sorunsuz
        self.assertIsNone(self.w._update_label)

    def test_label_can_be_shown_again_after_cleanup(self):
        self.w._on_update_available("9.9.9", self.URL)
        self.w._on_up_to_date("1.24.0")
        _env.pump(30)
        self.w._on_update_available("9.9.10", self.URL)
        self.assertEqual(self._labels(), [self.w._update_label])
        self.assertIn("9.9.10", self.w._update_label.text())

    def test_failed_check_keeps_the_label(self):
        self.w._on_update_available("9.9.9", self.URL)
        lbl = self.w._update_label
        self.w._on_update_failed("ağ yok")
        _env.pump(30)
        self.assertIs(self.w._update_label, lbl)
        self.assertEqual(self._labels(), [lbl])


class PinboardProblemStatusTest(_Base):
    """KA-4 (2): pano dosyası okunamaz / kaydedilemezse uyarı durum çubuğunda da görünür."""

    def setUp(self):
        super().setUp()
        self.addCleanup(self._remove_backups)

    @staticmethod
    def _remove_backups():
        for p in Path(_env.HOME).glob("pinboard.json*"):
            if p.name != "pinboard.json":
                p.unlink(missing_ok=True)

    def open_with_pinboard(self, raw, **settings):
        """Pencereyi kapatır; pano dosyasını ve (varsa) ayarları yazıp gerçek pencereyi açar."""
        import gui.pinboard as pb
        from gui.main_window import MainWindow
        _env.close_window(self.w)
        _env.reset_state()
        pb.STORE.write_bytes(raw)
        st = MainWindow._settings()
        for k, v in settings.items():
            st.setValue(k, v)
        st.sync()
        self.w = _env.make_window(fresh=False)
        _env.pump(300)
        return self.w.statusBar().currentMessage()

    def test_corrupt_file_is_reported_at_startup(self):
        msg = self.open_with_pinboard(b"{bozuk json")
        self.assertTrue(msg.startswith("⚠ Pano dosyası çözülemedi"), msg)
        self.assertIn(self.w.pinboard._load_warn, msg)
        self.assertFalse(self.w.pinboard.warn.isHidden(), "panel içi uyarı da durur")

    def test_startup_warning_survives_session_restore(self):
        # Gerçekçi açılış: son araç / reçete geri yüklenirken yazılan durum iletileri uyarıyı ezmemeli
        import json
        msg = self.open_with_pinboard(b"{bozuk json", lastTool="ROT13", inputText="Hello",
                                      recipeSrc="Hello")
        self.assertEqual(self.w.output.toPlainText(), "Uryyb", "oturum yine geri yüklenmeli")
        self.assertTrue(msg.startswith("⚠ Pano dosyası çözülemedi"), msg)
        recipe = json.dumps([{"op": "ROT13", "values": {}, "children": []}])
        msg = self.open_with_pinboard(b"{bozuk json", recipe=recipe, recipeSrc="Hello")
        self.assertEqual(self.w.recipe[0]["result"], "Uryyb")
        self.assertTrue(msg.startswith("⚠ Pano dosyası çözülemedi"), msg)
        msg = self.open_with_pinboard(b"{bozuk json", recipe=recipe, recipeSrc="Hello",
                                      lastTool="ROT13", lastNode="[0]")
        self.assertIs(self.w.current_step, self.w.recipe[0], "düğüm modu geri yüklenmeli")
        self.assertTrue(msg.startswith("⚠ Pano dosyası çözülemedi"), msg)

    def test_skipped_entries_are_reported_and_good_ones_loaded(self):
        import json
        raw = json.dumps([{"text": "iyi"}, {"text": 5}, "bozuk"]).encode("utf-8")
        msg = self.open_with_pinboard(raw)
        self.assertEqual(self.w.pinboard.all_texts(), ["iyi"])
        self.assertTrue(msg.startswith("⚠ Pano dosyasında 2 bozuk kayıt atlandı"), msg)

    def test_healthy_file_shows_no_warning(self):
        import json
        raw = json.dumps([{"text": "iyi", "note": "n"}]).encode("utf-8")
        msg = self.open_with_pinboard(raw, lastTool="ROT13", inputText="Hello", recipeSrc="Hello")
        self.assertEqual(self.w.pinboard.all_texts(), ["iyi"])
        self.assertNotIn("⚠", msg)
        self.assertIn("ROT13", msg)

    def test_automatic_update_result_does_not_hide_the_warning(self):
        # Açılıştan ~1,5 sn sonra gelen (kendiliğinden) denetim sonucu taze uyarıyı ezmemeli
        warn = self.open_with_pinboard(b"{bozuk json")
        self.assertTrue(warn.startswith("⚠ Pano"), warn)
        self.w._on_up_to_date("1.24.0")
        self.assertEqual(self.w.statusBar().currentMessage(), warn)
        self.w._on_update_failed("ağ yok")
        self.assertEqual(self.w.statusBar().currentMessage(), warn)
        self.w._on_update_available("9.9.9", "https://github.com/ornek/depo/releases")
        self.assertEqual(self.w.statusBar().currentMessage(), warn)
        self.assertIsNotNone(self.w._update_label, "yeni sürüm bağlantısı yine eklenir")
        self.w._on_update_available("<html>", "https://github.com/ornek/depo/releases")
        self.assertEqual(self.w.statusBar().currentMessage(), warn)

    def test_update_results_are_shown_otherwise(self):
        from unittest import mock
        import gui.main_window as mw
        self.open_with_pinboard(b"{bozuk json")
        # kullanıcının başlattığı denetimin sonucu her zaman yazılır
        with mock.patch.object(mw.QMessageBox, "information") as box:
            self.w._check_updates(manual=True)
            self.assertIn("denetleniyor", self.w.statusBar().currentMessage())
            self.w._on_up_to_date("1.24.0")
        box.assert_called_once()
        self.assertIn("En güncel sürüm", self.w.statusBar().currentMessage())
        # uyarı ekranda değilse (başka ileti gelmişse) kendiliğinden denetim de yazar
        self.w.pinboard.storage_problem.emit("Pano kaydedilemedi: deneme")
        self.assertEqual(self.w.statusBar().currentMessage(), "⚠ Pano kaydedilemedi: deneme")
        self.w.statusBar().showMessage("başka bir ileti")
        self.w._on_update_failed("ağ yok")
        self.assertIn("Güncelleme denetimi başarısız", self.w.statusBar().currentMessage())
        self.w.statusBar().clearMessage()           # uyarının süresi dolmuş gibi
        self.w._on_up_to_date("1.24.0")
        self.assertIn("En güncel sürüm", self.w.statusBar().currentMessage())

    def _break_store(self):
        """Pano dosyasını yazılamaz bir yola çevirir (üst 'klasör' aslında bir dosya)."""
        import gui.pinboard as pb
        blocker = Path(_env.HOME) / "klasor-degil"
        blocker.write_text("x", encoding="utf-8")
        real = pb.STORE
        pb.STORE = blocker / "pinboard.json"

        def restore():
            pb.STORE = real
            blocker.unlink(missing_ok=True)
        self.addCleanup(restore)
        return restore

    def test_save_failure_is_reported_as_timed_message(self):
        sb = self.w.statusBar()                     # sarmalayıcı canlı kalsın: çağrıları yakala
        shown = []
        orig = sb.showMessage

        def spy(text, timeout=0):
            shown.append((text, timeout))
            orig(text, timeout)
        sb.showMessage = spy
        self.addCleanup(lambda: vars(sb).pop("showMessage", None))
        self._break_store()
        self.w.pinboard.add_item("X")
        self.assertEqual(len(shown), 1, shown)
        text, timeout = shown[0]
        self.assertTrue(text.startswith("⚠ Pano kaydedilemedi"), text)
        self.assertEqual(timeout, 8000)
        self.assertEqual(sb.currentMessage(), text)

    def test_pin_button_does_not_hide_the_save_warning(self):
        restore = self._break_store()
        self.w.input.setPlainText("sabitlenecek metin")
        self.w._pin_from(self.w.input)
        self.assertIn("sabitlenecek metin", self.w.pinboard.all_texts())
        msg = self.w.statusBar().currentMessage()
        self.assertTrue(msg.startswith("⚠ Pano kaydedilemedi"), msg)
        restore()                                   # kayıt yeniden çalışınca olağan ileti döner
        self.w.input.setPlainText("ikinci metin")
        self.w._pin_from(self.w.input)
        self.assertEqual(self.w.statusBar().currentMessage(), "Pano'ya eklendi")
        self.assertTrue(self.w.pinboard.warn.isHidden())


if __name__ == "__main__":
    unittest.main()
