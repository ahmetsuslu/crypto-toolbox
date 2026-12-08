"""OpenSSL AES (enc -pass): gerçek `openssl` ile birebir uyum + sha256hex parola kuralı."""
from tests import _env  # noqa: F401

import hashlib
import shutil
import subprocess
import unittest

from core.ops.modern import OpenSSLAESOp

HAVE_OPENSSL = shutil.which("openssl") is not None
PLAIN = "the seed is planted"
ANSWER = "causality"


def _openssl_encrypt(password: str) -> str:
    return subprocess.run(
        ["openssl", "enc", "-aes-256-cbc", "-md", "sha256", "-pass", "pass:" + password, "-a", "-salt"],
        input=PLAIN.encode(), capture_output=True, check=True).stdout.decode()


def _params(password, pw_sha256=False, direction="Decrypt"):
    return {"direction": direction, "password": password, "pw_sha256": pw_sha256,
            "cipher": "aes-256-cbc", "md": "sha256", "in_fmt": "Base64", "out_fmt": "UTF-8"}


class OpenSSLAESTest(unittest.TestCase):
    def setUp(self):
        self.op = OpenSSLAESOp()

    def test_own_roundtrip(self):
        enc = self.op.run(PLAIN, {**_params("parola", direction="Encrypt"), "in_fmt": "UTF-8", "out_fmt": "Base64"})
        self.assertTrue(enc.startswith("U2FsdGVkX1"), "çıktı 'Salted__' başlığıyla başlamalı")
        self.assertEqual(self.op.run(enc, _params("parola")), PLAIN)

    @unittest.skipUnless(HAVE_OPENSSL, "openssl kurulu değil")
    def test_decrypts_real_openssl_output(self):
        pwhex = hashlib.sha256(ANSWER.encode()).hexdigest()
        enc = _openssl_encrypt(pwhex)
        self.assertEqual(self.op.run(enc, _params(pwhex)), PLAIN)

    @unittest.skipUnless(HAVE_OPENSSL, "openssl kurulu değil")
    def test_pw_sha256_applies_gsmg_envelope_rule(self):
        pwhex = hashlib.sha256(ANSWER.encode()).hexdigest()
        enc = _openssl_encrypt(pwhex)
        self.assertEqual(self.op.run(enc, _params(ANSWER, pw_sha256=True)), PLAIN,
                         "cevap + 'sha256hex yap' = parola sha256hex(cevap)")

    @unittest.skipUnless(HAVE_OPENSSL, "openssl kurulu değil")
    def test_wrong_password_does_not_yield_plaintext(self):
        enc = _openssl_encrypt(hashlib.sha256(ANSWER.encode()).hexdigest())
        try:
            out = self.op.run(enc, _params(ANSWER, pw_sha256=False))
        except Exception:
            return      # hata vermesi de kabul (yanlış parola)
        self.assertNotEqual(out, PLAIN)

    # --- modern-4: geçersiz dolgu (yanlış parola) arayüz varsayılanında hata verir

    def test_strict_pad_is_gui_default(self):
        prm = next(x for x in self.op.params() if x.name == "strict_pad")
        self.assertEqual(prm.ptype, "bool")
        self.assertIs(prm.default, True)

    def _own_ciphertext(self, password="dogru", out_fmt="Base64"):
        return self.op.run("gizli mesaj burada", {**_params(password, direction="Encrypt"), "out_fmt": out_fmt})

    def _wrong_passwords(self, enc, n=6):
        """Dolgusu gerçekten bozulan yanlış parolalar (≈1/256 tesadüfen geçerli olabilir → atla)."""
        out = []
        for i in range(40):
            pw = f"yanlis{i}"
            if len(self.op.run(enc, {**_params(pw), "out_fmt": "Hex"})) == 64:   # dolgu sökülmedi
                out.append(pw)
            if len(out) == n:
                break
        return out

    def test_wrong_password_raises_when_strict(self):
        enc = self._own_ciphertext()
        bad = self._wrong_passwords(enc)
        self.assertTrue(bad)
        for pw in bad:
            with self.assertRaises(ValueError) as cm:
                self.op.run(enc, {**_params(pw), "strict_pad": True})
            self.assertIn("Dolgu geçersiz", str(cm.exception))
            self.assertIn("pbkdf2", str(cm.exception))

    def test_wrong_password_lenient_without_the_key(self):
        # analysis.py ve eski kayıtlar 'strict_pad' göndermez → eski (hoşgörülü) davranış
        enc = self._own_ciphertext()
        for pw in self._wrong_passwords(enc):
            raw = self.op.run(enc, {**_params(pw), "out_fmt": "Hex"})
            self.assertEqual(raw, self.op.run(enc, {**_params(pw), "out_fmt": "Hex", "strict_pad": False}))

    def test_correct_password_unaffected_by_strict(self):
        enc = self._own_ciphertext()
        self.assertEqual(self.op.run(enc, {**_params("dogru"), "strict_pad": True}), "gizli mesaj burada")

    def test_old_saved_node_keeps_lenient_output_via_legacy_defaults(self):
        # 'strict_pad' eklenmeden önce kaydedilmiş düğüm (anahtar yok): arayüz eksik anahtarı
        # legacy_defaults ile doldurunca yanlış parolalı eski düğüm eski ham çıktısını verir
        self.assertEqual(dict(self.op.legacy_defaults), {"strict_pad": False})
        enc = self._own_ciphertext()
        d = {prm.name: prm.default for prm in self.op.params()}
        for pw in self._wrong_passwords(enc, n=3):
            saved = {**_params(pw), "out_fmt": "Hex"}
            restored = {**d, **self.op.legacy_defaults, **saved}
            self.assertEqual(self.op.run(enc, restored), self.op.run(enc, saved))
            with self.assertRaises(ValueError):
                self.op.run(enc, {**d, **saved})

    @unittest.skipUnless(HAVE_OPENSSL, "openssl kurulu değil")
    def test_gsmg_rule_with_gui_defaults(self):
        # Arayüzün gönderdiği tam sözlük (varsayılanlar + parola + sha256hex kutusu)
        d = {prm.name: prm.default for prm in self.op.params()}
        enc = _openssl_encrypt(hashlib.sha256(ANSWER.encode()).hexdigest())
        self.assertEqual(self.op.run(enc, {**d, "password": ANSWER, "pw_sha256": True}), PLAIN)

    @unittest.skipUnless(HAVE_OPENSSL, "openssl kurulu değil")
    def test_pbkdf2_data_is_reported_not_silently_garbled(self):
        enc = subprocess.run(
            ["openssl", "enc", "-aes-256-cbc", "-md", "sha256", "-pbkdf2", "-pass", "pass:dogru", "-a"],
            input=b"gizli mesaj burada, yeterince uzun bir metin", capture_output=True, check=True).stdout.decode()
        try:
            out = self.op.run(enc, {**_params("dogru"), "strict_pad": True})
        except ValueError as e:
            self.assertIn("pbkdf2", str(e))
        else:                       # ≈1/256: dolgu tesadüfen geçerli
            self.assertNotIn("gizli mesaj", out)
        self.assertIn("pbkdf2", self.op.description)

    # --- modern-6: Encrypt'te formatların davranışı belgeli; hex 'Salted__' girdisi tanınır

    def test_hex_salted_input_decrypts_with_default_base64_format(self):
        enc_hex = self._own_ciphertext(out_fmt="Hex")
        self.assertTrue(enc_hex.startswith("53616c7465645f5f"))
        for variant in (enc_hex, enc_hex.upper(), enc_hex + "\n"):
            self.assertEqual(self.op.run(variant, {**_params("dogru"), "strict_pad": True}),
                             "gizli mesaj burada")
        self.assertEqual(self.op.run(enc_hex, {**_params("dogru"), "in_fmt": "Hex"}), "gizli mesaj burada")

    def test_base64_input_still_base64(self):
        enc = self._own_ciphertext()
        self.assertEqual(self.op.run(enc, _params("dogru")), "gizli mesaj burada")

    def test_encrypt_format_behaviour_is_documented(self):
        prm = {x.name: x for x in self.op.params()}
        self.assertEqual(prm["in_fmt"].default, "Base64")
        self.assertEqual(prm["out_fmt"].default, "UTF-8")
        self.assertIn("Encrypt", prm["in_fmt"].help)
        self.assertIn("UTF-8", prm["in_fmt"].help)
        self.assertIn("Encrypt", prm["out_fmt"].help)
        self.assertIn("-A", self.op.description)

    def test_encrypt_text_output_choice_falls_back_to_base64(self):
        for fmt in ("UTF-8", "Latin-1", "Base64"):
            enc = self.op.run(PLAIN, {**_params("p", direction="Encrypt"), "out_fmt": fmt})
            self.assertTrue(enc.startswith("U2FsdGVkX1"), fmt)

    @unittest.skipUnless(HAVE_OPENSSL, "openssl kurulu değil")
    def test_real_openssl_decrypts_our_output(self):
        enc = self.op.run(PLAIN, _params("parola", direction="Encrypt"))
        out = subprocess.run(
            ["openssl", "enc", "-d", "-aes-256-cbc", "-md", "sha256", "-pass", "pass:parola", "-a", "-A"],
            input=enc.encode(), capture_output=True, check=True).stdout.decode()
        self.assertEqual(out, PLAIN)


if __name__ == "__main__":
    unittest.main()
