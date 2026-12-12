"""v1.31: bilinen şifreli / kodlanmış biçimlerin imzayla tanınması, gömülü blok çıkarma ve
"sonraki aşama" (iç içe şifreli katman) — Otomatik analiz ve Tam Brute-Force.

Bütün vektörler GSMG dışıdır: ya burada üretilir ya da standartların kendi test vektörleridir.
"""
from tests import _env  # noqa: F401

import base64
import bz2
import gzip
import hashlib
import lzma
import os
import random
import struct
import unittest
import zlib

from core.ops import build_registry
from core.ops import analysis as A
from core.ops import signatures as G
from core.ops.analysis import AutoAnalyzeOp
from core.ops.modern import OpenSSLAESOp

REG = build_registry()
EN = "The quick meeting is moved to the north gate at noon tomorrow please bring the documents"

# `openssl enc` (OpenSSL 3, Git for Windows) ile üretildi; parola "pw"
OPENSSL_PBKDF2 = "U2FsdGVkX19xMaKtYKB94Q5pjfAn3gAc//8ffQIx2U+kBBDvkD89FrqmHH89Yykb"   # -pbkdf2 -iter 10000 -md sha256
OPENSSL_MD5 = "U2FsdGVkX19b5EDj/+A46UEHAfvSNib9LlTBjMEZGTmrTHVUXZRmMwOhAL/mcPfs"      # -md md5 (CryptoJS uyumlu)
# BIP-38 belgesindeki test vektörü (EC-çarpmasız, sıkıştırılmamış; parola TestingOneTwoThree)
BIP38 = "6PRVWUbkzzsbcVac2qwfssoUJAN1Xhrg6bNk8J7Nzm5H7kxEbn2Nh2ZoGg"
# BIP-32 test vektörü 1, kök özel anahtar
XPRV = ("xprv9s21ZrQH143K3QTDL4LXw2F7HEK3wJUD2nW2nRk4stbPy6cq3jPPqjiChkVvvNKmPGJxWUtg6LnF5kejMRNNU"
        "3TGtRBeJgk33yuGBxrMPHi")


def ids(text):
    return [s["id"] for s in G.detect(text)]


def salted(raw, password, rnd, md="sha256"):
    """openssl enc -aes-256-cbc -md <md> biçimi (EVP_BytesToKey, Salted__)."""
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad
    pw = password.encode()
    salt = bytes(rnd.randrange(256) for _ in range(8))
    d, prev = b"", b""
    while len(d) < 48:
        prev = hashlib.new(md, prev + pw + salt).digest()
        d += prev
    return base64.b64encode(b"Salted__" + salt + AES.new(d[:32], AES.MODE_CBC, d[32:48]).encrypt(pad(raw, 16))).decode()


class DetectTest(unittest.TestCase):
    def test_openssl_salted_in_base64_and_hex(self):
        self.assertEqual(ids(OPENSSL_PBKDF2), ["openssl-salted"])
        self.assertEqual(ids(base64.b64decode(OPENSSL_MD5).hex()), ["openssl-salted"])
        sig = G.detect(OPENSSL_MD5)[0]
        self.assertEqual(sig["tool"][0], "OpenSSL AES (enc -pass)")
        self.assertIn("parola", G.describe(sig))

    def test_compression_formats(self):
        raw = EN.encode()
        for data, expect in ((gzip.compress(raw), "gzip"), (zlib.compress(raw), "zlib"),
                             (bz2.compress(raw), "bzip2"), (lzma.compress(raw), "xz")):
            with self.subTest(expect=expect):
                self.assertEqual(ids(base64.b64encode(data).decode()), [expect])
                self.assertEqual(ids(data.hex()), [expect])

    def test_archives_and_containers(self):
        zip_enc = b"PK\x03\x04" + struct.pack("<HHH", 20, 1, 8) + bytes(22) + os.urandom(40)
        zip_aes = b"PK\x03\x04" + struct.pack("<HHH", 51, 1, 99) + bytes(22) + os.urandom(40)
        zip_plain = b"PK\x03\x04" + struct.pack("<HHH", 20, 0, 8) + bytes(22) + os.urandom(40)
        cases = [(zip_enc, "zip-encrypted"), (zip_aes, "zip-encrypted"), (zip_plain, "zip"),
                 (b"7z\xbc\xaf\x27\x1c" + os.urandom(40), "7z"),
                 (b"Rar!\x1a\x07\x01\x00" + os.urandom(40), "rar5"),
                 (b"BIE1" + os.urandom(100), "electrum-bie"),
                 (b"\x8c\x0d\x04\x09\x03\x08" + os.urandom(60), "pgp-skesk")]
        for raw, expect in cases:
            with self.subTest(expect=expect):
                self.assertEqual(ids(base64.b64encode(raw).decode()), [expect])
        self.assertIn("WinZip AES", G.detect(base64.b64encode(zip_aes).decode())[0]["implies"])

    def test_fernet_token(self):
        try:
            from cryptography.fernet import Fernet
        except ImportError:
            self.skipTest("cryptography yok")
        tok = Fernet(Fernet.generate_key()).encrypt(EN.encode()).decode()
        self.assertEqual(ids(tok), ["fernet"])

    def test_text_labelled_formats(self):
        cases = {
            "-----BEGIN PGP MESSAGE-----\n\njA0ECQMCabc\n=AbCd\n-----END PGP MESSAGE-----": "pgp-armor",
            "-----BEGIN AGE ENCRYPTED FILE-----\nYWdl\n-----END AGE ENCRYPTED FILE-----": "age-armor",
            "-----BEGIN ENCRYPTED PRIVATE KEY-----\nMIIFH\n-----END ENCRYPTED PRIVATE KEY-----": "pkcs8-enc",
            "$ANSIBLE_VAULT;1.1;AES256\n" + "3" * 80 + "\n": "ansible-vault",
            "$2b$12$" + "A" * 53: "bcrypt",
            "$argon2id$v=19$m=65536,t=3,p=4$c2FsdHNhbHQ$aGFzaGhhc2hoYXNo": "argon2",
            "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxIn0.c2ln": "jwt",
        }
        for text, expect in cases.items():
            with self.subTest(expect=expect):
                self.assertEqual(ids(text), [expect])
        jwe = ".".join([base64.urlsafe_b64encode(b'{"alg":"dir","enc":"A256GCM"}').decode().rstrip("="),
                        "", "aXY", "Y3Q", "dGFn"])
        self.assertEqual(ids(jwe), ["jwe"])

    def test_crypto_keys(self):
        self.assertEqual(ids(BIP38), ["bip38"])
        self.assertIn("EC-çarpmasız", G.detect(BIP38)[0]["implies"])
        self.assertEqual(ids(XPRV), ["xprv"])
        wif = "5HueCGU8rMjxEXxiPuD5BDku4MkFqeZyd4dZ1jvhTVqvbTLvyTJ"     # bilinen örnek WIF
        self.assertEqual(ids(wif), ["wif"])
        self.assertEqual(ids(hashlib.sha256(b"x").hexdigest()), ["hex64"])

    def test_no_signature_on_noise(self):
        rnd = random.Random(7)
        for i in range(300):
            t = base64.b64encode(bytes(rnd.randrange(256) for _ in range(rnd.randint(8, 200)))).decode()
            with self.subTest(i=i):
                self.assertEqual([s for s in G.find_embedded(t) if s["kind"] != "weak"], [])
        self.assertEqual(G.detect(EN), [])
        self.assertEqual(G.find_embedded("U2FsdGVkX1 kısa"), [])


class EmbeddedTest(unittest.TestCase):
    def test_block_inside_a_message_is_found_and_extracted(self):
        rnd = random.Random(2)
        blob = salted(b"inner", "k", rnd)
        wrapped = "\n".join(blob[i:i + 20] for i in range(0, len(blob), 20))
        text = "Mesaj burada.\r\n\r\n\x01\x02\xff\r\n\r\n" + wrapped + "\r\n"
        blocks = G.next_stage_blocks(text)
        self.assertEqual([b["id"] for b in blocks], ["openssl-salted"])
        op = REG.get(G.ExtractBlockOp.name)
        self.assertEqual("".join(op.run(text, {"index": 1}).split()), blob)
        with self.assertRaises(ValueError):
            op.run(text, {"index": 2})
        self.assertEqual(G.next_stage_blocks(blob), [], "metnin tamamı blok değildir")


class OpenSSLKdfTest(unittest.TestCase):
    def run_op(self, ct, **kw):
        p = {"direction": "Decrypt", "password": "pw", "cipher": "aes-256-cbc", "md": "sha256",
             "kdf": "EVP_BytesToKey", "iter": 10000, "strict_pad": True, "in_fmt": "Base64",
             "out_fmt": "UTF-8", "pw_sha256": False}
        p.update(kw)
        return OpenSSLAESOp().run(ct, p)

    def test_wrong_kdf_error_points_to_the_pbkdf2_option(self):
        with self.assertRaises(ValueError) as cm:
            self.run_op(OPENSSL_PBKDF2)          # PBKDF2 verisi, EVP_BytesToKey ile
        self.assertIn("Anahtar türetme: PBKDF2", str(cm.exception))
        self.assertNotIn("desteklenmez", str(cm.exception))

    def test_real_openssl_pbkdf2_and_md5(self):
        self.assertEqual(self.run_op(OPENSSL_PBKDF2, kdf="PBKDF2"), "Hello from openssl pbkdf2")
        self.assertEqual(self.run_op(OPENSSL_MD5, md="md5"), "Hello from openssl md5")

    def test_keyed_layer_tries_md5_and_pbkdf2(self):
        for ct, plain in ((OPENSSL_PBKDF2, "Hello from openssl pbkdf2"), (OPENSSL_MD5, "Hello from openssl md5")):
            st = AutoAnalyzeOp().rich(ct, {"depth": 2, "time_budget": None, "key": "pw"})
            with self.subTest(plain=plain):
                self.assertEqual(st["ranked"][0][1][-1][2], plain)
                self.assertTrue(any(ln.startswith("Biçim: OpenSSL") for ln in st["profile"]))


class NestedStageTest(unittest.TestCase):
    def build(self):
        rnd = random.Random(1)
        final = b"Congratulations, the final secret is hidden under the old oak tree by the river."
        l2 = salted(final, hashlib.sha256(b"secondanswer").hexdigest(), rnd)
        l2w = "\n".join(l2[i:i + 64] for i in range(0, len(l2), 64))
        pt1 = (b"I've been waiting for you. You have many questions, and the answers are close.\r\n\r\n"
               + bytes(rnd.randrange(128, 256) for _ in range(300)) + b"\r\n\r\n" + l2w.encode())
        l1 = salted(pt1, hashlib.sha256(b"firstanswer").hexdigest(), rnd)
        return l1, final.decode()

    def test_magic_shows_next_stage_and_solves_the_chain(self):
        l1, final = self.build()
        st = AutoAnalyzeOp().rich(l1, {"depth": 3, "time_budget": None, "key": "firstanswer"})
        top = st["ranked"][0][1][-1][2]
        self.assertTrue(top.startswith("I've been waiting"))
        self.assertEqual(st["next_stage"][top][0][1], "encrypted")
        self.assertIn("⤷ sonraki aşama: OpenSSL", AutoAnalyzeOp()._format(st))
        st2 = AutoAnalyzeOp().rich(l1, {"depth": 3, "time_budget": None, "key": "firstanswer",
                                        "_pinned_keys": [("secondanswer", "ikinci")]})
        steps = st2["ranked"][0][1]
        self.assertEqual(steps[-1][2], final)
        self.assertEqual([s[0] for s in steps], ["OpenSSL AES (enc -pass)", "Blok çıkar (bilinen biçim)",
                                                 "OpenSSL AES (enc -pass)"])
        # rozet iki anahtarı da zincir sırasıyla gösterir
        self.assertEqual(A.magic_key_label(steps),
                         "firstanswer (sha256hex) · anahtar alanı → secondanswer (sha256hex) · Pano: ikinci")
        # her adım reçete olarak aynı sonucu verir
        prev = l1
        for step in steps:
            spec = step[3]
            self.assertEqual(REG.get(spec["op"]).run(prev, dict(spec["values"])), step[2])
            prev = step[2]

    def test_brute_force_solves_the_chain(self):
        l1, final = self.build()
        res = A.unified_brute(l1, ["firstanswer", "secondanswer"], depth=3,
                              enabled={k: k in ("openssl", "embedded") for k, _ in A.BRUTE_FAMILIES})
        self.assertEqual(res["ranked"][0][1][-1][2], final)

    def test_embedded_family_can_be_turned_off(self):
        l1, final = self.build()
        res = A.unified_brute(l1, ["firstanswer", "secondanswer"], depth=3,
                              enabled={k: k == "openssl" for k, _ in A.BRUTE_FAMILIES})
        self.assertNotIn(final, [s[-1][2] for _sc, s in res["ranked"]])


class ReviewRegressionTest(unittest.TestCase):
    """v1.31 inceleme bulguları: gömülü bloğun çevresi, JWT sonu, hız, hex yanlış pozitifi, bütçe."""

    def test_block_with_lines_before_and_after(self):
        rnd = random.Random(3)
        blk = salted(b"x" * 100, "k", rnd)
        wrap = "\n".join(blk[i:i + 64] for i in range(0, len(blk), 64))
        gz = base64.b64encode(gzip.compress(b"hello world" * 5)).decode()
        cases = {"Next stage:\n" + blk + "\nGoodluck": "openssl-salted",
                 "...\n" + blk + "\n\nThanks for playing": "openssl-salted",
                 "msg\n" + wrap + "\nBye now": "openssl-salted",
                 "x\n" + gz + "\nend of message": "gzip",
                 "Msg\n--------------------\n" + blk: "openssl-salted",
                 "see https://example.com/abcdefghijklmnop\n" + blk: "openssl-salted",
                 blk + "\n\n-- \nsig": "openssl-salted",
                 "I've been\r\n\r\n" + wrap.replace("\n", "\r\n") + "\r\n": "openssl-salted"}
        for text, expect in cases.items():
            with self.subTest(text=text[:20]):
                blocks = G.next_stage_blocks(text)
                self.assertEqual([b["id"] for b in blocks], [expect])
                got = "".join(REG.get(G.ExtractBlockOp.name).run(text, {"index": 1}).split())
                self.assertEqual(got, "".join((blk if expect != "gzip" else gz).split()))

    def test_jwt_at_sentence_end(self):
        tok = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJl"
        found = G.find_embedded("token: " + tok + ".")
        self.assertEqual([(f["id"], f["text"]) for f in found], [("jwt", tok)])

    def test_pathological_inputs_are_fast(self):
        import time
        for t in ("-----BEGIN X-----\n" * 20000, "begin 644 x\n" * 40000,
                  base64.b64encode(bytes(random.Random(1).randrange(256) for _ in range(300000))).decode()):
            t0 = time.perf_counter()
            G.find_embedded(t)
            self.assertLess(time.perf_counter() - t0, 1.0)

    def test_no_pgp_signature_in_random_hex(self):
        rnd = random.Random(9)
        for _ in range(20000):
            self.assertFalse(any(s["id"].startswith("pgp") for s in G.detect(rnd.randbytes(32).hex())))

    def test_nested_round_respects_the_node_budget(self):
        l1, _final = NestedStageTest().build()
        keys = [(f"k{i}", "") for i in range(300)]
        st = AutoAnalyzeOp().rich(l1, {"depth": 3, "time_budget": None, "max_nodes": 2000,
                                       "key": "firstanswer", "_pinned_keys": keys})
        self.assertLess(st["stats"]["nodes"], 2000 + 200)


class BruteEchoTest(unittest.TestCase):
    """v1.31.2: Tam Brute-Force'ta anahtar yankısı (XOR∘XOR ile anahtarın kendi tekrarı) aday değil."""

    def test_key_echo_is_not_a_candidate(self):
        res = A.unified_brute(OPENSSL_PBKDF2, ["secondanswer"], depth=2)
        self.assertFalse(any("secondanswersecondanswer" in s[-1][2] for _sc, s in res["ranked"]))

    def test_real_keyed_result_still_ranks(self):
        from core.ops.classical import VigenereOp
        up = "".join(c for c in EN.upper() if c.isalpha())
        ct = VigenereOp().run(up, {"direction": "Encode", "key": "LANTERN"})
        res = A.unified_brute(ct, ["LANTERN"], depth=1)
        self.assertIn(up, [s[-1][2] for _sc, s in res["ranked"]][:3])


class KeyComboTest(unittest.TestCase):
    """İpucu birleştirme (v1.32 ikili → v1.33 çoklu): havuzdaki anahtarların her sıralı
    altkümesi birleştirilip denenir."""

    MSG = b"The lighthouse keeper left the second map inside the blue wooden chest."

    def ct(self, password):
        return salted(self.MSG, hashlib.sha256(password.encode()).hexdigest(), random.Random(7))

    def test_magic_joins_two_pinned_clues(self):
        ct = self.ct("harborlanternmidnight")
        st = AutoAnalyzeOp().rich(ct, {"depth": 2, "time_budget": None,
                                       "_pinned_keys": [("lanternmidnight", "ikinci"),
                                                        ("harbor", "ilk")]})
        steps = st["ranked"][0][1]
        self.assertEqual(steps[-1][2], self.MSG.decode())
        self.assertEqual(A.magic_key_label(steps),
                         "harborlanternmidnight (sha256hex) · birleşik: Pano: ilk + Pano: ikinci")
        self.assertTrue(any("birleşik 2" in ln for ln in st["profile"]))
        spec = steps[-1][3]
        self.assertEqual(REG.get(spec["op"]).run(ct, dict(spec["values"])), self.MSG.decode())

    def test_field_key_joins_a_pinned_clue(self):
        ct = self.ct("lanternharbor")
        st = AutoAnalyzeOp().rich(ct, {"depth": 2, "time_budget": None, "key": "lantern",
                                       "_pinned_keys": [("harbor", "not")]})
        self.assertEqual(st["ranked"][0][1][-1][2], self.MSG.decode())

    def test_combos_can_be_turned_off(self):
        ct = self.ct("harborlantern")
        old = A.KEY_COMBOS
        A.KEY_COMBOS = False
        try:
            st = AutoAnalyzeOp().rich(ct, {"depth": 2, "time_budget": None,
                                           "_pinned_keys": [("harbor", "a"), ("lantern", "b")]})
        finally:
            A.KEY_COMBOS = old
        self.assertFalse(any(s[-1][2] == self.MSG.decode() for _sc, s in st["ranked"]))

    def test_single_key_adds_no_combo(self):
        st = AutoAnalyzeOp().rich(self.ct("harbor"), {"depth": 2, "time_budget": None,
                                                     "_pinned_keys": [("harbor", "a")]})
        self.assertEqual(len(st["stats"]["keys"]), 1)
        self.assertEqual(st["ranked"][0][1][-1][2], self.MSG.decode())

    def test_single_keys_reach_deeper_targets_before_combos(self):
        # inceleme bulgusu: 30 Pano maddesinin 870 birleşiği, kök hedefte bütçeyi bitirip
        # hex katmanının altındaki 'Salted__' hedefine tek anahtar denenmeden aramayı kesiyordu
        rnd = random.Random(3)
        clues = ["".join(rnd.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(8)) for _ in range(29)]
        ct = base64.b64decode(self.ct("harbor")).hex()
        pins = [(c, "x") for c in clues] + [("harbor", "y")]
        st = AutoAnalyzeOp().rich(ct, {"depth": 2, "_pinned_keys": pins})
        self.assertIn(self.MSG.decode(), [s[-1][2] for _sc, s in st["ranked"]])

    def test_brute_echo_filter_ignores_combos(self):
        # '1' + '2' → '12' birleşiği, içinde '12' geçen gerçek çözümü yankı sanmamalı
        pt = "The lighthouse keeper left the second map inside chest number 12 by the blue door."
        res = A.unified_brute(base64.b64encode(pt.encode()).decode(), ["1", "2"], depth=1)
        self.assertIn(pt, [s[-1][2] for _sc, s in res["ranked"]])

    def test_brute_joins_start_keys(self):
        res = A.unified_brute(self.ct("harborlantern"), ["lantern", "harbor"], depth=1)
        self.assertIn(self.MSG.decode(), [s[-1][2] for _sc, s in res["ranked"]])

    # --- v1.33: çoklu parça, her sıralı altküme ------------------------------

    def test_combo_generator_makes_all_ordered_subsets(self):
        singles = [("a", "pinned", "A"), ("b", "pinned", "B"), ("c", "pinned", "C")]
        combos, trunc = A._key_combos(singles, 10_000)
        keys = [k for k, _s, _l in combos]
        # 2'li (6) + 3'lü (6) sıralı altküme
        self.assertEqual(set(keys),
                         {"ab", "ba", "ac", "ca", "bc", "cb",
                          "abc", "acb", "bac", "bca", "cab", "cba"})
        self.assertFalse(trunc)
        self.assertTrue(all(src == "combo" for _k, src, _l in combos))
        self.assertIn("Pano: A + Pano: B + Pano: C", [l for _k, _s, l in combos])

    def test_combo_generator_respects_the_cap(self):
        singles = [(c, "pinned", c) for c in "abcde"]
        combos, trunc = A._key_combos(singles, 7)
        self.assertEqual(len(combos), 7)
        self.assertTrue(trunc)

    def test_combo_cap_not_tripped_by_duplicates(self):
        # inceleme bulgusu: kalan dizilişler yalnız kopyaysa "tavana takıldı" yanlış dönmesin
        combos, trunc = A._key_combos([("a", "pinned", "a"), ("aa", "pinned", "aa")], 1)
        self.assertEqual([k for k, _s, _l in combos], ["aaa"])
        self.assertFalse(trunc)

    def test_magic_joins_a_scrambled_subset_of_many_clues(self):
        # doğru anahtar = over+the+moon (Pano sırası değil: 5., 2., 4. maddeler); 'decoy' ve
        # 'silver' kullanılmaz. Program sırayı varsaymadan dizilişi kurar.
        ct = self.ct("overthemoon")
        pins = [("silver", "s"), ("the", "t"), ("moon", "m"), ("over", "o")]
        st = AutoAnalyzeOp().rich(ct, {"depth": 2, "time_budget": None, "_pinned_keys": pins})
        steps = st["ranked"][0][1]
        self.assertEqual(steps[-1][2], self.MSG.decode())
        self.assertEqual(A.magic_key_label(steps),
                         "overthemoon (sha256hex) · birleşik: Pano: o + Pano: t + Pano: m")
        spec = steps[-1][3]
        self.assertEqual(REG.get(spec["op"]).run(ct, dict(spec["values"])), self.MSG.decode())

    def test_brute_joins_a_scrambled_subset(self):
        res = A.unified_brute(self.ct("overthemoon"),
                              ["silver", "the", "moon", "over"], depth=1)
        self.assertIn(self.MSG.decode(), [s[-1][2] for _sc, s in res["ranked"]])


if __name__ == "__main__":
    unittest.main()
