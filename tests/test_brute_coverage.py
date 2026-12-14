"""v1.38: Tam Brute-Force kapsam genişletmesi — her yeni adım ailesi bilinen bir zinciri bulur,
bulunan adımın araç kaydı (Reçete olarak aç) aynı sonucu verir; kapı dışı girdide denenmez;
isteğe bağlı aileler varsayılan çağrıda çalışmaz. Yalnız genel deneme verisi."""
from tests import _env  # noqa: F401

import base64
import hashlib
import unittest

from core.ops import analysis as A
from core.ops import build_registry
from core.ops.analysis import unified_brute
from core.ops.brute_extra import BRUTE_DEFAULT_OFF, family_default

R = build_registry()
PT = "the quick brown fox jumps over the lazy dog and keeps running far away"
SHORT = "attack at dawn and hold the northern bridge until noon"


def run(name, text, kw):
    return R.get(name).run(text, kw)


def b64(b):
    return base64.b64encode(b if isinstance(b, bytes) else b.encode()).decode()


def only(*fams):
    return {k: (k in fams) for k, _l in A.BRUTE_FAMILIES}


class _Base(unittest.TestCase):
    def find(self, ct, target, fams, keys=(), depth=2, norm=None, **kw):
        """Hedefe ulaşan zinciri döndürür; her adımın kaydı aracı yeniden çalıştırınca aynı sonucu
        vermeli (v1.38 değişmezi: sessizce düşen kayıt hata)."""
        res = unified_brute(ct, list(keys), depth=depth, enabled=only(*fams), **kw)
        n = norm or (lambda x: x)
        for _sc, steps in res["ranked"] + res["other"]:
            if n(steps[-1][2]) == n(target):
                src = res["input"]
                for st in steps:
                    self.assertEqual(len(st), 4, f"kayıt yok: {st[:2]}")
                    rec = st[3]
                    self.assertIn("op", rec)
                    self.assertEqual(R.get(rec["op"]).run(src, rec["values"]), st[2],
                                     f"kayıt aynı sonucu vermiyor: {st[:2]}")
                    src = st[2]
                return [st[0] for st in steps]
        self.fail(f"bulunamadı ({', '.join(fams)}): {target[:40]!r}")


LETTERS = lambda s: "".join(c for c in s.upper() if c.isalpha())  # noqa: E731


class FamilyDefaultsTest(unittest.TestCase):
    def test_new_families_and_defaults(self):
        keys = [k for k, _l in A.BRUTE_FAMILIES]
        self.assertEqual(len(keys), 13)
        for k in ("transposition", "bytes", "legacy_block", "stream"):
            self.assertIn(k, keys)
        self.assertEqual(BRUTE_DEFAULT_OFF, {"legacy_block", "stream"})
        self.assertTrue(family_default("transposition"))
        self.assertFalse(family_default("stream"))

    def test_optional_families_do_not_run_by_default(self):
        ct = run("DES", SHORT, {"direction": "Encrypt", "key": hashlib.md5(b"HARBOR").hexdigest()[:16],
                                "key_fmt": "Hex", "mode": "CBC", "iv": "0" * 16, "iv_fmt": "Hex",
                                "padding": True, "in_fmt": "UTF-8", "out_fmt": "Base64"})
        res = unified_brute(ct, ["HARBOR"], depth=1)
        self.assertNotIn(SHORT, [st[-1][2] for _s, st in res["ranked"]])
        res = unified_brute(ct, ["HARBOR"], depth=1, enabled=only("legacy_block"))
        self.assertIn(SHORT, [st[-1][2] for _s, st in res["ranked"]])


class EncodingStepsTest(_Base):
    def test_url_inside_base64(self):
        inner = "hello%20there%2C%20meet%20me%20at%20the%20old%20bridge%20tonight"
        self.assertEqual(self.find(b64(inner), "hello there, meet me at the old bridge tonight",
                                   ["encoding"]), ["Base64", "URL kodlama"])

    def test_z85_octal_polybius_radix(self):
        z = run("ASCII85 / Base85", SHORT[:40], {"direction": "Encode", "variant": "Z85",
                                                  "in_fmt": "UTF-8", "out_fmt": "UTF-8"})
        self.assertEqual(self.find(z, SHORT[:40], ["encoding"], depth=1), ["ASCII85 / Base85"])
        o = "".join(f"{b:03o}" for b in SHORT.encode())
        self.assertEqual(self.find(o, SHORT, ["encoding"], depth=1), ["Sekizli (Octal)"])
        p = run("Polybius karesi", "MEETMEATTHEBRIDGE", {"direction": "Encode", "key": "", "delim": " "})
        self.assertEqual(self.find(p, "MEETMEATTHEBRIDGE", ["encoding"], depth=1), ["Polybius karesi"])
        x = " ".join(f"0x{b:02x}" for b in SHORT.encode())
        self.assertEqual(self.find(x, SHORT, ["encoding"], depth=1), ["Taban / hex çevirici"])

    def test_bacon_with_custom_symbols_and_two_symbol_7bit(self):
        bac = run("Bacon şifresi", "SECRETPLAN", {"direction": "Encode", "a_sym": "x", "b_sym": "o"})
        self.assertEqual(self.find(bac, "SECRETPLAN", ["encoding"], depth=1), ["Bacon şifresi"])
        seven = "".join(f"{b:07b}" for b in SHORT.encode()).replace("0", "#").replace("1", "*")
        self.assertEqual(self.find(seven, SHORT, ["encoding"], depth=1),
                         ["İki sembollü ikili (a/b → metin)"])

    def test_bigint_and_letter_alphabets(self):
        n = str(int.from_bytes(SHORT.encode(), "little"))
        self.assertEqual(self.find(n, SHORT, ["encoding"], depth=1), ["Büyük tamsayı ↔ bayt"])
        digits = str(int.from_bytes(SHORT.encode(), "big"))
        letters = "".join("abcdefghij"[int(d)] for d in digits)
        self.assertEqual(self.find(letters, SHORT, ["encoding"], depth=1),
                         ["★ Harf→rakam→büyük tamsayı→bayt (tek adım)"])

    def test_decoder_fixes(self):
        self.assertEqual(self.find(base64.b32encode(PT.encode()).decode().rstrip("="), PT,
                                   ["encoding"], depth=1), ["Base32"])
        self.assertEqual(self.find(base64.a85encode(PT.encode(), adobe=True).decode(), PT,
                                   ["encoding"], depth=1), ["ASCII85 / Base85"])
        self.assertEqual(self.find(";".join(str(b) for b in SHORT.encode()), SHORT,
                                   ["encoding"], depth=1), ["Ondalık (char kodları)"])

    def test_ebcdic_letters(self):
        letters = "attackatdawnholdthenorthernbridge"
        sym = run("Kod sayfası dönüştür (EBCDIC…)", letters,
                  {"src": "EBCDIC 1141 (Almanca, €)", "dst": "Windows-1252 (Batı)"})
        self.assertEqual(self.find(sym, letters, ["encoding"], depth=1),
                         ["Kod sayfası dönüştür (EBCDIC…)"])


class ShiftStepsTest(_Base):
    def test_rot47_affine_and_caesar_to_base64(self):
        self.assertEqual(self.find(run("ROT47", PT, {}), PT, ["shifts"], depth=1), ["ROT47"])
        # Affine yalnız harf sıklığı İngilizce'ye benzeyen metinde (rastlaşma indisi ≥ 0.055);
        # PT bir pangram (düz dağılım) olduğundan doğal bir cümle
        nat = "meet me at the old bridge after sunset and bring the map with you tonight"
        aff = run("Affine", nat, {"direction": "Encode", "a": 5, "b": 8})
        self.assertEqual(self.find(aff, nat, ["shifts"], depth=1), ["Affine"])
        enc = run("Caesar / ROT-N", b64(SHORT), {"direction": "Encode", "shift": 7})
        chain = self.find(enc, SHORT, ["shifts", "encoding"], depth=2)
        self.assertEqual(chain, ["Caesar / ROT-N", "Base64"])


class TranspositionStepsTest(_Base):
    def test_rail_scytale_deinterleave(self):
        # boşluksuz düz metin: Brute girdinin baş/son boşluğunu kırpar (şifreli metin boşlukla
        # bitmesin)
        nos = PT.replace(" ", "")
        rail = run("Rail Fence (zikzak)", nos, {"direction": "Encode", "rails": 4, "offset": 0})
        self.assertEqual(self.find(rail, nos, ["transposition"], depth=1), ["Rail Fence (zikzak)"])
        pt = nos[:54]                   # 54 = 6 × 9: dolgusuz
        scy = run("Scytale", pt, {"direction": "Encode", "cols": 6})
        self.assertEqual(self.find(scy, pt, ["transposition"], depth=1), ["Scytale"])
        noise = "zqxjkvbpwm" * 8
        inter = "".join(a + b for a, b in zip(PT, noise))
        self.assertEqual(self.find(inter, PT, ["transposition"], depth=1),
                         ["Süzme / ayrıştırma (her N'inci)"])

    def test_gate_skips_encoded_text(self):
        from core.ops.brute_extra import ExtraCtx, text_steps
        ctx = ExtraCtx(lambda k: k == "transposition")
        self.assertEqual(text_steps(b64(PT), ctx), [])


class ByteStepsTest(_Base):
    def test_xor1_add_rol_not(self):
        raw = PT.encode()
        self.assertEqual(self.find(b64(bytes(b ^ 0x5A for b in raw)), PT, ["bytes"], depth=1),
                         ["XOR (anahtarlı)"])
        self.assertEqual(self.find(bytes((b + 77) & 255 for b in raw).hex(), PT, ["bytes"], depth=1),
                         ["Toplama / Çıkarma (mod 256)"])
        self.assertEqual(self.find(bytes(((b << 3) | (b >> 5)) & 255 for b in raw).hex(), PT,
                                   ["bytes"], depth=1), ["Bit döndürme (ROL/ROR)"])
        # NOT ≡ XOR 0xFF: hangisi önce bulunursa
        self.assertIn(self.find(bytes(~b & 255 for b in raw).hex(), PT, ["bytes"], depth=1),
                      (["NOT (bit tersi)"], ["XOR (anahtarlı)"]))


class ClassicalKeyedTest(_Base):
    K = ["HARBOR"]

    def test_variant_beaufort_keyword_substitution_gronsfeld(self):
        vb = run("Vigenère", PT, {"direction": "Decode", "key": "HARBOR"})
        self.assertEqual(self.find(vb, PT, ["classical"], self.K, depth=1, norm=LETTERS), ["Vigenère"])
        from core.ops.brute_extra import _keyword_alphabet
        abc = _keyword_alphabet("HARBOR", "ABCDEFGHIJKLMNOPQRSTUVWXYZ")
        sub = run("Basit yerine koyma", PT, {"direction": "Encode", "key": abc})
        self.assertEqual(self.find(sub, PT, ["classical"], self.K, depth=1, norm=LETTERS),
                         ["Basit yerine koyma"])
        gro = run("Gronsfeld", PT, {"direction": "Encode", "key": "3,1,4"})
        self.assertEqual(self.find(gro, PT, ["classical"], ["3,1,4"], depth=1, norm=LETTERS),
                         ["Gronsfeld"])

    def test_bifid_period_trifid_hill_adfgvx(self):
        bif = run("Bifid", PT, {"direction": "Encode", "key": "HARBOR", "period": 5})
        self.assertEqual(self.find(bif, PT, ["classical"], self.K, depth=1,
                                   norm=lambda x: LETTERS(x).replace("J", "I")), ["Bifid"])
        from core.ops.brute_extra import _keyword_alphabet
        tabc = _keyword_alphabet("HARBOR", "ABCDEFGHIJKLMNOPQRSTUVWXYZ.")
        tri = run("Trifid", PT, {"direction": "Encode", "key": tabc, "period": 7})
        self.assertEqual(self.find(tri, PT, ["classical"], self.K, depth=1, norm=LETTERS), ["Trifid"])
        hill = run("Hill", "MEETMEATTHEUSUALPLACEATTENRATHERTHANEIGHTOCLOCK",
                   {"direction": "Encode", "matrix": "HILL", "pad": "X"})
        self.assertEqual(self.find(hill, "MEETMEATTHEUSUALPLACEATTENRATHERTHANEIGHTOCLOCK",
                                   ["classical"], ["HILL"], depth=1,
                                   norm=lambda x: LETTERS(x).rstrip("X")), ["Hill"])
        sq = _keyword_alphabet("HARBOR", "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
        adf = run("ADFGVX", PT, {"direction": "Encode", "square": sq, "key": "HARBOR"})
        self.assertEqual(self.find(adf, PT, ["classical"], self.K, depth=1, norm=LETTERS), ["ADFGVX"])

    def test_four_square_pairs_and_keyless_bifid(self):
        fs = run("Four-square", PT, {"direction": "Encode", "key1": "HARBOR", "key2": "LEMON"})
        self.assertEqual(self.find(fs, PT, ["classical"], ["HARBOR", "LEMON"], depth=1,
                                   norm=lambda x: LETTERS(x).replace("J", "I").rstrip("X")),
                         ["Four-square"])
        bif = run("Bifid", PT, {"direction": "Encode", "key": "", "period": 0})
        self.assertEqual(self.find(bif, PT, ["classical"], [], depth=1,
                                   norm=lambda x: LETTERS(x).replace("J", "I")), ["Bifid"])


class CipherKeyedTest(_Base):
    def _aes(self, kw):
        base = {"direction": "Encrypt", "iv": "0" * 32, "iv_fmt": "Hex", "padding": True,
                "in_fmt": "UTF-8", "out_fmt": "Base64"}
        return run("AES", SHORT, dict(base, **kw))

    def test_aes_ctr_iv_prefix_and_hex_key(self):
        sha = hashlib.sha256(b"HARBOR").hexdigest()
        ctr = self._aes({"key": sha, "key_fmt": "Hex", "mode": "CTR", "padding": False})
        self.assertEqual(self.find(ctr, SHORT, ["aes"], ["HARBOR"], depth=1), ["AES"])
        pre = self._aes({"key": hashlib.md5(b"HARBOR").hexdigest(), "key_fmt": "Hex", "mode": "CBC",
                         "iv": "00112233445566778899aabbccddeeff", "iv_prefix": True})
        self.assertEqual(self.find(pre, SHORT, ["aes"], ["HARBOR"], depth=1), ["AES"])
        hk = "00112233445566778899aabbccddeeff"
        hx = self._aes({"key": hk, "key_fmt": "Hex", "mode": "ECB"})
        self.assertEqual(self.find(hx, SHORT, ["aes"], [hk], depth=1), ["AES"])

    def test_openssl_aes128_and_xor_hex_key(self):
        osl = run("OpenSSL AES (enc -pass)", SHORT,
                  {"direction": "Encrypt", "password": "HARBOR", "cipher": "aes-128-cbc",
                   "md": "md5", "kdf": "EVP_BytesToKey", "in_fmt": "Base64", "out_fmt": "Base64"})
        self.assertEqual(self.find(osl, SHORT, ["openssl"], ["HARBOR"], depth=1),
                         ["OpenSSL AES (enc -pass)"])
        xk = "a1b2c3"
        x = bytes(b ^ bytes.fromhex(xk)[i % 3] for i, b in enumerate(SHORT.encode())).hex()
        self.assertEqual(self.find(x, SHORT, ["xor"], [xk], depth=1), ["XOR (anahtarlı)"])

    def test_rc4_and_chacha_nonce_prefix(self):
        rc4 = run("RC4 (ARC4)", SHORT, {"direction": "Encrypt", "key": "HARBOR", "key_fmt": "UTF-8",
                                         "in_fmt": "UTF-8", "out_fmt": "Base64"})
        self.assertEqual(self.find(rc4, SHORT, ["stream"], ["HARBOR"], depth=1), ["RC4 (ARC4)"])
        cc = run("ChaCha20", SHORT, {"direction": "Encrypt", "key": hashlib.sha256(b"HARBOR").hexdigest(),
                                      "key_fmt": "Hex", "nonce": "0102030405060708",
                                      "nonce_fmt": "Hex", "iv_prefix": True, "in_fmt": "UTF-8",
                                      "out_fmt": "Hex"})
        self.assertEqual(self.find(cc, SHORT, ["stream"], ["HARBOR"], depth=1), ["ChaCha20"])


class LimitedExpansionTest(unittest.TestCase):
    def test_no_keyed_cipher_after_a_limited_step(self):
        """Kısıtlı adım (kaydırma, transpozisyon, bayt, ckey…) çıktısına anahtarlı şifre
        uygulanmaz; aynı gruptan iki adım art arda gelmez."""
        from core.ops.brute_extra import KEYLESS_TOOL_NAMES
        ct = run("Rail Fence (zikzak)", PT, {"direction": "Encode", "rails": 3, "offset": 0})
        res = unified_brute(ct, ["HARBOR", "LEMON"], depth=3, max_nodes=30000)
        keyless = ({n for n, _f in A.DECODERS} | set(KEYLESS_TOOL_NAMES) | {"Spiral kodlama"}
                   | {"ROT47", "Affine", "Rail Fence (zikzak)", "Scytale",
                      "Süzme / ayrıştırma (her N'inci)", "Konum seç (asal, Fibonacci…)",
                      "XOR (anahtarlı)", "Toplama / Çıkarma (mod 256)", "Bit döndürme (ROL/ROR)",
                      "NOT (bit tersi)", "Bifid", "Four-square"})
        trans = {"Rail Fence (zikzak)", "Scytale", "Süzme / ayrıştırma (her N'inci)",
                 "Konum seç (asal, Fibonacci…)"}
        for _sc, steps in res["ranked"] + res["other"]:
            for prev, nxt in zip(steps, steps[1:]):
                if prev[0] in trans:
                    self.assertNotIn(nxt[0], trans, "transpozisyon∘transpozisyon")
                    self.assertIn(nxt[0], keyless, f"kısıtlı adımdan sonra {nxt[0]}")


class ReviewRegressionTest(unittest.TestCase):
    """v1.38 inceleme bulguları."""

    def test_text_first_reached_by_a_scan_still_becomes_a_key(self):
        y = "secretpassphrase"
        ct = bytes(c ^ 0x2A for c in y.encode()).hex()
        res = unified_brute(ct, ["*"], depth=3, max_nodes=60000,
                            enabled=only("encoding", "xor", "bytes"))
        self.assertIn(y, res["keys"])

    def test_long_input_stops_promptly(self):
        import random
        import time
        rnd = random.Random(5)
        t = "".join(rnd.choice("0123456789abcdef") for _ in range(200_000))
        t0 = time.monotonic()
        res = unified_brute(t, ["HARBOR", "KEY"], depth=2,
                            should_stop=lambda: time.monotonic() - t0 > 3)
        self.assertEqual(res["stop_reason"], "user")
        self.assertLess(time.monotonic() - t0, 10)

    def test_aes_iv_prefix_with_separated_hex(self):
        from Crypto.Cipher import AES as _AES
        from Crypto.Util.Padding import pad as _pad
        key = hashlib.sha256(b"HARBOR").digest()
        iv = bytes(range(16))
        ct = iv + _AES.new(key, _AES.MODE_CBC, iv).encrypt(_pad(SHORT.encode(), 16))
        res = unified_brute(":".join(f"{b:02x}" for b in ct), ["HARBOR"], depth=1,
                            enabled=only("aes"))
        self.assertIn(SHORT, [st[-1][2] for _s, st in res["ranked"]])

    def test_gcm_prefix_requires_12_byte_nonce(self):
        op = R.get("AES")
        d = {p.name: p.default for p in op.params()}
        d.update(mode="GCM", key="gizli-anahtar-16", key_fmt="UTF-8", iv_prefix=True)
        with self.assertRaises(ValueError):
            op.run(SHORT, dict(d, direction="Encrypt", in_fmt="UTF-8", out_fmt="Base64"))
        d["iv"] = "00" * 12
        e = op.run(SHORT, dict(d, direction="Encrypt", in_fmt="UTF-8", out_fmt="Base64"))
        self.assertEqual(op.run(e, dict(d, direction="Decrypt", in_fmt="Base64",
                                        out_fmt="UTF-8")), SHORT)

    def test_mixed_digit_gronsfeld_is_limited(self):
        from core.ops.brute_extra import ExtraCtx, keyed_steps
        ctx = ExtraCtx(lambda k: k == "classical")
        got = [q for q in keyed_steps(PT.upper(), "word12key", ctx, True) if q[0] == "Gronsfeld"]
        self.assertTrue(got)
        self.assertTrue(all(q[4] == "ckey" for q in got))


if __name__ == "__main__":
    unittest.main()
