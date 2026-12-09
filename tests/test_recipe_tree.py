"""Reçete / işlem ağacı: zincir (pipeline), dallanma, taşıma, silme, kalıcılık."""
from tests import _env

import json
import unittest


class RecipeTreeTest(unittest.TestCase):
    def setUp(self):
        self.w = _env.make_window()
        self.w.input.setPlainText("Hello")
        _env.pump(20)

    def tearDown(self):
        _env.close_window(self.w)

    def add(self, name, parent=None):
        """Araç ekler: parent verilirse onun çocuğu (dal), yoksa kök."""
        self.w.current_step = parent
        self.w.recipe_pick.setCurrentText(name)
        self.w._add_picked(as_child=parent is not None)
        _env.pump(20)
        return (parent["children"] if parent else self.w.recipe)[-1]

    # --------------------------------------------------------------- zincir
    def test_root_runs_without_live_checkbox(self):
        root = self.add("ROT13")
        self.assertEqual(self.w.recipe_src, "Hello")
        self.assertEqual(root["result"], "Uryyb")

    def test_children_take_parent_output(self):
        root = self.add("ROT13")
        c1 = self.add("ROT13", root)
        c2 = self.add("Atbash", root)
        self.assertEqual(len(root["children"]), 2, "aynı düğüme iki çocuk = dallanma")
        self.assertEqual(c1["input"], root["result"])
        self.assertEqual(c1["result"], "Hello")
        self.assertEqual(c2["input"], root["result"])
        self.assertEqual(c2["result"], "Fibby")

    def test_three_levels(self):
        root = self.add("ROT13")
        c1 = self.add("ROT13", root)
        g = self.add("Atbash", c1)
        self.assertEqual(g["input"], c1["result"])
        self.assertEqual(g["result"], "Svool")

    def test_selecting_child_shows_parent_output_readonly(self):
        root = self.add("ROT13")
        c1 = self.add("Atbash", root)
        self.w.recipe_tree.setCurrentItem(self.w._item_for[id(c1)])
        _env.pump(20)
        self.assertTrue(self.w.input.isReadOnly())
        self.assertEqual(self.w.input.toPlainText(), root["result"])
        self.assertEqual(self.w.output.toPlainText(), "Fibby")
        self.w.recipe_tree.setCurrentItem(self.w._item_for[id(root)])
        _env.pump(20)
        self.assertFalse(self.w.input.isReadOnly(), "kök düğümde girdi düzenlenebilir olmalı")

    def test_error_does_not_run_children(self):
        root = self.add("Base64")           # varsayılan yön Decode; 'Hello' geçersiz base64
        child = self.add("ROT13", root)
        # UX planı Aşama 3: hata sonuç alanına yazılmaz (result=None, error_text)
        self.assertTrue(root["error"])
        self.assertIsNone(root["result"])
        self.assertTrue(root["error_text"])
        self.assertIsNone(child["result"])

    # --------------------------------------------------------- taşı / sil
    def test_move_roots(self):
        self.add("ROT13")
        second = self.add("Atbash")
        self.w.current_step = second
        self.w._move_node(-1)
        self.assertEqual([r["op"].name for r in self.w.recipe], ["Atbash", "ROT13"])

    def test_remove_child_unlocks_input(self):
        root = self.add("ROT13")
        child = self.add("Atbash", root)
        self.w.recipe_tree.setCurrentItem(self.w._item_for[id(child)])
        _env.pump(20)
        self.assertTrue(self.w.input.isReadOnly())
        self.w._step_remove()
        _env.pump(20)
        self.assertFalse(self.w.input.isReadOnly(), "silme sonrası girdi kilitli kalmamalı")
        self.assertEqual(self.w.input.toPlainText(), "Hello")
        self.assertEqual(root["children"], [])

    def test_remove_last_node_clears_output(self):
        root = self.add("ROT13")
        self.w.current_step = root
        self.w._step_remove()
        _env.pump(20)
        self.assertEqual(self.w.recipe, [])
        self.assertEqual(self.w.output.toPlainText(), "")

    def test_clear_unlocks_input(self):
        root = self.add("ROT13")
        child = self.add("Atbash", root)
        self.w.recipe_tree.setCurrentItem(self.w._item_for[id(child)])
        _env.pump(20)
        self.w._recipe_clear()
        _env.pump(20)
        self.assertFalse(self.w.input.isReadOnly())
        self.assertEqual(self.w.recipe, [])
        self.assertEqual(self.w.output.toPlainText(), "")

    # ----------------------------------------------------------- kalıcılık
    def test_serialize_roundtrip_keeps_shape_params_and_results(self):
        root = self.add("ROT13")
        self.add("ROT13", root)
        self.add("Atbash", root)
        vig = self.add("Vigenère")
        vig["values"]["key"] = "GIZLI"
        data = json.loads(json.dumps(self.w._serialize_recipe(), ensure_ascii=False))

        def shape(recipe):
            return [(n["op"].name, shape(n["children"])) for n in recipe]

        before = shape(self.w.recipe)
        self.w.recipe = self.w._deserialize_recipe(data)
        self.w._rebuild_recipe_tree()
        self.w._run_recipe()
        self.assertEqual(shape(self.w.recipe), before)
        self.assertEqual(self.w.recipe[1]["values"]["key"], "GIZLI")
        r = self.w.recipe[0]
        self.assertEqual(r["result"], "Uryyb")
        self.assertEqual(r["children"][0]["input"], "Uryyb")
        self.assertEqual(r["children"][0]["result"], "Hello")

    def test_unknown_tool_is_dropped_on_restore(self):
        data = [{"op": "YOK_BOYLE_ARAC", "values": {}, "children": []},
                {"op": "ROT13", "values": {}, "children": []}]
        roots = self.w._deserialize_recipe(data)
        self.assertEqual([r["op"].name for r in roots], ["ROT13"])

    def test_recipe_survives_restart(self):
        root = self.add("ROT13")
        self.add("Atbash", root)
        _env.close_window(self.w)
        self.w = _env.make_window(fresh=False)
        _env.pump(50)
        self.assertEqual([r["op"].name for r in self.w.recipe], ["ROT13"])
        self.assertEqual([c["op"].name for c in self.w.recipe[0]["children"]], ["Atbash"])
        self.assertEqual(self.w.recipe[0]["children"][0]["result"], "Fibby")


if __name__ == "__main__":
    unittest.main()
