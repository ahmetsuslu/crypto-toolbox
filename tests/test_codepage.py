"""v1.36: kod sayfası dönüşümü (EBCDIC) ve işaret/ham bayt bloğundan harflere Magic zinciri.
Veriler sentetiktir."""
from tests import _env  # noqa: F401

import random
import unittest

from core.ops import build_registry
from core.ops import analysis as A
from core.ops import codepage as CP
from core.ops.classical import BeaufortOp
from core.ops.signatures import find_embedded, next_stage_blocks
from core.rawbytes import decode_lossless, encode_lossless

REG = build_registry()
MSG = "The quick brown fox jumps over the lazy dog while the old lighthouse keeper sleeps soundly tonight"


def _beaufort(text, key):
    op = BeaufortOp()
    v = {p.name: p.default for p in (op.params() if callable(op.params) else op.params)}
    v["key"] = key
    return op.run(text, v)


def _symbols(letters, cp="cp1141"):
    """Harflerin ASCII baytları EBCDIC sanılıp Windows-1252'ye yazılmış hali (ham bayt metni)."""
    return decode_lossless(letters.encode("ascii").decode(cp).encode("cp1252", errors="ctb-c1"))


class TranscodeTest(unittest.TestCase):
    def test_cp1141_is_cp273_with_euro(self):
        self.assertEqual("€".encode("cp1141"), b"\x9f")
        self.assertEqual(bytes(range(256)).decode("cp1141")[:0x9F], bytes(range(0x9F)).decode("cp273"))

    def test_symbols_back_to_letters_and_reverse(self):
        letters = (lambda rnd: "".join(rnd.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(300)))(random.Random(1))
        sym = _symbols(letters)
        op = REG.get("Kod sayfası dönüştür (EBCDIC…)")
        self.assertEqual(op.run(sym, {"src": "Windows-1252 (Batı)", "dst": "EBCDIC 1141 (Almanca, €)"}), letters)
        self.assertEqual(op.run(letters, {"src": "EBCDIC 1141 (Almanca, €)", "dst": "Windows-1252 (Batı)"}), sym)
        self.assertEqual(len(set(encode_lossless(sym))), 26)

    def test_ebcdic_letters_picks_the_page_that_gives_only_letters(self):
        letters = (lambda rnd: "".join(rnd.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(200)))(random.Random(2))
        cp, out = CP.ebcdic_letters(_symbols(letters))
        self.assertIn(cp, ("cp1141", "cp273"))
        self.assertEqual(out, letters)
        self.assertIsNone(CP.ebcdic_letters("!!!???,,,..." * 10))

    def test_unencodable_char_is_a_clear_error(self):
        op = REG.get("Kod sayfası dönüştür (EBCDIC…)")
        with self.assertRaises(ValueError):
            op.run("ğ", {"src": "UTF-8", "dst": "EBCDIC 037 (ABD/Kanada)"})


class SymbolBlockTest(unittest.TestCase):
    def test_detected_inside_text_with_tool(self):
        letters = (lambda rnd: "".join(rnd.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(120)))(random.Random(3))
        text = "A message first.\r\n\r\n" + _symbols(letters) + "\r\n\r\n123456789012"
        sigs = [s for s in next_stage_blocks(text) if s["id"] == "symblock"]
        self.assertEqual(len(sigs), 1)
        self.assertEqual(sigs[0]["tool"][0], "Kod sayfası dönüştür (EBCDIC…)")
        self.assertEqual(sigs[0]["tool"][1]["dst"], "EBCDIC 1141 (Almanca, €)")

    def test_no_false_positive_on_ascii_punctuation(self):
        for t in ("-" * 80, "=" * 50 + "\n" + "*" * 50, "!@#$%^&*()_+{}|:<>?" * 4, "→ ← ↑ ↓ " * 20):
            self.assertFalse([s for s in find_embedded(t) if s["id"] == "symblock"], t[:20])


class MagicSymbolChainTest(unittest.TestCase):
    def build(self):
        letters = _beaufort(MSG.replace(" ", "").lower(), "LANTERNKEY").lower()
        text = decode_lossless(b"Hello there, here is your next clue.\r\n\r\n"
                               + letters.encode("ascii").decode("cp1141").encode("cp1252", errors="ctb-c1")
                               + b"\r\n\r\n12345678901234567890")
        return letters, text

    def test_letters_without_key_and_full_chain_with_key(self):
        letters, text = self.build()
        st = A.AutoAnalyzeOp().rich(text, {"depth": 2, "time_budget": None})
        cands = [s for _sc, s in st["ranked"]] + [s for _sc, s in st.get("other", [])]
        hit = [s for s in cands if s[-1][2] == letters]
        self.assertTrue(hit, "anahtarsız: işaret bloğu harflere çevrilir")
        self.assertEqual([x[0] for x in hit[0]], ["Blok çıkar (bilinen biçim)", "Kod sayfası dönüştür (EBCDIC…)"])
        st = A.AutoAnalyzeOp().rich(text, {"depth": 2, "time_budget": None,
                                           "_pinned_keys": [("LANTERNKEY", "k")]})
        steps = st["ranked"][0][1]
        self.assertEqual(steps[-1][2].lower(), MSG.replace(" ", "").lower())
        # her adım reçete olarak aynı sonucu verir
        prev = text
        for step in steps:
            spec = step[3]
            self.assertEqual(REG.get(spec["op"]).run(prev, dict(spec["values"])), step[2])
            prev = step[2]


class CodepageReviewRegressionTest(unittest.TestCase):
    """v1.36 inceleme bulguları."""

    def letters(self, n, seed, alphabet="abcdefghijklmnopqrstuvwxyz"):
        rnd = random.Random(seed)
        return "".join(rnd.choice(alphabet) for _ in range(n))

    def test_prefix_before_block_still_replays(self):
        L = self.letters(120, 5)
        for pre, post in (("No", ""), ("\x1f", ""), ("", "ab")):
            text = pre + _symbols(L) + post
            st = A.AutoAnalyzeOp().rich(text, {"depth": 1, "time_budget": None})
            cands = [s for _sc, s in st["ranked"]] + [s for _sc, s in st.get("other", [])]
            hit = [s for s in cands if s[-1][2] == L]
            self.assertTrue(hit, repr(pre + post))
            prev = st["input"]          # Magic'in analiz ettiği (baştaki/sondaki boşluğu atılmış) girdi
            for step in hit[0]:
                spec = step[3]
                self.assertEqual(REG.get(spec["op"]).run(prev, dict(spec["values"])), step[2])
                prev = step[2]

    def test_windows1252_round_trip_with_spaces_and_digits(self):
        op = REG.get("Kod sayfası dönüştür (EBCDIC…)")
        fwd = {"src": "EBCDIC 1141 (Almanca, €)", "dst": "Windows-1252 (Batı)"}
        back = {"src": "Windows-1252 (Batı)", "dst": "EBCDIC 1141 (Almanca, €)"}
        for t in ("hello world", "abc123", "Mixed Case 42 x"):
            try:
                mid = op.run(t, fwd)
            except ValueError:
                continue        # C1 karakteri Windows-1252'de yok: açık hata, sessiz bozulma değil
            self.assertEqual(op.run(mid, back), t)

    def test_pasted_latin1_glyphs_are_read_as_source_page(self):
        L = self.letters(60, 6)
        lat = L.encode("ascii").decode("cp1141").encode("cp1252", errors="ctb-c1").decode("cp1252", errors="ctb-c1")
        self.assertEqual(CP.ebcdic_letters(lat)[1], L)

    def test_nbsp_pair_does_not_split_block(self):
        L = self.letters(120, 7, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")
        L = L[:60] + "bA" + L[60:]
        sigs = [s for s in find_embedded("x " + _symbols(L) + " y") if s["id"] == "symblock"]
        self.assertEqual(len(sigs), 1)

    def test_non_latin_scripts_are_not_symbol_blocks(self):
        for t in ("天地玄黃宇宙洪荒日月盈昃辰宿列張寒來暑往秋收冬藏閏餘成歲律呂調陽雲騰致雨露結為霜金生麗水玉出崑岡劍號巨闕",
                  "ПриветкакделавсёхорошоспасибоПриветкакделавсёхорошоспасибо",
                  "😀😃😄😁😆😅😂🤣😊😇🙂🙃😉😌😍🥰😘😗😙😚😋😛😝😜🤪🤨🧐🤓😎🤩🥳😏😒😞😔😟😕🙁☹️😣😖😫"):
            self.assertFalse([s for s in find_embedded(t) if s["id"] == "symblock"], t[:10])

    def test_undecodable_source_byte_is_an_error(self):
        op = REG.get("Kod sayfası dönüştür (EBCDIC…)")
        with self.assertRaises(ValueError):
            op.run(decode_lossless(b"\xc1\xc2"), {"src": "ASCII", "dst": "UTF-8"})


class StraddlingBlankColumnsTest(unittest.TestCase):
    """v1.36.1: boş sütunlar bilinmez — 0–9 arasındaki bütün sıralı ikililer denenir (Magic + Brute)."""

    KEY = "QWERTYUIOP.ASDFGHJKL/ZXCVBNM"
    MSG = "MEETMEATTHEOLDLIGHTHOUSEBEFOREMIDNIGHTANDBRINGTHEMAPWITHYOU"

    def cipher(self, b1, b2):
        op = REG.get("Straddling checkerboard")
        return op.run(self.MSG, {"direction": "Encode", "key": self.KEY, "blank1": b1, "blank2": b2})

    def test_every_ordered_pair_is_tried(self):
        self.assertEqual(len(A._SCB_BLANK_PAIRS), 90)
        self.assertEqual(A._SCB_BLANK_PAIRS[:3], ((2, 6), (0, 9), (3, 7)))

    def test_magic_and_brute_find_uncommon_blanks(self):
        for b1, b2 in ((1, 4), (8, 5)):
            ct = self.cipher(b1, b2)
            st = A.AutoAnalyzeOp().rich(ct, {"depth": 1, "time_budget": None,
                                             "_pinned_keys": [(self.KEY, "k")]})
            top = st["ranked"][0][1][-1]
            self.assertEqual(top[2], self.MSG, (b1, b2))
            self.assertIn(f"boş={b1}{b2}", top[1])
            res = A.unified_brute(ct, [self.KEY], depth=1)
            self.assertIn(self.MSG, [s[-1][2] for _sc, s in res["ranked"]][:3], (b1, b2))


if __name__ == "__main__":
    unittest.main()
