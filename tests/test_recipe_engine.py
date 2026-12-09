"""Saf reçete motoru (gui/recipe_engine): MainWindow ile bire bir aynı sonuç (altın /
karakterizasyon), ağaç işlemleri + geri alma turları, kayıt biçimi, UndoStack."""
from tests import _env

import json
import math
import subprocess
import sys
import unittest

from core.ops import build_registry
from gui import recipe_engine as eng


REG = build_registry()


def op(name):
    o = REG.get(name)
    assert o is not None, name
    return o


def shape(roots):
    """Karşılaştırma için düğümlerin hesap alanları (ön-sıra)."""
    return [(n["op"].name, n["values"], n["input"], n["result"], n["error"])
            for n in eng.walk(roots)]


# Altın senaryolar: (ad, kayıtlı reçete JSON verisi, kaynak metin)
SCENARIOS = [
    ("doğrusal zincir",
     [{"op": "ROT13", "values": {}, "children": [
         {"op": "Atbash", "values": {}, "children": [
             {"op": "ROT13", "values": {}, "children": []}]}]}],
     "attack at dawn"),
    ("dallar",
     [{"op": "ROT13", "values": {}, "children": [
         {"op": "ROT13", "values": {}, "children": []},
         {"op": "Atbash", "values": {}, "children": [
             {"op": "Vigenère", "values": {"key": "LEMON"}, "children": []}]}]},
      {"op": "Atbash", "values": {}, "children": []}],
     "Hello World"),
    ("hatalı adım (alt dal temizliği)",
     [{"op": "Base64", "values": {}, "children": [
         {"op": "ROT13", "values": {}, "children": [
             {"op": "Atbash", "values": {}, "children": []}]}]},
      {"op": "ROT13", "values": {}, "children": []}],
     "Hello"),
    ("bilinmeyen araç dalıyla atlanır",
     [{"op": "Böyle bir araç yok", "values": {}, "children": [
         {"op": "ROT13", "values": {}, "children": []}]},
      {"op": "Atbash", "values": {}, "children": [
         {"op": "Yok da yok", "values": {}, "children": []},
         {"op": "ROT13", "values": {}, "children": []}]}],
     "yellowsubmarine"),
    ("eksik / bozuk parametre",
     [{"op": "Vigenère", "values": {"key": 12345, "mode": ["x"]}, "children": [
         {"op": "Caesar / ROT-N", "values": {"shift": "abc"}, "children": []},
         {"op": "Caesar / ROT-N", "values": {"shift": 1e30}, "children": []},
         {"op": "Caesar / ROT-N", "values": {"shift": float("nan")}, "children": []},
         {"op": "Caesar / ROT-N", "values": None, "children": None}]}],
     "attack at dawn"),
    ("bozuk kayıt yok sayılır",
     [None, 5, "x", {"op": 7, "values": {}}, {"values": {}},
      {"op": "ROT13", "values": [], "children": [None, {"op": "Atbash"}]}],
     "LEMON"),
    ("legacy_defaults (kayıtta strict_pad yok)",
     [{"op": "AES", "values": {"direction": "Decrypt", "key": "00" * 16, "key_fmt": "Hex",
                               "mode": "ECB", "iv": "", "padding": True},
       "children": []}],
     "00112233445566778899aabbccddeeff"),
]


class EngineIsPureTest(unittest.TestCase):
    def test_engine_does_not_import_pyside(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import gui.recipe_engine; "
                "print(sorted(m for m in sys.modules if m.split('.')[0] == 'PySide6'))")
        out = subprocess.run([sys.executable, "-c", code, str(_env.ROOT)],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "[]")


class GoldenAgainstMainWindowTest(unittest.TestCase):
    """Motor işlevleri MainWindow'un bugünkü yöntemleriyle AYNI sonucu verir."""

    @classmethod
    def setUpClass(cls):
        cls.w = _env.make_window()

    @classmethod
    def tearDownClass(cls):
        _env.close_window(cls.w)

    def window_run(self, data, src, rich_node_path=None):
        w = self.w
        w.recipe = w._deserialize_recipe(json.loads(json.dumps(data)))
        w.recipe_src = src
        w.current_step = None
        rich_node = eng.node_at(w.recipe, rich_node_path) if rich_node_path else None
        st = w._run_recipe(rich_node=rich_node)
        return w.recipe, st

    def engine_run(self, data, src, rich_node_path=None, error_as_result=True):
        roots = eng.deserialize(json.loads(json.dumps(data)), REG)
        rich_node = eng.node_at(roots, rich_node_path) if rich_node_path else None
        st = eng.run_tree(roots, src, rich_node=rich_node, error_as_result=error_as_result)
        return roots, st

    def test_num_range_matches_param_panel(self):
        from gui.param_panel import ParamPanel
        n = 0
        for o in REG.all():
            for prm in o.params():
                if prm.ptype in ("int", "float"):
                    self.assertEqual(eng.num_range(prm), ParamPanel.num_range(prm),
                                     (o.name, prm.name))
                    n += 1
        self.assertGreater(n, 10)

    def test_default_values_match(self):
        for o in REG.all():
            self.assertEqual(eng.default_values(o), self.w._default_values(o), o.name)

    def test_compatible_and_saved_values_match(self):
        probes = [True, False, 0, 5, -7, 3.5, "7", "abc", "", float("nan"), float("inf"),
                  1e30, None, [], {"a": 1}, "CBC", "Decrypt"]
        for o in REG.all():
            names = [p.name for p in o.params()]
            for probe in probes:
                vals = {n: probe for n in names}
                vals["olmayan_param"] = probe
                got = eng.compatible_values(o, vals)
                want = self.w._compatible_values(o, vals)
                self.assertEqual(repr(got), repr(want), (o.name, probe))
                self.assertEqual(repr(eng.saved_values(o, vals)),
                                 repr(self.w._saved_values(o, vals)), (o.name, probe))
            for saved in (None, [], "x", {}, {names[0]: "1"} if names else {}):
                self.assertEqual(repr(eng.saved_values(o, saved)),
                                 repr(self.w._saved_values(o, saved)), (o.name, saved))

    def test_legacy_defaults_fill_missing_param(self):
        aes = op("AES")
        self.assertFalse(eng.saved_values(aes, {"key": "00"})["strict_pad"])
        self.assertTrue(eng.saved_values(aes, {"strict_pad": True})["strict_pad"])
        self.assertTrue(eng.default_values(aes)["strict_pad"], "yeni düğüm params() varsayılanı")

    def test_scenarios_same_results(self):
        for name, data, src in SCENARIOS:
            with self.subTest(name):
                wroots, _ = self.window_run(data, src)
                # Pencere hatayı sonuç metnine değil hata bandına yazar (error_as_result=False).
                eroots, _ = self.engine_run(data, src, error_as_result=False)
                self.assertEqual(shape(eroots), shape(wroots))
                self.assertEqual([n["error_text"] for n in eng.walk(eroots)],
                                 [n["error_text"] for n in eng.walk(wroots)])
                self.assertEqual(eng.serialize(eroots), self.w._serialize_recipe())
                self.assertEqual(json.dumps(eng.serialize(eroots), ensure_ascii=False),
                                 json.dumps(self.w._serialize_recipe(), ensure_ascii=False))
                # aynı JSON + kaynak → ikinci çalıştırmada da aynı sonuçlar
                again, _ = self.engine_run(json.loads(json.dumps(eng.serialize(eroots))), src,
                                           error_as_result=False)
                self.assertEqual(shape(again), shape(eroots))

    def test_error_scenario_details(self):
        _, data, src = SCENARIOS[2]
        roots, _ = self.engine_run(data, src)
        base64 = roots[0]
        self.assertTrue(base64["error"])
        self.assertTrue(base64["result"].startswith("[HATA] "))
        self.assertEqual(base64["result"], "[HATA] " + base64["error_text"])
        child, grandchild = base64["children"][0], base64["children"][0]["children"][0]
        for n in (child, grandchild):
            self.assertIsNone(n["result"])
            self.assertEqual(n["input"], "")
            self.assertFalse(n["error"])
        self.assertEqual(roots[1]["result"], "Uryyb", "kardeş kök etkilenmez")

    def test_unknown_tool_skipped_with_branch(self):
        _, data, src = SCENARIOS[3]
        roots, _ = self.engine_run(data, src)
        self.assertEqual([n["op"].name for n in eng.walk(roots)], ["Atbash", "ROT13"])

    def test_rich_node_single_computation(self):
        data = [{"op": "ROT13", "values": {}, "children": [
            {"op": "★ Otomatik analiz (Magic)", "values": {"depth": 2}, "children": []}]}]
        src = "nggnpx ng qnja"
        wroots, wst = self.window_run(data, src, [0, 0])
        eroots, est = self.engine_run(data, src, [0, 0])
        self.assertIsNotNone(est)
        self.assertIsNotNone(wst)
        self.assertEqual(shape(eroots), shape(wroots))
        magic = eng.node_at(eroots, [0, 0])
        self.assertEqual(magic["result"], magic["op"]._format(est))
        self.assertEqual(est["input"], wst["input"])
        # rich_node verilmezse zengin durum dönmez, düz run() kullanılır
        roots, st = self.engine_run(data, src)
        self.assertIsNone(st)
        self.assertEqual(eng.node_at(roots, [0, 0])["result"], magic["result"])


class RunTreeTest(unittest.TestCase):
    def chain(self, *names):
        roots, parent = [], None
        for n in names:
            parent = eng.add(roots, op(n), parent)
        return roots

    def test_empty_returns_none(self):
        self.assertIsNone(eng.run_tree([], "x"))

    def test_disabled_passes_input_through(self):
        roots = self.chain("ROT13", "Atbash", "ROT13")
        mid = roots[0]["children"][0]
        eng.set_disabled(mid, True)
        eng.run_tree(roots, "Hello")
        self.assertEqual(mid["input"], "Uryyb")
        self.assertEqual(mid["result"], "Uryyb")
        self.assertFalse(mid["error"])
        self.assertEqual(mid["children"][0]["result"], "Hello")

    def test_disabled_error_step_does_not_fail(self):
        roots = self.chain("Base64", "ROT13")
        eng.set_disabled(roots[0], True)
        eng.run_tree(roots, "Hello")
        self.assertFalse(roots[0]["error"])
        self.assertEqual(roots[0]["result"], "Hello")
        self.assertEqual(roots[0]["children"][0]["result"], "Uryyb")
        self.assertEqual(eng.error_count(roots), 0)

    def test_error_then_disabled_resets_error(self):
        # Önce hata veren düğüm sonra devre dışı bırakılır: hata bayrağı/iletisi sıfırlanmalı,
        # alt dal temizlenmek yerine girdiyle çalışmalı.
        roots = self.chain("Base64", "ROT13")
        child = roots[0]["children"][0]
        eng.run_tree(roots, "Hello")
        self.assertTrue(roots[0]["error"])
        self.assertTrue(roots[0]["error_text"])
        self.assertIsNone(child["result"])
        eng.set_disabled(roots[0], True)
        eng.run_tree(roots, "Hello")
        self.assertFalse(roots[0]["error"])
        self.assertEqual(roots[0]["error_text"], "")
        self.assertEqual(roots[0]["result"], "Hello")
        self.assertEqual(child["input"], "Hello")
        self.assertEqual(child["result"], "Uryyb")
        self.assertIsNone(eng.first_error(roots))

    def test_error_as_result_false(self):
        roots = self.chain("Base64", "ROT13")
        child = roots[0]["children"][0]
        child["result"], child["input"] = "bayat", "bayat"      # önceki çalıştırmadan kalan
        eng.run_tree(roots, "Hello", error_as_result=False)
        self.assertTrue(roots[0]["error"])
        self.assertIsNone(roots[0]["result"])
        self.assertTrue(roots[0]["error_text"])
        self.assertNotIn("[HATA]", roots[0]["error_text"])
        self.assertIsNone(child["result"])
        self.assertEqual(child["input"], "")

    def test_error_cleared_on_success(self):
        roots = self.chain("Base64")
        eng.run_tree(roots, "Hello")
        self.assertTrue(roots[0]["error"])
        eng.run_tree(roots, "SGVsbG8=")
        self.assertFalse(roots[0]["error"])
        self.assertEqual(roots[0]["error_text"], "")
        self.assertEqual(roots[0]["result"], "Hello")

    def test_resolve_supplies_effective_values(self):
        roots = []
        a = eng.add(roots, op("Vigenère"), values={"key": "KEY"})
        b = eng.add(roots, op("Vigenère"), values={"key": "KEY"})
        b["key_linked"] = True
        a["key_linked"] = True
        enc = op("Vigenère").run("ATTACKATDAWN", {**a["values"], "direction": "Encode",
                                                  "key": "LEMON"})

        def resolve(node):
            v = dict(node["values"])
            if node.get("key_linked"):
                v["key"] = "LEMON"
            return v
        eng.run_tree(roots, enc, resolve=resolve)
        self.assertEqual(a["result"], "ATTACKATDAWN")
        self.assertEqual(b["result"], "ATTACKATDAWN")
        self.assertEqual(a["values"]["key"], "KEY", "saklı değer ezilmez")

    def test_resolve_error_is_node_error(self):
        roots = self.chain("ROT13")

        def resolve(node):
            raise ValueError("çözülemedi")
        eng.run_tree(roots, "x", resolve=resolve)
        self.assertTrue(roots[0]["error"])
        self.assertEqual(roots[0]["error_text"], "ValueError: çözülemedi")


class SerializeTest(unittest.TestCase):
    def test_false_flags_not_written(self):
        roots = []
        r = eng.add(roots, op("ROT13"))
        eng.add(roots, op("Atbash"), r)
        r["disabled"] = False
        r["key_linked"] = False
        data = eng.serialize(roots)
        self.assertEqual(data, [{"op": "ROT13", "values": {}, "children": [
            {"op": "Atbash", "values": {}, "children": []}]}])

    def test_true_flags_written_and_read(self):
        roots = []
        r = eng.add(roots, op("Vigenère"))
        c = eng.add(roots, op("ROT13"), r)
        eng.set_disabled(c, True)
        r["key_linked"] = True
        data = json.loads(json.dumps(eng.serialize(roots)))
        self.assertIs(data[0]["key_linked"], True)
        self.assertNotIn("disabled", data[0])
        self.assertIs(data[0]["children"][0]["disabled"], True)
        back = eng.deserialize(data, REG)
        self.assertTrue(back[0]["key_linked"])
        self.assertFalse(back[0]["disabled"])
        self.assertTrue(back[0]["children"][0]["disabled"])
        self.assertFalse(back[0]["children"][0]["key_linked"])
        self.assertIs(back[0]["children"][0]["parent"], back[0])
        self.assertEqual(eng.serialize(back), eng.serialize(roots))

    def test_old_record_reads_flags_false_and_non_bool_ignored(self):
        back = eng.deserialize([{"op": "ROT13", "values": {}, "children": [],
                                 "disabled": "evet", "key_linked": 1}], REG)
        self.assertFalse(back[0]["disabled"])
        self.assertFalse(back[0]["key_linked"])

    def test_deserialize_garbage(self):
        for bad in (None, 5, "x", {"op": "ROT13"}, [[]]):
            self.assertEqual(eng.deserialize(bad, REG), [])

    def test_new_node_fields(self):
        n = eng.new_node(op("Vigenère"))
        self.assertEqual(n["values"], eng.default_values(op("Vigenère")))
        for k, v in (("input", ""), ("result", None), ("error", False), ("children", []),
                     ("parent", None), ("disabled", False), ("key_linked", False),
                     ("error_text", "")):
            self.assertEqual(n[k], v, k)
        given = {"key": "LEMON"}
        m = eng.new_node(op("Vigenère"), n, given)
        self.assertEqual(m["values"]["key"], "LEMON")
        self.assertEqual(set(m["values"]), set(n["values"]), "eksik parametre varsayılanla dolar")
        self.assertIsNot(m["values"], given)
        self.assertIs(m["parent"], n)
        self.assertEqual(n["children"], [], "new_node ağaca bağlamaz")


class TreeOpsUndoTest(unittest.TestCase):
    """Her ağaç işlemi: serileştir → işlem → undo → serileştir EŞİT (redo da geri getirir)."""

    def setUp(self):
        self.roots = []
        self.a = eng.add(self.roots, op("ROT13"))
        self.b = eng.add(self.roots, op("Atbash"), self.a)
        self.c = eng.add(self.roots, op("Vigenère"), self.a, {"key": "LEMON"})
        self.d = eng.add(self.roots, op("ROT13"), self.c)
        self.e = eng.add(self.roots, op("Caesar / ROT-N"))
        self.src = "attack at dawn"
        eng.run_tree(self.roots, self.src)
        self.stack = eng.UndoStack()

    def roundtrip(self, label, action, selected=None):
        before = json.dumps(eng.serialize(self.roots), ensure_ascii=False)
        self.stack.push(label, eng.snapshot(self.roots, self.src, selected))
        result = action()
        after = json.dumps(eng.serialize(self.roots), ensure_ascii=False)
        self.assertNotEqual(after, before, label)
        got = self.stack.undo(eng.snapshot(self.roots, self.src))
        self.assertEqual(got[0], label)
        roots, src, sel = eng.restore(got[1], REG)
        self.assertEqual(json.dumps(eng.serialize(roots), ensure_ascii=False), before)
        self.assertEqual(src, self.src)
        self.assertEqual(sel, eng.node_path(self.roots, selected) if selected else None)
        self.assertEqual(self.stack.redo_label(), label)
        got = self.stack.redo(eng.snapshot(roots, src))
        roots2, _, _ = eng.restore(got[1], REG)
        self.assertEqual(json.dumps(eng.serialize(roots2), ensure_ascii=False), after)
        return result

    def check_parents(self, roots):
        for r in roots:
            self.assertIsNone(r["parent"])
        for n in eng.walk(roots):
            for ch in n["children"]:
                self.assertIs(ch["parent"], n)

    def test_add(self):
        n = self.roundtrip("ekle", lambda: eng.add(self.roots, op("Atbash"), self.b))
        self.assertIs(n["parent"], self.b)
        self.assertIs(self.b["children"][-1], n)
        r = eng.add(self.roots, op("ROT13"))
        self.assertIs(self.roots[-1], r)
        self.check_parents(self.roots)

    def test_duplicate_with_branch(self):
        cp = self.roundtrip("çoğalt", lambda: eng.duplicate(self.roots, self.c), self.c)
        sib = self.a["children"]
        self.assertIs(sib[2], cp, "kopya hemen SONRASINDA")
        self.assertEqual([n is self.c for n in sib], [False, True, False])
        self.assertEqual(cp["values"], self.c["values"])
        self.assertIsNot(cp["values"], self.c["values"])
        self.assertIs(cp["op"], self.c["op"])
        self.assertEqual(len(cp["children"]), 1)
        self.assertIsNot(cp["children"][0], self.d)
        self.assertEqual(cp["children"][0]["values"], self.d["values"])
        self.assertIsNone(cp["result"])
        self.assertEqual(cp["input"], "")
        self.assertFalse(cp["error"])
        cp["values"]["key"] = "ORANGE"
        self.assertEqual(self.c["values"]["key"], "LEMON", "kopya ayrı nesne")
        self.check_parents(self.roots)

    def test_duplicate_without_branch_and_flags(self):
        eng.set_disabled(self.c, True)
        self.c["key_linked"] = True
        cp = eng.duplicate(self.roots, self.c, with_branch=False)
        self.assertEqual(cp["children"], [])
        self.assertTrue(cp["disabled"])
        self.assertTrue(cp["key_linked"])
        root_cp = eng.duplicate(self.roots, self.a)
        self.assertIs(self.roots[1], root_cp)
        self.assertIs(self.roots[2], self.e)
        self.check_parents(self.roots)

    def test_insert_above(self):
        new = self.roundtrip("araya", lambda: eng.insert_above(self.roots, self.c, op("Atbash")))
        self.assertIs(self.a["children"][1], new)
        self.assertIs(new["parent"], self.a)
        self.assertEqual(new["children"], [self.c])
        self.assertIs(self.c["parent"], new)
        top = eng.insert_above(self.roots, self.a, op("ROT13"), {"x": 1})
        self.assertIs(self.roots[0], top)
        self.assertIsNone(top["parent"])
        self.assertEqual(top["values"].get("x"), 1)
        self.check_parents(self.roots)
        eng.run_tree(self.roots, self.src)
        self.assertEqual(self.c["input"], new["result"])

    def test_remove_only(self):
        extra = eng.add(self.roots, op("Atbash"), self.c)
        removed = self.roundtrip("yalnız sil", lambda: eng.remove_only(self.roots, self.c))
        self.assertIs(removed, self.c)
        self.assertEqual([n["op"].name for n in self.a["children"]], ["Atbash", "ROT13", "Atbash"])
        self.assertIs(self.a["children"][1], self.d)
        self.assertIs(self.a["children"][2], extra)
        for ch in (self.d, extra):
            self.assertIs(ch["parent"], self.a)
        self.check_parents(self.roots)
        # kök silinince çocukları kök olur (aynı konumda)
        eng.remove_only(self.roots, self.a)
        self.assertEqual(len(self.roots), 4)
        self.assertIs(self.roots[0], self.b)
        self.assertIs(self.roots[-1], self.e)
        self.check_parents(self.roots)

    def test_remove_branch(self):
        self.assertEqual(eng.branch_size(self.a), 4)
        self.assertEqual(eng.branch_size(self.d), 1)
        self.roundtrip("dalıyla sil", lambda: eng.remove_branch(self.roots, self.c))
        self.assertEqual(self.a["children"], [self.b])
        self.assertEqual(eng.count(self.roots), 3)
        eng.remove_branch(self.roots, self.a)
        self.assertEqual(self.roots, [self.e])

    def test_move(self):
        self.assertTrue(self.roundtrip("taşı", lambda: eng.move(self.roots, self.b, 1)))
        self.assertEqual(self.a["children"], [self.c, self.b])
        before = json.dumps(eng.serialize(self.roots))
        self.assertFalse(eng.move(self.roots, self.b, 1), "uçta")
        self.assertFalse(eng.move(self.roots, self.c, -1), "uçta")
        self.assertFalse(eng.move(self.roots, self.a, -1))
        self.assertFalse(eng.move(self.roots, self.e, 1))
        self.assertEqual(json.dumps(eng.serialize(self.roots)), before)
        self.assertTrue(eng.move(self.roots, self.e, -1))
        self.assertEqual(self.roots, [self.e, self.a])

    def test_set_disabled(self):
        self.roundtrip("devre dışı", lambda: eng.set_disabled(self.b, True))
        self.assertTrue(self.b["disabled"])
        eng.set_disabled(self.b, False)
        self.assertFalse(self.b["disabled"])
        self.assertNotIn("disabled", json.dumps(eng.serialize(self.roots)))

    def test_branch_with_keys(self):
        self.c["key_linked"] = True
        keys = ["ALPHA", "BRAVO", "CHARLIE"]
        made = self.roundtrip("anahtarlarla dallandır",
                              lambda: eng.branch_with_keys(self.roots, self.c, keys, "key"))
        self.assertEqual(len(made), 3)
        self.assertEqual(len(self.a["children"]), 5)
        self.assertIs(self.a["children"][1], self.c)
        self.assertEqual(self.a["children"][2:], made)
        self.assertEqual([m["values"]["key"] for m in made], keys)
        for m in made:
            self.assertFalse(m["key_linked"])
            self.assertEqual(m["children"], [], "varsayılan: dalsız")
            self.assertIs(m["parent"], self.a)
        self.assertEqual(self.c["values"]["key"], "LEMON")
        self.assertTrue(self.c["key_linked"])
        # tek geri alma hepsini kaldırır (roundtrip içinde sınandı); dalıyla + sınır
        many = eng.branch_with_keys(self.roots, self.c, [f"K{i}" for i in range(30)], "key",
                                    with_branch=True)
        self.assertEqual(len(many), 20)
        self.assertEqual(len(many[0]["children"]), 1)
        self.assertEqual(eng.branch_with_keys(self.roots, self.c, keys, "key", limit=2)[-1]
                         ["values"]["key"], "BRAVO")
        self.check_parents(self.roots)

    def test_node_not_in_tree_raises_value_error(self):
        # Bağlanmamış yeni düğüm ve geri alma sonrası yeniden kurulmuş ağaçta ESKİ ağaçtan
        # kalan düğüm: tüm konum gerektiren işlemler tek tip ValueError atar, hiçbir ağaç
        # (eski ağaç dahil) değişmez.
        stray = eng.new_node(op("Vigenère"))
        new_roots, _, _ = eng.restore(eng.snapshot(self.roots, self.src), REG)
        stale = self.c                      # self.roots'ta; new_roots'ta değil
        before_new = json.dumps(eng.serialize(new_roots), ensure_ascii=False)
        before_old = json.dumps(eng.serialize(self.roots), ensure_ascii=False)
        actions = {
            "duplicate": lambda r, n: eng.duplicate(r, n),
            "insert_above": lambda r, n: eng.insert_above(r, n, op("Atbash")),
            "remove_only": lambda r, n: eng.remove_only(r, n),
            "remove_branch": lambda r, n: eng.remove_branch(r, n),
            "move": lambda r, n: eng.move(r, n, 1),
            "branch_with_keys": lambda r, n: eng.branch_with_keys(r, n, ["X"], "key"),
        }
        for name, act in actions.items():
            for roots, node in ((self.roots, stray), (new_roots, stale), (new_roots, None)):
                with self.subTest(name, node=node is stale):
                    with self.assertRaises(ValueError) as cm:
                        act(roots, node)
                    self.assertIn("ağaçta değil", str(cm.exception))
        self.assertEqual(json.dumps(eng.serialize(new_roots), ensure_ascii=False), before_new)
        self.assertEqual(json.dumps(eng.serialize(self.roots), ensure_ascii=False), before_old)
        self.assertIsNone(stray["parent"])
        self.assertEqual(stray["children"], [])

    def test_copies_equal_after_snapshot_roundtrip(self):
        # Kopya kayıt turundaki gibi kurulur: işlemden hemen sonraki kopya ile geri al → yinele
        # sonrası aynı konumdaki düğüm bire bir aynı (kaynağında params'ta olmayan / aralık
        # dışı değer olsa da).
        self.c["values"]["extra"] = "params'ta yok"
        self.d["values"]["extra"] = 1
        self.e["values"]["shift"] = 99                    # aralık dışı (0..25)
        self.e["values"]["direction"] = "Encode"

        def ser(nodes):
            return json.dumps(eng.serialize(nodes), ensure_ascii=False)
        for label, action in (
                ("çoğalt", lambda: [eng.duplicate(self.roots, self.c)]),
                ("çoğalt kök", lambda: [eng.duplicate(self.roots, self.e)]),
                ("dallandır", lambda: eng.branch_with_keys(self.roots, self.c, ["ALPHA", "BRAVO"],
                                                           "key", with_branch=True))):
            with self.subTest(label):
                self.stack.push(label, eng.snapshot(self.roots, self.src))
                made = action()
                paths = [eng.node_path(self.roots, m) for m in made]
                _, snap = self.stack.undo(eng.snapshot(self.roots, self.src))
                undone, src, _ = eng.restore(snap, REG)
                _, snap = self.stack.redo(eng.snapshot(undone, src))
                redone, _, _ = eng.restore(snap, REG)
                for m, p in zip(made, paths):
                    self.assertEqual(ser([eng.node_at(redone, p)]), ser([m]))
        self.assertEqual(self.roots[2]["values"], {"direction": "Encode", "shift": 25})
        kids = self.a["children"]                       # [b, c, ALPHA, BRAVO, c-kopyası]
        self.assertEqual([n["values"]["key"] for n in kids[2:4]], ["ALPHA", "BRAVO"])
        for n in kids[2:]:
            self.assertNotIn("extra", n["values"])
            self.assertEqual(n["values"]["direction"], self.c["values"]["direction"])
        self.assertNotIn("extra", kids[2]["children"][0]["values"], "dal da kayıt turundan")
        self.check_parents(self.roots)

    def test_branch_with_keys_rejects_non_param_key(self):
        before = json.dumps(eng.serialize(self.roots), ensure_ascii=False)
        with self.assertRaises(ValueError):
            eng.branch_with_keys(self.roots, self.a, ["X"], "key")     # ROT13: parametresiz
        with self.assertRaises(ValueError):
            eng.branch_with_keys(self.roots, self.c, ["X"], "anahtar")
        self.assertEqual(json.dumps(eng.serialize(self.roots), ensure_ascii=False), before)


class QueryTest(unittest.TestCase):
    def setUp(self):
        self.roots = []
        self.a = eng.add(self.roots, op("ROT13"))
        self.b = eng.add(self.roots, op("Base64"), self.a)
        self.c = eng.add(self.roots, op("ROT13"), self.b)
        self.d = eng.add(self.roots, op("Atbash"), self.a)
        self.e = eng.add(self.roots, op("Base64"))

    def test_walk_count(self):
        self.assertEqual(list(eng.walk(self.roots)), [self.a, self.b, self.c, self.d, self.e])
        self.assertEqual(eng.count(self.roots), 5)
        self.assertEqual(eng.count([]), 0)

    def test_errors_and_leaf(self):
        self.assertIsNone(eng.first_error(self.roots))
        self.assertIs(eng.leaf_of_first_chain(self.roots), self.c)
        eng.run_tree(self.roots, "Hello")            # Base64 Decode('Uryyb') hata verir
        self.assertEqual(eng.error_count(self.roots), 2)
        self.assertIs(eng.first_error(self.roots), self.b)
        self.assertIs(eng.leaf_of_first_chain(self.roots), self.b, "hata varsa hatalı düğüm")
        self.assertIsNone(eng.leaf_of_first_chain([]))
        self.assertIsNone(eng.first_error([]))

    def test_paths(self):
        self.assertEqual(eng.node_path(self.roots, self.c), [0, 0, 0])
        self.assertEqual(eng.node_path(self.roots, self.d), [0, 1])
        self.assertEqual(eng.node_path(self.roots, self.e), [1])
        self.assertIsNone(eng.node_path(self.roots, eng.new_node(op("ROT13"))))
        self.assertIsNone(eng.node_path(self.roots, None))
        self.assertIs(eng.node_at(self.roots, [0, 0, 0]), self.c)
        for bad in (None, [], [5], [0, 9], [True], ["0"], "0", [0, -1]):
            self.assertIsNone(eng.node_at(self.roots, bad), bad)
        for n in eng.walk(self.roots):
            self.assertIs(eng.node_at(self.roots, eng.node_path(self.roots, n)), n)

    def test_root_and_chain(self):
        self.assertIs(eng.root_of(self.c), self.a)
        self.assertIs(eng.root_of(self.e), self.e)
        self.assertEqual(eng.chain_to(self.c), [self.a, self.b, self.c])
        self.assertEqual(eng.chain_to(self.e), [self.e])


class SnapshotTest(unittest.TestCase):
    def test_roundtrip_with_selection(self):
        roots = []
        a = eng.add(roots, op("ROT13"))
        b = eng.add(roots, op("Vigenère"), a, {"key": "LEMON"})
        b["key_linked"] = True
        snap = eng.snapshot(roots, "attack at dawn", b)
        self.assertIsInstance(snap, str)
        r2, src, sel = eng.restore(snap, REG)
        self.assertEqual(eng.serialize(r2), eng.serialize(roots))
        self.assertEqual(src, "attack at dawn")
        self.assertEqual(sel, [0, 0])
        self.assertTrue(eng.node_at(r2, sel)["key_linked"])
        self.assertIsNone(eng.restore(eng.snapshot(roots, "x"), REG)[2])

    def test_restore_garbage(self):
        for bad in ("", "{", "null", "[]", '{"recipe": 5, "src": 3, "selected": "x"}', None):
            self.assertEqual(eng.restore(bad, REG), ([], "", None), bad)


class UndoStackTest(unittest.TestCase):
    def test_basic(self):
        s = eng.UndoStack()
        self.assertFalse(s.can_undo())
        self.assertFalse(s.can_redo())
        self.assertIsNone(s.undo("now"))
        self.assertIsNone(s.redo("now"))
        self.assertIsNone(s.undo_label())
        s.push("A eklendi", "s0")
        s.push("B eklendi", "s1")
        self.assertEqual(s.undo_label(), "B eklendi")
        self.assertEqual(s.undo("s2"), ("B eklendi", "s1"))
        self.assertEqual(s.redo_label(), "B eklendi")
        self.assertEqual(s.undo("s1"), ("A eklendi", "s0"))
        self.assertFalse(s.can_undo())
        self.assertEqual(s.redo("s0"), ("A eklendi", "s1"))
        self.assertEqual(s.redo("s1"), ("B eklendi", "s2"))
        self.assertFalse(s.can_redo())
        s.clear()
        self.assertFalse(s.can_undo() or s.can_redo())

    def test_limit_50(self):
        s = eng.UndoStack()
        for i in range(60):
            s.push(f"#{i}", f"s{i}")
        n = 0
        last = None
        while s.can_undo():
            last = s.undo("x")
            n += 1
        self.assertEqual(n, 50)
        self.assertEqual(last, ("#10", "s10"))
        small = eng.UndoStack(limit=3)
        for i in range(5):
            small.push(str(i), i)
        self.assertEqual([small.undo(None)[0] for _ in range(3)], ["4", "3", "2"])
        self.assertFalse(small.can_undo())

    def test_limit_none_zero_and_invalid(self):
        unlimited = eng.UndoStack(limit=None)
        for i in range(120):
            unlimited.push(str(i), i)
        n = 0
        while unlimited.undo("x"):
            n += 1
        self.assertEqual(n, 120, "None: sınırsız")
        while unlimited.redo("y"):
            pass
        self.assertEqual(len([1 for _ in iter(lambda: unlimited.undo("z"), None)]), 120)
        none_kept = eng.UndoStack(limit=0)
        for i in range(5):
            none_kept.push(str(i), i)
            none_kept.push("p", i, coalesce="k")
        self.assertFalse(none_kept.can_undo(), "0: hiç kayıt tutulmaz")
        self.assertIsNone(none_kept.undo("x"))
        one = eng.UndoStack(limit=1)
        one.push("A", "a")
        one.push("B", "b")
        self.assertEqual(one.undo("c"), ("B", "b"))
        self.assertFalse(one.can_undo())
        for bad in (-1, -50, 2.5, "50", True, False):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                eng.UndoStack(limit=bad)

    def test_coalesce(self):
        s = eng.UndoStack()
        s.push("Yapı", "s0")
        for i in range(5):
            s.push("Parametre: key", f"p{i}", coalesce=("param", (0,)))
        s.push("Parametre: mode", "q0", coalesce=("param", (1,)))
        self.assertEqual(s.undo("now"), ("Parametre: mode", "q0"))
        self.assertEqual(s.undo("q0"), ("Parametre: key", "p0"), "ilk kaydın durumu kalır")
        self.assertEqual(s.undo("p0"), ("Yapı", "s0"))
        # undo sonrası aynı anahtar yeni kayıt açar
        s2 = eng.UndoStack()
        s2.push("k", "a", coalesce="k")
        s2.undo("b")
        s2.push("k", "c", coalesce="k")
        s2.push("k", "d", coalesce="k")
        self.assertEqual(s2.undo("e"), ("k", "c"))
        self.assertFalse(s2.can_undo())
        # seal() birleştirmeyi keser
        s3 = eng.UndoStack()
        s3.push("k", "a", coalesce="k")
        s3.seal()
        s3.push("k", "b", coalesce="k")
        self.assertEqual(s3.undo("c"), ("k", "b"))
        self.assertTrue(s3.can_undo())

    def test_undo_redo_break_coalesce_with_nonempty_stack(self):
        # Yığın boş değilken: undo sonrası aynı parametreye yazım önceki ('Yapı') kayda
        # sessizce birleşmemeli, yeni kayıt açmalı.
        s = eng.UndoStack()
        s.push("Yapı", "s0")
        s.push("P", "p0", coalesce="k")
        self.assertEqual(s.undo("p1"), ("P", "p0"))
        s.push("P", "p0b", coalesce="k")
        self.assertEqual(s.undo("p2"), ("P", "p0b"), "ayrı kayıt")
        self.assertEqual(s.undo("p0b"), ("Yapı", "s0"))
        self.assertFalse(s.can_undo())
        # redo sonrası aynı anahtarla yazım da yinelenen kayda birleşmez
        r = eng.UndoStack()
        r.push("Yapı", "s0")
        r.push("P", "p0", coalesce="k")
        r.undo("p1")
        self.assertEqual(r.redo("p0"), ("P", "p1"))
        r.push("P", "p1b", coalesce="k")
        self.assertEqual(r.undo("p2"), ("P", "p1b"), "ayrı kayıt")
        self.assertEqual(r.undo("p1b"), ("P", "p0"))
        self.assertEqual(r.undo("p0"), ("Yapı", "s0"))
        self.assertFalse(r.can_undo())

    def test_new_push_drops_redo(self):
        s = eng.UndoStack()
        s.push("A", "s0")
        s.push("B", "s1")
        s.undo("s2")
        self.assertTrue(s.can_redo())
        s.push("C", "s1b")
        self.assertFalse(s.can_redo())
        self.assertIsNone(s.redo_label())
        # birleştirilen kayıt da redo dalını siler
        s.undo("x")
        s.push("P", "y", coalesce="p")
        self.assertFalse(s.can_redo())

    def test_peek_does_not_pop_and_len_counts_undo(self):
        s = eng.UndoStack()
        self.assertIsNone(s.peek_undo())
        self.assertIsNone(s.peek_redo())
        self.assertEqual(len(s), 0)
        s.push("A", ("t0", None))
        s.push("B", ("t1", "src"))
        self.assertEqual(s.peek_undo(), ("B", ("t1", "src")))
        self.assertEqual(len(s), 2, "peek kaydı yığından çıkarmaz")
        s.undo(("t2", "src2"))
        self.assertEqual(s.peek_redo(), ("B", ("t2", "src2")))
        self.assertEqual(s.peek_undo(), ("A", ("t0", None)))
        self.assertEqual(len(s), 1)


if __name__ == "__main__":
    unittest.main()
