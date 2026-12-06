"""Kriptanaliz yardımcıları: frekans, IC, entropi, Caesar brute-force, skor."""
from __future__ import annotations

import base64
import binascii
import codecs
import math
import re
import urllib.parse
from collections import Counter

from ..operation import Operation, Param
from ..util import only_alpha
from .encoding import _b58decode, Base45Op, MorseOp, A1Z26Op
from .transform import LetterBigIntOp, ABBinaryOp

# İngilizce harf frekansları (chi-square için)
_ENG = {
    'a': 8.17, 'b': 1.49, 'c': 2.78, 'd': 4.25, 'e': 12.70, 'f': 2.23,
    'g': 2.02, 'h': 6.09, 'i': 6.97, 'j': 0.15, 'k': 0.77, 'l': 4.03,
    'm': 2.41, 'n': 6.75, 'o': 7.51, 'p': 1.93, 'q': 0.10, 'r': 5.99,
    's': 6.33, 't': 9.06, 'u': 2.76, 'v': 0.98, 'w': 2.36, 'x': 0.15,
    'y': 1.97, 'z': 0.07,
}


class FrequencyOp(Operation):
    name = "Frekans analizi"
    category = "Analiz"

    def params(self):
        return [Param("mode", "Birim", "choice", default="Harf", choices=["Harf", "Bayt/karakter"])]

    def run(self, data, p):
        if p["mode"] == "Harf":
            text = only_alpha(data).upper()
        else:
            text = data
        if not text:
            return "(girdi boş)"
        c = Counter(text)
        total = len(text)
        lines = [f"{repr(ch)}: {n:5d}  (%{100*n/total:.2f})" for ch, n in c.most_common()]
        return "\n".join(lines)


class ICOp(Operation):
    name = "Index of Coincidence"
    category = "Analiz"
    description = "~0.067 İngilizce, ~0.038 rastgele. Vigenère anahtar uzunluğu için ipucu."

    def run(self, data, p):
        text = only_alpha(data).upper()
        n = len(text)
        if n < 2:
            return "(en az 2 harf gerekli)"
        c = Counter(text)
        ic = sum(v * (v - 1) for v in c.values()) / (n * (n - 1))
        return f"IC = {ic:.5f}\n(İngilizce ≈ 0.0667, rastgele ≈ 0.0385)"


class EntropyOp(Operation):
    name = "Shannon entropisi"
    category = "Analiz"

    def run(self, data, p):
        if not data:
            return "(girdi boş)"
        c = Counter(data)
        n = len(data)
        h = -sum((v / n) * math.log2(v / n) for v in c.values())
        return f"Entropi = {h:.4f} bit/karakter\nMaksimum = {math.log2(len(c)):.4f} bit (sembol çeşidi: {len(c)})"


class CaesarBruteOp(Operation):
    name = "Caesar brute-force (26)"
    category = "Analiz"

    def run(self, data, p):
        out = []
        for s in range(26):
            dec = "".join(
                chr((ord(ch) - (65 if ch.isupper() else 97) - s) % 26 + (65 if ch.isupper() else 97))
                if ch.isalpha() else ch for ch in data)
            out.append(f"{s:2d}: {dec}")
        return "\n".join(out)


class ChiSquareOp(Operation):
    name = "İngilizce skoru (χ²)"
    category = "Analiz"
    description = "Düşük χ² = İngilizceye yakın. Caesar/substitution için metrik."

    def run(self, data, p):
        text = only_alpha(data).lower()
        n = len(text)
        if not n:
            return "(harf yok)"
        c = Counter(text)
        chi = 0.0
        for ch, exp in _ENG.items():
            expected = exp / 100 * n
            observed = c.get(ch, 0)
            if expected > 0:
                chi += (observed - expected) ** 2 / expected
        return f"χ² = {chi:.2f}  (ne kadar düşükse o kadar İngilizce-benzeri)"


# --------------------------------------------------------------------------- #
# Otomatik analiz ("Magic")
# --------------------------------------------------------------------------- #
def _printable_ratio(text: str) -> float:
    if not text:
        return 0.0
    good = sum(1 for c in text if 32 <= ord(c) < 127 or c in "\r\n\t")
    return good / len(text)


_COMMON_BIGRAMS = {
    "th", "he", "in", "er", "an", "re", "on", "at", "en", "nd", "ti", "es",
    "or", "te", "of", "ed", "is", "it", "al", "ar", "st", "to", "nt", "ng",
    "se", "ha", "as", "ou", "io", "le", "ve", "co", "me", "de", "hi", "ri",
    "ro", "ic", "ne", "ea", "ra", "ce", "li", "ch", "ll", "be", "ma", "si",
    "om", "ur",
}
_COMMON_WORDS = ("the", "and", "ing", "ion", "that", "for", "you", "with",
                 "are", "his", "this", "but", "not", "have", "from", "word",
                 "was", "one", "all", "were", "when", "there", "which", "their")
_COMMON_TRIGRAMS = {
    "the", "and", "ing", "her", "ere", "ent", "tha", "nth", "was", "eth",
    "for", "dth", "hat", "she", "ion", "int", "his", "sth", "ers", "ver",
    "all", "est", "ter", "ati", "hes", "ate", "ard", "not", "wit", "tho",
    "oth", "res", "ear", "con", "are", "our", "com", "tio", "per", "ght",
    "out", "hin", "igh", "ive", "ght", "ngt", "men", "ess", "ome", "ead",
}
_ENG_NORM = math.sqrt(sum((v / 100) ** 2 for v in _ENG.values()))


def _english_score(text: str) -> float:
    """0..1 arası İngilizce-benzerlik: frekans korelasyonu + bigram + kelime."""
    low = text.lower()
    n = len(low)
    if n == 0:
        return 0.0
    letters = [c for c in low if c.isalpha()]
    if len(letters) < 3:
        return 0.0
    L = len(letters)
    freq = Counter(letters)

    # 1) harf frekansı ile kosinüs benzerliği (İngilizce ≈ 1.0, rastgele ≈ 0.7)
    dot = sum((freq.get(c, 0) / L) * (_ENG[c] / 100) for c in _ENG)
    obs_norm = math.sqrt(sum((freq.get(c, 0) / L) ** 2 for c in _ENG))
    cos = dot / (obs_norm * _ENG_NORM) if obs_norm else 0.0

    # 2) yaygın trigram oranı (en güçlü ayırt edici; harf-çorbasını eler)
    # payda alt sınırı: kısa metinde tek şanslı trigram skoru patlatmasın
    tg = sum(1 for i in range(len(low) - 2) if low[i:i + 3] in _COMMON_TRIGRAMS)
    tg_score = min(1.0, tg / max(4.0, 0.06 * len(low)))

    # 3) yaygın bigram oranı (İngilizce ≈ 0.22+)
    bg = sum(1 for i in range(len(low) - 1) if low[i:i + 2] in _COMMON_BIGRAMS)
    bg_score = min(1.0, bg / max(4.0, 0.22 * len(low)))

    # 4) yaygın kelime eşleşmeleri
    w = sum(low.count(x) for x in _COMMON_WORDS)
    w_score = min(1.0, w * 0.12)

    # 5) harf yoğunluğu (rakam/sembol gürültüsünü cezalandırır)
    lf = L / n

    return max(0.0, min(1.0, 0.40 * tg_score + 0.20 * bg_score + 0.18 * cos
                        + 0.12 * w_score + 0.10 * lf))


def _try_text(fn):
    """Metin döndüren bir çözücüyü güvenle dener; hata/None → None."""
    try:
        t = fn()
        return t if t else None
    except Exception:
        return None


def _bin_decode(s):
    bits = re.sub(r"[^01]", "", s)
    if len(bits) < 8:
        raise ValueError
    end = len(bits) - len(bits) % 8
    return bytes(int(bits[i:i + 8], 2) for i in range(0, end, 8)).decode("utf-8", "replace")


def _oct_decode(s):
    toks = re.split(r"[\s,]+", s.strip())
    if not all(re.fullmatch(r"[0-7]{1,3}", t) for t in toks if t):
        raise ValueError
    return bytes(int(t, 8) for t in toks if t).decode("utf-8", "replace")


def _dec_decode(s):
    toks = re.split(r"[\s,]+", s.strip())
    vals = [int(t) for t in toks if t]
    if not vals or any(not 0 <= v < 256 for v in vals):
        raise ValueError
    return bytes(vals).decode("utf-8", "replace")


def _pad64(x):
    return x + "=" * ((4 - len(x) % 4) % 4)


def _best_caesar(text):
    best = (None, -1, 0)
    for s in range(1, 26):
        dec = "".join(
            chr((ord(ch) - (65 if ch.isupper() else 97) - s) % 26 + (65 if ch.isupper() else 97))
            if ch.isalpha() else ch for ch in text)
        sc = _english_score(dec)
        if sc > best[1]:
            best = (dec, sc, s)
    return best


# --------------------------------------------------------------------------- #
# Yeniden kullanılabilir çözücü seti (zincirleme için). Her biri metin alır,
# metin döndürür; uygun olmayan girdide istisna fırlatır (→ atlanır).
# --------------------------------------------------------------------------- #
def _dec_b64(t):
    c = re.sub(r"\s", "", t)
    if not c or not re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", c):
        raise ValueError
    return base64.b64decode(_pad64(c)).decode("utf-8", "replace")


def _dec_b64url(t):
    c = re.sub(r"\s", "", t)
    if not c or not re.fullmatch(r"[A-Za-z0-9_\-]+={0,2}", c) or ("-" not in c and "_" not in c):
        raise ValueError
    return base64.urlsafe_b64decode(_pad64(c)).decode("utf-8", "replace")


def _dec_b32(t):
    c = re.sub(r"\s", "", t).upper()
    if not c or not re.fullmatch(r"[A-Z2-7]+={0,6}", c):
        raise ValueError
    return base64.b32decode(c).decode("utf-8", "replace")


def _dec_hex(t):
    c = re.sub(r"[^0-9a-fA-F]", "", t)
    if len(c) < 2 or len(c) % 2:
        raise ValueError
    return binascii.unhexlify(c).decode("utf-8", "replace")


def _dec_b58(t):
    c = re.sub(r"\s", "", t)
    if not c or not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]+", c):
        raise ValueError
    return _b58decode(c).decode("utf-8", "replace")


def _dec_a85(t):
    return base64.a85decode(re.sub(r"\s", "", t)).decode("utf-8", "replace")


def _dec_b85(t):
    return base64.b85decode(re.sub(r"\s", "", t)).decode("utf-8", "replace")


def _dec_b45(t):
    return Base45Op().run(t, {"direction": "Decode"})


def _dec_morse(t):
    if not (set(t) <= set(".-/ \n\r\t") and any(c in t for c in ".-")):
        raise ValueError
    r = MorseOp().run(t, {"direction": "Decode"})
    if not r.strip():
        raise ValueError
    return r


def _dec_a1z26(t):
    if not re.fullmatch(r"[\d\s,.\-]+", (t.strip() or " ")):
        raise ValueError
    r = A1Z26Op().run(t, {"direction": "Decode", "delim": " "})
    if not r:
        raise ValueError
    return r


def _dec_letter_bigint(t):
    low = t.lower()
    if not low or not set(low) <= set("abcdefghio"):
        raise ValueError
    return LetterBigIntOp().run(t, {"alphabet": "oabcdefghi", "endian": "big", "byte_fmt": "UTF-8"})


def _dec_ab_binary(t):
    low = "".join(c for c in t.lower() if not c.isspace())
    if not low or set(low) != set("ab") or len(low) < 8:
        raise ValueError
    return ABBinaryOp().run(t, {"direction": "Decode (a/b→metin)", "zero": "a",
                                "one": "b", "bits": 8, "ignore_case": True})


def _dec_rot13(t):
    return codecs.decode(t, "rot_13")


def _dec_atbash(t):
    return "".join(chr(155 - ord(c)) if c.isupper() else chr(219 - ord(c)) if c.islower() else c
                   for c in t)


def _dec_caesar(t):
    dec, _sc, _sh = _best_caesar(t)
    if dec is None:
        raise ValueError
    return dec


# (ad, fonksiyon) — zincirlemenin her katmanında bu liste kullanılır
DECODERS = [
    ("Base64", _dec_b64), ("Base64 (URL-safe)", _dec_b64url), ("Base32", _dec_b32),
    ("Base16 / Hex", _dec_hex), ("Base58", _dec_b58), ("ASCII85", _dec_a85),
    ("Base85 (b85)", _dec_b85), ("Base45", _dec_b45), ("İkili (binary)", _bin_decode),
    ("Sekizli (octal)", _oct_decode), ("Ondalık", _dec_decode), ("Mors kodu", _dec_morse),
    ("A1Z26", _dec_a1z26), ("Harf→rakam→bignum", _dec_letter_bigint),
    ("a/b ikili → metin", _dec_ab_binary),
    ("ROT13", _dec_rot13), ("Atbash", _dec_atbash), ("Caesar", _dec_caesar),
]

# Zincir çözücülerinin (varsa) sabit parametreleri — tooltip'te gösterilir
_DECODER_PARAMS = {
    "Harf→rakam→bignum": "alfabe=oabcdefghi, big-endian",
    "a/b ikili → metin": "a=0, b=1, 8 bit/grup",
    "Caesar": "en iyi kaydırma (otomatik)",
}


def _dparams(name):
    return _DECODER_PARAMS.get(name, "—")


def _short(t, n=None):
    # Kısaltma YOK — yalnız satır sonlarını görünür kıl (çıktı asla budanmaz)
    return t.replace("\n", "⏎")


class AutoAnalyzeOp(Operation):
    name = "★ Otomatik analiz (Magic)"
    category = "Analiz"
    description = ("Girdiyi inceler ve tüm çözücüleri 1–5 adımlı zincirler hâlinde "
                   "dener; her aday adım adım (ara sonuçlarıyla) gösterilir, bir "
                   "sonucun üstüne gelince hangi algoritma+parametreyle elde edildiği çıkar.")

    def params(self):
        return [Param("depth", "Zincir derinliği (1–5)", "int", default=2,
                      minimum=1, maximum=5,
                      help="Her katmanda tüm çözücüler yeniden denenir; aynı algoritma "
                           "arka arkaya tekrar kullanılabilir (ör. base64→base64→base64)."),
                Param("intensive", "Caesar/ROT/Atbash da dene", "bool", default=True),
                Param("brute", "Tam brute-force (tüm algoritma + parametreler)", "bool", default=True,
                      help="Affine/Rail/Scytale tüm parametrelerle; anahtar verilmişse Bifid "
                           "(tüm periyotlar), Playfair, Columnar, ADFGVX, Four-square, "
                           "Substitution, XOR, AES de denenir."),
                Param("key", "Denenecek anahtar (opsiyonel)", "text", default="",
                      placeholder="genel anahtar / parola",
                      help="Girilirse anahtarlı tüm şifreler (Bifid, Playfair, Vigenère, XOR, "
                           "AES…) bu anahtarla denenir; sonuçlar 'ANAHTARLI ALGORİTMALAR' "
                           "bölümünde ham olarak da listelenir."),
                Param("top", "Kaç aday gösterilsin", "int", default=12, minimum=1, maximum=80)]

    def run(self, data, p):
        return self._format(self._analyze(data, p))

    def rich(self, data, p):
        """GUI için yapısal sonuç: her aday adım-adım (algoritma, parametre, sonuç)."""
        return self._analyze(data, p)

    def _analyze(self, data, p):
        s = data.strip()
        if not s:
            return {"empty": True, "profile": [], "note": "", "ranked": [], "brute": [], "top": 12}

        profile = [f"Uzunluk: {len(data)} karakter ({len(s)} boşluksuz-kenar)"]
        charset = set(s)
        klass = []
        if charset <= set("0123456789abcdefABCDEF \n\r\t:,-"):
            klass.append("Hex olabilir")
        if charset <= set("01 \n\r\t"):
            klass.append("İkili (binary) olabilir")
        if charset <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=\n\r "):
            klass.append("Base64 olabilir")
        if charset <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567=\n\r "):
            klass.append("Base32 olabilir")
        if charset <= set("123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"):
            klass.append("Base58 olabilir")
        if charset <= set(".-/ \n\r\t"):
            klass.append("Mors kodu olabilir")
        if re.fullmatch(r"[\d\s,]+", s):
            klass.append("Ondalık sayı dizisi olabilir")
        profile.append("Karakter kümesi ipuçları: " + (", ".join(klass) if klass else "belirgin değil"))

        c = Counter(data)
        h = -sum((v / len(data)) * math.log2(v / len(data)) for v in c.values())
        profile.append(f"Shannon entropisi: {h:.3f} bit/karakter (yüksek≈şifreli/sıkıştırılmış)")
        alpha = only_alpha(data).upper()
        if len(alpha) >= 2:
            cc = Counter(alpha)
            ic = sum(v * (v - 1) for v in cc.values()) / (len(alpha) * (len(alpha) - 1))
            hint = "monoalfabetik/düz metin" if ic > 0.06 else "polialfabetik/rastgele"
            profile.append(f"Index of Coincidence: {ic:.4f} → {hint}")

        low = s.lower()
        sclean = re.sub(r"\s", "", s)
        best = {}   # metin -> (steps, skor) ; steps = [(algo, parametre, sonuç), ...]
        SHIFTS = {"ROT13", "Atbash", "Caesar"}
        base_en = _english_score(s)

        def score_of(t):
            return _printable_ratio(t) * 0.5 + _english_score(t) * 0.5

        def record(steps, text, min_pr=0.6, min_en=0.0, is_shift=False):
            if not text or text == s:
                return
            en = _english_score(text)
            if is_shift and en < max(0.5, base_en + 0.05):
                return
            if _printable_ratio(text) < min_pr or en < min_en:
                return
            sc = score_of(text)
            prev = best.get(text)
            if prev is None or sc > prev[1]:
                best[text] = (steps, sc)

        decoders = DECODERS if p["intensive"] else [d for d in DECODERS if d[0] not in SHIFTS]

        # Çok katmanlı zincir araması (derinlik 1–5); aynı algoritma tekrar edebilir.
        depth = max(1, min(5, int(p["depth"])))
        seen = {s}
        frontier = []  # (steps, text)
        for name, fn in decoders:
            t = _try_text(lambda fn=fn: fn(s))
            if t is None or t in seen or _printable_ratio(t) < 0.6:
                continue
            seen.add(t)
            steps = [(name, _dparams(name), t)]
            frontier.append((steps, t))
            record(steps, t, is_shift=(name in SHIFTS))
        if "%" in s:
            t = _try_text(lambda: urllib.parse.unquote_to_bytes(s).decode("utf-8", "replace"))
            if t and t not in seen:
                seen.add(t)
                record([("URL decode", "—", t)], t)

        for _level in range(2, depth + 1):
            if not frontier:
                break
            expand = sorted(frontier, key=lambda x: _printable_ratio(x[1]), reverse=True)[:10]
            nxt = []
            for steps, text in expand:
                if len(text) < 2:
                    continue
                for name2, fn in decoders:
                    t2 = _try_text(lambda fn=fn, text=text: fn(text))
                    if t2 is None or t2 in seen or _printable_ratio(t2) < 0.6:
                        continue
                    seen.add(t2)
                    nsteps = steps + [(name2, _dparams(name2), t2)]
                    record(nsteps, t2, is_shift=(name2 in SHIFTS))
                    nxt.append((nsteps, t2))
            frontier = nxt

        # ---- tam brute-force: parametrik + anahtarlı ----
        key = (p.get("key") or "").strip()
        keyshort = key if len(key) <= 16 else key[:16] + "…"
        raw = []  # (algo, parametre, metin)
        if p["brute"]:
            import math as _math
            from .classical import (AffineOp, RailFenceOp, ScytaleOp, VigenereOp,
                                     BeaufortOp, AutokeyOp, GronsfeldOp, BifidOp,
                                     PlayfairOp, FourSquareOp, ColumnarOp, ADFGVXOp,
                                     SubstitutionOp)
            from .bitwise import XOROp
            nlen = len(sclean) or 2

            def best_param(make, values):
                bp = None
                for v in values:
                    t = _try_text(lambda v=v: make(v))
                    if not t:
                        continue
                    e = _english_score(t)
                    if bp is None or e > bp[0]:
                        bp = (e, v, t)
                return bp

            aff = best_param(
                lambda ab: AffineOp().run(data, {"direction": "Decode", "a": ab[0], "b": ab[1]}),
                [(a, b) for a in range(1, 26) if _math.gcd(a, 26) == 1 for b in range(26)])
            if aff:
                raw.append(("Affine", f"a={aff[1][0]}, b={aff[1][1]} (en İngilizce)", aff[2]))
            rf = best_param(lambda n: RailFenceOp().run(data, {"direction": "Decode", "rails": n, "offset": 0}),
                            range(2, min(26, nlen)))
            if rf:
                raw.append(("Rail Fence", f"ray={rf[1]} (en İngilizce)", rf[2]))
            scy = best_param(lambda n: ScytaleOp().run(data, {"direction": "Decode", "cols": n}),
                             range(2, min(26, nlen)))
            if scy:
                raw.append(("Scytale", f"sütun={scy[1]} (en İngilizce)", scy[2]))

            if key:
                def keyed(algo, params, fn, min_en=0.80, min_pr=0.6):
                    t = _try_text(fn)
                    if t:
                        record([(algo, params, t)], t, min_pr=min_pr, min_en=min_en)
                        raw.append((algo, params, t))

                kp = f"anahtar={keyshort}"
                keyed("Vigenère", kp, lambda: VigenereOp().run(data, {"direction": "Decode", "key": key}))
                keyed("Beaufort", kp, lambda: BeaufortOp().run(data, {"direction": "Decode", "key": key}))
                keyed("Autokey", kp, lambda: AutokeyOp().run(data, {"direction": "Decode", "key": key}))
                keyed("Playfair", kp, lambda: PlayfairOp().run(data, {"direction": "Decode", "key": key, "filler": "X"}))
                keyed("Sütun transpozisyonu", kp, lambda: ColumnarOp().run(data, {"direction": "Decode", "key": key, "pad": ""}))
                keyed("Four-square", f"anahtar×2={keyshort}", lambda: FourSquareOp().run(data, {"direction": "Decode", "key1": key, "key2": key}))
                keyed("ADFGVX", kp, lambda: ADFGVXOp().run(data, {"direction": "Decode",
                      "square": "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", "key": key}))
                if key.isdigit():
                    keyed("Gronsfeld", kp, lambda: GronsfeldOp().run(data, {"direction": "Decode", "key": key}))
                if len(set(only_alpha(key).upper())) == 26:
                    keyed("Basit yerine koyma", kp, lambda: SubstitutionOp().run(data, {"direction": "Decode", "key": key}))

                # Bifid: tüm periyotlar
                bif_best = None
                for per in [0] + list(range(2, 21)):
                    t = _try_text(lambda per=per: BifidOp().run(data, {"direction": "Decode", "key": key, "period": per}))
                    if not t:
                        continue
                    pr = f"anahtar={keyshort}, periyot={per}"
                    record([("Bifid", pr, t)], t, min_en=0.80)
                    e = _english_score(t)
                    if bif_best is None or e > bif_best[0]:
                        bif_best = (e, per, t)
                    if per == 0:
                        raw.append(("Bifid", pr, t))
                if bif_best and bif_best[1] != 0:
                    raw.append(("Bifid", f"anahtar={keyshort}, periyot={bif_best[1]} (en İngilizce)", bif_best[2]))

                keyed("XOR", f"anahtar={keyshort}, UTF-8 girdi",
                      lambda: XOROp().run(data, {"key": key, "key_fmt": "UTF-8", "in_fmt": "UTF-8", "out_fmt": "UTF-8"}),
                      min_en=0.0, min_pr=0.9)
                if set(sclean) <= set("0123456789abcdefABCDEF") and len(sclean) % 2 == 0:
                    keyed("XOR", f"anahtar={keyshort}, Hex girdi",
                          lambda: XOROp().run(data, {"key": key, "key_fmt": "UTF-8", "in_fmt": "Hex", "out_fmt": "UTF-8"}),
                          min_en=0.0, min_pr=0.9)
                try:
                    from .modern import AESOp, _HAVE
                    if _HAVE and len(key.encode("utf-8")) in (16, 24, 32):
                        for fmt in ("Base64", "Hex"):
                            keyed("AES-ECB", f"anahtar={keyshort}, {fmt} girdi",
                                  lambda f=fmt: AESOp().run(data, {"direction": "Decrypt", "key": key,
                                      "key_fmt": "UTF-8", "mode": "ECB", "iv": "", "iv_fmt": "Hex",
                                      "padding": True, "in_fmt": f, "out_fmt": "UTF-8"}),
                                  min_en=0.0, min_pr=0.9)
                except Exception:
                    pass

        ranked = sorted([(sc, steps) for _txt, (steps, sc) in best.items()],
                        key=lambda x: x[0], reverse=True)
        note = (f"Girdi zaten anlamlı metin görünüyor (okunabilirlik %{base_en*100:.0f})."
                if base_en >= 0.5 else "")
        seen2, brute = set(), []
        for algo, params, txt in raw:
            if txt in seen2:
                continue
            seen2.add(txt)
            brute.append((algo, params, txt))

        return {"empty": False, "profile": profile, "note": note,
                "ranked": ranked, "brute": brute, "top": int(p["top"])}

    @staticmethod
    def _format(st):
        if st.get("empty"):
            return "(girdi boş)"
        out = ["=== GİRDİ PROFİLİ ==="] + st["profile"]
        if st["note"]:
            out += ["", "Not: " + st["note"]]
        out += ["", "=== OLASI ÇÖZÜMLER (skora göre) ==="]
        if not st["ranked"]:
            out.append("(anlamlı bir kod çözme bulunamadı — brute-force bölümüne bakın)")
        else:
            for score, steps in st["ranked"][:st["top"]]:
                final = steps[-1][2]
                out.append(f"[{score*100:5.1f}%] {_short(final)}")
                for i, (algo, params, res) in enumerate(steps, 1):
                    pstr = f" [{params}]" if params and params != "—" else ""
                    out.append(f"      {i}. {algo}{pstr} → {_short(res, 90)}")
        if st["brute"]:
            out += ["", "=== BRUTE-FORCE DENEMELERİ (anahtarlı + parametrik, ham) ==="]
            for algo, params, txt in st["brute"]:
                pstr = f" [{params}]" if params and params != "—" else ""
                out.append(f"• {algo}{pstr} → {_short(txt)}")
        return "\n".join(out)


OPERATIONS = [
    AutoAnalyzeOp(), FrequencyOp(), ICOp(), EntropyOp(), CaesarBruteOp(), ChiSquareOp(),
]
