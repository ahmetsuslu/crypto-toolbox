"""ParamPanel: dinamik parametre formu, genel anahtar hedefi, değer yükleme."""
from tests import _env

import unittest

from core.ops.classical import VigenereOp
from core.ops.modern import OpenSSLAESOp
from core.ops.transform import SpiralOp


class ParamPanelTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        from gui.param_panel import ParamPanel
        self.ParamPanel = ParamPanel

    def test_global_key_targets_key_field(self):
        pp = self.ParamPanel()
        pp.build(VigenereOp())
        self.assertTrue(pp.has_key())
        pp.set_key("ABC")
        self.assertEqual(pp.values()["key"], "ABC")

    def test_global_key_targets_password_field(self):
        pp = self.ParamPanel()
        pp.build(OpenSSLAESOp())
        self.assertTrue(pp.has_key(), "OpenSSL AES'in parola alanı genel anahtar hedefi olmalı")
        pp.set_key("gizliCevap")
        self.assertEqual(pp.values()["password"], "gizliCevap")

    def test_key_field_matches_set_key_target_without_building(self):
        from core.ops import build_registry
        self.assertEqual(self.ParamPanel.key_field(VigenereOp()), "key")
        self.assertEqual(self.ParamPanel.key_field(OpenSSLAESOp()), "password")
        self.assertIsNone(self.ParamPanel.key_field(SpiralOp()))
        # Her araçta: key_field'in gösterdiği alan, set_key'in gerçekten yazdığı alandır
        for op in build_registry().all():
            pp = self.ParamPanel()
            pp.build(op)
            before = pp.values()
            pp.set_key("†GENEL†")
            changed = [k for k, v in pp.values().items() if v != before[k]]
            name = self.ParamPanel.key_field(op)
            self.assertEqual(changed, [name] if name else [], op.name)
            # Anahtar alanı yalnız ada göre değil 'role == "key"' ile de belirlenir (UX planı Aşama 3)
            self.assertEqual(pp.has_key(), name is not None, op.name)

    def test_set_values_roundtrip(self):
        pp = self.ParamPanel()
        pp.build(VigenereOp())
        vals = pp.values()
        vals["key"] = "LEMON"
        pp.set_values(vals)
        self.assertEqual(pp.values()["key"], "LEMON")

    def test_rebuild_does_not_accumulate_rows(self):
        pp = self.ParamPanel()
        ops = [VigenereOp(), OpenSSLAESOp(), SpiralOp()]
        counts = []
        for _ in range(6):
            for op in ops:
                pp.build(op)
                _env.pump(5)
                counts.append(pp._form.rowCount())
        self.assertLessEqual(max(counts), 12, f"form satırları birikiyor: {counts}")

    # ------------------------------------------------ guidiger-12: ⓘ ipucu
    def test_help_tooltip_is_on_label_too(self):
        from core.ops import build_registry
        seen = 0
        for op in build_registry().all():
            pp = self.ParamPanel()
            pp.build(op)
            for name, (prm, w) in pp._widgets.items():
                lbl = pp._form.labelForField(w)
                self.assertIsNotNone(lbl, f"{op.name}.{name}")
                if prm.help:
                    seen += 1
                    self.assertIn("ⓘ", lbl.text())
                    self.assertEqual(lbl.toolTip(), prm.help, f"{op.name}.{name}")
                    self.assertEqual(w.toolTip(), prm.help)
                else:
                    self.assertNotIn("ⓘ", lbl.text())
                    self.assertEqual(lbl.toolTip(), "")
        self.assertGreater(seen, 0)

    def test_reset_shows_placeholder_and_no_values(self):
        pp = self.ParamPanel()
        pp.build(VigenereOp())
        pp.reset()
        _env.pump(5)
        self.assertEqual(pp.values(), {})
        self.assertFalse(pp.has_key())
        self.assertEqual(pp._form.rowCount(), 1)
        pp.build(SpiralOp())
        self.assertIn("cols", pp.values())

    # ------------------------------------- guidiger-11: set_values sağlamlığı
    def _spiral(self):
        pp = self.ParamPanel()
        pp.build(SpiralOp())
        fired = []
        pp.changed.connect(lambda: fired.append(1))
        return pp, fired

    def test_set_values_survives_wrong_types(self):
        pp, fired = self._spiral()
        pp.set_values({"direction": "Encode", "spin": "Saat tersi (⟲)", "cols": "abc", "pad": "X"})
        v = pp.values()
        self.assertEqual(v["direction"], "Encode")
        self.assertEqual(v["cols"], 0, "dönüştürülemeyen sayı varsayılanda kalır")
        self.assertEqual(v["pad"], "X", "hatalı alandan SONRAKİ alanlar da yüklenmeli")
        self.assertEqual(fired, [], "set_values sinyal yaymamalı")
        for name, (_prm, w) in pp._widgets.items():
            self.assertFalse(w.signalsBlocked(), f"{name} sinyalleri bloke kaldı")
        pp._widgets["cols"][1].setValue(7)
        self.assertEqual(len(fired), 1, "yüklemeden sonra düzenleme 'changed' yaymalı")

    def test_set_values_coerces_and_clamps_numbers(self):
        pp, _ = self._spiral()
        for given, shown in (("5", 5), (5.0, 5), (5000, 1000), (-3, 0),
                             (99999999999, 1000), (None, 0), ([1], 0)):
            pp.build(SpiralOp())
            pp.set_values({"cols": given})
            self.assertEqual(pp.values()["cols"], shown, repr(given))
            self.assertFalse(pp._widgets["cols"][1].signalsBlocked())

    def test_set_values_none_text_is_empty(self):
        pp, _ = self._spiral()
        pp.set_values({"pad": "Q"})
        pp.set_values({"pad": None})
        self.assertEqual(pp.values()["pad"], "")

    def test_set_values_unknown_choice_is_shown_not_silently_replaced(self):
        # Listede olmayan (eski sürümden kalan) seçenek: panel, çalışan değeri göstermeli
        pp, fired = self._spiral()
        pp.set_values({"direction": "Encode", "spin": "Saat tersi"})
        self.assertEqual(pp.values()["spin"], "Saat tersi")
        self.assertEqual(pp.values()["direction"], "Encode")
        self.assertEqual(fired, [])
        combo = pp._widgets["spin"][1]
        self.assertEqual(combo.count(), 3)
        pp.set_values({"spin": "Saat tersi"})           # yinelenince çoğalmaz
        self.assertEqual(combo.count(), 3)
        pp.build(SpiralOp())                            # yeniden kurunca liste temizdir
        self.assertEqual(pp._widgets["spin"][1].count(), 2)
        pp.set_values({"spin": 5, "direction": None})   # metin olmayan değer yok sayılır
        self.assertEqual(pp._widgets["spin"][1].count(), 2)
        self.assertEqual(pp.values()["direction"], "Decode")

    def test_has_key_only_for_single_line_field(self):
        from core.operation import Operation, Param

        class MultiKey(Operation):
            name = "Sahte çok satırlı anahtar"

            def params(self):
                return [Param("key", "Anahtar", "multiline", "")]

        pp = self.ParamPanel()
        pp.build(MultiKey())
        self.assertIsNone(self.ParamPanel.key_field(MultiKey()))
        self.assertFalse(pp.has_key(), "set_key'in yazamayacağı alan için has_key True dönmemeli")
        pp.set_key("X")
        self.assertEqual(pp.values()["key"], "")


if __name__ == "__main__":
    unittest.main()
