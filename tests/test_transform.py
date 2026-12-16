"""Dönüşüm (core/ops/transform.py) ve metin düzenleme (core/ops/textops.py) araçları."""
from tests import _env  # noqa: F401

import sys
import time
import unittest

from core.ops.transform import (ABBinaryOp, BigIntBytesOp, LetterBigIntOp,
                                LetterDigitOp, RadixOp)
from core.ops import transform
from core.ops.textops import ChangeCaseOp, DeinterleaveOp, SelectPositionsOp, _primes_upto

TEXT = "Metin (UTF-8)"
AUTO = "Oto (önekten)"
B2, B8, B10, B16 = "2 (ikili)", "8 (sekizli)", "10 (ondalık)", "16 (hex)"
_MAX_DEC_DIGITS = getattr(transform, "_MAX_DEC_DIGITS", 0)


class RadixTest(unittest.TestCase):
    def setUp(self):
        self.op = RadixOp()

    def conv(self, data, fb, tb, prefix=False, upper=False, pad=False):
        return self.op.run(data, {"from_base": fb, "to_base": tb, "upper": upper,
                                  "prefix": prefix, "pad": pad})

    # ---------------------------------------------------- sekizli → metin
    def test_octal_to_text(self):
        self.assertEqual(self.conv("110 145", B8, TEXT), "He")
        self.assertEqual(self.conv("110,145 154\n154 157", B8, TEXT), "Hello")

    def test_text_roundtrip_every_base(self):
        src = "Merhaba şğ"
        for base in (B2, B8, B10, B16):
            for prefix in (False, True):
                with self.subTest(base=base, prefix=prefix):
                    enc = self.conv(src, TEXT, base, prefix=prefix)
                    self.assertEqual(self.conv(enc, base, TEXT), src)

    def test_invalid_octal_digit_is_an_error(self):
        with self.assertRaises(ValueError):
            self.conv("18 19", B8, TEXT)

    # ------------------------------------------------------------ önekler
    def test_auto_to_text(self):
        self.assertEqual(self.conv("0x48 0x65", AUTO, TEXT), "He")
        self.assertEqual(self.conv("72 0x65 0b1101100 0o154 111", AUTO, TEXT), "Hello")

    def test_prefixed_hex_and_binary_to_text(self):
        self.assertEqual(self.conv("0x48 0x65", B16, TEXT), "He")
        self.assertEqual(self.conv("0X48,0X65", B16, TEXT), "He")
        self.assertEqual(self.conv("0b01001000 0b01100101", B2, TEXT), "He")
        self.assertEqual(self.conv("0o110 0o145", B8, TEXT), "He")

    def test_unprefixed_streams_still_work(self):
        self.assertEqual(self.conv("48656c6c6f", B16, TEXT), "Hello")
        self.assertEqual(self.conv("48 65 6C:6c-6f", B16, TEXT), "Hello")
        self.assertEqual(self.conv("0100100001100101", B2, TEXT), "He")
        self.assertEqual(self.conv("01001000 01100101", B2, TEXT), "He")
        self.assertEqual(self.conv("72 101", B10, TEXT), "He")
        # '0b' geçerli bir hex baytıdır; hex akışında önek sayılmaz
        self.assertEqual(self.conv("48 0b 65", B16, B10), "72 11 101")
        self.assertEqual(self.conv("00 0b 41", B16, TEXT), "\x00\x0bA")

    def test_prefix_is_stripped_only_for_its_own_base(self):
        self.assertEqual(self.conv("0b1f", B16, B10), "2847")
        self.assertEqual(self.conv("0x1f", B16, B10), "31")
        self.assertEqual(self.conv("0b101", B2, B10), "5")
        self.assertEqual(self.conv("0o17", B8, B10), "15")
        for data, fb in (("0x10", B10), ("0o11", B2), ("0b11", B10), ("0x7", B8)):
            with self.subTest(data=data, fb=fb):
                with self.assertRaises(ValueError):
                    self.conv(data, fb, B10)

    def test_auto_number_to_number(self):
        self.assertEqual(self.conv("0x48 0b101 0o17 10", AUTO, B10), "72 5 15 10")
        self.assertEqual(self.conv("010", AUTO, B10), "10")
        self.assertEqual(self.conv("-0xff", AUTO, B10), "-255")
        self.assertEqual(self.conv("-0xff", B16, B10), "-255")
        self.assertEqual(self.conv("-12", B10, B16), "-c")

    def test_number_to_number_unchanged(self):
        self.assertEqual(self.conv("255", B10, B16), "ff")
        self.assertEqual(self.conv("ff", B16, B2), "11111111")
        self.assertEqual(self.conv("255 16", B10, B16, prefix=True, upper=True), "0xFF 0x10")
        self.assertEqual(self.conv("Hello", TEXT, B16), "48656c6c6f")

    def test_prefixed_tokens_shorter_than_a_byte(self):
        # önekli belirteç ayrı okunur; haneleri bitişik akışa katılıp komşusuyla birleşmez
        for data, fb, want in (("0xA 0xD", B16, "\n\r"), ("0x4 0x8", B16, "\x04\x08"),
                               ("0xd", B16, "\r"), ("0x1 0x2 0x3", B16, "\x01\x02\x03"),
                               ("0b1001000 0b1100101", B2, "He"), ("0b1 0b0", B2, "\x01\x00"),
                               ("0B1001000,0B1100101", B2, "He")):
            with self.subTest(data=data):
                self.assertEqual(self.conv(data, fb, TEXT), want)
                self.assertEqual(self.conv(data, AUTO, TEXT), want)     # iki yol tutarlı

    def test_own_prefixed_number_output_converts_back_to_text(self):
        for base in (B16, B2, B8):
            with self.subTest(base=base):
                enc = self.conv("10 13 72", B10, base, prefix=True)
                self.assertEqual(self.conv(enc, base, TEXT), "\n\rH")
                self.assertEqual(self.conv(enc, AUTO, TEXT), "\n\rH")
        self.assertEqual(self.conv("10 13", B10, B16, prefix=True), "0xa 0xd")

    def test_prefixed_tokens_with_other_separators_and_widths(self):
        self.assertEqual(self.conv("{0x48, 0x65, 0x6C}", B16, TEXT), "Hel")
        self.assertEqual(self.conv("0x48:0x65", B16, TEXT), "He")
        self.assertEqual(self.conv("0x48 65 6c", B16, TEXT), "Hel")
        # bir bayttan uzun önekli belirteç hanelerine göre baytlara açılır (maskelenmez)
        for fb in (B16, AUTO):
            with self.subTest(fb=fb):
                self.assertEqual(self.conv("0x48656c6c6f", fb, TEXT), "Hello")
                self.assertEqual(self.conv("0x4865 0x6c", fb, TEXT), "Hel")
                self.assertEqual(self.conv("0x0041", fb, TEXT), "\x00A")
        self.assertEqual(self.conv("0b0100100001100101", B2, TEXT), "He")
        self.assertEqual(self.conv("0b0100100001100101", AUTO, TEXT), "He")

    def test_tokens_outside_a_byte_are_not_masked(self):
        for data, fb in (("300", B10), ("72 256", B10), ("400", B8), ("-1", B10),
                         ("256", AUTO), ("0o400", AUTO), ("-1", AUTO), ("-0x41", AUTO)):
            with self.subTest(data=data, fb=fb):
                with self.assertRaises(ValueError) as cm:
                    self.conv(data, fb, TEXT)
                self.assertIn("bayt", str(cm.exception))
        self.assertEqual(self.conv("255", B10, B16), "ff")
        self.assertEqual(self.conv("195 167", B10, TEXT), "ç")          # sınır değerler geçerli
        self.assertEqual(self.conv("303 247", B8, TEXT), "ç")
        # v1.35: geçersiz bayt kayıpsız ham karakter (U+F700+bayt) olur; bayta birebir geri döner
        self.assertEqual(self.conv("0 255", B10, TEXT), "\x00\uf7ff")

    def test_sign_is_single_and_before_the_prefix(self):
        for data, fb in (("0x-5", B16), ("0x-5", AUTO), ("--5", B10), ("+-5", B10),
                         ("-+5", B10), ("0b+1", B2)):
            with self.subTest(data=data, fb=fb):
                with self.assertRaises(ValueError) as cm:
                    self.conv(data, fb, B10)
                self.assertNotIn("invalid literal", str(cm.exception))
        self.assertEqual(self.conv("+5 -5 -0x5", AUTO, B10), "5 -5 -5")
        self.assertEqual(self.conv("1_000", B10, B10), "1000")

    # ------------------------- → Metin: önekli belirteç açık tabanda da tek sayı
    def test_signed_prefixed_token_is_not_silently_unsigned(self):
        # '-0x41' eskiden 16 → Metin'de 'A' veriyordu (işaret ayraç sayılıp düşüyordu)
        for data, fb in (("-0x41", B16), ("-0X41", B16), ("-0x48 0x65", B16), ("0x48 -0x65", B16),
                         ("0x48,-0x65", B16), ("-0x4865", B16), ("-0b1", B2), ("-0B01000001", B2),
                         ("0b1 -0b1", B2)):
            with self.subTest(data=data):
                msgs = []
                for base in (fb, AUTO):
                    with self.assertRaises(ValueError) as cm:
                        self.conv(data, base, TEXT)
                    msgs.append(str(cm.exception))
                self.assertIn("bayt", msgs[0])
                self.assertEqual(msgs[0], msgs[1])                      # Oto ile aynı ileti
        for data, fb, want in (("+0x41", B16, "A"), ("+0X48 +0x65", B16, "He"),
                               ("-0x0", B16, "\x00"), ("+0b1", B2, "\x01"), ("-0b0", B2, "\x00")):
            with self.subTest(data=data):
                self.assertEqual(self.conv(data, fb, TEXT), want)
                self.assertEqual(self.conv(data, AUTO, TEXT), want)
        for data, fb in (("-0x0000", B16), ("-0b000000000", B2)):    # eksi sıfır: iki yol tutarlı
            with self.subTest(data=data):
                self.assertEqual(self.conv(data, fb, TEXT), self.conv(data, AUTO, TEXT))
        # tek işaret; işaretli önek bir sayı taşımalı
        for data, fb in (("--0x41", B16), ("-+0x41", B16), ("+-0x41", B16), ("+--0x41", B16),
                         ("-0x 41", B16), ("+0x 41", B16), ("--0b1", B2), ("-0b 1", B2)):
            for base in (fb, AUTO):
                with self.subTest(data=data, fb=base):
                    with self.assertRaises(ValueError):
                        self.conv(data, base, TEXT)

    def test_underscore_groups_the_digits_of_a_prefixed_token(self):
        # '0x1_0' eskiden 16 → Metin'de '\x01\x00' veriyordu ('_' ayraç sayılıyordu); Oto '\x10'
        for data, fb, want in (("0x1_0", B16, "\x10"), ("0x1_0 0x41", B16, "\x10A"),
                               ("0x4865_6c6c_6f", B16, "Hello"), ("0X48_65", B16, "He"),
                               ("0x486_56c", B16, "Hel"), ("0b1_0", B2, "\x02"),
                               ("0b0100_1000", B2, "H"), ("0B0100_1000 0b110_0101", B2, "He")):
            with self.subTest(data=data):
                self.assertEqual(self.conv(data, fb, TEXT), want)
                self.assertEqual(self.conv(data, AUTO, TEXT), want)
        # Python tamsayı sözdizimi: baştaki / sondaki / çift '_' geçersiz
        for data, fb in (("0x_10", B16), ("0x10_", B16), ("0x1__0", B16), ("0x41_ 0x42", B16),
                         ("0b_1", B2), ("0b1_", B2), ("0b1__0", B2)):
            with self.subTest(data=data):
                msgs = []
                for base in (fb, AUTO):
                    with self.assertRaises(ValueError) as cm:
                        self.conv(data, base, TEXT)
                    msgs.append(str(cm.exception))
                self.assertEqual(msgs[0], msgs[1])
        for data, fb in (("0x41_0x42", B16), ("0b1_0b1", B2)):       # '_' iki önekli sayıyı ayırmaz
            for base in (fb, AUTO):
                with self.subTest(data=data, fb=base):
                    with self.assertRaises(ValueError):
                        self.conv(data, base, TEXT)

    def test_detached_prefix_still_reads_the_following_digits(self):
        # yalın önek (hemen ardında hane yok) açık tabanda eskisi gibi ayraçtır
        self.assertEqual(self.conv("0x 48 65 6c 6c 6f", B16, TEXT), "Hello")
        self.assertEqual(self.conv("0X 48 65", B16, TEXT), "He")
        self.assertEqual(self.conv("0x48 0x 65", B16, TEXT), "He")
        self.assertEqual(self.conv("0x:48:65", B16, TEXT), "He")
        self.assertEqual(self.conv("0b 01001000 01100101", B2, TEXT), "He")

    def test_separators_still_apply_to_unprefixed_digits(self):
        # akış kuralı ('-', '_', ':' … ayraçtır) öneksiz hane dizileri için aynen sürer
        self.assertEqual(self.conv("48-65_6c:6c 6f", B16, TEXT), "Hello")
        self.assertEqual(self.conv("-48", B16, TEXT), "H")
        self.assertEqual(self.conv("4_8 6_5", B16, TEXT), "He")
        self.assertEqual(self.conv("0100_1000-0110_0101", B2, TEXT), "He")
        self.assertEqual(self.conv("-01001000", B2, TEXT), "H")
        # önekli belirteçle aynı girdide de: öneksiz haneden önceki '-' ayraçtır
        self.assertEqual(self.conv("0x48-65", B16, TEXT), "He")
        self.assertEqual(self.conv("0x48 -65", B16, TEXT), "He")
        self.assertEqual(self.conv("0b01001000-01100101", B2, TEXT), "He")
        # önekli belirteçler arasındaki diğer ayraçlar da eskisi gibi
        self.assertEqual(self.conv("0x48;0x65", B16, TEXT), "He")
        self.assertEqual(self.conv("[0x48,0x65]", B16, TEXT), "He")
        self.assertEqual(self.conv("0x41g", B16, TEXT), "A")
        # önceki sayıya bitişik '-' / '+' işaret değil ayraçtır (belirteç başında değil)
        for data, fb, want in (("0x48-0x65", B16, "He"), ("48-0x65", B16, "He"),
                               ("0x48+0x65", B16, "He"), ("0X48-0X65-0x6c", B16, "Hel"),
                               ("0b01001000-0b01100101", B2, "He"), ("1-0b1", B2, "\x01\x01")):
            with self.subTest(data=data):
                self.assertEqual(self.conv(data, fb, TEXT), want)
        # ayraçtan sonra gelen işaret yine belirtecindir
        for data in ("[-0x41]", "0x48:-0x65", "0x48;-0x65"):
            with self.subTest(data=data):
                with self.assertRaises(ValueError) as cm:
                    self.conv(data, B16, TEXT)
                self.assertIn("bayt", str(cm.exception))

    def test_prefixed_nibbles_stay_one_byte_per_token(self):
        self.assertEqual(self.conv("0b0100 1000 0b0110 0101", B2, TEXT), "\x04\x08\x06\x05")
        self.assertEqual(self.conv("0x4 8 0x6 5", B16, TEXT), "\x04\x08\x06\x05")
        self.assertEqual(self.conv("0b0100 0b1000", B2, TEXT), "\x04\x08")
        self.assertEqual(self.conv("0b0100 0b1000", AUTO, TEXT), "\x04\x08")

    def test_prefix_of_another_base_is_not_a_prefix(self):
        # taban seçiliyken başka tabanın öneki önek sayılmaz: hex/ikilide akış kuralı işler
        # ('x', 'o' ayraçtır; '0b' bir hex baytıdır), sekizli/ondalıkta belirteç geçersizdir
        for data, fb, want in (("0x41", B2, ""), ("-0x41", B2, ""), ("0x01000001", B2, " "),
                               ("0o7", B2, ""), ("0b1", B16, "\x0b"), ("0b01", B16, "\x0b\x01"),
                               ("-0b10", B16, "\x0b\x10"), ("0o7", B16, "\x07"),
                               ("0o101", B16, "\x01\x01"), ("0x41 0b01", B16, "A\x0b\x01")):
            with self.subTest(data=data, fb=fb):
                self.assertEqual(self.conv(data, fb, TEXT), want)
        for data, fb in (("0x41", B8), ("0x41", B10), ("0b1", B8), ("0b1", B10), ("0o7", B10)):
            with self.subTest(data=data, fb=fb):
                with self.assertRaises(ValueError):
                    self.conv(data, fb, TEXT)

    # ------------------------------------------------------- önek yalnız bir kez
    def test_prefix_is_accepted_only_once(self):
        # int() tabanın önekini kendisi de okur: '0x0x10' eskiden 16 oluyordu
        for data, fb in (("0x0x10", B16), ("0X0x10", B16), ("0x0X10", B16), ("+0x0x10", B16),
                         ("-0x0x10", B16), ("0x0x", B16), ("0b0b11", B2), ("0B0b11", B2),
                         ("0o0o7", B8), ("0x0x10", AUTO), ("-0x0x10", AUTO), ("0b0b11", AUTO),
                         ("0o0o7", AUTO)):
            for tb in (B10, TEXT):
                with self.subTest(data=data, fb=fb, tb=tb):
                    with self.assertRaises(ValueError) as cm:
                        self.conv(data, fb, tb)
                    self.assertNotIn("invalid literal", str(cm.exception))
        # → Metin: önek harfi önekli sayıya bitişikse girdi sessizce bölünmez (Oto ile aynı ileti)
        for data, fb in (("0x0x10", B16), ("0x10x41", B16), ("0x41x", B16), ("0x41 0x4865X", B16),
                         ("0b0b11", B2), ("0b1b", B2)):
            with self.subTest(data=data):
                msgs = []
                for base in (fb, AUTO):
                    with self.assertRaises(ValueError) as cm:
                        self.conv(data, base, TEXT)
                    msgs.append(str(cm.exception))
                self.assertEqual(msgs[0], msgs[1])
        # başka tabanın önekine benzeyen haneler sayının parçasıdır
        self.assertEqual(self.conv("0x0b10", B16, B10), "2832")
        self.assertEqual(self.conv("0x0b10", AUTO, B10), "2832")
        self.assertEqual(self.conv("0b0b11", B16, B10), "723729")
        self.assertEqual(self.conv("0x0b10", B16, TEXT), "\x0b\x10")
        self.assertEqual(self.conv("0x0b10", AUTO, TEXT), "\x0b\x10")
        self.assertEqual(self.conv("0x0 0b0 0o0 0", AUTO, B10), "0 0 0 0")

    # ------------------------------------------- önekli belirteçte ASCII haneler
    def test_digits_of_a_prefixed_token_must_be_ascii(self):
        # int() Unicode rakamlarını da okur; '0x٤١' ayrıştırmayı geçip Oto → Metin'de boş
        # çıktı veriyordu (haneler ASCII kalıbıyla baytlara açılır)
        for data, fb, tbs in (("0x٤١", AUTO, (TEXT, B10)), ("0x4١", AUTO, (TEXT, B10)),
                              ("0x４１", AUTO, (TEXT, B10)), ("-0x٤١", AUTO, (TEXT, B10)),
                              ("0x٤_١", AUTO, (TEXT, B10)), ("0b١", AUTO, (TEXT, B10)),
                              ("0o٧", AUTO, (TEXT, B10)), ("0o٧", B8, (TEXT, B10)),
                              ("0x٤١", B16, (TEXT, B10)), ("0b١", B2, (TEXT, B10)),
                              ("0x4١", B16, (TEXT, B10)), ("0x４１", B16, (TEXT, B10)),
                              ("0x41 0x٤١", B16, (TEXT,)), ("0b1_١", B2, (TEXT,))):
            for tb in tbs:
                with self.subTest(data=data, fb=fb, tb=tb):
                    with self.assertRaises(ValueError) as cm:
                        self.conv(data, fb, tb)
                    self.assertNotIn("invalid literal", str(cm.exception))
        # öneksiz ondalık Unicode rakamları eskisi gibi okunur
        self.assertEqual(self.conv("٦٥", B10, B16), "41")
        self.assertEqual(self.conv("٦٥", B10, TEXT), "A")
        self.assertEqual(self.conv("٦٥", AUTO, TEXT), "A")
        self.assertEqual(self.conv("-٣", B10, B10), "-3")

    # --------------------------------------------- hata iletisinde uzun belirteç
    def test_error_message_does_not_repeat_a_long_token(self):
        bad = "Z" * 60000
        neg = "-0x" + "41" * 30000
        for data, fb, tb, why in ((bad, B16, B10, "taban 16 için geçerli bir sayı değil"),
                                  (bad, B10, B16, "taban 10 için geçerli bir sayı değil"),
                                  (bad, AUTO, B10, "taban 10 için geçerli bir sayı değil"),
                                  (bad.lower(), B8, TEXT, "taban 8 için geçerli bir sayı değil"),
                                  ("0x" + bad, AUTO, TEXT, "taban 16 için geçerli bir sayı değil"),
                                  ("9" * 60000, B10, TEXT, "tek bayta sığmıyor"),
                                  ("7" * 60000, B8, TEXT, "tek bayta sığmıyor"),
                                  ("-" + "9" * 60000, AUTO, TEXT, "tek bayta sığmıyor"),
                                  (neg, AUTO, TEXT, "tek bayta sığmıyor"),
                                  (neg, B16, TEXT, "tek bayta sığmıyor")):
            with self.subTest(data=data[:8], fb=fb, tb=tb):
                with self.assertRaises(ValueError) as cm:
                    self.conv(data, fb, tb)
                msg = str(cm.exception)
                self.assertLess(len(msg), 220)
                self.assertTrue(msg.startswith(f"{data[:60]!r} ile başlayan {len(data)} "
                                               f"karakterlik belirteç "), msg)
                self.assertIn(why, msg)
                self.assertNotIn("…", msg)
        with self.assertRaises(ValueError) as cm:
            self.conv("  " + bad + "\n", B16, B10)
        self.assertEqual(str(cm.exception), f"'{'Z' * 60}' ile başlayan 60000 karakterlik belirteç "
                                            f"taban 16 için geçerli bir sayı değil")

    def test_error_message_keeps_a_short_token_whole(self):
        for n in (1, 59, 60):
            with self.subTest(n=n):
                with self.assertRaises(ValueError) as cm:
                    self.conv("Z" * n, B16, B10)
                self.assertEqual(str(cm.exception),
                                 f"'{'Z' * n}' taban 16 için geçerli bir sayı değil")
                with self.assertRaises(ValueError) as cm:
                    self.conv("9" * max(n, 3), B10, TEXT)
                self.assertEqual(str(cm.exception),
                                 f"'{'9' * max(n, 3)}' tek bayta sığmıyor (0–255); → Metin için "
                                 f"her belirteç bir bayt olmalı")
        with self.assertRaises(ValueError) as cm:
            self.conv("Z" * 61, B16, B10)
        self.assertEqual(str(cm.exception), f"'{'Z' * 60}' ile başlayan 61 karakterlik belirteç "
                                            f"taban 16 için geçerli bir sayı değil")

    # ------------------------------------------- 4300 hane sınırı (py3.11)
    def test_long_decimal_numbers(self):
        self.assertEqual(self.conv("9" * 4301, B10, B10), "9" * 4301)
        self.assertEqual(len(self.conv("f" * 4000, B16, B10)), len(str(16 ** 4000 - 1)))

    def test_decimal_length_is_bounded(self):
        # sınırsız ondalık dönüşüm kuadratik: 2 000 000 hane arayüzü ~13 sn dondururdu
        self.assertGreaterEqual(_MAX_DEC_DIGITS, 100_000)
        self.assertEqual(sys.get_int_max_str_digits(), _MAX_DEC_DIGITS)
        t0 = time.perf_counter()
        for data, fb, tb in (("9" * 2_000_000, B10, B16), ("f" * 2_000_000, B16, B10),
                             ("9" * (_MAX_DEC_DIGITS + 1), B10, B10)):
            with self.subTest(n=len(data), fb=fb):
                with self.assertRaises(ValueError) as cm:
                    self.conv(data, fb, tb)
                self.assertIn("çok uzun", str(cm.exception))
        self.assertLess(time.perf_counter() - t0, 2.0)
        # 2'nin kuvveti tabanlar doğrusal: sınır yok
        self.assertEqual(self.conv("f" * 400_000, B16, B2), "1" * 1_600_000)

    # ------------------------------------- yalın önekli belirteç → Metin hızı
    def test_plain_prefixed_tokens_skip_reparsing(self):
        # her '0x41' için _parse çağrısı 300 bin belirteçte 16→Metin'i ~3, Oto→Metin'i ~1,4 kat
        # yavaşlatıyordu; yalın önekli belirteç (işaretsiz, '_' ve ikinci önek yok, ASCII haneler)
        # akış yolunda hiç, Oto'da yalnız bir kez ayrıştırılır
        calls = []
        orig = self.op._parse
        self.op._parse = lambda tok, fb: (calls.append(tok), orig(tok, fb))[1]
        n = 1000
        for data, fb, out, want in ((" ".join(["0x41"] * n), B16, "A" * n, 0),
                                    (" ".join(["0X4865"] * n), B16, "He" * n, 0),
                                    (" ".join(["0xA"] * n), B16, "\n" * n, 0),
                                    (" ".join(["0b01000001"] * n), B2, "A" * n, 0),
                                    (" ".join(["0B1000001"] * n), B2, "A" * n, 0),
                                    (" ".join(["0x41"] * n), AUTO, "A" * n, n),
                                    (" ".join(["0x4865"] * n), AUTO, "He" * n, n),
                                    (" ".join(["0b01000001"] * n), AUTO, "A" * n, n)):
            with self.subTest(data=data[:12], fb=fb):
                calls.clear()
                self.assertEqual(self.conv(data, fb, TEXT), out)
                self.assertEqual(len(calls), want)
        # biçimi yalın olmayanlar eskisi gibi doğrulanır
        for data, fb, out in (("0x4_1", B16, "A"), ("+0x41", B16, "A"), ("-0x0", B16, "\x00"),
                              ("0x4_1", AUTO, "A"), ("+0x41", AUTO, "A"), ("+0b1_0", AUTO, "\x02")):
            with self.subTest(data=data, fb=fb):
                calls.clear()
                self.assertEqual(self.conv(data, fb, TEXT), out)
                self.assertEqual(len(calls), 1)
        for data, fb in (("-0x41", B16), ("0x0x10", B16), ("0x٤١", B16), ("0b0b1", B2)):
            with self.subTest(data=data, fb=fb):
                with self.assertRaises(ValueError):
                    self.conv(data, fb, TEXT)


class BigIntBytesTest(unittest.TestCase):
    def setUp(self):
        self.op = BigIntBytesOp()

    def dec(self, data, base=B10, fmt="UTF-8", endian="big"):
        return self.op.run(data, {"direction": "Decode (sayı→bayt)", "base": base,
                                  "endian": endian, "byte_fmt": fmt})

    def enc(self, data, base=B10, fmt="UTF-8", endian="big"):
        return self.op.run(data, {"direction": "Encode (bayt→sayı)", "base": base,
                                  "endian": endian, "byte_fmt": fmt})

    def test_roundtrip(self):
        for base in (B2, B8, B10, B16):
            with self.subTest(base=base):
                self.assertEqual(self.dec(self.enc("gsmg.io", base), base), "gsmg.io")

    def test_separators_and_matching_prefix_are_accepted(self):
        self.assertEqual(self.dec("65"), "A")
        self.assertEqual(self.dec(" 6 5\n"), "A")
        self.assertEqual(self.dec("6_5"), "A")
        self.assertEqual(self.dec("0x41", B16), "A")
        self.assertEqual(self.dec("0X41", B16), "A")
        self.assertEqual(self.dec("0b01000001", B2), "A")
        self.assertEqual(self.dec("0o101", B8), "A")
        self.assertEqual(self.dec("0b41", B16, fmt="Hex"), "0b41")   # hex'te '0b' veridir

    def test_invalid_characters_are_an_error(self):
        for data, base in (("-65", B10), ("0x41", B10), ("12.5", B10), ("12,5", B10),
                           ("1e5", B10), ("hello 65 world", B10), ("12g", B16),
                           ("0b12", B2), ("19", B8)):
            with self.subTest(data=data, base=base):
                with self.assertRaises(ValueError) as cm:
                    self.dec(data, base, fmt="Hex")
                self.assertNotIn("invalid literal", str(cm.exception))

    def test_empty_is_an_error(self):
        for data in ("", "   ", "0x"):
            with self.subTest(data=data):
                with self.assertRaises(ValueError):
                    self.dec(data, B16)

    def test_more_than_4300_decimal_digits(self):
        out = self.dec("1" * 4301, fmt="Hex")
        self.assertEqual(int(out, 16), int("1" * 4301))
        digits = self.enc("A" * 1800)
        self.assertGreater(len(digits), 4300)
        self.assertEqual(self.dec(digits), "A" * 1800)

    def test_decimal_length_is_bounded(self):
        t0 = time.perf_counter()
        with self.assertRaises(ValueError) as cm:
            self.dec("7" * 2_000_000, fmt="Hex")
        self.assertIn("çok uzun", str(cm.exception))
        with self.assertRaises(ValueError) as cm:
            self.enc("A" * 830_000)
        self.assertIn("çok uzun", str(cm.exception))
        self.assertLess(time.perf_counter() - t0, 2.0)
        # sınırın hemen altı çalışır; taban 16/8/2 sınırsız
        digits = "7" * _MAX_DEC_DIGITS
        self.assertEqual(self.enc(self.dec(digits, fmt="Hex"), fmt="Hex"), digits)
        self.assertEqual(len(self.enc("A" * 830_000, B16)), 1_660_000)
        self.assertEqual(self.dec("41" * 830_000, B16), "A" * 830_000)

    def test_leading_zero_bytes_are_documented(self):
        self.assertEqual(self.dec(self.enc("00616263", fmt="Hex"), fmt="Hex"), "616263")
        self.assertIn("sıfır bayt", self.op.description)


class LetterDigitTest(unittest.TestCase):
    def setUp(self):
        self.op = LetterDigitOp()

    def run_op(self, data, direction="Decode", alphabet="oabcdefghi", ignore_case=True,
               keep_unknown=False):
        full = {"Decode": "Decode (harf→rakam)", "Encode": "Encode (rakam→harf)"}[direction]
        return self.op.run(data, {"direction": full, "alphabet": alphabet,
                                  "ignore_case": ignore_case, "keep_unknown": keep_unknown})

    def test_default_alphabet_roundtrip(self):
        self.assertEqual(self.run_op("abcoi"), "12309")
        self.assertEqual(self.run_op("ABC oi"), "12309")
        self.assertEqual(self.run_op("ABC oi", keep_unknown=True), "123 09")
        self.assertEqual(self.run_op("ABCoi", ignore_case=False), "09")
        self.assertEqual(self.run_op("12309", "Encode"), "abcoi")
        self.assertEqual(self.run_op("1-2", "Encode", keep_unknown=True), "a-b")

    def test_alphabet_longer_than_ten_is_rejected(self):
        for direction, data in (("Decode", "kla"), ("Encode", "10110")):
            with self.subTest(direction=direction):
                with self.assertRaises(ValueError):
                    self.run_op(data, direction, alphabet="abcdefghijkl")
        with self.assertRaises(ValueError):
            LetterBigIntOp().run("kla", {"alphabet": "abcdefghijkl", "endian": "big",
                                         "byte_fmt": "Hex"})

    def test_non_decimal_digit_characters_do_not_crash(self):
        self.assertEqual(self.run_op("12²3", "Encode"), "abc")
        self.assertEqual(self.run_op("12²3①", "Encode", keep_unknown=True), "ab²c①")
        self.assertEqual(self.run_op("١٢", "Encode"), "ab")      # Arap-Hint rakamları

    def test_dotted_capital_i_does_not_shift_positions(self):
        self.assertEqual(self.run_op("abc", alphabet="İabc"), "123")
        self.assertEqual(self.run_op("İabc", alphabet="İabc"), "0123")
        self.assertEqual(self.run_op("abc", alphabet="İabc", ignore_case=False), "123")

    def test_out_of_range_digit_is_kept_when_asked(self):
        self.assertEqual(self.run_op("1 9 2", "Encode", alphabet="oab", keep_unknown=True), "a 9 b")
        self.assertEqual(self.run_op("1 9 2", "Encode", alphabet="oab"), "ab")

    def test_encode_writes_the_alphabet_as_typed(self):
        self.assertEqual(self.run_op("0123", "Encode", alphabet="OABCDEFGHI"), "OABC")
        self.assertEqual(self.run_op("oabc", alphabet="OABCDEFGHI"), "0123")

    def test_letter_bigint_single_step(self):
        n = str(int.from_bytes(b"gsmg.io", "big"))
        letters = "".join("oabcdefghi"[int(d)] for d in n)
        out = LetterBigIntOp().run(letters, {"alphabet": "oabcdefghi", "endian": "big",
                                             "byte_fmt": "UTF-8"})
        self.assertEqual(out, "gsmg.io")

    def test_letter_bigint_more_than_4300_digits(self):
        out = LetterBigIntOp().run("a" * 4301, {"alphabet": "oabcdefghi", "endian": "big",
                                                "byte_fmt": "Hex"})
        self.assertEqual(int(out, 16), int("1" * 4301))


class ABBinaryTest(unittest.TestCase):
    def setUp(self):
        self.op = ABBinaryOp()

    def dec(self, data, zero="a", one="b", bits=8, ignore_case=True):
        return self.op.run(data, {"direction": "Decode (a/b→metin)", "zero": zero, "one": one,
                                  "bits": bits, "ignore_case": ignore_case})

    def enc(self, data, zero="a", one="b", bits=8, ignore_case=True):
        return self.op.run(data, {"direction": "Encode (metin→a/b)", "zero": zero, "one": one,
                                  "bits": bits, "ignore_case": ignore_case})

    def test_verified_vectors(self):
        for word in ("matrixsumlist", "enter"):
            ab = "".join("b" if x == "1" else "a" for c in word for x in format(ord(c), "08b"))
            self.assertEqual(self.dec(ab), word)
            self.assertEqual(self.dec(ab.upper()), word)
            self.assertEqual(self.enc(word), ab)

    def test_description_example_is_correct(self):
        self.assertIn("abbabbab", self.op.description)
        self.assertNotIn("abbababb", self.op.description)
        self.assertEqual(self.dec("abbabbab"), "m")

    def test_encode_refuses_to_truncate(self):
        with self.assertRaises(ValueError):
            self.enc("Merhaba şğİ€")
        with self.assertRaises(ValueError):
            self.enc("\U0001f600", bits=16)
        self.assertEqual(self.dec(self.enc("şğİ€", bits=16), bits=16), "şğİ€")
        self.assertEqual(self.dec(self.enc("\U0001f600", bits=21), bits=21), "\U0001f600")
        self.assertEqual(self.dec(self.enc("\xff")), "\xff")

    def test_identical_symbols_are_rejected(self):
        for direction in (self.dec, self.enc):
            with self.assertRaises(ValueError):
                direction("abbababb", zero="a", one="a")
        with self.assertRaises(ValueError):
            self.dec("abbababb", zero="A", one="a")          # duyarsızken aynı sembol
        self.assertEqual(self.dec("aAAaAAaA", zero="a", one="A", ignore_case=False), "m")

    def test_encode_keeps_symbols_as_typed(self):
        self.assertEqual(self.enc("m", zero="A", one="B"), "ABBABBAB")
        self.assertEqual(self.enc("m", zero="A", one="B", ignore_case=False), "ABBABBAB")
        self.assertEqual(self.dec("ABBABBAB", zero="A", one="B"), "m")

    def test_out_of_range_groups_do_not_crash(self):
        self.assertEqual(self.dec("b" * 21, bits=21), "\ufffd")
        self.assertEqual(self.dec("b" * 32, bits=32), "\ufffd")
        self.assertEqual(self.dec("bbabbaaaaaaaaaaa", bits=16), "\ufffd")     # yalnız surrogate
        self.assertEqual(self.dec("a" * 15 + "b" + "b" * 32, bits=16), "\x01\uffff\uffff")


class ChangeCaseTest(unittest.TestCase):
    UP, LOW, TITLE, SENT, SWAP = ("Büyük (UPPER)", "Küçük (lower)", "Baş harf (Title)",
                                  "Cümle (Capitalize)", "Ters (sWAP)")

    def setUp(self):
        self.op = ChangeCaseOp()

    def case(self, data, mode, turkish=None):
        p = {"case": mode}
        if turkish is not None:
            p["turkish"] = turkish
        return self.op.run(data, p)

    def test_ascii_behaviour_unchanged(self):
        src = "hello WORLD foo_bar 3rd"
        self.assertEqual(self.case(src, self.UP), src.upper())
        self.assertEqual(self.case(src, self.LOW), src.lower())
        self.assertEqual(self.case(src, self.TITLE), src.title())
        self.assertEqual(self.case(src, self.SENT), src.capitalize())
        self.assertEqual(self.case(src, self.SWAP), src.swapcase())
        self.assertEqual(self.case("", self.TITLE), "")

    def test_turkish_parameter_is_optional_and_off_by_default(self):
        prm = {p.name: p for p in self.op.params()}
        self.assertIn("turkish", prm)
        self.assertFalse(prm["turkish"].default)
        self.assertEqual(self.case("IŞIK", self.LOW), "işik")          # eski kayıt: anahtar yok
        self.assertEqual(self.case("iğdır", self.UP, turkish=False), "IĞDIR")

    def test_turkish_upper_lower(self):
        self.assertEqual(self.case("IŞIK", self.LOW, turkish=True), "ışık")
        self.assertEqual(self.case("İSTANBUL", self.LOW, turkish=True), "istanbul")
        self.assertEqual(self.case("iğdır", self.UP, turkish=True), "İĞDIR")
        src = "ılık İyi"
        back = self.case(self.case(src, self.UP, turkish=True), self.LOW, turkish=True)
        self.assertEqual(back, "ılık iyi")
        self.assertEqual(len(back), len(src))

    def test_turkish_other_modes(self):
        self.assertEqual(self.case("ısparta iLE ığdır", self.TITLE, turkish=True),
                         "Isparta İle Iğdır")
        self.assertEqual(self.case("iYİ GÜNLER. ISLAK", self.SENT, turkish=True),
                         "İyi günler. Islak")
        self.assertEqual(self.case("İi Iı", self.SWAP, turkish=True), "iİ ıI")

    def test_lowering_dotted_capital_i_keeps_length(self):
        for mode in (self.LOW, self.SWAP, self.SENT, self.TITLE):
            with self.subTest(mode=mode):
                out = self.case("xİSTANBUL İ", mode)
                self.assertEqual(len(out), 11)
                self.assertNotIn("\u0307", out)
        self.assertEqual(self.case("İSTANBUL", self.LOW), "istanbul")
        self.assertEqual(self.case("İi Iı", self.SWAP), "iI iI")
        self.assertEqual(self.case("İSTANBUL", self.TITLE), "İstanbul")

    def test_title_does_not_break_at_apostrophe(self):
        self.assertEqual(self.case("don't STOP", self.TITLE), "Don't Stop")
        self.assertEqual(self.case("istanbul'da çay", self.TITLE), "Istanbul'da Çay")

    def test_sentence_case_is_per_sentence(self):
        self.assertEqual(self.case("merhaba dünya. NASIL gidiyor? iyi!\nson satır", self.SENT),
                         "Merhaba dünya. Nasil gidiyor? Iyi!\nSon satır")
        self.assertEqual(self.case("  hello. (ok) yes", self.SENT), "  Hello. (ok) yes")
        self.assertEqual(self.case("v1.2 sürümü", self.SENT), "V1.2 sürümü")

    def test_sentence_case_keeps_dotted_capital_i(self):
        # Türkçe kapalıyken de cümle başındaki 'İ' noktasını yitirmez ('Baş harf' gibi)
        src = "İstanbul güzel. İzmir de."
        for turkish in (None, False, True):
            with self.subTest(turkish=turkish):
                self.assertEqual(self.case(src, self.SENT, turkish), src)
        self.assertEqual(self.case("İI0bğ", self.SENT), "İi0bğ")
        self.assertEqual(self.case("İYİ. iyi\nİYİ", self.SENT), "İyi. Iyi\nİyi")
        self.assertEqual(self.case("İYİ. iyi\nİYİ", self.SENT, turkish=True), "İyi. İyi\nİyi")
        self.assertEqual(self.case("xİ. ıSI", self.SENT), "Xi. Isi")     # cümle içi İ → i

    def test_sentence_and_title_case_are_linear_on_blank_runs(self):
        cases = ("\n" * 60000, "\n" * 20000 + "son", "a." + " " * 200000 + "1",
                 "a\r\n\r\n" * 20000, ". " * 30000)
        t0 = time.perf_counter()
        for src in cases:
            for mode in (self.SENT, self.TITLE):
                out = self.case(src, mode)
                self.assertEqual(out.lower(), src.lower())
        self.assertLess(time.perf_counter() - t0, 0.5)       # eskiden 60 000 satır sonu ≈ 24 sn
        self.assertTrue(self.case("\n" * 20000 + "son", self.SENT).endswith("\nSon"))


class SelectPositionsTest(unittest.TestCase):
    """v1.37: sırası asal / Fibonacci / kare / üçgen olan karakterleri al ya da çıkar."""
    AZ = "abcdefghijklmnopqrstuvwxyz"

    def setUp(self):
        self.op = SelectPositionsOp()

    def run_op(self, data, seq=0, base=0, mode=0, ignore_ws=False):
        O = SelectPositionsOp
        return self.op.run(data, {"seq": O.SEQS[seq], "base": O.BASES[base],
                                  "mode": O.MODES[mode], "ignore_ws": ignore_ws})

    def test_primes_one_based(self):
        # 1'den sayınca 2., 3., 5., 7., 11., 13. ... karakterler
        self.assertEqual(self.run_op(self.AZ), "bcegkmqsw")

    def test_primes_zero_based(self):
        self.assertEqual(self.run_op(self.AZ, base=1), "cdfhlnrtx")

    def test_exclude_keeps_the_rest(self):
        self.assertEqual(self.run_op("abcdefghijklm", mode=1), "adfhijl")
        kept, dropped = self.run_op(self.AZ, mode=1), self.run_op(self.AZ)
        self.assertEqual(len(kept) + len(dropped), len(self.AZ))

    def test_other_sequences(self):
        self.assertEqual(self.run_op(self.AZ, seq=1), "abcehmu")   # 1 2 3 5 8 13 21
        self.assertEqual(self.run_op(self.AZ, seq=2), "adipy")     # 1 4 9 16 25
        self.assertEqual(self.run_op(self.AZ, seq=3), "acfjou")    # 1 3 6 10 15 21

    def test_ignore_whitespace(self):
        self.assertEqual(self.run_op("ab cd ef", ignore_ws=True), "bce")
        self.assertEqual(self.run_op("ab cd ef", ignore_ws=True, mode=1), "a d f")
        self.assertEqual(self.run_op("ab cd ef"), "b de")           # boşluk da sayılır (2,3,5,7)

    def test_edge_cases(self):
        self.assertEqual(self.run_op(""), "")
        self.assertEqual(self.run_op("a"), "")
        self.assertEqual(self.run_op("a", mode=1), "a")
        self.assertEqual(self.run_op("   ", ignore_ws=True), "")
        self.assertEqual(self.run_op("😀😁😂", ), "😁😂")            # kod noktası başına konum
        # ayrık aksan (e + U+0301) harfiyle birlikte tek konum: aksan yalnız kalmaz
        self.assertEqual(self.run_op("e\u0301abcd"), "abd")
        self.assertEqual(self.run_op("ae\u0301bcd"), "e\u0301bd")

    def test_sieve(self):
        self.assertEqual([k for k, v in enumerate(_primes_upto(30)) if v],
                         [2, 3, 5, 7, 11, 13, 17, 19, 23, 29])
        for n in (0, 1, 2):
            self.assertEqual(len(_primes_upto(n)), n + 1)
        self.assertEqual(sum(_primes_upto(100_000)), 9592)

    def test_large_input_is_fast(self):
        import time
        t = time.perf_counter()
        out = self.run_op("x" * 1_000_000)
        self.assertEqual(len(out), 78498)                           # π(10^6)
        self.assertLess(time.perf_counter() - t, 5)


class DeinterleaveTest(unittest.TestCase):
    ONE = "Tek akış (offset'ten N'er)"

    def setUp(self):
        self.op = DeinterleaveOp()

    def run_op(self, data, stride=2, mode=None, offset=0, sep="\\n", ignore_ws=False):
        return self.op.run(data, {"stride": stride, "mode": mode or self.ONE, "offset": offset,
                                  "sep": sep, "ignore_ws": ignore_ws})

    def test_single_stream(self):
        self.assertEqual(self.run_op("0123456789"), "02468")
        self.assertEqual(self.run_op("0123456789", offset=1), "13579")
        self.assertEqual(self.run_op("0 1 2 3", ignore_ws=True, offset=1), "13")

    def test_offset_beyond_stride_skips_the_head(self):
        self.assertEqual(self.run_op("0123456789", stride=2, offset=5), "579")
        self.assertEqual(self.run_op("0123456789", stride=3, offset=4), "47")
        self.assertEqual(self.run_op("0123", stride=2, offset=9), "")

    def test_mode_default_is_a_real_choice(self):
        prm = {p.name: p for p in self.op.params()}["mode"]
        self.assertIn(prm.default, prm.choices)
        self.assertEqual(prm.default, self.ONE)
        self.assertEqual(self.run_op("0123456789", mode="Tek akış"), "02468")   # eski kayıt

    def test_all_streams_and_separator_escapes(self):
        allm = "Tüm akışları ayır"
        self.assertEqual(self.run_op("012345", mode=allm), "024\n135")
        self.assertEqual(self.run_op("012345", mode=allm, sep="\\t"), "024\t135")
        self.assertEqual(self.run_op("012345", mode=allm, sep="\\r\\n"), "024\r\n135")
        self.assertEqual(self.run_op("012345", mode=allm, sep=" | "), "024 | 135")
        self.assertEqual(self.run_op("012345", stride=3, mode=allm, sep=""), "03\n14\n25")

    def test_field_conditions_follow_mode(self):
        # UX planı Aşama 5: offset yalnız tek akışta, ayraç yalnız tüm akışlarda etkin
        from core.operation import is_active
        prm = {p.name: p for p in self.op.params()}
        for mode, single in ((self.ONE, True), ("Tek akış", True), ("Tüm akışları ayır", False)):
            with self.subTest(mode=mode):
                v = {"mode": mode}
                self.assertIs(is_active(prm["offset"], v), single)
                self.assertIs(is_active(prm["sep"], v), not single)
                self.assertTrue(is_active(prm["stride"], v))
                self.assertTrue(is_active(prm["ignore_ws"], v))
        # mod eksikse varsayılan (tek akış) sayılır
        self.assertTrue(is_active(prm["offset"], {}))
        self.assertFalse(is_active(prm["sep"], {}))


class ConstantTextTest(unittest.TestCase):
    """'Sabit metin': girdiden bağımsız, yazılan metni döndürür (UX planı Aşama 8b)."""

    def setUp(self):
        from core.ops.textops import ConstantTextOp
        self.op = ConstantTextOp()

    def test_declaration(self):
        self.assertEqual(self.op.name, "Sabit metin")
        self.assertEqual(self.op.category, "Metin düzenleme")
        self.assertEqual(self.op.description,
                         "Girdiden bağımsız, yazılan metni döndürür (yeniden hesaplanmayan bir ara "
                         "sonucu reçetede sabitlemek için).")
        params = self.op.params()
        self.assertEqual(len(params), 1)
        self.assertEqual((params[0].name, params[0].ptype, params[0].default),
                         ("text", "multiline", ""))

    def test_ignores_input(self):
        for data in ("", "attack at dawn", "x" * 5000):
            with self.subTest(n=len(data)):
                self.assertEqual(self.op.run(data, {"text": "LEMON\nyellowsubmarine"}),
                                 "LEMON\nyellowsubmarine")
        self.assertEqual(self.op.run("girdi", {"text": ""}), "")

    def test_text_is_never_trimmed(self):
        text = "  baş ve son boşluk korunur  \n\n" + "ç" * 4100
        self.assertEqual(self.op.run("", {"text": text}), text)

    def test_registered(self):
        from core.ops import build_registry
        reg = build_registry()
        op = reg.get("Sabit metin")
        self.assertIsNotNone(op)
        self.assertIn(op, reg.by_category("Metin düzenleme"))
        self.assertEqual(op.run("girdi", {"text": "sabit"}), "sabit")
        self.assertEqual(len(reg.all()), 106)  # v1.30: Sıkıştırma aç, Base36, Base62; v1.31: Blok çıkar; v1.36: Kod sayfası dönüştür; v1.37: Konum seç; v1.40: 5 Bitcoin aracı


if __name__ == "__main__":
    unittest.main()
