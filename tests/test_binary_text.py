"""'İkili dizi → metin (çok yönlü)' aracı: manuel + otomatik mod, matris/spiral okuma."""
from tests import _env  # noqa: F401

import unittest

from core.ops import transform
from core.ops.transform import BinaryToTextOp, _grid_bits, _factor_shapes

# gsmg.io/theseedisplanted — 14×14 bit matrisi (saat tersi spiral, 8-bit MSB)
MATRIX = """00110100101100
11110011101011
11011101001001
01101000011101
01100011000110
10011000100011
10011100010000
11100000001000
00011101111101
11111100110001
11010000011011
11110010101100
01011101000110
01101101101011"""
SEED = "gsmg.io/theseedisplanted"


def enc_ab(text, zero="a", one="b", bpg=8, reverse_all=False):
    bits = "".join(format(ord(c), "0%db" % bpg)[-bpg:] for c in text)
    if reverse_all:
        bits = bits[::-1]
    return "".join(one if x == "1" else zero for x in bits)


def enc_bits(text):
    return "".join(format(ord(c), "08b") for c in text)


def col_major_flat(bits, r, c):
    """Sütun-majör okununca `bits`i veren r×c matrisin düz (satır-majör) yazımı."""
    return "".join(bits[ci * r + ri] for ri in range(r) for ci in range(c))


def top_candidate(auto_output):
    """Otomatik mod çıktısındaki ilk adayın metni ('[skor] ayar' satırının altındaki satır)."""
    lines = auto_output.splitlines()
    for i, ln in enumerate(lines):
        if ln.startswith("["):
            return lines[i + 1].strip()
    return ""


class BinaryToTextTest(unittest.TestCase):
    def setUp(self):
        self.op = BinaryToTextOp()

    def manual(self, s, **kw):
        p = {"mode": "Manuel", "zero": kw.get("zero", ""), "one": kw.get("one", ""),
             "bits": kw.get("bits", 8), "order": kw.get("order", "MSB (normal)"),
             "reverse_all": kw.get("reverse_all", False),
             "matrix": kw.get("matrix", "Satır-majör (düz)"),
             "encoding": kw.get("encoding", "ascii"), "pad": kw.get("pad", "At (drop)")}
        if "cols" in kw:
            p["cols"] = kw["cols"]
        return self.op.run(s, p)

    def auto(self, s, bits=8):
        return self.op.run(s, {"mode": "Otomatik tespit", "zero": "", "one": "", "bits": bits,
                               "order": "MSB (normal)", "reverse_all": False,
                               "matrix": "Satır-majör (düz)", "encoding": "ascii",
                               "pad": "At (drop)"})

    # ------------------------------------------------------- manuel mod
    def test_matrixsumlist_and_enter(self):
        self.assertEqual(self.manual(enc_ab("matrixsumlist"), zero="a", one="b"), "matrixsumlist")
        self.assertEqual(self.manual(enc_ab("enter"), zero="a", one="b"), "enter")

    def test_reverse_all_bits(self):
        s = enc_ab("yellowsubmarine", reverse_all=True)
        self.assertEqual(self.manual(s, zero="a", one="b", reverse_all=True), "yellowsubmarine")

    def test_lsb_roundtrip(self):
        bits_lsb = "".join(format(ord(c), "08b")[::-1] for c in "Hi")
        s = "".join("b" if x == "1" else "a" for x in bits_lsb)
        self.assertEqual(self.manual(s, zero="a", one="b", order="LSB (grup ters)"), "Hi")

    def test_pad_right_zero(self):
        out = self.manual(enc_ab("A") + "aba", zero="a", one="b", pad="Sağa 0 ekle")
        self.assertEqual(out[0], "A")
        self.assertEqual(len(out), 2)

    def test_matrix_spiral_ccw_manual(self):
        for enc in ("utf-8", "ascii"):
            out = self.manual(MATRIX, zero="0", one="1", matrix="Spiral ⟲ (saat tersi)", encoding=enc)
            self.assertEqual(out, SEED)

    # ------------------------------------------------------- yardımcılar
    def test_grid_bits_layouts(self):
        m = "011\n001"
        self.assertEqual(_grid_bits(m, "0", "1", "row"), "011001")
        self.assertEqual(_grid_bits(m, "0", "1", "col"), "001011")
        self.assertEqual(_grid_bits("0 1 1\n0 0", "0", "1", "col"), "00101", "ragged matris güvenli")

    def test_factor_shapes_include_non_square(self):
        shapes = _factor_shapes(196)
        for s in ((14, 14), (2, 98), (98, 2), (7, 28)):
            self.assertIn(s, shapes)

    # ----------------------------------------------------- otomatik mod
    def test_auto_puts_right_answer_first(self):
        cases = (("matrixsumlist", enc_ab("matrixsumlist")),
                 ("enter", enc_ab("enter")),
                 ("yellowsubmarine", enc_ab("yellowsubmarine", reverse_all=True)))
        for expect, s in cases:
            with self.subTest(expect=expect):
                self.assertIn(expect, top_candidate(self.auto(s)))

    def test_auto_finds_spiral_in_given_matrix(self):
        self.assertIn(SEED, top_candidate(self.auto(MATRIX)))

    def test_auto_finds_matrix_in_flat_sequence(self):
        flat = MATRIX.replace("\n", "")
        self.assertEqual(len(flat), 196)
        self.assertIn(SEED, top_candidate(self.auto(flat)))

    def test_auto_prime_length_is_safe(self):
        out = self.auto("0100000000000")          # 13 bit: çarpanı yok
        self.assertFalse(out.startswith("[HATA]"))

    def test_auto_rejects_non_binary(self):
        with self.assertRaises(ValueError):       # hata, sonuç metni gibi dönmemeli
            self.auto("abc010")

    def test_auto_bits_parameter_is_effective(self):
        flat = MATRIX.replace("\n", "")
        h8 = self.auto(flat, bits=8).splitlines()[0]
        h6 = self.auto(flat, bits=6).splitlines()[0]
        self.assertNotEqual(h8, h6, "grup bit sayısı otomatik modda da denenenlere katılmalı")
        self.assertIn("6", h6)
        self.assertIn(SEED, top_candidate(self.auto(flat, bits=6)))

    # ------------------------------------- grup değeri chr() aralığı dışında
    def test_auto_survives_wide_user_bits(self):
        s = enc_bits("Hello World, this is a test")
        for bits in (21, 24, 32):
            with self.subTest(bits=bits):
                self.assertIn("Hello World, this is a test", top_candidate(self.auto(s, bits=bits)))

    def test_manual_out_of_range_groups_do_not_crash(self):
        self.assertEqual(self.manual("1" * 20 + "0" + "1" * 21, bits=21), "\ufffd\ufffd")
        self.assertEqual(self.manual("0" + "1" * 20, bits=21), "\U000fffff")
        self.assertEqual(self.manual("1" * 32, zero="0", one="1", bits=32), "\ufffd")
        self.assertEqual(self.manual("1101100000000000", bits=16), "\ufffd")   # yalnız surrogate
        self.assertEqual(self.manual("0000000101000001", bits=16), "Ł")

    # ----------------------------------------- manuel modda sütun sayısı
    def test_manual_cols_on_flat_input(self):
        flat = col_major_flat(enc_bits("Hey"), 4, 6)
        row = self.manual(flat)
        self.assertNotEqual(row, "Hey")
        self.assertEqual(self.manual(flat, matrix="Sütun-majör (transpoze)", cols=6), "Hey")
        self.assertEqual(self.manual(flat, matrix="Satır-majör (düz)", cols=6), row)
        self.assertNotEqual(self.manual(flat, matrix="Spiral ⟳ (saat yönü)", cols=6), row)
        # satır sonlarıyla verilen matrisle aynı sonuç
        grid = "\n".join(flat[i:i + 6] for i in range(0, 24, 6))
        for mx in ("Sütun-majör (transpoze)", "Spiral ⟳ (saat yönü)", "Spiral ⟲ (saat tersi)"):
            with self.subTest(matrix=mx):
                self.assertEqual(self.manual(flat, matrix=mx, cols=6), self.manual(grid, matrix=mx))

    def test_manual_cols_reproduces_auto_suggestion(self):
        flat = MATRIX.replace("\n", "")
        out = self.manual(flat, zero="0", one="1", matrix="Spiral ⟲ (saat tersi)", cols=14)
        self.assertEqual(out, SEED)
        # satır sonları olsa da sütun sayısı önceliklidir
        out = self.manual(MATRIX.replace("\n", "", 3), zero="0", one="1",
                          matrix="Spiral ⟲ (saat tersi)", cols=14)
        self.assertEqual(out, SEED)

    def test_cols_parameter_is_backward_compatible(self):
        prm = {p.name: p for p in self.op.params()}
        self.assertIn("cols", prm)
        self.assertEqual(prm["cols"].default, 0)
        p = {"mode": "Manuel", "zero": "0", "one": "1", "bits": 8, "order": "MSB (normal)",
             "reverse_all": False, "matrix": "Spiral ⟲ (saat tersi)", "encoding": "ascii",
             "pad": "At (drop)"}                                   # eski kayıt: 'cols' yok
        self.assertEqual(self.op.run(MATRIX, p), SEED)

    def test_manual_cols_must_divide_length(self):
        with self.assertRaises(ValueError):
            self.manual(enc_bits("Hey"), matrix="Sütun-majör (transpoze)", cols=5)

    def test_manual_spiral_rejects_ragged_matrix(self):
        ragged = "010010\n0001100\n101011\n110001"
        for mx in ("Spiral ⟳ (saat yönü)", "Spiral ⟲ (saat tersi)"):
            with self.subTest(matrix=mx):
                with self.assertRaises(ValueError):
                    self.manual(ragged, matrix=mx)
        self.assertEqual(len(self.manual(ragged)), 3)                # satır-majör çalışır
        self.assertEqual(len(self.manual(ragged, matrix="Sütun-majör (transpoze)")), 3)
        self.assertFalse(self.auto(ragged).startswith("[HATA]"))   # otomatik mod etkilenmez

    # ------------------------------------------------ sembol doğrulaması
    def test_manual_single_symbol_given(self):
        s = enc_bits("Hello World, this is a test")
        inv = self.manual(s, zero="1", one="0")
        self.assertEqual(len(inv), 27)
        self.assertEqual(self.manual(s, zero="", one="0"), inv)
        self.assertEqual(self.manual(s, zero="1", one=""), inv)
        self.assertEqual(self.manual(s, zero="", one="1"), "Hello World, this is a test")
        self.assertEqual(self.manual(s, zero="0", one=""), "Hello World, this is a test")
        self.assertEqual(self.manual(s), "Hello World, this is a test")

    def test_manual_rejects_bad_symbols(self):
        s = enc_bits("Hello")
        for zero, one in (("0", "0"), ("x", ""), ("", "x"), ("x", "y")):
            with self.subTest(zero=zero, one=one):
                with self.assertRaises(ValueError):
                    self.manual(s, zero=zero, one=one)
        with self.assertRaises(ValueError):
            self.manual("012012")                                    # 3 sembol, eşleme yok

    # ------------------------------------ otomatik mod: çıktı ve önbellek
    def test_auto_never_truncates_candidate_text(self):
        text = "the quick brown fox jumps over the lazy dog and keeps running " * 3
        out = self.auto(enc_bits(text.strip()))
        self.assertEqual(top_candidate(out), text.strip())
        self.assertNotIn("…", out)

    def test_auto_states_how_many_candidates_are_listed(self):
        out = self.auto(MATRIX.replace("\n", ""))
        shown = sum(1 for ln in out.splitlines() if ln.startswith("["))
        self.assertEqual(shown, 10)
        self.assertRegex(out.splitlines()[1], r"\b10 / \d+ aday")
        self.assertIn("Sütun sayısı", out.splitlines()[1])

    def test_auto_result_is_cached_for_ignored_parameters(self):
        flat = MATRIX.replace("\n", "")
        first = self.auto(flat)
        calls = []
        orig = transform._bits_to_text
        transform._bits_to_text = lambda *a, **k: calls.append(1) or orig(*a, **k)
        try:
            p = {"mode": "Otomatik tespit", "zero": "", "one": "", "bits": 8,
                 "order": "LSB (grup ters)", "reverse_all": True, "matrix": "Spiral ⟳ (saat yönü)",
                 "encoding": "utf-8", "pad": "Sola 0 ekle"}
            self.assertEqual(self.op.run(flat, p), first)
            self.assertEqual(calls, [], "aynı girdi + aynı bit sayısı yeniden hesaplanmamalı")
            self.assertNotEqual(self.auto(flat, bits=6), first)
            self.assertTrue(calls)
            self.assertEqual(self.auto(flat), first)
        finally:
            transform._bits_to_text = orig

    def test_auto_reports_skipped_matrix_search(self):
        head = self.auto("01" * 10004).splitlines()[0]             # 20008 bit > 20000
        self.assertIn("atlandı", head)
        self.assertNotIn("0 olası matris", head)

    # --------------------------------------- matris boyutu sınırı (40)
    def test_factor_shapes_keep_the_squarest(self):
        for n, want in ((2520, (45, 56)), (5040, (70, 72)), (7560, (84, 90)),
                        (10080, (96, 105)), (3600, (60, 60)), (14400, (120, 120))):
            with self.subTest(n=n):
                shapes = _factor_shapes(n)
                self.assertEqual(len(shapes), 40)
                self.assertIn(want, shapes)
                self.assertIn(want[::-1], shapes)
                self.assertTrue(all(r * c == n for r, c in shapes))

    def test_factor_shapes_untruncated_order_unchanged(self):
        self.assertEqual(_factor_shapes(196), [(2, 98), (98, 2), (4, 49), (49, 4), (7, 28),
                                               (28, 7), (14, 14)])
        self.assertEqual(_factor_shapes(13), [])
        self.assertEqual(len(_factor_shapes(5040, max_shapes=10 ** 9)), 58)

    def test_auto_finds_near_square_matrix_in_long_flat_sequence(self):
        text = ("it was the best of times it was the worst of times it was the age of wisdom "
                "it was the age of foolishness it was the epoch of belief ") * 5
        text = text[:630]
        bits = enc_bits(text)
        self.assertEqual(len(bits), 5040)
        out = self.auto(col_major_flat(bits, 70, 72))
        self.assertEqual(top_candidate(out), text.strip())
        self.assertIn("58 boyuttan 40", out.splitlines()[0])


class BinaryCandidatesTest(unittest.TestCase):
    """UX planı Aşama 8b 'İkili dizi adayları': candidates() → (skor, etiket, tam_metin, apply_dict)."""

    APPLY_KEYS = {"mode", "zero", "one", "bits", "order", "reverse_all", "matrix", "cols",
                  "encoding", "pad"}

    def setUp(self):
        self.op = BinaryToTextOp()
        self.defaults = {prm.name: prm.default for prm in self.op.params()}

    def cands(self, data, **kw):
        return self.op.candidates(data, {**self.defaults, **kw})

    def assert_all_reproducible(self, data):
        cands = self.cands(data)
        self.assertTrue(cands)
        for sc, label, text, apply in cands:
            self.assertEqual(set(apply), self.APPLY_KEYS)
            self.assertEqual(apply["mode"], "Manuel")
            self.assertEqual(self.op.run(data, {**self.defaults, **apply}), text,
                             f"aday Manuel modda aynı metni vermeli: {label}")
        return cands

    def test_poster_matrix_every_candidate_reproduces(self):
        cands = self.assert_all_reproducible(MATRIX)
        sc, label, text, apply = cands[0]
        self.assertEqual(text, SEED)
        self.assertEqual((apply["matrix"], apply["cols"], apply["bits"], apply["order"]),
                         ("Spiral ⟲ (saat tersi)", 0, 8, "MSB (normal)"))
        self.assertIn("(verilen)", label)

    def test_flat_196_bits_every_candidate_reproduces(self):
        flat = MATRIX.replace("\n", "")
        cands = self.assert_all_reproducible(flat)
        sc, label, text, apply = cands[0]
        self.assertEqual(text, SEED)
        self.assertEqual((apply["matrix"], apply["cols"]), ("Spiral ⟲ (saat tersi)", 14))
        self.assertIn("14×14", label)
        # düz dizinin r×c adaylarında Sütun sayısı = c
        for _sc, label, _text, apply in cands:
            if "×" in label:
                c = int(label.rsplit("×", 1)[1].split()[0])
                self.assertEqual(apply["cols"], c)
            else:
                self.assertEqual(apply["cols"], 0)

    def test_other_symbols_and_bit_widths_reproduce(self):
        self.assert_all_reproducible(enc_ab("attack at dawn"))
        self.assert_all_reproducible(enc_ab("LEMON yellowsubmarine", bpg=7))
        self.assert_all_reproducible(enc_ab("attack at dawn", zero="x", one="y", reverse_all=True))
        self.assert_all_reproducible("0101\n011\n01100110")          # düzensiz satırlar: spiral yok

    def test_sorted_by_score_and_untruncated(self):
        long_text = "attack at dawn " * 20
        cands = self.cands(enc_ab(long_text))
        scores = [c[0] for c in cands]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual(cands[0][2], long_text)
        self.assertFalse(any(c[2].endswith("…") for c in cands))

    def test_auto_text_is_built_from_the_candidate_list(self):
        flat = MATRIX.replace("\n", "")
        out = self.op.run(flat, {**self.defaults, "mode": "Otomatik tespit"})
        cands = self.cands(flat)
        lines = out.splitlines()
        self.assertIn(f"en olası 10 / {len(cands)} aday", lines[1])
        shown = [ln for ln in lines if ln.startswith("[")]
        self.assertEqual(shown, [f"[{sc:.2f}] {label}" for sc, label, _t, _a in cands[:10]])
        self.assertEqual(top_candidate(out), cands[0][2])

    def test_user_bits_adds_candidates_and_is_reproducible(self):
        plain = "1234, 5678? 90."                  # 6 bitlik gruba sığan (< 64) karakterler
        data = enc_ab(plain, bpg=6)
        cands = self.cands(data, bits=6)
        self.assertIn(plain, [c[2] for c in cands])
        self.assertNotIn(plain, [c[2] for c in self.cands(data)])   # 6 bit varsayılanda denenmez
        cands = [c for c in cands if c[2] == plain]
        self.assertEqual(cands[0][3]["bits"], 6)
        for _sc, label, text, apply in cands:
            self.assertEqual(self.op.run(data, {**self.defaults, **apply}), text, label)

    def test_candidates_ignore_mode_and_manual_fields(self):
        flat = MATRIX.replace("\n", "")
        a = self.cands(flat)
        b = self.cands(flat, mode="Manuel", order="LSB (grup ters)", reverse_all=True,
                       matrix="Spiral ⟳ (saat yönü)", encoding="utf-8", pad="Sola 0 ekle", cols=7)
        self.assertEqual(a, b)

    def test_empty_and_non_binary_input(self):
        self.assertEqual(self.cands(""), [])
        self.assertEqual(self.cands(" \n "), [])
        with self.assertRaises(ValueError):
            self.cands("abc")

    def test_returned_list_is_a_copy(self):
        flat = MATRIX.replace("\n", "")
        first = self.cands(flat)
        first.clear()
        self.assertTrue(self.cands(flat))

    def test_apply_dicts_are_not_shared_between_calls(self):
        flat = MATRIX.replace("\n", "")
        first = self.cands(flat)
        expected = dict(first[0][3])
        first[0][3]["zero"] = "X"                 # arayüz sözlüğü yerinde değiştirse bile…
        first[0][3]["bits"] = 5
        again = self.cands(flat)
        self.assertEqual(again[0][3], expected)   # …önbellek ve sonraki çağrılar etkilenmez
        self.assertIsNot(again[0][3], first[0][3])
        out = self.op.run(flat, {**self.defaults, "mode": "Otomatik tespit"})
        self.assertEqual(top_candidate(out), SEED)


if __name__ == "__main__":
    unittest.main()
