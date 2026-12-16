"""v1.40: Bitcoin cüzdan araçları (WIF, adres, BIP39, BIP32) ve vanity penceresi.

Yalnız genel (BIP/Bitcoin) test vektörleri; GSMG verisi yoktur.
"""
from tests import _env

import unittest

from core.ops import bitcoin as B
from core.ops import build_registry

R = build_registry()
KEY1 = (1).to_bytes(32, "big")


class Secp256k1Test(unittest.TestCase):
    def test_known_addresses(self):
        self.assertEqual(B.p2pkh_address(B.pubkey_from_priv(KEY1, True)),
                         "1BgGZ9tcN4rm9KBzDn7KprQz87SZ26SAMH")
        self.assertEqual(B.p2pkh_address(B.pubkey_from_priv(KEY1, False)),
                         "1EHNa6Q4Jz2uvNExL497mE43ikXhwF6kZm")

    def test_pure_python_matches_fast(self):
        # coincurve kuruluysa iki yol da aynı sonucu vermeli (exe'de saf Python çalışır)
        saved = B.HAVE_FAST
        try:
            B.HAVE_FAST = False
            slow = B.pubkey_from_priv(KEY1, True)
        finally:
            B.HAVE_FAST = saved
        self.assertEqual(slow, B.pubkey_from_priv(KEY1, True))

    def test_pubkey_roundtrip(self):
        c = B.pubkey_from_priv(KEY1, True)
        u = B.pubkey_from_priv(KEY1, False)
        self.assertEqual(B.pub_compress(u, True), c)
        self.assertEqual(B.pub_compress(c, False), u)

    def test_out_of_range_rejected(self):
        with self.assertRaises(ValueError):
            B.pubkey_from_priv(bytes(32))                 # 0
        with self.assertRaises(ValueError):
            B.pubkey_from_priv((B._N).to_bytes(32, "big"))  # n


class WifTest(unittest.TestCase):
    def test_known_wif(self):
        self.assertEqual(B.wif_encode(KEY1, True),
                         "KwDiBf89QgGbjEhKnhXJuH7LrciVrZi3qYjgd9M7rFU73sVHnoWn")
        self.assertEqual(B.wif_encode(KEY1, False),
                         "5HpHagT65TZzG1PH3CSu63k8DbpvD8s5ip4nEB3kEsreAnchuDf")

    def test_roundtrip(self):
        for comp in (True, False):
            for net in ("mainnet", "testnet"):
                w = B.wif_encode(KEY1, comp, net)
                priv, c, n = B.wif_decode(w)
                self.assertEqual((priv, c, n), (KEY1, comp, net))

    def test_bad_checksum(self):
        with self.assertRaises(ValueError):
            B.wif_decode("KwDiBf89QgGbjEhKnhXJuH7LrciVrZi3qYjgd9M7rFU73sVHnoWX")


class AddressTest(unittest.TestCase):
    def test_bip173_bech32_vector(self):
        # BIP173: hash160 751e..bd6 -> bc1qw508...
        self.assertEqual(
            B.segwit_encode("bc", 0, bytes.fromhex("751e76e8199196d454941c45d1b3a323f1433bd6")),
            "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4")

    def test_all_address_types(self):
        pub = B.pubkey_from_priv(KEY1, True)
        a = B.all_addresses(pub)
        self.assertEqual(a["p2pkh"], "1BgGZ9tcN4rm9KBzDn7KprQz87SZ26SAMH")
        self.assertTrue(a["p2sh"].startswith("3"))
        self.assertTrue(a["bech32"].startswith("bc1q"))


class Bip39Test(unittest.TestCase):
    ABOUT = ("abandon abandon abandon abandon abandon abandon abandon abandon abandon "
             "abandon abandon about")

    def test_entropy_mnemonic_roundtrip(self):
        self.assertEqual(B.entropy_to_mnemonic(bytes(16)), self.ABOUT)
        self.assertEqual(B.mnemonic_to_entropy(self.ABOUT), bytes(16))

    def test_seed_vector(self):
        self.assertEqual(
            B.mnemonic_to_seed(self.ABOUT, "TREZOR").hex(),
            "c55257c360c07c72029aebc1b53c05ed0362ada38ead3e3e9efa3708e53495531f09a6987599d182"
            "64c1e1c92f2cf141630c7a3c4ab7c81b2f001698e7463b04")

    def test_bad_checksum_and_word(self):
        with self.assertRaises(ValueError):
            B.mnemonic_to_entropy(" ".join(["abandon"] * 12))      # sağlama yanlış
        with self.assertRaises(ValueError):
            B.mnemonic_to_entropy(" ".join(["abandon"] * 11 + ["notaword"]))


class Bip32Test(unittest.TestCase):
    SEED = bytes.fromhex("000102030405060708090a0b0c0d0e0f")

    def test_vector1_root(self):
        k = B.bip32_from_seed(self.SEED)
        self.assertEqual(B.bip32_serialize(k, True),
                         "xprv9s21ZrQH143K3QTDL4LXw2F7HEK3wJUD2nW2nRk4stbPy6cq3jPPqjiChkVvvNKmPGJ"
                         "xWUtg6LnF5kejMRNNU3TGtRBeJgk33yuGBxrMPHi")
        self.assertEqual(B.bip32_serialize(k, False),
                         "xpub661MyMwAqRbcFtXgS5sYJABqqG9YLmC4Q1Rdap9gSE8NqtwybGhePY2gZ29ESFjqJoC"
                         "u1Rupje8YtGqsefD265TMg7usUDFdp6W1EGMcet8")

    def test_vector1_hardened_and_xpub_ckd(self):
        k = B.bip32_derive(B.bip32_from_seed(self.SEED), "m/0'/1")
        self.assertEqual(B.bip32_serialize(k, False),
                         "xpub6ASuArnXKPbfEwhqN6e3mwBcDTgzisQN1wXN9BJcM47sSikHjJf3UFHKkNAWbWMiGj7"
                         "Wf5uMash7SyYq527Hqck2AxYysAA7xmALppuCkwQ")
        # sertleşmemiş türetme xpub'dan da yapılabilir (aynı sonuç)
        xpub = B.bip32_parse(B.bip32_serialize(B.bip32_derive(B.bip32_from_seed(self.SEED), "m/0'"),
                                               False))
        self.assertEqual(B.bip32_serialize(B.bip32_ckd(xpub, 1), False),
                         B.bip32_serialize(k, False))

    def test_hardened_from_xpub_fails(self):
        xpub = B.bip32_parse(B.bip32_serialize(B.bip32_from_seed(self.SEED), False))
        with self.assertRaises(ValueError):
            B.bip32_ckd(xpub, B._HARD)

    def test_parse_path(self):
        self.assertEqual(B.parse_path("m/44'/0'/0'/0/0"),
                         [0x8000002C, 0x80000000, 0x80000000, 0, 0])
        self.assertEqual(B.parse_path("m/0h/1"), [0x80000000, 1])


class OpsTest(unittest.TestCase):
    def test_registered(self):
        names = [o.name for o in R.by_category("Kripto para (Bitcoin)")]
        self.assertEqual(len(names), 5)
        self.assertIn("WIF özel anahtar", names)

    def test_wif_op_roundtrip(self):
        op = R.get("WIF özel anahtar")
        enc = op.run(KEY1.hex(), {"direction": "Encode (hex→WIF)", "compressed": True,
                                  "network": "mainnet"})
        self.assertEqual(enc, "KwDiBf89QgGbjEhKnhXJuH7LrciVrZi3qYjgd9M7rFU73sVHnoWn")
        dec = op.run(enc, {"direction": "Decode (WIF→hex)"})
        self.assertTrue(dec.startswith(KEY1.hex()))

    def test_priv_to_addr(self):
        op = R.get("Özel anahtar → adres")
        out = op.run(KEY1.hex(), {"network": "mainnet", "output": "Yalnız P2PKH (1…)"})
        self.assertEqual(out, "1BgGZ9tcN4rm9KBzDn7KprQz87SZ26SAMH")
        rep = op.run(B.wif_encode(KEY1, True), {"network": "mainnet", "output": "Tüm rapor"})
        self.assertIn("1BgGZ9tcN4rm9KBzDn7KprQz87SZ26SAMH", rep)
        self.assertIn("bc1q", rep)

    def test_bip39_and_bip32_ops(self):
        b39 = R.get("BIP39 tohum / mnemonic")
        seed = b39.run(Bip39Test.ABOUT, {"direction": "Mnemonic → tohum", "passphrase": "TREZOR"})
        self.assertTrue(seed.startswith("c55257c3"))
        self.assertIn("GEÇERLİ", b39.run(Bip39Test.ABOUT, {"direction": "Mnemonic doğrula"}))
        self.assertIn("GEÇERSİZ", b39.run("abandon " * 12, {"direction": "Mnemonic doğrula"}))
        b32 = R.get("BIP32 HD türetme")
        out = b32.run("000102030405060708090a0b0c0d0e0f",
                      {"source": "Tohum (hex)", "path": "m/0'", "network": "mainnet"})
        self.assertIn("xprv9uHRZ", out)
        self.assertIn("1…", out)


class VanityTest(unittest.TestCase):
    def test_prefix_check(self):
        from gui.vanity import prefix_check
        fixed, want, base, err = prefix_check("p2pkh", "GSMG", True)
        self.assertEqual((fixed, want, base, err), ("1", "GSMG", 58, None))
        fixed, want, base, err = prefix_check("p2pkh", "1GSMG", True)
        self.assertEqual(want, "GSMG")
        self.assertIsNotNone(prefix_check("p2pkh", "0OIl", True)[3])    # Base58 dışı
        fixed, want, base, err = prefix_check("bech32", "bc1qtest", True)
        self.assertEqual((fixed, want, base, err), ("bc1q", "test", 32, None))
        self.assertIsNotNone(prefix_check("bech32", "BIO", True)[3])    # bech32 dışı

    def test_worker_finds_short_prefix(self):
        _env.qapp()
        from gui.vanity import VanityWorker
        w = VanityWorker("p2pkh", "1", True)     # 1 karakter: hemen bulunur
        hits = []
        w.found.connect(lambda a, h, wif: hits.append((a, h, wif)))
        w.start()
        for _ in range(200):
            _env.pump(20)
            if hits:
                break
        w.requestInterruption()
        w.wait(3000)
        self.assertTrue(hits, "kısa önek bulunmadı")
        addr, priv_hex, wif = hits[0]
        self.assertTrue(addr.startswith("11"))
        # bulunan anahtar gerçekten o adresi veriyor
        self.assertEqual(B.p2pkh_address(B.pubkey_from_priv(bytes.fromhex(priv_hex), True)), addr)

    def test_dialog_estimate(self):
        _env.qapp()
        from gui.vanity import VanityDialog
        dlg = VanityDialog(None)
        try:
            dlg.prefix.setText("GSMG")
            _env.pump(10)
            self.assertIn("deneme", dlg.est.text())
            self.assertTrue(dlg.start_btn.isEnabled())
            dlg.prefix.setText("0OIl")          # geçersiz
            _env.pump(10)
            self.assertFalse(dlg.start_btn.isEnabled())
        finally:
            dlg.deleteLater()
            _env.pump(10)


class VerifyTieInTest(unittest.TestCase):
    def test_privkey_address_in_verify_line(self):
        from core.verify import assess, format_line
        a = assess(B.wif_encode(KEY1, True), pad_len=10)
        self.assertEqual(a["address"], "1BgGZ9tcN4rm9KBzDn7KprQz87SZ26SAMH")
        self.assertIn("Bitcoin adresi 1BgGZ9", format_line(a))
        a = assess(KEY1.hex(), pad_len=10)
        self.assertEqual(a["address"], "1BgGZ9tcN4rm9KBzDn7KprQz87SZ26SAMH")
        self.assertIsNone(assess("just some plaintext here", pad_len=10)["address"])


class ReviewRegressionTest(unittest.TestCase):
    """v1.40 inceleme bulguları."""

    def test_bip39_seed_nfkd_normalized(self):
        import hashlib
        import unicodedata
        mn = Bip39Test.ABOUT
        for pw in ("şifre", "é", "İIı"):
            with self.subTest(pw=pw):
                got = B.mnemonic_to_seed(mn, pw).hex()
                exp = hashlib.pbkdf2_hmac(
                    "sha512", unicodedata.normalize("NFKD", mn).encode(),
                    ("mnemonic" + unicodedata.normalize("NFKD", pw)).encode(), 2048, 64).hex()
                self.assertEqual(got, exp)
        # ASCII vektörü değişmez
        self.assertTrue(B.mnemonic_to_seed(mn, "TREZOR").hex().startswith("c55257c3"))

    def test_offcurve_pubkey_rejected(self):
        import hashlib
        P = B._P
        for t in range(100000):
            x = int.from_bytes(hashlib.sha256(str(t).encode()).digest(), "big") % P
            if pow((pow(x, 3, P) + 7) % P, (P - 1) // 2, P) != 1:
                break
        with self.assertRaises(ValueError):
            B._pub_point(bytes([2]) + x.to_bytes(32, "big"))
        with self.assertRaises(ValueError):
            B._pub_point(b"\x04" + (5).to_bytes(32, "big") + (7).to_bytes(32, "big"))
        with self.assertRaises(ValueError):
            R.get("Genel anahtar → adres").run(
                (bytes([2]) + x.to_bytes(32, "big")).hex(), {"network": "mainnet"})

    def test_uncompressed_wif_gives_uncompressed_address(self):
        op = R.get("Özel anahtar → adres")
        # key=1 sıkıştırılmamış WIF → sıkıştırılmamış P2PKH (farklı adres)
        u = op.run("5HpHagT65TZzG1PH3CSu63k8DbpvD8s5ip4nEB3kEsreAnchuDf",
                   {"network": "mainnet", "output": "Yalnız P2PKH (1…)"})
        self.assertEqual(u, "1EHNa6Q4Jz2uvNExL497mE43ikXhwF6kZm")
        c = op.run("KwDiBf89QgGbjEhKnhXJuH7LrciVrZi3qYjgd9M7rFU73sVHnoWn",
                   {"network": "mainnet", "output": "Yalnız P2PKH (1…)"})
        self.assertEqual(c, "1BgGZ9tcN4rm9KBzDn7KprQz87SZ26SAMH")
        rep = op.run("5HpHagT65TZzG1PH3CSu63k8DbpvD8s5ip4nEB3kEsreAnchuDf",
                     {"network": "mainnet", "output": "Tüm rapor"})
        self.assertIn("1EHNa6Q4Jz2uvNExL497mE43ikXhwF6kZm", rep)   # sıkıştırılmamış
        self.assertIn("1BgGZ9tcN4rm9KBzDn7KprQz87SZ26SAMH", rep)   # sıkıştırılmış de listede
        self.assertIn("sıkıştırılmamış", rep)

    def test_verify_testnet_address(self):
        from core.verify import _privkey_address
        self.assertEqual(_privkey_address(B.wif_encode(KEY1, True, "testnet")),
                         "mrCDrCybB6J1vRfbwM5hemdJz73FwDBC8r")
        self.assertEqual(_privkey_address(B.wif_encode(KEY1, True, "mainnet")),
                         "1BgGZ9tcN4rm9KBzDn7KprQz87SZ26SAMH")

    def test_vanity_key_not_persisted(self):
        w = _env.make_window()
        try:
            w._write_input_from_vanity("deadbeef" * 8)
            self.assertTrue(w._input_sensitive)
            w._save_state()
            self.assertEqual(w._settings().value("inputText", ""), "")
            self.assertEqual(w._settings().value("recipeSrc", ""), "")
            # kullanıcı girdiyi değiştirince bayrak kalkar ve kayıt tekrar yazılır
            w.input.setPlainText("normal metin")
            _env.pump(10)
            self.assertFalse(w._input_sensitive)
            w._save_state()
            self.assertEqual(w._settings().value("inputText", ""), "normal metin")
        finally:
            _env.close_window(w)


if __name__ == "__main__":
    unittest.main()
