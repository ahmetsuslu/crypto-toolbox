"""Klasik şifreler: bilinen vektörler, gidiş-dönüş ve hatalı girdi davranışı."""
from tests import _env  # noqa: F401

import random
import time
import unittest

from core.ops.classical import (
    ADFGVXOp, AffineOp, AtbashOp, AutokeyOp, BeaufortOp, BifidOp, CaesarOp,
    ColumnarOp, FourSquareOp, GronsfeldOp, HillOp, PlayfairOp, PolybiusOp,
    RailFenceOp, ScytaleOp, StraddlingCheckerboardOp, SubstitutionOp,
    VigenereOp, _col_key, _mat_det, _mat_inv_mod, _square,
)

ENC, DEC = "Encode", "Decode"
WIKI_PT = "WEAREDISCOVEREDFLEEATONCE"
ADFGVX_SQ = "NA1C3H8TB2OME5WRPD4F6G7I9J0KLQSUVXYZ"


def ref_columnar_encode(text, key):
    """Bağımsız başvuru: dolgusuz (düzensiz sütunlu) sütun transpozisyonu."""
    order = sorted(range(len(key)), key=lambda i: (key[i], i))
    return "".join(text[c::len(key)] for c in order)


def laplace_det(m):
    """Bağımsız başvuru: kofaktör açılımıyla determinant."""
    if not m:
        return 1
    if len(m) == 1:
        return m[0][0]
    return sum(((-1) ** j) * m[0][j]
               * laplace_det([row[:j] + row[j + 1:] for row in m[1:]])
               for j in range(len(m)))


def col(text, direction, key, pad="X"):
    return ColumnarOp().run(text, {"direction": direction, "key": key, "pad": pad})


def adfgvx(text, direction, key, square=ADFGVX_SQ):
    return ADFGVXOp().run(text, {"direction": direction, "square": square, "key": key})


def hill(text, direction, matrix, pad="X"):
    return HillOp().run(text, {"direction": direction, "matrix": matrix, "pad": pad})


# --------------------------------------------------------------------------- #
# klasik-1 / klasik-9 / klasik-8 — Sütun transpozisyonu
# --------------------------------------------------------------------------- #
class ColumnarTest(unittest.TestCase):
    def test_decode_irregular_wikipedia_vector(self):
        self.assertEqual(col("EVLNACDTESEAROFODEECWIREE", DEC, "ZEBRAS"), WIKI_PT)

    def test_decode_shorter_than_key(self):
        self.assertEqual(col("AB", DEC, "ZEBRA"), ref_decode_check("AB", "ZEBRA"))
        self.assertEqual(len(col("AB", DEC, "ZEBRA")), 2)

    def test_decode_irregular_reference_keys(self):
        pt = "DEFENDTHEEASTWALLOFTHECASTLE"
        for key in ("GERMAN", "CARGO", "KEY", "ZEBRA", "AAB", "Q"):
            ct = ref_columnar_encode(pt, key)
            self.assertEqual(col(ct, DEC, key), pt, key)

    def test_decode_irregular_random_roundtrip(self):
        rnd = random.Random(1)
        for _ in range(300):
            key = "".join(rnd.choice("ABCDEFGHIJ") for _ in range(rnd.randint(1, 9)))
            pt = "".join(rnd.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(rnd.randint(0, 60)))
            self.assertEqual(col(ref_columnar_encode(pt, key), DEC, key), pt, (key, pt))

    def test_padded_roundtrip_unchanged(self):
        ct = col(WIKI_PT, ENC, "ZEBRAS")
        self.assertEqual(ct, "EVLNXACDTXESEAXROFOXDEECXWIREE")
        self.assertEqual(col(ct, DEC, "ZEBRAS"), WIKI_PT + "XXXXX")

    def test_decode_ignores_pad_param(self):
        # analysis.py Decode'u pad='' ile çağırır
        self.assertEqual(col("EVLNACDTESEAROFODEECWIREE", DEC, "ZEBRAS", pad=""), WIKI_PT)

    def test_empty_pad_encodes_unpadded(self):
        self.assertEqual(col(WIKI_PT, ENC, "ZEBRAS", pad=""), "EVLNACDTESEAROFODEECWIREE")
        self.assertEqual(col("HELLOWORLD", ENC, "KEY", pad=""), ref_columnar_encode("HELLOWORLD", "KEY"))

    def test_multichar_pad_uses_first_char(self):
        self.assertEqual(col("HELLOWORLD", ENC, "KEY", pad="XY"), col("HELLOWORLD", ENC, "KEY", pad="X"))

    def test_missing_pad_key_defaults_to_x(self):
        self.assertEqual(ColumnarOp().run(WIKI_PT, {"direction": ENC, "key": "ZEBRAS"}),
                         "EVLNXACDTXESEAXROFOXDEECXWIREE")

    def test_key_case_insensitive(self):
        want = col(WIKI_PT, ENC, "ZEBRAS")
        for key in ("Zebras", "zebras", "zEbRaS"):
            self.assertEqual(col(WIKI_PT, ENC, key), want, key)
            self.assertEqual(col(want, DEC, key), WIKI_PT + "XXXXX", key)

    def test_key_ignores_spaces_and_punctuation(self):
        self.assertEqual(col("HELLOWORLD", ENC, "K E"), col("HELLOWORLD", ENC, "KE"))
        self.assertEqual(col("HELLOWORLD", ENC, "K-e!"), col("HELLOWORLD", ENC, "KE"))

    def test_numeric_key_still_works(self):
        ct = col("HELLOWORLD", ENC, "3 1 2", pad="")
        self.assertEqual(ct, ref_columnar_encode("HELLOWORLD", "312"))
        self.assertEqual(col(ct, DEC, "312"), "HELLOWORLD")

    def test_empty_key_is_clear_error(self):
        for direction in (ENC, DEC):
            for key in ("", "  ", "-!"):
                with self.assertRaises(ValueError) as cm:
                    col("HELLO", direction, key)
                self.assertIn("boş olamaz", str(cm.exception))

    def test_empty_input(self):
        self.assertEqual(col("", ENC, "KEY"), "")
        self.assertEqual(col("", DEC, "KEY"), "")

    def test_non_ascii_key_letter_is_one_column(self):
        # str.upper 'ß' -> 'SS' (7 sütun) ve 'ı' -> 'I' ('i' ile aynı harf) yapardı
        self.assertEqual(_col_key("straße"), "STRAßE")
        self.assertEqual(_col_key("ıi"), "ıI")
        self.assertEqual(_col_key("ÇİÇEK"), "ÇİÇEK")
        text = "ABCDEFGHIJKLMNOPQRSTUVWX"
        for key in ("straße", "ıi", "iı", "ÇİÇEK", "şifre", "ключ"):
            want = ref_columnar_encode(text, _col_key(key))
            self.assertEqual(col(text, ENC, key, pad=""), want, key)
            self.assertEqual(col(want, DEC, key), text, key)
        self.assertEqual(len(_col_key("straße")), 6)
        # 'ı' ile 'i' ayrı harf: sütun sırası anahtar sırasına göre değişir
        self.assertNotEqual(col(text, ENC, "ıi", pad=""), col(text, ENC, "iı", pad=""))
        # ASCII dışı harfler ham hâliyle sıralanır (düzeltme öncesi davranış)
        self.assertEqual(col(text, ENC, "ÇİÇEK", pad=""), ref_columnar_encode(text, "ÇİÇEK"))

    def test_key_drops_non_letter_symbols(self):
        for key in ("a²b", "a b", "a½b", "a_b", "a٣b"):
            self.assertEqual(_col_key(key), "AB", key)
        self.assertEqual(_col_key("k3y"), "K3Y")
        with self.assertRaises(ValueError) as cm:
            _col_key("²½")
        self.assertIn("boş olamaz", str(cm.exception))


def ref_decode_check(ct, key):
    """Kaba kuvvetle ters çevirme: aynı uzunluktaki işaretçi metni şifreleyip konumları eşler."""
    marks = [chr(0x100 + i) for i in range(len(ct))]
    enc = ref_columnar_encode("".join(marks), key)
    out = [""] * len(ct)
    for pos, m in enumerate(enc):
        out[ord(m) - 0x100] = ct[pos]
    return "".join(out)


# --------------------------------------------------------------------------- #
# klasik-2 / klasik-5 — ASCII dışı harfler olduğu gibi geçer
# --------------------------------------------------------------------------- #
class NonAsciiPassThroughTest(unittest.TestCase):
    TR = "ŞİFRE çözüldü ığ"

    def test_caesar_roundtrip(self):
        op = CaesarOp()
        ct = op.run(self.TR, {"direction": ENC, "shift": 3})
        self.assertEqual(ct, "ŞİIUH çöcüogü ığ")
        self.assertEqual(op.run(ct, {"direction": DEC, "shift": 3}), self.TR)

    def test_atbash_does_not_crash(self):
        op = AtbashOp()
        for text in ("ŞİFRE", "çözüm", "café", "straße", "Ω я 中文"):
            ct = op.run(text, {})
            self.assertEqual(op.run(ct, {}), text)
        self.assertEqual(op.run("Şifre çöz ığ", {}), "Şruiv çöa ığ")
        self.assertEqual(op.run("Hello, World", {}), "Svool, Dliow")

    def test_affine_roundtrip(self):
        op = AffineOp()
        for text in ("ŞİFRE ığ", "中文 Привет"):
            ct = op.run(text, {"direction": ENC, "a": 5, "b": 8})
            self.assertEqual(op.run(ct, {"direction": DEC, "a": 5, "b": 8}), text)
        self.assertEqual(op.run("中文 Привет", {"direction": ENC, "a": 5, "b": 8}), "中文 Привет")

    def test_polyalphabetic_roundtrip(self):
        for op in (VigenereOp(), BeaufortOp(), AutokeyOp()):
            for text in (self.TR, "ŞİFRELİ METİN GİZLİ", "中文 テスト مرحبا abc"):
                ct = op.run(text, {"direction": ENC, "key": "KEY"})
                self.assertEqual(op.run(ct, {"direction": DEC, "key": "KEY"}), text, op.name)
                for a, b in zip(text, ct):
                    if not ("A" <= a.upper() <= "Z"):
                        self.assertEqual(a, b, op.name)

    def test_non_ascii_does_not_consume_key(self):
        # ASCII dışı harf anahtar akışını ilerletmemeli
        self.assertEqual(VigenereOp().run("ŞAB", {"direction": ENC, "key": "BC"}), "ŞBD")

    def test_gronsfeld_roundtrip(self):
        op = GronsfeldOp()
        ct = op.run("Şifre çöz", {"direction": ENC, "key": "123"})
        self.assertEqual(ct, "Şjhuf çöb")
        self.assertEqual(op.run(ct, {"direction": DEC, "key": "123"}), "Şifre çöz")

    def test_poly_key_drops_non_ascii_letters(self):
        v = VigenereOp()
        self.assertEqual(v.run("HELLO", {"direction": ENC, "key": "ŞKİEY"}),
                         v.run("HELLO", {"direction": ENC, "key": "KEY"}))

    def test_substitution_passes_non_ascii(self):
        op = SubstitutionOp()
        key = "QWERTYUIOPASDFGHJKLZXCVBNM"
        ct = op.run("Şifre ığ ß", {"direction": ENC, "key": key})
        self.assertEqual(ct, "Şoykt ığ ß")
        self.assertEqual(op.run(ct, {"direction": DEC, "key": key}), "Şifre ığ ß")

    def test_ascii_vectors_unchanged(self):
        self.assertEqual(CaesarOp().run("Hello, World", {"direction": ENC, "shift": 3}), "Khoor, Zruog")
        self.assertEqual(AffineOp().run("AFFINE cipher", {"direction": ENC, "a": 5, "b": 8}), "IHHWVC swfrcp")
        self.assertEqual(VigenereOp().run("ATTACKATDAWN", {"direction": ENC, "key": "LEMON"}), "LXFOPVEFRNHR")
        self.assertEqual(BeaufortOp().run("HELLO", {"direction": ENC, "key": "KEY"}), "DANZQ")
        self.assertEqual(AutokeyOp().run("ATTACKATDAWN", {"direction": ENC, "key": "QUEENLY"}), "QNXEPVYTWTWP")
        self.assertEqual(GronsfeldOp().run("HELLO", {"direction": ENC, "key": "123"}), "IGOMQ")


# --------------------------------------------------------------------------- #
# klasik-4 — anahtardaki J, I sayılır
# --------------------------------------------------------------------------- #
class SquareKeyJTest(unittest.TestCase):
    A25 = "ABCDEFGHIKLMNOPQRSTUVWXYZ"

    def test_square_merges_j_into_i(self):
        self.assertEqual("".join(_square("JUMBLE", self.A25)), "IUMBLEACDFGHKNOPQRSTVWXYZ")
        self.assertEqual("".join(_square("MAJOR", self.A25)), "MAIORBCDEFGHKLNPQSTUVWXYZ")
        self.assertEqual(_square("JUMBLE", self.A25), _square("IUMBLE", self.A25))
        self.assertEqual(_square("jam", self.A25), _square("IAM", self.A25))

    def test_square_without_j_unchanged(self):
        self.assertEqual("".join(_square("", self.A25)), self.A25)
        self.assertEqual("".join(_square("MONARCHY", self.A25)), "MONARCHYBDEFGIKLPQSTUVWXZ")

    def test_26_letter_alphabet_keeps_j(self):
        az = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        self.assertEqual("".join(_square("JUMBLE", az)), "JUMBLEACDFGHIKNOPQRSTVWXYZ")
        s = StraddlingCheckerboardOp()
        prm = {"key": "JUMBLE", "blank1": 2, "blank2": 6}
        ct = s.run("JIGSAW", dict(prm, direction=ENC))
        self.assertEqual(s.run(ct, dict(prm, direction=DEC)), "JIGSAW")

    def test_bifid_j_key(self):
        op = BifidOp()
        self.assertEqual(op.run("FLEEATONCE", {"direction": ENC, "key": "JUMBLE", "period": 0}), "EADKAZIFYG")
        self.assertEqual(op.run("FLEEATONCE", {"direction": ENC, "key": "MAJOR", "period": 0}), "DCOICYTEUE")
        self.assertEqual(op.run("AAHRADTEBLBTEUTAZ", {"direction": DEC, "key": "JUMBLE", "period": 0}),
                         "DEFENDTHEEASTWALL")

    def test_bifid_wikipedia_vector_unchanged(self):
        op = BifidOp()
        key = "BGWKZQPNDSIOAXEFCLUMTHYVR"
        self.assertEqual(op.run("FLEEATONCE", {"direction": ENC, "key": key, "period": 0}), "UAEOLWRINS")
        self.assertEqual(op.run("UAEOLWRINS", {"direction": DEC, "key": key, "period": 0}), "FLEEATONCE")

    def test_playfair_foursquare_polybius_j_equals_i(self):
        pf = PlayfairOp()
        self.assertEqual(pf.run("HELLO", {"direction": ENC, "key": "JAMES", "filler": "X"}),
                         pf.run("HELLO", {"direction": ENC, "key": "IAMES", "filler": "X"}))
        fs = FourSquareOp()
        self.assertEqual(fs.run("HELPME", {"direction": ENC, "key1": "JUPITER", "key2": "JAVA"}), "DVLKLA")
        pb = PolybiusOp()
        self.assertEqual(pb.run("IU", {"direction": ENC, "key": "JUMBLE", "delim": " "}), "11 12")

    def test_playfair_wikipedia_vector_unchanged(self):
        self.assertEqual(
            PlayfairOp().run("HIDETHEGOLDINTHETREESTUMP",
                             {"direction": ENC, "key": "PLAYFAIR EXAMPLE", "filler": "X"}),
            "BMODZBXDNABEKUDMUIXMMOUVIF")


# --------------------------------------------------------------------------- #
# klasik-3 — ADFGVX
# --------------------------------------------------------------------------- #
class ADFGVXTest(unittest.TestCase):
    def test_wikipedia_vector(self):
        ct = "DGDDDAGDDGAFADDFDADVDVFAADVX"
        self.assertEqual(adfgvx("ATTACKAT1200AM", ENC, "PRIVACY"), ct)
        self.assertEqual(adfgvx(ct, DEC, "PRIVACY"), "ATTACKAT1200AM")

    def test_encode_is_unpadded_standard(self):
        self.assertEqual(adfgvx("ATTACKATDAWN", ENC, "PRIVACY"), "DGADADDGFAADDFDADADVXADF")

    def test_decode_standard_unpadded(self):
        self.assertEqual(adfgvx("DGADADDGFAADDFDADADVXADF", DEC, "PRIVACY"), "ATTACKATDAWN")

    def test_roundtrip_any_length(self):
        rnd = random.Random(7)
        alpha = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
        default_sq = alpha
        for _ in range(200):
            key = "".join(rnd.choice("ABCDEFGHIJKLMNOP") for _ in range(rnd.randint(1, 9)))
            pt = "".join(rnd.choice(alpha) for _ in range(rnd.randint(0, 40)))
            ct = adfgvx(pt, ENC, key, default_sq)
            self.assertEqual(len(ct), 2 * len(pt))
            self.assertEqual(adfgvx(ct, DEC, key, default_sq), pt, (key, pt))
        self.assertEqual(adfgvx(adfgvx("HELLO", ENC, "GERMAN", alpha), DEC, "GERMAN", alpha), "HELLO")

    def test_old_a_padded_ciphertext_still_decodes(self):
        # Eski sürüm 'A' ile dolgulayarak üretirdi; o metinler eskisi gibi çözülür
        # (düz metin + dolgunun karşılığı olan sahte son harfler).
        self.assertEqual(adfgvx("DGAADADADGFAADDFDADADVXAADFA", DEC, "PRIVACY"), "ATTACKATDAWNNN")
        self.assertEqual(adfgvx("DADXDDVFXAAF", DEC, "GERMAN", "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"),
                         "HELLOA")

    def test_decode_accepts_groups_and_lowercase(self):
        self.assertEqual(adfgvx("DGDDD AGDDG AFADD FDADV DVFAA DVX", DEC, "PRIVACY"), "ATTACKAT1200AM")
        self.assertEqual(adfgvx("dgdddagddgafaddfdadvdvfaadvx", DEC, "PRIVACY"), "ATTACKAT1200AM")
        self.assertEqual(adfgvx("DGDDD-AGDDG\nAFADD.FDADV 12 DVFAA DVX", DEC, "PRIVACY"), "ATTACKAT1200AM")

    def test_transposition_key_case_insensitive(self):
        self.assertEqual(adfgvx("ATTACKAT1200AM", ENC, "Privacy"), "DGDDDAGDDGAFADDFDADVDVFAADVX")

    def test_empty_key_is_clear_error(self):
        for direction in (ENC, DEC):
            with self.assertRaises(ValueError) as cm:
                adfgvx("HELLO", direction, "")
            self.assertIn("boş olamaz", str(cm.exception))

    def test_empty_or_foreign_input(self):
        self.assertEqual(adfgvx("", DEC, "PRIVACY"), "")
        self.assertEqual(adfgvx("123 !!", DEC, "PRIVACY"), "")
        self.assertEqual(adfgvx("", ENC, "PRIVACY"), "")

    def test_decode_rejects_foreign_letters(self):
        # ADFGVX dışı HARF içeren metin ADFGVX değildir: sessizce süzülürse kaba kuvvet
        # (analysis.py her metin × anahtar için Decode çağırır) her metinden çöp aday üretir.
        default_sq = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
        for text in ("ATTACKATDAWN", "Hello World", "Merhaba Dünya", "XLPDSGVZZFEAZTK",
                     "DGDDDAGDDGAFADDFDADVDVFAADVZ", "dgddd agddg q", "ADFGVXß", "ADFя"):
            for key in ("PRIVACY", "LEMON"):
                with self.assertRaises(ValueError, msg=text) as cm:
                    ADFGVXOp().run(text, {"direction": DEC, "square": default_sq, "key": key})
                self.assertIn("A D F G V X", str(cm.exception))
        # Encode her metni kabul etmeye devam eder (karede olmayanlar atılır)
        self.assertEqual(adfgvx("Hello, World", ENC, "PRIVACY"), adfgvx("HELLOWORLD", ENC, "PRIVACY"))


# --------------------------------------------------------------------------- #
# klasik-7 — Playfair / Four-square / Hill ASCII dışı harf ve dolgu doğrulaması
# --------------------------------------------------------------------------- #
class DigraphNonAsciiTest(unittest.TestCase):
    def pf(self, text, direction, filler="X", key="MONARCHY"):
        return PlayfairOp().run(text, {"direction": direction, "key": key, "filler": filler})

    def test_playfair_drops_non_ascii(self):
        self.assertEqual(self.pf("ŞİFRE", ENC), self.pf("FRE", ENC))
        self.assertEqual(self.pf("café", DEC), self.pf("caf", DEC))
        self.assertEqual(self.pf("ığ", ENC), "")

    def test_playfair_invalid_filler_is_clear_error(self):
        for filler in ("1", " ", "Ş", "é"):
            for text in ("HELLO", "ABCD", "ABC"):
                with self.assertRaises(ValueError) as cm:
                    self.pf(text, ENC, filler)
                self.assertIn("Dolgu", str(cm.exception))

    def test_playfair_filler_j_counts_as_i(self):
        self.assertEqual(self.pf("ABC", ENC, "J"), self.pf("ABC", ENC, "I"))
        self.assertEqual(self.pf("HELLO", ENC, "j"), self.pf("HELLO", ENC, "I"))

    def test_playfair_filler_defaults(self):
        want = self.pf("HELLO", ENC, "X")
        self.assertEqual(self.pf("HELLO", ENC, ""), want)
        self.assertEqual(self.pf("HELLO", ENC, "x"), want)
        self.assertEqual(PlayfairOp().run("HELLO", {"direction": ENC, "key": "MONARCHY"}), want)

    def test_playfair_decode_ignores_filler(self):
        # analysis.py Decode'u her zaman filler='X' ile çağırır; Decode dolguyu kullanmaz
        self.assertEqual(self.pf("GATLMZCLRQTX", DEC, "1"), self.pf("GATLMZCLRQTX", DEC, "X"))

    def test_playfair_decode_odd_length_stays_tolerant(self):
        self.assertEqual(self.pf("GATLMZCLRQT", DEC), "INSTRUMENT")

    def test_foursquare_drops_non_ascii(self):
        op = FourSquareOp()
        prm = {"key1": "EXAMPLE", "key2": "KEYWORD"}
        for direction in (ENC, DEC):
            self.assertEqual(op.run("ŞİFRE", dict(prm, direction=direction)),
                             op.run("FRE", dict(prm, direction=direction)))
        # J'siz 25'lik kareyle (Wikipedia örneği Q'yu atar) — düzeltme öncesiyle aynı çıktı
        self.assertEqual(op.run("HELPMEOBIWANKENOBI", dict(prm, direction=ENC)), "FYNFNEHWBXAFFOKHMD")
        self.assertEqual(op.run("FYNFNEHWBXAFFOKHMD", dict(prm, direction=DEC)), "HELPMEOBIWANKENOBI")

    def test_hill_drops_non_ascii(self):
        ct = hill("ŞİFRE", ENC, "3 3 2 5")
        self.assertEqual(ct, hill("FRE", ENC, "3 3 2 5"))
        self.assertEqual(hill(ct, DEC, "3 3 2 5"), "FREX")

    def test_hill_invalid_pad_is_clear_error(self):
        for pad in ("1", "Ş", " "):
            with self.assertRaises(ValueError) as cm:
                hill("HEL", ENC, "3 3 2 5", pad)
            self.assertIn("Dolgu", str(cm.exception))
        self.assertEqual(hill("HEL", ENC, "3 3 2 5", ""), hill("HEL", ENC, "3 3 2 5", "X"))
        self.assertEqual(hill("HEL", ENC, "3 3 2 5", "q"), hill("HELQ", ENC, "3 3 2 5"))


# --------------------------------------------------------------------------- #
# klasik-12 — anahtar doğrulaması
# --------------------------------------------------------------------------- #
class KeyValidationTest(unittest.TestCase):
    def test_substitution_rejects_repeated_letters(self):
        with self.assertRaises(ValueError):
            SubstitutionOp().run("ABBA CAB", {"direction": ENC, "key": "AACDEFGHIJKLMNOPQRSTUVWXYZ"})

    def test_substitution_rejects_non_ascii_alphabet(self):
        with self.assertRaises(ValueError):
            SubstitutionOp().run("ABC", {"direction": ENC, "key": "ÇĞİÖŞÜABCDEFGHIJKLMNOPQRST"})

    def test_substitution_valid_key_roundtrip(self):
        op = SubstitutionOp()
        key = "qwerty uiop-asdfghjklzxcvbnm"       # küçük harf + ayraçlar süzülür
        ct = op.run("Hello, World", {"direction": ENC, "key": key})
        self.assertEqual(ct, "Itssg, Vgksr")
        self.assertEqual(op.run(ct, {"direction": DEC, "key": key}), "Hello, World")

    def test_poly_key_without_letters_is_error(self):
        for op in (VigenereOp(), BeaufortOp(), AutokeyOp()):
            for key in ("", "123", "  ", "ŞİĞ"):
                for direction in (ENC, DEC):
                    with self.assertRaises(ValueError) as cm:
                        op.run("HELLO", {"direction": direction, "key": key})
                    self.assertIn("boş olamaz", str(cm.exception))

    def test_gronsfeld_key_without_digits_is_error(self):
        for key in ("", "abc"):
            with self.assertRaises(ValueError) as cm:
                GronsfeldOp().run("HELLO", {"direction": ENC, "key": key})
            self.assertIn("boş olamaz", str(cm.exception))

    def test_affine_encode_rejects_non_coprime_a(self):
        for a in (2, 13, 4, 24):
            for direction in (ENC, DEC):
                with self.assertRaises(ValueError) as cm:
                    AffineOp().run("ABC", {"direction": direction, "a": a, "b": 0})
                self.assertIn("tersi yok", str(cm.exception))

    def test_affine_all_valid_a_roundtrip(self):
        op = AffineOp()
        for a in (1, 3, 5, 7, 9, 11, 15, 17, 19, 21, 23, 25):
            ct = op.run("The Quick Brown Fox", {"direction": ENC, "a": a, "b": 11})
            self.assertEqual(op.run(ct, {"direction": DEC, "a": a, "b": 11}), "The Quick Brown Fox")


# --------------------------------------------------------------------------- #
# klasik-8 / klasik-6 / klasik-13 — Hill
# --------------------------------------------------------------------------- #
class HillTest(unittest.TestCase):
    def test_empty_matrix_is_clear_error(self):
        for direction in (ENC, DEC):
            for m in ("", "   ", ",;"):
                with self.assertRaises(ValueError) as cm:
                    hill("HELP", direction, m)
                self.assertIn("boş olamaz", str(cm.exception))

    def test_known_vectors(self):
        self.assertEqual(hill("HELP", ENC, "3 3 2 5"), "HIAT")
        self.assertEqual(hill("HIAT", DEC, "3 3 2 5"), "HELP")
        self.assertEqual(hill("ACT", ENC, "6 24 1 13 16 10 20 17 15"), "POH")
        self.assertEqual(hill("POH", DEC, "6 24 1 13 16 10 20 17 15"), "ACT")

    def test_one_by_one_roundtrip(self):
        self.assertEqual(_mat_det([]), 1)
        self.assertEqual(_mat_inv_mod([[3]], 26), [[9]])
        self.assertEqual(hill("HELP", ENC, "3"), "VMHT")
        self.assertEqual(hill("VMHT", DEC, "3"), "HELP")
        for m in ("1", "5", "25", "7"):
            self.assertEqual(hill(hill("ATTACKATDAWN", ENC, m), DEC, m), "ATTACKATDAWN")

    def test_det_matches_cofactor_expansion(self):
        rnd = random.Random(3)
        for n in range(0, 7):
            for _ in range(40):
                m = [[rnd.randint(-9, 25) for _ in range(n)] for _ in range(n)]
                if n >= 2 and rnd.random() < 0.3:
                    m[0][0] = 0                       # pivot değişimi yolu
                if n >= 3 and rnd.random() < 0.2:
                    m[2] = [2 * x for x in m[1]]      # tekil
                self.assertEqual(_mat_det(m), laplace_det(m), m)
        self.assertEqual(_mat_det([[0, 1], [1, 0]]), -1)
        self.assertEqual(_mat_det([[0, 0], [0, 0]]), 0)

    def test_det_does_not_mutate_input(self):
        m = [[0, 2], [3, 4]]
        _mat_det(m)
        self.assertEqual(m, [[0, 2], [3, 4]])

    def _invertible(self, n, rnd):
        while True:
            m = [[rnd.randrange(26) for _ in range(n)] for _ in range(n)]
            d = _mat_det(m) % 26
            if d % 2 and d % 13:
                return m

    def test_large_matrix_decode_is_fast(self):
        rnd = random.Random(5)
        m = self._invertible(10, rnd)
        spec = " ".join(str(x) for row in m for x in row)
        pt = "".join(rnd.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(50))
        ct = hill(pt, ENC, spec)
        t0 = time.perf_counter()
        self.assertEqual(hill(ct, DEC, spec), pt)
        self.assertLess(time.perf_counter() - t0, 3.0, "10×10 Hill çözümü arayüzü dondurmamalı")

    def test_roundtrip_sizes(self):
        rnd = random.Random(9)
        for n in range(1, 7):
            for _ in range(15):
                m = self._invertible(n, rnd)
                spec = " ".join(str(x) for row in m for x in row)
                pt = "".join(rnd.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(n * 4))
                self.assertEqual(hill(hill(pt, ENC, spec), DEC, spec), pt, spec)

    def test_matrix_spellings(self):
        for spec in ("3 3; 2 5", "[[3,3],[2,5]]", "3,3\n2,5", "(3 3)(2 5)", "3-3-2-5", "3\t3\t2\t5"):
            self.assertEqual(hill("HELP", ENC, spec), "HIAT", spec)
        self.assertEqual(hill("HELP", ENC, "3 3 2 -21"), "HIAT")       # -21 ≡ 5 (mod 26)
        self.assertEqual(hill("HELP", ENC, "29 3 2 5"), "HIAT")        # 29 ≡ 3 (mod 26)

    def test_letter_key(self):
        self.assertEqual(hill("ACT", ENC, "GYBNQKURP"), "POH")
        self.assertEqual(hill("POH", DEC, "gybn qkurp"), "ACT")

    def test_mixed_letters_and_digits_is_error(self):
        # eskiden harfler sessizce yok sayılırdı: 'A1' -> [1] (1×1 birim matris) -> çıktı = girdi
        for spec in ("GYBNQKURP 1", "A1", "3 3 2 5 x", "Ş 3 3 2 5", "3x3"):
            for direction in (ENC, DEC):
                with self.assertRaises(ValueError, msg=spec) as cm:
                    hill("HELP", direction, spec)
                self.assertIn("birlikte", str(cm.exception))

    def test_bad_matrix_gives_turkish_error(self):
        for spec in ("3.0 3 2 5", "1 2 3", "ABC"):
            with self.assertRaises(ValueError) as cm:
                hill("HELP", ENC, spec)
            self.assertIn("kare", str(cm.exception))
            self.assertNotIn("invalid literal", str(cm.exception))

    def test_singular_matrix_rejected_on_encode_too(self):
        for direction in (ENC, DEC):
            for spec in ("2 4 6 8", "13", "0", "1 2 3 4 5 6 7 8 9"):
                with self.assertRaises(ValueError) as cm:
                    hill("HELP", direction, spec)
                self.assertIn("tersi yok", str(cm.exception))

    def test_decode_length_must_be_multiple(self):
        with self.assertRaises(ValueError) as cm:
            hill("HIA", DEC, "3 3 2 5")
        self.assertIn("katı", str(cm.exception))
        self.assertEqual(hill("", DEC, "3 3 2 5"), "")
        self.assertEqual(hill("HEL", ENC, "3 3 2 5"), hill("HELX", ENC, "3 3 2 5"))


# --------------------------------------------------------------------------- #
# klasik-11 / klasik-10 — Polybius, Bifid
# --------------------------------------------------------------------------- #
class PolybiusBifidTest(unittest.TestCase):
    def pb(self, text, direction=DEC, key="", delim=""):
        return PolybiusOp().run(text, {"direction": direction, "key": key, "delim": delim})

    def test_polybius_valid(self):
        self.assertEqual(self.pb("HELLO", ENC), "2315313134")
        self.assertEqual(self.pb("2315313134"), "HELLO")
        self.assertEqual(self.pb("23 15-31,31 34"), "HELLO")
        self.assertEqual(self.pb(""), "")
        self.assertEqual(self.pb("abc"), "")

    def test_polybius_out_of_range_is_error(self):
        for bad in ("66", "61", "56", "65", "99", "00", "06 60 10 01", "16", "07", "2315313106"):
            with self.assertRaises(ValueError) as cm:
                self.pb(bad)
            self.assertIn("1-5", str(cm.exception), bad)

    def test_polybius_odd_digit_count_is_error(self):
        with self.assertRaises(ValueError) as cm:
            self.pb("231")
        self.assertIn("tek", str(cm.exception))

    def test_polybius_superscript_digits_ignored(self):
        self.assertEqual(self.pb("2²3"), "H")

    def test_gronsfeld_superscript_digits_ignored(self):
        g = GronsfeldOp()
        self.assertEqual(g.run("HELLO", {"direction": ENC, "key": "1²3"}),
                         g.run("HELLO", {"direction": ENC, "key": "13"}))

    def test_bifid_no_letters_returns_empty(self):
        op = BifidOp()
        for text in ("", "123 !!", "2315313134"):
            for direction in (ENC, DEC):
                for period in (0, 5):
                    self.assertEqual(op.run(text, {"direction": direction, "key": "", "period": period}), "")

    def test_bifid_periods_roundtrip(self):
        op = BifidOp()
        rnd = random.Random(11)
        for _ in range(200):
            pt = "".join(rnd.choice("ABCDEFGHIKLMNOPQRSTUVWXYZ") for _ in range(rnd.randint(1, 40)))
            period = rnd.choice((0, 1, 2, 5, 7))
            prm = {"key": "PHQGMEAYLNOFDXKRCVSZWBUTI", "period": period}
            ct = op.run(pt, dict(prm, direction=ENC))
            self.assertEqual(op.run(ct, dict(prm, direction=DEC)), pt)


# --------------------------------------------------------------------------- #
# klasik-14 — ölü kod / yanıltıcı parametreler
# --------------------------------------------------------------------------- #
class QualityTest(unittest.TestCase):
    def test_scytale_roundtrip(self):
        op = ScytaleOp()
        for text in ("", "A", "HELLOWORLD", WIKI_PT, "abcdefghijklmnopqrstuvwxyz0123"):
            for cols in (2, 3, 4, 7, 40):
                ct = op.run(text, {"direction": ENC, "cols": cols})
                self.assertEqual(op.run(ct, {"direction": DEC, "cols": cols}), text, (text, cols))
        self.assertEqual(op.run("HELLOWORLD", {"direction": ENC, "cols": 4}), "HOLEWDLOLR")

    def test_rail_fence_vectors_and_roundtrip(self):
        op = RailFenceOp()
        self.assertEqual(op.run(WIKI_PT, {"direction": ENC, "rails": 3, "offset": 0}),
                         "WECRLTEERDSOEEFEAOCAIVDEN")
        for rails in (2, 3, 5, 9):
            for off in (0, 1, 4):
                prm = {"rails": rails, "offset": off}
                ct = op.run("The quick brown fox", dict(prm, direction=ENC))
                self.assertEqual(op.run(ct, dict(prm, direction=DEC)), "The quick brown fox")

    def test_rail_fence_encode_scales_linearly(self):
        op = RailFenceOp()
        prm = {"direction": ENC, "rails": 3, "offset": 0}

        def best(n, repeat):
            text = "ABCDEFGHIJ" * (n // 10)
            times = []
            for _ in range(repeat):
                t0 = time.perf_counter()
                ct = op.run(text, prm)
                times.append(time.perf_counter() - t0)
                self.assertEqual(len(ct), n)
            return min(times)

        # Mutlak süre makineye bağlıdır (ikinci dereceden eski kod 1M karakteri < 5 sn'de
        # bitiriyordu); bunun yerine 8 kat girdinin süre oranına bakılır:
        # doğrusal ≈ 8-11 kat, ikinci dereceden ≈ 50-64 kat.
        small, big = best(100_000, 5), best(800_000, 3)
        self.assertLess(big, small * 8 * 3, f"100k={small:.4f}s 800k={big:.4f}s oran={big / small:.1f}")

    def test_straddling_equal_blanks_is_error(self):
        op = StraddlingCheckerboardOp()
        for b in (2, 9):
            for direction in (ENC, DEC):
                with self.assertRaises(ValueError) as cm:
                    op.run("HELLO", {"direction": direction, "key": "", "blank1": b, "blank2": b})
                self.assertIn("farklı", str(cm.exception))

    def test_straddling_roundtrip_unchanged(self):
        op = StraddlingCheckerboardOp()
        prm = {"key": "", "blank1": 2, "blank2": 6}
        self.assertEqual(op.run("HELLO WORLD", dict(prm, direction=ENC)), "95232326642629234")
        self.assertEqual(op.run("95232326642629234", dict(prm, direction=DEC)), "HELLOWORLD")
        for b1, b2 in ((2, 6), (0, 9), (3, 7), (9, 0)):
            prm = {"key": "ESTONIA", "blank1": b1, "blank2": b2}
            ct = op.run("ATTACKATDAWN", dict(prm, direction=ENC))
            self.assertEqual(op.run(ct, dict(prm, direction=DEC)), "ATTACKATDAWN")

    def test_beaufort_is_reciprocal(self):
        op = BeaufortOp()
        self.assertEqual(op.run("HELLO", {"direction": ENC, "key": "KEY"}),
                         op.run("HELLO", {"direction": DEC, "key": "KEY"}))
        self.assertIn("direction", [p.name for p in op.params()])   # kayıtlı reçeteler için korunur
        self.assertIn("tersi", op.description)

    def test_param_names_unchanged(self):
        names = {
            ColumnarOp: ["direction", "key", "pad"],
            ADFGVXOp: ["direction", "square", "key"],
            PlayfairOp: ["direction", "key", "filler"],
            HillOp: ["direction", "matrix", "pad"],
            StraddlingCheckerboardOp: ["direction", "key", "blank1", "blank2", "board"],
            PolybiusOp: ["direction", "key", "delim"],
            BifidOp: ["direction", "key", "period"],
        }
        for cls, want in names.items():
            self.assertEqual([p.name for p in cls().params()], want, cls.__name__)



class StraddlingBoardTest(unittest.TestCase):
    """Kullanıcının girdiği tablo ('Tablo' alanı) ve yer tutuculu kompakt anahtar."""
    # Klasik "ET AON RIS" düzeni: boş sütunlar 2 ve 6
    BOARD = "ET.AON.RIS\nBCDFGHJKLM\nPQUVWXYZ./"
    BASE = {"key": "", "blank1": 0, "blank2": 9}

    def setUp(self):
        self.op = StraddlingCheckerboardOp()

    def run_(self, data, direction, **kw):
        return self.op.run(data, dict(self.BASE, direction=direction, **kw))

    def test_board_decode_and_encode(self):
        ct = self.run_("ATTACK AT DAWN", ENC, board=self.BOARD)
        self.assertEqual(ct, "31132127" + "31" + "223645")
        self.assertEqual(self.run_(ct, DEC, board=self.BOARD), "ATTACKATDAWN")

    def test_board_roundtrip_all_letters(self):
        for text in ("THEQUICKBROWNFOXJUMPSOVERTHELAZYDOG", "ZZZ", "E"):
            ct = self.run_(text, ENC, board=self.BOARD)
            self.assertEqual(self.run_(ct, DEC, board=self.BOARD), text)

    def test_board_overrides_key_and_blanks(self):
        a = self.run_("31132127", DEC, board=self.BOARD)
        b = self.op.run("31132127", {"direction": DEC, "key": "ZEBRA", "blank1": 4, "blank2": 5,
                                     "board": self.BOARD})
        self.assertEqual(a, b)

    def test_board_layouts_are_equivalent(self):
        variants = [
            "E T . A O N . R I S\nB C D F G H J K L M\nP Q U V W X Y Z . /",
            "sütun: 0 1 2 3 4 5 6 7 8 9\nüst: E T — A O N — R I S\n\"2\": BCDFGHJKLM\n\"6\": PQUVWXYZ./",
            "ET-AON-RIS\n6: PQUVWXYZ./\n2: BCDFGHJKLM",
            "\n  ET.AON.RIS  \n\nBCDFGHJKLM\nPQUVWXYZ./\n",
        ]
        ct = self.run_("ATTACKATDAWN", ENC, board=self.BOARD)
        for v in variants:
            with self.subTest(v=v):
                self.assertEqual(self.run_(ct, DEC, board=v), "ATTACKATDAWN")
                self.assertEqual(self.run_("ATTACKATDAWN", ENC, board=v), ct)

    def test_unused_cells_never_appear(self):
        # 68 = '.' ve 69 = '/' hücreleri kullanılmaz: çözümde '?' olur, kodlamada atlanır
        out = self.run_("68691", DEC, board=self.BOARD)
        self.assertNotIn(".", out)
        self.assertNotIn("/", out)
        self.assertEqual(out, "??T")
        self.assertEqual(self.run_("A.B/", ENC, board=self.BOARD), "320")

    def test_board_errors(self):
        cases = {
            "ET.AON.RI\nBCDFGHJKLM\nPQUVWXYZ./": "10 hücre",
            "ETXAONYRIS\nBCDFGHJKLM": "boş (kaçış) sütun yok",
            "ET.AON.RIS\nBCDFGHJKLM": "her biri için bir satır",
            "ET.AON.RIS\n2: BCDFGHJKLM\n2: PQUVWXYZ./": "iki satır",
            "ET.AON.RIS\n5: BCDFGHJKLM\nPQUVWXYZ./": "boş sütun değil",
            "ET.AON.RIS\nBCDFGHJKLE\nPQUVWXYZ./": "iki kez",
        }
        for board, msg in cases.items():
            with self.subTest(msg=msg):
                with self.assertRaises(ValueError) as cm:
                    self.run_("123", DEC, board=board)
                self.assertIn(msg, str(cm.exception))

    def test_trailing_escape_digit(self):
        self.assertEqual(self.run_("32", DEC, board=self.BOARD), "A?")

    def test_compact_key_keeps_placeholder_positions(self):
        # Kompakt anahtar: üst satırın 8 dolu sütunu + 2. ve 6. satırlar; '.' ve '/' yerinde kalır
        key = "ETAONRIS" + "BCDFGHJKLM" + "PQUVWXYZ./"
        ct = self.run_("ATTACKATDAWN", ENC, board=self.BOARD)
        got = self.op.run(ct, {"direction": DEC, "key": key, "blank1": 2, "blank2": 6, "board": ""})
        self.assertEqual(got, "ATTACKATDAWN")
        moved = "ETAONRIS" + ".BCDFGHJKL" + "MPQ/UVWXYZ"     # yer tutucular satır içinde
        board2 = "ET.AON.RIS\n.BCDFGHJKL\nMPQ/UVWXYZ"
        for text in ("ATTACKATDAWN", "MAXIMUM"):
            a = self.op.run(text, {"direction": ENC, "key": moved, "blank1": 2, "blank2": 6, "board": ""})
            b = self.run_(text, ENC, board=board2)
            self.assertEqual(a, b, text)
        # anahtara yazılan '.' ve '/' kullanılmayan hücredir: çözümde çıkmaz, kodlamada atlanır
        p = {"key": moved, "blank1": 2, "blank2": 6, "board": ""}
        self.assertEqual(self.op.run("2063", dict(p, direction=DEC)), "??")
        self.assertEqual(self.op.run("A.B/", dict(p, direction=ENC)), "321")
        # yazılmamışsa eski düzendeki gibi sembol olarak kalır
        old = {"key": "", "blank1": 2, "blank2": 6, "board": ""}
        self.assertEqual(self.op.run(".", dict(old, direction=ENC)), "68")

    def test_key_without_placeholders_is_unchanged(self):
        az = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        for key in ("", "ESTONIA", "JUMBLE", "zebra 123"):
            self.assertEqual(StraddlingCheckerboardOp._cells(key), _square(key, az) + [".", "/"], key)

    def test_board_hides_key_and_blanks(self):
        from core.operation import is_active
        prm = {p.name: p for p in self.op.params()}
        vals = dict(self.BASE, direction=DEC, board="")
        self.assertTrue(all(is_active(prm[n], vals) for n in ("key", "blank1", "blank2")))
        vals["board"] = self.BOARD
        self.assertFalse(any(is_active(prm[n], vals) for n in ("key", "blank1", "blank2")))
        self.assertTrue(is_active(prm["board"], vals))


if __name__ == "__main__":
    unittest.main()
