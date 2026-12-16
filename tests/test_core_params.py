"""Param rolleri ve koşulları (UX planı Aşama 3 / Aşama 5): role, active_if, is_active, key_param."""
from tests import _env  # noqa: F401

import dataclasses
import unittest

from core.operation import Operation, Param, is_active, key_param, KEY_NAMES
from core.ops import build_registry, modern
from core.ops.classical import FourSquareOp
from core.ops.modern import (AESOp, DESOp, DES3Op, BlowfishOp, CAST5Op, OpenSSLAESOp,
                             _BlockCipher)
from core.ops.textops import DeinterleaveOp
from core.ops.transform import BinaryToTextOp

BLOCK_OPS = [AESOp, DESOp, DES3Op, BlowfishOp, CAST5Op]


def _op(*params):
    """Verilen parametrelerle küçük bir deneme aracı."""
    class _T(Operation):
        name = "deneme"

        def params(self):
            return list(params)
    return _T()


def _params(op):
    return {prm.name: prm for prm in op.params()}


class ParamFieldsTest(unittest.TestCase):
    def test_new_fields_are_last_and_optional(self):
        names = [f.name for f in dataclasses.fields(Param)]
        # v1.30: "advanced" (katlanmış Gelişmiş bölümü) en sona eklendi
        self.assertEqual(names[-3:], ["role", "active_if", "advanced"])
        # mevcut konumsal çağrılar aynı alanlara düşer
        prm = Param("k", "Etiket", "choice", "a", ["a", "b"], "yardım", 0, 9, "örnek")
        self.assertEqual((prm.ptype, prm.default, prm.choices, prm.help, prm.minimum,
                          prm.maximum, prm.placeholder), ("choice", "a", ["a", "b"], "yardım", 0, 9, "örnek"))
        self.assertEqual(prm.role, "")
        self.assertIsNone(prm.active_if)
        self.assertFalse(prm.advanced)


class IsActiveTest(unittest.TestCase):
    def test_without_predicate_always_active(self):
        self.assertTrue(is_active(Param("x", "x"), {}))
        self.assertTrue(is_active(Param("x", "x"), None))

    def test_predicate_decides(self):
        prm = Param("x", "x", active_if=lambda v: v.get("mode") == "A")
        self.assertTrue(is_active(prm, {"mode": "A"}))
        self.assertFalse(is_active(prm, {"mode": "B"}))
        self.assertFalse(is_active(prm, {}))

    def test_failing_predicate_counts_as_active(self):
        prm = Param("x", "x", active_if=lambda v: v["yok"].startswith("T"))
        self.assertTrue(is_active(prm, {}))
        self.assertTrue(is_active(prm, None))
        prm = Param("x", "x", active_if=lambda v: 1 / 0)
        self.assertTrue(is_active(prm, {"mode": "A"}))

    def test_result_is_bool(self):
        prm = Param("x", "x", active_if=lambda v: v.get("n"))
        self.assertIs(is_active(prm, {"n": 5}), True)
        self.assertIs(is_active(prm, {"n": 0}), False)


class KeyParamTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = build_registry()

    def test_matches_param_panel_rule_for_every_tool_except_four_square(self):
        from gui.param_panel import ParamPanel
        checked = 0
        for op in self.reg.all():
            if op.name == "Four-square":
                continue
            with self.subTest(op=op.name):
                self.assertEqual(key_param(op), ParamPanel.key_field(op))
            checked += 1
        self.assertGreater(checked, 90)
        # anahtar alanı olan araçların sayısı ölçüldüğü gibi (planın "24 araç"ı + Four-square)
        with_key = [op.name for op in self.reg.all() if key_param(op)]
        self.assertGreaterEqual(len(with_key), 24)

    def test_four_square_key_goes_to_key1(self):
        op = self.reg.get("Four-square")
        self.assertEqual(key_param(op), "key1")
        prm = _params(op)
        self.assertEqual(prm["key1"].role, "key")
        self.assertEqual(prm["key2"].role, "")
        # parametre adları ve varsayılanlar değişmedi
        self.assertEqual([p.name for p in op.params()], ["direction", "key1", "key2"])
        self.assertEqual((prm["key1"].default, prm["key2"].default), ("EXAMPLE", "KEYWORD"))

    def test_role_wins_over_names(self):
        op = _op(Param("key", "Anahtar"), Param("secret", "Gizli", role="key"))
        self.assertEqual(key_param(op), "secret")

    def test_first_role_param_wins(self):
        op = _op(Param("a", "A", role="key"), Param("b", "B", role="key"))
        self.assertEqual(key_param(op), "a")

    def test_role_on_multi_line_field_is_skipped(self):
        op = _op(Param("pem", "PEM", "multiline", role="key"), Param("password", "Parola"))
        self.assertEqual(key_param(op), "password")

    def test_name_order(self):
        self.assertEqual(KEY_NAMES, ("key", "password", "pass", "passphrase"))
        op = _op(Param("passphrase", "P"), Param("pass", "P"), Param("password", "P"))
        self.assertEqual(key_param(op), "password")
        self.assertEqual(key_param(_op(Param("passphrase", "P"))), "passphrase")

    def test_password_type_counts_as_single_line(self):
        self.assertEqual(key_param(_op(Param("password", "P", "password"))), "password")

    def test_first_named_field_decides_even_if_not_single_line(self):
        # bugünkü ParamPanel.key_field kuralı: ilk bulunan ad tek satırlık değilse None
        for ptype in ("bool", "int", "float", "choice", "multiline"):
            with self.subTest(ptype=ptype):
                op = _op(Param("key", "K", ptype, choices=["a"]), Param("password", "P"))
                self.assertIsNone(key_param(op))

    def test_no_key(self):
        self.assertIsNone(key_param(_op(Param("text", "Metin"))))
        self.assertIsNone(key_param(_op()))


class SharedParamConditionTest(unittest.TestCase):
    """Koşul yalnız TEK aileye ait Param nesnelerine verilir (paylaşılan nesne başka aracı etkilemesin)."""

    @staticmethod
    def _family(op):
        return "_BlockCipher" if isinstance(op, _BlockCipher) else type(op).__name__

    def test_conditional_params_belong_to_one_family(self):
        owners = {}
        objs = {}
        for op in build_registry().all():
            for prm in op.params():
                owners.setdefault(id(prm), set()).add(self._family(op))
                objs[id(prm)] = prm
        for pid, fams in owners.items():
            prm = objs[pid]
            if prm.active_if is not None:
                with self.subTest(param=prm.name, families=sorted(fams)):
                    self.assertEqual(len(fams), 1)

    def test_shared_strict_param_has_no_condition(self):
        self.assertIsNone(modern.STRICT.active_if)
        self.assertIsNone(_params(OpenSSLAESOp())["strict_pad"].active_if)
        self.assertIsNotNone(_params(AESOp())["strict_pad"].active_if)


class ConditionDeclarationsTest(unittest.TestCase):
    """Aşama 5 'İlk bildirimler': hangi alan hangi değerde etkin."""

    def active(self, op, values):
        vals = {prm.name: prm.default for prm in op.params()}
        vals.update(values)
        return {prm.name for prm in op.params() if is_active(prm, vals)}

    def test_binary_to_text(self):
        op = BinaryToTextOp()
        manual_only = {"zero", "one", "order", "reverse_all", "matrix", "cols", "encoding", "pad"}
        self.assertEqual(self.active(op, {"mode": "Otomatik tespit"}), {"mode", "bits"})
        self.assertEqual(self.active(op, {"mode": "Manuel"}), {"mode", "bits"} | manual_only)

    def test_block_ciphers(self):
        for cls in BLOCK_OPS:
            op = cls()
            for mode in op._modes:
                with self.subTest(op=op.name, mode=mode):
                    act = self.active(op, {"mode": mode})
                    self.assertEqual({"iv", "iv_fmt"} <= act, mode != "ECB")
                    self.assertEqual("iv" in act, "iv_fmt" in act)
                    self.assertEqual({"padding", "strict_pad"} <= act, mode in ("ECB", "CBC"))
                    self.assertEqual("padding" in act, "strict_pad" in act)
                    self.assertTrue({"direction", "key", "key_fmt", "mode", "in_fmt", "out_fmt"} <= act)

    def test_gcm_uses_nonce_but_no_padding(self):
        act = self.active(AESOp(), {"mode": "GCM"})
        self.assertIn("iv", act)
        self.assertNotIn("padding", act)

    def test_deinterleave(self):
        op = DeinterleaveOp()
        one = self.active(op, {"mode": "Tek akış (offset'ten N'er)"})
        allv = self.active(op, {"mode": "Tüm akışları ayır"})
        self.assertIn("offset", one)
        self.assertNotIn("sep", one)
        self.assertIn("sep", allv)
        self.assertNotIn("offset", allv)
        self.assertTrue({"stride", "mode", "ignore_ws"} <= one & allv)

    def test_straddling_board_hides_key_and_blank_columns(self):
        from core.ops.classical import StraddlingCheckerboardOp
        prms = {p.name: p for p in StraddlingCheckerboardOp().params()}
        empty = {p.name: p.default for p in prms.values()}
        filled = dict(empty, board="ET.AON.RIS\nBCDFGHJKLM\nPQUVWXYZ./")
        for name in ("key", "blank1", "blank2"):
            self.assertTrue(is_active(prms[name], empty), name)
            self.assertFalse(is_active(prms[name], filled), name)
        self.assertTrue(is_active(prms["board"], empty))
        self.assertTrue(is_active(prms["board"], filled))

    def test_other_tools_have_no_conditions_without_declaration(self):
        declared = {"İkili dizi → metin (çok yönlü)", "Süzme / ayrıştırma (her N'inci)",
                    "Straddling checkerboard",
                    # v1.40 Bitcoin araçları: gizli alanların değeri run()'a yine gider
                    "WIF özel anahtar", "BIP39 tohum / mnemonic", "BIP32 HD türetme"}
        declared |= {cls().name for cls in BLOCK_OPS}
        for op in build_registry().all():
            if op.name in declared:
                continue
            with self.subTest(op=op.name):
                self.assertTrue(all(prm.active_if is None for prm in op.params()))

    def test_names_and_defaults_unchanged(self):
        op = BinaryToTextOp()
        self.assertEqual([p.name for p in op.params()],
                         ["mode", "zero", "one", "bits", "order", "reverse_all", "matrix", "cols",
                          "encoding", "pad"])
        self.assertEqual([p.name for p in AESOp().params()],
                         ["direction", "key", "key_fmt", "mode", "iv", "iv_fmt", "iv_prefix", "padding",
                          "strict_pad", "in_fmt", "out_fmt"])
        self.assertIs(_params(AESOp())["strict_pad"].default, True)

    def test_run_still_reads_hidden_fields(self):
        # active_if yalnız arayüz ipucu: gizli alanın değeri run()'a yine gider
        op = DeinterleaveOp()
        p = {"stride": 2, "mode": "Tek akış (offset'ten N'er)", "offset": 1, "sep": "|",
             "ignore_ws": False}
        self.assertEqual(op.run("abcdef", p), "bdf")
        p["mode"] = "Tüm akışları ayır"
        self.assertEqual(op.run("abcdef", p), "ace|bdf")


if __name__ == "__main__":
    unittest.main()
