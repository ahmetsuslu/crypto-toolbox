"""v1.35: kayıpsız ham baytlar — çözülemeyen baytlar U+FFFD'ye çökmez, birebir geri döner."""
from tests import _env  # noqa: F401

import base64
import hashlib
import os
import random
import unittest

from core import rawbytes as R
from core.util import to_bytes, from_bytes


class RawBytesTest(unittest.TestCase):
    def test_every_byte_round_trips(self):
        allb = bytes(range(256))
        self.assertEqual(R.encode_lossless(R.decode_lossless(allb)), allb)
        rnd = random.Random(5)
        for _ in range(300):
            b = bytes(rnd.randrange(256) for _ in range(rnd.randrange(1, 400)))
            self.assertEqual(R.encode_lossless(R.decode_lossless(b)), b)

    def test_valid_text_untouched_and_distinct_bytes_stay_distinct(self):
        b = "Merhaba çğış ".encode() + bytes([0xCE, 0xC8, 0x2C, 0xCE, 0xF8]) + b" son"
        t = R.decode_lossless(b)
        self.assertTrue(t.startswith("Merhaba çğış ") and t.endswith(" son"))
        self.assertEqual(R.raw_count(t), 4)
        self.assertEqual(len({c for c in t if R.is_raw(c)}), 3, "CE, C8, F8 ayrı kalır")
        self.assertEqual(R.to_display(t), "Merhaba çğış ÎÈ,Îø son")
        self.assertEqual(len(R.to_display(t)), len(t))
        self.assertEqual(R.scoring_view(t).count("�"), 4)

    def test_util_formats_are_lossless(self):
        b = os.urandom(500)
        self.assertEqual(to_bytes(from_bytes(b, "UTF-8"), "UTF-8"), b)
        # Latin-1 girişi: ASCII + ham baytlar birebir (rastgele baytta geçerli UTF-8 harfi Latin-1'de
        # olmayabilir; o durumda araç zaten açık bir hata verir)
        hi = bytes([0x41, 0xCE, 0xF8, 0x2C, 0xC1, 0xFF, 0x80])
        self.assertEqual(to_bytes(from_bytes(hi, "UTF-8"), "Latin-1"), hi)
        self.assertEqual(from_bytes(to_bytes(from_bytes(b, "UTF-8"), "UTF-8"), "Hex"), b.hex())

    def test_openssl_mixed_plaintext_survives_into_next_tool(self):
        from core.ops.modern import OpenSSLAESOp, _HAVE
        if not _HAVE:
            self.skipTest("cryptography yok")
        from tests.test_signatures import salted
        pt = (b"I've been waiting for you.\r\n\r\n" + bytes(random.Random(2).choice(
            [0xCE, 0xC8, 0xF8, 0xC1, 0x2C, 0x25, 0x5F]) for _ in range(300)) + b"\r\n\r\nend")
        pw = hashlib.sha256(b"pw").hexdigest()
        ct = salted(pt, pw, random.Random(3))
        op = OpenSSLAESOp()
        vals = {p.name: p.default for p in (op.params() if callable(op.params) else op.params)}
        vals.update(password=pw, out_fmt="UTF-8")
        text = op.run(ct, vals)
        self.assertNotIn("�", text)
        self.assertEqual(to_bytes(text, "UTF-8"), pt, "sonraki araca birebir baytlar gider")
        self.assertEqual(base64.b64decode(base64.b64encode(to_bytes(text, "UTF-8"))), pt)

    def test_magic_candidate_keeps_raw_bytes(self):
        from core.ops.analysis import AutoAnalyzeOp
        raw = "Bugün hava çok güzel, yarın da öyle olacak ve deniz çok sakin".encode("cp1254")
        st = AutoAnalyzeOp().rich(base64.b64encode(raw).decode(), {"depth": 2, "time_budget": None})
        texts = [s[-1][2] for _sc, s in st["ranked"]] + [s[-1][2] for _sc, s in st.get("other", [])]
        self.assertIn(R.decode_lossless(raw), texts)
        self.assertIn(raw, [R.encode_lossless(t) for t in texts])

    def test_hexdump(self):
        d = R.hexdump(bytes([0xCE, 0xC8]) + b",ab" + bytes(range(12)))
        self.assertTrue(d.startswith("00000000  ce c8 2c 61 62 00 01 02  03 04"))
        self.assertIn("|ÎÈ,ab", d)


class RawBytesRegressionTest(unittest.TestCase):
    """İnceleme bulguları (v1.35)."""

    def test_binary_containing_pua_utf8_round_trips(self):
        # U+F780–U+F7FF'nin geçerli UTF-8 karşılıkları (EF 9E/9F xx) ikili veride kendiliğinden çıkar
        b = b"AB\xef\x9e\x80CD\xef\x9f\xbf"
        self.assertEqual(R.encode_lossless(R.decode_lossless(b)), b)
        rnd = random.Random(9)
        for _ in range(20):
            data = bytes(rnd.randrange(256) for _ in range(20000))
            self.assertEqual(R.encode_lossless(R.decode_lossless(data)), data)

    def test_url_decode_is_lossless(self):
        from core.ops.encoding import URLOp
        op = URLOp()
        dec = op.run("%CE%C8%2Cabc+x", {"direction": "Decode", "plus": False})
        self.assertEqual(R.encode_lossless(dec), b"\xce\xc8,abc+x")
        self.assertEqual(op.run(dec, {"direction": "Encode", "plus": False}), "%CE%C8%2Cabc%2Bx")
        self.assertEqual(R.encode_lossless(op.run("a+%FF", {"direction": "Decode", "plus": True})), b"a \xff")

    def test_xor_brute_keeps_raw_bytes(self):
        from core.ops.bitwise import XORBruteOp
        op = XORBruteOp()
        vals = {p.name: p.default for p in (op.params() if callable(op.params) else op.params)}
        vals.update(in_fmt="Hex", printable=False)
        line = op.run("CEC84142", vals).splitlines()[0]
        self.assertEqual(R.encode_lossless(line.split(": ", 1)[1]), b"\xce\xc8AB")

    def test_radix_text_input_uses_original_bytes(self):
        from core.ops.transform import RadixOp
        op = RadixOp()
        vals = {p.name: p.default for p in (op.params() if callable(op.params) else op.params)}
        self.assertEqual(op.run(R.decode_lossless(b"\xce\xc8AB"), vals), "cec84142")

    def test_magic_xor_leaf_on_raw_text(self):
        import core.ops.analysis as A
        x = bytes(c ^ 0xAA for c in b"The quick brown fox jumps over the lazy dog and keeps running far")
        self.assertTrue(any("quick brown" in r[2] for r in A._magic_leaf(R.decode_lossless(x), 5)))


if __name__ == "__main__":
    unittest.main()
