"""Kriptanaliz yardımcıları: frekans, IC, entropi, Caesar brute-force, skor."""
from __future__ import annotations

import base64
import binascii
import codecs
import hashlib
import hmac as _hmac
import math
import re
import time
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


def _alpha_ok(t):
    """Kaydırmalı şifreler yalnız ağırlıkla harf olan metinlerde anlamlıdır."""
    nonspace = sum(1 for c in t if not c.isspace())
    letters = sum(1 for c in t if c.isalpha())
    return nonspace >= 3 and letters / nonspace >= 0.6


def _dec_rot13(t):
    if not _alpha_ok(t):
        raise ValueError
    return codecs.decode(t, "rot_13")


def _dec_atbash(t):
    if not _alpha_ok(t):
        raise ValueError
    return "".join(chr(155 - ord(c)) if c.isupper() else chr(219 - ord(c)) if c.islower() else c
                   for c in t)


def _dec_caesar(t):
    if not _alpha_ok(t):
        raise ValueError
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
    description = ("Girdiyi tüm çözücülerden geçirir ve her dalı (ara sonuç iyi "
                   "görünmese bile) sonraki adımda genişletir — tüm permütasyonlar, "
                   "derinlik 1–20. Bir adaya tıklayınca tüm akış açılır.")

    def params(self):
        return [Param("depth", "Zincir derinliği (1–20)", "int", default=3,
                      minimum=1, maximum=20,
                      help="Her katmanda TÜM çözücüler denenir ve her dal (iyi/kötü ayırt "
                           "etmeksizin) bir sonraki katmanda genişletilir. İyi sonuç 20. "
                           "adımda çıkabilir. Yüksek derinlik yavaş olabilir (zaman bütçeli).")]

    def run(self, data, p):
        return self._format(self._analyze(data, p))

    def rich(self, data, p):
        """GUI için yapısal sonuç: her aday adım-adım (algoritma, parametre, sonuç)."""
        return self._analyze(data, p)

    def _analyze(self, data, p):
        s = data.strip()
        if not s:
            return {"empty": True, "profile": [], "note": "", "ranked": [], "brute": [],
                "top": None, "input": "", "sweep": []}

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

        # Canlı ilerleme geri-çağrısı (ayrı pencere için). Yoksa boş işlem.
        cb = p.get("progress")

        def emit(msg):
            if cb:
                cb(msg)

        def _pv(t):
            t = t.replace("\n", "⏎")
            return t if len(t) <= 70 else t[:70] + "…"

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
                if prev is None:
                    chain = " → ".join(st[0] for st in steps)
                    emit(f"   ✓ elde edildi  [{chain}]  →  {_pv(text)}")

        intensive = p.get("intensive", True)
        do_brute = p.get("brute", False)
        depth = max(1, min(20, int(p["depth"])))
        max_nodes = int(p.get("max_nodes", 20000))
        time_budget = float(p.get("time_budget", 3.0))
        decoders = DECODERS if intensive else [d for d in DECODERS if d[0] not in SHIFTS]
        decoders_deep = [d for d in decoders if d[0] not in SHIFTS]

        # İlk tur: TÜM çözücüleri girdiye bir kez uygula (sonucu ne olursa olsun) —
        # brute-force'un gerçekten tüm algoritmaları denediği görünür olsun.
        emit("İlk tur — tüm çözücüler girdiye uygulanıyor:")
        sweep = []
        for name, fn in DECODERS:
            t = _try_text(lambda fn=fn: fn(s))
            sweep.append((name, t))
            emit(f"   · {name}: " + (_pv(t) if t is not None else "(uygulanamadı)"))

        # Permütasyon araması: her katmanda çözücüler, her dal (iyi/kötü ayırt
        # etmeksizin) genişletilir. Kaydırmalı şifreler (ROT13/Atbash/Caesar) yalnız
        # 1. katmanda denenir; derin katmanlarda yapısal çözücülere yer açılır.
        # Yalnız geçersiz/önceden görülen metinler elenir; düğüm/zaman bütçesiyle sınırlı.
        t0 = time.monotonic()
        nodes = 0
        truncated = False
        seen = {s}
        frontier = [([], s)]  # (steps, text)
        emit(f"Zincir araması başlıyor (derinlik {depth})…")
        for _level in range(depth):
            use = decoders if _level == 0 else decoders_deep
            emit(f"{_level + 1}. katman taranıyor… ({len(frontier)} dal)")
            nxt = []
            for steps, text in frontier:
                if not text:
                    continue
                for name, fn in use:
                    if nodes >= max_nodes or (time.monotonic() - t0) > time_budget:
                        truncated = True
                        break
                    nodes += 1
                    t2 = _try_text(lambda fn=fn, text=text: fn(text))
                    if t2 is None or t2 in seen:
                        continue
                    seen.add(t2)
                    nsteps = steps + [(name, _dparams(name), t2)]
                    record(nsteps, t2, is_shift=(name in SHIFTS))
                    nxt.append((nsteps, t2))
                if truncated:
                    break
            frontier = nxt
            if not frontier or truncated:
                break
        if "%" in s:
            t = _try_text(lambda: urllib.parse.unquote_to_bytes(s).decode("utf-8", "replace"))
            if t and t not in seen:
                record([("URL decode", "—", t)], t)
        if truncated:
            profile.append(f"⚠ Arama bütçesi doldu ({nodes} düğüm); derinlik tam taranamadı — "
                           f"süreyi/derinliği artırabilirsiniz.")

        # ---- tam brute-force: parametrik + anahtarlı (yalnız ayrı pencereden) ----
        key = (p.get("key") or "").strip()
        keyshort = key if len(key) <= 16 else key[:16] + "…"
        raw = []  # (algo, parametre, metin)
        if do_brute:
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

            emit("Parametrik şifreler (Affine/Rail Fence/Scytale) tüm parametrelerle deneniyor…")
            aff = best_param(
                lambda ab: AffineOp().run(data, {"direction": "Decode", "a": ab[0], "b": ab[1]}),
                [(a, b) for a in range(1, 26) if _math.gcd(a, 26) == 1 for b in range(26)])
            if aff:
                raw.append(("Affine", f"a={aff[1][0]}, b={aff[1][1]} (en İngilizce)", aff[2]))
                emit(f"   · Affine [a={aff[1][0]}, b={aff[1][1]}]  →  {_pv(aff[2])}")
            rf = best_param(lambda n: RailFenceOp().run(data, {"direction": "Decode", "rails": n, "offset": 0}),
                            range(2, min(26, nlen)))
            if rf:
                raw.append(("Rail Fence", f"ray={rf[1]} (en İngilizce)", rf[2]))
                emit(f"   · Rail Fence [ray={rf[1]}]  →  {_pv(rf[2])}")
            scy = best_param(lambda n: ScytaleOp().run(data, {"direction": "Decode", "cols": n}),
                             range(2, min(26, nlen)))
            if scy:
                raw.append(("Scytale", f"sütun={scy[1]} (en İngilizce)", scy[2]))
                emit(f"   · Scytale [sütun={scy[1]}]  →  {_pv(scy[2])}")

            if key:
                emit(f"Anahtarlı şifreler deneniyor (anahtar: {keyshort})…")

                def keyed(algo, params, fn, min_en=0.80, min_pr=0.6):
                    t = _try_text(fn)
                    if t:
                        record([(algo, params, t)], t, min_pr=min_pr, min_en=min_en)
                        raw.append((algo, params, t))
                        emit(f"   · {algo} [{params}]  →  {_pv(t)}")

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
                    emit(f"   · Bifid [periyot={per}]  →  {_pv(t)}")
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

        top = p.get("top")
        return {"empty": False, "profile": profile, "note": note,
                "ranked": ranked, "brute": brute, "input": s, "sweep": sweep,
                "top": None if top is None else int(top)}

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
            items = st["ranked"] if st["top"] is None else st["ranked"][:st["top"]]
            for score, steps in items:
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
        if st.get("sweep"):
            ok_n = sum(1 for _n, r in st["sweep"] if r is not None)
            out += ["", f"=== İLK TUR — tüm çözücüler girdiye ({ok_n}/{len(st['sweep'])}) ==="]
            for name, res in st["sweep"]:
                out.append(f"• {name}: {_short(res) if res is not None else '(uygulanamadı)'}")
        return "\n".join(out)


def _pv70(t):
    if t is None:
        return "(uygulanamadı)"
    t = t.replace("\n", "⏎")
    return t if len(t) <= 70 else t[:70] + "…"


def _bytes_from(text, fmt):
    if fmt == "Base64":
        t = re.sub(r"\s", "", text)
        return base64.b64decode(t + "=" * ((4 - len(t) % 4) % 4))
    if fmt == "Hex":
        return binascii.unhexlify(re.sub(r"[^0-9a-fA-F]", "", text))
    return text.encode("utf-8")


def _keybytes(kval, kfmt):
    if kfmt == "Hex":
        return binascii.unhexlify(kval)
    return kval.encode("utf-8")


def _aes_cbc_iv_prefixed(kval, kfmt, raw):
    """IV = şifreli metnin ilk 16 baytı olan AES-CBC çözme."""
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import unpad
    kb = _keybytes(kval, kfmt)
    iv, ct = raw[:16], raw[16:]
    if not ct or len(ct) % 16:
        raise ValueError
    pt = AES.new(kb, AES.MODE_CBC, iv).decrypt(ct)
    try:
        pt = unpad(pt, 16)
    except Exception:
        pass
    return pt.decode("utf-8", "replace")


#: Tam Brute-Force'ta açılıp kapatılabilen algoritma aileleri (GUI onay kutuları)
BRUTE_FAMILIES = [
    ("encoding", "Kodlama çözücüleri (Base64/Hex/…)"),
    ("shifts", "Kaydırmalı (ROT13/Atbash/Caesar)"),
    ("spiral", "Spiral kodlama"),
    ("classical", "Anahtarlı klasik (Vigenère/Beaufort/Bifid/Playfair/…)"),
    ("straddling", "Straddling checkerboard"),
    ("xor", "XOR (ham + hash-türetilmiş)"),
    ("aes", "AES (ham/hash anahtar, ECB/CBC)"),
    ("openssl", "OpenSSL AES (parola=sha256hex, EVP_BytesToKey)"),
]


def unified_brute(s, base_keys, depth=4, time_budget=None, max_nodes=3_000_000,
                  emit=None, should_stop=None, enabled=None):
    """Gerçek genişlik-önce brute-force.

    Her turda girdinin TÜM algoritmalardan (kodlama çözücüleri + her anahtarla
    anahtarlı şifreler) geçirilir; çıkan her sonuç bir sonraki turun girdisi olur.
    Ayrıca bir turda elde edilen her (kısa, okunur) çıktı, sonraki turlarda bir
    ANAHTAR adayı olarak havuza eklenir. `depth` safha, bütçeyle sınırlı.
    """
    import time as _time
    from .classical import (VigenereOp, BeaufortOp, AutokeyOp, GronsfeldOp, BifidOp,
                             PlayfairOp, FourSquareOp, ColumnarOp, ADFGVXOp, SubstitutionOp)
    from .bitwise import XOROp
    try:
        from .modern import AESOp, OpenSSLAESOp, _HAVE
        osl = OpenSSLAESOp() if _HAVE else None
    except Exception:
        AESOp, OpenSSLAESOp, _HAVE, osl = None, None, False, None

    s = (s or "").strip()
    EN = enabled if isinstance(enabled, dict) else {}

    def on(k):
        return EN.get(k, True)

    def _e(m):
        if emit:
            emit(m)

    from .classical import StraddlingCheckerboardOp
    from .transform import SpiralOp
    vig, bea, aut, gro = VigenereOp(), BeaufortOp(), AutokeyOp(), GronsfeldOp()
    bif, pla, fsq = BifidOp(), PlayfairOp(), FourSquareOp()
    col, adf, sub, xor = ColumnarOp(), ADFGVXOp(), SubstitutionOp(), XOROp()
    scb, spi = StraddlingCheckerboardOp(), SpiralOp()
    SHIFTS = {"ROT13", "Atbash", "Caesar"}

    def _spiral_dec(t):
        if len(t) < 4:
            raise ValueError
        r = spi.run(t, {"direction": "Decode", "cols": 0, "pad": ""})
        if r == t:
            raise ValueError
        return r

    # brute'a özel kodlama çözücüleri (seçime göre)
    brute_keyless = []
    if on("encoding"):
        brute_keyless += [d for d in DECODERS if d[0] not in SHIFTS]
    if on("shifts"):
        brute_keyless += [d for d in DECODERS if d[0] in SHIFTS]
    if on("spiral"):
        brute_keyless += [("Spiral", _spiral_dec)]
    any_keyed = any(on(k) for k in ("classical", "straddling", "xor", "aes", "openssl"))

    def keyed_results(text, key):
        """Bir metne bir anahtarla uygulanabilecek tüm anahtarlı şifreler."""
        out = []
        ks = key if len(key) <= 16 else key[:16] + "…"
        if on("classical") and _alpha_ok(text):  # harf şifreleri yalnız harf-metninde
            for nm, op, kw in (
                ("Vigenère", vig, {"direction": "Decode", "key": key}),
                ("Beaufort", bea, {"direction": "Decode", "key": key}),
                ("Autokey", aut, {"direction": "Decode", "key": key}),
                ("Playfair", pla, {"direction": "Decode", "key": key, "filler": "X"}),
                ("Sütun transpoz.", col, {"direction": "Decode", "key": key, "pad": ""}),
                ("Four-square", fsq, {"direction": "Decode", "key1": key, "key2": key}),
                ("ADFGVX", adf, {"direction": "Decode", "square": "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", "key": key}),
                ("Bifid", bif, {"direction": "Decode", "key": key, "period": 0}),
            ):
                try:
                    out.append((nm, f"anahtar={ks}" if "key1" not in kw else f"anahtar×2={ks}", op.run(text, kw)))
                except Exception:
                    pass
            if key.isdigit():
                try:
                    out.append(("Gronsfeld", f"anahtar={ks}", gro.run(text, {"direction": "Decode", "key": key})))
                except Exception:
                    pass
            if len(set(only_alpha(key).upper())) == 26:
                try:
                    out.append(("Subst.", f"anahtar={ks}", sub.run(text, {"direction": "Decode", "key": key})))
                except Exception:
                    pass
        # Straddling checkerboard — rakam girdide, anahtarla (birkaç boş-sütun)
        ndig = sum(c.isdigit() for c in text)
        if on("straddling") and ndig >= 4 and all(c.isdigit() or c.isspace() for c in text):
            for b1, b2 in ((2, 6), (0, 9), (3, 7)):
                try:
                    r = scb.run(text, {"direction": "Decode", "key": key, "blank1": b1, "blank2": b2})
                    if r:
                        out.append(("Straddling", f"anahtar={ks}, boş={b1}{b2}", r))
                except Exception:
                    pass
        # Hash-TÜRETİLMİŞ anahtarlar (her zaman hesaplanır; AES/OpenSSL de kullanır)
        digs = {a: hashlib.new(a, key.encode("utf-8", "replace")).hexdigest()
                for a in ("md5", "sha1", "sha256", "sha512")}
        if on("xor"):
            try:
                out.append(("XOR", f"anahtar={ks}", xor.run(text, {"key": key, "key_fmt": "UTF-8", "in_fmt": "UTF-8", "out_fmt": "UTF-8"})))
            except Exception:
                pass
            for a in ("md5", "sha256"):
                try:
                    out.append(("XOR", f"anahtar={a}({ks}) [hex]",
                                xor.run(text, {"key": digs[a], "key_fmt": "Hex", "in_fmt": "UTF-8", "out_fmt": "UTF-8"})))
                except Exception:
                    pass
        if on("aes") and _HAVE:
            aes_keys = []
            if len(key.encode("utf-8")) in (16, 24, 32):
                aes_keys.append((f"{ks}", key, "UTF-8"))
            aes_keys.append((f"md5({ks})", digs["md5"], "Hex"))        # 16 bayt → AES-128
            aes_keys.append((f"sha256({ks})", digs["sha256"], "Hex"))  # 32 bayt → AES-256 (parola=sha256hex)
            # İç içe AES-256-CBC zarfları ve ECB; şifreli metin Base64/Hex; IV=0 ve IV=ilk blok
            for klabel, kval, kfmt in aes_keys:
                for mode in ("ECB", "CBC"):
                    for infmt in ("Base64", "Hex"):
                        try:
                            out.append((f"AES-{mode}", f"anahtar={klabel}, {infmt}, IV=0",
                                        AESOp().run(text, {"direction": "Decrypt", "key": kval, "key_fmt": kfmt,
                                            "mode": mode, "iv": "0" * 32, "iv_fmt": "Hex", "padding": True,
                                            "in_fmt": infmt, "out_fmt": "UTF-8"})))
                        except Exception:
                            pass
                    # CBC'de IV = şifreli metnin ilk 16 baytı (yaygın zarf biçimi)
                    if mode == "CBC":
                        for infmt in ("Base64", "Hex"):
                            try:
                                raw = _bytes_from(text, infmt)
                                if len(raw) > 16:
                                    out.append(("AES-CBC", f"anahtar={klabel}, {infmt}, IV=ön16",
                                                _aes_cbc_iv_prefixed(kval, kfmt, raw)))
                            except Exception:
                                pass
        # OpenSSL enc uyumlu AES-256-CBC (Salted__ + EVP_BytesToKey) —
        # GSMG zarf kuralı: parola = sha256hex(cevap). Ayrıca ham parola=anahtar da denenir.
        if on("openssl") and osl is not None:
            for pw_label, pw in ((f"sha256hex({ks})", digs["sha256"]), (ks, key)):
                for infmt in ("Base64", "Hex"):
                    try:
                        out.append(("OpenSSL-AES", f"parola={pw_label}, {infmt}",
                                    osl.run(text, {"direction": "Decrypt", "password": pw,
                                        "cipher": "aes-256-cbc", "md": "sha256",
                                        "in_fmt": infmt, "out_fmt": "UTF-8"})))
                    except Exception:
                        pass
        return out

    best = {}
    MAX_KEYS = 250

    def record(steps, text):
        # Genişletme her text-benzeri dalda sürer; ama SONUÇ olarak yalnız
        # İngilizce-benzeri (gerçek düz metin) adaylar kaydedilir/gösterilir.
        if not text or text == s:
            return
        pr = _printable_ratio(text)
        en = _english_score(text)
        if pr < 0.6 or en < 0.45:
            return
        sc = pr * 0.5 + en * 0.5
        prev = best.get(text)
        if prev is None or sc > prev[1]:
            best[text] = (steps, sc)
            if prev is None:
                chain = " → ".join(st[0] for st in steps)
                _e(f"   ✓ [{chain}]  →  {_pv70(text)}")

    def is_keyish(t):
        # Çalışan-anahtarlar (ör. 91 karakterlik DBBI/matrixsumlist Beaufort anahtarı)
        # metin boyunda olabilir; sınırı geniş tutuyoruz.
        return 2 <= len(t) <= 512 and _printable_ratio(t) >= 0.9

    key_set = set(k for k in base_keys if k.strip())
    key_pool = [k for k in base_keys if k.strip()]
    t0 = _time.monotonic()
    nodes = 0
    truncated = False
    seen = {s}
    frontier = [([], s)]
    sweep = []

    for level in range(max(1, int(depth))):
        _e("")
        _e(f"━━━ {level + 1}. TUR ━━━  ({len(frontier)} girdi · {len(key_pool)} anahtar)")
        nxt = []
        level_new = []
        for steps, text in frontier:
            root = (not steps)
            # kodlama çözücüleri (+ spiral)
            for name, fn in brute_keyless:
                if (should_stop and should_stop()) or (max_nodes and nodes >= max_nodes) or (time_budget and (_time.monotonic() - t0) > time_budget):
                    truncated = True
                    break
                nodes += 1
                try:
                    t2 = fn(text)
                except Exception:
                    t2 = None
                if level == 0 and root:
                    sweep.append((name, t2))
                    _e(f"   · {name}: {_pv70(t2)}")
                if not t2 or t2 in seen or _printable_ratio(t2) < 0.6:
                    continue
                seen.add(t2)
                nsteps = steps + [(name, "—", t2)]
                record(nsteps, t2)
                level_new.append(t2)
                if name not in SHIFTS:   # kaydırmalılar kaydedilir ama genişletilmez
                    nxt.append((nsteps, t2))
            if truncated:
                break
            # anahtarlı şifreler — havuzdaki her anahtarla (seçiliyse)
            for key in (key_pool if any_keyed else ()):
                if (should_stop and should_stop()) or (max_nodes and nodes >= max_nodes) or (time_budget and (_time.monotonic() - t0) > time_budget):
                    truncated = True
                    break
                if key == text:   # dejenere: Vigenère(T, key=T)=AAAA vb. — atla
                    continue
                for nm, params, r in keyed_results(text, key):
                    nodes += 1
                    if level == 0 and root:
                        sweep.append((f"{nm} [{params}]", r))
                        _e(f"   · {nm} [{params}]: {_pv70(r)}")
                    if not r or r in seen or _printable_ratio(r) < 0.6:
                        continue
                    seen.add(r)
                    nsteps = steps + [(nm, params, r)]
                    record(nsteps, r)
                    level_new.append(r)
                    nxt.append((nsteps, r))
                if truncated:
                    break
            if truncated:
                break
        # Bu turun çıktıları → sonraki turda anahtar adayı
        added = 0
        for t in level_new:
            if len(key_pool) >= MAX_KEYS:
                break
            if is_keyish(t) and t not in key_set:
                key_set.add(t)
                key_pool.append(t)
                added += 1
        if added:
            _e(f"   (+{added} yeni anahtar adayı → havuz {len(key_pool)})")
        frontier = nxt
        if not frontier or truncated:
            break

    ranked = sorted([(sc, steps) for _t, (steps, sc) in best.items()],
                    key=lambda x: x[0], reverse=True)
    profile = [f"Uzunluk: {len(s)} karakter",
               f"Taranan düğüm: {nodes}" + (" · bellek sınırı" if truncated else ""),
               f"Anahtar havuzu (son): {len(key_pool)}"]
    if truncated:
        _e(f"⚠ Bellek güvenlik sınırına ulaşıldı ({nodes} düğüm) — Durdur'a basıp sonuçlara bakın ya da derinliği düşürün.")
    return {"profile": profile, "ranked": ranked, "brute": [], "sweep": sweep,
            "input": s, "depth": depth, "keys": list(key_set),
            "nodes": nodes, "truncated": truncated}


OPERATIONS = [
    AutoAnalyzeOp(), FrequencyOp(), ICOp(), EntropyOp(), CaesarBruteOp(), ChiSquareOp(),
]
