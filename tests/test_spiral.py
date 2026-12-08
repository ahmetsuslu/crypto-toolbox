"""Spiral kodlama: saat yönü (⟳) / saat tersi (⟲), gidiş-dönüş."""
from tests import _env  # noqa: F401

import unittest

from core.ops.transform import SpiralOp, _spiral_coords

CW = "Saat yönü (⟳)"
CCW = "Saat tersi (⟲)"
TEXT = "ABCDEFGHIJKLMNOP"   # 4×4


class SpiralTest(unittest.TestCase):
    def setUp(self):
        self.op = SpiralOp()

    def run_op(self, text, direction, spin, cols=0, pad=""):
        return self.op.run(text, {"direction": direction, "spin": spin, "cols": cols, "pad": pad})

    def test_known_vectors(self):
        self.assertEqual(self.run_op(TEXT, "Encode", CW), "ABCDHLPONMIEFGKJ")
        self.assertEqual(self.run_op(TEXT, "Encode", CCW), "AEIMNOPLHDCBFJKG")

    def test_default_spin_is_clockwise(self):
        legacy = self.op.run(TEXT, {"direction": "Encode", "cols": 0, "pad": ""})
        self.assertEqual(legacy, "ABCDHLPONMIEFGKJ", "'spin' verilmeyen eski kayıtlar saat yönü çalışmalı")

    def test_roundtrip_both_directions(self):
        for spin in (CW, CCW):
            for text in (TEXT, "HELLOWORLD", "A", "ABCDEFG"):
                with self.subTest(spin=spin, text=text):
                    enc = self.run_op(text, "Encode", spin)
                    self.assertEqual(self.run_op(enc, "Decode", spin), text)

    def test_roundtrip_with_incomplete_last_row(self):
        for spin in (CW, CCW):
            for cols in (3, 4, 5, 7):
                with self.subTest(spin=spin, cols=cols):
                    enc = self.run_op("HELLOWORLD", "Encode", spin, cols=cols)
                    self.assertEqual(sorted(enc), sorted("HELLOWORLD"))
                    self.assertEqual(self.run_op(enc, "Decode", spin, cols=cols), "HELLOWORLD")
        self.assertEqual(self.run_op("ABCDEFG", "Encode", CW, cols=3), "ABCFGDE")
        self.assertEqual(self.run_op("ABCDEFG", "Encode", CW, cols=3, pad="_"), "ABCF__GDE")

    def test_coords_cover_grid_once(self):
        for cw in (True, False):
            coords = _spiral_coords(3, 5, cw)
            self.assertEqual(len(coords), 15)
            self.assertEqual(len(set(coords)), 15)
            self.assertEqual(coords[0], (0, 0))


if __name__ == "__main__":
    unittest.main()
