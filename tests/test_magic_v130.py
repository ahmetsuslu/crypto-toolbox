"""Otomatik analiz (Magic) v1.30: anlam puanı, anahtarlı katman, ek ucuz adımlar.

Bulmacaya özgü girdi yoktur; tüm vektörler burada üretilir.
"""
from tests import _env

import base64
import gzip
import html
import quopri
import random
import string
import unittest
import urllib.parse
import zlib

from core.ops import build_registry
from core.ops import analysis as A
from core.ops import scoring as S
from core.ops.analysis import AutoAnalyzeOp
from core.ops.classical import VigenereOp, BifidOp

EN = "The quick meeting is moved to the north gate at noon tomorrow please bring the documents"
TR = "Kapının anahtarı mutfaktaki çekmecenin içinde duruyor, akşam yemeğinden sonra bakarız."
UP = "".join(c for c in EN.upper() if c.isalpha())
REG = build_registry()


def b64(t):
    return base64.b64encode(t if isinstance(t, bytes) else t.encode()).decode()


def magic(text, **p):
    return AutoAnalyzeOp().rich(text, dict({"depth": 3, "time_budget": None}, **p))


def first(st):
    return st["ranked"][0][1][-1][2] if st["ranked"] else None


def int_enc(raw, alphabet):
    n = int.from_bytes(raw, "big")
    out = ""
    while n:
        n, r = divmod(n, len(alphabet))
        out = alphabet[r] + out
    return out


B62 = string.digits + string.ascii_uppercase + string.ascii_lowercase


class ScoringTest(unittest.TestCase):
    def test_meaning_separates_language_format_and_junk(self):
        self.assertGreaterEqual(S.meaning(EN), 0.8)
        self.assertGreaterEqual(S.meaning(TR), S.MEANING_MIN)
        self.assertGreaterEqual(S.meaning("4a5e1e4baab89f3a32518a88c31bc87f618f76673e2cc77ab2127b7afdeda33b"), 0.9)
        self.assertLess(S.meaning("XQZJVKWPRTMMBNXQZJVKWPRTMMBN"), S.MEANING_MIN)
        r = random.Random(1)
        junk = "".join(r.choice(string.printable[:94]) for _ in range(200))
        self.assertLess(S.meaning(junk), S.MEANING_MIN)

    def test_hex_of_readable_text_is_an_intermediate_not_a_key(self):
        self.assertLess(S.meaning(("abcdefgh" * 4).encode().hex()), S.MEANING_MIN)

    def test_permutation_scoring_ignores_formats(self):
        key = "4a5e1e4baab89f3a32518a88c31bc87f618f76673e2cc77ab2127b7afdeda33b"
        self.assertLess(S.meaning(key[::-1], perm=True), S.MEANING_MIN)

    def test_quadgram_tables_load(self):
        self.assertGreater(len(S._QUAD), 20000)
        self.assertGreater(len(S._TR_QUAD), 20000)


class RankedOtherTest(unittest.TestCase):
    def test_readable_non_meaningful_output_goes_to_other(self):
        st = magic(b64("zq9 xk2 vv1 pp0"))
        self.assertEqual(st["ranked"], [])
        self.assertIn("zq9 xk2 vv1 pp0", [s[-1][2] for _sc, s in st["other"]])

    def test_plain_text_format_has_the_other_section(self):
        op = AutoAnalyzeOp()
        out = op.run(b64("zq9 xk2 vv1 pp0"), {"depth": 2})
        self.assertIn("=== DİĞER OKUNUR ÇIKTILAR (", out)
        st = op.rich(b64("zq9 xk2 vv1 pp0"), {"depth": 2, "time_budget": None})
        self.assertEqual(op.run(b64("zq9 xk2 vv1 pp0"), {"depth": 2, "time_budget": None}), op._format(st))

    def test_no_ellipsis_in_magic_text_output(self):
        long = EN * 30
        out = AutoAnalyzeOp().run(b64(long), {"depth": 2})
        self.assertNotIn("…", out)
        self.assertIn(long, out)


class KeyedLayerTest(unittest.TestCase):
    def test_correct_key_ranks_first(self):
        vig = VigenereOp().run(UP, {"direction": "Encode", "key": "LANTERN"})
        bif = BifidOp().run(UP.replace("J", "I"), {"direction": "Encode", "key": "LANTERN", "period": 0})
        xorh = bytes(c ^ ord("LANTERN"[i % 7]) for i, c in enumerate(EN.encode())).hex()
        cases = [(vig, UP), (b64(vig), UP), (bif, UP.replace("J", "I")), (xorh, EN)]
        for enc, plain in cases:
            with self.subTest(enc=enc[:20]):
                self.assertEqual(first(magic(enc, key="LANTERN")), plain)

    def test_one_right_key_among_wrong_pinned_keys(self):
        vig = VigenereOp().run(UP, {"direction": "Encode", "key": "LANTERN"})
        st = magic(vig, key="WRONG", _pinned_keys=[("ALPHA", "a"), ("LANTERN", "not"), ("SECRET", ""),
                                                    ("THESEED", "x")])
        self.assertEqual(first(st), UP)
        spec = st["ranked"][0][1][-1][3]
        self.assertEqual((spec["key_origin"], spec["key_source"], spec["key_label"]),
                         ("LANTERN", "pinned", "not"))
        self.assertIn("Pano anahtarları kullanıldı (kayda girmez)", st["profile"])

    def test_wrong_keys_add_nothing_to_ranked(self):
        r = random.Random(3)
        letters = "".join(r.choice(string.ascii_uppercase) for _ in range(200))
        st = magic(letters, key="WRONG", _pinned_keys=[(k, "") for k in ("ALPHA", "SECRET", "THESEED", "MOUNTAIN")])
        self.assertEqual(st["ranked"], [])

    def test_key_sources_off_and_field_only(self):
        vig = VigenereOp().run(UP, {"direction": "Encode", "key": "LANTERN"})
        self.assertIsNone(first(magic(vig, key="LANTERN", key_sources="Kapalı")))
        st = magic(vig, key="", key_sources="Yalnız anahtar alanı", _pinned_keys=[("LANTERN", "p")])
        self.assertIsNone(first(st))

    def test_empty_key_gives_the_keyless_result(self):
        enc = b64(EN)
        self.assertEqual([s for _sc, s in magic(enc)["ranked"]],
                         [s for _sc, s in magic(enc, key="", _pinned_keys=[])["ranked"]])

    def test_key_echo_filter(self):
        self.assertTrue(A._key_echo("wrongwrongwrongwrong", "WRONG"))
        self.assertTrue(A._key_echo("1234512345", "12345"))
        self.assertFalse(A._key_echo(EN, "THE"))
        self.assertFalse(A._key_echo(UP, "LANTERN"))

    def test_keyed_steps_reproduce_their_result(self):
        vig = VigenereOp().run(UP, {"direction": "Encode", "key": "LANTERN"})
        xorh = bytes(c ^ ord("LANTERN"[i % 7]) for i, c in enumerate(EN.encode())).hex()
        for enc in (vig, b64(vig), xorh):
            check_specs(self, magic(enc, key="LANTERN"), enc)


def check_specs(test, st, src):
    """Her adayın her kayıtlı adımı: registry.get(op).run(önceki, values) == sonuç."""
    for which in ("ranked", "other"):
        for _sc, steps in st.get(which, []):
            prev = src
            for step in steps:
                spec = step[3] if len(step) > 3 and isinstance(step[3], dict) else None
                if spec is not None:
                    op = REG.get(spec["op"])
                    test.assertIsNotNone(op, spec["op"])
                    test.assertEqual(op.run(prev, dict(spec["values"])), step[2],
                                     f"{spec['op']} {spec['values']}")
                prev = step[2]


class CheapStepsTest(unittest.TestCase):
    def cases(self):
        qp = quopri.encodestring(TR.encode()).decode()
        return [
            ("b64(gzip(EN))", b64(gzip.compress(EN.encode(), mtime=0)), EN),
            ("b64(zlib(TR))", b64(zlib.compress(TR.encode())), TR),
            ("url(b64(EN))", urllib.parse.quote(b64(EN), safe=""), EN),
            ("html(EN)", "".join(f"&#{ord(c)};" for c in EN), EN),
            ("b62(EN)", int_enc(EN.encode(), B62), EN),
            ("b36(EN)", int_enc(b"hello world from base thirty six", string.digits + string.ascii_lowercase),
             "hello world from base thirty six"),
            ("QP(TR)", qp, TR),
        ]

    def test_targets_rank_first(self):
        for label, enc, plain in self.cases():
            with self.subTest(label):
                self.assertEqual(first(magic(enc)), plain)

    def test_cheap_step_specs_reproduce_the_result(self):
        for label, enc, _plain in self.cases():
            with self.subTest(label):
                check_specs(self, magic(enc), enc)

    def test_padded_base64_does_not_trigger_quoted_printable(self):
        for t in ("YQ==", b64("ab"), b64("hello world!!"), b64(EN[:31]), b64(TR[:10])):
            with self.subTest(t=t):
                self.assertNotIn("Quoted-Printable", [n for n, *_ in A._magic_cheap(t)])

    def test_cheap_steps_add_no_ranked_on_noise(self):
        r = random.Random(11)
        for i in range(25):
            t = "".join(r.choice(string.ascii_letters + string.digits) for _ in range(r.randint(8, 120)))
            with self.subTest(i=i):
                self.assertEqual(magic(t)["ranked"], [])

    def test_flag_off_disables_the_steps(self):
        enc = b64(gzip.compress(EN.encode(), mtime=0))
        self.assertIsNone(first(magic(enc, cheap_steps=False)))


if __name__ == "__main__":
    unittest.main()


class LeafStepsTest(unittest.TestCase):
    """v1.30 B7: Ters çevir, Affine, tek bayt XOR, Rail Fence, Scytale, Spiral, İkili dizi."""

    def cases(self):
        from core.ops.classical import AffineOp, RailFenceOp
        aff = AffineOp().run(UP, {"direction": "Encode", "a": 5, "b": 8})
        rail = RailFenceOp().run(EN, {"direction": "Encode", "rails": 3, "offset": 0})
        x42 = bytes(c ^ 42 for c in EN.encode()).hex()
        x7 = b64(bytes(c ^ 7 for c in EN.encode()))
        return [("affine(5,8)", aff, UP), ("rail3", rail, EN), ("xor1(42) hex", x42, EN),
                ("b64(xor1)", x7, EN), ("reverse", EN[::-1], EN), ("b64(rev)", b64(EN[::-1]), EN),
                ("rev(b64)", b64(EN)[::-1], EN)]

    def test_targets_rank_first(self):
        for label, enc, plain in self.cases():
            with self.subTest(label):
                self.assertEqual(first(magic(enc)), plain)

    def test_leaf_specs_reproduce_the_result(self):
        for label, enc, _plain in self.cases():
            with self.subTest(label):
                check_specs(self, magic(enc), enc)

    def test_hex_key_permutations_do_not_outrank_the_target(self):
        js = '{"key": "abc123", "valid": true}'
        self.assertEqual(first(magic(js.encode().hex())), js)
        key = "4a5e1e4baab89f3a32518a88c31bc87f618f76673e2cc77ab2127b7afdeda33b"
        ranked = [s[-1][2] for _sc, s in magic(b64(key))["ranked"]]
        self.assertEqual(ranked[:1], [key])
        self.assertNotIn(key[::-1], ranked)

    def test_permutation_gate(self):
        r = random.Random(5)
        letters = "".join(r.choice(string.ascii_uppercase) for _ in range(1024))
        self.assertFalse(A._permutation_like(letters))
        self.assertFalse(A._permutation_like(EN.encode().hex()))
        self.assertTrue(A._permutation_like(EN[::-1]))

    def test_rail_prefix_matches_the_tool(self):
        from core.ops.classical import RailFenceOp
        op = RailFenceOp()
        for n in (9, 40, 131):
            t = (EN * 3)[:n]
            for rails in range(2, min(20, n // 2) + 1):
                for off in range(2 * rails - 2):
                    full = op.run(t, {"direction": "Decode", "rails": rails, "offset": off})
                    self.assertEqual(A._rail_prefix(t, rails, off, 200), full[:200])

    def test_deep_steps_off_disables_leaves(self):
        from core.ops.classical import AffineOp
        aff = AffineOp().run(UP, {"direction": "Encode", "a": 5, "b": 8})
        self.assertIsNone(first(magic(aff, deep_steps=False)))

    def test_short_leaf_outputs_stay_out_of_ranked(self):
        for w in ("tac", "god", "evil", "tsew"):
            with self.subTest(w=w):
                self.assertEqual(magic(w)["ranked"], [])


class RecipeCacheTest(unittest.TestCase):
    """v1.30 B10: reçetede Otomatik analiz — düğüm bütçeli (tekrarlanabilir) + LRU önbellek."""

    def setUp(self):
        from gui import recipe_engine as engine
        self.engine = engine
        engine.clear_magic_cache()
        self.op = REG.get(AutoAnalyzeOp.name)

    def test_second_computation_comes_from_the_cache_fast(self):
        import time
        vals = {"depth": 3}
        st1 = self.engine.cached_rich(self.op, b64(EN), vals)
        t0 = time.perf_counter()
        st2 = self.engine.cached_rich(self.op, b64(EN), vals)
        self.assertLess(time.perf_counter() - t0, 0.005)
        self.assertIs(st1, st2)

    def test_cache_key_includes_values_and_pinned_keys(self):
        vig = VigenereOp().run(UP, {"direction": "Encode", "key": "LANTERN"})
        a = self.engine.cached_rich(self.op, vig, {"depth": 2, "key_sources": "Anahtar + işaretli Pano",
                                                    "_pinned_keys": []})
        b = self.engine.cached_rich(self.op, vig, {"depth": 2, "key_sources": "Anahtar + işaretli Pano",
                                                    "_pinned_keys": [("LANTERN", "p")]})
        self.assertIsNot(a, b)
        self.assertEqual(first(b), UP)

    def test_lru_is_bounded(self):
        for i in range(self.engine._CACHE_MAX + 5):
            self.engine.cached_rich(self.op, b64(f"metin {i}"), {"depth": 1})
        self.assertLessEqual(len(self.engine._cache), self.engine._CACHE_MAX)

    def test_node_budget_makes_the_result_load_independent(self):
        text = "".join(random.Random(8).choice(string.ascii_uppercase) for _ in range(3000))
        vals = {"depth": 6}
        self.engine.clear_magic_cache()
        a = self.engine.cached_rich(self.op, text, vals)
        self.engine.clear_magic_cache()
        b = self.engine.cached_rich(self.op, text, vals)
        self.assertEqual(a["stats"]["nodes"], b["stats"]["nodes"])
        self.assertEqual([s for _sc, s in a["ranked"]], [s for _sc, s in b["ranked"]])
        self.assertLessEqual(a["stats"]["nodes"], self.engine.recipe_node_budget(text) + 400)


class V1301Test(unittest.TestCase):
    """v1.30.1: 'diğer okunur' listesini şişiren gürültü kaynakları."""

    def test_encoded_text_is_not_permutation_like(self):
        self.assertFalse(A._permutation_like(b64(gzip.compress(EN.encode(), mtime=0))))
        self.assertFalse(A._permutation_like(b64(EN * 3)))

    def test_unreadable_pinned_key_is_skipped_and_reported(self):
        junk = "��,�%_���/�:" * 4
        st = magic(b64(EN), _pinned_keys=[(junk, "Pano #1")])
        self.assertEqual(st["stats"]["keys"], [])
        self.assertIn("Pano: okunmaz karakterli 1 madde anahtar olarak denenmedi", st["profile"])

    def test_no_leaf_steps_on_already_meaningful_nodes(self):
        st = magic(b64(gzip.compress(EN.encode(), mtime=0)))
        self.assertEqual(first(st), EN)
        leaf = {"Ters çevir", "Rail Fence (zikzak)", "Scytale", "Spiral kodlama", "Affine"}
        for _sc, steps in st["other"]:
            if len(steps) > 1 and steps[-2][2] == EN:
                self.assertNotIn(steps[-1][0], leaf)

    def test_float_field_shows_one_decimal(self):
        from gui.param_panel import ParamPanel
        _env.qapp()
        panel = ParamPanel()
        panel.build(REG.get(AutoAnalyzeOp.name))
        w = panel._widgets["time_budget"][1]
        self.assertEqual(w.decimals(), 1)
        panel.deleteLater()


class MixedPlaintextTest(unittest.TestCase):
    """v1.30.2: şifre katmanı çözülünce düz metin mesaj + ikili blok + sonraki şifreli blok
    olabilir; tamamı okunur eşiğinin altında kalsa da mesaj aday olmalı."""

    def test_openssl_layer_with_binary_tail_is_found_with_the_key(self):
        import hashlib
        from core.ops.modern import OpenSSLAESOp, _HAVE
        if not _HAVE:
            self.skipTest("pycryptodome yok")
        r = random.Random(4)
        msg = (EN + ". Keep this note safe because you will need it to open the box later.\r\n\r\n").encode()
        raw = msg + bytes(r.randrange(128, 256) for _ in range(900)) + b"\r\n\r\n" + b64(EN * 3).encode()
        pw = hashlib.sha256(b"answerphrase").hexdigest().encode()
        # openssl enc -aes-256-cbc -md sha256 -salt biçimi (EVP_BytesToKey) — ikili düz metinle
        from Crypto.Cipher import AES
        from Crypto.Util.Padding import pad
        salt = bytes(r.randrange(256) for _ in range(8))
        d, prev = b"", b""
        while len(d) < 48:
            prev = hashlib.sha256(prev + pw + salt).digest()
            d += prev
        body = AES.new(d[:32], AES.MODE_CBC, d[32:48]).encrypt(pad(raw, 16))
        ct = base64.b64encode(b"Salted__" + salt + body).decode()
        self.assertTrue(OpenSSLAESOp().run(ct, {"direction": "Decrypt", "password": pw.decode(),
                                                "cipher": "aes-256-cbc", "md": "sha256",
                                                "in_fmt": "Base64", "out_fmt": "UTF-8"}).startswith(EN))
        st = magic(ct, key="answerphrase", key_sources="Yalnız anahtar alanı")
        self.assertTrue(st["ranked"], "karışık düz metin aday olmalı")
        self.assertTrue(first(st).startswith(EN))
        self.assertEqual(st["ranked"][0][1][-1][0], "OpenSSL AES (enc -pass)")
        # Tam Brute-Force da aynı katmanı aday sayar
        res = A.unified_brute(ct, ["answerphrase"], depth=1,
                              enabled={k: k == "openssl" for k, _ in A.BRUTE_FAMILIES})
        self.assertTrue(any(s[-1][2].startswith(EN) for _sc, s in res["ranked"]))

    def test_mixed_meaning_needs_real_text(self):
        r = random.Random(5)
        junk = "".join(r.choice("�abcxyz!?#") for _ in range(400))
        self.assertLess(A._mixed_meaning(junk), S.MEANING_MIN)
        self.assertGreaterEqual(A._mixed_meaning(EN + "�" * 300 + EN), S.MEANING_MIN)
