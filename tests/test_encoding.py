"""Kodlama / bit işlemleri / özet araçları ve core.util bayt dönüşümleri."""
from tests import _env  # noqa: F401

import base64
import hashlib
import quopri
import random
import string
import time
import unittest

from core.ops import build_registry
from core.ops import encoding as enc
from core.ops import bitwise, hashing, modern
from core.util import to_bytes, from_bytes, hex_to_bytes

REG = build_registry()

# 14×14 bit matrisinin saat tersi spiral okunuşu (196 bit = 24 bayt + 4 artık bit)
SPIRAL_BITS = ("0110011101110011011011010110011100101110011010010"
               "1101111001011110111010001101000011001010111001101"
               "1001010110010101100100011010010111001101110000011"
               "0110001100001011011100111010001100101011001000000")


def defaults(op):
    """Aracın varsayılan parametre sözlüğü (arayüzün ürettiği gibi)."""
    d = {}
    for prm in op.params():
        if prm.ptype == "bool":
            d[prm.name] = bool(prm.default)
        elif prm.ptype in ("int", "float"):
            d[prm.name] = prm.default or 0
        elif prm.ptype == "choice":
            d[prm.name] = prm.default or (prm.choices[0] if prm.choices else "")
        else:
            d[prm.name] = prm.default if prm.default is not None else ""
    return d


def run(name, text, **over):
    op = REG.get(name)
    p = defaults(op)
    p.update(over)
    return op.run(text, p)


def ref_b58encode(b):
    """Basit (karesel) başvuru uygulaması."""
    n = int.from_bytes(b, "big")
    out = ""
    while n > 0:
        n, r = divmod(n, 58)
        out = enc._B58[r] + out
    return enc._B58[0] * (len(b) - len(b.lstrip(b"\x00"))) + out


def ref_b45encode(b):
    """RFC 9285 başvuru uygulaması (araçtan bağımsız alfabe ve hesap)."""
    alpha = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"
    out = []
    for i in range(0, len(b) - 1, 2):
        n = int.from_bytes(b[i:i + 2], "big")
        out += [alpha[n % 45], alpha[n // 45 % 45], alpha[n // 2025]]
    if len(b) % 2:
        out += [alpha[b[-1] % 45], alpha[b[-1] // 45]]
    return "".join(out)


# --------------------------------------------------------------------------- #
# kodlama-1: çözücülerde çıkış formatı, kodlayıcılarda giriş formatı
# --------------------------------------------------------------------------- #
class ByteFormatTest(unittest.TestCase):
    BYTE_TOOLS = ["Base64", "Base32", "Base16 / Hex", "ASCII85 / Base85", "Base58 (Bitcoin)", "Base45",
                  "İkili (Binary)", "Sekizli (Octal)", "Ondalık (char kodları)", "Quoted-Printable"]

    def test_base64_decode_binary_is_lossless_with_hex_output(self):
        self.assertEqual(run("Base64", "//79", direction="Decode", out_fmt="Hex"), "fffefd")

    def test_base58_address_payload_as_hex(self):
        got = run("Base58 (Bitcoin)", "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa", direction="Decode", out_fmt="Hex")
        self.assertEqual(got, "0062e907b15cbf27d5425399ebf6f0fb50ebb88f18c29b7d93")

    def test_salted_blob_chain_hashes_real_bytes(self):
        raw = b"Salted__" + bytes(range(240, 256))
        latin = run("Base64", base64.b64encode(raw).decode(), direction="Decode", out_fmt="Latin-1")
        self.assertEqual(run("SHA-256", latin, in_fmt="Latin-1"), hashlib.sha256(raw).hexdigest())

    def test_all_byte_tools_roundtrip_arbitrary_bytes(self):
        # Beklenen kodlama araçtan değil başvuru kodlayıcıdan alınır: giriş/çıkış formatı
        # yok sayılırsa (hex METNİ UTF-8 olarak kodlanırsa) iki yön de başarısız olur.
        raw = bytes([0, 0, 255, 254, 128, 13, 10, 65, 200, 1, 2, 3, 97])
        reference = {
            "Base64": base64.b64encode(raw).decode(),
            "Base32": base64.b32encode(raw).decode(),
            "Base16 / Hex": raw.hex(),
            "ASCII85 / Base85": base64.a85encode(raw).decode(),
            "Base58 (Bitcoin)": ref_b58encode(raw),
            "Base45": ref_b45encode(raw),
            "İkili (Binary)": " ".join(f"{b:08b}" for b in raw),
            "Sekizli (Octal)": " ".join(f"{b:03o}" for b in raw),
            "Ondalık (char kodları)": " ".join(str(b) for b in raw),
            "Quoted-Printable": quopri.encodestring(raw).decode("ascii"),
        }
        self.assertEqual(sorted(reference), sorted(self.BYTE_TOOLS))
        for name in self.BYTE_TOOLS:
            with self.subTest(tool=name):
                self.assertEqual(run(name, raw.hex(), direction="Encode", in_fmt="Hex"), reference[name])
                self.assertEqual(run(name, reference[name], direction="Decode", out_fmt="Hex"), raw.hex())

    def test_other_variants_and_formats_use_real_bytes(self):
        raw = bytes([0, 255, 254, 128, 13, 10, 65, 200])
        b64 = base64.b64encode(raw).decode()
        for variant, coded in (("Base85 (b85)", base64.b85encode(raw).decode()),
                               ("ASCII85", base64.a85encode(raw).decode())):
            with self.subTest(variant=variant):
                self.assertEqual(run("ASCII85 / Base85", b64, direction="Encode", variant=variant,
                                     in_fmt="Base64"), coded)
                self.assertEqual(run("ASCII85 / Base85", coded, direction="Decode", variant=variant,
                                     out_fmt="Base64"), b64)
        self.assertEqual(run("Base32", raw.decode("latin-1"), direction="Encode", in_fmt="Latin-1"),
                         base64.b32encode(raw).decode())
        self.assertEqual(run("Base58 (Bitcoin)", ref_b58encode(raw), direction="Decode",
                             out_fmt="Ondalık (boşluklu)"), " ".join(str(b) for b in raw))

    def test_defaults_stay_utf8(self):
        for name in self.BYTE_TOOLS:
            with self.subTest(tool=name):
                coded = run(name, "Merhaba Dünya", direction="Encode")
                self.assertEqual(run(name, coded, direction="Decode"), "Merhaba Dünya")

    def test_old_param_dicts_without_formats_still_work(self):
        # analysis.py ve eski kayıtlar in_fmt/out_fmt içermeyen sözlüklerle çağırır
        self.assertEqual(enc.Base45Op().run("BB8", {"direction": "Decode"}), "AB")
        self.assertEqual(enc.Base64Op().run("aGVsbG8=", {"direction": "Decode", "urlsafe": False}), "hello")
        self.assertEqual(enc.Base64Op().run("hello", {"direction": "Encode", "urlsafe": False}), "aGVsbG8=")
        self.assertEqual(enc.Base58Op().run("StV1DL6CwTryKyV", {"direction": "Decode"}), "hello world")
        self.assertEqual(enc.Base16Op().run("6869", {"direction": "Decode", "delim": ""}), "hi")
        self.assertEqual(enc.BinaryOp().run("01101000 01101001", {"direction": "Decode", "delim": " "}), "hi")


# --------------------------------------------------------------------------- #
# kodlama-4: hex / ikili çözücü önekleri ve geçersiz karakterler
# --------------------------------------------------------------------------- #
# Yalnız 'Base16 / Hex' aracının (geniş ayraç kuralı) çözdüğü, hepsi b"Hello" eden girdiler
LOOSE_ONLY_HEX = ("48.65.6c.6c.6f", "48;65;6c;6c;6f", "%48%65%6c%6c%6f", "48|65|6c|6c|6f", "48_65_6c_6c_6f",
                  "'48656c6c6f'", '"48 65 6c 6c 6f"', "[48, 65, 6c, 6c, 6f]", "{0x48, 0x65, 0x6c, 0x6c, 0x6f}",
                  "<48 65 6c 6c 6f>", "48/65/6c/6c/6f", "48 – 65 – 6c – 6c – 6f")


class HexBinaryDecodeTest(unittest.TestCase):
    def hexd(self, s, **kw):
        return run("Base16 / Hex", s, direction="Decode", **kw)

    def bind(self, s, **kw):
        return run("İkili (Binary)", s, direction="Decode", **kw)

    def test_hex_prefixes(self):
        for s in ("0x41 0x42", "0X4142", "\\x41\\x42", "0x41,0x42", "41 42", "41:42", "41-42", "4142", "41\n42"):
            with self.subTest(s=s):
                self.assertEqual(self.hexd(s), "AB")

    def test_hex_short_prefixed_tokens_are_bytes(self):
        self.assertEqual(self.hexd("0x4 0x1", out_fmt="Hex"), "0401")

    def test_hex_invalid_character_is_reported(self):
        for s in ("ç41", "4g41", "Hello World", "41 4z"):
            with self.subTest(s=s):
                with self.assertRaises(ValueError) as cm:
                    self.hexd(s)
                self.assertIn("Geçersiz hex", str(cm.exception))

    def test_hex_punctuation_is_a_separator(self):
        # ARAÇTA harf/rakam olmayan her karakter ayraçtır (Sekizli/Ondalık ile aynı kural).
        # to_bytes(…, "Hex") bu geniş kuralı KULLANMAZ → StrictHexFormatTest
        for s in LOOSE_ONLY_HEX:
            with self.subTest(s=s):
                self.assertEqual(self.hexd(s), "Hello")
        self.assertEqual(self.hexd("DE.AD.BE.EF", out_fmt="Hex"), "deadbeef")

    def test_hex_letters_still_fail_between_punctuation(self):
        for s in ("48.65.6g", "48h 65h", "x48 x65", "4²"):
            with self.subTest(s=s):
                with self.assertRaises(ValueError) as cm:
                    self.hexd(s)
                self.assertIn("Geçersiz hex", str(cm.exception))
        with self.assertRaises(ValueError) as cm:
            self.hexd("48.65.6")
        self.assertIn("tek", str(cm.exception))

    def test_input_with_separators_only_is_an_error_not_empty_output(self):
        # Ayraç kuralı genişledi; hiç hane içermeyen girdi sessizce boş bayt dizisi olmamalı
        for s in (".... . .-.. .-.. --- / .-- --- .-. .-.. -..", "!!!", "....", ",", " - ", "0x"):
            with self.subTest(s=s):
                with self.assertRaises(ValueError) as cm:
                    self.hexd(s)
                self.assertIn("hex hanesi yok", str(cm.exception))
                with self.assertRaises(ValueError):
                    to_bytes(s, "Hex")
                with self.assertRaises(ValueError):
                    run("SHA-256", s, in_fmt="Hex")
        for s in (".... . .-.. .-.. --- / .-- --- .-. .-.. -..", "!!!", "....", ",", " - ", "0b"):
            with self.subTest(s=s):
                with self.assertRaises(ValueError) as cm:
                    self.bind(s)
                self.assertIn("ikili hane yok", str(cm.exception))
        for s in ("", "  ", "\n"):
            with self.subTest(s=s):
                self.assertEqual(self.hexd(s), "")
                self.assertEqual(self.bind(s), "")
                self.assertEqual(to_bytes(s, "Hex"), b"")
        self.assertEqual(self.bind("101"), "")          # 8'e tamamlanmayan bitler atılır (eski davranış)

    def test_hex_odd_length_is_reported_in_turkish(self):
        with self.assertRaises(ValueError) as cm:
            self.hexd("414")
        self.assertIn("tek", str(cm.exception))

    def test_hex_own_delimiter_roundtrips(self):
        for d in ("", " ", ":", "%", "\\x", " 0x", ", "):
            with self.subTest(delim=d):
                coded = run("Base16 / Hex", "hello", direction="Encode", delim=d)
                self.assertEqual(self.hexd(coded, delim=d), "hello")

    def test_to_bytes_hex_matches_tool_and_keeps_valid_inputs(self):
        self.assertEqual(to_bytes("0x41 0x42", "Hex"), b"AB")
        rnd = random.Random(4)
        for _ in range(200):
            raw = bytes(rnd.randrange(256) for _ in range(rnd.randrange(0, 40)))
            h = raw.hex()
            sep = rnd.choice(["", " ", ":", ",", "-", "\n", "\t", "\r\n"])
            text = sep.join(h[i:i + 2] for i in range(0, len(h), 2))
            if rnd.random() < 0.5:
                text = text.upper()
            self.assertEqual(to_bytes(text, "Hex"), raw)
        for bad in ("zz", "4g", "abc"):
            with self.assertRaises(ValueError):
                to_bytes(bad, "Hex")

    def test_binary_prefixes(self):
        self.assertEqual(self.bind("0b01000001"), "A")
        self.assertEqual(self.bind("0b01000001 0b01000010"), "AB")
        self.assertEqual(self.bind("0B1000001"), "A")          # önekli kısa belirteç bir bayttır
        self.assertEqual(self.bind("01000001,01000010"), "AB")

    def test_binary_punctuation_is_a_separator(self):
        for s in ("01001000.01101001", "01001000|01101001", "01001000;01101001", "[01001000, 01101001]",
                  "01001000/01101001", "'0100100001101001'", "0100_1000 0110_1001", "{0b1001000, 0b1101001}"):
            with self.subTest(s=s):
                self.assertEqual(self.bind(s), "Hi")

    def test_binary_invalid_character_is_reported(self):
        for s in ("2", "0100000x", "abc", "01001000.0110100l", "01001000 ²"):
            with self.subTest(s=s):
                with self.assertRaises(ValueError) as cm:
                    self.bind(s)
                self.assertIn("Geçersiz ikili", str(cm.exception))

    def test_binary_own_delimiter_roundtrips(self):
        for d in ("", " ", ",", "-", ".", "/", ":", "|"):
            with self.subTest(delim=d):
                coded = run("İkili (Binary)", "ab", direction="Encode", delim=d)
                self.assertEqual(self.bind(coded, delim=d), "ab")

    def test_binary_trailing_bits_keep_verified_spiral_result(self):
        # Doğrulanmış akış: 14×14 matris → saat tersi spiral (196 bit) → ikili çözme.
        # Sondaki 4 bit bir bayt etmez; bu akış bozulmamalı.
        self.assertEqual(len(SPIRAL_BITS), 196)
        self.assertEqual(self.bind(SPIRAL_BITS), "gsmg.io/theseedisplanted")
        rows = "\n".join(SPIRAL_BITS[i:i + 14] for i in range(0, 196, 14))
        self.assertEqual(self.bind(rows), "gsmg.io/theseedisplanted")


# --------------------------------------------------------------------------- #
# kodlama-4 (kalıntı): to_bytes(…, "Hex") katıdır; geniş ayraç kuralı yalnız Base16 aracındadır
# --------------------------------------------------------------------------- #
class StrictHexFormatTest(unittest.TestCase):
    def test_base64_looking_text_is_not_hex(self):
        # '=', '+', '/' ayraç sayılırsa Base64 şifreli metin Hex sanılır (modern araçlarda 'Oto')
        for s in ("ab==", "de/ad+be", "2A==", "e/8=", "ab+/cd==", "ab==\n", "0xc=", "3/A="):
            with self.subTest(s=s):
                with self.assertRaises(ValueError) as cm:
                    to_bytes(s, "Hex")
                self.assertIn("Geçersiz hex karakteri", str(cm.exception))
                with self.assertRaises(ValueError):
                    hex_to_bytes(s)

    def test_loose_separators_are_rejected_outside_the_hex_tool(self):
        for s in LOOSE_ONLY_HEX:
            with self.subTest(s=s):
                with self.assertRaises(ValueError) as cm:
                    to_bytes(s, "Hex")
                self.assertIn("Geçersiz hex karakteri", str(cm.exception))
                with self.assertRaises(ValueError):
                    hex_to_bytes(s)                     # varsayılan kip katıdır
                self.assertEqual(hex_to_bytes(s, loose=True), b"Hello")

    def test_strict_separators_and_prefixes_are_kept(self):
        # Boşluk karakterleri, ':' ',' '-' ve '0x' / '\x' önekleri iki kipte de geçerlidir
        for s in ("4142", "41 42", "41:42", "41,42", "41-42", "41\t42", "41\n42", "41\r\n42", " 41 42 \n",
                  "41, 42", "41 - 42", "0x41 0x42", "0X4142", "\\x41\\x42", "0x41,0x42", "0x41, 0x42",
                  "41\N{NO-BREAK SPACE}42"):
            with self.subTest(s=s):
                self.assertEqual(to_bytes(s, "Hex"), b"AB")
                self.assertEqual(hex_to_bytes(s), b"AB")
                self.assertEqual(hex_to_bytes(s, loose=True), b"AB")
        self.assertEqual(to_bytes("0x4 0x1", "Hex"), b"\x04\x01")

    def test_strict_error_names_the_strict_separators(self):
        with self.assertRaises(ValueError) as cm:
            hex_to_bytes("48.65")
        msg = str(cm.exception)
        self.assertIn("'.'", msg)
        self.assertIn(": , -", msg)
        self.assertNotIn("harf/rakam olmayan", msg)
        with self.assertRaises(ValueError) as cm:
            hex_to_bytes("48h", loose=True)
        self.assertIn("harf/rakam olmayan", str(cm.exception))

    def test_digitless_and_odd_inputs_keep_their_errors(self):
        for s in (",", " - ", ":", "0x", "\\x"):
            with self.subTest(s=s):
                with self.assertRaises(ValueError) as cm:
                    to_bytes(s, "Hex")
                self.assertIn("hex hanesi yok", str(cm.exception))
        for s in ("414", "41 4", "0x41 4"):
            with self.subTest(s=s):
                with self.assertRaises(ValueError) as cm:
                    to_bytes(s, "Hex")
                self.assertIn("tek", str(cm.exception))
        for s in ("", "  ", "\n"):
            with self.subTest(s=s):
                self.assertEqual(to_bytes(s, "Hex"), b"")

    def test_hex_input_and_key_formats_of_other_tools_are_strict(self):
        want = hashlib.sha256(bytes.fromhex("deadbeef")).hexdigest()
        self.assertEqual(run("SHA-256", "de:ad be-ef", in_fmt="Hex"), want)
        self.assertEqual(run("SHA-256", "0xde 0xad 0xbe 0xef", in_fmt="Hex"), want)
        for s in ("de/ad+be", "ab==", "48.65.6c", "[48, 65]"):
            with self.subTest(s=s):
                with self.assertRaises(ValueError):
                    run("SHA-256", s, in_fmt="Hex")
                with self.assertRaises(ValueError):
                    run("XOR (anahtarlı)", s, key="00", key_fmt="Hex", in_fmt="Hex")
                with self.assertRaises(ValueError):
                    run("XOR (anahtarlı)", "A", key=s, key_fmt="Hex")

    def test_base16_tool_keeps_every_loose_input(self):
        for s, want in (("DE.AD.BE.EF", "deadbeef"), ("48;65;6c;6c;6f", "48656c6c6f"),
                        ("%48%65%6c%6c%6f", "48656c6c6f"), ("48|65|6c", "48656c"), ("48_65_6c", "48656c"),
                        ("'48656c'", "48656c"), ('"48 65"', "4865"), ("[48, 65]", "4865"),
                        ("{0x48, 0x65}", "4865"), ("48 65 6C 6C 6F", "48656c6c6f")):
            with self.subTest(s=s):
                self.assertEqual(run("Base16 / Hex", s, direction="Decode", out_fmt="Hex"), want)
        for s in ("ç41", "4g41", "48h 65h", "x48", "4²", "0xx41", "U+0041"):
            with self.subTest(s=s):
                with self.assertRaises(ValueError) as cm:
                    run("Base16 / Hex", s, direction="Decode")
                self.assertIn("Geçersiz hex", str(cm.exception))

    def test_base16_delimiter_label_does_not_claim_encode_only(self):
        # Ayraç çözmede de kabul edilir; parametre ADI (kayıtlı reçeteler) değişmez
        prm = next(p for p in REG.get("Base16 / Hex").params() if p.name == "delim")
        self.assertEqual(prm.label, "Ayraç")
        self.assertEqual(run("Base16 / Hex", "hi", direction="Encode", delim=":"), "68:69")
        self.assertEqual(run("Base16 / Hex", "68:69", direction="Decode", delim=":"), "hi")


# --------------------------------------------------------------------------- #
# kodlama-4 (kalıntı, uçtan uca): modern araçların 'Oto' giriş algılaması katı Hex'e dayanır
# --------------------------------------------------------------------------- #
HEXDIGITS = frozenset(string.hexdigits)


@unittest.skipUnless(modern._HAVE, "pycryptodome kurulu değil")
class ModernAutoInputRoundTripTest(unittest.TestCase):
    """Varsayılan (Oto) formatlarla Encrypt → Decrypt: Base64 şifreli metin Hex sanılmamalı.

    Oto + Decrypt kuralı: girdi tümüyle geçerli Hex ise Hex, değilse Base64. Bu yüzden Base64
    çıktısı YALNIZ hex hanelerinden oluşan şifreli metin (ör. '1c29') Hex okunur (belgelenmiş
    sınır); '0x' önekli biçim de geçerli Hex'tir. Bu iki sınıf atlanmaz: ayrı sayılır ve
    "Hex okunur, format elle Base64 seçilince doğru çözülür" diye doğrulanır.
    """

    KEYS = 320
    TOOLS = (("RC4 (ARC4)", "anahtar-{:03d}"), ("ChaCha20", "anahtar-{:03d}" + "!" * 21),
             ("Salsa20", "anahtar-{:03d}" + "!" * 21))
    ONE = list(string.ascii_lowercase)                                    # 26 × 1 bayt
    TWO = [a + b for a in "abcdef" for b in "uvwxyz"]                     # 36 × 2 bayt
    THREE = [a + b + c for a in "abc" for b in "xyz" for c in "0123"]     # 36 × 3 bayt

    def sweep(self, name, key_tpl, plains):
        """Her anahtar × düz metin için Encrypt → Decrypt. Döner: (denenen, salt hex sayısı,
        '0x' önekli sayısı, hatalar)."""
        op = REG.get(name)
        dec = defaults(op)
        self.assertEqual((dec["direction"], dec["in_fmt"], dec["out_fmt"]),
                         ("Decrypt", "Oto (yöne göre)", "Oto (yöne göre)"))
        tried = pure = prefixed = 0
        failures = []
        for i in range(self.KEYS):
            p = dict(dec, key=key_tpl.format(i))
            for plain in plains:
                ct = op.run(plain, dict(p, direction="Encrypt"))
                tried += 1
                try:
                    back = op.run(ct, p)
                except ValueError as e:
                    back = e
                is_pure = set(ct) <= HEXDIGITS
                is_prefixed = ct[:2] in ("0x", "0X") and len(ct) > 2 and set(ct[2:]) <= HEXDIGITS
                if is_pure or is_prefixed:
                    pure += is_pure
                    prefixed += is_prefixed
                    ok = (back == op.run(ct, dict(p, in_fmt="Hex"))
                          and op.run(ct, dict(p, in_fmt="Base64")) == plain)
                else:
                    ok = back == plain
                if not ok:
                    failures.append((p["key"], plain, ct, back))
        return tried, pure, prefixed, failures

    def test_one_and_two_byte_plaintexts_always_roundtrip(self):
        for name, key_tpl in self.TOOLS:
            for plains in (self.ONE, self.TWO):
                with self.subTest(tool=name, size=len(plains[0])):
                    tried, pure, prefixed, failures = self.sweep(name, key_tpl, plains)
                    self.assertEqual(tried, self.KEYS * len(plains))
                    # 1–2 baytın Base64'ü '=' ile biter → geçerli Hex OLAMAZ: sınır sınıfları boş
                    self.assertEqual((pure, prefixed), (0, 0))
                    self.assertEqual(len(failures), 0, f"{tried} gidiş-dönüşten başarısız olanlar; "
                                                       f"ilk örnekler: {failures[:3]}")

    def test_three_byte_plaintexts_roundtrip_except_valid_hex_base64(self):
        for name, key_tpl in self.TOOLS:
            with self.subTest(tool=name):
                tried, pure, prefixed, failures = self.sweep(name, key_tpl, self.THREE)
                self.assertEqual(len(failures), 0, f"{tried} gidiş-dönüşten başarısız olanlar; "
                                                   f"ilk örnekler: {failures[:3]}")
                # Sınır gerçekten sınandı: 4 Base64 karakterinin hepsi hex hanesi ≈ (22/64)^4 = %1,4
                self.assertGreater(pure, 0)
                self.assertLess(pure + prefixed, tried // 25)

    def test_padded_base64_of_one_byte_is_not_read_as_hex(self):
        # 'A' ile biten 1 baytlık Base64 ('2A=='): '=' ayraç sayılınca Hex 2a sanılıp '93' çıkıyordu
        rc4 = REG.get("RC4 (ARC4)")
        p = dict(defaults(rc4), key="k00")
        self.assertEqual(rc4.run("a", dict(p, direction="Encrypt")), "2A==")
        self.assertEqual(rc4.run("2A==", p), "a")

    def test_zero_x_prefixed_base64_is_valid_hex_by_the_same_rule(self):
        # Sınırın ikinci (çok daha seyrek, 3 baytta ≈ %0,006) biçimi: Hex formatı '0x' önekini
        # kabul ettiği için '0x' ile başlayıp hex haneleriyle süren Base64 de "tümüyle geçerli
        # Hex"tir ve Oto'da Hex okunur; format elle Base64 seçilince doğru çözülür.
        rc4 = REG.get("RC4 (ARC4)")
        p = dict(defaults(rc4), key="anahtar-1600")
        self.assertEqual(rc4.run("az0", dict(p, direction="Encrypt")), "0xe0")
        self.assertEqual(rc4.run("0xe0", p), rc4.run("e0", dict(p, in_fmt="Hex")))
        self.assertEqual(rc4.run("0xe0", dict(p, in_fmt="Base64")), "az0")

    def test_auto_still_reads_separated_hex_dumps(self):
        rc4 = REG.get("RC4 (ARC4)")
        d = defaults(rc4)
        h = rc4.run("merhaba", dict(d, direction="Encrypt", out_fmt="Hex"))
        pairs = [h[i:i + 2] for i in range(0, len(h), 2)]
        for text in (h, h.upper(), " ".join(pairs), ":".join(pairs), ",".join(pairs), "-".join(pairs),
                     "\n".join(pairs), " ".join("0x" + x for x in pairs)):
            with self.subTest(text=text):
                self.assertEqual(rc4.run(text, d), "merhaba")


# --------------------------------------------------------------------------- #
# kodlama-2: Z85
# --------------------------------------------------------------------------- #
class Z85Test(unittest.TestCase):
    RAW = bytes.fromhex("864fd26fb559f75b")

    def test_reference_vector(self):
        self.assertEqual(run("ASCII85 / Base85", "HelloWorld", direction="Decode", variant="Z85", out_fmt="Hex"),
                         self.RAW.hex())
        self.assertEqual(run("ASCII85 / Base85", self.RAW.hex(), direction="Encode", variant="Z85", in_fmt="Hex"),
                         "HelloWorld")

    def test_z85_differs_from_ascii85(self):
        z = run("ASCII85 / Base85", "hello", direction="Encode", variant="Z85")
        a = run("ASCII85 / Base85", "hello", direction="Encode", variant="ASCII85")
        self.assertNotEqual(z, a)
        self.assertEqual(run("ASCII85 / Base85", z, direction="Decode", variant="Z85"), "hello")

    def test_b85_only_characters_are_rejected(self):
        with self.assertRaises(ValueError):
            run("ASCII85 / Base85", "Hello;orld", direction="Decode", variant="Z85")

    def test_other_variants_unchanged(self):
        self.assertEqual(run("ASCII85 / Base85", "Hello World!", direction="Encode", variant="ASCII85"),
                         base64.a85encode(b"Hello World!").decode())
        self.assertEqual(run("ASCII85 / Base85", "Hello World!", direction="Encode", variant="Base85 (b85)"),
                         base64.b85encode(b"Hello World!").decode())


# --------------------------------------------------------------------------- #
# kodlama-7: Base45
# --------------------------------------------------------------------------- #
class Base45Test(unittest.TestCase):
    def test_rfc_vectors(self):
        for plain, coded in (("AB", "BB8"), ("Hello!!", "%69 VD92EX0"), ("base-45", "UJCLQE7W581"),
                             ("ietf!", "QED8WEX0")):
            self.assertEqual(run("Base45", plain, direction="Encode"), coded)
            self.assertEqual(run("Base45", coded, direction="Decode"), plain)

    def test_leading_space_symbol_roundtrips(self):
        for word in ("start", "hallo", "stop the car", "stuff", "free", "llama", "edit", "$"):
            with self.subTest(word=word):
                coded = run("Base45", word, direction="Encode")
                self.assertTrue(coded.startswith(" "))
                self.assertEqual(run("Base45", coded, direction="Decode"), word)

    def test_random_roundtrip(self):
        rnd = random.Random(7)
        for _ in range(3000):
            s = "".join(chr(rnd.randrange(32, 127)) for _ in range(rnd.randrange(0, 12)))
            self.assertEqual(run("Base45", run("Base45", s, direction="Encode"), direction="Decode"), s)

    def test_surrounding_line_breaks_are_ignored(self):
        self.assertEqual(run("Base45", "BB8\r\n", direction="Decode"), "AB")
        self.assertEqual(run("Base45", "\n QEGECQ2\n", direction="Decode"), "start")

    def test_invalid_input_is_reported_in_turkish(self):
        for s, word in (("A", "uzunluğu"), ("abc", "Geçersiz Base45 karakteri"), (":::", "65535"),
                        ("ZZ", "255"), ("BB8A", "uzunluğu")):
            with self.subTest(s=s):
                with self.assertRaises(ValueError) as cm:
                    run("Base45", s, direction="Decode")
                self.assertIn(word, str(cm.exception))


# --------------------------------------------------------------------------- #
# kodlama-8: Sekizli / Ondalık / A1Z26 ayraçları
# --------------------------------------------------------------------------- #
class DelimiterTest(unittest.TestCase):
    DELIMS = ["", " ", ",", "-", ".", "/", ":", ", ", "|", "x"]

    def test_octal_roundtrips_with_every_delimiter(self):
        for d in self.DELIMS:
            with self.subTest(delim=d):
                coded = run("Sekizli (Octal)", "ab çay", direction="Encode", delim=d)
                self.assertEqual(run("Sekizli (Octal)", coded, direction="Decode", delim=d), "ab çay")

    def test_octal_forms(self):
        self.assertEqual(run("Sekizli (Octal)", "141142", direction="Decode"), "ab")
        self.assertEqual(run("Sekizli (Octal)", "\\141\\142", direction="Decode"), "ab")
        self.assertEqual(run("Sekizli (Octal)", "0o141 0o142", direction="Decode"), "ab")
        self.assertEqual(run("Sekizli (Octal)", "110 145 154 154 157", direction="Decode"), "Hello")
        self.assertEqual(run("Sekizli (Octal)", "7 10", direction="Decode", out_fmt="Hex"), "0708")

    def test_octal_zero_padded_token_is_one_number(self):
        # 'Ayraç' boş değilken baştaki sıfırlar bir sayının parçasıdır (0o000141 = 'a')
        self.assertEqual(run("Sekizli (Octal)", "000141", direction="Decode"), "a")
        self.assertEqual(run("Sekizli (Octal)", "000141 000142", direction="Decode"), "ab")
        self.assertEqual(run("Sekizli (Octal)", "000000141", direction="Decode", out_fmt="Hex"), "61")
        self.assertEqual(run("Sekizli (Octal)", "0141 00142", direction="Decode"), "ab")
        self.assertEqual(run("Sekizli (Octal)", "000", direction="Decode", out_fmt="Hex"), "00")
        self.assertEqual(run("Sekizli (Octal)", "000000", direction="Decode", out_fmt="Hex"), "00")
        # Ayraçsız (bayt başına 3 hane) çıktı hâlâ üçerli gruplanır
        self.assertEqual(run("Sekizli (Octal)", "141142", direction="Decode"), "ab")
        self.assertEqual(run("Sekizli (Octal)", "001141142", direction="Decode", out_fmt="Hex"), "016162")

    def test_octal_own_output_without_delimiter_keeps_leading_nul_bytes(self):
        # Araç 'Ayraç' boşken bayt başına 3 hane üretir; aynı ayarla NUL baytları da geri gelmeli
        for raw in (b"\x00a", b"\x00\x00\x01", b"\x00", b"\x00\x00", b"a\x00b", bytes(range(8))):
            with self.subTest(raw=raw):
                coded = run("Sekizli (Octal)", raw.hex(), direction="Encode", in_fmt="Hex", delim="")
                self.assertEqual(run("Sekizli (Octal)", coded, direction="Decode", out_fmt="Hex", delim=""),
                                 raw.hex())

    def test_number_lists_without_any_number_are_an_error(self):
        for name, word in (("Sekizli (Octal)", "sekizli sayı yok"), ("Ondalık (char kodları)", "ondalık sayı yok")):
            for s in ("....", "!!!", ".... . .-.. .-.. --- / .-- --- .-. .-.. -..", ",", " - "):
                with self.subTest(tool=name, s=s):
                    with self.assertRaises(ValueError) as cm:
                        run(name, s, direction="Decode")
                    self.assertIn(word, str(cm.exception))
            for s in ("", "  ", "\n"):
                with self.subTest(tool=name, s=s):
                    self.assertEqual(run(name, s, direction="Decode"), "")

    def test_octal_invalid_values_are_reported(self):
        for s in ("148 151", "777", "14x"):
            with self.subTest(s=s):
                with self.assertRaises(ValueError) as cm:
                    run("Sekizli (Octal)", s, direction="Decode")
                self.assertIn("ekizli", str(cm.exception))

    def test_decimal_roundtrips_with_separating_delimiters(self):
        for d in self.DELIMS:
            if d == "":
                continue
            with self.subTest(delim=d):
                coded = run("Ondalık (char kodları)", "ab çay", direction="Encode", delim=d)
                self.assertEqual(run("Ondalık (char kodları)", coded, direction="Decode", delim=d), "ab çay")

    def test_decimal_without_delimiter_is_a_clear_error(self):
        for s in ("9798", "256", "1" * 6000):
            with self.subTest(n=len(s)):
                with self.assertRaises(ValueError) as cm:
                    run("Ondalık (char kodları)", s, direction="Decode")
                self.assertIn("0–255", str(cm.exception))
        with self.assertRaises(ValueError) as cm:
            run("Ondalık (char kodları)", "97 9b", direction="Decode")
        self.assertIn("Geçersiz ondalık", str(cm.exception))

    def test_a1z26_roundtrips_with_separating_delimiters(self):
        for d in self.DELIMS:
            if d == "":
                continue
            with self.subTest(delim=d):
                coded = run("A1Z26", "hello", direction="Encode", delim=d)
                self.assertEqual(run("A1Z26", coded, direction="Decode", delim=d), "HELLO")

    def test_a1z26_without_delimiter_is_a_clear_error(self):
        with self.assertRaises(ValueError) as cm:
            run("A1Z26", "85121215", direction="Decode")
        self.assertIn("ayraç", str(cm.exception))


# --------------------------------------------------------------------------- #
# kodlama-6: Mors
# --------------------------------------------------------------------------- #
class MorseTest(unittest.TestCase):
    def test_roundtrip_keeps_words(self):
        coded = run("Mors kodu", "HELLO WORLD", direction="Encode")
        self.assertEqual(coded, ".... . .-.. .-.. --- / .-- --- .-. .-.. -..")
        self.assertEqual(run("Mors kodu", coded, direction="Decode"), "HELLO WORLD")

    def test_decode_word_separators(self):
        for s in (".... .. / - .... . .-. .", ".... ..   - .... . .-. .", ".... ..|- .... . .-. .",
                  ".... ..\n- .... . .-. .", "  .... ..  /  - .... . .-. .  "):
            with self.subTest(s=s):
                self.assertEqual(run("Mors kodu", s, direction="Decode"), "HI THERE")

    def test_unicode_dots_and_dashes(self):
        self.assertEqual(run("Mors kodu", "···· ·", direction="Decode"), "HE")
        self.assertEqual(run("Mors kodu", "–––", direction="Decode"), "O")
        self.assertEqual(run("Mors kodu", "...|---|...", direction="Decode"), "S O S")

    def test_unknown_symbols_are_marked_not_dropped(self):
        self.assertEqual(run("Mors kodu", ".... x ....", direction="Decode"), "H?H")
        self.assertEqual(run("Mors kodu", "a#b", direction="Encode"), ".- ? -...")
        self.assertEqual(run("Mors kodu", "çay", direction="Encode"), "? .- -.--")

    def test_input_without_any_morse_is_an_error(self):
        for s in ("Hello World", "...---...", "12 34"):
            with self.subTest(s=s):
                with self.assertRaises(ValueError) as cm:
                    run("Mors kodu", s, direction="Decode")
                self.assertIn("Mors", str(cm.exception))
        self.assertEqual(run("Mors kodu", "", direction="Decode"), "")
        self.assertEqual(run("Mors kodu", " / ", direction="Decode"), "")

    def test_real_question_mark_is_not_an_unknown_token(self):
        # '..--..' Mors'ta '?' harfidir; bilinmeyen belirteç işaretiyle karıştırılmamalı
        self.assertEqual(run("Mors kodu", "..--..", direction="Decode"), "?")
        self.assertEqual(run("Mors kodu", "..--.. ..--..", direction="Decode"), "??")
        self.assertEqual(run("Mors kodu", "..--.. / ..--..", direction="Decode"), "? ?")
        self.assertEqual(run("Mors kodu", "..--.. x", direction="Decode"), "??")
        for plain in ("?", "??", "? ?", "WHY?", "?!"):
            with self.subTest(plain=plain):
                coded = run("Mors kodu", plain, direction="Encode")
                self.assertEqual(run("Mors kodu", coded, direction="Decode"), plain)

    def test_every_table_symbol_roundtrips(self):
        for ch in enc._MORSE:
            with self.subTest(ch=ch):
                self.assertEqual(run("Mors kodu", run("Mors kodu", ch, direction="Encode"), direction="Decode"), ch)

    def test_slash_character_still_encodes(self):
        coded = run("Mors kodu", "A/B", direction="Encode")
        self.assertEqual(coded, ".- -..-. -...")
        self.assertEqual(run("Mors kodu", coded, direction="Decode"), "A/B")

    def test_decode_without_optional_params(self):
        self.assertEqual(enc.MorseOp().run("... --- ...", {"direction": "Decode"}), "SOS")


# --------------------------------------------------------------------------- #
# kodlama-9: A1Z26
# --------------------------------------------------------------------------- #
class A1Z26Test(unittest.TestCase):
    def test_encode_only_ascii_letters(self):
        self.assertEqual(run("A1Z26", "hello", direction="Encode"), "8 5 12 12 15")
        self.assertEqual(run("A1Z26", "Straße", direction="Encode"), "19 20 18 1 5")
        self.assertEqual(run("A1Z26", "ß", direction="Encode"), "")
        self.assertEqual(run("A1Z26", "ﬁ", direction="Encode"), "")
        self.assertEqual(run("A1Z26", "çay", direction="Encode"), "1 25")

    def test_decode_range_is_checked(self):
        self.assertEqual(run("A1Z26", "8 5 12 12 15", direction="Decode"), "HELLO")
        self.assertEqual(run("A1Z26", "8-5-12-12-15", direction="Decode"), "HELLO")
        self.assertEqual(run("A1Z26", "1 26", direction="Decode"), "AZ")
        self.assertEqual(run("A1Z26", "0 27 100 5", direction="Decode"), "???E")
        self.assertEqual(run("A1Z26", "8 99999999 5", direction="Decode"), "H?E")
        self.assertEqual(run("A1Z26", "-5 0", direction="Decode"), "E?")
        self.assertEqual(run("A1Z26", "²", direction="Decode"), "")
        self.assertEqual(run("A1Z26", "abc 8 x9", direction="Decode"), "H")
        self.assertEqual(run("A1Z26", "8.5", direction="Decode"), "HE")
        self.assertEqual(run("A1Z26", "", direction="Decode"), "")

    def test_decode_without_any_letter_value_is_an_error(self):
        for s in ("0", "27", "110 145 154 154 157"):
            with self.subTest(s=s):
                with self.assertRaises(ValueError) as cm:
                    run("A1Z26", s, direction="Decode")
                self.assertIn("1–26", str(cm.exception))

    def test_analysis_style_call(self):
        self.assertEqual(enc.A1Z26Op().run("8 5 12 12 15", {"direction": "Decode", "delim": " "}), "HELLO")


# --------------------------------------------------------------------------- #
# kodlama-5: Latin-1 girişinde sessiz '?' yok
# --------------------------------------------------------------------------- #
class Latin1Test(unittest.TestCase):
    def test_unencodable_character_raises_turkish_error(self):
        with self.assertRaises(ValueError) as cm:
            to_bytes("aş", "Latin-1")
        msg = str(cm.exception)
        self.assertIn("Latin-1", msg)
        self.assertIn("'ş'", msg)
        self.assertIn("UTF-8", msg)

    def test_latin1_range_still_works(self):
        self.assertEqual(to_bytes("çöüÇÖÜ", "Latin-1"), b"\xe7\xf6\xfc\xc7\xd6\xdc")
        allb = bytes(range(256))
        self.assertEqual(to_bytes(from_bytes(allb, "Latin-1"), "Latin-1"), allb)

    def test_hash_no_longer_collapses_distinct_inputs(self):
        with self.assertRaises(ValueError):
            run("SHA-256", "ş", in_fmt="Latin-1")
        self.assertEqual(run("SHA-256", "ç", in_fmt="Latin-1"), hashlib.sha256(b"\xe7").hexdigest())


# --------------------------------------------------------------------------- #
# KK-3: 'Ondalık (boşluklu)' girişinde ham Python iletisi yok
# --------------------------------------------------------------------------- #
class DecimalInputFormatTest(unittest.TestCase):
    FMT = "Ondalık (boşluklu)"

    def _err(self, s):
        with self.assertRaises(ValueError) as cm:
            to_bytes(s, self.FMT)
        msg = str(cm.exception)
        for raw in ("invalid literal", "bytes must be in range", "Exceeds the limit"):
            self.assertNotIn(raw, msg)
        self.assertNotIn("…", msg)
        return msg

    def test_invalid_token_message(self):
        for s, tok in (("abc", "'abc'"), ("72 x", "'x'"), ("1.5", "'1.5'"), ("0x41", "'0x41'"),
                       ("72;101", "'72;101'"), ("²", "'²'")):
            with self.subTest(s=s):
                msg = self._err(s)
                self.assertIn(tok, msg)
                self.assertIn("ondalık bayt değeri değil", msg)
                self.assertIn("0-255", msg)

    def test_out_of_range_message(self):
        for s, tok in (("256", "'256'"), ("72 -1", "'-1'"), ("1000", "'1000'")):
            with self.subTest(s=s):
                msg = self._err(s)
                self.assertIn(tok, msg)
                self.assertIn("bir bayta sığmaz", msg)
                self.assertIn("0-255", msg)
        # int() dönüşüm sınırını aşan çok uzun sayı da aralık hatasıdır
        msg = self._err("9" * 5000)
        self.assertIn("bir bayta sığmaz", msg)
        self.assertIn("toplam 5000 karakter", msg)
        # alt çizgiyle gruplanmış haneler de sayıdır ('1_0' = 10): çok uzunu yine aralık hatasıdır
        self.assertEqual(to_bytes("1_0 2_5_5", self.FMT), bytes([10, 255]))
        self.assertIn("bir bayta sığmaz", self._err("1_" * 5000 + "1"))
        self.assertIn("Geçersiz ondalık belirteç", self._err("1__0"))

    def test_long_token_shows_first_60_chars_and_length(self):
        msg = self._err("a" * 100)
        self.assertIn(repr("a" * 60) + " (toplam 100 karakter)", msg)
        self.assertNotIn("a" * 61, msg)

    def test_valid_inputs_unchanged(self):
        for s, want in (("72 101 108", b"Hel"), ("72,101,108", b"Hel"), ("72, 101 ,108", b"Hel"),
                        ("", b""), ("  ", b""), ("+5 -0 007", b"\x05\x00\x07"), ("1_0", b"\x0a"),
                        ("0 255", b"\x00\xff"), (",,72,,", b"H")):
            with self.subTest(s=s):
                self.assertEqual(to_bytes(s, self.FMT), want)
        allb = bytes(range(256))
        self.assertEqual(to_bytes(from_bytes(allb, self.FMT), self.FMT), allb)


# --------------------------------------------------------------------------- #
# kodlama-12: XOR / AND-OR varsayılan anahtarı
# --------------------------------------------------------------------------- #
class BitwiseDefaultKeyTest(unittest.TestCase):
    def test_defaults_do_not_apply_a_hidden_mask(self):
        for name in ("XOR (anahtarlı)", "AND / OR (anahtarlı)"):
            with self.subTest(tool=name):
                op = REG.get(name)
                key = next(p for p in op.params() if p.name == "key")
                self.assertEqual(key.default, "")
                self.assertTrue(key.placeholder)
                with self.assertRaises(ValueError) as cm:
                    run(name, "A")
                self.assertIn("boş olamaz", str(cm.exception))

    def test_explicit_keys_unchanged(self):
        self.assertEqual(run("XOR (anahtarlı)", "A", key="00", key_fmt="Hex"), "A")
        self.assertEqual(run("XOR (anahtarlı)", "A", key="00"), "q")
        self.assertEqual(run("AND / OR (anahtarlı)", "A", key="0F", key_fmt="Hex", out_fmt="Hex"), "01")
        self.assertEqual(bitwise.XOROp().run("hello", {"key": "k", "key_fmt": "UTF-8", "in_fmt": "UTF-8",
                                                      "out_fmt": "Hex"}), "030e070704")


# --------------------------------------------------------------------------- #
# kodlama-10 / modern-13: Base64 (araç ve to_bytes)
# --------------------------------------------------------------------------- #
class Base64Test(unittest.TestCase):
    def dec(self, s, **kw):
        return run("Base64", s, direction="Decode", **kw)

    def test_unpadded_input_with_inner_whitespace(self):
        for s in ("aGVsbG8", "aGVs\nbG8", "aGVs bG8gd29ybGQ", "aGVs\r\nbG8=", " aGVsbG8= \n"):
            with self.subTest(s=s):
                self.assertTrue(self.dec(s).startswith("hello"))
        self.assertEqual(self.dec("aGVs bG8gd29ybGQ"), "hello world")

    def test_both_alphabets_accepted_in_both_modes(self):
        for urlsafe in (False, True):
            with self.subTest(urlsafe=urlsafe):
                self.assertEqual(self.dec("_-_-", urlsafe=urlsafe, out_fmt="Hex"), "ffeffe")
                self.assertEqual(self.dec("/+/+", urlsafe=urlsafe, out_fmt="Hex"), "ffeffe")
                self.assertEqual(self.dec("Pz8-", urlsafe=urlsafe), "??>")

    def test_encode_alphabet_still_follows_the_option(self):
        self.assertEqual(run("Base64", "ffefbe", direction="Encode", in_fmt="Hex", urlsafe=False), "/+++")
        self.assertEqual(run("Base64", "ffefbe", direction="Encode", in_fmt="Hex", urlsafe=True), "_---")

    def test_foreign_characters_are_reported(self):
        for s in ("aGVs*bG8=", "çç", "Hello World!"):
            with self.subTest(s=s):
                with self.assertRaises(ValueError) as cm:
                    self.dec(s)
                self.assertIn("Geçersiz Base64 karakteri", str(cm.exception))

    def test_impossible_length_is_reported(self):
        with self.assertRaises(ValueError) as cm:
            self.dec("Hello")
        self.assertIn("uzunluğu", str(cm.exception))

    def test_concatenated_padded_blocks_are_all_decoded(self):
        self.assertEqual(self.dec("aGVsbG8=\naGVsbG8="), "hellohello")

    def test_to_bytes_base64(self):
        self.assertEqual(to_bytes("_-_-", "Base64"), b"\xff\xef\xfe")
        self.assertEqual(to_bytes("aGVs\nbG8", "Base64"), b"hello")
        self.assertEqual(to_bytes("", "Base64"), b"")
        with self.assertRaises(ValueError):
            to_bytes("aGVs*bG8=", "Base64")

    def test_to_bytes_multiline_unpadded_openssl_style(self):
        rnd = random.Random(13)
        for n in range(0, 130):
            raw = bytes(rnd.randrange(256) for _ in range(n))
            b64 = base64.b64encode(raw).decode()
            for nl in ("\n", "\r\n"):
                wrapped = nl.join(b64[i:i + 64] for i in range(0, len(b64), 64))
                for text in (wrapped, wrapped + nl, wrapped.rstrip("="), wrapped.rstrip("=") + nl):
                    self.assertEqual(to_bytes(text, "Base64"), raw, (n, nl))


# --------------------------------------------------------------------------- #
# kodlama-11: Base32
# --------------------------------------------------------------------------- #
class Base32Test(unittest.TestCase):
    def dec(self, s, **kw):
        return run("Base32", s, direction="Decode", **kw)

    def test_missing_padding_and_whitespace(self):
        for s, want in (("NBSWY3DP", "hello"), ("nbswy3dp", "hello"), ("NBSWY3A", "hell"), ("NBSWY3A=", "hell"),
                        ("MFRGG", "abc"), ("MFRGG===", "abc"), ("ME", "a"), ("NBSW Y3DP", "hello"),
                        ("NBSW\nY3DP", "hello"), ("", "")):
            with self.subTest(s=s):
                self.assertEqual(self.dec(s), want)

    def test_totp_style_secret(self):
        self.assertEqual(self.dec("JBSW Y3DP EHPK 3PXP", out_fmt="Hex"), "48656c6c6f21deadbeef")

    def test_invalid_input_is_reported_in_turkish(self):
        for s, word in (("çç", "Geçersiz Base32 karakteri"), ("NBSW1", "Geçersiz Base32 karakteri"),
                        ("NBS", "uzunluğu")):
            with self.subTest(s=s):
                with self.assertRaises(ValueError) as cm:
                    self.dec(s)
                self.assertIn(word, str(cm.exception))


# --------------------------------------------------------------------------- #
# kodlama-3: Base58 hızı ve XOR brute-force
# --------------------------------------------------------------------------- #
class Base58Test(unittest.TestCase):
    def test_matches_reference_implementation(self):
        rnd = random.Random(58)
        cases = [b"", b"\x00", b"\x00\x00\x01", b"hello world", b"\xff" * 70, b"\x00" * 5 + b"\xff" * 200]
        cases += [bytes(rnd.randrange(256) for _ in range(rnd.randrange(0, 400))) for _ in range(300)]
        for raw in cases:
            coded = enc._b58encode(raw)
            self.assertEqual(coded, ref_b58encode(raw))
            self.assertEqual(enc._b58decode(coded), raw)

    def test_known_vectors(self):
        self.assertEqual(run("Base58 (Bitcoin)", "hello world", direction="Encode"), "StV1DL6CwTryKyV")
        self.assertEqual(run("Base58 (Bitcoin)", "StV1DL6CwTryKyV", direction="Decode"), "hello world")
        self.assertEqual(enc._b58decode(" StV1DL6CwTryKyV\n"), b"hello world")

    def test_large_input_does_not_freeze(self):
        data = "a" * 60000
        t0 = time.perf_counter()
        coded = run("Base58 (Bitcoin)", data, direction="Encode")
        back = run("Base58 (Bitcoin)", coded, direction="Decode")
        took = time.perf_counter() - t0
        self.assertEqual(back, data)
        self.assertLess(took, 2.0, f"60 KB Base58 gidiş-dönüşü {took:.2f} sn sürdü")

    def test_invalid_character_is_reported_in_turkish(self):
        for s in ("0OIl", "abc!def"):
            with self.subTest(s=s):
                with self.assertRaises(ValueError) as cm:
                    run("Base58 (Bitcoin)", s, direction="Decode")
                self.assertIn("Geçersiz Base58 karakteri", str(cm.exception))


class XorBruteTest(unittest.TestCase):
    @staticmethod
    def reference(b, printable):
        lines = []
        for k in range(256):
            res = bytes(c ^ k for c in b)
            # v1.35: UTF-8 olmayan baytlar kayıpsız ham karakter (eskiden Latin-1 harfi)
            from core.rawbytes import decode_lossless
            txt = decode_lossless(res)
            if printable and not all(32 <= ord(c) < 127 or c in "\r\n\t" for c in txt):
                continue
            lines.append(f"{k:3d} (0x{k:02x}): {txt}")
        return "\n".join(lines) if lines else "(yazdırılabilir sonuç yok)"

    def test_output_identical_to_reference(self):
        rnd = random.Random(1)
        cases = ["", "A", "Hello World", "Merhaba Dünya şğ", "line1\r\nline2\t!"]
        cases += ["".join(chr(rnd.randrange(1, 0x250)) for _ in range(rnd.randrange(1, 30))) for _ in range(40)]
        for text in cases:
            for printable in (True, False):
                self.assertEqual(run("XOR tek bayt brute-force", text, printable=printable),
                                 self.reference(text.encode("utf-8"), printable))

    def test_candidates_are_never_truncated(self):
        text = "A" * 5000
        out = run("XOR tek bayt brute-force", text, printable=True)
        self.assertIn("  0 (0x00): " + "A" * 5000 + "\n", out)
        self.assertIn(" 32 (0x20): " + "a" * 5000 + "\n", out)
        self.assertNotIn("…", out)

    def test_large_input_is_fast(self):
        t0 = time.perf_counter()
        run("XOR tek bayt brute-force", "A" * 200000, printable=True)
        self.assertLess(time.perf_counter() - t0, 2.0)


# --------------------------------------------------------------------------- #
# kodlama-13: anlaşılır hata iletileri, Quoted-Printable, Adobe ASCII85
# --------------------------------------------------------------------------- #
class FriendlyDecodeTest(unittest.TestCase):
    def test_quoted_printable_with_raw_non_ascii(self):
        self.assertEqual(run("Quoted-Printable", "çay=20D=C3=BCnya", direction="Decode"), "çay Dünya")
        self.assertEqual(run("Quoted-Printable", "Merhaba=20D=C3=BCnya", direction="Decode"), "Merhaba Dünya")

    def test_ascii85_adobe_wrapper(self):
        self.assertEqual(run("ASCII85 / Base85", '<~87cURD]i,"Ebo80~>', direction="Decode"), "Hello World!")
        self.assertEqual(run("ASCII85 / Base85", '87cURD]i,"Ebo80', direction="Decode"), "Hello World!")

    def test_non_ascii_input_is_reported_in_turkish(self):
        for variant in ("ASCII85", "Base85 (b85)", "Z85"):
            with self.subTest(variant=variant):
                with self.assertRaises(ValueError) as cm:
                    run("ASCII85 / Base85", "çç", direction="Decode", variant=variant)
                self.assertNotIsInstance(cm.exception, UnicodeError)
                self.assertIn("Geçersiz", str(cm.exception))


# --------------------------------------------------------------------------- #
# kodlama-14: özet araçları
# --------------------------------------------------------------------------- #
class HashingTest(unittest.TestCase):
    def test_iteration_help_names_the_tools_own_algorithm(self):
        for name, algo in (("MD5", "md5"), ("CRC32", "crc32"), ("BLAKE2b", "blake2b"), ("SHA-256", "sha256")):
            with self.subTest(tool=name):
                prm = next(p for p in REG.get(name).params() if p.name == "iterations")
                self.assertIn(f"{algo}(", prm.help)
                if algo != "sha256":
                    self.assertNotIn("sha256", prm.help)

    def test_fixed_tools_match_hashlib_and_generic_tool(self):
        for name, algo in (("MD5", "md5"), ("SHA-1", "sha1"), ("SHA-256", "sha256"), ("SHA-512", "sha512"),
                           ("SHA3-256", "sha3_256"), ("BLAKE2s", "blake2s")):
            with self.subTest(tool=name):
                want = hashlib.new(algo, b"abc").hexdigest()
                self.assertEqual(run(name, "abc"), want)
                self.assertEqual(run("Hash (tüm algoritmalar)", "abc", algo=algo), want)
        self.assertEqual(run("CRC32", "abc"), "352441c2")
        self.assertEqual(run("Adler-32", "abc"), "024d0127")

    def test_iterations_chain_hex_text(self):
        once = hashlib.sha256(b"abc").hexdigest()
        twice = hashlib.sha256(once.encode()).hexdigest()
        self.assertEqual(run("SHA-256", "abc", iterations=2), twice)
        self.assertEqual(run("Hash (tüm algoritmalar)", "abc", algo="sha256", iterations=2), twice)
        self.assertEqual(hashing.OPERATIONS[0].run("abc", {"in_fmt": "UTF-8"}), hashlib.md5(b"abc").hexdigest())

    def test_shake_length(self):
        self.assertEqual(run("Hash (tüm algoritmalar)", "abc", algo="shake_128", length=5),
                         hashlib.shake_128(b"abc").hexdigest(5))

    def test_dead_shake_field_removed(self):
        self.assertFalse(hasattr(REG.get("MD5"), "shake_len"))

    def test_unknown_algorithm_is_a_turkish_error(self):
        with self.assertRaises(ValueError) as cm:
            run("Hash (tüm algoritmalar)", "abc", algo="yok_algo")
        self.assertIn("desteklenmeyen", str(cm.exception))
        with self.assertRaises(ValueError) as cm:
            run("HMAC", "abc", algo="yok_algo")
        self.assertIn("desteklenmeyen", str(cm.exception))

    def test_hmac_unchanged(self):
        import hmac
        self.assertEqual(run("HMAC", "abc", key="secret"),
                         hmac.new(b"secret", b"abc", "sha256").hexdigest())
        self.assertEqual(run("HMAC", "abc", key="736563726574", key_fmt="Hex", algo="md5"),
                         hmac.new(b"secret", b"abc", "md5").hexdigest())


class DecompressBase36Base62Test(unittest.TestCase):
    """v1.30: Sıkıştırma aç, Base36, Base62 (Otomatik analizin ek adımları da bunları kullanır)."""

    TEXT = "Gizli not: kapı şifresi mutfakta — 2026"

    def test_decompress_every_format_and_auto(self):
        import bz2, gzip, zlib
        op = enc.DecompressOp()
        raw = self.TEXT.encode()
        comp = {"gzip": gzip.compress(raw, mtime=0), "zlib": zlib.compress(raw), "bz2": bz2.compress(raw)}
        co = zlib.compressobj(9, zlib.DEFLATED, -15)
        comp["deflate (ham)"] = co.compress(raw) + co.flush()
        for mode, data in comp.items():
            for fmt, text in (("Base64", base64.b64encode(data).decode()), ("Hex", data.hex())):
                with self.subTest(mode=mode, fmt=fmt):
                    self.assertEqual(op.run(text, {"in_fmt": fmt, "mode": mode, "out_fmt": "UTF-8"}), self.TEXT)
                    self.assertEqual(op.run(text, {"in_fmt": fmt, "mode": "Otomatik", "out_fmt": "UTF-8"}), self.TEXT)

    def test_decompress_rejects_plain_data(self):
        with self.assertRaises(Exception):
            enc.DecompressOp().run(base64.b64encode(b"not compressed at all").decode(),
                                   {"in_fmt": "Base64", "mode": "gzip", "out_fmt": "UTF-8"})

    def test_base36_and_base62_round_trip_with_leading_zero_bytes(self):
        for op in (enc.Base36Op(), enc.Base62Op()):
            for raw in (b"", b"\x00", b"\x00\x00hi", self.TEXT.encode(), bytes(range(256))):
                e = op.run(raw.hex(), {"direction": "Encode", "in_fmt": "Hex", "out_fmt": "Hex"})
                with self.subTest(op=op.name, raw=raw[:8]):
                    self.assertEqual(op.run(e, {"direction": "Decode", "in_fmt": "UTF-8", "out_fmt": "Hex"}),
                                     raw.hex())

    def test_known_vectors(self):
        b36 = enc.Base36Op()
        # "hi" = 0x6869 = 26729 = 20·36² + 22·36 + 17 → "kmh"
        self.assertEqual(b36.run("hi", {"direction": "Encode", "in_fmt": "UTF-8", "out_fmt": "UTF-8"}), "kmh")
        self.assertEqual(b36.run("KMH", {"direction": "Decode", "in_fmt": "UTF-8", "out_fmt": "UTF-8"}), "hi")
        b62 = enc.Base62Op()
        self.assertEqual(b62.run("hi", {"direction": "Encode", "in_fmt": "UTF-8", "out_fmt": "UTF-8"}), "6x7")   # 26729 = 6·62² + 59·62 + 7
        with self.assertRaises(ValueError):
            b62.run("ab-c", {"direction": "Decode", "in_fmt": "UTF-8", "out_fmt": "UTF-8"})


class BaconSymbolsTest(unittest.TestCase):
    """Bacon: A/B sembolleri seçilebilir; eski kayıt (anahtar yok) aynı davranır."""

    def test_defaults_unchanged(self):
        op = enc.BaconOp()
        self.assertEqual(op.run("Hi", {"direction": "Encode"}), "AABBB ABAAA")
        self.assertEqual(op.run("aabbb x abaaa", {"direction": "Decode"}), "HI")
        self.assertEqual(op.run("Hi", {"direction": "Encode", "a_sym": "A", "b_sym": "B"}),
                         "AABBB ABAAA")
        prms = {prm.name: prm for prm in op.params()}
        self.assertEqual((prms["a_sym"].label, prms["a_sym"].default), ("A sembolü", "A"))
        self.assertEqual((prms["b_sym"].label, prms["b_sym"].default), ("B sembolü", "B"))

    def test_custom_symbols_round_trip(self):
        op = enc.BaconOp()
        p = {"direction": "Encode", "a_sym": "0", "b_sym": "1"}
        self.assertEqual(op.run("Hi", p), "00111 01000")
        self.assertEqual(op.run("00111-01000", dict(p, direction="Decode")), "HI")
        # büyük/küçük harf duyarsız
        q = {"direction": "Decode", "a_sym": "x", "b_sym": "Y"}
        self.assertEqual(op.run("xxYYY XyXXX", q), "HI")

    def test_swapped_symbols(self):
        op = enc.BaconOp()
        # A↔B takası: AABBB (H) → BBAAA olarak okunur = 24 = Y
        self.assertEqual(op.run("AABBB", {"direction": "Decode", "a_sym": "B", "b_sym": "A"}), "Y")
        self.assertEqual(op.run("Hi", {"direction": "Encode", "a_sym": "B", "b_sym": "A"}),
                         "BBAAA BABBB")

    def test_bad_symbols(self):
        op = enc.BaconOp()
        for a, b in [("", "B"), ("A", ""), ("AB", "C"), ("A", "a"), ("x", "x")]:
            for d in ("Encode", "Decode"):
                with self.subTest(a=a, b=b, d=d), self.assertRaises(ValueError):
                    op.run("AABBB", {"direction": d, "a_sym": a, "b_sym": b})


if __name__ == "__main__":
    unittest.main()
