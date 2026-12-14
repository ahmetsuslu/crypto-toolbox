"""Modern şifreler: standart test vektörleri (NIST SP800-38A), varsayılanlarla gidiş-dönüş,
dolgu denetimi, IV/nonce ele alınışı, GCM ve RSA hata iletileri."""
from tests import _env  # noqa: F401

import base64
import shutil
import subprocess
import unittest

from Crypto.Cipher import AES, DES, PKCS1_v1_5
from Crypto.PublicKey import RSA

from core.ops.modern import (AESOp, DESOp, DES3Op, BlowfishOp, CAST5Op, RC4Op,
                             ChaCha20Op, Salsa20Op, RSAOp, OpenSSLAESOp)

HAVE_OPENSSL = shutil.which("openssl") is not None
AUTO = "Oto (yöne göre)"

# NIST SP800-38A ortak değerleri
NIST_KEY = "2b7e151628aed2a6abf7158809cf4f3c"
NIST_IV = "000102030405060708090a0b0c0d0e0f"
NIST_PT = "6bc1bee22e409f96e93d7e117393172a"

BLOCK_OPS = [AESOp, DESOp, DES3Op, BlowfishOp, CAST5Op]
STREAM_OPS = [RC4Op, ChaCha20Op, Salsa20Op]


def defaults(op):
    """Aracın params() varsayılanları (arayüzün ilk açılışta gönderdiği sözlük)."""
    return {prm.name: prm.default for prm in op.params()}


def aes(**over):
    p = {"direction": "Encrypt", "key": NIST_KEY, "key_fmt": "Hex", "mode": "CBC",
         "iv": NIST_IV, "iv_fmt": "Hex", "padding": False, "in_fmt": "Hex", "out_fmt": "Hex"}
    p.update(over)
    return p


def param(op, name):
    return next(prm for prm in op.params() if prm.name == name)


class CTRModeTest(unittest.TestCase):
    """modern-1: CTR, IV'nin TAMAMINI başlangıç sayaç bloğu olarak kullanır."""

    def test_nist_sp800_38a_f51(self):
        out = AESOp().run(NIST_PT, aes(mode="CTR", iv="f0f1f2f3f4f5f6f7f8f9fafbfcfdfeff"))
        self.assertEqual(out, "874d6191b620e3261bef6864990db6ce")

    def test_nist_vector_decrypts(self):
        out = AESOp().run("874d6191b620e3261bef6864990db6ce",
                          aes(direction="Decrypt", mode="CTR", iv="f0f1f2f3f4f5f6f7f8f9fafbfcfdfeff"))
        self.assertEqual(out, NIST_PT)

    def test_second_half_of_iv_matters(self):
        a = AESOp().run(NIST_PT, aes(mode="CTR", iv="000102030405060708090a0b0c0d0e0f"))
        b = AESOp().run(NIST_PT, aes(mode="CTR", iv="0001020304050607ffffffffffffffff"))
        self.assertNotEqual(a, b)

    def test_counter_carries_across_whole_block(self):
        # ff..ff sayacı ikinci blokta 00..00'a sarar (OpenSSL ile aynı)
        key = bytes.fromhex(NIST_KEY)
        ecb = AES.new(key, AES.MODE_ECB)
        pt = bytes(range(32))
        ks = ecb.encrypt(b"\xff" * 16) + ecb.encrypt(b"\x00" * 16)
        want = bytes(x ^ y for x, y in zip(pt, ks)).hex()
        self.assertEqual(AESOp().run(pt.hex(), aes(mode="CTR", iv="ff" * 16)), want)

    def test_des_ctr_full_block_counter(self):
        key, iv = b"8bytekey", bytes.fromhex("00010203fffffffe")
        ecb = DES.new(key, DES.MODE_ECB)
        pt = b"hello world, des"
        ks = ecb.encrypt(iv) + ecb.encrypt(bytes.fromhex("00010203ffffffff"))
        want = bytes(x ^ y for x, y in zip(pt, ks)).hex()
        p = {"direction": "Encrypt", "key": "8bytekey", "key_fmt": "UTF-8", "mode": "CTR",
             "iv": iv.hex(), "iv_fmt": "Hex", "padding": True, "in_fmt": "UTF-8", "out_fmt": "Hex"}
        self.assertEqual(DESOp().run(pt.decode(), p), want)

    def test_wrong_iv_length_is_an_explicit_error(self):
        for iv in ("0001020304050607", "00" * 21):
            with self.assertRaises(ValueError) as cm:
                AESOp().run(NIST_PT, aes(mode="CTR", iv=iv))
            self.assertIn("CTR", str(cm.exception))
            self.assertIn("16", str(cm.exception))

    def test_empty_iv_is_zero_counter(self):
        self.assertEqual(AESOp().run(NIST_PT, aes(mode="CTR", iv="")),
                         AESOp().run(NIST_PT, aes(mode="CTR", iv="00" * 16)))

    @unittest.skipUnless(HAVE_OPENSSL, "openssl kurulu değil")
    def test_matches_openssl(self):
        pt = b"hello world hello world"
        want = subprocess.run(["openssl", "enc", "-aes-128-ctr", "-K", NIST_KEY, "-iv", NIST_IV],
                              input=pt, capture_output=True, check=True).stdout.hex()
        self.assertEqual(AESOp().run(pt.decode(), aes(mode="CTR", in_fmt="UTF-8")), want)


class CFBModeTest(unittest.TestCase):
    """modern-2: 'CFB' = tam blok geri besleme (CFB-128 / CFB-64); eski davranış 'CFB8'."""

    def test_cfb_is_cfb128_nist_f313(self):
        self.assertEqual(AESOp().run(NIST_PT, aes(mode="CFB")), "3b3fd92eb72dad20333449f8e83cfb4a")

    def test_cfb128_decrypt(self):
        self.assertEqual(AESOp().run("3b3fd92eb72dad20333449f8e83cfb4a", aes(direction="Decrypt", mode="CFB")),
                         NIST_PT)

    def test_cfb8_nist_f37(self):
        out = AESOp().run("6bc1bee22e409f96e93d7e117393172aae2d", aes(mode="CFB8"))
        self.assertEqual(out, "3b79424c9c0dd436bace9e0ed4586a4f32b9")

    def test_cfb_partial_last_block(self):
        pt = "merhaba dünya, tam blok olmayan uzunluk"
        p = aes(mode="CFB", in_fmt="UTF-8")
        ct = AESOp().run(pt, p)
        self.assertEqual(len(ct) // 2, len(pt.encode()))
        self.assertEqual(AESOp().run(ct, aes(direction="Decrypt", mode="CFB", out_fmt="UTF-8")), pt)

    def test_des_cfb_is_cfb64(self):
        key, iv = b"8bytekey", bytes.fromhex("0001020304050607")
        ecb = DES.new(key, DES.MODE_ECB)
        pt = b"sixteen byte msg"
        c1 = bytes(x ^ y for x, y in zip(pt[:8], ecb.encrypt(iv)))
        c2 = bytes(x ^ y for x, y in zip(pt[8:], ecb.encrypt(c1)))
        p = {"direction": "Encrypt", "key": "8bytekey", "key_fmt": "UTF-8", "mode": "CFB",
             "iv": iv.hex(), "iv_fmt": "Hex", "padding": True, "in_fmt": "UTF-8", "out_fmt": "Hex"}
        self.assertEqual(DESOp().run(pt.decode(), p), (c1 + c2).hex())

    def test_cfb8_offered_by_every_block_cipher(self):
        for cls in BLOCK_OPS:
            choices = param(cls(), "mode").choices
            self.assertIn("CFB8", choices, cls.name)
            self.assertIn("CFB", choices, cls.name)

    @unittest.skipUnless(HAVE_OPENSSL, "openssl kurulu değil")
    def test_matches_openssl(self):
        pt = b"hello world hello world!!"
        for mode, flag in (("CFB", "-aes-128-cfb"), ("CFB8", "-aes-128-cfb8")):
            want = subprocess.run(["openssl", "enc", flag, "-K", NIST_KEY, "-iv", NIST_IV],
                                  input=pt, capture_output=True, check=True).stdout.hex()
            self.assertEqual(AESOp().run(pt.decode(), aes(mode=mode, in_fmt="UTF-8")), want, mode)


class AutoFormatTest(unittest.TestCase):
    """modern-3: 'Oto (yöne göre)' giriş/çıkış formatı; varsayılanlarla şifrele → çöz çalışır."""

    def test_auto_is_default_and_old_choices_remain(self):
        for cls in BLOCK_OPS + STREAM_OPS + [RSAOp]:
            op = cls()
            for name in ("in_fmt", "out_fmt"):
                prm = param(op, name)
                self.assertEqual(prm.default, AUTO, f"{cls.name}.{name}")
                for old in ("UTF-8", "Latin-1", "Hex", "Base64"):
                    self.assertIn(old, prm.choices, f"{cls.name}.{name}")

    def test_direction_default_unchanged(self):
        for cls in BLOCK_OPS + STREAM_OPS + [RSAOp, OpenSSLAESOp]:
            self.assertEqual(param(cls(), "direction").default, "Decrypt", cls.name)

    def test_roundtrip_with_defaults(self):
        for cls in BLOCK_OPS + STREAM_OPS:
            op = cls()
            text = "merhaba dünya — gizli mesaj"
            enc = op.run(text, {**defaults(op), "direction": "Encrypt"})
            self.assertEqual(op.run(enc, defaults(op)), text, cls.name)

    def test_roundtrip_with_defaults_every_mode(self):
        for cls in BLOCK_OPS:
            op = cls()
            for mode in param(op, "mode").choices:
                d = {**defaults(op), "mode": mode}
                if mode == "GCM":
                    d["iv"] = "000102030405060708090a0b"
                enc = op.run("hello", {**d, "direction": "Encrypt"})
                self.assertEqual(op.run(enc, d), "hello", f"{cls.name} {mode}")

    def test_auto_encrypt_is_utf8_in_base64_out(self):
        op = AESOp()
        d = {**defaults(op), "direction": "Encrypt"}
        self.assertEqual(op.run("hello", d),
                         op.run("hello", {**d, "in_fmt": "UTF-8", "out_fmt": "Base64"}))

    def test_auto_decrypt_accepts_hex_and_base64(self):
        op = AESOp()
        d = defaults(op)
        ct_hex = op.run("hello", {**d, "direction": "Encrypt", "out_fmt": "Hex"})
        self.assertEqual(op.run(ct_hex, d), "hello")
        self.assertEqual(op.run(ct_hex.upper(), d), "hello")
        self.assertEqual(op.run(" ".join(ct_hex[i:i + 2] for i in range(0, len(ct_hex), 2)), d), "hello")
        ct_b64 = base64.b64encode(bytes.fromhex(ct_hex)).decode()
        self.assertEqual(op.run(ct_b64, d), "hello")

    def test_auto_decrypt_output_falls_back_to_hex(self):
        op = RC4Op()
        d = defaults(op)
        raw = bytes([0xff, 0xfe, 0x00, 0x80, 0x01])
        ct = op.run(raw.hex(), {**d, "direction": "Encrypt", "in_fmt": "Hex"})
        self.assertEqual(op.run(ct, d), raw.hex())

    def test_missing_format_keys_keep_old_defaults(self):
        # Eski kayıtlar / analiz çağrıları: anahtar yoksa giriş UTF-8, çıkış Base64
        op = RC4Op()
        p = {"direction": "Decrypt", "key": "secretkey", "key_fmt": "UTF-8"}
        self.assertEqual(op.run("hello", p),
                         op.run("hello", {**p, "in_fmt": "UTF-8", "out_fmt": "Base64"}))
        self.assertEqual(op.run("hello", p), "zc2wcCM=")

    def test_auto_decrypt_accepts_multiline_and_urlsafe_base64(self):
        op = AESOp()
        d = defaults(op)
        text = "uzun bir düz metin " * 6
        ct = op.run(text, {**d, "direction": "Encrypt"})
        wrapped = "\n".join(ct[i:i + 64] for i in range(0, len(ct), 64)) + "\n"
        self.assertEqual(op.run(wrapped, d), text)
        self.assertEqual(op.run(ct.replace("+", "-").replace("/", "_"), d), text)
        self.assertEqual(op.run(ct.rstrip("="), d), text)

    def test_auto_decrypt_of_plain_text_points_at_the_real_cause(self):
        # Varsayılan yön Decrypt: düz metin yazan kullanıcıya anahtar/IV değil, girdi söylenmeli
        for cls in BLOCK_OPS + STREAM_OPS:
            op = cls()
            for text in ("Hello, World!", "merhaba dünya", "A"):
                with self.assertRaises(ValueError) as cm:
                    op.run(text, defaults(op))
                msg = str(cm.exception)
                self.assertIn("Encrypt", msg, f"{cls.name} {text!r}")
                self.assertNotIn("pad", msg.lower(), f"{cls.name} {text!r}")

    def test_decrypt_of_non_block_multiple_names_input_format(self):
        # Eski tarz çağrı (giriş UTF-8, Decrypt): kütüphanenin 'must be padded' iletisi yerine
        # asıl nedeni (girdi formatı) söyleyen ileti
        p = {"direction": "Decrypt", "key": "0123456789abcdef", "key_fmt": "UTF-8", "mode": "CBC",
             "iv": NIST_IV, "iv_fmt": "Hex", "padding": True, "in_fmt": "UTF-8", "out_fmt": "Base64"}
        for mode in ("CBC", "ECB"):
            with self.assertRaises(ValueError) as cm:
                AESOp().run("fpIXPiB2nNVsO6qSnlxoHA==", {**p, "mode": mode})
            msg = str(cm.exception)
            self.assertIn("Giriş formatı", msg)
            self.assertIn("16", msg)
            self.assertNotIn("pad", msg.lower())
        for mode in ("CFB", "CFB8", "OFB", "CTR"):      # akış benzeri modlarda uzunluk kısıtı yok
            AESOp().run("fpIXPiB2nNVsO6qSnlxoHA==", {**p, "mode": mode})

    def test_explicit_formats_unchanged(self):
        p = {"direction": "Decrypt", "key": "0123456789abcdef", "key_fmt": "UTF-8", "mode": "CBC",
             "iv": NIST_IV, "iv_fmt": "Hex", "padding": True, "in_fmt": "Base64", "out_fmt": "Base64"}
        self.assertEqual(AESOp().run("fpIXPiB2nNVsO6qSnlxoHA==", p), "aGVsbG8=")
        self.assertEqual(AESOp().run("hello", {**p, "direction": "Encrypt", "in_fmt": "UTF-8"}),
                         "fpIXPiB2nNVsO6qSnlxoHA==")


class AmbiguousAutoInputTest(unittest.TestCase):
    """Oto + Decrypt: yalnız hex hanelerinden oluşan kısa Base64 metni Hex sayılır (kural gereği);
    sınır yardım metninde yazar ve formatı elle seçmek doğru sonucu verir."""

    def test_hex_looking_base64_follows_the_documented_rule(self):
        op = RC4Op()
        d = defaults(op)
        enc = op.run("pea", {**d, "direction": "Encrypt"})
        self.assertEqual(enc, "1c29")                      # Base64, ama tümüyle hex hanesi
        # Kural: tümüyle geçerli Hex ise Hex → 2 bayt çözülür (3 baytlık 'pea' değil)
        self.assertEqual(op.run(enc, d), op.run(enc, {**d, "in_fmt": "Hex"}))
        self.assertEqual(op.run(enc, {**d, "in_fmt": "Base64"}), "pea")

    def test_same_for_block_cipher_stream_modes(self):
        op = AESOp()
        for mode in ("CTR", "CFB", "OFB"):
            d = {**defaults(op), "mode": mode}
            enc = op.run("bbb", {**d, "direction": "Encrypt"})
            self.assertEqual(enc, "efF8", mode)
            self.assertEqual(op.run(enc, {**d, "in_fmt": "Base64"}), "bbb", mode)

    def test_limit_is_documented_in_the_format_help(self):
        for cls in BLOCK_OPS + STREAM_OPS + [RSAOp]:
            h = param(cls(), "in_fmt").help
            self.assertIn("Hex sayılır", h, cls.name)
            self.assertIn("elle Base64 seçin", h, cls.name)

    def test_zero_x_prefixed_base64_limit_is_documented(self):
        # KM-2: '0x' ile başlayan Base64 de (Hex ayrıştırıcısı '0x' önekini kabul eder) Hex sayılır
        for cls in BLOCK_OPS + STREAM_OPS + [RSAOp]:
            self.assertIn("'0x'", param(cls(), "in_fmt").help, cls.name)

    def test_zero_x_prefixed_base64_follows_the_documented_rule(self):
        op = RC4Op()
        d = defaults(op)
        ct = base64.b64decode("0xe0")
        enc = base64.b64encode(ct).decode()
        self.assertEqual(enc, "0xe0")
        # Oto: Hex okunur (1 bayt 'e0'); Base64 elle seçilince 3 baytın tamamı çözülür
        self.assertEqual(op.run(enc, d), op.run(enc, {**d, "in_fmt": "Hex"}))
        self.assertEqual(op.run(enc, {**d, "in_fmt": "Base64", "out_fmt": "Hex"}),
                         op.run(ct.hex(), {**d, "in_fmt": "Hex", "out_fmt": "Hex"}))

    def test_hex_ciphertext_is_still_hex_whatever_its_case_or_length(self):
        # Kural değişmedi: hex dökümü (4'ün katı uzunlukta olsa da, yani Base64 olarak da
        # ayrıştırılabilse de) Hex'tir
        op = RC4Op()
        d = defaults(op)
        for text in ("hi", "pea!", "merhaba dünya"):
            ct = op.run(text, {**d, "direction": "Encrypt", "out_fmt": "Hex"})
            for variant in (ct, ct.upper()):
                self.assertEqual(op.run(variant, d), text, variant)


class StrictPaddingTest(unittest.TestCase):
    """modern-4: geçersiz PKCS7 dolgusu arayüz varsayılanında hata; eski çağrılarda hoşgörülü."""

    P = {"direction": "Decrypt", "key": "0123456789abcdef", "key_fmt": "UTF-8", "mode": "CBC",
         "iv": NIST_IV, "iv_fmt": "Hex", "padding": True, "in_fmt": "Base64", "out_fmt": "Hex"}
    CT = "fpIXPiB2nNVsO6qSnlxoHA=="      # 'hello'

    def test_gui_default_is_strict(self):
        for cls in BLOCK_OPS + [OpenSSLAESOp]:
            prm = param(cls(), "strict_pad")
            self.assertEqual(prm.ptype, "bool", cls.name)
            self.assertIs(prm.default, True, cls.name)

    def test_wrong_key_raises_when_strict(self):
        with self.assertRaises(ValueError) as cm:
            AESOp().run(self.CT, {**self.P, "key": "0123456789abcdeX", "strict_pad": True})
        self.assertIn("Dolgu geçersiz", str(cm.exception))

    def test_wrong_key_is_lenient_without_the_key(self):
        # analysis.py ve eski kayıtlar 'strict_pad' göndermez → ham blok döner, hata yok
        out = AESOp().run(self.CT, {**self.P, "key": "0123456789abcdeX"})
        self.assertEqual(len(out), 32)
        self.assertEqual(out, AESOp().run(self.CT, {**self.P, "key": "0123456789abcdeX", "strict_pad": False}))

    def test_correct_key_unaffected(self):
        for strict in (True, False):
            self.assertEqual(AESOp().run(self.CT, {**self.P, "strict_pad": strict}), b"hello".hex())

    def test_strict_only_applies_to_padded_modes(self):
        for mode in ("CFB", "CFB8", "OFB", "CTR"):
            p = {**self.P, "mode": mode, "key": "0123456789abcdeX", "strict_pad": True}
            AESOp().run(self.CT, p)          # hata yok
        AESOp().run(self.CT, {**self.P, "padding": False, "key": "0123456789abcdeX", "strict_pad": True})

    def test_empty_input_is_not_a_padding_error(self):
        self.assertEqual(AESOp().run("", {**self.P, "strict_pad": True}), "")
        self.assertEqual(AESOp().run("", defaults(AESOp())), "")

    def test_other_block_ciphers(self):
        for cls in (DESOp, DES3Op, BlowfishOp, CAST5Op):
            op = cls()
            d = defaults(op)
            ct = op.run("gizli mesaj burada", {**d, "direction": "Encrypt"})
            self.assertEqual(op.run(ct, d), "gizli mesaj burada", cls.name)
            bad = d["key"][:-1] + ("X" if d["key"][-1] != "X" else "Y")
            # yanlış anahtarla dolgu neredeyse her zaman bozulur; tesadüfen geçerliyse test anlamsız
            try:
                op.run(ct, {**d, "key": bad, "strict_pad": False, "out_fmt": "Hex"})
                op.run(ct, {**d, "key": bad})
            except ValueError as e:
                self.assertIn("Dolgu geçersiz", str(e), cls.name)


class LegacyDefaultsTest(unittest.TestCase):
    """'strict_pad' eklenmeden önce kaydedilmiş reçete düğümleri / son araç parametreleri bu anahtarı
    içermez. Araç, eksik anahtar için eski davranış değerini `legacy_defaults` ile bildirir; arayüz
    kayıtlı değerleri bununla birleştirdiğinde eski düğüm eski çıktısını verir."""

    OLD_NODE = {"direction": "Decrypt", "key": "0123456789abcdef", "key_fmt": "UTF-8", "mode": "ECB",
                "iv": "", "iv_fmt": "Hex", "padding": True, "in_fmt": "Hex", "out_fmt": "Hex"}
    RAW = "101112131415161718191a1b1c1d1e1f"       # dolgusuz şifrelenmiş ham blok

    @staticmethod
    def restored(op, saved, legacy=True):
        """Kayıtlı düğümün arayüzde geri yüklenmiş değerleri (varsayılan ← eski değer ← kayıt)."""
        merged = defaults(op)
        if legacy:
            merged.update({k: v for k, v in getattr(op, "legacy_defaults", {}).items() if k not in saved})
        merged.update(saved)
        return merged

    def test_declared_for_every_op_with_strict_pad(self):
        for cls in BLOCK_OPS + [OpenSSLAESOp]:
            op = cls()
            self.assertEqual(dict(op.legacy_defaults), {"strict_pad": False}, cls.name)
            for name, value in op.legacy_defaults.items():
                self.assertIs(type(value), type(param(op, name).default), f"{cls.name}.{name}")

    def test_legacy_defaults_are_read_only(self):
        # KM-1: araçlar aynı eşlemeyi paylaşır; yerinde değiştirme hepsini bozmasın
        ops = [cls() for cls in BLOCK_OPS + [OpenSSLAESOp]]
        for op in ops:
            with self.assertRaises(TypeError, msg=op.name):
                op.legacy_defaults["strict_pad"] = True
            with self.assertRaises(TypeError, msg=op.name):
                op.legacy_defaults["yeni"] = 1
            with self.assertRaises((TypeError, AttributeError), msg=op.name):
                op.legacy_defaults.update({"strict_pad": True})
            with self.assertRaises((TypeError, AttributeError), msg=op.name):
                del op.legacy_defaults["strict_pad"]
        for op in ops:
            self.assertEqual(dict(op.legacy_defaults), {"strict_pad": False}, op.name)
            self.assertEqual({**op.legacy_defaults}, {"strict_pad": False}, op.name)
            self.assertEqual(op.legacy_defaults, {"strict_pad": False}, op.name)

    def test_only_new_parameters_are_listed(self):
        # Eski kayıtlarda zaten bulunan parametreler (in_fmt, out_fmt, mode…) listelenmez
        for cls in STREAM_OPS + [RSAOp]:
            self.assertEqual(dict(getattr(cls(), "legacy_defaults", {})), {}, cls.name)

    def test_legacy_value_equals_run_fallback(self):
        ct = AES.new(b"0123456789abcdef", AES.MODE_ECB).encrypt(bytes.fromhex(self.RAW)).hex()
        op = AESOp()
        self.assertEqual(op.run(ct, {**self.OLD_NODE, **op.legacy_defaults}), op.run(ct, self.OLD_NODE))

    def test_old_saved_node_keeps_its_output(self):
        ct = AES.new(b"0123456789abcdef", AES.MODE_ECB).encrypt(bytes.fromhex(self.RAW)).hex()
        op = AESOp()
        values = self.restored(op, self.OLD_NODE)
        self.assertIs(values["strict_pad"], False)
        self.assertEqual(op.run(ct, values), self.RAW)
        # legacy_defaults uygulanmazsa (yalnız params() varsayılanı) aynı düğüm hata verir
        with self.assertRaises(ValueError) as cm:
            op.run(ct, self.restored(op, self.OLD_NODE, legacy=False))
        self.assertIn("Dolgu geçersiz", str(cm.exception))

    def test_old_wrong_key_node_keeps_raw_output_for_every_block_cipher(self):
        for cls in BLOCK_OPS:
            op = cls()
            d = {**defaults(op), "in_fmt": "UTF-8", "out_fmt": "Hex"}
            ct = op.run("gizli mesaj burada", {**d, "direction": "Encrypt"})
            bad = d["key"][:-1] + ("X" if d["key"][-1] != "X" else "Y")
            saved = {k: v for k, v in {**d, "in_fmt": "Hex", "key": bad}.items() if k != "strict_pad"}
            self.assertEqual(op.run(ct, self.restored(op, saved)), op.run(ct, saved), cls.name)

    def test_node_saved_after_the_change_is_not_overridden(self):
        # Kayıtta anahtar VARSA (yeni kayıt) kullanıcının seçimi geçerlidir
        op = AESOp()
        for strict in (True, False):
            self.assertIs(self.restored(op, {**self.OLD_NODE, "strict_pad": strict})["strict_pad"], strict)

    def test_new_node_still_strict(self):
        # Yeni eklenen düğüm / ilk açılış: params() varsayılanı (True) değişmedi
        for cls in BLOCK_OPS + [OpenSSLAESOp]:
            self.assertIs(defaults(cls())["strict_pad"], True, cls.name)


class KeyHelpTest(unittest.TestCase):
    """modern-12: örnek anahtarlar hex'e benzemez; yardım metni yorumu açıklar."""

    def test_example_keys_do_not_look_like_hex(self):
        hexd = set("0123456789abcdefABCDEF")
        for cls in BLOCK_OPS + STREAM_OPS:
            prm = param(cls(), "key")
            self.assertFalse(set(prm.default) <= hexd, f"{cls.name}: {prm.default!r}")
            self.assertEqual(prm.default, prm.placeholder)

    def test_example_keys_have_valid_length(self):
        want = {AESOp: 16, DESOp: 8, DES3Op: 24, ChaCha20Op: 32, Salsa20Op: 32}
        for cls, n in want.items():
            self.assertEqual(len(param(cls(), "key").default.encode("utf-8")), n, cls.name)

    def test_key_help_mentions_hex_format(self):
        for cls in BLOCK_OPS + STREAM_OPS:
            h = param(cls(), "key").help
            self.assertIn("Hex", h, cls.name)
            self.assertIn("bayt", h, cls.name)


class IVHandlingTest(unittest.TestCase):
    """modern-8 / modern-9: ECB IV'yi ayrıştırmaz; boş (ya da yalnız boşluk) IV = sıfır IV."""

    def p(self, **over):
        d = {"direction": "Encrypt", "key": "0123456789abcdef", "key_fmt": "UTF-8", "mode": "ECB",
             "iv": "", "iv_fmt": "Hex", "padding": True, "in_fmt": "UTF-8", "out_fmt": "Hex"}
        d.update(over)
        return d

    def test_ecb_ignores_broken_iv(self):
        want = AESOp().run("hello", self.p())
        for iv in ("abc", "not hex!", "0001", "   "):
            self.assertEqual(AESOp().run("hello", self.p(iv=iv)), want, repr(iv))

    def test_broken_iv_error_names_the_iv(self):
        for mode in ("CBC", "CFB", "CFB8", "OFB", "CTR", "GCM"):
            with self.assertRaises(ValueError) as cm:
                AESOp().run("hello", self.p(mode=mode, iv="abc"))
            self.assertTrue(str(cm.exception).startswith("IV"), f"{mode}: {cm.exception}")

    def test_whitespace_only_iv_is_zero_iv(self):
        for mode, zero in (("CBC", "00" * 16), ("CTR", "00" * 16), ("OFB", "00" * 16), ("GCM", "00" * 12)):
            want = AESOp().run("hello", self.p(mode=mode, iv=zero))
            self.assertEqual(AESOp().run("hello", self.p(mode=mode, iv="")), want, mode)
            self.assertEqual(AESOp().run("hello", self.p(mode=mode, iv="  ")), want, mode)

    def test_utf8_iv_made_of_spaces_is_still_an_iv(self):
        # UTF-8 formatında boşluk veridir: 16 boşluk geçerli bir IV'dir, sıfır IV değil
        spaces = AESOp().run("hello", self.p(mode="CBC", iv=" " * 16, iv_fmt="UTF-8"))
        self.assertEqual(spaces, AESOp().run("hello", self.p(mode="CBC", iv="20" * 16)))

    def test_whitespace_only_nonce_stream_ciphers(self):
        for cls in (ChaCha20Op, Salsa20Op):
            op = cls()
            d = {**defaults(op), "direction": "Encrypt", "out_fmt": "Hex"}
            want = op.run("hi", {**d, "nonce": "00" * 8})
            self.assertEqual(op.run("hi", {**d, "nonce": ""}), want, cls.name)
            self.assertEqual(op.run("hi", {**d, "nonce": "  "}), want, cls.name)

    def test_help_texts_tell_the_truth(self):
        h = param(AESOp(), "iv").help
        for word in ("sıfır", "ECB", "CTR", "GCM"):
            self.assertIn(word, h)
        self.assertNotIn("gerekli", h)
        for cls in (ChaCha20Op, Salsa20Op):
            self.assertIn("sıfır", param(cls(), "nonce").help, cls.name)


class PaddingHelpTest(unittest.TestCase):
    """modern-7: 'Dolgu' kutusunun çözmede son baytları silebileceği belgelenir."""

    def test_padding_param_has_help(self):
        for cls in BLOCK_OPS:
            h = param(cls(), "padding").help
            self.assertIn("ECB/CBC", h, cls.name)
            self.assertIn("kapat", h, cls.name)

    def test_unpadded_data_roundtrips_with_padding_off(self):
        raw = "101112131415161718191a1b1c1d1e01"
        p = {"direction": "Encrypt", "key": "0123456789abcdef", "key_fmt": "UTF-8", "mode": "ECB",
             "iv": "", "iv_fmt": "Hex", "padding": False, "in_fmt": "Hex", "out_fmt": "Hex"}
        ct = AESOp().run(raw, p)
        self.assertEqual(AESOp().run(ct, {**p, "direction": "Decrypt"}), raw)


class GCMTest(unittest.TestCase):
    """modern-10: GCM girdi biçimi belgelenir; kısa/etiketsiz girdide yönlendirici hata."""

    P = {"direction": "Encrypt", "key": "0123456789abcdef", "key_fmt": "UTF-8", "mode": "GCM",
         "iv": "000102030405060708090a0b", "iv_fmt": "Hex", "padding": True,
         "in_fmt": "UTF-8", "out_fmt": "Hex"}

    def test_roundtrip_and_reference(self):
        ct = AESOp().run("merhaba dünya", self.P)
        c = AES.new(b"0123456789abcdef", AES.MODE_GCM, nonce=bytes.fromhex(self.P["iv"]))
        ref, tag = c.encrypt_and_digest("merhaba dünya".encode())
        self.assertEqual(ct, (ref + tag).hex())
        dec = {**self.P, "direction": "Decrypt", "in_fmt": "Hex", "out_fmt": "UTF-8"}
        self.assertEqual(AESOp().run(ct, dec), "merhaba dünya")

    def test_short_input_error_explains_format(self):
        dec = {**self.P, "direction": "Decrypt", "in_fmt": "Hex", "out_fmt": "UTF-8"}
        for data in ("", "0102030405"):
            with self.assertRaises(ValueError) as cm:
                AESOp().run(data, dec)
            self.assertIn("16 bayt etiket", str(cm.exception), repr(data))
            self.assertNotIn("MAC check failed", str(cm.exception))

    def test_missing_tag_error_explains_format(self):
        ct = AESOp().run("merhaba dünya, uzun bir mesaj", self.P)
        dec = {**self.P, "direction": "Decrypt", "in_fmt": "Hex", "out_fmt": "UTF-8"}
        with self.assertRaises(ValueError) as cm:
            AESOp().run(ct[:-32], dec)             # etiketsiz
        self.assertIn("etiket", str(cm.exception))

    def test_format_is_documented(self):
        self.assertIn("GCM", AESOp().description)
        self.assertIn("etiket", AESOp().description)


class StreamDirectionTest(unittest.TestCase):
    """modern-11: akış şifrelerinde 'Yön' aynı işlemdir; yardım metni bunu söyler."""

    def test_direction_param_explains_itself(self):
        for cls in STREAM_OPS:
            prm = param(cls(), "direction")
            self.assertEqual(prm.choices, ["Encrypt", "Decrypt"], cls.name)
            self.assertIn("aynı işlem", prm.help, cls.name)

    def test_block_cipher_direction_has_no_stream_note(self):
        self.assertNotIn("aynı işlem", param(AESOp(), "direction").help)

    def test_known_vectors(self):
        p = {"direction": "Encrypt", "key": "Key", "key_fmt": "UTF-8", "in_fmt": "UTF-8", "out_fmt": "Hex"}
        self.assertEqual(RC4Op().run("Plaintext", p), "bbf316e8d940af0ad3")
        self.assertEqual(RC4Op().run("pedia", {**p, "key": "Wiki"}), "1021bf0420")


class RSATest(unittest.TestCase):
    """modern-14: RSA hata iletileri yönlendirici."""

    @classmethod
    def setUpClass(cls):
        cls.key = RSA.generate(1024)
        cls.priv = cls.key.export_key().decode()
        cls.pub = cls.key.publickey().export_key().decode()

    def p(self, pem, direction="Decrypt", **over):
        d = {"direction": direction, "pem": pem, "in_fmt": "Base64", "out_fmt": "UTF-8"}
        d.update(over)
        return d

    def test_roundtrip(self):
        ct = RSAOp().run("merhaba ğ", self.p(self.pub, "Encrypt", in_fmt="UTF-8", out_fmt="Base64"))
        self.assertEqual(RSAOp().run(ct, self.p(self.priv)), "merhaba ğ")

    def test_roundtrip_with_defaults(self):
        op = RSAOp()
        ct = op.run("merhaba ğ", {**defaults(op), "direction": "Encrypt", "pem": self.pub})
        self.assertEqual(op.run(ct, {**defaults(op), "pem": self.priv}), "merhaba ğ")

    def test_encrypted_pem_is_explained(self):
        pkcs8 = self.key.export_key(passphrase="gizli", pkcs=8,
                                    protection="PBKDF2WithHMAC-SHA1AndAES128-CBC").decode()
        trad = self.key.export_key(passphrase="gizli", pkcs=1).decode()
        for pem in (pkcs8, trad):
            self.assertIn("ENCRYPTED", pem)
            with self.assertRaises(ValueError) as cm:
                RSAOp().run("AAAA", self.p(pem))
            self.assertIn("Parola korumalı", str(cm.exception))

    def test_public_key_cannot_decrypt(self):
        ct = RSAOp().run("x", self.p(self.pub, "Encrypt", in_fmt="UTF-8", out_fmt="Base64"))
        with self.assertRaises(ValueError) as cm:
            RSAOp().run(ct, self.p(self.pub))
        self.assertIn("özel anahtar", str(cm.exception))

    def test_pkcs1_v15_ciphertext_is_explained(self):
        ct = base64.b64encode(PKCS1_v1_5.new(self.key.publickey()).encrypt(b"merhaba")).decode()
        with self.assertRaises(ValueError) as cm:
            RSAOp().run(ct, self.p(self.priv))
        self.assertIn("OAEP", str(cm.exception))
        self.assertIn("v1.5", str(cm.exception))

    def test_wrong_length_ciphertext_is_explained(self):
        with self.assertRaises(ValueError) as cm:
            RSAOp().run("AAAA", self.p(self.priv))
        self.assertIn("128 bayt", str(cm.exception))
        self.assertIn("Giriş formatı", str(cm.exception))

    def test_error_texts_do_not_trigger_unrelated_gui_hints(self):
        # Arayüz, iletide 'rsa' / 'pem' / 'pad' / 'nonce' geçerse ilgisiz ipucu ekliyor
        ct = base64.b64encode(PKCS1_v1_5.new(self.key.publickey()).encrypt(b"merhaba")).decode()
        pkcs8 = self.key.export_key(passphrase="gizli", pkcs=8,
                                    protection="PBKDF2WithHMAC-SHA1AndAES128-CBC").decode()
        for data, pem in ((ct, self.priv), ("AAAA", self.priv), (ct, self.pub), (ct, pkcs8)):
            with self.assertRaises(ValueError) as cm:
                RSAOp().run(data, self.p(pem))
            low = str(cm.exception).lower()
            for word in ("rsa", "pem", "import", "pad", "nonce"):
                self.assertNotIn(word, low, str(cm.exception))

    def test_truncated_openssh_key_is_explained(self):
        # KM-3: kesik OpenSSH anahtarı kütüphaneden ham IndexError veriyordu
        for pem in ("ssh-rsa AAAAB3NzaC1yc2E= x", "ssh-rsa AAAAB3NzaC1yc2E=", "ssh-rsa",
                    "bu bir anahtar değil",
                    "-----BEGIN PUBLIC KEY-----\nAAAA\n-----END PUBLIC KEY-----"):
            for direction in ("Encrypt", "Decrypt"):
                with self.assertRaises(ValueError, msg=repr(pem)) as cm:
                    RSAOp().run("x", self.p(pem, direction, in_fmt="UTF-8"))
                msg = str(cm.exception)
                self.assertTrue(msg.startswith("Anahtar çözümlenemedi"), msg)
                self.assertIn("OpenSSH", msg)
                self.assertIn("TAM anahtar", msg)

    def test_full_openssh_public_key_still_works(self):
        ssh = self.key.publickey().export_key(format="OpenSSH").decode()
        ct = RSAOp().run("merhaba", self.p(ssh, "Encrypt", in_fmt="UTF-8", out_fmt="Base64"))
        self.assertEqual(RSAOp().run(ct, self.p(self.priv)), "merhaba")

    def test_too_long_plaintext_is_explained(self):
        # KM-3: OAEP (SHA-1) en çok k - 42 bayt şifreler (1024 bit → 86 bayt)
        op = RSAOp()
        enc = self.p(self.pub, "Encrypt", in_fmt="UTF-8", out_fmt="Base64")
        ct = op.run("a" * 86, enc)
        self.assertEqual(op.run(ct, self.p(self.priv)), "a" * 86)
        for n in (87, 500):
            with self.assertRaises(ValueError) as cm:
                op.run("a" * n, enc)
            msg = str(cm.exception)
            self.assertIn(f"{n} bayt", msg)
            self.assertIn("en çok 86 bayt", msg)
            self.assertIn("1024 bit", msg)
            self.assertNotIn("too long", msg)
            for word in ("rsa", "pem", "import", "pad", "nonce"):
                self.assertNotIn(word, msg.lower(), msg)
        # Çok baytlı UTF-8: sınır karakter değil bayt üzerinden
        with self.assertRaises(ValueError) as cm:
            op.run("ğ" * 44, enc)
        self.assertIn("88 bayt", str(cm.exception))

    # Sabit (tek) 1024 bit modül: kesim sonucu her koşuda aynı olsun diye rastgele anahtar
    # kullanılmaz (kesik modül çift çıkarsa kütüphane anahtarı hiç içe aktarmıyor).
    FIXED_N = (1 << 1023) | int.from_bytes(bytes(range(1, 128)), "big") | 1

    def _fixed_ssh(self):
        return RSA.construct((self.FIXED_N, 65537)).export_key(format="OpenSSH").decode()

    def test_key_too_small_for_oaep_is_explained(self):
        # Kesik OpenSSH anahtarı küçük ama geçerli bir anahtar olarak ayrıştırılabilir
        ssh_cut = self._fixed_ssh()[:60]
        small = RSA.import_key(ssh_cut)          # ön koşul: kesik modül tek, içe aktarılıyor
        self.assertLess(small.size_in_bits(), 344)
        for data in ("hi", ""):
            with self.assertRaises(ValueError) as cm:
                RSAOp().run(data, self.p(ssh_cut, "Encrypt", in_fmt="UTF-8"))
            msg = str(cm.exception)
            self.assertIn("Anahtar çok kısa", msg)
            self.assertIn("kesik", msg)
            self.assertNotIn("too long", msg)

    def test_truncated_key_with_even_modulus_is_explained(self):
        # Kesik modül çift çıkarsa kütüphane içe aktarmayı reddeder → Türkçe çözümleme iletisi
        ssh_cut = self._fixed_ssh()[:64]
        with self.assertRaises(ValueError):
            RSA.import_key(ssh_cut)              # ön koşul: bu kesimde modül çift
        with self.assertRaises(ValueError) as cm:
            RSAOp().run("hi", self.p(ssh_cut, "Encrypt", in_fmt="UTF-8"))
        msg = str(cm.exception)
        self.assertTrue(msg.startswith("Anahtar çözümlenemedi"), msg)
        self.assertIn("TAM anahtar", msg)

    def test_too_long_limit_follows_key_size(self):
        big = RSA.generate(2048)
        pub = big.publickey().export_key().decode()
        enc = self.p(pub, "Encrypt", in_fmt="Hex", out_fmt="Base64")
        RSAOp().run("00" * 214, enc)
        with self.assertRaises(ValueError) as cm:
            RSAOp().run("00" * 215, enc)
        self.assertIn("en çok 214 bayt", str(cm.exception))

    def test_empty_pem_is_explained(self):
        with self.assertRaises(ValueError) as cm:
            RSAOp().run("x", self.p("  \n"))
        self.assertIn("boş", str(cm.exception))

    def test_description_mentions_scheme_and_randomness(self):
        d = RSAOp().description
        self.assertIn("OAEP", d)
        self.assertIn("farklı", d)



class FieldConditionTest(unittest.TestCase):
    """UX planı Aşama 5: blok şifre alanlarının etkinlik koşulları yalnız arayüz ipucudur."""

    def test_iv_and_padding_conditions(self):
        from core.operation import is_active
        for cls in BLOCK_OPS:
            op = cls()
            prm = {p.name: p for p in op.params()}
            for mode in op._modes:
                with self.subTest(op=op.name, mode=mode):
                    v = dict(defaults(op), mode=mode)
                    self.assertIs(is_active(prm["iv"], v), mode != "ECB")
                    self.assertIs(is_active(prm["iv_fmt"], v), mode != "ECB")
                    self.assertIs(is_active(prm["padding"], v), mode in ("ECB", "CBC"))
                    self.assertIs(is_active(prm["strict_pad"], v), mode in ("ECB", "CBC"))

    def test_openssl_fields_are_unconditional(self):
        self.assertTrue(all(p.active_if is None for p in OpenSSLAESOp().params()))

    def test_run_unchanged_by_conditions(self):
        # gizli alanın değeri run()'a yine gider: ECB'de IV yok sayılır, CTR'de dolgu etkisizdir
        op = AESOp()
        base = dict(defaults(op), key=NIST_KEY, key_fmt="Hex", in_fmt="Hex", out_fmt="Hex")
        ecb = dict(base, mode="ECB", padding=False)
        self.assertEqual(op.run(NIST_PT, dict(ecb, iv="zz")), op.run(NIST_PT, dict(ecb, iv=NIST_IV)))
        ctr = dict(base, mode="CTR", iv=NIST_IV)
        self.assertEqual(op.run(NIST_PT, dict(ctr, padding=True)), op.run(NIST_PT, dict(ctr, padding=False)))


class IVPrefixTest(unittest.TestCase):
    """'IV/nonce girdinin başında' (iv_prefix): eski kayıtlar aynı, açıkken gidiş-dönüş."""

    BLOCK_KEYS = {AESOp: "000102030405060708090a0b0c0d0e0f", DESOp: "0123456789abcdef",
                  DES3Op: "0123456789abcdef1122334455667788aabbccddeeff0011",
                  BlowfishOp: "0123456789abcdef", CAST5Op: "0123456789abcdef"}

    def base(self, cls, mode, **over):
        blk = cls._block
        p = {"direction": "Encrypt", "key": self.BLOCK_KEYS[cls], "key_fmt": "Hex", "mode": mode,
             "iv": "a1" * blk, "iv_fmt": "Hex", "padding": True, "in_fmt": "UTF-8", "out_fmt": "Hex"}
        p.update(over)
        return p

    def test_param_declared(self):
        for cls in BLOCK_OPS + [ChaCha20Op, Salsa20Op]:
            prm = param(cls(), "iv_prefix")
            self.assertEqual((prm.ptype, prm.label, prm.default),
                             ("bool", "IV/nonce girdinin başında", False), cls.name)
        prm = param(ChaCha20Op(), "prefix_nonce_len")
        self.assertEqual((prm.default, prm.choices), ("8", ["8", "12"]))

    def test_aes_known_vectors_without_key_and_with_false(self):
        # NIST SP800-38A F.2.1 / F.5.1 (CBC, CTR) — eski sözlük (anahtar yok) ve False aynı
        cbc = "7649abac8119b246cee98e9b12e9197d"
        ctr = "874d6191b620e3261bef6864990db6ce"
        ctr_iv = "f0f1f2f3f4f5f6f7f8f9fafbfcfdfeff"
        self.assertEqual(AESOp().run(NIST_PT, aes()), cbc)
        self.assertEqual(AESOp().run(NIST_PT, aes(iv_prefix=False)), cbc)
        self.assertEqual(AESOp().run(NIST_PT, aes(mode="CTR", iv=ctr_iv)), ctr)
        self.assertEqual(AESOp().run(NIST_PT, aes(mode="CTR", iv=ctr_iv, iv_prefix=False)), ctr)
        self.assertEqual(AESOp().run(cbc, aes(direction="Decrypt")), NIST_PT)

    def test_encrypt_prepends_iv_and_decrypt_matches_known_vector(self):
        out = AESOp().run(NIST_PT, aes(iv_prefix=True))
        self.assertEqual(out, NIST_IV + "7649abac8119b246cee98e9b12e9197d")
        # Çözmede IV alanı yok sayılır (bozuk olsa bile)
        self.assertEqual(AESOp().run(out, aes(direction="Decrypt", iv_prefix=True, iv="zz")), NIST_PT)

    def test_block_round_trips_all_modes(self):
        for cls in BLOCK_OPS:
            for mode in cls._modes:
                with self.subTest(op=cls.name, mode=mode):
                    p = self.base(cls, mode, iv_prefix=True)
                    if mode == "GCM":
                        p["iv"] = "b2" * 12
                    ct = cls().run("generic test message", p)
                    dec = dict(p, direction="Decrypt", in_fmt="Hex", out_fmt="UTF-8",
                               iv="00" * cls._block)
                    self.assertEqual(cls().run(ct, dec), "generic test message")
                    plain = cls().run("generic test message", dict(p, iv_prefix=False))
                    if mode == "ECB":
                        self.assertEqual(ct, plain)          # ECB: seçenek etkisiz
                    else:
                        n = 12 if mode == "GCM" else cls._block
                        self.assertEqual(ct, p["iv"] + plain)
                        self.assertEqual(len(bytes.fromhex(ct)), n + len(bytes.fromhex(plain)))

    def test_old_param_dicts_identical(self):
        for cls in BLOCK_OPS:
            for mode in cls._modes:
                with self.subTest(op=cls.name, mode=mode):
                    p = self.base(cls, mode)
                    if mode == "GCM":
                        p["iv"] = "b2" * 12
                    old = cls().run("same", p)
                    self.assertEqual(old, cls().run("same", dict(p, iv_prefix=False)))
                    # pycryptodome ile bağımsız hesap (CBC)
                    if mode == "CBC":
                        from Crypto.Util.Padding import pad
                        ref = cls._mod.new(bytes.fromhex(p["key"]), cls._mod.MODE_CBC,
                                           bytes.fromhex(p["iv"])).encrypt(pad(b"same", cls._block))
                        self.assertEqual(old, ref.hex())

    def test_decrypt_too_short_for_prefix(self):
        with self.assertRaises(ValueError):
            AESOp().run("00112233", aes(direction="Decrypt", iv_prefix=True, mode="CTR"))

    def test_stream_known_vectors_unchanged(self):
        key = "00" * 32
        nonce = "00" * 8
        p = {"direction": "Encrypt", "key": key, "key_fmt": "Hex", "nonce": nonce, "nonce_fmt": "Hex",
             "in_fmt": "Hex", "out_fmt": "Hex"}
        # ChaCha20 (8 baytlık nonce, sıfır anahtar) anahtar akışının ilk 16 baytı
        self.assertEqual(ChaCha20Op().run("00" * 16, p), "76b8e0ada0f13d90405d6ae55386bd28")
        self.assertEqual(ChaCha20Op().run("00" * 16, dict(p, iv_prefix=False)),
                         "76b8e0ada0f13d90405d6ae55386bd28")
        from Crypto.Cipher import Salsa20
        ref = Salsa20.new(key=bytes(32), nonce=bytes(8)).encrypt(bytes(16)).hex()
        self.assertEqual(Salsa20Op().run("00" * 16, p), ref)
        self.assertEqual(Salsa20Op().run("00" * 16, dict(p, iv_prefix=False)), ref)

    def test_stream_round_trips(self):
        key = "gizli-anahtar-32-bayt-uzunlukta!"
        cases = [(ChaCha20Op, "0102030405060708", {}),
                 (ChaCha20Op, "0102030405060708090a0b0c", {"prefix_nonce_len": "12"}),
                 (Salsa20Op, "0102030405060708", {})]
        for cls, nonce, extra in cases:
            with self.subTest(op=cls.name, nonce=nonce):
                p = {"direction": "Encrypt", "key": key, "key_fmt": "UTF-8", "nonce": nonce,
                     "nonce_fmt": "Hex", "in_fmt": "UTF-8", "out_fmt": "Base64", "iv_prefix": True}
                p.update(extra)
                ct = cls().run("generic stream text", p)
                raw = base64.b64decode(ct)
                self.assertEqual(raw[:len(nonce) // 2].hex(), nonce)
                plain = base64.b64decode(cls().run("generic stream text", dict(p, iv_prefix=False)))
                self.assertEqual(raw[len(nonce) // 2:], plain)
                dec = dict(p, direction="Decrypt", in_fmt="Base64", out_fmt="UTF-8", nonce="")
                self.assertEqual(cls().run(ct, dec), "generic stream text")

    def test_chacha_wrong_prefix_len_does_not_round_trip(self):
        p = {"direction": "Encrypt", "key": "gizli-anahtar-32-bayt-uzunlukta!", "key_fmt": "UTF-8",
             "nonce": "0102030405060708090a0b0c", "nonce_fmt": "Hex", "in_fmt": "UTF-8",
             "out_fmt": "Hex", "iv_prefix": True}
        ct = ChaCha20Op().run("abc", p)
        dec = dict(p, direction="Decrypt", in_fmt="Hex", out_fmt="Hex")   # varsayılan 8
        self.assertNotEqual(ChaCha20Op().run(ct, dec), "616263")


if __name__ == "__main__":
    unittest.main()
