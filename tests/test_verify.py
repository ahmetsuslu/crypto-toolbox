"""v1.39: şifre çözme sonucunun doğrulama satırı (core/verify.py + Çıktı bandı + aday ayrıntısı).
Yalnız genel deneme verisi."""
from tests import _env

import hashlib
import itertools
import unittest

from core.ops import build_registry
from core.verify import assess, assess_step, format_line, pkcs7_len, flow_lines

R = build_registry()
MSG = "attack at dawn and hold the northern bridge until noon"
OSL = "OpenSSL AES (enc -pass)"


def osl_kw(**over):
    kw = {"direction": "Encrypt", "password": "HARBOR", "cipher": "aes-256-cbc", "md": "sha256",
          "kdf": "EVP_BytesToKey", "iter": 10000, "strict_pad": True, "pw_sha256": False,
          "in_fmt": "Base64", "out_fmt": "Base64"}
    kw.update(over)
    return kw


class CoreTest(unittest.TestCase):
    def test_pkcs7(self):
        self.assertEqual(pkcs7_len(b"A" * 12 + b"\x04" * 4, 16), 4)
        self.assertEqual(pkcs7_len(b"A" * 15 + b"\x01", 16), 1)
        self.assertIsNone(pkcs7_len(b"A" * 14 + b"\x01\x02", 16))
        self.assertIsNone(pkcs7_len(b"A" * 15 + b"\x00", 16))
        self.assertIsNone(pkcs7_len(b"A" * 15, 16))

    def test_levels(self):
        self.assertEqual(assess(MSG, pad_len=10)["level"], "strong")
        self.assertEqual(assess("\x01\x9f\x33", pad_len=1)["level"], "chance")
        self.assertEqual(assess("x", pad_len=0)["level"], "chance")
        self.assertIn("geçersiz", assess("x", pad_len=0)["verdict"])
        self.assertEqual(assess("x", kind="mac", mac_ok=True)["level"], "strong")
        hexkey = hashlib.sha256(b"k").hexdigest()
        a = assess(hexkey, kind="stream")
        self.assertEqual(a["charset"], "hex")
        self.assertLess(a["log10"], -60)

    def test_mostly_printable_counts(self):
        raw = MSG * 3 + ""          # iki ham bayt
        self.assertLess(assess(raw, kind="stream")["log10"], -20)

    def test_format_line(self):
        line = format_line(assess(MSG, pad_len=1))
        self.assertTrue(line.startswith("Doğrulama: dolgu 1 bayt (tek başına kanıt değil)"))
        self.assertIn("tesadüf ihtimali ≈ 10⁻", line)


class StepTest(unittest.TestCase):
    def setUp(self):
        self.op = R.get(OSL)
        self.ct = self.op.run(MSG, osl_kw())

    def test_right_password_is_strong(self):
        d = osl_kw(direction="Decrypt", out_fmt="UTF-8")
        a = assess_step(self.op, d, self.ct, self.op.run(self.ct, d))
        self.assertEqual(a["level"], "strong")
        self.assertGreaterEqual(a["pad"], 1)

    def test_lucky_wrong_password_is_flagged(self):
        """Yanlış parola, tesadüfen geçerli dolgu (çoğunlukla 1 bayt) verince bile 'kesin' değil."""
        for i in itertools.count():
            d = osl_kw(direction="Decrypt", out_fmt="UTF-8", password=f"yanlis{i}")
            try:
                out = self.op.run(self.ct, d)
                break
            except ValueError:
                continue
        a = assess_step(self.op, d, self.ct, out)
        self.assertIn(a["level"], ("chance", "weak"))

    def test_invalid_padding_without_strict(self):
        d = osl_kw(direction="Decrypt", out_fmt="UTF-8", password="yanlis", strict_pad=False)
        out = self.op.run(self.ct, d)
        a = assess_step(self.op, d, self.ct, out)
        if a["pad"] == 0:
            self.assertIn("GEÇERSİZ", format_line(a))

    def test_non_decrypt_steps_are_ignored(self):
        self.assertIsNone(assess_step(self.op, osl_kw(), MSG, self.ct))       # Encrypt
        self.assertIsNone(assess_step(R.get("Base64"), {"direction": "Decode"}, "eA==", "x"))

    def test_aes_ctr_is_content_only_and_gcm_is_mac(self):
        aes = R.get("AES")
        kw = {"direction": "Encrypt", "key": hashlib.sha256(b"k").hexdigest(), "key_fmt": "Hex",
              "mode": "CTR", "iv": "0" * 32, "iv_fmt": "Hex", "padding": False,
              "in_fmt": "UTF-8", "out_fmt": "Base64"}
        c = aes.run(MSG, kw)
        d = dict(kw, direction="Decrypt", in_fmt="Base64", out_fmt="UTF-8")
        a = assess_step(aes, d, c, aes.run(c, d))
        self.assertEqual(a["kind"], "stream")
        self.assertIsNone(a["pad"])
        g = dict(kw, mode="GCM", iv="00" * 12)
        c = aes.run(MSG, g)
        dg = dict(g, direction="Decrypt", in_fmt="Base64", out_fmt="UTF-8")
        self.assertEqual(assess_step(aes, dg, c, aes.run(c, dg))["kind"], "mac")

    def test_flow_lines(self):
        d = osl_kw(direction="Decrypt", out_fmt="UTF-8")
        out = self.op.run(self.ct, d)
        steps = [(OSL, "parola=HARBOR", out, {"op": OSL, "values": d})]
        lines = flow_lines(steps, self.ct)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith(f"1. adım ({OSL}, tek anahtar için) — Doğrulama:"))
        self.assertEqual(flow_lines([("Base64", "—", "x")], "eA=="), [])


class ReviewRegressionTest(unittest.TestCase):
    """v1.39 inceleme bulguları."""

    def _aes(self):
        aes = R.get("AES")
        base = {p.name: p.default for p in aes.params()}
        return aes, base

    def test_wrong_key_hex_rendering_is_not_evidence(self):
        aes, base = self._aes()
        ct = aes.run(MSG, dict(base, direction="Encrypt", key="0123456789abcdef", mode="CTR",
                               in_fmt="UTF-8", out_fmt="Hex"))
        for fmt in ("Oto (yöne göre)", "Hex", "Base64"):
            d = dict(base, direction="Decrypt", key="WRONGWRONGWRONG!", mode="CTR", in_fmt="Hex",
                     out_fmt=fmt)
            with self.subTest(fmt=fmt):
                a = assess_step(aes, d, ct, aes.run(ct, d))
                self.assertEqual(a["level"], "chance", format_line(a))
                self.assertIsNone(a["signature"])
        rc4 = R.get("RC4 (ARC4)")
        rb = {p.name: p.default for p in rc4.params()}
        c = rc4.run(MSG, dict(rb, direction="Encrypt", key="dogru", in_fmt="UTF-8", out_fmt="Hex"))
        d = dict(rb, direction="Decrypt", key="yanlis", in_fmt="Hex")
        self.assertEqual(assess_step(rc4, d, c, rc4.run(c, d))["level"], "chance")
        d = dict(rb, direction="Decrypt", key="dogru", in_fmt="Hex")
        self.assertEqual(assess_step(rc4, d, c, rc4.run(c, d))["level"], "strong")

    def test_right_key_on_unpadded_data_is_not_called_wrong(self):
        aes, base = self._aes()
        pt = "The seed is planted. This block was encrypted with -nopad!!!!!!!"
        self.assertEqual(len(pt), 64)
        ct = aes.run(pt, dict(base, direction="Encrypt", key="0123456789abcdef", mode="CBC",
                              padding=False, in_fmt="UTF-8", out_fmt="Hex"))
        d = dict(base, direction="Decrypt", key="0123456789abcdef", mode="CBC", padding=True,
                 strict_pad=False, in_fmt="Hex", out_fmt="UTF-8")
        a = assess_step(aes, d, ct, aes.run(ct, d))
        self.assertEqual(a["pad"], 0)
        self.assertEqual(a["level"], "weak")
        self.assertIn("dolgusuz", a["verdict"])
        self.assertNotIn("yanlış", a["verdict"])

    def test_pbkdf2_derivation_is_cached(self):
        import time
        op = R.get(OSL)
        kw = osl_kw(kdf="PBKDF2", iter=300000)
        ct = op.run(MSG, kw)
        d = dict(kw, direction="Decrypt", out_fmt="UTF-8")
        op.run(ct, d)
        t = time.perf_counter()
        a = assess_step(op, d, ct, op.run(ct, d))
        self.assertLess(time.perf_counter() - t, 0.2)
        self.assertEqual(a["level"], "strong")


class WindowBandTest(unittest.TestCase):
    def setUp(self):
        self.w = _env.make_window()

    def tearDown(self):
        _env.close_window(self.w)

    def test_band_for_openssl_decrypt_only(self):
        w = self.w
        ct = R.get(OSL).run(MSG, osl_kw())
        w._select_tool_by_name(OSL)
        w.params.set_values(dict(w.params.values(), direction="Decrypt", password="HARBOR",
                                 in_fmt="Base64", out_fmt="UTF-8"))
        w.input.setPlainText(ct)
        w.run_btn.click()
        _env.pump(30)
        self.assertEqual(w.output.toPlainText(), MSG)
        self.assertFalse(w.verify_band.isHidden())
        self.assertIn("kesin sayılır", w.verify_band.text())
        w.live_chk.setChecked(False)
        w.input.setPlainText(ct + " ")          # girdi değişti, çalıştırılmadı → hüküm kalkar
        _env.pump(30)
        self.assertTrue(w.verify_band.isHidden())
        w._select_tool_by_name("ROT13")
        w.input.setPlainText("uryyb")
        w.run_btn.click()
        _env.pump(30)
        self.assertTrue(w.verify_band.isHidden())


class CandidateDetailTest(unittest.TestCase):
    def test_detail_shows_verification_for_decrypt_steps(self):
        _env.qapp()
        from core.ops.analysis import unified_brute, BRUTE_FAMILIES
        from gui.candidates import CandidateTable as CandidatePanel
        ct = R.get(OSL).run(MSG, osl_kw())
        res = unified_brute(ct, ["HARBOR"], depth=1,
                            enabled={k: k == "openssl" for k, _l in BRUTE_FAMILIES})
        panel = CandidatePanel()
        try:
            panel.set_result(res, ct)
            panel.select_row(0)
            _env.pump(20)
            self.assertEqual(panel.current_candidate()["result"], MSG)
            text = panel.detail.toPlainText()
            self.assertTrue(text.startswith(f"1. adım ({OSL}, tek anahtar için) — Doğrulama:"),
                            text[:120])
            self.assertIn("kesin sayılır", text)
        finally:
            panel.deleteLater()
            _env.pump(10)


if __name__ == "__main__":
    unittest.main()
