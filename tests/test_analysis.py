"""Analiz: İngilizce skoru, Caesar/Atbash, Otomatik analiz (Magic) ve Tam Brute-Force motoru."""
from tests import _env  # noqa: F401

import base64
import codecs
import hashlib
import random
import unittest
from collections import Counter

from core.ops import analysis as A, build_registry
from core.ops.analysis import (AutoAnalyzeOp, CaesarBruteOp, EntropyOp, FrequencyOp, ICOp,
                               unified_brute, _english_score, _best_caesar, _dec_atbash,
                               _dec_caesar, _ENG)
from core.ops.classical import BeaufortOp, BifidOp
from core.rawbytes import junk_count
from core.ops.modern import OpenSSLAESOp, _HAVE as _HAVE_CRYPTO
from core.ops.transform import SpiralOp

PANGRAM = "The quick brown fox jumps over the lazy dog"
SECRET = ("This is a secret message that the other side should never be able to read "
          "without the key")
HALF = ("IN CASE YOU MANAGE TO CRACK THIS THE PRIVATE KEYS BELONG TO HALF AND BETTER HALF "
        "AND THEY ALSO NEED FUNDS TO LIVE")
SENTENCES = [
    PANGRAM, SECRET, HALF,
    "meet me at the bridge at noon tomorrow",
    "the private key is hidden in the last block",
    "It was the best of times, it was the worst of times, it was the age of wisdom",
    "Please send the invoice to accounting before Friday so we can process the payment.",
    "Congratulations, you have solved the second phase of the puzzle; proceed to the next step.",
    "Somewhere in the distance a train whistle echoed through the valley.",
]
SHORT_ENGLISH = ["attack at dawn", "hello world", "Hello World", "enter", "matrixsumlist",
                 "gsmg.io/theseedisplanted", "the seed is planted", "yellowsubmarine"]
TURKISH = "Çok güzel bir gün, şimdi öğle yemeği yiyeceğiz"
BTCSEED = "btcseed 9f86d081884c7d659a2f"
WIF = "5HueCGU8rMjxEXxiPuD5BDku4MkFqeZyd4dZ1jvhTVqvbTLvyTJ"
HEXKEY = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
SHIFT_NAMES = {"ROT13", "Atbash", "Caesar / ROT-N"}

CW = "Saat yönü (⟳)"
CCW = "Saat tersi (⟲)"


def b64(text):
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def rot13(text):
    return codecs.encode(text, "rot_13")


def caesar_enc(text, k):
    out = []
    for ch in text:
        if "a" <= ch <= "z":
            out.append(chr((ord(ch) - 97 + k) % 26 + 97))
        elif "A" <= ch <= "Z":
            out.append(chr((ord(ch) - 65 + k) % 26 + 65))
        else:
            out.append(ch)
    return "".join(out)


def atbash(text):
    out = []
    for ch in text:
        if "a" <= ch <= "z":
            out.append(chr(219 - ord(ch)))
        elif "A" <= ch <= "Z":
            out.append(chr(155 - ord(ch)))
        else:
            out.append(ch)
    return "".join(out)


def vig_enc(text, key):
    out, j = [], 0
    for ch in text:
        if ("a" <= ch <= "z") or ("A" <= ch <= "Z"):
            base = 65 if ch.isupper() else 97
            k = ord(key[j % len(key)].lower()) - 97
            out.append(chr((ord(ch) - base + k) % 26 + base))
            j += 1
        else:
            out.append(ch)
    return "".join(out)


def xor_bytes(text, key):
    data = text.encode("utf-8")
    return bytes(c ^ key[i % len(key)] for i, c in enumerate(data))


def soup(rng, n):
    """İngilizce harf frekanslı ama anlamsız rastgele harf dizisi."""
    letters = list(_ENG)
    return "".join(rng.choices(letters, weights=[_ENG[c] for c in letters], k=n)).upper()


def finals(res, which="ranked"):
    return [steps[-1][2] for _sc, steps in res.get(which, [])]


def kept(res):
    """Magic'te silinmeyen tüm adaylar: anlamlı (ranked) + diğer okunur çıktılar (other)."""
    return finals(res) + finals(res, "other")


def chain_of(res, text, which="ranked"):
    for _sc, steps in res.get(which, []):
        if steps[-1][2] == text:
            return [st[0] for st in steps]
    return None


def only(*families):
    """Yalnız verilen aileler açık (diğerleri kapalı) 'enabled' sözlüğü."""
    return {k: (k in families) for k, _label in A.BRUTE_FAMILIES}


def magic(text, depth=3):
    # zaman bütçesi geniş: yüklü makinede de sonuç deterministik olsun
    return AutoAnalyzeOp()._analyze(text, {"depth": depth, "time_budget": 60})


# --------------------------------------------------------------------------- #
class EnglishScoreTest(unittest.TestCase):
    """analiz-3: skor kalibrasyonu (kelime kapsama + n-gram)."""

    def test_range(self):
        for t in ["", "a", "ab", "12345", "\ufffd\ufffd", TURKISH, PANGRAM, "x" * 500, "a b c d"]:
            sc = _english_score(t)
            self.assertIsInstance(sc, float)
            self.assertGreaterEqual(sc, 0.0)
            self.assertLessEqual(sc, 1.0)

    def test_real_sentences_score_high(self):
        for t in SENTENCES:
            with self.subTest(t=t):
                self.assertGreaterEqual(_english_score(t), 0.6)

    def test_short_real_english_scores_at_least_half(self):
        for t in SHORT_ENGLISH:
            with self.subTest(t=t):
                self.assertGreaterEqual(_english_score(t), 0.5)

    def test_spaceless_text_is_supported(self):
        for t in SENTENCES:
            with self.subTest(t=t):
                self.assertGreaterEqual(_english_score(t.replace(" ", "")), 0.6)

    def test_spaces_do_not_lower_the_score(self):
        # eski ölçüt boşluklu gerçek cümleyi boşluksuz hâlinden DÜŞÜK puanlıyordu
        for t in SENTENCES:
            with self.subTest(t=t):
                self.assertGreaterEqual(_english_score(t) + 1e-9, _english_score(t.replace(" ", "")))

    def test_letter_soup_scores_low(self):
        rng = random.Random(12345)
        for n in (36, 90):
            scores = [_english_score(soup(rng, n)) for _ in range(400)]
            passed = sum(1 for x in scores if x >= 0.45) / len(scores)
            low = sum(1 for x in scores if x <= 0.3) / len(scores)
            with self.subTest(n=n):
                self.assertLessEqual(passed, 0.03, "harf çorbası İngilizce eşiğini geçmemeli")
                self.assertGreaterEqual(low, 0.9, "harf çorbası çoğunlukla ≤ 0.3 olmalı")

    def test_known_soup_examples_are_below_threshold(self):
        for t in ("EHIONEIONRTEDCKOCWNHSHOESTNERTSRWASC", "LPOSTHEZOTRAQXHATVULMYERHNSTHLIUSMBW",
                  "RCSRNLAUOUONERARRTINYWEHSOOEAWASTHER", "TEGSCTNLHSEPOHDAITFIDEDBSMORII"):
            with self.subTest(t=t):
                self.assertLess(_english_score(t), 0.45)

    def test_shuffled_sentence_scores_low(self):
        rng = random.Random(7)
        letters = list("theprivatekeyishiddeninthelastblockofthepuzzleandyoumustfindit")
        hits = 0
        for _ in range(300):
            rng.shuffle(letters)
            hits += _english_score("".join(letters)) >= 0.45
        self.assertLessEqual(hits / 300, 0.02)

    def test_hex_base64_and_noise_score_very_low(self):
        noise = ["9f86d081884c7d659a2f", hashlib.sha256(b"x").hexdigest(), b64(PANGRAM),
                 base64.b64encode(hashlib.sha512(b"x").digest()).decode(),
                 "5HueCGU8rMjxEXxiPuD5BDku4MkFqeZyd4dZ1jvhTVqvbTLvyTJ", "zzzzzzzzzzzzzzzz",
                 rot13(SECRET), caesar_enc(PANGRAM, 3)]
        for t in noise:
            with self.subTest(t=t):
                self.assertLessEqual(_english_score(t), 0.2)


# --------------------------------------------------------------------------- #
class CaesarAtbashTest(unittest.TestCase):
    """analiz-10: yalnız A–Z / a–z kaydırılır; ASCII dışı harfler bozulmaz."""

    def test_brute_shift_zero_is_identity(self):
        lines = CaesarBruteOp().run("çay İçtim ªb", {}).splitlines()
        self.assertEqual(len(lines), 26)
        self.assertEqual(lines[0], " 0: çay İçtim ªb")
        self.assertEqual(lines[1], " 1: çzx İçshl ªa")

    def test_brute_ascii_behaviour_unchanged(self):
        lines = CaesarBruteOp().run("Hello, World! 42", {}).splitlines()
        self.assertEqual(lines[0], " 0: Hello, World! 42")
        self.assertEqual(lines[3], " 3: Ebiil, Tloia! 42")
        self.assertEqual(lines[13], "13: Uryyb, Jbeyq! 42")
        self.assertEqual(lines[25], "25: Ifmmp, Xpsme! 42")

    def test_dec_caesar_keeps_non_ascii(self):
        plain = PANGRAM + " – çay İçtim"
        self.assertEqual(_dec_caesar(caesar_enc(plain, 3)), plain)
        # 'ç' aynen kalır; yalnız a→x, y→v kayar (eskiden ç → b oluyordu)
        self.assertEqual(_dec_caesar(caesar_enc(PANGRAM, 3) + " – çay"), PANGRAM + " – çxv")

    def test_best_caesar_leaves_turkish_letters_alone(self):
        src = "Çok güzel bir gün, şimdi öğle"
        dec, _score, _shift = _best_caesar(src)
        self.assertEqual(len(dec), len(src))
        for a, b in zip(src, dec):
            if not a.isascii():
                self.assertEqual(a, b)

    def test_atbash_passes_non_ascii_through(self):
        self.assertEqual(_dec_atbash("Svool Dliow çay"), "Hello World çzb")
        self.assertEqual(_dec_atbash("Svool Dliow"), "Hello World")


# --------------------------------------------------------------------------- #
class MagicTest(unittest.TestCase):
    """analiz-8 (kısa kaydırma çözümleri / çöp adaylar) ve analiz-6 (derin katmanda kaydırma)."""

    def test_short_rot13_is_the_top_candidate(self):
        st = magic("Uryyb Jbeyq")
        self.assertTrue(st["ranked"], "aday yok")
        self.assertEqual(st["ranked"][0][1][-1][2], "Hello World")

    def test_short_shift_plaintexts_are_found(self):
        cases = [(rot13("hello world"), "hello world"),
                 (rot13("attack at dawn"), "attack at dawn"),
                 (caesar_enc("attack at dawn", 5), "attack at dawn"),
                 (atbash("the seed is planted"), "the seed is planted")]
        for enc, plain in cases:
            with self.subTest(plain=plain, enc=enc):
                self.assertIn(plain, finals(magic(enc)))

    def test_no_single_character_or_replacement_junk(self):
        for enc in ("SGVsbG8gV29ybGQ=", "Uryyb Jbeyq", rot13(PANGRAM), b64(PANGRAM)):
            st = magic(enc)
            with self.subTest(enc=enc):
                for sc, steps in st["ranked"]:
                    text = steps[-1][2]
                    self.assertGreaterEqual(len(text.strip()), 3, f"çok kısa çöp aday: {text!r}")
                    if junk_count(text) and _english_score(text) < 0.3:
                        self.assertGreaterEqual(A._printable_ratio(text), 0.8,
                                                f"bozuk (U+FFFD) çöp aday: {text!r}")
        st = magic("SGVsbG8gV29ybGQ=")
        self.assertEqual(st["ranked"][0][1][-1][2], "Hello World")

    # v1.30: anlam eşiğinin (meaning ≥ 0.45) altındaki okunur çıktılar silinmez, "diğer okunur
    # çıktılar" (other) bölümüne gider; bu testler adayın KORUNDUĞUNU sınar (ranked + other).
    def test_mostly_readable_legacy_text_is_kept(self):
        # cp1254 kodlu Türkçe: UTF-8 çözümünde birkaç U+FFFD çıkar ama metin okunur → aday kalmalı
        # v1.35: çözülemeyen baytlar U+FFFD değil, kayıpsız ham bayt karakteri olur
        from core.rawbytes import decode_lossless, encode_lossless, raw_count
        raw = "Bugün hava çok güzel, yarın da öyle olacak".encode("cp1254")
        expect = decode_lossless(raw)
        self.assertEqual(raw_count(expect), 5)
        self.assertEqual(encode_lossless(expect), raw)
        self.assertIn(expect, kept(magic(base64.b64encode(raw).decode("ascii"))))

    def test_short_legit_decode_of_short_input_is_kept(self):
        self.assertIn("hi", kept(magic("aGk=")))

    def test_clean_non_english_decode_is_still_a_candidate(self):
        # anahtar/hex gibi dil-dışı ama temiz çıktılar aday kalmalı
        self.assertIn(BTCSEED, kept(magic(b64(BTCSEED))))

    def test_base64_then_rot13_is_found(self):
        enc = b64(rot13(SECRET))
        for depth in (2, 3):
            with self.subTest(depth=depth):
                st = magic(enc, depth)
                self.assertIn(SECRET, finals(st))
                self.assertEqual(chain_of(st, SECRET), ["Base64", "ROT13"])

    def test_hex_base64_then_shift_is_found(self):
        inner = b64(caesar_enc(SECRET, 5))
        enc = inner.encode("ascii").hex()
        st = magic(enc, 3)
        self.assertIn(SECRET, finals(st))

    def test_rot13_then_base64_is_still_found(self):
        st = magic(rot13(b64(SECRET)))
        self.assertIn(SECRET, finals(st))
        self.assertEqual(chain_of(st, SECRET), ["ROT13", "Base64"])

    def test_texts_describe_the_shift_rule(self):
        op = AutoAnalyzeOp()
        help_text = op.params()[0].help
        self.assertNotIn("tüm permütasyonlar", op.description)
        self.assertNotIn("TÜM çözücüler", help_text)
        for text in (op.description, help_text):
            self.assertIn("son adım", text)

    def test_ranked_is_sorted_and_short_chain_wins_ties(self):
        st = magic(b64(PANGRAM))
        keys = [(-sc, len(steps)) for sc, steps in st["ranked"]]
        self.assertEqual(keys, sorted(keys))


# --------------------------------------------------------------------------- #
class BruteContractTest(unittest.TestCase):
    """Sonuç sözlüğü sözleşmesi (C1) ve analiz-1: 'other' listesi."""

    def test_result_keys(self):
        res = unified_brute(b64(PANGRAM), [], depth=1, enabled=only("encoding"))
        for k in ("profile", "ranked", "brute", "sweep", "input", "depth", "keys", "truncated",
                  "other", "other_truncated", "stop_reason"):
            self.assertIn(k, res)
        self.assertEqual(res["stop_reason"], "done")
        self.assertIs(res["truncated"], False)
        self.assertIs(res["other_truncated"], False)
        self.assertIsInstance(res["other"], list)

    def test_other_has_the_same_shape_as_ranked_and_is_sorted(self):
        res = unified_brute(b64(BTCSEED), ["lemon"], depth=2)
        self.assertTrue(res["other"])
        for sc, steps in res["other"]:
            self.assertIsInstance(sc, float)
            self.assertIsInstance(steps, list)
            for st in steps:
                # (algoritma, parametre, sonuç) + isteğe bağlı adım kaydı (STEP_SPECS)
                self.assertIn(len(st), (3, 4))
                self.assertTrue(all(isinstance(x, str) for x in st[:3]))
                if len(st) == 4:
                    self.assertEqual(set(st[3]), {"op", "values"})
        scores = [sc for sc, _ in res["other"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertFalse(set(finals(res)) & set(finals(res, "other")), "aynı metin iki listede")

    def test_non_english_readable_results_are_kept_in_other(self):
        for plain in (BTCSEED, "PRIVATE KEY: 5HueCGU8rMjxEXxiPuD5BDku4MkFqeZyd4dZ1jvhTVqvbTLvyTJ",
                      "HALF 0123456789abcdef", TURKISH, "9f86d081884c7d659a2f"):
            res = unified_brute(b64(plain), [], depth=1, enabled=only("encoding"))
            with self.subTest(plain=plain):
                self.assertIn(plain, finals(res, "ranked") + finals(res, "other"))

    def test_second_round_non_english_result_is_kept(self):
        enc = b64(BTCSEED).encode("ascii").hex()
        res = unified_brute(enc, [], depth=2, enabled=only("encoding"))
        self.assertIn(BTCSEED, finals(res, "other"))
        self.assertEqual(chain_of(res, BTCSEED, "other"), ["Base16 / Hex", "Base64"])

    def test_unreadable_garbage_is_not_in_other(self):
        res = unified_brute(b64(BTCSEED), ["lemon"], depth=2)
        for text in finals(res, "other"):
            self.assertNotIn("\ufffd", text)
            self.assertTrue(text.strip())

    def test_short_english_is_ranked(self):
        res = unified_brute(b64("attack at dawn"), [], depth=1, enabled=only("encoding"))
        self.assertIn("attack at dawn", finals(res))
        res = unified_brute(vig_enc("attack at dawn", "LEMON"), ["LEMON"], depth=1)
        self.assertIn("attack at dawn", finals(res))

    def test_ab_binary_answers_are_ranked(self):
        for word in ("matrixsumlist", "enter"):
            bits = "".join(format(ord(c), "08b") for c in word)
            enc = bits.replace("0", "a").replace("1", "b")
            res = unified_brute(enc, [], depth=1, enabled=only("encoding"))
            with self.subTest(word=word):
                self.assertIn(word, finals(res))

    def test_other_lists_fewer_steps_first(self):
        # Dil-dışı gerçek cevap (WIF, hex anahtar) harf çorbalarının altında kalmamalı:
        # `other` skoru dil skorunu içermez; tek adımlı çıktılar çok adımlıların önündedir.
        for plain in (WIF, HEXKEY):
            res = unified_brute(b64(plain), ["lemon"], depth=2)
            lens = [len(steps) for _sc, steps in res["other"]]
            with self.subTest(plain=plain):
                self.assertEqual(lens, sorted(lens))
                self.assertGreater(lens[-1], 1, "iki adımlı çıktı yok; test bir şey sınamıyor")
                self.assertLess(finals(res, "other").index(plain), lens.count(1))

    def test_other_score_is_half_readability_minus_step_penalty(self):
        res = unified_brute(b64(BTCSEED).encode("ascii").hex(), [], depth=2, enabled=only("encoding"))
        by_text = {steps[-1][2]: sc for sc, steps in res["other"]}
        self.assertEqual(by_text[b64(BTCSEED)], 0.5)                                 # 1 adım, tam okunur
        self.assertEqual(by_text[BTCSEED], 0.5 * (1.0 - A._OTHER_STEP_PENALTY))      # 2 adım
        self.assertGreater(A._OTHER_STEP_PENALTY, A._STEP_PENALTY)
        # `ranked` ölçeğinin dil katkısı 0 sayılmış hâli: hiçbir `other` skoru 0.5'i geçmez
        res = unified_brute(b64(BTCSEED), ["lemon"], depth=2)
        self.assertLessEqual(max(sc for sc, _ in res["other"]), 0.5)

    def test_equal_score_lists_the_shorter_chain_first(self):
        # GERÇEK eşitlik: tek adımlı çıktının okunurluğu 19/20 = 0.95; iki adımlı çıktı tam
        # okunur ve bir adım cezası alır (1.0 − 0.05 = 0.95); skor = yarısı. Kısa zincir önde olmalı.
        one = "313233343536373839 \x01"
        two = "123456789"                   # Base64 → Base16 / Hex
        res = unified_brute(b64(one), [], depth=2, enabled=only("encoding"))
        got = {steps[-1][2]: (sc, len(steps)) for sc, steps in res["other"]}
        self.assertEqual(got[one], (0.475, 1))
        self.assertEqual(got[two], (0.475, 2))
        order = finals(res, "other")
        self.assertLess(order.index(one), order.index(two))

    def test_other_is_bounded(self):
        old = A._MAX_OTHER
        A._MAX_OTHER = 2
        try:
            res = unified_brute(b64(BTCSEED), ["lemon", "orange"], depth=2)
        finally:
            A._MAX_OTHER = old
        self.assertEqual(len(res["other"]), 2)
        self.assertIs(res["other_truncated"], True)
        self.assertEqual(res["stop_reason"], "done", "'other' sınırı aramayı kesmemeli")

    def test_stop_reasons(self):
        enc = b64(b64(PANGRAM))
        res = unified_brute(enc, ["lemon"], depth=3, should_stop=lambda: True)
        self.assertEqual((res["stop_reason"], res["truncated"]), ("user", True))
        res = unified_brute(enc, ["lemon"], depth=3, max_nodes=5)
        self.assertEqual((res["stop_reason"], res["truncated"]), ("nodes", True))
        res = unified_brute(enc, ["lemon"], depth=3, time_budget=1e-9)
        self.assertEqual((res["stop_reason"], res["truncated"]), ("time", True))


# --------------------------------------------------------------------------- #
class BruteRankingTest(unittest.TestCase):
    """analiz-3: doğru çözüm çöp adayların üstünde; eşit/yakın skorda kısa zincir önde."""

    def test_real_plaintext_is_first(self):
        res = unified_brute(b64(PANGRAM), [], depth=3, enabled=only("encoding", "shifts", "spiral"))
        self.assertEqual(finals(res)[0], PANGRAM)
        self.assertEqual(chain_of(res, PANGRAM), ["Base64"])

    def test_keyed_plaintext_is_first_and_soup_is_not_ranked(self):
        plain = "the private key is hidden in the last block of the puzzle"
        res = unified_brute(vig_enc(plain, "lemon"), ["lemon", "orange", "matrix"], depth=2,
                            enabled=only("classical", "shifts"))
        self.assertEqual(finals(res)[0], plain)
        self.assertLess(len(res["ranked"]), 20, "harf çorbası aday listesini şişirmemeli")

    def test_sorted_by_score_then_chain_length(self):
        res = unified_brute(vig_enc(SECRET, "lemon"), ["lemon", "orange"], depth=2)
        for which in ("ranked", "other"):
            keys = [(-sc, len(steps)) for sc, steps in res[which]]
            self.assertEqual(keys, sorted(keys), which)

    def test_longer_chain_scores_lower_for_the_same_quality(self):
        one = unified_brute(b64(PANGRAM), [], depth=1, enabled=only("encoding"))
        two = unified_brute(b64(b64(PANGRAM)), [], depth=2, enabled=only("encoding"))
        s1 = next(sc for sc, st in one["ranked"] if st[-1][2] == PANGRAM)
        s2 = next(sc for sc, st in two["ranked"] if st[-1][2] == PANGRAM)
        self.assertGreater(s1, s2)
        self.assertLess(s1 - s2, 0.05)


# --------------------------------------------------------------------------- #
class BruteVerifiedChainsTest(unittest.TestCase):
    """Doğrulanmış zincir türleri motorla bulunmaya devam eder (skor/arama değişikliklerine karşı)."""

    def test_beaufort_with_text_length_running_key(self):
        plain = HALF.replace(" ", "")
        key = ("dbbibfbhccbegacfhdaiecbfhgdabihcefgdbaichfegdabhcifebgdahcifb"
               "egdchaibfegdcbahifegcdbahfiegcdba")[:len(plain)]      # metin boyunda çalışan anahtar
        ct = BeaufortOp().run(plain, {"direction": "Encode", "key": key})
        res = unified_brute(ct, [key, "causality"], depth=2, enabled=only("classical", "shifts"))
        self.assertEqual(finals(res)[0], plain)
        self.assertEqual(chain_of(res, plain), ["Beaufort"])

    @unittest.skipUnless(_HAVE_CRYPTO, "pycryptodome yok")
    def test_nested_openssl_envelopes_with_sha256hex_passwords(self):
        plain = "the seed is planted and the private key is hidden in the last block"
        enc = plain
        for answer in ("causality", "matrixsumlist"):
            enc = OpenSSLAESOp().run(enc, {"direction": "Encrypt", "cipher": "aes-256-cbc", "md": "sha256",
                                           "password": hashlib.sha256(answer.encode()).hexdigest(),
                                           "in_fmt": "UTF-8", "out_fmt": "Base64"})
        res = unified_brute(enc, ["causality", "matrixsumlist"], depth=2, enabled=only("openssl"))
        self.assertEqual(finals(res), [plain])
        self.assertEqual(chain_of(res, plain), ["OpenSSL AES (enc -pass)"] * 2)


# --------------------------------------------------------------------------- #
class BruteSpiralTest(unittest.TestCase):
    """capraz-5: iki yön + tam dikdörtgen veren sütun sayıları."""

    PLAIN = "THEPRIVATEKEYISHIDDENINTHELASTBLOCKOFTHEPUZZLEANDYOUMUSTFINDITBEFOREDAWN"  # 72

    def encode(self, spin, cols):
        return SpiralOp().run(self.PLAIN, {"direction": "Encode", "spin": spin, "cols": cols, "pad": ""})

    def test_both_directions(self):
        self.assertEqual(len(self.PLAIN), 72)
        for spin in (CW, CCW):
            res = unified_brute(self.encode(spin, 0), [], depth=1, enabled=only("spiral"))
            with self.subTest(spin=spin):
                self.assertIn(self.PLAIN, finals(res))

    def test_divisor_column_counts(self):
        for spin in (CW, CCW):
            for cols in (6, 9, 12, 24):
                res = unified_brute(self.encode(spin, cols), [], depth=1, enabled=only("spiral"))
                with self.subTest(spin=spin, cols=cols):
                    self.assertIn(self.PLAIN, finals(res))

    def test_divisors(self):
        self.assertEqual(A._divisors(72), [2, 3, 4, 6, 8, 9, 12, 18, 24, 36])
        self.assertEqual(A._divisors(196), [2, 4, 7, 14, 28, 49, 98])
        for n in (0, 1, 2, 3, 73):
            self.assertEqual(A._divisors(n), [])

    def test_step_params_reproduce_the_result_with_the_spiral_tool(self):
        enc = self.encode(CCW, 9)
        res = unified_brute(enc, [], depth=1, enabled=only("spiral"))
        _name, params, out, *_spec = next(st for _sc, st in res["ranked"] if st[-1][2] == self.PLAIN)[-1]
        spin, cols = (part.split("=", 1)[1] for part in params.split(", "))
        again = SpiralOp().run(enc, {"direction": "Decode", "spin": spin, "cols": int(cols), "pad": ""})
        self.assertEqual(again, out)

    def test_step_records_direction_and_columns(self):
        enc = self.encode(CCW, 12)
        res = unified_brute(enc, [], depth=1, enabled=only("spiral"))
        steps = next(st for _sc, st in res["ranked"] if st[-1][2] == self.PLAIN)
        name, params, _out, *_spec = steps[-1]
        self.assertEqual(name, "Spiral kodlama")     # araç ağacındaki ad; yön parametrede
        self.assertIn(CCW, params)
        self.assertIn("12", params)
        self.assertNotEqual(params, "—")

    def test_spiral_inside_a_chain(self):
        enc = b64(self.encode(CCW, 8))
        res = unified_brute(enc, [], depth=2, enabled=only("encoding", "spiral"))
        self.assertIn(self.PLAIN, finals(res))

    def test_clockwise_square_default_still_found(self):
        plain = "MEETMEATTHEBRIDGEATNOONTOMORROWANDBRINGTHEKEYWITHYOU"
        enc = SpiralOp().run(plain, {"direction": "Encode", "cols": 0, "pad": ""})
        res = unified_brute(enc, [], depth=1, enabled=only("spiral"))
        self.assertIn(plain, finals(res))


# --------------------------------------------------------------------------- #
class BruteXorTest(unittest.TestCase):
    """analiz-5: XOR, Hex/Base64 kodlu şifreli metnin BAYT yorumuyla da denenir."""

    PLAIN = ("the private key is hidden in the last block of the puzzle and you must find it "
             "before dawn")

    def variants(self, key_bytes):
        ct = xor_bytes(self.PLAIN, key_bytes)
        return {"hex": ct.hex(), "base64": base64.b64encode(ct).decode("ascii")}

    def test_raw_text_keys(self):
        for key in ("lemon", "secretkey", "LEMON"):
            for fmt, enc in self.variants(key.encode()).items():
                res = unified_brute(enc, [key], depth=1, enabled=only("xor"))
                with self.subTest(key=key, fmt=fmt):
                    self.assertIn(self.PLAIN, finals(res))

    def test_hash_derived_keys(self):
        for algo in ("md5", "sha256"):
            kb = hashlib.new(algo, b"answer").digest()
            for fmt, enc in self.variants(kb).items():
                res = unified_brute(enc, ["answer"], depth=1, enabled=only("xor"))
                with self.subTest(algo=algo, fmt=fmt):
                    self.assertIn(self.PLAIN, finals(res))

    def test_found_with_all_families_enabled(self):
        enc = self.variants(hashlib.sha256(b"answer").digest())["hex"]
        res = unified_brute(enc, ["answer"], depth=1)
        self.assertIn(self.PLAIN, finals(res))

    def test_byte_forms(self):
        self.assertEqual(A._byte_forms("48 65 6c 6c 6f\n21"), [("Hex", "48656c6c6f21"), ("Base64", "48656c6c6f21")])
        self.assertEqual(A._byte_forms("SGVsbG8"), [("Base64", "SGVsbG8=")])
        self.assertEqual(A._byte_forms("SGVsbG8="), [("Base64", "SGVsbG8=")])
        for not_bytes in ("", "ab", "abcde", "çay içtim", "a=b=c=d=", "hello, world"):
            with self.subTest(text=not_bytes):
                self.assertEqual(A._byte_forms(not_bytes), [])

    def test_plain_text_xor_still_works(self):
        plain = self.PLAIN + "!"
        ct = xor_bytes(plain, b"LEMON").decode("latin-1")   # küçük ⊕ büyük harf: yazdırılabilir
        self.assertEqual(ct, ct.strip())
        res = unified_brute(ct, ["LEMON"], depth=1, enabled=only("xor"))
        self.assertIn(plain, finals(res))


# --------------------------------------------------------------------------- #
class BruteStopTest(unittest.TestCase):
    """analiz-4: durdurma, uzun adımların İÇİNDE de yoklanır."""

    LONG = (SECRET + " ") * 80          # ~7 KB

    @staticmethod
    def stopper(after):
        calls = {"n": 0}

        def stop():
            calls["n"] += 1
            return calls["n"] >= after
        return stop, calls

    def test_stop_inside_keyed_step(self):
        full = unified_brute(vig_enc(self.LONG, "lemon"), ["lemon"], depth=1, enabled=only("classical"))
        self.assertEqual(full["stop_reason"], "done")
        self.assertGreaterEqual(full["nodes"], 4)      # Vigenère, Beaufort, Autokey, Bifid, …
        # 1. yoklama anahtardan önce; 2. yoklama ancak anahtarlı adımın İÇİNDE gelebilir
        stop, calls = self.stopper(2)
        res = unified_brute(vig_enc(self.LONG, "lemon"), ["lemon"], depth=1, should_stop=stop,
                            enabled=only("classical"))
        self.assertGreaterEqual(calls["n"], 2, "anahtarlı adımın içinde yoklama yok")
        self.assertEqual(res["stop_reason"], "user")
        self.assertIs(res["truncated"], True)
        self.assertLess(res["nodes"], full["nodes"])

    def test_stop_inside_caesar_step(self):
        enc = caesar_enc(self.LONG, 3)
        # ilk 3 yoklama ROT13/Atbash/Caesar'dan önce; 4.'sü ancak Caesar döngüsünün içinde
        stop, calls = self.stopper(4)
        res = unified_brute(enc, [], depth=1, should_stop=stop, enabled=only("shifts"))
        self.assertGreaterEqual(calls["n"], 4, "Caesar döngüsünde yoklama yok")
        self.assertEqual(res["stop_reason"], "user")
        caesar = [r for n, r in res["sweep"] if n.startswith("Caesar")]
        self.assertEqual(caesar, [None], "yarıda kesilen Caesar sonuç vermemeli")

    def test_best_caesar_honours_should_stop(self):
        enc = caesar_enc(self.LONG, 3)
        self.assertEqual(_best_caesar(enc)[0], self.LONG)
        stop, calls = self.stopper(3)
        self.assertIsNone(_best_caesar(enc, stop)[0])
        self.assertEqual(calls["n"], 3)

    def test_scoring_is_interleaved_with_stop_polls(self):
        # Uzun metinde iki yoklama arasında en çok 2 skor hesabı olmalı (eskiden Caesar'da 25+,
        # tek anahtarın tüm şifrelerinde 8+ skor yoklamasız hesaplanıyordu).
        counts = {"score": 0}
        marks = []
        real = A._english_score

        def counting(text):
            counts["score"] += 1
            return real(text)

        def stop():
            marks.append(counts["score"])
            return False

        A._english_score = counting
        try:
            res = unified_brute(vig_enc(self.LONG, "lemon"), ["lemon"], depth=1, should_stop=stop)
        finally:
            A._english_score = real
        marks.append(counts["score"])
        self.assertEqual(res["stop_reason"], "done")
        self.assertGreater(counts["score"], 30)
        self.assertLessEqual(max(b - a for a, b in zip(marks, marks[1:])), 2)

    def test_small_inputs_are_unaffected(self):
        res = unified_brute(caesar_enc(PANGRAM, 3), ["lemon"], depth=1, should_stop=lambda: False)
        self.assertEqual(res["stop_reason"], "done")
        self.assertIn(PANGRAM, finals(res))


# --------------------------------------------------------------------------- #
class BruteShiftChainTest(unittest.TestCase):
    """analiz-7: kaydırma çıktısının üzerine kaydırma-olmayan anahtarsız çözücüler uygulanır."""

    # v1.38: kodlama ailesinin ek anahtarsız adımları (URL, Polybius, Bacon…) da anahtarsızdır
    from core.ops.brute_extra import KEYLESS_TOOL_NAMES
    KEYLESS = {n for n, _f in A.DECODERS} | {"Spiral kodlama"} | set(KEYLESS_TOOL_NAMES)
    #: v1.36'daki dokuz aile (v1.38 Transpozisyon/Bayt aileleri kendi testlerinde)
    OLD = ("encoding", "shifts", "spiral", "classical", "straddling", "xor", "aes", "openssl",
           "embedded")

    def test_rot13_then_base64(self):
        enc = rot13(b64(SECRET))
        res = unified_brute(enc, [], depth=2, enabled=only("encoding", "shifts"))
        self.assertIn(SECRET, finals(res))
        self.assertEqual(chain_of(res, SECRET), ["ROT13", "Base64"])
        self.assertIs(res["truncated"], False)

    def test_atbash_then_decoder_with_all_families(self):
        for enc in (atbash(b64(SECRET)), rot13(b64(SECRET))):
            res = unified_brute(enc, ["lemon"], depth=2)
            with self.subTest(enc=enc[:20]):
                self.assertIn(SECRET, finals(res))

    def test_base64_then_rot13_still_found(self):
        res = unified_brute(b64(rot13(SECRET)), [], depth=2, enabled=only("encoding", "shifts"))
        self.assertEqual(chain_of(res, SECRET), ["Base64", "ROT13"])

    def test_only_keyless_non_shift_steps_follow_a_shift(self):
        res = unified_brute(rot13(b64(SECRET)), ["lemon", "orange"], depth=3, max_nodes=40000,
                            enabled=only(*self.OLD))
        seen_after_shift = set()
        for which in ("ranked", "other"):
            for _sc, steps in res[which]:
                for prev, nxt in zip(steps, steps[1:]):
                    if prev[0] in SHIFT_NAMES:
                        seen_after_shift.add(nxt[0])
        self.assertTrue(seen_after_shift, "kaydırma çıktısı hiç genişletilmedi")
        self.assertFalse(seen_after_shift & SHIFT_NAMES, "kaydırma∘kaydırma denenmemeli")
        self.assertLessEqual(seen_after_shift, self.KEYLESS, "kaydırmadan sonra anahtarlı şifre")

    def test_text_reached_by_a_non_shift_path_is_fully_expanded(self):
        # Y = ROT13(girdi) önce kaydırmayla üretilir (kısıtlı genişletme); aynı Y, Vigenère('n')
        # ile de çıkar → bu kaydırma-olmayan yol Y'yi anahtarlı şifrelerle de genişletmeli.
        bifid = {"direction": "Encode", "key": "lemon", "period": 0}
        y = BifidOp().run("THEPRIVATEKEYISHIDDENINTHELASTBLOCKOFTHEPUZZLE", bifid)
        plain = BifidOp().run(y, dict(bifid, direction="Decode"))
        self.assertGreaterEqual(_english_score(plain), 0.6)
        res = unified_brute(rot13(y), ["n", "lemon"], depth=2, enabled=only("shifts", "classical"))
        self.assertIn(plain, finals(res))

    def test_keyless_tool_names_are_registered(self):
        from core.ops import build_registry
        reg = build_registry()
        for n in self.KEYLESS:
            with self.subTest(n=n):
                self.assertIsNotNone(reg.get(n))

    def test_shift_chain_does_not_depend_on_key_order(self):
        # caesar21 = Vigenère('i') ∘ ROT13 → çözüm: Vigenère[i] → ROT13 → Base64 (3 adım).
        # Y = ROT13(Vigenère[i](girdi)) 2. turda kaydırmayla üretilir (kısıtlı kayıt); son turda
        # aynı Y, Vigenère[f] ∘ Vigenère[i] ∘ Vigenère[i] ile de çıkar. Kısıtlı kaydın işlenmesi
        # frontier sırasına (dolayısıyla anahtar sırasına) bağlı olmamalı.
        plain = ((SECRET + " ") * 5).strip()        # Base64'ü > 512 karakter: anahtar havuzuna girmez
        enc = caesar_enc(b64(plain), 21)
        self.assertNotEqual(_best_caesar(enc, full=True)[2], 21, "ön koşul: Caesar tek adımda çözmemeli")
        found = []
        for keys in (["f", "i"], ["i", "f"]):
            res = unified_brute(enc, keys, depth=3, enabled=only("encoding", "shifts", "classical"))
            with self.subTest(keys=keys):
                self.assertEqual(res["stop_reason"], "done")
                self.assertIn(plain, finals(res))
            found.append((set(finals(res)), set(finals(res, "other"))))
        self.assertEqual(found[0], found[1], "sonuç kümesi anahtar sırasına göre değişmemeli")


# --------------------------------------------------------------------------- #
class BruteLastRoundTest(unittest.TestCase):
    """analiz-2: son turda bir daha kullanılmayacak düğüm/anahtar adayı biriktirilmez."""

    def test_last_round_outputs_do_not_enter_the_key_pool(self):
        res = unified_brute(b64("attack at dawn"), ["lemon"], depth=1)
        self.assertEqual(sorted(res["keys"]), ["lemon"])

    def test_earlier_round_outputs_still_become_keys(self):
        res = unified_brute(b64("attack at dawn"), ["lemon"], depth=2, enabled=only("encoding"))
        self.assertIn("attack at dawn", res["keys"])
        self.assertIn("lemon", res["keys"])


# --------------------------------------------------------------------------- #
class FoldUpperTest(unittest.TestCase):
    """analiz-14: harf sayımında ı/i ayrı kalır, 'ß' tek harf sayılır; negatif sıfır yazılmaz."""

    @staticmethod
    def counts(text):
        out = {}
        for line in FrequencyOp().run(text, {"mode": "Harf"}).splitlines():
            ch, rest = line.split(":", 1)
            out[ch.strip("'")] = (int(rest.split()[0]), rest.split()[1])
        return out

    def test_turkish_i_letters_stay_separate_and_eszett_is_one_letter(self):
        got = self.counts("ıiİI ßß")
        self.assertEqual({k: v[0] for k, v in got.items()}, {"I": 2, "İ": 2, "ß": 2})
        self.assertEqual({v[1] for v in got.values()}, {"(%33.33)"})      # payda 6 (8 değil)

    def test_turkish_sentence(self):
        text = "Ilık ılık ışıl ışıl bir İstanbul sabahı; kızıl kırmızı ışık"
        got = self.counts(text)
        self.assertEqual(got["I"][0], sum(text.count(c) for c in "ıI"))
        self.assertEqual(got["İ"][0], sum(text.count(c) for c in "iİ"))
        self.assertEqual(sum(v[0] for v in got.values()), sum(c.isalpha() for c in text))

    def test_text_without_turkish_markers_is_unchanged(self):
        self.assertEqual({k: v[0] for k, v in self.counts("Hello World, it is big").items()},
                         {"L": 3, "O": 2, "I": 3, "H": 1, "E": 1, "W": 1, "R": 1, "D": 1,
                          "T": 1, "S": 1, "B": 1, "G": 1})
        # ı/İ içermeyen metinde i → I (İngilizce katlama)
        self.assertEqual(self.counts("bir iki")["I"][0], 3)

    def test_fold_keeps_the_character_count(self):
        for text in ("ıiİI ßß", "ŉǰﬁß straße", "Hello", "", "çğöşü ÇĞÖŞÜ"):
            with self.subTest(text=text):
                self.assertEqual(len(A._fold_upper(text)), len(text))
        self.assertEqual(A._fold_upper("Hello çay"), "HELLO ÇAY")
        self.assertEqual(A._fold_upper("ılık iş"), "ILIK İŞ")

    def test_byte_mode_is_untouched(self):
        out = FrequencyOp().run("ıiİI", {"mode": "Bayt/karakter"})
        self.assertEqual(len(out.splitlines()), 4)

    def test_index_of_coincidence(self):
        self.assertTrue(ICOp().run("ıiıiıi", {}).startswith("IC = 0.40000"))
        self.assertTrue(ICOp().run("ßa", {}).startswith("IC = 0.00000"))
        self.assertTrue(ICOp().run("Hello World", {}).startswith("IC = 0.08889"))
        self.assertTrue(ICOp().run("aAaA", {}).startswith("IC = 1.00000"))

    def test_magic_profile_ic_uses_the_same_fold(self):
        prof = AutoAnalyzeOp()._analyze("ıiıiıi", {"depth": 1})["profile"]
        self.assertTrue(any("Index of Coincidence: 0.4000" in ln for ln in prof), prof)

    def test_entropy_has_no_negative_zero(self):
        for text in ("a", "aaaa"):
            out = EntropyOp().run(text, {})
            with self.subTest(text=text):
                self.assertTrue(out.startswith("Entropi = 0.0000 bit/karakter"), out)
                self.assertNotIn("-0.0", out)
        self.assertTrue(EntropyOp().run("ab", {}).startswith("Entropi = 1.0000"))
        prof = AutoAnalyzeOp()._analyze("aaaa", {"depth": 1})["profile"]
        self.assertFalse(any("-0.0" in ln for ln in prof), prof)


# --------------------------------------------------------------------------- #
class StepNamesTest(unittest.TestCase):
    """capraz-13: adım adları araç ağacındaki gerçek araç adlarıdır; varyant parametrededir."""

    @classmethod
    def setUpClass(cls):
        cls.reg = build_registry()
        cls.names = {op.name for op in cls.reg.all()}

    @staticmethod
    def tool_of(label):
        return label.split(" [", 1)[0]

    def test_decoder_names_are_tool_names(self):
        self.assertEqual([n for n, _f in A.DECODERS if n not in self.names], [])
        self.assertLessEqual(A._SHIFTS, {n for n, _f in A.DECODERS})

    def test_brute_step_names_are_tool_names(self):
        digits = "31415926535897932384626433832795"
        hex64 = hashlib.sha256(b"x").hexdigest()
        runs = [(vig_enc(SECRET, "lemon"), ["lemon", "31415", "QWERTYUIOPASDFGHJKLZXCVBNM"]),
                (digits, ["lemon"]), (hex64, ["lemon", "0123456789abcdef"]),
                (b64(PANGRAM), ["lemon"])]
        if _HAVE_CRYPTO:
            runs.append((OpenSSLAESOp().run(PANGRAM, {
                "direction": "Encrypt", "cipher": "aes-256-cbc", "md": "sha256",
                "password": "lemon", "in_fmt": "UTF-8", "out_fmt": "Base64"}), ["lemon"]))
        used = set()
        for text, keys in runs:
            res = unified_brute(text, keys, depth=2, max_nodes=3000)
            used |= {self.tool_of(label) for label, _r in res["sweep"]}
            for which in ("ranked", "other"):
                used |= {st[0] for _sc, steps in res[which] for st in steps}
        self.assertEqual(sorted(used - self.names), [])
        expect = {"Base64", "Caesar / ROT-N", "Spiral kodlama", "Vigenère", "Sütun transpozisyonu",
                  "Gronsfeld", "Basit yerine koyma", "Straddling checkerboard", "XOR (anahtarlı)"}
        if _HAVE_CRYPTO:
            expect |= {"AES", "OpenSSL AES (enc -pass)"}
        self.assertLessEqual(expect, used)

    def test_magic_step_names_are_tool_names(self):
        used = set()
        for text in ("Uryyb%20Jbeyq", b64(rot13(SECRET)), "abababaaabbabaaaabbaabab"):
            st = magic(text)
            used |= {self.tool_of(label) for label, _r in st["sweep"]}
            for which in ("ranked", "other"):
                used |= {step[0] for _sc, steps in st.get(which, []) for step in steps}
        self.assertEqual(sorted(used - self.names), [])
        self.assertIn("URL kodlama", used)

    def test_sweep_labels_are_unique(self):
        for sweep in (magic(b64(PANGRAM))["sweep"],
                      unified_brute(b64(PANGRAM), ["lemon"], depth=1)["sweep"]):
            labels = [label for label, _r in sweep]
            self.assertEqual(len(labels), len(set(labels)), labels)

    def test_caesar_step_records_the_shift(self):
        tool = self.reg.get("Caesar / ROT-N")
        for k in (3, 7, 21):
            enc = caesar_enc(PANGRAM + " – çay", k)
            plain = PANGRAM + " – çay"
            for res in (unified_brute(enc, [], depth=1, enabled=only("shifts")), magic(enc, 1)):
                name, params, out, *_spec = next(st for _sc, st in res["ranked"] if st[-1][2] == plain)[-1]
                with self.subTest(k=k):
                    self.assertEqual((name, params), ("Caesar / ROT-N", f"kaydırma={k}"))
                    self.assertEqual(tool.run(enc, {"direction": "Decode", "shift": k}), out)

    def test_caesar_shift_of(self):
        self.assertEqual(A._caesar_shift_of("Wkh", "The"), 3)
        self.assertEqual(A._caesar_shift_of("çç a", "çç n"), 13)
        self.assertEqual(A._caesar_shift_of("123 çğ", "123 çğ"), 0)

    def test_variants_move_to_the_parameter(self):
        plain = "the seed is planted?? and >>> it grows"
        enc = base64.urlsafe_b64encode(plain.encode()).decode()
        self.assertTrue("-" in enc or "_" in enc)
        res = unified_brute(enc, [], depth=1, enabled=only("encoding"))
        name, params, out, *_spec = next(st for _sc, st in res["ranked"] if st[-1][2] == plain)[-1]
        self.assertEqual(name, "Base64")
        self.assertIn("URL", params)
        self.assertEqual(self.reg.get("Base64").run(enc, {"direction": "Decode", "urlsafe": True}), out)

        enc = base64.b85encode(PANGRAM.encode()).decode()
        res = unified_brute(enc, [], depth=1, enabled=only("encoding"))
        name, params, out, *_spec = next(st for _sc, st in res["ranked"] if st[-1][2] == PANGRAM)[-1]
        self.assertEqual(name, "ASCII85 / Base85")
        self.assertIn("Base85 (b85)", params)
        self.assertEqual(self.reg.get(name).run(enc, {"direction": "Decode", "variant": "Base85 (b85)"}), out)

    def test_verified_ab_binary_answer_keeps_working_under_the_tool_name(self):
        bits = "".join(format(ord(c), "08b") for c in "matrixsumlist")
        enc = bits.replace("0", "a").replace("1", "b")
        res = unified_brute(enc, [], depth=1, enabled=only("encoding"))
        self.assertEqual(chain_of(res, "matrixsumlist"), ["İki sembollü ikili (a/b → metin)"])


# --------------------------------------------------------------------------- #
class MagicBudgetTest(unittest.TestCase):
    """analiz-9: ilk tur yeniden kullanılır, bütçe ilk turu da kapsar; Magic'te Caesar metne
    yayılmış bir örnekle seçilir, Tam Brute-Force'ta tüm metin skorlanır."""

    @staticmethod
    def mixed_text():
        """Hex başlık/son + ortada Base64 bloğu: metnin başı, ortası ve sonu harf-metni DEĞİL."""
        rng = random.Random(1)

        def hexs(k):
            return "".join(rng.choice("0123456789abcdef") for _ in range(k))

        blob = base64.b64encode(bytes(rng.randrange(256) for _ in range(3000))).decode("ascii")
        body = (SECRET + ". ") * 60
        return "\n".join((hexs(3000), body, blob, body, hexs(3000)))       # ~21 KB

    @staticmethod
    def gap_text():
        """İngilizce yalnız örnek dilimlerinin ARASINDA: örnek hiç İngilizce içermez."""
        filler = "zqxj kvwp " * 13                              # 130 karakter (dilim boyu 127)
        block = filler + ((SECRET + " ") * 10)[:870]            # 1000 karakter
        return block * 31 + filler[:127]                        # dilimler 0, 1000, 2000… da başlar

    def test_each_decoder_runs_once_on_the_input(self):
        text = b64(PANGRAM)
        calls = Counter()

        def wrap(name, fn):
            def run(t):
                if t == text:
                    calls[name] += 1
                return fn(t)
            return run

        old = A.DECODERS
        A.DECODERS = [(n, wrap(i, f)) for i, (n, f) in enumerate(old)]
        try:
            st = magic(text)
        finally:
            A.DECODERS = old
        self.assertEqual(sorted(calls.values()), [1] * len(old))
        self.assertEqual(len(st["sweep"]), len(old))
        self.assertEqual(st["ranked"][0][1][-1][2], PANGRAM)

    def test_budget_covers_the_first_pass(self):
        op = AutoAnalyzeOp()
        st = op._analyze(b64(PANGRAM), {"depth": 3, "time_budget": -1.0})   # bütçe baştan dolu
        self.assertEqual(st["sweep"], [])
        self.assertEqual(st["ranked"], [])
        self.assertTrue(any("⚠" in ln for ln in st["profile"]), st["profile"])
        st = op._analyze(b64(PANGRAM), {"depth": 3, "time_budget": 60, "max_nodes": 5})
        self.assertEqual(len(st["sweep"]), 5)
        self.assertTrue(any("(5 düğüm)" in ln for ln in st["profile"]), st["profile"])
        # bütçe yeterliyken uyarı yok, ilk tur tam
        st = magic(b64(PANGRAM))
        self.assertEqual(len(st["sweep"]), len(A.DECODERS))
        self.assertFalse(any("⚠" in ln for ln in st["profile"]))

    def test_long_caesar_choice_scores_a_sample_only(self):
        plain = (SECRET + " ") * 600           # ~53 KB
        enc = caesar_enc(plain, 11)
        sizes = []
        real = A._english_score

        def spy(text):
            sizes.append(len(text))
            return real(text)

        A._english_score = spy
        try:
            dec, _sc, shift = _best_caesar(enc)
        finally:
            A._english_score = real
        self.assertEqual((dec, shift), (plain, 11))
        self.assertEqual(len(sizes), 25)
        self.assertLessEqual(max(sizes), A._CAESAR_SAMPLE + 2)

    def test_caesar_sample_covers_start_middle_and_end(self):
        # baştaki harf yığını hiçbir kaydırmayla İngilizce olmaz; karar orta/son dilimden gelmeli
        plain = "zq" * 3000 + (SECRET + " ") * 100
        dec, _sc, shift = _best_caesar(caesar_enc(plain, 5))
        self.assertEqual((dec, shift), (plain, 5))
        self.assertEqual(A._caesar_sample("abc"), "abc")
        long = "a" * 5000 + "b" * 5000 + "c" * 5000
        sample = A._caesar_sample(long)
        self.assertLessEqual(len(sample), A._CAESAR_SAMPLE + 2)
        self.assertEqual({c for c in sample if c.isalpha()}, {"a", "b", "c"})

    def test_caesar_sample_is_many_small_slices_spread_evenly(self):
        text = "".join(chr(0x4e00 + i) for i in range(50000))      # her karakter farklı
        parts = A._caesar_sample(text).split(" ")
        self.assertGreaterEqual(len(parts), 16)
        self.assertEqual(len({len(p) for p in parts}), 1)
        k = len(parts[0])
        starts = [text.index(p) for p in parts]
        self.assertTrue(all(text[a:a + k] == p for a, p in zip(starts, parts)))
        self.assertEqual((starts[0], starts[-1]), (0, len(text) - k))
        gaps = [b - a for a, b in zip(starts, starts[1:])]
        self.assertLessEqual(max(gaps) - min(gaps), 1, "dilimler eşit aralıklı değil")

    def test_sampled_choice_survives_non_text_start_middle_and_end(self):
        # Baş/orta/son 3 büyük dilimle seçim burada yanlış kaydırma veriyordu (hex + Base64 bloğu).
        plain = self.mixed_text()
        self.assertGreater(len(plain), 4 * A._CAESAR_SAMPLE)
        dec, _sc, shift = _best_caesar(caesar_enc(plain, 9))
        self.assertEqual((shift, dec == plain), (9, True))
        filler = "zqxj kvwp " * 1000
        body = (SECRET + ". ") * 200
        plain = filler + body + filler + body + filler             # ~66 KB
        dec, _sc, shift = _best_caesar(caesar_enc(plain, 9))
        self.assertEqual((shift, dec == plain), (9, True))

    def test_magic_decodes_long_caesar_with_non_text_parts(self):
        plain = self.mixed_text()
        st = AutoAnalyzeOp()._analyze(caesar_enc(plain, 9), {"depth": 1, "time_budget": 60})
        self.assertIn(plain, [steps[-1][2] for _sc, steps in st["ranked"]])

    def test_brute_force_finds_long_caesar_with_non_text_parts(self):
        # Tam Brute-Force'ta (bütçesiz motor) sessiz yanlış-negatif: örnek yanlış kaydırma seçince
        # düz metin ne ranked ne other'da çıkıyordu.
        plain = self.mixed_text()
        res = unified_brute(caesar_enc(plain, 9), [], depth=1, enabled=only("shifts"))
        self.assertEqual(res["stop_reason"], "done")
        self.assertIn(plain, finals(res) + finals(res, "other"))
        step = next(st[-1] for _sc, st in res["ranked"] + res["other"] if st[-1][2] == plain)
        self.assertEqual(step[:2], ("Caesar / ROT-N", "kaydırma=9"))

    def test_brute_force_scores_the_whole_text_not_a_sample(self):
        # Örnek ne kadar yayılırsa yayılsın bir sezgidir: İngilizce yalnız dilimlerin arasında
        # kalırsa yanılır. Tam Brute-Force örnek kullanmaz.
        plain = self.gap_text()
        enc = caesar_enc(plain, 9)
        self.assertNotIn("secret", A._caesar_sample(plain))
        self.assertNotEqual(_best_caesar(enc)[2], 9, "ön koşul: örnek burada yanılmalı")
        self.assertEqual(_best_caesar(enc, full=True)[2], 9)
        sizes = []
        real = A._english_score

        def spy(text):
            sizes.append(len(text))
            return real(text)

        A._english_score = spy
        try:
            res = unified_brute(enc, [], depth=1, enabled=only("shifts"))
        finally:
            A._english_score = real
        self.assertIn(plain, finals(res) + finals(res, "other"))
        self.assertGreaterEqual(sizes.count(len(enc)), 25, "25 kaydırmanın her biri tüm metni skorlamalı")

    def test_full_scoring_still_polls_between_shifts(self):
        enc = caesar_enc(self.gap_text(), 9)
        calls = []

        def stop():
            calls.append(1)
            return len(calls) >= 3

        self.assertIsNone(_best_caesar(enc, stop, full=True)[0])
        self.assertEqual(len(calls), 3)

    def test_short_text_caesar_is_scored_in_full(self):
        dec, score, shift = _best_caesar(caesar_enc(PANGRAM, 3))
        self.assertEqual((dec, shift), (PANGRAM, 3))
        self.assertEqual(score, _english_score(PANGRAM))


# --------------------------------------------------------------------------- #
class MagicDeadCodeTest(unittest.TestCase):
    """analiz-12 / capraz-9: Magic'in erişilemeyen anahtarlı/parametrik brute bölümü yok."""

    def test_hidden_brute_flag_has_no_effect(self):
        enc = vig_enc(SECRET, "LEMON")
        op = AutoAnalyzeOp()
        plain = op._analyze(enc, {"depth": 2, "time_budget": 60})
        hidden = op._analyze(enc, {"depth": 2, "time_budget": 60, "brute": True,
                                   "intensive": False, "top": 1})
        self.assertEqual(hidden["brute"], [])
        self.assertIsNone(hidden["top"])
        self.assertEqual(hidden["ranked"], plain["ranked"])
        self.assertEqual(hidden["sweep"], plain["sweep"])
        self.assertNotIn(SECRET, finals(hidden))
        # v1.30: `key` artık etkili (hafif anahtarlı katman); ilk tur (sweep) değişmez
        keyed = op._analyze(enc, {"depth": 2, "time_budget": 60, "key": "LEMON"})
        self.assertEqual(keyed["sweep"], plain["sweep"])
        self.assertEqual(finals(keyed)[0].upper().replace(" ", ""), SECRET.upper().replace(" ", ""))

    def test_result_keys_are_kept(self):
        for st in (magic(b64(PANGRAM)), AutoAnalyzeOp()._analyze("   ", {"depth": 3})):
            for k in ("empty", "profile", "note", "ranked", "brute", "top", "input", "sweep"):
                self.assertIn(k, st)

    def test_text_output_does_not_point_to_a_missing_section(self):
        op = AutoAnalyzeOp()
        out = op.run("ğ ü ş", {"depth": 1})
        self.assertIn("(anlamlı bir kod çözme bulunamadı)", out)
        self.assertNotIn("brute-force bölümüne", out)
        self.assertNotIn("BRUTE-FORCE DENEMELERİ", op.run(vig_enc(SECRET, "LEMON"), {"depth": 1}))
        out = op.run(b64(PANGRAM), {"depth": 1})
        self.assertIn(PANGRAM, out)
        self.assertIn("=== İLK TUR", out)

    def test_params_and_description_match_the_behaviour(self):
        op = AutoAnalyzeOp()
        # v1.30: anahtar alanı (genel anahtarla bağlı) ve anahtarlı katmanın kaynağı
        self.assertEqual([p.name for p in op.params()],
                         ["depth", "key", "key_sources", "time_budget", "max_nodes", "leaf_nodes",
                          "leaf_k", "top_n", "deep_steps"])
        # bütçe ve sınırlar katlanmış "Gelişmiş" bölümünde; derinlik ve anahtar her zaman görünür
        self.assertEqual([p.name for p in op.params() if not p.advanced], ["depth", "key", "key_sources"])
        self.assertIn("Tam Brute-Force", op.description)
        self.assertIn("Anahtarlı", op.description)
        self.assertNotIn("denenmez", op.description)


# --------------------------------------------------------------------------- #
class BruteStopTextTest(unittest.TestCase):
    """analiz-13: durma nedeni metinlerde de ayırt edilir ('bellek sınırı' denmez)."""

    ENC = b64(b64(PANGRAM))

    def run_with(self, **kw):
        lines = []
        res = unified_brute(self.ENC, ["lemon"], depth=3, emit=lines.append, **kw)
        return res, lines, "\n".join(res["profile"])

    def test_user_stop_is_not_reported_as_a_memory_limit(self):
        res, lines, prof = self.run_with(should_stop=lambda: True)
        self.assertEqual(res["stop_reason"], "user")
        self.assertIn("kullanıcı durdurdu", prof)
        for text in (prof, "\n".join(lines)):
            self.assertNotIn("ellek", text)
            self.assertNotIn("Durdur'a bas", text)
        self.assertFalse(any(ln.startswith("⚠") for ln in lines), lines)

    def test_node_limit_text(self):
        res, lines, prof = self.run_with(max_nodes=5)
        self.assertEqual(res["stop_reason"], "nodes")
        self.assertIn("düğüm sınırı", prof)
        self.assertNotIn("ellek", prof + "\n".join(lines))
        self.assertTrue(any(ln.startswith("⚠ Düğüm sınırına ulaşıldı (5 düğüm)") for ln in lines), lines[-3:])

    def test_time_budget_text(self):
        res, lines, prof = self.run_with(time_budget=1e-9)
        self.assertEqual(res["stop_reason"], "time")
        self.assertIn("süre bütçesi", prof)
        self.assertNotIn("ellek", prof + "\n".join(lines))
        self.assertTrue(any(ln.startswith("⚠ Süre bütçesi doldu") for ln in lines), lines[-3:])

    def test_complete_run_has_no_stop_text(self):
        lines = []
        res = unified_brute(b64(PANGRAM), [], depth=1, enabled=only("encoding"), emit=lines.append)
        self.assertEqual(res["stop_reason"], "done")
        self.assertRegex(res["profile"][1], r"^Taranan düğüm: \d+$")
        self.assertFalse(any(ln.startswith("⚠") for ln in lines))

    def test_reported_depth_is_the_number_of_rounds_run(self):
        self.assertEqual(unified_brute(b64(PANGRAM), [], depth=0, enabled=only("encoding"))["depth"], 1)
        self.assertEqual(unified_brute(b64(PANGRAM), [], depth=2, enabled=only("encoding"))["depth"], 2)

    def test_empty_input_runs_nothing(self):
        for text in ("", "   \n", None):
            res = unified_brute(text, ["LEMON"], depth=2)
            with self.subTest(text=text):
                self.assertEqual((res["nodes"], res["sweep"], res["ranked"], res["other"]), (0, [], [], []))
                self.assertEqual((res["stop_reason"], res["truncated"], res["input"]), ("done", False, ""))
                self.assertEqual(res["keys"], ["LEMON"])

    def test_empty_decoder_output_is_not_counted_as_applied(self):
        old = A.DECODERS
        A.DECODERS = [("Base64", lambda t: "")]
        try:
            res = unified_brute("abcd", [], depth=1, enabled=only("encoding"))
        finally:
            A.DECODERS = old
        self.assertEqual(res["sweep"], [("Base64", None)])


# --------------------------------------------------------------------------- #
class StepSpecsTest(unittest.TestCase):
    """UX planı Aşama 8b 'Adım kaydı': adımın isteğe bağlı dördüncü öğesi {"op", "values"}.

    Doğruluk ölçütü: registry.get(op).run(önceki_metin, values) == adımın sonucu (ilk adımda önceki
    metin sonuç sözlüğündeki "input")."""

    KEY = "LEMON"

    @classmethod
    def setUpClass(cls):
        cls.reg = build_registry()

    def check_all(self, res):
        """Tüm adayların tüm kayıtlarını doğrular; kayıt sayısını ve araç adlarını döndürür."""
        n, ops = 0, set()
        for which in ("ranked", "other"):
            for _sc, steps in res.get(which, []):
                prev = res["input"]
                for step in steps:
                    self.assertIn(len(step), (3, 4))
                    if len(step) == 4:
                        spec = step[3]
                        self.assertEqual(set(spec), {"op", "values"})
                        op = self.reg.get(spec["op"])
                        self.assertIsNotNone(op, spec["op"])
                        # TAM parametre sözlüğü: aracın her parametresi var
                        self.assertLessEqual({p.name for p in op.params()}, set(spec["values"]))
                        self.assertEqual(op.run(prev, spec["values"]), step[2],
                                         f"{step[0]} [{step[1]}]")
                        n += 1
                        ops.add(spec["op"])
                    prev = step[2]
        return n, ops

    @staticmethod
    def plain_steps(res):
        """Kayıtsız karşılaştırma için (skor, [(algo, parametre, sonuç), …])."""
        return {w: [(sc, [tuple(st[:3]) for st in steps]) for sc, steps in res[w]]
                for w in ("ranked", "other") if w in res}

    def test_default_steps_follow_the_module_switch(self):
        # Varsayılan biçim STEP_SPECS'i izler: kapalıyken hep üçlü, açıkken kayıtlı adımlar dörtlü.
        # (Açmanın arayüz için güvenli olduğunu StepSpecsConsumerTest denetler.)
        res = unified_brute(vig_enc(PANGRAM, self.KEY), [self.KEY], depth=1)
        st = magic(b64(PANGRAM))
        self.assertTrue(res["ranked"])
        lens = {len(x) for w in ("ranked", "other") for _sc, steps in res[w] for x in steps}
        lens |= {len(x) for _sc, steps in st["ranked"] for x in steps}
        if A.STEP_SPECS:
            self.assertIn(4, lens)
        else:
            self.assertEqual(lens, {3})

    def test_brute_specs_reproduce_every_result(self):
        inputs = [vig_enc(PANGRAM, self.KEY), b64(rot13(PANGRAM)), b64(PANGRAM.encode().hex()),
                  caesar_enc(PANGRAM, 7), " ".join(format(b, "08b") for b in PANGRAM.encode())]
        seen = set()
        for text in inputs:
            with self.subTest(text=text[:20]):
                res = unified_brute(text, [self.KEY], depth=2, specs=True)
                n, ops = self.check_all(res)
                self.assertGreater(n, 0)
                seen |= ops
        self.assertLessEqual({"Vigenère", "Beaufort", "Bifid", "Four-square", "Base64",
                              "Base16 / Hex", "ROT13", "Caesar / ROT-N", "Spiral kodlama",
                              "XOR (anahtarlı)", "İkili (Binary)"}, seen)

    def test_caesar_spec_carries_the_found_shift(self):
        res = unified_brute(caesar_enc(PANGRAM, 7), [], depth=1, enabled=only("shifts"), specs=True)
        step = next(st for _sc, st in res["ranked"] if st[-1][2] == PANGRAM)[-1]
        self.assertEqual(step[3], {"op": "Caesar / ROT-N",
                                   "values": {"direction": "Decode", "shift": 7}})

    def test_keyed_spec_has_the_full_key_and_all_parameters(self):
        res = unified_brute(vig_enc(PANGRAM, self.KEY), [self.KEY], depth=1,
                            enabled=only("classical"), specs=True)
        step = next(st for _sc, st in res["ranked"] if st[-1][2] == PANGRAM)[-1]
        self.assertEqual(step[3], {"op": "Vigenère", "values": {"direction": "Decode", "key": self.KEY}})

    def test_four_square_spec_fills_both_keys(self):
        res = unified_brute(vig_enc(PANGRAM, self.KEY), [self.KEY], depth=1,
                            enabled=only("classical"), specs=True)
        specs = [st[-1][3] for w in ("ranked", "other") for _sc, st in res[w]
                 if st[-1][0] == "Four-square"]
        self.assertTrue(specs)
        self.assertEqual(specs[0]["values"], {"direction": "Decode", "key1": self.KEY, "key2": self.KEY})

    @unittest.skipUnless(_HAVE_CRYPTO, "pycryptodome yok")
    def test_aes_and_openssl_specs(self):
        from core.ops.modern import AESOp
        aes_ct = AESOp().run(PANGRAM, {"direction": "Encrypt", "key": "yellowsubmarine!",
                                       "key_fmt": "UTF-8", "mode": "ECB", "iv": "", "iv_fmt": "Hex",
                                       "padding": True, "in_fmt": "UTF-8", "out_fmt": "Base64"})
        res = unified_brute(aes_ct, ["yellowsubmarine!"], depth=1, enabled=only("aes"), specs=True)
        self.check_all(res)
        step = next(st for _sc, st in res["ranked"] if st[-1][2] == PANGRAM)[-1]
        self.assertEqual(step[3]["op"], "AES")
        self.assertIs(step[3]["values"]["strict_pad"], False)       # run()'ın eksik anahtar davranışı
        osl_ct = OpenSSLAESOp().run(PANGRAM, {"direction": "Encrypt", "cipher": "aes-256-cbc",
                                              "md": "sha256", "in_fmt": "UTF-8", "out_fmt": "Base64",
                                              "password": hashlib.sha256(b"LEMON").hexdigest()})
        res = unified_brute(osl_ct, ["LEMON"], depth=1, enabled=only("openssl"), specs=True)
        self.check_all(res)
        step = next(st for _sc, st in res["ranked"] if st[-1][2] == PANGRAM)[-1]
        self.assertEqual(step[3]["op"], "OpenSSL AES (enc -pass)")
        self.assertEqual(step[3]["values"]["password"], hashlib.sha256(b"LEMON").hexdigest())

    @unittest.skipUnless(_HAVE_CRYPTO, "pycryptodome yok")
    def test_iv_prefixed_aes_step_has_a_spec(self):
        # v1.38: AES aracının 'IV/nonce girdinin başında' seçeneğiyle bu adım artık TEK araç
        # adımıdır (önceden kayıtsızdı)
        from Crypto.Cipher import AES as _AES
        from Crypto.Util.Padding import pad as _pad
        key = hashlib.sha256(b"LEMON").digest()
        iv = bytes(range(16))
        ct = iv + _AES.new(key, _AES.MODE_CBC, iv).encrypt(_pad(PANGRAM.encode(), 16))
        res = unified_brute(base64.b64encode(ct).decode(), ["LEMON"], depth=1,
                            enabled=only("aes"), specs=True)
        step = next(st for _sc, st in res["ranked"] if st[-1][2] == PANGRAM)[-1]
        self.assertIn("IV=ön16", step[1])
        self.assertEqual(len(step), 4)
        self.assertEqual(step[3]["op"], "AES")
        self.assertIs(step[3]["values"]["iv_prefix"], True)
        self.check_all(res)

    def test_xor_byte_form_specs_are_verified(self):
        ct = xor_bytes(PANGRAM, b"LEMON")
        for enc in (ct.hex(), base64.b64encode(ct).decode()):
            with self.subTest(enc=enc[:10]):
                res = unified_brute(enc, ["LEMON"], depth=1, enabled=only("xor"), specs=True)
                self.check_all(res)
                step = next(st for _sc, st in res["ranked"] if st[-1][2] == PANGRAM)[-1]
                self.assertEqual(step[3]["op"], "XOR (anahtarlı)")

    def test_specs_do_not_change_ranking_scores_or_steps(self):
        for text in (b64(PANGRAM), vig_enc(PANGRAM, self.KEY)):
            with self.subTest(text=text[:20]):
                off = unified_brute(text, [self.KEY], depth=2)
                on = unified_brute(text, [self.KEY], depth=2, specs=True)
                self.assertEqual(self.plain_steps(off), self.plain_steps(on))
                self.assertEqual(off["sweep"], on["sweep"])
                self.assertEqual(off["nodes"], on["nodes"])

    def test_module_switch_turns_specs_on(self):
        old = A.STEP_SPECS
        A.STEP_SPECS = True
        try:
            res = unified_brute(b64(PANGRAM), [], depth=1, enabled=only("encoding"))
            st = AutoAnalyzeOp()._analyze(b64(PANGRAM), {"depth": 2, "time_budget": 60})
            off = unified_brute(b64(PANGRAM), [], depth=1, enabled=only("encoding"), specs=False)
        finally:
            A.STEP_SPECS = old
        self.assertEqual(len(next(s for _sc, s in res["ranked"] if s[-1][2] == PANGRAM)[-1]), 4)
        self.assertEqual(len(next(s for _sc, s in st["ranked"] if s[-1][2] == PANGRAM)[-1]), 4)
        self.assertTrue(all(len(x) == 3 for _sc, s in off["ranked"] for x in s))

    def test_magic_specs_reproduce_and_base64_is_a_real_step(self):
        for text in (b64(PANGRAM), b64(b64(PANGRAM)), rot13(PANGRAM), b64(PANGRAM.encode().hex()),
                     "attack%20at%20dawn", ".... . .-.. .-.. --- / .-- --- .-. .-.. -.."):
            with self.subTest(text=text[:20]):
                st = AutoAnalyzeOp()._analyze(text, {"depth": 3, "time_budget": 60, "specs": True})
                self.check_all(st)
        st = AutoAnalyzeOp()._analyze(b64(PANGRAM), {"depth": 3, "time_budget": 60, "specs": True})
        steps = next(s for _sc, s in st["ranked"] if s[-1][2] == PANGRAM)
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0][3], {"op": "Base64", "values": {"direction": "Decode", "urlsafe": False,
                                                                  "in_fmt": "UTF-8", "out_fmt": "UTF-8"}})
        url = AutoAnalyzeOp()._analyze("attack%20at%20dawn", {"depth": 1, "time_budget": 60, "specs": True})
        step = next(s for _sc, s in url["ranked"] if s[-1][2] == "attack at dawn")[-1]
        self.assertEqual(step[3]["op"], "URL kodlama")

    def test_magic_text_report_accepts_specs(self):
        op = AutoAnalyzeOp()
        plain = op.run(b64(PANGRAM), {"depth": 2, "time_budget": 60})
        with_specs = op.run(b64(PANGRAM), {"depth": 2, "time_budget": 60, "specs": True})
        self.assertEqual(plain, with_specs)
        self.assertIn("1. Base64 → " + PANGRAM, with_specs)

    def test_unverifiable_decoder_step_stays_a_triple(self):
        # çözücü ile araç ayrışırsa (burada: araç başka sonuç verir) kayıt eklenmez
        from core.ops.encoding import Base64Op
        old = Base64Op.run
        Base64Op.run = lambda self, data, p: "farklı"
        A._DECODER_OPS = None
        try:
            res = unified_brute(b64(PANGRAM), [], depth=1, enabled=only("encoding"), specs=True)
        finally:
            Base64Op.run = old
            A._DECODER_OPS = None
        step = next(st for _sc, st in res["ranked"] if st[-1][2] == PANGRAM)[-1]
        self.assertEqual(len(step), 3)

    def test_long_key_is_written_in_full(self):
        key = ("yellowsubmarine" * 7)[:91]
        res = unified_brute(vig_enc(PANGRAM, key), [key], depth=1, enabled=only("classical", "xor"),
                            specs=True)
        step = next(st for _sc, st in res["ranked"] if st[-1][2] == PANGRAM)[-1]
        self.assertEqual(step[1], f"anahtar={key}")
        self.assertEqual(step[3]["values"]["key"], key)
        params = [st[1] for w in ("ranked", "other") for _sc, s in res[w] for st in s]
        params += [label for label, _r in res["sweep"]]
        self.assertFalse(any("…" in p for p in params))
        self.assertTrue(any(f"md5({key}) [hex]" in p for p in params))

    def test_full_records_are_built_once_per_tool_and_parameters(self):
        # Bellek: TAM parametre sözlüğü (_op_values) adım başına değil, aramada aynı araç +
        # parametre başına BİR kez kurulur; o adımlar aynı kayıt sözlüğünü paylaşır.
        calls, made = [], []
        real_values, real_make = A._op_values, A._make_step

        def spy_values(op, kw):
            calls.append(op.name)
            return real_values(op, kw)

        def spy_make(name, params, out, spec, src, cache=None):
            if spec is not None:
                made.append(name)
            return real_make(name, params, out, spec, src, cache)

        A._op_values, A._make_step = spy_values, spy_make
        try:
            res = unified_brute(b64(vig_enc(PANGRAM, self.KEY)), [self.KEY, "yellowsubmarine"],
                                depth=2, specs=True)
        finally:
            A._op_values, A._make_step = real_values, real_make
        recs = [st[3] for w in ("ranked", "other") for _sc, s in res[w] for st in s if len(st) == 4]
        self.assertGreater(len(recs), 100)
        self.assertLess(len(calls) * 20, len(made))     # adım başına değil, araç + parametre başına
        self.assertLess(len({id(r) for r in recs}) * 20, len(recs))
        content = {}
        for r in {id(r): r for r in recs}.values():     # aynı içerikli iki ayrı sözlük yok
            k = (r["op"], tuple(sorted(r["values"].items(), key=lambda kv: kv[0])))
            self.assertNotIn(k, content)
            content[k] = r
        self.check_all(res)

    def test_step_records_are_shared_per_search_not_across_searches(self):
        from core.ops.classical import VigenereOp
        op, cache = VigenereOp(), {}
        kw = {"direction": "Decode", "key": self.KEY}
        a = A._make_step("Vigenère", "p", "x", (op, dict(kw), True), "s", cache)
        b = A._make_step("Vigenère", "p", "y", (op, dict(kw), True), "t", cache)
        c = A._make_step("Vigenère", "p", "y", (op, dict(kw, key="ORANGE"), True), "t", cache)
        self.assertIs(a[3], b[3])
        self.assertIsNot(a[3], c[3])
        self.assertEqual(c[3]["values"]["key"], "ORANGE")
        d = A._make_step("Vigenère", "p", "x", (op, dict(kw), True), "s")     # önbelleksiz
        self.assertEqual(d[3], a[3])
        self.assertIsNot(d[3], a[3])
        self.assertEqual(A._make_step("a", "—", "b", None, "x", cache), ("a", "—", "b"))
        # iki ayrı arama kayıt sözlüğü paylaşmaz (birinin tüketicisi ötekini etkileyemez)
        r1 = unified_brute(vig_enc(PANGRAM, self.KEY), [self.KEY], depth=1, specs=True)
        r2 = unified_brute(vig_enc(PANGRAM, self.KEY), [self.KEY], depth=1, specs=True)
        s1 = next(st for _sc, st in r1["ranked"] if st[-1][2] == PANGRAM)[-1][3]
        s2 = next(st for _sc, st in r2["ranked"] if st[-1][2] == PANGRAM)[-1][3]
        self.assertEqual(s1, s2)
        self.assertIsNot(s1, s2)


class StepSpecsConsumerTest(unittest.TestCase):
    """Adım kaydı açıkken (dörtlü adım) arayüz tüketicileri çökmemeli: Tam Brute-Force sonuç
    ekranı (aday çizimi + `_cap`), Otomatik analiz ekranı ve akış penceresi.

    Tüketici adımı henüz üçlü açıyorsa ve STEP_SPECS kapalıysa test ATLANIR (varsayılan biçim
    üçlü olduğundan arayüz bugün güvende). STEP_SPECS açıkken aynı hata testi KIRMIZI yapar."""

    @classmethod
    def setUpClass(cls):
        _env.qapp()
        cls.enc = b64(PANGRAM)
        cls.res = unified_brute(cls.enc, ["LEMON"], depth=2, specs=True)
        cls.st = AutoAnalyzeOp()._analyze(cls.enc, {"depth": 2, "time_budget": 60, "specs": True})
        for r in (cls.res, cls.st):
            assert any(len(x) == 4 for _sc, s in r["ranked"] for x in s), "dörtlü adım yok"

    def consume(self, what, fn):
        try:
            return fn()
        except ValueError as e:
            if A.STEP_SPECS or "unpack" not in str(e):
                raise
            self.skipTest(f"{what} adımı henüz üçlü açıyor (STEP_SPECS kapalı): {e}")

    def test_brute_results_view(self):
        from gui.rich_output import RichOutput
        view = RichOutput()
        self.consume("RichOutput.set_brute_results", lambda: view.set_brute_results(self.res))
        self.assertIn(PANGRAM, view.toPlainText())
        self.consume("RichOutput.set_brute_results (süzgeç)",
                     lambda: view.set_brute_results(self.res, "quick"))
        view.deleteLater()
        _env.pump()

    def test_magic_view(self):
        from gui.rich_output import RichOutput
        view = RichOutput()
        self.consume("RichOutput.set_magic", lambda: view.set_magic(self.st))
        self.assertIn(PANGRAM, view.toPlainText())
        view.deleteLater()
        _env.pump()

    def test_flow_dialog(self):
        from gui.flow import FlowDialog
        steps = next(s for _sc, s in self.res["ranked"] if s[-1][2] == PANGRAM)
        dlg = self.consume("FlowDialog", lambda: FlowDialog(steps, self.res["input"]))
        self.assertEqual(dlg.final_text(), PANGRAM)
        dlg.deleteLater()
        _env.pump()


if __name__ == "__main__":
    unittest.main()
