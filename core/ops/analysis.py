"""Kriptanaliz yardımcıları: frekans, IC, entropi, Caesar brute-force, skor."""
from __future__ import annotations

import base64
import binascii
import codecs
import hashlib
import hmac as _hmac
import itertools
import math
import re
import time
import urllib.parse

from ..rawbytes import decode_lossless, encode_lossless, junk_count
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


_TR_UPPER = str.maketrans("iı", "İI")


def _fold_upper(text):
    """Harf sayımı için büyük harfe katlama; karakter SAYISINI değiştirmez.

    str.upper() 'ı' ve 'i' harflerini tek 'I' yapar, 'ß' gibi harfleri iki sembole
    ('SS') açar. Burada: metinde 'ı' ya da 'İ' varsa Türkçe eşleme (i→İ, ı→I) uygulanır;
    büyük hâli tek karakter olmayan harf olduğu gibi bırakılır.
    """
    if "ı" in text or "İ" in text:
        text = text.translate(_TR_UPPER)
    up = text.upper()
    if len(up) == len(text):
        return up
    return "".join(u if len(u) == 1 else ch for ch, u in ((ch, ch.upper()) for ch in text))


class FrequencyOp(Operation):
    name = "Frekans analizi"
    category = "Analiz"

    def params(self):
        return [Param("mode", "Birim", "choice", default="Harf", choices=["Harf", "Bayt/karakter"])]

    def run(self, data, p):
        if p["mode"] == "Harf":
            text = _fold_upper(only_alpha(data))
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
        text = _fold_upper(only_alpha(data))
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
        h = -sum((v / n) * math.log2(v / n) for v in c.values()) + 0.0   # -0.0 → 0.0
        return f"Entropi = {h:.4f} bit/karakter\nMaksimum = {math.log2(len(c)):.4f} bit (sembol çeşidi: {len(c)})"


_UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_LOWER = _UPPER.lower()
# s kadar GERİ kaydırma tabloları. Yalnız A–Z / a–z eşlenir; ASCII dışı harfler
# (ç, ş, İ, ª…), rakamlar ve noktalama olduğu gibi kalır.
_CAESAR_TABLES = [str.maketrans(_UPPER + _LOWER,
                                _UPPER[26 - s:] + _UPPER[:26 - s] + _LOWER[26 - s:] + _LOWER[:26 - s])
                  for s in range(26)]
_ATBASH_TABLE = str.maketrans(_UPPER + _LOWER, _UPPER[::-1] + _LOWER[::-1])


def _caesar_shift(text, s):
    """Caesar çözme: A–Z / a–z harflerini s konum geri kaydırır, gerisine dokunmaz."""
    return text.translate(_CAESAR_TABLES[s % 26])


class CaesarBruteOp(Operation):
    name = "Caesar brute-force (26)"
    category = "Analiz"

    def run(self, data, p):
        return "\n".join(f"{s:2d}: {_caesar_shift(data, s)}" for s in range(26))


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
_NONPRINTABLE_RE = re.compile(r"[^\x20-\x7e\r\n\t]")


def _printable_ratio(text: str) -> float:
    """Yazdırılabilir ASCII (32–126) ile satır sonu/sekme karakterlerinin oranı."""
    if not text:
        return 0.0
    return (len(text) - len(_NONPRINTABLE_RE.findall(text))) / len(text)


_COMMON_BIGRAMS = {
    "th", "he", "in", "er", "an", "re", "on", "at", "en", "nd", "ti", "es",
    "or", "te", "of", "ed", "is", "it", "al", "ar", "st", "to", "nt", "ng",
    "se", "ha", "as", "ou", "io", "le", "ve", "co", "me", "de", "hi", "ri",
    "ro", "ic", "ne", "ea", "ra", "ce", "li", "ch", "ll", "be", "ma", "si",
    "om", "ur",
}
_COMMON_TRIGRAMS = {
    "the", "and", "ing", "her", "ere", "ent", "tha", "nth", "was", "eth",
    "for", "dth", "hat", "she", "ion", "int", "his", "sth", "ers", "ver",
    "all", "est", "ter", "ati", "hes", "ate", "ard", "not", "wit", "tho",
    "oth", "res", "ear", "con", "are", "our", "com", "tio", "per", "ght",
    "out", "hin", "igh", "ive", "ght", "ngt", "men", "ess", "ome", "ead",
}
_ENG_NORM = math.sqrt(sum((v / 100) ** 2 for v in _ENG.values()))
_ENG_P = tuple((c, v / 100) for c, v in _ENG.items())
_TOKEN_RE = re.compile(r"[a-z]+")

#: Bir çıktının "İngilizce düz metin" sayılması için gereken en düşük _english_score.
#: (Gerçek cümle ≳ 0.8, kısa gerçek İngilizce ≳ 0.6, İngilizce frekanslı harf çorbası ≈ 0.1.)
_EN_MIN = 0.45
#: Sıralamada zincirin her EK adımı için küçük skor cezası (yakın skorda kısa zincir öne gelir).
_STEP_PENALTY = 0.01
#: `other` listesinde (İngilizce olmayan okunur çıktılar) her EK adımın okunurluktan düşülen
#: cezası. Bu listede dil skoru ayırt edici değildir (harf çorbası, gerçek hex anahtarın/WIF'in
#: üstüne çıkar); skor 0.5 · (okunurluk − ceza)'dır — `ranked` ölçeğinin dil katkısı 0 sayılmış
#: hâli, yani en çok 0.5. Okunurluk 0.95–1.0 aralığında olduğundan ceza tam bir kademe kaydırır:
#: az adımlı çıktı her zaman çok adımlının önündedir.
_OTHER_STEP_PENALTY = 0.05

# Kelime kapsama kredileri: bitişik (boşluksuz) metnin İÇİNDE bulunan kısa kelimeler
# tesadüfe çok açıktır, bu yüzden harf başına daha az sayılır (2 harf ×0.3, 3 ×0.6, 4 ×0.9).
_CRED2, _CRED3, _CRED4 = 0.6, 1.8, 3.6


def _word_cover(tok):
    """Bitişik harf dizisinin sözlük kelimeleriyle kapsanan (ağırlıklı) harf sayısı.

    Dinamik programlama: en iyi[i] = ilk i harfin en yüksek kapsaması. Önek kümeleri
    (_WPRE3/5/7) uzun kelime denemelerini erken keser → harf çorbasında hızlıdır.
    """
    words, pre3, pre5, pre7 = _WORDS, _WPRE3, _WPRE5, _WPRE7
    n = len(tok)
    best = [0.0] * (n + 1)
    for i in range(n - 1):
        b = best[i]
        if b > best[i + 1]:
            best[i + 1] = b
        if tok[i:i + 2] in words and b + _CRED2 > best[i + 2]:
            best[i + 2] = b + _CRED2
        rem = n - i
        if rem < 3:
            continue
        p3 = tok[i:i + 3]
        if p3 in words and b + _CRED3 > best[i + 3]:
            best[i + 3] = b + _CRED3
        if rem < 4 or p3 not in pre3:
            continue
        if tok[i:i + 4] in words and b + _CRED4 > best[i + 4]:
            best[i + 4] = b + _CRED4
        if rem < 5:
            continue
        p5 = tok[i:i + 5]
        if p5 in words and b + 5 > best[i + 5]:
            best[i + 5] = b + 5
        if rem < 6 or p5 not in pre5:
            continue
        if tok[i:i + 6] in words and b + 6 > best[i + 6]:
            best[i + 6] = b + 6
        if rem < 7:
            continue
        p7 = tok[i:i + 7]
        if p7 in words and b + 7 > best[i + 7]:
            best[i + 7] = b + 7
        if rem < 8 or p7 not in pre7:
            continue
        for k in range(8, min(_WMAX, rem) + 1):
            if tok[i:i + k] in words and b + k > best[i + k]:
                best[i + k] = b + k
    return max(best[n], best[n - 1])


def _english_score(text: str) -> float:
    """0..1 arası İngilizce-benzerlik: kelime kapsama + n-gram + harf frekansı.

    Ana ölçüt, harflerin gömülü sık-kelime listesiyle (_WORDS) KAPSANMA oranıdır;
    boşluksuz metin dinamik programlamayla kelimelere bölünür. Her ölçütten
    "İngilizce frekanslı rastgele harf" taban değeri çıkarılır; böylece harf çorbası
    (transpozisyon çıktısı, yanlış anahtarlı çözüm) düşük, gerçek metin yüksek puan alır.
    """
    low = text.lower()
    n = len(low)
    if n == 0:
        return 0.0
    toks = _TOKEN_RE.findall(low)
    L = 0
    for t in toks:
        L += len(t)
    if L < 3:
        return 0.0

    # 1) kelime kapsama (taban ≈ 0.15 harf çorbası, ≥ 0.85 gerçek metin)
    words = _WORDS
    cov = 0.0
    nbg = ntg = 0          # harf bigram/trigram sayıları (yalnız belirteç içi)
    for t in toks:
        lt = len(t)
        nbg += lt - 1
        if lt > 2:
            ntg += lt - 2
        if t in words or t == "a" or t == "i":
            cov += lt       # ayraçla ayrılmış tam kelime: tam kredi
        elif lt > 3:
            cov += _word_cover(t)
    cov_s = max(0.0, min(1.0, (cov / L - 0.15) / 0.70))

    # 2) harf frekansı ile kosinüs benzerliği (İngilizce ≈ 0.9+, düz dağılım ≈ 0.7)
    dot = sq = 0.0
    count = low.count
    for c, e in _ENG_P:
        f = count(c)
        if f:
            dot += f * e
            sq += f * f
    cos = dot / (math.sqrt(sq) * _ENG_NORM) if sq else 0.0
    cos_s = max(0.0, min(1.0, (cos - 0.60) / 0.30))

    # 3) yaygın bigram/trigram ORANI (harf n-gram sayısına göre). Kısa metinde tek şanslı
    #    eşleşme skoru patlatmasın diye taban oranına doğru çekilir (K sözde-gözlem).
    bg = sum(map(count, _COMMON_BIGRAMS))
    tg = sum(map(count, _COMMON_TRIGRAMS))
    K = 12.0
    bg_s = max(0.0, min(1.0, ((bg + 0.24 * K) / (nbg + K) - 0.26) / 0.16))
    tg_s = max(0.0, min(1.0, ((tg + 0.025 * K) / (ntg + K) - 0.03) / 0.09))

    # 4) harf + boşluk yoğunluğu (rakam/sembol gürültüsünü cezalandırır; boşluk ceza değildir)
    lf = (L + sum(map(str.isspace, low))) / n

    return max(0.0, min(1.0, (0.70 * cov_s + 0.12 * tg_s + 0.08 * bg_s + 0.10 * cos_s)
                        * lf * math.sqrt(lf)))


def _readable_ratio(text: str) -> float:
    """Okunur karakter oranı; _printable_ratio'dan farkı ASCII dışı harfleri (ç, ş, é…) de sayar."""
    if not text:
        return 0.0
    good = sum(1 for c in text if (c.isprintable() and c != "\ufffd") or c in "\r\n\t")
    return good / len(text)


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
    return decode_lossless(bytes(int(bits[i:i + 8], 2) for i in range(0, end, 8)))


def _oct_decode(s):
    toks = re.split(r"[\s,]+", s.strip())
    if not all(re.fullmatch(r"[0-7]{1,3}", t) for t in toks if t):
        raise ValueError
    return decode_lossless(bytes(int(t, 8) for t in toks if t))


def _dec_decode(s):
    toks = re.split(r"[\s,;]+", s.strip())     # v1.38: ';' ayracı da (DecimalOp gibi)
    vals = [int(t) for t in toks if t]
    if not vals or any(not 0 <= v < 256 for v in vals):
        raise ValueError
    return decode_lossless(bytes(vals))


def _pad64(x):
    return x + "=" * ((4 - len(x) % 4) % 4)


#: Bu boyuttan uzun metinlerde tek bir adım (25 kaydırma, bir anahtarın tüm şifreleri…)
#: hissedilir sürer; durdurma isteği böyle adımların İÇİNDE de yoklanır.
_SLOW_LEN = 4096


#: Zaman bütçeli Otomatik analizde (Magic) bu boyuttan uzun metnin Caesar kaydırması bir ÖRNEK
#: üzerinden seçilir (25 kez tüm metni skorlamak yerine). Kaydırma metnin her yerinde aynıdır;
#: çözüm yine TÜM metne uygulanır. Tam Brute-Force örnek kullanmaz (tüm metni skorlar).
_CAESAR_SAMPLE = 4096
#: Örneğin dilim sayısı: dilimler metne eşit aralıklarla yayılır; böylece metnin bir bölümü
#: (hex başlık/son, gömülü Base64 bloğu…) harf-metni olmasa da karar geri kalanından gelir.
_CAESAR_SAMPLE_PARTS = 32


def _caesar_sample(text):
    """Uzun metne eşit aralıklarla yayılmış küçük dilimlerden ≈ _CAESAR_SAMPLE karakterlik örnek."""
    n = len(text)
    if n <= _CAESAR_SAMPLE:
        return text
    parts = _CAESAR_SAMPLE_PARTS
    k = (_CAESAR_SAMPLE - (parts - 1)) // parts         # dilim boyu (araya birer boşluk girer)
    starts = [i * (n - k) // (parts - 1) for i in range(parts)]     # ilki 0, sonuncusu n - k
    return " ".join(text[a:a + k] for a in starts)


def _best_caesar(text, should_stop=None, full=False):
    """En İngilizce Caesar kaydırması: (metin, skor, kaydırma).

    Uzun metinde kaydırma bir örnek (_caesar_sample) üzerinden seçilir ve skor o örneğin
    skorudur; full=True ise (Tam Brute-Force) her kaydırmada TÜM metin skorlanır.
    Dönen metin her zaman TÜM metnin çözümüdür.
    should_stop verilirse uzun metinde her kaydırmadan önce yoklanır; durdurma
    istenmişse yarım sonuç yerine (None, -1, 0) döner.
    """
    poll = should_stop if (should_stop is not None and len(text) >= _SLOW_LEN) else None
    sample = text if full else _caesar_sample(text)
    best_sc, best_s = -1, 0
    for s in range(1, 26):
        if poll is not None and poll():
            return (None, -1, 0)
        sc = _english_score(_caesar_shift(sample, s))
        if sc > best_sc:
            best_sc, best_s = sc, s
    return (_caesar_shift(text, best_s), best_sc, best_s)


def _caesar_shift_of(src, dec):
    """Bir Caesar çözümünde kullanılan (geri) kaydırma; ilk A–Z / a–z harfinden okunur."""
    for a, b in zip(src, dec):
        if a.isascii() and a.isalpha():
            return (ord(a) - ord(b)) % 26
    return 0


# --------------------------------------------------------------------------- #
# Yeniden kullanılabilir çözücü seti (zincirleme için). Her biri metin alır,
# metin döndürür; uygun olmayan girdide istisna fırlatır (→ atlanır).
# --------------------------------------------------------------------------- #
def _dec_b64(t):
    c = re.sub(r"\s", "", t)
    if not c or not re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", c):
        raise ValueError
    return decode_lossless(base64.b64decode(_pad64(c)))


def _dec_b64url(t):
    c = re.sub(r"\s", "", t)
    if not c or not re.fullmatch(r"[A-Za-z0-9_\-]+={0,2}", c) or ("-" not in c and "_" not in c):
        raise ValueError
    return decode_lossless(base64.urlsafe_b64decode(_pad64(c)))


def _dec_b32(t):
    c = re.sub(r"\s", "", t).upper()
    if not c or not re.fullmatch(r"[A-Z2-7]+={0,6}", c):
        raise ValueError
    core = c.rstrip("=")
    # v1.38: dolgusu eksik/fazla Base32 de (Base32Op gibi 8'in katına tamamlanır)
    return decode_lossless(base64.b32decode(core + "=" * ((8 - len(core) % 8) % 8)))


def _dec_hex(t):
    c = re.sub(r"[^0-9a-fA-F]", "", t)
    if len(c) < 2 or len(c) % 2:
        raise ValueError
    return decode_lossless(binascii.unhexlify(c))


def _dec_b58(t):
    c = re.sub(r"\s", "", t)
    if not c or not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]+", c):
        raise ValueError
    return decode_lossless(_b58decode(c))


def _dec_a85(t):
    c = re.sub(r"\s", "", t)
    # v1.38: Adobe sarmalı (<~ … ~>) da (Ascii85Op gibi)
    if c.startswith("<~") and c.endswith("~>"):
        return decode_lossless(base64.a85decode(c, adobe=True))
    return decode_lossless(base64.a85decode(c))


def _dec_b85(t):
    return decode_lossless(base64.b85decode(re.sub(r"\s", "", t)))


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
    return t.translate(_ATBASH_TABLE)     # yalnız A–Z / a–z; ASCII dışı harfler aynen kalır


def _dec_caesar(t, should_stop=None, full=False):
    if not _alpha_ok(t):
        raise ValueError
    dec, _sc, _sh = _best_caesar(t, should_stop, full)
    if dec is None:
        raise ValueError
    return dec


_CAESAR_NAME = "Caesar / ROT-N"
#: Kaydırmalı çözücüler (her harf-metnine uygulanabildikleri için aramada ayrı ele alınır)
_SHIFTS = frozenset(("ROT13", "Atbash", _CAESAR_NAME))

# (ad, fonksiyon) — zincirlemenin her katmanında bu liste kullanılır. Adlar araç ağacındaki
# GERÇEK araç adlarıdır (ipucunda/akışta görülen adım aynı adla bulunup yeniden kurulabilsin);
# aynı aracın varyantı (URL-güvenli Base64, b85…) adım parametresinde yazar (_DECODER_PARAMS).
DECODERS = [
    ("Base64", _dec_b64), ("Base64", _dec_b64url), ("Base32", _dec_b32),
    ("Base16 / Hex", _dec_hex), ("Base58 (Bitcoin)", _dec_b58), ("ASCII85 / Base85", _dec_a85),
    ("ASCII85 / Base85", _dec_b85), ("Base45", _dec_b45), ("İkili (Binary)", _bin_decode),
    ("Sekizli (Octal)", _oct_decode), ("Ondalık (char kodları)", _dec_decode),
    ("Mors kodu", _dec_morse), ("A1Z26", _dec_a1z26),
    ("★ Harf→rakam→büyük tamsayı→bayt (tek adım)", _dec_letter_bigint),
    ("İki sembollü ikili (a/b → metin)", _dec_ab_binary),
    ("ROT13", _dec_rot13), ("Atbash", _dec_atbash), (_CAESAR_NAME, _dec_caesar),
]

# Çözücülerin (varsa) sabit parametreleri, fonksiyona göre — ipucunda/akışta gösterilir
_DECODER_PARAMS = {
    _dec_b64url: "URL-güvenli alfabe",
    _dec_a85: "tür=ASCII85",
    _dec_b85: "tür=Base85 (b85)",
    _dec_letter_bigint: "alfabe=oabcdefghi, big-endian",
    _dec_ab_binary: "a=0, b=1, 8 bit/grup",
}


def _step_params(name, fn, src, out):
    """Bir çözücü adımının parametre metni ("—" = parametresiz). Caesar'da bulunan kaydırma."""
    if name == _CAESAR_NAME:
        return f"kaydırma={_caesar_shift_of(src, out)}" if out else "—"
    return _DECODER_PARAMS.get(fn, "—")


def _labeled(name, params):
    """İlk tur satırının etiketi: aynı aracın varyantları parametresiyle ayırt edilir."""
    return name if params == "—" else f"{name} [{params}]"


def _short(t):
    # Kısaltma YOK — yalnız satır sonlarını görünür kıl (çıktı asla budanmaz)
    return t.replace("\n", "⏎")


# --------------------------------------------------------------------------- #
# Adım kaydı: aday adımının (algoritma, parametre, sonuç) üçlüsüne isteğe bağlı dördüncü öğe
# {"op": kayıt defterindeki araç adı, "values": o aracı AYNI sonuca götüren TAM parametre
# sözlüğü}. Doğruluk: registry.get(op).run(önceki_metin, values) == sonuç (ilk adımın önceki
# metni sonuç sözlüğündeki "input"). Üretilemeyen adım üçlü kalır; tüketiciler adımı
# `algo, params, res, *rest = step` biçiminde açar. Bir arama içinde aynı araç + aynı
# parametreli adımlar AYNI kayıt sözlüğünü paylaşır (bellek): kayıt salt-okunurdur.
# --------------------------------------------------------------------------- #
#: Dördüncü öğe varsayılan olarak üretilsin mi? Kapalıyken adımlar eski üçlü biçimindedir
#: (adımı üçlü açan tüketiciler bozulmasın). Çağrı başına: unified_brute(specs=…),
#: Otomatik analizde p["specs"].
STEP_SPECS = True

#: Otomatik analiz (Magic) v1.30 puanlaması: anlam puanı (core/ops/scoring.py) ile `ranked`
#: (meaning ≥ 0.45) ve `other` (okunur ama eşik altı) ayrımı. False → v1.29 davranışı.
MAGIC_SCORING_V2 = True
#: Otomatik analizin hafif anahtarlı katmanı (genel/alan anahtarı + işaretli Pano anahtarları).
#: False → `key` alanı görünür kalır ama katman çalışmaz.
MAGIC_KEYED = True
#: İpucu birleştirme: havuzdaki anahtarların her SIRALI altkümesi (2'den havuz boyuna kadar, her
#: dizilişte, ayraçsız) birleştirilip anahtar olarak denenir. Böylece Pano'daki parçalar sırası
#: bilinmeden kurulur: 'jacque','fresco','give','it','…principle' → 'jacquefrescogiveit…principle'
#: ve diğer tüm dizilişler. Sıralı altküme sayısı parça sayısıyla fak­töriyel büyür; üretim
#: aşağıdaki tavanlarla sınırlanır ve tavan aşılırsa girdi profili/akış bunu bildirir.
#: Magic'te işaretli Pano + alan/genel anahtar birleşir, Tam Brute-Force'ta başlangıç anahtarları.
KEY_COMBOS = True
#: Birleşik anahtar üretim tavanı: Magic (süre bütçesine ek bir güvenlik sınırı) ve Tam
#: Brute-Force (kullanıcı durdurana dek geniş). Üretim artan altküme boyuyla (önce 2'li, sonra
#: 3'lü…) ilerler; tavana gelince durur ve kaçının elendiğini bildirir.
KEY_COMBO_MAX_MAGIC = 20000
KEY_COMBO_MAX_BRUTE = 200000

#: Otomatik analizin her katmanda denediği ek ucuz adımlar (URL, HTML, Quoted-Printable,
#: sıkıştırma açma, Base36, Base62). False → araçlar kayıtta kalır, Magic kullanmaz.
MAGIC_CHEAP_STEPS = True

_URL_ESC_RE = re.compile(r"%[0-9A-Fa-f]{2}")
_HTML_ENT_RE = re.compile(r"&(?:#\d+|#[xX][0-9A-Fa-f]+|[A-Za-z][A-Za-z0-9]*);")
_QP_RE = re.compile(r"=[0-9A-Fa-f]{2}")
_QP_SOFT_RE = re.compile(r"=\r?\n")
_B36_SET = frozenset("0123456789abcdefghijklmnopqrstuvwxyz")
_B62_SET = frozenset("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")
_CHEAP_OPS = None


def _cheap_ops():
    """Ek ucuz adımların araç örnekleri (salt okunur; ilk kullanımdan önce ana iş parçacığında
    ısıtılır — bkz. gui/magic_worker._warm_up)."""
    global _CHEAP_OPS
    if _CHEAP_OPS is None:
        from .encoding import (URLOp, HTMLEntityOp, QuotedPrintableOp, DecompressOp, Base36Op,
                               Base62Op)
        from .bitwise import ReverseOp
        from .signatures import ExtractBlockOp
        from .codepage import TranscodeOp
        _CHEAP_OPS = {"blk": ExtractBlockOp(), "tc": TranscodeOp(), "url": URLOp(), "html": HTMLEntityOp(), "qp": QuotedPrintableOp(),
                      "zip": DecompressOp(), "b36": Base36Op(), "b62": Base62Op(),
                      "rev": ReverseOp()}
    return _CHEAP_OPS


def _zip_mode(raw):
    """Sıkıştırılmış baytın biçimi (başlığından), tanınmazsa ham deflate."""
    if raw[:2] == b"\x1f\x8b":
        return "gzip"
    if raw[:3] == b"BZh":
        return "bz2"
    if len(raw) >= 2 and raw[0] & 0x0F == 8 and (raw[0] * 256 + raw[1]) % 31 == 0:
        return "zlib"
    return "deflate (ham)"


def _magic_cheap(text, max_int_len=None):
    """Bir metne uygulanabilen ek ucuz adımlar: [(araç adı, parametre metni, çıktı, kayıt)].

    Kayıt = (araç, parametreler, True): araç bu parametrelerle metnin KENDİSİNE uygulandı, yani
    "Reçete olarak aç" aynı sonucu verir. Uygulanamayan / boş / girdiyle aynı çıktı listelenmez."""
    ops = _cheap_ops()
    out = []

    def add(key, label, kw):
        op = ops[key]
        try:
            r = op.run(text, kw)
        except Exception:
            return
        if r and r != text:
            out.append((op.name, label, r, (op, kw, True)))

    if MAGIC_SIGNATURES:
        # Gömülü bilinen biçimde bloklar (ör. çözülen iletinin sonundaki sonraki OpenSSL bloğu)
        from .signatures import next_stage_blocks
        for i, sig in enumerate(next_stage_blocks(text), 1):
            add("blk", f"blok={i}, biçim={sig['name']}", {"index": i})
    if _URL_ESC_RE.search(text):
        add("url", "—", {"direction": "Decode", "plus": False})
    if _HTML_ENT_RE.search(text):
        add("html", "—", {"direction": "Decode"})
    core = text.rstrip().rstrip("=")        # sondaki Base64 dolgusu QP sayılmaz
    if len(_QP_RE.findall(core)) >= 2 or _QP_SOFT_RE.search(text):
        add("qp", "—", {"direction": "Decode", "in_fmt": "UTF-8", "out_fmt": "UTF-8"})
    for fmt, body in _byte_forms(text):
        try:
            raw = _bytes_from(body, fmt)
        except Exception:
            continue
        if len(raw) < 8:
            continue
        mode = _zip_mode(raw)
        add("zip", f"giriş={fmt}, biçim={mode}", {"in_fmt": fmt, "mode": mode, "out_fmt": "UTF-8"})
    # Ters çevrilmiş Base64: dolgu ('=') başta, tersi geçerli Base64 → ters çevirme genişleyen
    # adımdır (sonucu bir sonraki katmanda çözülür)
    st = text.strip()
    if st[:1] == "=" and st[-1:] != "=" and any(f == "Base64" for f, _b in _byte_forms(st[::-1])):
        add("rev", "birim=Karakter", {"unit": "Karakter", "in_fmt": "UTF-8", "out_fmt": "UTF-8"})
    t = text.strip()
    # max_int_len (Tam Brute-Force): Base36/62 çözümü uzunlukta karesel ve kesilemez — uzun
    # metinde atlanır (Magic: sınırsız, eski davranış)
    if len(t) >= 4 and t == text and (max_int_len is None or len(t) <= max_int_len):
        chars = set(t)
        if (t == t.lower() or t == t.upper()) and set(t.lower()) <= _B36_SET:
            add("b36", "—", {"direction": "Decode", "in_fmt": "UTF-8", "out_fmt": "UTF-8"})
        if chars <= _B62_SET and not t.isdigit():
            add("b62", "—", {"direction": "Decode", "in_fmt": "UTF-8", "out_fmt": "UTF-8"})
    return out


#: Otomatik analizin seçici parametrik UÇ adımları (Ters çevir, Affine, tek bayt XOR, Rail
#: Fence, Scytale, Spiral, İkili dizi). Her aile en iyi k varyantla sınırlı; çıktılar kaydedilir,
#: genişletilmez. False → uç adım yok.
MAGIC_LEAF_STEPS = True
#: Rail Fence'te denenen en büyük ray sayısı (n/2 ile de sınırlı) ve tam taramanın uzunluk eşiği
_LEAF_MAX_RAILS = 20
_LEAF_FULL_LEN = 4096
_LEAF_MAX_COLS = 40

_LEAF_OPS = None


def _leaf_ops():
    global _LEAF_OPS
    if _LEAF_OPS is None:
        from .classical import AffineOp, RailFenceOp, ScytaleOp
        from .transform import SpiralOp, BinaryToTextOp
        from .bitwise import XOROp, ReverseOp
        _LEAF_OPS = {"rev": ReverseOp(), "aff": AffineOp(), "xor": XOROp(), "rail": RailFenceOp(),
                     "scy": ScytaleOp(), "spi": SpiralOp(), "bin": BinaryToTextOp()}
    return _LEAF_OPS


def _chi_norm(text, freq):
    """Harf başına ki-kare (frekans tablosuna göre); harf < 20 ise None."""
    cnt = Counter(c for c in text.lower() if c in freq)
    n = sum(cnt.values())
    if n < 20:
        return None
    return sum((cnt.get(c, 0) - n * f) ** 2 / (n * f) for c, f in freq.items() if f > 0) / n


_EN_FREQ = {c: v / 100 for c, v in _ENG.items()}


def _permutation_like(text):
    """Metnin harf sıklığı İngilizce ya da Türkçe düz metninkine yakın mı (permütasyon şifresi
    harf sıklığını değiştirmez: Rail/Scytale/Spiral/Ters çevir yalnız böyle metinde denenir).
    Ayrıca metin çoğunlukla harf olmalı (hex/Base64 gibi ara çıktılar elenir)."""
    from .scoring import TR_FREQ
    if encodedness(text) >= 1.0:
        return False        # Base64/hex/Base32 gibi kodlama ara çıktısı: harfleri düz metin değil
    body = [c for c in text if not c.isspace()]
    letters = [c for c in body if c.isalpha()]
    if not body or len(letters) < 0.6 * len(body) or len(set(c.lower() for c in letters)) < 8:
        return False
    for freq in (_EN_FREQ, TR_FREQ):
        x = _chi_norm(text, freq)
        if x is not None and x <= 2.0:
            return True
    return False


# Tek bayt XOR'da anahtar seçimi: çıktı baytının "İngilizce metin" ağırlığı
_XOR_W = [0.0] * 256
for _c, _v in _ENG.items():
    _XOR_W[ord(_c)] = _v
    _XOR_W[ord(_c.upper())] = _v * 0.6
_XOR_W[32] = 15.0
for _c in ".,;:'\"!?-\n0123456789":
    _XOR_W[ord(_c)] = 1.0
for _b in list(range(0, 9)) + list(range(14, 32)) + [127]:
    _XOR_W[_b] = -10.0
for _b in range(128, 256):
    _XOR_W[_b] = -3.0


_XOR_TABLES = [bytes(c ^ key for c in range(256)) for key in range(256)]


def _best_xor1(raw, k):
    """Bayt histogramıyla tek bayt XOR anahtarlarının en iyi k'sı (anahtar 1..255). Yalnız en
    sık 32 bayt değeri sayılır (ön eleme; son seçim anlam puanıyla yapılır)."""
    top = Counter(raw).most_common(32)
    scored = []
    for key in range(1, 256):
        sc = 0.0
        for b, n in top:
            sc += n * _XOR_W[b ^ key]
        scored.append((sc, key))
    scored.sort(reverse=True)
    return [key for _sc, key in scored[:k]]


def _rail_prefix(text, rails, offset, m):
    """Rail Fence çözümünün ilk m karakteri (tam çözüm yapmadan; ön eleme için)."""
    n = len(text)
    cyc = 2 * rails - 2

    def row(i):
        q = (i + offset) % cyc
        return q if q < rails else cyc - q
    # her rayın uzunluğu ve şifreli metindeki başlangıcı
    lengths = [0] * rails
    for i in range(n):
        lengths[row(i)] += 1
    start = [0] * rails
    for r in range(1, rails):
        start[r] = start[r - 1] + lengths[r - 1]
    seen = [0] * rails
    out = []
    for i in range(min(m, n)):
        r = row(i)
        out.append(text[start[r] + seen[r]])
        seen[r] += 1
    return "".join(out)


def _magic_leaf(text, k, poll=None, which=None):
    """Bir metne uygulanan uç adımlar: [(araç adı, parametre metni, çıktı, kayıt, permütasyon mu)].

    Her aile en iyi k varyantı verir (ön eleme ucuz istatistikle, son seçim anlam puanıyla).
    which: denenecek aileler ({"rev", "rail", "scy", "spi", "aff", "xor", "bin"}; None = hepsi —
    Magic). Tam Brute-Force aileleri bunu alt kümelerle çağırır (bkz. brute_extra)."""
    W = (lambda f: True) if which is None else (lambda f: f in which)
    from .scoring import meaning, quad_avg
    ops = _leaf_ops()
    out = []

    def run(key, kw):
        try:
            r = ops[key].run(text, kw)
        except Exception:
            return None
        return r if r and r != text else None

    def best_k(cands, perm):
        """cands: [(ön eleme puanı, parametre metni, kw, araç anahtarı)] → en iyi k (anlamla)."""
        cands.sort(key=lambda c: -c[0])
        pool = cands if len(text) <= _LEAF_FULL_LEN else cands[:10]
        scored = []
        for _pre, label, kw, key in pool[:max(10, 3 * k)]:
            if poll is not None and poll():
                break
            r = run(key, kw)
            if r is not None:
                scored.append((meaning(r, perm=perm), label, kw, key, r))
        scored.sort(key=lambda c: -c[0])
        for _m, label, kw, key, r in scored[:k]:
            # XOR aracı temizlenmiş bayt gövdesiyle çalışır: kayıt sonradan doğrulanır
            out.append((ops[key].name, label, r, (ops[key], kw, key != "xor"), perm))

    n = len(text)
    perm_ok = (W("rev") or W("rail") or W("scy") or W("spi")) and _permutation_like(text)
    if perm_ok:
        r = run("rev", {"unit": "Karakter", "in_fmt": "UTF-8", "out_fmt": "UTF-8"}) if W("rev") else None
        if r is not None:
            out.append((ops["rev"].name, "birim=Karakter", r,
                        (ops["rev"], {"unit": "Karakter", "in_fmt": "UTF-8", "out_fmt": "UTF-8"}, True), True))
        # Rail Fence: ray × kaydırma; ön eleme çözümün ilk 200 karakterinin dörtlü ortalamasıyla
        # (tam çözüm yalnız en iyi adaylara yapılır)
        rails = []
        for rr in range(2, min(_LEAF_MAX_RAILS, n // 2) + 1 if W("rail") else 2):
            if poll is not None and poll():
                break
            for off in range(0, 2 * rr - 2):
                kw = {"direction": "Decode", "rails": rr, "offset": off}
                rails.append((quad_avg(_rail_prefix(text, rr, off, 200)) or -99.0,
                              f"ray={rr}, kaydırma={off}", kw, "rail"))
        best_k(rails, True)
        cols = []
        for c in range(2, min(_LEAF_MAX_COLS, n // 2) + 1 if W("scy") else 2):
            kw = {"direction": "Decode", "cols": c}
            r = run("scy", kw)
            if r is not None:
                cols.append((quad_avg(r) or -99.0, f"sütun={c}", kw, "scy"))
        best_k(cols, True)
        if n >= 4 and W("spi"):
            root = max(1, int(round(math.sqrt(n))))
            spins = []
            for spin in ("Saat yönü (⟳)", "Saat tersi (⟲)"):
                for c in [root] + [d for d in _divisors(n) if d != root]:
                    kw = {"direction": "Decode", "spin": spin, "cols": c, "pad": ""}
                    r = run("spi", kw)
                    if r is not None:
                        spins.append((quad_avg(r) or -99.0, f"yön={spin}, sütun={c}", kw, "spi"))
            best_k(spins, True)
    # Affine: 311 anahtar ki-kare ile (yalnız harf metninde; denetim ve sayım örnekle)
    smp = _caesar_sample(text)
    if W("aff") and _alpha_ok(smp):
        letters = [c for c in smp.lower() if "a" <= c <= "z"]
        if len(letters) >= 12:
            from math import gcd
            cnt = Counter(ord(c) - 97 for c in letters)
            L = len(letters)
            ranked = []
            for a in (x for x in range(1, 26) if gcd(x, 26) == 1):
                ainv = pow(a, -1, 26)
                for b in range(26):
                    if a == 1 and b == 0:
                        continue
                    chi = 0.0
                    for y, m in cnt.items():
                        p = _EN_FREQ[chr(97 + (ainv * (y - b)) % 26)]
                        chi += (m - L * p) ** 2 / (L * p)
                    ranked.append((-chi, f"a={a}, b={b}", {"direction": "Decode", "a": a, "b": b}, "aff"))
            best_k(ranked, False)
    # Tek bayt XOR: her bayt yorumunda histogramla en iyi k anahtar; çıktı hızlı tablo
    # çevirisiyle üretilir, araç kaydı adaylar kesinleşince doğrulanır (_resolve_specs)
    forms = ([(fmt, body) for fmt, body in _byte_forms(text)] + [("UTF-8", text)]
             if W("xor") else [])
    xs = []
    for fmt, body in forms:
        if poll is not None and poll():
            break
        try:
            raw = _bytes_from(body, fmt) if fmt != "UTF-8" else encode_lossless(text)
        except Exception:
            continue
        if len(raw) < 4:
            continue
        for key in _best_xor1(raw, k):
            r = decode_lossless(raw.translate(_XOR_TABLES[key]))
            # hızlı ön eleme: baştaki 512 karakter okunur değilse anlam puanı hesaplanmaz
            if r and r != text and _printable_ratio(r[:512]) >= 0.85:
                kw = {"key": f"{key:02x}", "key_fmt": "Hex", "in_fmt": fmt, "out_fmt": "UTF-8"}
                xs.append((meaning(r), f"anahtar=0x{key:02x}, {fmt} girdi", kw, r))
    xs.sort(key=lambda c: -c[0])
    for _m, label, kw, r in xs[:k]:
        out.append((ops["xor"].name, label, r, (ops["xor"], kw, False), False))
    # İkili dizi → metin (tam iki simgeli metin)
    if W("bin") and len(set(re.sub(r"\s", "", text))) == 2:
        try:
            cands = ops["bin"].candidates(text, {})
        except Exception:
            cands = []
        base = {prm.name: prm.default for prm in ops["bin"].params()}
        for _sc, label, r, apply in cands[:k]:
            kw = dict(base, **apply)
            if r and r != text:
                out.append((ops["bin"].name, label, r, (ops["bin"], kw, False), False))
    return out


#: Otomatik analizde her katmanın düğümleri ÖNCELİK sırasıyla açılır (0.5·anlam +
#: 0.5·kodlanmışlık): bütçe dolduğunda umut verici dallar önce taranmış olur. Bütçe dolmazsa
#: sonuç kümesi ve zincir uzunlukları sırasız taramayla aynıdır. False → ekleme sırası.
MAGIC_BEST_FIRST = True

_HEX_SET = frozenset("0123456789abcdefABCDEF")
_B64_SET = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=")
_B32_SET = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567=")
_ENC_PCT_RE = re.compile(r"%[0-9A-Fa-f]{2}|&#?\w+;")


def encodedness(text):
    """Metin bir kodlama ara çıktısına ne kadar benziyor (dar tanım): 1 = kümeye sığıyor VE
    kümeye özgü işaret taşıyor (hex: çift uzunluk + rakam; ikili; Mors; ondalık bayt listesi;
    Base32: büyük harf + 2–7/=; Base64: rakam ya da +/= ve dolguluysa 4'ün katı); 0.5 = URL/HTML
    kaçışları ya da en az iki QP kaçışı; 0 = diğer her şey (yalnız harften oluşan metin dahil)."""
    t = "".join(text.split())
    if not t:
        return 0.0
    cs = set(t)
    if cs <= _HEX_SET and len(t) % 2 == 0 and any(c.isdigit() for c in t):
        return 1.0
    if cs <= set("01") and len(t) >= 8:
        return 1.0
    if cs <= set(".-/") and len(t) >= 4:
        return 1.0
    if re.fullmatch(r"\d{1,3}(?:[ ,]+\d{1,3})+", text.strip()):
        return 1.0
    if cs <= _B32_SET and any(c in "234567=" for c in t) and any(c.isalpha() for c in t):
        return 1.0
    if cs <= _B64_SET and any(c.isdigit() or c in "+/=" for c in t):
        if "=" not in t or len(t) % 4 == 0:
            return 1.0
    core = text.rstrip().rstrip("=")
    if _ENC_PCT_RE.search(text) or len(_QP_RE.findall(core)) >= 2:
        return 0.5
    return 0.0


#: Bilinen biçim imzaları (core/ops/signatures.py): profilde biçim adı, adaylarda "sonraki aşama"
#: rozeti ve puan katkısı, gömülü bloğu çıkaran genişleyen adım, iç içe şifreli katmanda anahtarlı
#: katmanın bir kez daha denenmesi. False → v1.30 davranışı.
MAGIC_SIGNATURES = True
#: Sonraki aşama puan katkısı: yeni parola gerektiren şifreli blok / ödül (WIF, xprv, 64 hex)
_NEXT_STAGE_BONUS = {"encrypted": 0.10, "result": 0.05}


def _next_stage(text):
    """Adayın içindeki sonraki aşama blokları: [(ad, tür, gereken)] (konum sırasıyla)."""
    from .signatures import next_stage_blocks
    return [(sig["name"], sig["kind"], sig.get("needs")) for sig in next_stage_blocks(text)]


#: Magic anahtar kaynağı seçenekleri (Param 'key_sources')
KEY_SOURCES_OFF = "Kapalı"
KEY_SOURCES_FIELD = "Yalnız anahtar alanı"
KEY_SOURCES_PINNED = "Anahtar + işaretli Pano"
#: Anahtarlı çıktıdan sonra bir tur daha denenen ucuz çözücüler
_MAGIC_AFTER_KEYED = ("Base64", "Base16 / Hex", "Base58 (Bitcoin)")


_READABLE_CHARS = "\t\r\n" + "".join(chr(c) for c in range(32, 127)) + "çğıöşüÇĞİÖŞÜâîûÂÎÛ"
_READABLE_SET = frozenset(_READABLE_CHARS)
_READABLE_RUN_RE = re.compile("[" + re.escape(_READABLE_CHARS) + "]{24,}")


def _binary_share(text):
    """Metindeki 'okunur metin karakteri olmayan' (U+FFFD, kontrol, Latin-1 çöpü…) payı."""
    if not text:
        return 0.0
    return sum(1 for c in text if c not in _READABLE_SET) / len(text)


def _mixed_meaning(text):
    """Okunur metin ile ham bayt (U+FFFD) karışık çıktının OKUNUR PARÇALARININ anlam puanı.

    Bir şifre katmanı çözülünce düz metin çoğu zaman bir mesaj + ikili blok + sonraki
    şifreli blok içerir: tamamı "okunur" eşiğinin altında kalsa da mesaj anlamlıdır.
    En az 60 karakterlik okunur parçaların en yüksek anlam puanı; böyle parça yoksa 0."""
    from .scoring import meaning
    best = 0.0
    for run in _READABLE_RUN_RE.findall(text):
        run = run.strip()
        if len(run) >= 60:          # her okunur parça ayrı puanlanır (Base64 bloğu mesajı ezmesin)
            best = max(best, meaning(run))
    return best


def _key_echo(text, key):
    """Anahtar yankısı: çıktı büyük ölçüde anahtarın tekrarıysa (ör. tekrarlı girdiye Beaufort
    'wrongwrong…') aday değildir. Harfe indirgenmiş küçük harf çıktıda anahtar ≥ yarısını
    kaplıyorsa True; yalnız rakamdan oluşan anahtarda (Gronsfeld) aynı kural rakamlarla."""
    k = "".join(c for c in key.lower() if c.isalpha())
    L = "".join(c for c in text.lower() if c.isalpha())
    if len(k) < 2:
        k = "".join(c for c in key if c.isdigit())
        L = "".join(c for c in text if c.isdigit())
        if len(k) < 2:
            return False
    return bool(L) and L.count(k) * len(k) >= 0.5 * len(L)

_DEFAULTS = {}      # araç adı → params() varsayılanları + eski davranış değerleri


def _op_values(op, kw):
    """Aracın TAM parametre sözlüğü: varsayılanlar + `legacy_defaults` (kayıtta olmayan
    parametrenin eski davranışı; run() eksik anahtarda onu kullanır) + verilenler."""
    base = _DEFAULTS.get(op.name)
    if base is None:
        base = {prm.name: prm.default for prm in op.params()}
        base.update(getattr(op, "legacy_defaults", None) or {})
        _DEFAULTS[op.name] = base
    vals = dict(base)
    vals.update(kw)
    return vals


def _spec_record(op, kw, cache=None, extra=None):
    """Adımın kayıt sözlüğü {"op", "values"}. `cache` (arama başına bir sözlük) verilirse aynı
    araç + aynı parametreler için AYNI sözlük döner: yüz binlerce düğümlü aramada adım başına
    TAM parametre sözlüğü kopyası tutulmaz (bellek). Kayıt bu yüzden salt-okunurdur; tüketici
    değiştirecekse (ör. reçete düğümüne alırken) `dict(rec["values"])` ile kopyalamalı.

    extra: kayda eklenen bilgi alanları (ör. anahtarlı adımda `key_origin` = kullanıcının
    anahtarı, `derive` = 'raw'|'md5'|'sha256'|'sha256hex'). Bunlar reçete kaydına girmez:
    tüketiciler yalnız "op" ve "values" alanlarını kullanır."""
    k = None
    if cache is not None:
        try:
            k = (op.name, tuple(kw.items()), tuple(extra.items()) if extra else None)
            hit = cache.get(k)
        except TypeError:           # hash'lenemeyen parametre değeri: paylaşımsız
            k = hit = None
        if hit is not None:
            return hit
    rec = {"op": op.name, "values": _op_values(op, kw)}
    if extra:
        rec.update(extra)
    if k is not None:
        cache[k] = rec
    return rec


class _Pending:
    """Doğrulanmamış adım kaydı: aday listesi kesinleşince bir kez çalıştırılıp denetlenir."""
    __slots__ = ("op", "rec", "src")

    def __init__(self, op, rec, src):
        self.op, self.rec, self.src = op, rec, src


def _make_step(name, params, out, spec, src, cache=None):
    """Adım demeti. spec = (araç, verilen parametreler, kesin mi[, ek alanlar]) ya da None
    (üçlü kalır).

    Kesin kayıt (araç aynı parametrelerle zaten çalıştırıldı) doğrudan kayıt sözlüğü olur;
    ötekiler `_resolve_specs` ile doğrulanır. cache ve ek alanlar: bkz. `_spec_record`."""
    if spec is None:
        return (name, params, out)
    op, kw, exact = spec[:3]
    rec = _spec_record(op, kw, cache, spec[3] if len(spec) > 3 else None)
    if exact:
        return (name, params, out, rec)
    return (name, params, out, _Pending(op, rec, src))


def _resolve_specs(ranked):
    """Aday listelerindeki doğrulanmamış kayıtları çözer: araç kayıtlı sonucu birebir veriyorsa
    kayıt sözlüğü, vermiyorsa adım üçlü kalır. Ortak adımlar (zincir önekleri) bir kez denetlenir."""
    # id(eski adım) → yeni adım; eski adımları `ranked` canlı tutar (id yeniden kullanılmaz)
    memo = {}

    def fix(step):
        if len(step) < 4 or not isinstance(step[3], _Pending):
            return step
        new = memo.get(id(step))
        if new is None:
            pend = step[3]
            try:
                ok = pend.op.run(pend.src, pend.rec["values"]) == step[2]
            except Exception:
                ok = False
            new = (step[0], step[1], step[2], pend.rec) if ok else tuple(step[:3])
            memo[id(step)] = new
        return new

    return [(sc, [fix(st) for st in steps]) for sc, steps in ranked]


_DECODER_OPS = None
_BLOCK_NAME = "Blok çıkar (bilinen biçim)"


def _dec_block(t):
    """Metnin içindeki ilk bilinen biçimde blok (Tam Brute-Force 'Gömülü bloklar' ailesi)."""
    from .signatures import next_stage_blocks
    blocks = next_stage_blocks(t)
    if not blocks:
        return None
    # tek çıktı verilebildiği için şifreli blok (sonraki parola aşaması) öncelikli
    enc = [b for b in blocks if b["kind"] == "encrypted"]
    return (enc or blocks)[0]["text"].strip()


def _decoder_ops():
    """Çözücü işlevi (kaydırmalılarda adı) → (araç, sabit parametreler)."""
    global _DECODER_OPS
    if _DECODER_OPS is None:
        from .encoding import (Base64Op, Base32Op, Base16Op, Ascii85Op, Base58Op, BinaryOp,
                               OctalOp, DecimalOp, ROT13Op, URLOp)
        from .classical import AtbashOp, CaesarOp
        D = {"direction": "Decode"}
        a85 = Ascii85Op()
        from .signatures import ExtractBlockOp
        ops = {
            _dec_block: None,       # aşağıda: ExtractBlockOp blok sırasına göre (bkz. _decoder_spec)
            _dec_b64: (Base64Op(), dict(D, urlsafe=False)),
            _dec_b64url: (Base64Op(), dict(D, urlsafe=True)),
            _dec_b32: (Base32Op(), D),
            _dec_hex: (Base16Op(), dict(D, delim="")),
            _dec_b58: (Base58Op(), D),
            _dec_a85: (a85, dict(D, variant="ASCII85")),
            _dec_b85: (a85, dict(D, variant="Base85 (b85)")),
            _dec_b45: (Base45Op(), D),
            _bin_decode: (BinaryOp(), dict(D, delim=" ")),
            _oct_decode: (OctalOp(), dict(D, delim=" ")),
            _dec_decode: (DecimalOp(), dict(D, delim=" ")),
            _dec_morse: (MorseOp(), D),
            _dec_a1z26: (A1Z26Op(), dict(D, delim=" ")),
            _dec_letter_bigint: (LetterBigIntOp(), {"alphabet": "oabcdefghi", "endian": "big",
                                                    "byte_fmt": "UTF-8"}),
            _dec_ab_binary: (ABBinaryOp(), {"direction": "Decode (a/b→metin)", "zero": "a",
                                            "one": "b", "bits": 8, "ignore_case": True}),
            "ROT13": (ROT13Op(), {}),
            "Atbash": (AtbashOp(), {}),
            _CAESAR_NAME: (CaesarOp(), D),
            "URL kodlama": (URLOp(), dict(D, plus=False)),
        }
        ops[_dec_block] = (ExtractBlockOp(), {"index": 1})
        _DECODER_OPS = ops          # tek atamayla: başka iş parçacığı yarım tablo görmez
    return _DECODER_OPS


def _decoder_spec(name, fn, src, out):
    """Bir çözücü adımının (doğrulanacak) kaydı: (araç, parametreler, False) ya da None."""
    ops = _decoder_ops()
    hit = ops.get(name) if (name in _SHIFTS or fn is None) else ops.get(fn)
    if hit is None:
        return None
    op, kw = hit
    if fn is _dec_block:
        from .signatures import next_stage_blocks
        for i, b in enumerate(next_stage_blocks(src), 1):
            if b["text"].strip() == out:
                kw = {"index": i}
                break
    if name == _CAESAR_NAME:
        kw = dict(kw, shift=_caesar_shift_of(src, out))
    return (op, kw, False)


class AutoAnalyzeOp(Operation):
    name = "★ Otomatik analiz (Magic)"
    category = "Analiz"
    description = ("Girdiyi kodlama çözücülerinden geçirir ve her dalı (ara sonuç iyi "
                   "görünmese bile) sonraki adımda genişletir — derinlik 1–20. Kaydırmalı "
                   "şifreler (ROT13/Atbash/Caesar) ilk katmanda ve her zincirin son adımı "
                   "olarak denenir. Anahtarlı şifreler genel anahtarla (ve işaretli Pano "
                   "anahtarlarıyla) girdiye ve en umut verici birkaç ara sonuca hafifçe denenir; "
                   "tam arama Tam Brute-Force penceresindedir. Bir adayın puanına ya da satır "
                   "sonundaki «akış ›» işaretine tıklayınca tüm akış açılır.")

    def params(self):
        return [Param("depth", "Zincir derinliği (1–20)", "int", default=3,
                      minimum=1, maximum=20,
                      help="Her katmanda kodlama çözücüleri denenir ve her dal (iyi/kötü ayırt "
                           "etmeksizin) bir sonraki katmanda genişletilir. Kaydırmalı şifreler "
                           "(ROT13/Atbash/Caesar) ilk katmanda tam, sonraki katmanlarda yalnız "
                           "zincirin son adımı olarak denenir. İyi sonuç 20. adımda çıkabilir. "
                           "Yüksek derinlik yavaş olabilir (zaman bütçeli)."),
                Param("key", "Anahtar (genel anahtarla bağlı)", "text", default="", role="key",
                      help="Anahtarlı şifreler (Vigenère, Beaufort, Autokey, Playfair, Bifid, "
                           "Gronsfeld, XOR, AES, OpenSSL) bu anahtarla girdiye ve en umut verici "
                           "birkaç ara sonuca hafifçe denenir. Genel anahtar açıksa ona bağlıdır. "
                           "Tam arama Tam Brute-Force penceresindedir."),
                Param("key_sources", "Anahtarlı katman", "choice", default=KEY_SOURCES_PINNED,
                      choices=[KEY_SOURCES_OFF, KEY_SOURCES_FIELD, KEY_SOURCES_PINNED],
                      help="Kapalı: anahtarlı şifre denenmez. Yalnız anahtar alanı: yalnız "
                           "yukarıdaki anahtar (ya da genel anahtar). Anahtar + işaretli Pano: "
                           "ayrıca Pano'da 'anahtar adayı' işaretli maddeler (bunlar kayda "
                           "girmez; o anki Pano'ya göre çalışır)."),
                Param("time_budget", "Süre sınırı (sn)", "float", default=3.0, minimum=0.5,
                      maximum=60.0, advanced=True,
                      help="Aramanın en çok süresi. Dolarsa o ana kadar bulunanlar gösterilir ve "
                           "profil durma nedenini yazar; şeritteki '2× artır' ile büyütülebilir."),
                Param("max_nodes", "Düğüm bütçesi", "int", default=20000, minimum=1000,
                      maximum=1000000, advanced=True,
                      help="Denenecek en çok adım sayısı. Süre sınırından bağımsızdır; hangisi "
                           "önce dolarsa arama orada durur."),
                Param("leaf_nodes", "Uç adım düğüm sayısı", "int", default=40, minimum=1,
                      maximum=500, advanced=True,
                      help="Uç adımların (Ters çevir, Affine, tek bayt XOR, Rail Fence, Scytale, "
                           "Spiral, İkili dizi) uygulandığı en umut verici düğüm sayısı."),
                Param("leaf_k", "Uç adım varyant sayısı (k)", "int", default=2, minimum=1,
                      maximum=10, advanced=True,
                      help="Her uç adım ailesinden tutulan en iyi varyant sayısı. Tam tarama "
                           "Tam Brute-Force'tadır."),
                Param("top_n", "Anahtarlı katman düğüm sayısı", "int", default=3, minimum=1,
                      maximum=20, advanced=True,
                      help="Anahtarlı şifrelerin girdiye ek olarak denendiği en umut verici "
                           "ara sonuç sayısı."),
                Param("deep_steps", "Derin (uç) adımlar", "bool", default=True, advanced=True,
                      help="Kapalıyken uç adımlar denenmez (daha hızlı, daha az aday).")]

    #: Arayüz bu aracı arka plan iş parçacığında çalıştırır (gui/magic_worker.py).
    background = True
    #: Arayüz etkin değerlere işaretli Pano anahtarlarını geçici `_pinned_keys` olarak ekler
    #: (yalnız kopyaya; kalıcılığa ve reçete kaydına girmez).
    accepts_pinned_keys = True
    #: Kayıtta olmayan parametrelerin eski davranışı (v1.29 kaydı: anahtar yok).
    #: `key_sources` bilinçli olarak burada YOK: tek-araç modunda eski kayıt yeni varsayılanı
    #: ('Anahtar + işaretli Pano') alır; reçete düğümlerinde bkz. node_legacy_defaults.
    legacy_defaults = {"key": "", "time_budget": 3.0, "max_nodes": 20000, "leaf_nodes": 40,
                       "leaf_k": 2, "top_n": 3, "deep_steps": True}
    #: Reçete DÜĞÜMÜ kaydında olmayan parametreler: eski düğümde Pano kanalı kapalı kalır.
    node_legacy_defaults = {"key": "", "key_sources": KEY_SOURCES_FIELD}

    def run(self, data, p):
        return self._format(self._analyze(data, p))

    def rich(self, data, p, should_stop=None, progress=None):
        """GUI için yapısal sonuç: her aday adım-adım (algoritma, parametre, sonuç).

        should_stop(): True dönerse arama adımlar arasında (uzun Caesar'da adımın içinde de)
        durur ve o ana kadarki sonuç `stats.stop_reason = "user"` ile döner.
        progress(anlık): arama sürerken en çok ~250 ms'de bir çağrılır; anlık görüntü
        {"nodes", "elapsed", "ranked_total", "other_total", "ranked"} (ilk 50 aday, skora göre)."""
        return self._analyze(data, p, should_stop, progress)

    def _analyze(self, data, p, should_stop=None, progress=None):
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
        if MAGIC_SIGNATURES:
            from .signatures import detect as _detect_sig, describe as _describe_sig
            for sig in _detect_sig(s):
                profile.append("Biçim: " + _describe_sig(sig))

        c = Counter(data)
        h = -sum((v / len(data)) * math.log2(v / len(data)) for v in c.values()) + 0.0
        profile.append(f"Shannon entropisi: {h:.3f} bit/karakter (yüksek≈şifreli/sıkıştırılmış)")
        alpha = _fold_upper(only_alpha(data))
        if len(alpha) >= 2:
            cc = Counter(alpha)
            ic = sum(v * (v - 1) for v in cc.values()) / (len(alpha) * (len(alpha) - 1))
            hint = "monoalfabetik/düz metin" if ic > 0.06 else "polialfabetik/rastgele"
            profile.append(f"Index of Coincidence: {ic:.4f} → {hint}")

        best = {}   # metin -> (steps, skor) ; steps = [(algo, parametre, sonuç[, kayıt]), ...]
        other = {}  # okunur ama anlam eşiğinin altında: metin -> (steps, skor)  (v2)
        specs = STEP_SPECS if p.get("specs") is None else bool(p.get("specs"))
        spec_cache = {}     # (araç, parametreler) → ortak kayıt sözlüğü (bkz. _spec_record)
        base_en = _english_score(s)
        v2 = MAGIC_SCORING_V2 if p.get("scoring_v2") is None else bool(p.get("scoring_v2"))
        if v2:
            from .scoring import (meaning as _meaning, lang_score as _lang, magic_rank,
                                  MEANING_MIN, sample as _sample)
            base_lang = _lang(_sample(s))

        meaning_of = {}     # metin → anlam puanı (anahtarlı katman en iyi düğümleri seçer)
        next_stage = {}     # aday metni → [(biçim adı, tür, gereken)] (içindeki sonraki aşama)
        bonus_of = {}       # aday metni → puana gerçekten eklenen sonraki aşama katkısı

        def record_v2(steps, text, is_shift=False, perm=False, rel_base=None):
            """Aday kaydı (v2): anlam puanı ≥ eşik → ranked, okunur ama altında → other.
            Hiçbir okunur aday silinmez; yalnız kaydırmalı şifrenin İngilizce/Türkçe'ye
            dönüşmeyen çıktısı (her harf-metnine uygulanır) aday değildir."""
            if not text or text == s:
                return
            if len(text.strip()) < 3 and len(s) > 8:
                return
            pr = _printable_ratio(text)
            mixed = 0.0
            if (not is_shift and not perm and len(text) >= 100
                    and _binary_share(text) >= 0.1):
                mixed = _mixed_meaning(text)
            if pr < 0.6 and mixed < MEANING_MIN:
                return
            m = max(_meaning(text, perm), mixed)
            meaning_of[text] = m
            if is_shift and m < max(MEANING_MIN, base_lang + 0.05):
                return
            if pr < 0.8 and m < 0.3 and junk_count(text):
                return
            rd = _readable_ratio(_sample(text))
            n = len(steps)
            # Çok kısa metnin kaydırması (ör. 'bhe' → ROT13 'our') tesadüfen sözcük olur:
            # aday sayılır ama `ranked`a değil `other`a girer.
            short_shift = is_shift and sum(c.isalpha() for c in text) < 6
            # Permütasyon çıktısı girdiyle aynı harfleri taşır: ancak dil puanı girdininkinden
            # belirgin iyiyse (+0.10) aday sayılır, yoksa "diğer okunur"a gider
            weak_perm = rel_base is not None and m < max(MEANING_MIN, rel_base + 0.10)
            stage = _next_stage(text) if (MAGIC_SIGNATURES and not is_shift and not perm) else []
            if stage:
                next_stage[text] = stage
            if m >= MEANING_MIN and not short_shift and not weak_perm:
                sc = magic_rank(rd, m, n)
                kinds = {k for _n, k, _g in stage}
                bonus = max((v for k, v in _NEXT_STAGE_BONUS.items() if k in kinds), default=0.0)
                applied = min(1.0, sc + bonus) - sc
                sc += applied
                if applied:
                    bonus_of[text] = applied
                prev = best.get(text)
                if prev is None or sc > prev[1]:
                    best[text] = (steps, sc)
                    other.pop(text, None)
            elif text not in best:
                # az adımlı önde, sonra daha okunur olan (dil puanı ayırt edici değil)
                sc = 0.5 * max(0.0, rd - _OTHER_STEP_PENALTY * (n - 1))
                prev = other.get(text)
                if prev is None or sc > prev[1]:
                    other[text] = (steps, sc)

        def record(steps, text, is_shift=False):
            if v2:
                return record_v2(steps, text, is_shift)
            if not text or text == s:
                return
            # Çöp: girdiye göre çok kısa (1–2 karakterlik) çıktı aday değildir
            if len(text.strip()) < 3 and len(s) > 8:
                return
            en = _english_score(text)
            # Kaydırmalı şifre her harf-metnine uygulanır; yalnız İngilizceye dönüşen sonuç adaydır
            if is_shift and en < max(_EN_MIN, base_en + 0.05):
                return
            pr = _printable_ratio(text)
            if pr < 0.6:
                return
            # Çöp: bozuk çözüm (U+FFFD içeriyor), büyük kısmı okunur değil ve İngilizce de değil.
            # (Çoğu okunur olan — ör. Latin-1/cp1254 kodlu Türkçe — metinler aday kalır.)
            if pr < 0.8 and en < 0.3 and junk_count(text):
                return
            sc = max(0.0, pr * 0.5 + en * 0.5 - _STEP_PENALTY * (len(steps) - 1))
            prev = best.get(text)
            if prev is None or sc > prev[1]:
                best[text] = (steps, sc)

        depth = max(1, min(20, int(p["depth"])))
        # Arayüzde olmayan ayarlar (varsayılanlarıyla çalışır): düğüm ve süre bütçesi.
        # time_budget=None: süre sınırı yok (tekrarlanabilir kip; iç API, bench ve testler).
        # time_budget<=0: bütçe baştan dolu (yalnız ilk tur bile taranmaz).
        max_nodes = int(p.get("max_nodes", 20000))
        tb = p.get("time_budget", 3.0)
        time_budget = None if tb is None else float(tb)
        # Anahtar havuzu (hafif anahtarlı katman): önce alan/genel anahtar, sonra işaretli Pano
        # anahtarları (pano sırasıyla); sırayı koruyan tekilleştirme. Sayıya sınır yok, kapsamı
        # bütçe belirler. Çıktılar havuza terfi ettirilmez (o, Tam Brute-Force'un işidir).
        sources = str(p.get("key_sources", KEY_SOURCES_PINNED))
        pool = []               # (anahtar, kaynak, etiket)
        skipped_keys = 0
        combo_trunc = False
        if v2 and MAGIC_KEYED and sources != KEY_SOURCES_OFF:
            k0 = str(p.get("key") or "")
            if k0.strip():
                src0 = "global" if p.get("_key_source") == "global" else "field"
                pool.append((k0, src0, "genel anahtar" if src0 == "global" else "anahtar alanı"))
            if sources == KEY_SOURCES_PINNED:
                for item in p.get("_pinned_keys") or ():
                    try:
                        kt, lab = item
                    except (TypeError, ValueError):
                        kt, lab = item, ""
                    kt = str(kt)
                    if junk_count(kt) > 0.05 * len(kt) or _printable_ratio(kt) < 0.9:
                        skipped_keys += 1   # bozuk karakterli (okunmaz) madde anahtar sayılmaz
                        continue
                    if kt.strip() and all(kt != q[0] for q in pool):
                        pool.append((kt, "pinned", str(lab) or "Pano"))
            if KEY_COMBOS and len(pool) >= 2:
                combos, combo_trunc = _key_combos(list(pool), KEY_COMBO_MAX_MAGIC)
                pool.extend(combos)
        top_n = max(1, int(p.get("top_n", 3)))
        # Süre bütçesi aramayı kapsar; girdi profili (480 KB'ta yarım saniyeyi bulabilir) dışarıda.
        t0 = time.monotonic()
        # Anahtar varsa genişletme bütçenin %60'ını kullanır, kalanı anahtarlı katmanındır
        leafy = v2 and MAGIC_LEAF_STEPS and p.get("deep_steps", True) is not False
        expand_budget = (None if time_budget is None else
                         (time_budget * 0.6 if (pool or leafy) and time_budget > 0 else time_budget))
        stop_reason = "done"
        last_progress = t0

        def snapshot():
            ranked_now = sorted([(sc, st) for _t, (st, sc) in best.items()],
                                key=lambda x: (-x[0], len(x[1])))
            return {"nodes": nodes, "elapsed": time.monotonic() - t0,
                    "ranked_total": len(ranked_now), "other_total": len(other),
                    "ranked": ranked_now[:50]}

        def poll_stop():
            """Uzun adımların içinde yoklanan durdurma (yalnız kullanıcı)."""
            return bool(should_stop and should_stop())

        # Permütasyon araması: her katmanda çözücüler, her dal (iyi/kötü ayırt
        # etmeksizin) genişletilir. Kaydırmalı şifreler (ROT13/Atbash/Caesar) 1. katmanda
        # tam (sonuçları genişletilir), derin katmanlarda yalnız UÇ ADIM olarak denenir:
        # sonuç kaydedilir ama genişletilmez (Base64 → ROT13 gibi zincirler bulunur,
        # dallanma patlamaz). Yalnız geçersiz/önceden görülen metinler elenir;
        # düğüm/zaman bütçesiyle sınırlı.
        # 1. katman aynı zamanda "İlk tur" dökümüdür (sweep): her çözücü girdiye yalnız BİR
        # kez uygulanır, sonucu (uygulanamasa da) listelenir ve bütçe bu turu da kapsar.
        nodes = 0
        truncated = False
        seen = {s}
        sweep = []
        frontier = [([], s)]  # (steps, text)
        expanded = []         # genişletilen düğümler (adımlar, metin) — anahtarlı katman adayları
        cheap_on = v2 and MAGIC_CHEAP_STEPS and p.get("cheap_steps", True) is not False
        cheap_tried = 0
        best_first = v2 and MAGIC_BEST_FIRST and p.get("best_first", True) is not False
        queue_left = 0
        for _level in range(depth):
            nxt = []
            if best_first and _level > 0 and len(frontier) > 1:
                # Katman içi öncelik: anlamlı ya da kodlanmış görünen ara sonuç önce açılır
                frontier.sort(key=lambda st_t: -(0.5 * meaning_of.get(st_t[1], 0.0)
                                                 + 0.5 * encodedness(st_t[1])))
            for fi, (steps, text) in enumerate(frontier):
                if not text:
                    continue
                for name, fn in DECODERS:
                    now = time.monotonic()
                    if should_stop and should_stop():
                        stop_reason = "user"
                    elif nodes >= max_nodes:
                        stop_reason = "nodes"
                    elif expand_budget is not None and (now - t0) > expand_budget:
                        stop_reason = "time"
                    if stop_reason != "done":
                        truncated = True
                        break
                    if progress and now - last_progress >= 0.25:
                        last_progress = now
                        progress(snapshot())
                    nodes += 1
                    if fn is _dec_caesar:     # uzun metinde kaydırmalar arasında durdurma yoklanır
                        t2 = _try_text(lambda text=text: _dec_caesar(text, poll_stop))
                        if t2 is not None and poll_stop():
                            stop_reason, truncated = "user", True
                            break
                    else:
                        t2 = _try_text(lambda fn=fn, text=text: fn(text))
                    params = _step_params(name, fn, text, t2)
                    if _level == 0:
                        sweep.append((_labeled(name, params), t2))
                    if t2 is None or t2 in seen:
                        continue
                    is_shift = name in _SHIFTS
                    spec = _decoder_spec(name, fn, text, t2) if specs else None
                    nsteps = steps + [_make_step(name, params, t2, spec, text, spec_cache)]
                    record(nsteps, t2, is_shift=is_shift)
                    if is_shift and _level > 0:
                        continue        # uç adım: genişletilmez (seen'e de girmez)
                    seen.add(t2)
                    nxt.append((nsteps, t2))
                    expanded.append((nsteps, t2))
                if truncated:
                    queue_left = len(frontier) - fi + len(nxt)
                    break
                if cheap_on:
                    for name, params, t2, spec in _magic_cheap(text):
                        if should_stop and should_stop():
                            stop_reason = "user"
                        elif nodes >= max_nodes:
                            stop_reason = "nodes"
                        elif expand_budget is not None and (time.monotonic() - t0) > expand_budget:
                            stop_reason = "time"
                        if stop_reason != "done":
                            truncated = True
                            break
                        nodes += 1
                        cheap_tried += 1
                        if t2 in seen:
                            continue
                        nsteps = steps + [_make_step(name, params, t2, spec if specs else None,
                                                     text, spec_cache)]
                        record(nsteps, t2)
                        seen.add(t2)
                        nxt.append((nsteps, t2))
                        expanded.append((nsteps, t2))
                    if truncated:
                        queue_left = len(frontier) - fi + len(nxt)
                        break
            frontier = nxt
            if not frontier or truncated:
                break
        if "%" in s:
            t = _try_text(lambda: decode_lossless(urllib.parse.unquote_to_bytes(s)))
            if t and t not in seen:
                spec = _decoder_spec("URL kodlama", None, s, t) if specs else None
                record([_make_step("URL kodlama", "—", t, spec, s, spec_cache)], t)
        if cheap_on:
            profile.append(f"Ek adımlar (URL/HTML/QP, sıkıştırma, Base36/62): {cheap_tried} uygulandı")
        leaf_on = v2 and MAGIC_LEAF_STEPS and p.get("deep_steps", True) is not False
        leaf_done = 0
        if leaf_on and stop_reason == "done":
            leaf_n = max(1, int(p.get("leaf_nodes", 40)))
            leaf_k = max(1, int(p.get("leaf_k", 2)))
            # Zaten anlamlı (ADAYLAR'a giren) düğümde uç adım denenmez: düz metnin permütasyonları
            # yalnız "diğer" listesini doldurur
            cand_nodes = sorted((n for n in expanded if n[0][-1][0] not in _SHIFTS
                                 and meaning_of.get(n[1], 0.0) < MEANING_MIN),
                                key=lambda st_t: (-meaning_of.get(st_t[1], 0.0), len(st_t[0])))
            leaf_budget = None if time_budget is None else (
                time_budget * (0.8 if pool else 1.0))
            for steps0, text0 in [([], s)] + cand_nodes[:leaf_n - 1]:
                now = time.monotonic()
                if should_stop and should_stop():
                    stop_reason = "user"
                elif nodes >= max_nodes:
                    stop_reason = "nodes"
                elif leaf_budget is not None and (now - t0) > leaf_budget:
                    stop_reason = "time" if not pool else stop_reason
                    break
                if stop_reason != "done":
                    break
                if progress and now - last_progress >= 0.25:
                    last_progress = now
                    progress(snapshot())
                leaf_done += 1
                base_l = _lang(_sample(text0))
                for name, params, r, spec, perm in _magic_leaf(text0, leaf_k, poll_stop):
                    nodes += 1
                    if r in seen:
                        continue
                    lstep = _make_step(name, params, r, spec if specs else None, text0, spec_cache)
                    # Kısa çıktı (< 12 harf) uç adımlarda tesadüfen sözcük olur ('tac' → 'cat'):
                    # aday sayılır ama yalnız "diğer okunur"a girer (rel_base=1 → zayıf)
                    short = sum(c.isalpha() for c in r) < 12
                    record_v2(steps0 + [lstep], r, perm=perm,
                              rel_base=1.0 if short else (base_l if perm else None))
            if stop_reason != "done":
                truncated = True
            profile.append(f"Uç adımlar: en iyi {int(p.get('leaf_k', 2))} varyant · "
                           f"{leaf_done} düğüm")
        key_pairs = [0, 0]      # [denenen, planlanan] anahtar × düğüm

        def _sym_budget():
            if should_stop and should_stop():
                return False
            return time_budget is None or (time.monotonic() - t0) <= time_budget * 1.5

        def _symbol_stage(r, ksteps, nodes):
            """İşaret/ham bayt bloğu (v1.36): harfleri başka bir kod sayfasına (EBCDIC) yazılmış
            gibi görünen blok çıkarılır, Windows-1252 → EBCDIC dönüşümüyle YALNIZ harf veren kod
            sayfası bulunur; harfler aday olur ve anahtar havuzuyla (Beaufort, Vigenère…) bir kez
            daha denenir. Metnin tamamı blok ise çıkarma adımı yoktur."""
            if not MAGIC_SIGNATURES or not r:
                return nodes
            from .signatures import _SYMBOL_RUN_RE
            if not _SYMBOL_RUN_RE.search(r):        # ucuz ön eleme: blok yoksa imza taraması yok
                return nodes
            from .signatures import next_stage_blocks, detect as _det
            from .codepage import ebcdic_letters, CODEPAGES
            blk_op, tc_op = _cheap_ops()["blk"], _cheap_ops()["tc"]
            names = {v: k for k, v in CODEPAGES.items()}
            rs = r.strip()
            whole = [sg for sg in _det(r) if sg["id"] == "symblock" and sg["text"].strip() == rs]
            items = ([(0, whole[0])] if whole else
                     [(bi, sg) for bi, sg in enumerate(next_stage_blocks(r), 1) if sg["id"] == "symblock"])
            for bi, sig in items:
                # metnin tamamıysa dönüşüm metnin KENDİSİNE uygulanır (reçete aynı girdiyle
                # yeniden oynatılınca aynı sonucu versin); yoksa Blok çıkar'ın verdiği blok
                btxt = r if not bi else sig["text"].strip()
                found = ebcdic_letters(btxt)
                if not found:
                    continue
                cp, letters = found
                steps1 = list(ksteps)
                if bi:
                    steps1.append(_make_step(blk_op.name, f"blok={bi}, biçim={sig['name']}", btxt,
                                             (blk_op, {"index": bi}, True) if specs else None, r,
                                             spec_cache))
                tkw = {"src": "Windows-1252 (Batı)", "dst": names.get(cp, cp)}
                steps1.append(_make_step(tc_op.name, f"Windows-1252 → {tkw['dst']}", letters,
                                         (tc_op, tkw, True) if specs else None, btxt, spec_cache))
                record(steps1, letters)
                nodes += 2
                lforms = _byte_forms(letters)
                for key2, ksrc2, klab2 in [q for q in pool if q[1] != "combo"]:
                    if not _sym_budget() or nodes >= max_nodes:
                        return nodes
                    for nm2, params2, r3, spec2 in _keyed_candidates(
                            letters, key2, _KeyedCtx(), MAGIC_KEYED_FAMILIES, lforms, poll_stop,
                            origin=True):
                        nodes += 1
                        if not r3 or r3 == letters or r3 in seen or _key_echo(r3, key2):
                            continue
                        if spec2 is not None:
                            spec2 = (spec2[0], spec2[1], spec2[2],
                                     dict(spec2[3] or {}, key_source=ksrc2, key_label=klab2))
                        if not specs:
                            spec2 = None
                        record(steps1 + [_make_step(nm2, params2, r3, spec2, letters, spec_cache)], r3)
            return nodes

        nodes = _symbol_stage(s, [], nodes)
        if pool:
            # Kök + anlam puanı en yüksek top_n genişletilmiş düğüm (eşitlikte az adımlı).
            # Kaydırma çıktıları aday değildir: kaydırma + anahtarlı harf şifresi, başka anahtarlı
            # aynı şifreye denktir ve düşük puanlı çöp kaydırmalar gerçek ara sonucu iterdi.
            ranked_nodes = sorted((n for n in expanded if n[0][-1][0] not in _SHIFTS),
                                  key=lambda st_t: (-meaning_of.get(st_t[1], 0.0), len(st_t[0])))
            targets = [([], s)]
            if MAGIC_SIGNATURES:
                from .signatures import detect as _detect_sig
                enc_nodes = [n for n in expanded
                             if any(sg["kind"] == "encrypted" for sg in _detect_sig(n[1]))]
                targets += enc_nodes
            targets += [n for n in ranked_nodes if n not in targets][:top_n]
            key_pairs[1] = len(targets) * len(pool)
            ctx = _KeyedCtx()
            after = [(n, f) for n, f in DECODERS if n in _MAGIC_AFTER_KEYED]
            poll_long = poll_stop

            def budget_left():
                nonlocal stop_reason
                if stop_reason == "user":
                    return False
                if should_stop and should_stop():
                    stop_reason = "user"
                    return False
                if nodes >= max_nodes:
                    stop_reason = "nodes"
                    return False
                if time_budget is not None and (time.monotonic() - t0) > time_budget:
                    stop_reason = "time"
                    return False
                return True

            def _nested_keyed(r, ksteps, nodes):
                """Çözülen katmanın İÇİNDEKİ şifreli blok (ör. iletinin sonundaki sonraki
                'U2FsdGVkX1…'): blok çıkarılır ve anahtar havuzu bir kez daha denenir. Zincir
                'anahtarlı → Blok çıkar → anahtarlı' ile sınırlıdır (daha derini Tam Brute-Force)."""
                from .signatures import next_stage_blocks, ExtractBlockOp
                blk_op = _cheap_ops()["blk"]
                nodes = _symbol_stage(r, ksteps, nodes)
                for bi, sig in enumerate(next_stage_blocks(r), 1):
                    if sig["kind"] != "encrypted":
                        continue
                    btxt = sig["text"].strip()
                    bkw = {"index": bi}
                    bstep = _make_step(blk_op.name, f"blok={bi}, biçim={sig['name']}", btxt,
                                       (blk_op, bkw, True) if specs else None, r, spec_cache)
                    bsteps = ksteps + [bstep]
                    record(bsteps, btxt)
                    bforms = _byte_forms(btxt)
                    for key2, ksrc2, klab2 in pool:
                        if not budget_left() or nodes >= max_nodes:
                            return nodes
                        for nm2, params2, r3, spec2 in _keyed_candidates(
                                btxt, key2, ctx, MAGIC_KEYED_FAMILIES, bforms, poll_long, origin=True):
                            nodes += 1
                            if not r3 or r3 == btxt or r3 in seen or _key_echo(r3, key2):
                                continue
                            if (junk_count(r3) > 0.05 * len(r3)
                                    and _mixed_meaning(r3) < MEANING_MIN):
                                continue
                            if spec2 is not None:
                                spec2 = (spec2[0], spec2[1], spec2[2],
                                         dict(spec2[3] or {}, key_source=ksrc2, key_label=klab2))
                            if not specs:
                                spec2 = None
                            record(bsteps + [_make_step(nm2, params2, r3, spec2, btxt, spec_cache)], r3)
                return nodes

            # Önce bütün hedefler tek anahtarlarla, sonra birleşik anahtarlarla (KEY_COMBOS):
            # birleşiklerin karesel sayısı, derindeki hedeflerin tek anahtarlarını bütçeden yemesin
            key_passes = [[q for q in pool if q[1] != "combo"], [q for q in pool if q[1] == "combo"]]
            for pass_keys in key_passes:
                if not pass_keys:
                    continue
                for steps0, text0 in targets:
                    forms = _byte_forms(text0)
                    for key, ksrc, klab in pass_keys:
                        if not budget_left():
                            break
                        if key == text0:
                            continue
                        if progress and time.monotonic() - last_progress >= 0.25:
                            last_progress = time.monotonic()
                            progress(snapshot())
                        key_pairs[0] += 1
                        for nm, params, r, spec in _keyed_candidates(text0, key, ctx,
                                                                     MAGIC_KEYED_FAMILIES, forms,
                                                                     poll_long, origin=True):
                            nodes += 1
                            if not r or r == text0 or r in seen or _key_echo(r, key):
                                continue
                            if junk_count(r) > 0.05 * len(r) and _mixed_meaning(r) < MEANING_MIN:
                                continue        # yanlış anahtarın bozuk bayt çıktısı
                            if spec is not None:
                                spec = (spec[0], spec[1], spec[2],
                                        dict(spec[3] or {}, key_source=ksrc, key_label=klab))
                            if not specs:
                                spec = None
                            kstep = _make_step(nm, params, r, spec, text0, spec_cache)
                            ksteps = steps0 + [kstep]
                            record(ksteps, r)
                            if MAGIC_SIGNATURES and len(steps0) < 4:
                                nodes = _nested_keyed(r, ksteps, nodes)
                            # Anahtarlı çıktıdan sonra yalnız ucuz çözücülerden bir tur (art arda iki
                            # anahtarlı adım yok; çift anahtarlı zincirler Tam Brute-Force'tadır)
                            if _printable_ratio(r) < 0.6:
                                continue
                            for an, afn in after:
                                nodes += 1
                                r2 = _try_text(lambda afn=afn, r=r: afn(r))
                                if not r2 or r2 == r or _key_echo(r2, key):
                                    continue
                                # bozuk bayt (U+FFFD) ağırlıklı çözüm aday değildir: yanlış anahtarın
                                # çıktısını Base64/Hex diye çözmek çoğu zaman böyle çöp verir
                                if junk_count(r2) > 0.05 * len(r2):
                                    continue
                                p2 = _step_params(an, afn, r, r2)
                                sp2 = _decoder_spec(an, afn, r, r2) if specs else None
                                record(ksteps + [_make_step(an, p2, r2, sp2, r, spec_cache)], r2)
                    else:
                        continue
                    break
                if not budget_left():
                    break
            if stop_reason != "done":
                truncated = True
            n_glob = sum(1 for q in pool if q[1] in ("global", "field"))
            n_pin = sum(1 for q in pool if q[1] == "pinned")
            n_combo = len(pool) - n_glob - n_pin
            profile.append(f"Anahtarlar: {len(pool)} (genel/alan {n_glob} + Pano {n_pin}"
                           + (f" + birleşik {n_combo}" if n_combo else "")
                           + f") · anahtar×düğüm {key_pairs[0]}/{key_pairs[1]}")
            if combo_trunc:
                profile.append(f"İpucu birleştirme: üretim tavanına ({KEY_COMBO_MAX_MAGIC}) "
                               "takıldı; daha uzun dizilişler denenmedi (Tam Brute-Force daha "
                               "geniş dener).")
            if n_pin:
                profile.append("Pano anahtarları kullanıldı (kayda girmez)")
        if skipped_keys:
            profile.append(f"Pano: okunmaz karakterli {skipped_keys} madde anahtar olarak denenmedi")
        if stop_reason == "user":
            profile.append(f"Durduruldu ({nodes} düğüm); sonuçlar o ana kadar bulunanlardır.")
        elif truncated:
            left = f"; kuyrukta {queue_left} düğüm kaldı" if queue_left else ""
            profile.append(f"⚠ Arama bütçesi doldu ({nodes} düğüm){left}; derinlik tam "
                           f"taranamadı — süreyi/derinliği artırabilirsiniz.")

        if next_stage:
            # Sonraki aşaması başka bir adayda zaten çözülmüş ara katman puan katkısını kaybeder:
            # zincirin sonu (daha derin çözüm) ara katmanın önüne geçsin
            inner = {st_[2] for _t, (steps_, _sc) in best.items() for st_ in steps_[:-1]}
            for txt in list(best):
                if txt in inner and bonus_of.get(txt):
                    steps_, sc_ = best[txt]
                    best[txt] = (steps_, max(0.0, sc_ - bonus_of[txt]))
        ranked = sorted([(sc, steps) for _txt, (steps, sc) in best.items()],
                        key=lambda x: (-x[0], len(x[1])))
        other_ranked = sorted([(sc, steps) for _txt, (steps, sc) in other.items()],
                              key=lambda x: (-x[0], len(x[1])))
        if specs:
            ranked = _resolve_specs(ranked)
            other_ranked = _resolve_specs(other_ranked)
        note = (f"Girdi zaten anlamlı metin görünüyor (okunabilirlik %{base_en*100:.0f})."
                if base_en >= 0.5 else "")
        # "brute" ve "top" eski tüketiciler için sabit durur: Magic aday listesini kırpmaz.
        st = {"empty": False, "profile": profile, "note": note,
              "ranked": ranked, "brute": [], "input": s, "sweep": sweep, "top": None,
              "stats": {"nodes": nodes, "stop_reason": stop_reason, "queue_left": queue_left,
                        "keys": [(k, src, lab) for k, src, lab in pool],
                        "key_pairs": tuple(key_pairs)}}
        if v2:
            from .scoring import score_parts as _parts
            st["other"] = other_ranked
            if next_stage:
                st["next_stage"] = {t: v for t, v in next_stage.items()
                                    if t in best or t in other}
            # puan dökümü (yalnız ranked adaylar için; anahtar = son çıktı metni)
            st["score_parts"] = {steps[-1][2]: _parts(steps[-1][2]) for _sc, steps in ranked}
        return st

    @staticmethod
    def _format(st):
        if st.get("empty"):
            return "(girdi boş)"
        out = ["=== GİRDİ PROFİLİ ==="] + st["profile"]
        if st["note"]:
            out += ["", "Not: " + st["note"]]
        out += ["", "=== OLASI ÇÖZÜMLER (skora göre) ==="]
        if not st["ranked"]:
            out.append("(anlamlı bir kod çözme bulunamadı)")
        else:
            nxt = st.get("next_stage") or {}
            for score, steps in st["ranked"]:
                final = steps[-1][2]
                kl = magic_key_label(steps)
                out.append(f"[{score*100:5.1f}%] {_short(final)}"
                           + (f"   [anahtar: {kl}]" if kl else ""))
                if final in nxt:
                    out.append("      ⤷ sonraki aşama: " + next_stage_label(nxt[final]))
                for i, (algo, params, res, *_rest) in enumerate(steps, 1):
                    pstr = f" [{params}]" if params and params != "—" else ""
                    out.append(f"      {i}. {algo}{pstr} → {_short(res)}")
        if st.get("other"):
            out += ["", f"=== DİĞER OKUNUR ÇIKTILAR ({len(st['other'])}) ==="]
            for score, steps in st["other"]:
                out.append(f"[{score*100:5.1f}%] {_short(steps[-1][2])}")
                for i, (algo, params, res, *_rest) in enumerate(steps, 1):
                    pstr = f" [{params}]" if params and params != "—" else ""
                    out.append(f"      {i}. {algo}{pstr} → {_short(res)}")
        if st.get("sweep"):
            ok_n = sum(1 for _n, r in st["sweep"] if r is not None)
            out += ["", f"=== İLK TUR — tüm çözücüler girdiye ({ok_n}/{len(st['sweep'])}) ==="]
            for name, res in st["sweep"]:
                out.append(f"• {name}: {_short(res) if res is not None else '(uygulanamadı)'}")
        return "\n".join(out)


_KEY_SOURCE_LABEL = {"global": "genel anahtar", "field": "anahtar alanı"}


def _key_combos(singles, limit):
    """`singles`: (anahtar, kaynak, etiket) listesi. Her SIRALI altkümeyi (boy ≥ 2) birleştirip
    (birleşik_anahtar, "combo", "kaynakA + kaynakB + …") üretir; artan boyla ilerler, metne göre
    tekilleştirir, en çok `limit` tane döndürür. Dönen: (combolar, tavana_takıldı_mı)."""
    out = []
    seen = {k for k, _s, _l in singles}
    n = len(singles)
    for r in range(2, n + 1):
        for perm in itertools.permutations(singles, r):
            kc = "".join(part[0] for part in perm)
            if kc in seen:
                continue            # kopya: tavan denetiminden önce elenir (yanlış "takıldı" olmasın)
            if len(out) >= limit:
                return out, True    # tavan: ÜRETİLECEK yeni bir birleşik gerçekten atlanıyor
            seen.add(kc)
            where = " + ".join(_key_where(part[1], part[2]) for part in perm)
            out.append((kc, "combo", where))
    return out, False


def _key_where(src, label):
    """Anahtarın kaynağı rozette: 'Pano: not', 'anahtar alanı', 'birleşik: … + …'."""
    if src == "pinned":
        return f"Pano: {label}"
    if src == "combo":
        return f"birleşik: {label}"
    return _KEY_SOURCE_LABEL.get(src, "")


def next_stage_label(stage):
    """'OpenSSL enc / CryptoJS (Salted__) — parola gerekli; gzip' gibi tek satır."""
    parts = []
    for name, kind, needs in stage:
        parts.append(f"{name} — {needs} gerekli" if needs else name)
    return "; ".join(parts)


def magic_key_label(steps):
    """Adaydaki anahtarlı adımların anahtarı ve kaynağı, zincir sırasıyla: 'LEMON (sha256) ·
    Pano: not' — iç içe katmanlarda '→' ile ayrılır. Anahtar TAM yazılır; anahtarlı adım yoksa ''."""
    labels = []
    for step in steps:
        spec = step[3] if len(step) > 3 and isinstance(step[3], dict) else None
        if not spec or not spec.get("key_origin"):
            continue
        key = spec["key_origin"]
        derive = spec.get("derive")
        if derive and derive != "raw":
            key = f"{key} ({derive})"
        where = _key_where(spec.get("key_source"), spec.get("key_label", ""))
        labels.append(f"{key} · {where}" if where else key)
    return " → ".join(labels)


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
    return encode_lossless(text)


def _keybytes(kval, kfmt):
    if kfmt == "Hex":
        return binascii.unhexlify(kval)
    return encode_lossless(kval)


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
    return decode_lossless(pt)


#: Tam Brute-Force'ta açılıp kapatılabilen algoritma aileleri (GUI onay kutuları)
BRUTE_FAMILIES = [
    ("encoding", "Kodlama çözücüleri (Base64/Hex/…)"),
    ("shifts", "Kaydırmalı (ROT13/Atbash/Caesar)"),
    ("spiral", "Spiral kodlama"),
    ("classical", "Anahtarlı klasik (Vigenère/Beaufort/Bifid/Playfair/…)"),
    ("straddling", "Straddling checkerboard"),
    ("xor", "XOR (ham + hash-türetilmiş)"),
    ("aes", "AES (ham/hash anahtar, ECB/CBC)"),
    ("openssl", "OpenSSL AES (sha256hex/ham parola; md5, sha256, PBKDF2)"),
    ("embedded", "Gömülü bloklar (bilinen biçim)"),
]
# v1.38: Transpozisyon, Bayt işlemleri ve isteğe bağlı (varsayılan kapalı) iki aile
from .brute_extra import EXTRA_FAMILIES as _EXTRA_FAMILIES, family_default  # noqa: E402
BRUTE_FAMILIES += _EXTRA_FAMILIES


#: `other` listesinin (İngilizce eşiğini geçemeyen ama okunur çıktılar) bellek üst sınırı.
#: Yalnız bu listeyi sınırlar; aramayı kesmez (dolunca sonuçta other_truncated=True).
_MAX_OTHER = 200_000

_HEX_BODY_RE = re.compile(r"(?:[0-9a-fA-F]{2})+")
_B64_BODY_RE = re.compile(r"[A-Za-z0-9+/]+={0,2}")


def _byte_forms(text):
    """Metnin geçerli BAYT yorumları: [(format, temizlenmiş gövde)] — Hex ve/veya Base64."""
    body = re.sub(r"\s", "", text)
    out = []
    if len(body) >= 4:
        if _HEX_BODY_RE.fullmatch(body):
            out.append(("Hex", body))
        core = body.rstrip("=")
        if len(core) % 4 != 1 and _B64_BODY_RE.fullmatch(body):
            out.append(("Base64", _pad64(core)))
    return out


def _divisors(n):
    """n'nin 2 ≤ d ≤ n/2 aralığındaki bölenleri (artan sırada)."""
    small, large = [], []
    d = 2
    while d * d <= n:
        if n % d == 0:
            small.append(d)
            if d != n // d:
                large.append(n // d)
        d += 1
    return small + large[::-1]


#: Otomatik analizin (Magic) hafif anahtarlı katmanında denenen aileler (bkz. _keyed_candidates).
#: Tam Brute-Force bunun yerine GUI onay kutularındaki tüm aileleri (families=None) dener.
#: v1.36.1: Straddling checkerboard da (yalnız rakam girdide çalışır; 90 boş sütun ikilisi ucuzdur)
MAGIC_KEYED_FAMILIES = frozenset({"classical_light", "straddling", "xor", "aes", "openssl"})


class _KeyedCtx:
    """Anahtarlı aday üreticisinin bağlamı.

    Araç örnekleri arama başına YENİ kurulur (iş parçacıkları arasında paylaşılmaz); `on(aile)`
    ailenin açık olup olmadığını söyler (Tam Brute-Force onay kutuları); `digests(anahtar)`
    hash-türetilmiş anahtarları anahtar başına bir kez hesaplar."""

    def __init__(self, on=None):
        from .classical import (VigenereOp, BeaufortOp, AutokeyOp, GronsfeldOp, BifidOp,
                                 PlayfairOp, FourSquareOp, ColumnarOp, ADFGVXOp, SubstitutionOp,
                                 StraddlingCheckerboardOp)
        from .bitwise import XOROp
        try:
            from .modern import AESOp, OpenSSLAESOp, _HAVE
            osl = OpenSSLAESOp() if _HAVE else None
        except Exception:
            AESOp, OpenSSLAESOp, _HAVE, osl = None, None, False, None
        self.on = on if on is not None else (lambda _k: True)
        self.have_aes = _HAVE
        self.osl = osl
        self.aes_ivp = AESOp is not None and any(p.name == "iv_prefix" for p in AESOp().params())
        self.vig, self.bea, self.aut, self.gro = VigenereOp(), BeaufortOp(), AutokeyOp(), GronsfeldOp()
        self.aes = AESOp() if AESOp is not None else None
        self.bif, self.pla, self.fsq = BifidOp(), PlayfairOp(), FourSquareOp()
        self.col, self.adf, self.sub, self.xor = ColumnarOp(), ADFGVXOp(), SubstitutionOp(), XOROp()
        self.scb = StraddlingCheckerboardOp()
        self._digs = {}

    def digests(self, key):
        """Hash-türetilmiş anahtarlar (hex) — anahtar başına bir kez hesaplanır."""
        d = self._digs.get(key)
        if d is None:
            kb = encode_lossless(key.encode("utf-8", "replace").decode("utf-8"))
            d = self._digs[key] = {"md5": hashlib.md5(kb).hexdigest(),
                                   "sha256": hashlib.sha256(kb).hexdigest()}
        return d


#: Straddling checkerboard'ın denenen boş sütun ikilileri: yaygın üçü önce, sonra kalan 87'si
_SCB_COMMON = ((2, 6), (0, 9), (3, 7))
_SCB_BLANK_PAIRS = _SCB_COMMON + tuple((a, b) for a in range(10) for b in range(10)
                                       if a != b and (a, b) not in _SCB_COMMON)


def _keyed_candidates(text, key, ctx, families=None, forms=(), poll=None, origin=False):
    """Bir metne bir anahtarla uygulanabilecek anahtarlı şifreler.

    (ad, parametre metni, sonuç, kayıt) dörtlüleri; kayıt = (araç, parametreler, kesin mi, ek)
    ya da None. ek: origin=True iken {"key_origin": kullanıcının anahtarı, "derive":
    'raw'|'md5'|'sha256'|'sha256hex'} (adım kaydına bilgi alanı olarak girer), değilse None
    (Tam Brute-Force: kayıt yalnız "op"/"values"). Anahtar parametre metninde TAM yazılır
    (kısaltma yok).
    families: None = Tam Brute-Force (aileler `ctx.on` ile: classical, straddling, xor, aes —
    IV=ön16 dahil —, openssl); küme verilirse yalnız oradaki aileler: "classical" (tümü),
    "classical_light" (Vigenère, Beaufort, Autokey, Playfair, Bifid, Gronsfeld), "straddling",
    "xor", "aes" (IV=0), "aes_ivprefix" (CBC, IV = ilk blok; kaydı yok), "openssl".
    forms: metnin bayt yorumları (_byte_forms). poll: uzun metinde şifreler ARASINDA
    yoklanan durdurma işlevi; durdurma istenirse o ana kadarki sonuçlar döner.
    """
    if families is None:
        on = ctx.on
        cls_full = on("classical")
        cls_light = cls_full
        # v1.38: AES aracı 'IV girdinin başında' seçeneğini biliyorsa CBC/IV=ön16 kayıtlı olarak
        # brute_extra'da denenir (kayıtsız eski yol çalışmaz; aynı sonuç kayıtsız kalmasın)
        aes_iv = on("aes") and not ctx.aes_ivp
    else:
        def on(k):
            return k in families
        cls_full = "classical" in families
        cls_light = cls_full or "classical_light" in families
        aes_iv = "aes_ivprefix" in families
    def tag(derive):
        return {"key_origin": key, "derive": derive} if origin else None

    raw = tag("raw")
    out = []
    ks = key
    if cls_light and _alpha_ok(text):  # harf şifreleri yalnız harf-metninde
        for nm, op, kw, light in (
            ("Vigenère", ctx.vig, {"direction": "Decode", "key": key}, True),
            ("Beaufort", ctx.bea, {"direction": "Decode", "key": key}, True),
            ("Autokey", ctx.aut, {"direction": "Decode", "key": key}, True),
            ("Playfair", ctx.pla, {"direction": "Decode", "key": key, "filler": "X"}, True),
            ("Sütun transpozisyonu", ctx.col, {"direction": "Decode", "key": key, "pad": ""}, False),
            ("Four-square", ctx.fsq, {"direction": "Decode", "key1": key, "key2": key}, False),
            ("ADFGVX", ctx.adf, {"direction": "Decode", "square": "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", "key": key}, False),
            ("Bifid", ctx.bif, {"direction": "Decode", "key": key, "period": 0}, True),
        ):
            if not (cls_full or light):
                continue
            if poll is not None and poll():
                return out
            try:
                out.append((nm, f"anahtar={ks}" if "key1" not in kw else f"anahtar×2={ks}",
                            op.run(text, kw), (op, kw, True, raw)))
            except Exception:
                pass
        if key.isdigit():
            kw = {"direction": "Decode", "key": key}
            try:
                out.append(("Gronsfeld", f"anahtar={ks}", ctx.gro.run(text, kw), (ctx.gro, kw, True, raw)))
            except Exception:
                pass
        if cls_full and len(set(only_alpha(key).upper())) == 26:
            kw = {"direction": "Decode", "key": key}
            try:
                out.append(("Basit yerine koyma", f"anahtar={ks}", ctx.sub.run(text, kw), (ctx.sub, kw, True, raw)))
            except Exception:
                pass
    # Straddling checkerboard — rakam girdide, anahtarla; boş sütunlar bilinmez: 0–9 arasındaki
    # BÜTÜN sıralı ikililer (90; (1,4) ile (4,1) farklı tablodur), yaygın olanlar önce
    ndig = sum(c.isdigit() for c in text)
    if on("straddling") and ndig >= 4 and all(c.isdigit() or c.isspace() for c in text):
        for b1, b2 in _SCB_BLANK_PAIRS:
            kw = {"direction": "Decode", "key": key, "blank1": b1, "blank2": b2}
            try:
                r = ctx.scb.run(text, kw)
                if r:
                    out.append(("Straddling checkerboard", f"anahtar={ks}, boş={b1}{b2}", r,
                                (ctx.scb, kw, True, raw)))
            except Exception:
                pass
    if poll is not None and poll():
        return out
    # Hash-TÜRETİLMİŞ anahtarlar (XOR/AES/OpenSSL kullanır)
    digs = ctx.digests(key)
    xor = ctx.xor
    if on("xor"):
        xor_keys = ((ks, key, "UTF-8", "raw"),
                    (f"md5({ks}) [hex]", digs["md5"], "Hex", "md5"),
                    (f"sha256({ks}) [hex]", digs["sha256"], "Hex", "sha256"))
        for klabel, kval, kfmt, dv in xor_keys:
            kw = {"key": kval, "key_fmt": kfmt, "in_fmt": "UTF-8", "out_fmt": "UTF-8"}
            try:
                out.append(("XOR (anahtarlı)", f"anahtar={klabel}", xor.run(text, kw),
                            (xor, kw, True, tag(dv))))
            except Exception:
                pass
        # Girdinin BAYT yorumu (Hex/Base64): XOR şifreli veri ikilidir; kodlama çözücüsünün
        # str'ye çevirdiği ara metin budanır ya da U+FFFD ile bozulur → doğrudan baytla dene.
        for infmt, body in forms:
            for klabel, kval, kfmt, dv in xor_keys:
                if poll is not None and poll():
                    return out
                kw = {"key": kval, "key_fmt": kfmt, "in_fmt": infmt, "out_fmt": "UTF-8"}
                try:
                    # araç temizlenmiş gövdeyle çalıştı: aynı ayarlarla önceki metne uygulanınca
                    # aynı sonucu verdiği ayrıca doğrulanır
                    out.append(("XOR (anahtarlı)", f"anahtar={klabel}, {infmt} girdi",
                                xor.run(body, kw), (xor, kw, False, tag(dv))))
                except Exception:
                    pass
    aes = ctx.aes
    if on("aes") and ctx.have_aes:
        aes_keys = []
        if len(encode_lossless(key)) in (16, 24, 32):
            aes_keys.append((f"{ks}", key, "UTF-8", "raw"))
        aes_keys.append((f"md5({ks})", digs["md5"], "Hex", "md5"))        # 16 bayt → AES-128
        aes_keys.append((f"sha256({ks})", digs["sha256"], "Hex", "sha256"))  # 32 bayt → AES-256 (parola=sha256hex)
        # İç içe AES-256-CBC zarfları ve ECB; şifreli metin Base64/Hex; IV=0 ve IV=ilk blok
        for klabel, kval, kfmt, dv in aes_keys:
            for mode in ("ECB", "CBC"):
                if poll is not None and poll():
                    return out
                for infmt in ("Base64", "Hex"):
                    kw = {"direction": "Decrypt", "key": kval, "key_fmt": kfmt, "mode": mode,
                          "iv": "0" * 32, "iv_fmt": "Hex", "padding": True,
                          "in_fmt": infmt, "out_fmt": "UTF-8"}
                    try:
                        out.append(("AES", f"mod={mode}, anahtar={klabel}, {infmt}, IV=0",
                                    aes.run(text, kw), (aes, kw, True, tag(dv))))
                    except Exception:
                        pass
                # CBC'de IV = şifreli metnin ilk 16 baytı (yaygın zarf biçimi)
                if mode == "CBC" and aes_iv:
                    for infmt in ("Base64", "Hex"):
                        try:
                            rawb = _bytes_from(text, infmt)
                            if len(rawb) > 16:      # tek araç adımıyla ifade edilemez: kayıt yok
                                out.append(("AES", f"mod=CBC, anahtar={klabel}, {infmt}, IV=ön16",
                                            _aes_cbc_iv_prefixed(kval, kfmt, rawb), None))
                        except Exception:
                            pass
    # OpenSSL enc uyumlu AES-256-CBC (Salted__ + EVP_BytesToKey) —
    # GSMG zarf kuralı: parola = sha256hex(cevap). Ayrıca ham parola=anahtar da denenir.
    osl = ctx.osl
    if on("openssl") and osl is not None:
        for pw_label, pw, dv in ((f"sha256hex({ks})", digs["sha256"], "sha256hex"), (ks, key, "raw")):
            for infmt in ("Base64", "Hex"):
                if poll is not None and poll():
                    return out
                kw = {"direction": "Decrypt", "password": pw, "cipher": "aes-256-cbc",
                      "md": "sha256", "in_fmt": infmt, "out_fmt": "UTF-8"}
                try:
                    out.append(("OpenSSL AES (enc -pass)", f"parola={pw_label}, {infmt}",
                                osl.run(text, kw), (osl, kw, True, tag(dv))))
                except Exception:
                    pass
        # 'Salted__' başlığı görülen metinde diğer yaygın anahtar türetmeleri de denenir
        # (aynı başlığı üretirler): CryptoJS / OpenSSL < 1.1.0 → EVP_BytesToKey(md5);
        # openssl enc -pbkdf2 → PBKDF2-HMAC-SHA256, 10000 tekrar (varsayılan)
        salted = _salted_format(text) if OPENSSL_EXTRA_KDF else None
        if salted:
            for pw_label, pw, dv in ((f"sha256hex({ks})", digs["sha256"], "sha256hex"), (ks, key, "raw")):
                for md, kdf, klabel in (("md5", "EVP_BytesToKey", "md5"),
                                        ("sha256", "PBKDF2", "pbkdf2-10000")):
                    if poll is not None and poll():
                        return out
                    kw = {"direction": "Decrypt", "password": pw, "cipher": "aes-256-cbc",
                          "md": md, "kdf": kdf, "iter": 10000, "in_fmt": salted,
                          "out_fmt": "UTF-8"}
                    try:
                        out.append(("OpenSSL AES (enc -pass)",
                                    f"parola={pw_label}, {salted}, kdf={klabel}",
                                    osl.run(text, dict(kw, strict_pad=True)),
                                    (osl, dict(kw, strict_pad=True), True, tag(dv))))
                    except Exception:
                        pass
    return out


#: Tam Brute-Force: anahtar havuzundaki bir anahtarın yankısı olan çıktı (anahtar metnin en az
#: yarısını kaplıyor; bkz. _key_echo) İngilizce-benzeri aday sayılmaz, "diğer okunur"a gider.
BRUTE_ECHO_FILTER = True

#: 'Salted__' kabında EVP_BytesToKey(sha256) dışındaki yaygın türetmeler de denensin mi (md5 —
#: CryptoJS / OpenSSL < 1.1.0 —, PBKDF2-SHA256-10000). Magic ve Tam Brute-Force ortak.
OPENSSL_EXTRA_KDF = True


def _salted_format(text):
    """Metin OpenSSL/CryptoJS 'Salted__' kabı mı: 'Base64' / 'Hex' / None."""
    t = "".join(text.split())
    if t.startswith("U2FsdGVkX1"):
        return "Base64"
    if t.lower().startswith("53616c7465645f5f"):
        return "Hex"
    return None


def unified_brute(s, base_keys, depth=4, time_budget=None, max_nodes=3_000_000,
                  emit=None, should_stop=None, enabled=None, specs=None, combos=None):
    """Gerçek genişlik-önce brute-force.

    Her turda girdinin TÜM algoritmalardan (kodlama çözücüleri + her anahtarla
    anahtarlı şifreler) geçirilir; çıkan her sonuç bir sonraki turun girdisi olur.
    İstisna: kaydırma (ROT13/Atbash/Caesar) çıktılarının üzerine yalnız kaydırma-olmayan
    anahtarsız çözücüler uygulanır (ROT13 → Base64 gibi; kaydırma∘kaydırma ve
    kaydırma → anahtarlı şifre denenmez).
    Ayrıca bir turda elde edilen her (kısa, okunur) çıktı, sonraki turlarda bir
    ANAHTAR adayı olarak havuza eklenir. `depth` safha, bütçeyle sınırlı.

    Sonuç sözlüğü: `ranked` = İngilizce-benzeri adaylar; `other` = İngilizce eşiğini
    geçemeyen ama okunur çıktılar (anahtar, hex, kısa belirteç, Türkçe…) — ikisi de
    (skor, adımlar) biçiminde, skora göre azalan (`other` skoru dil skorunu içermez:
    0.5 · (okunurluk − adım cezası) → az adımlı çıktılar başta); `other_truncated` = `other`
    üst sınıra takıldı;
    `stop_reason` = "done" | "user" | "nodes" | "time".
    `specs` (None = STEP_SPECS): adımlara dördüncü öğe olarak araç kaydı eklenir (bkz. _make_step).
    """
    import time as _time

    s = (s or "").strip()
    EN = enabled if isinstance(enabled, dict) else {}
    specs = STEP_SPECS if specs is None else bool(specs)
    spec_cache = {}     # (araç, parametreler) → ortak kayıt sözlüğü (bkz. _spec_record)

    def on(k):
        # kayıtsız aile: varsayılanı (isteğe bağlı aileler kapalı; bkz. brute_extra)
        return EN.get(k, family_default(k))

    def _e(m):
        if emit:
            emit(m)

    from .transform import SpiralOp
    ctx = _KeyedCtx(on)     # anahtarlı şifrelerin araç örnekleri + hash önbelleği (arama başına)
    spi = SpiralOp()
    SPIRAL_SPINS = ("Saat yönü (⟳)", "Saat tersi (⟲)")

    t0 = _time.monotonic()
    nodes = 0
    stop_reason = "done"

    def interrupted():
        """Kullanıcı durdurması / süre bütçesi. Uzun adımların İÇİNDE de yoklanır."""
        nonlocal stop_reason
        if stop_reason == "done":
            if should_stop and should_stop():
                stop_reason = "user"
            elif time_budget and (_time.monotonic() - t0) > time_budget:
                stop_reason = "time"
        return stop_reason != "done"

    def halted():
        """Adımlar arası yoklama: durdurma, süre ya da düğüm sınırı."""
        nonlocal stop_reason
        if interrupted():
            return True
        if max_nodes and nodes >= max_nodes:
            stop_reason = "nodes"
            return True
        return False

    def spiral_results(text):
        """Spiral çözme: iki yön × (≈karekök + tam dikdörtgen veren) sütun sayıları.

        Üreteçtir: (ad, parametre, sonuç, kayıt) dörtlülerini tek tek verir; uzun metinde her
        denemeden önce durdurma yoklanır.
        """
        n = len(text)
        if n < 4:
            return
        root_cols = max(1, int(round(math.sqrt(n))))      # SpiralOp'un "0 = karekök" değeri
        cols = [root_cols] + [c for c in _divisors(n) if c != root_cols]
        poll = interrupted if n >= _SLOW_LEN else None
        for spin in SPIRAL_SPINS:
            for c in cols:
                if poll is not None and poll():
                    return
                kw = {"direction": "Decode", "spin": spin, "cols": c, "pad": ""}
                try:
                    r = spi.run(text, kw)
                except Exception:
                    continue
                if r and r != text:
                    yield "Spiral kodlama", f"yön={spin}, sütun={c}", r, (spi, kw, True)

    def _caesar_dec(t):
        # örnekleme yok: kaydırma tüm metin skorlanarak seçilir (durdurma kaydırmalar arasında)
        return _dec_caesar(t, interrupted, full=True)

    # brute'a özel kodlama çözücüleri (seçime göre); spiral ayrıca (çok çıktılı) denenir
    brute_keyless = []
    if on("encoding"):
        brute_keyless += [d for d in DECODERS if d[0] not in _SHIFTS]
    if on("shifts"):
        brute_keyless += [(n, _caesar_dec if f is _dec_caesar else f)
                          for n, f in DECODERS if n in _SHIFTS]
    # v1.38: gömülü blokların HEPSİ ayrı çıktı olarak brute_extra.text_steps'te (eskiden ilki)
    any_keyed = any(on(k) for k in ("classical", "straddling", "xor", "aes", "openssl",
                                    "legacy_block", "stream"))
    def keyed_results(text, key, forms=(), poll=None):
        """Bir metne bir anahtarla uygulanabilecek tüm (seçili) anahtarlı şifreler
        (bkz. _keyed_candidates; brute'ta aile seçimi GUI onay kutularından gelir)."""
        return _keyed_candidates(text, key, ctx, None, forms, poll)

    best = {}
    mixed_ok = {}   # okunur oranı < 0.6 ama okunur parçası anlamlı çıktılar (visit → record)
    other = {}      # İngilizce eşiğini geçemeyen ama OKUNUR çıktılar: metin -> (adımlar, skor)
    other_truncated = False
    MAX_KEYS = 250

    def record(steps, text, pr):
        # Genişletme her text-benzeri dalda sürer. SONUÇ olarak İngilizce-benzeri (gerçek
        # düz metin) adaylar `best`e; eşiği geçemeyen ama okunur çıktılar (kısa belirteç, hex
        # anahtar, WIF, Türkçe…) atılmaz, filtreyle bulunabilsin diye `other`a girer.
        # pr = _printable_ratio(text) (çağıran zaten hesapladı; ≥ 0.6).
        nonlocal other_truncated
        if not text or text == s:
            return
        en = _english_score(text)
        extra = len(steps) - 1
        if mixed_ok.pop(text, None) is not None or (
                pr < 0.8 and len(text) >= 100 and _binary_share(text) >= 0.1):
            # Mesaj + ikili blok karışık çözüm (ör. iç içe OpenSSL katmanı): okunur parçası
            # anlamlıysa İngilizce eşiği o parçayla aşılır
            mx = _mixed_meaning(text)
            if mx >= _EN_MIN:
                en = max(en, mx)
        if en >= _EN_MIN and BRUTE_ECHO_FILTER and any(_key_echo(text, k) for k in echo_keys):
            # Anahtar yankısı (ör. XOR∘XOR ile anahtarın kendi tekrarı 'keykeykey…'): okunur ama
            # çözüm değil — adaylara değil "diğer okunur" listesine
            en = 0.0
        if en < _EN_MIN:
            rd = pr if pr == 1.0 else _readable_ratio(text)
            if rd >= 0.95 and text not in other and not text.isspace():
                if len(other) < _MAX_OTHER:
                    # dil skoru katılmaz: önce az adımlı, sonra daha okunur olan (bkz. sabit)
                    other[text] = (steps, 0.5 * max(0.0, rd - _OTHER_STEP_PENALTY * extra))
                else:
                    other_truncated = True
            return
        sc = max(0.0, pr * 0.5 + en * 0.5 - _STEP_PENALTY * extra)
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

    key_pool = list(dict.fromkeys(k for k in base_keys if k.strip()))
    n_single = len(key_pool)
    combo_trunc = False
    if (KEY_COMBOS if combos is None else bool(combos)) and len(key_pool) >= 2:
        # ipucu birleştirme: başlangıç anahtarlarının sıralı altkümeleri (bkz. KEY_COMBOS;
        # combos=False/True pencere ayarıyla açıp kapatır)
        singles = [(k, "", "") for k in key_pool]
        combos, combo_trunc = _key_combos(singles, KEY_COMBO_MAX_BRUTE)
        key_pool += [kc for kc, _s, _l in combos]
    key_set = set(key_pool)
    n_combo = len(key_pool) - n_single     # birleşikler terfi sınırına (MAX_KEYS) sayılmaz
    # v1.38 ek adımları: başlangıç anahtarları + birleşimleri "temel" sayılır (anahtar başına
    # çoğaltan denemeler yalnız bunlarla; terfi edenler bugünkü kümeyle)
    from .brute_extra import ExtraCtx, text_steps as _x_text, keyed_steps as _x_keyed
    base_key_set = set(key_pool)
    xctx = ExtraCtx(on, key_pool[:n_single])
    # yankı süzgeci birleşikleri saymaz: '1'+'2' → '12' gerçek metindeki '12'yi yankı sanmasın
    echo_keys = key_pool[:n_single]
    seen = {s}
    # Yalnız KISITLI adımlarla (kaydırma; v1.38: transpozisyon, bayt işlemleri, büyük tamsayı)
    # üretilmiş metinler. Kayıtları kendi turunda KISITLI genişletilir
    # (yalnız kaydırma-olmayan anahtarsız çözücüler); aynı metin sonradan kaydırma-olmayan bir
    # yoldan da çıkarsa kümeden düşer ve sonraki tur için ayrıca TAM genişletme kaydı alır.
    limited = set()
    # boş girdide denenecek bir şey yok (çözücüler '' üretip "uygulandı" sayılmasın)
    frontier = [([], s, None)] if s else []  # (adımlar, metin, son adımın kısıtlı grubu ya da None)
    sweep = []
    xor_on = on("xor")
    spiral_on = on("spiral")
    nxt, level_new, last = [], [], False

    def visit(steps, name, params, out, grp=None, spec=None):
        """Yeni bir çıktıyı sonuçlara kaydeder; son tur değilse sonraki turun girdisi ve
        anahtar adayı yapar. grp: kısıtlı adım grubu ("shift", "trans", "bytes", "num") ya da
        None (tam genişler). spec: adımın araç kaydı (bkz. _make_step; specs kapalıyken yok
        sayılır)."""
        if not out:
            return
        if not specs:
            spec = None
        if out in seen:
            # Önce kaydırmayla üretilmiş metin şimdi başka bir yoldan da çıktı → tam genişlet.
            # Kısıtlı kaydı yine de kendi turunda işlenir (atlanmaz): atlanırsa zincir bir tur
            # gecikir, son turda ise frontier sırasına (anahtar sırasına) göre hiç bulunmazdı.
            if out in limited and grp is None:
                limited.discard(out)
                if not last:
                    src = steps[-1][2] if steps else s
                    step = _make_step(name, params, out, spec, src, spec_cache)
                    nxt.append((steps + [step], out, None))
                    # v1.38: ilk kez tarama adımıyla (anahtar adayı olmadan) çıkmış olabilir;
                    # tam bir adım ürettiğine göre anahtar adayı da olur
                    level_new.append(out)
            return
        pr = _printable_ratio(out)
        if pr < 0.6:
            if len(out) < 100 or _binary_share(out) < 0.1 or _mixed_meaning(out) < _EN_MIN:
                return
            mixed_ok[out] = True        # okunur oranı düşük ama anlamlı mesaj taşıyor
        seen.add(out)
        src = steps[-1][2] if steps else s
        nsteps = steps + [_make_step(name, params, out, spec, src, spec_cache)]
        record(nsteps, out, pr)
        if last:
            return      # son tur: bir daha genişletilmeyecek / anahtar olmayacak → biriktirme
        if grp:
            limited.add(out)
        if grp in (None, "shift"):
            # anahtar adayı yalnız tam adım (ve eskiden olduğu gibi kaydırma) çıktısından: v1.38
            # tarama tahminleri (transpozisyon, bayt, büyük tamsayı, ckey) havuzu şişirmesin
            level_new.append(out)
        nxt.append((nsteps, out, grp))

    if n_combo:
        _e(f"İpucu birleştirme: {n_single} anahtar → {n_combo} sıralı birleşik"
           + (f" (üretim tavanı {KEY_COMBO_MAX_BRUTE} aşıldı; daha uzun dizilişler atlandı)"
              if combo_trunc else ""))
    levels = max(1, int(depth))
    for level in range(levels if frontier else 0):
        _e("")
        _e(f"━━━ {level + 1}. TUR ━━━  ({len(frontier)} girdi · {len(key_pool)} anahtar)")
        nxt = []
        level_new = []
        last = (level == levels - 1)
        for steps, text, after_grp in frontier:
            root = (not steps)
            # kodlama çözücüleri (+ kaydırmalılar)
            for name, fn in brute_keyless:
                is_shift = name in _SHIFTS
                if after_grp == "shift" and is_shift:
                    continue    # kaydırma∘kaydırma denenmez
                if halted():
                    break
                nodes += 1
                try:
                    t2 = fn(text) or None       # boş çıktı = uygulanamadı
                except Exception:
                    t2 = None
                params = _step_params(name, fn, text, t2)
                if level == 0 and root:
                    label = _labeled(name, params)
                    sweep.append((label, t2))
                    _e(f"   · {label}: {_pv70(t2)}")
                visit(steps, name, params, t2, "shift" if is_shift else None,
                      _decoder_spec(name, fn, text, t2) if (specs and t2) else None)
            if stop_reason != "done":
                break
            # spiral — iki yön, birden çok sütun sayısı
            if spiral_on and not halted():
                for nm, params, r, spec in spiral_results(text):
                    nodes += 1
                    if level == 0 and root:
                        sweep.append((f"{nm} [{params}]", r))
                        _e(f"   · {nm} [{params}]: {_pv70(r)}")
                    visit(steps, nm, params, r, spec=spec)
            if stop_reason != "done":
                break
            # v1.38 ek anahtarsız adımlar (brute_extra): ucuz kapılı çözücüler, Affine/ROT47,
            # transpozisyon ve bayt taramaları (en iyi k), gömülü blokların hepsi…
            if not halted():
                xpoll = interrupted if len(text) >= _SLOW_LEN else None
                pname = steps[-1][0] if steps else None
                for nm, params, r, spec, grp in _x_text(text, xctx, after_grp, xpoll,
                                                        prev_name=pname):
                    if after_grp and grp == after_grp:
                        continue        # aynı tarama grubundan art arda iki adım denenmez
                    nodes += 1
                    if level == 0 and root:
                        sweep.append((f"{nm} [{params}]", r))
                        _e(f"   · {nm} [{params}]: {_pv70(r)}")
                    visit(steps, nm, params, r, grp, spec)
                    if halted():
                        break
            if stop_reason != "done":
                break
            if after_grp:
                continue    # kısıtlı adım çıktısına yalnız anahtarsız çözücüler uygulanır
            # anahtarlı şifreler — havuzdaki her anahtarla (seçiliyse)
            forms = _byte_forms(text) if key_pool else ()
            poll = interrupted if len(text) >= _SLOW_LEN else None
            for key in (key_pool if any_keyed else ()):
                if halted():
                    break
                if key == text:   # dejenere: Vigenère(T, key=T)=AAAA vb. — atla
                    continue
                for nm, params, r, spec, kgrp in itertools.chain(
                        ((*q, None) for q in keyed_results(text, key, forms, poll)),
                        _x_keyed(text, key, xctx, key in base_key_set, forms, poll,
                                 steps[-1][0] if steps else None)):
                    if poll is not None and poll():
                        break       # uzun metin: sonuçların skorlanması arasında da yokla
                    nodes += 1
                    if level == 0 and root:
                        sweep.append((f"{nm} [{params}]", r))
                        _e(f"   · {nm} [{params}]: {_pv70(r)}")
                    visit(steps, nm, params, r, kgrp, spec=spec)
            if stop_reason != "done":
                break
        # Bu turun çıktıları → sonraki turda anahtar adayı (son turda biriktirilmez)
        added = 0
        for t in level_new:
            if len(key_pool) - n_combo >= MAX_KEYS:
                break
            if is_keyish(t) and t not in key_set:
                key_set.add(t)
                key_pool.append(t)
                echo_keys.append(t)
                added += 1
        if added:
            _e(f"   (+{added} yeni anahtar adayı → havuz {len(key_pool)})")
        frontier = nxt
        if not frontier or stop_reason != "done":
            break

    truncated = stop_reason != "done"

    def ranking(found):
        # skora göre azalan; eşit skorda kısa zincir önde
        return sorted([(sc, steps) for steps, sc in found.values()],
                      key=lambda x: (-x[0], len(x[1])))

    ranked = ranking(best)
    other_ranked = ranking(other)
    if specs:
        ranked = _resolve_specs(ranked)
        other_ranked = _resolve_specs(other_ranked)
    stop_note = {"user": " · kullanıcı durdurdu", "nodes": " · düğüm sınırı",
                 "time": " · süre bütçesi doldu"}.get(stop_reason, "")
    profile = [f"Uzunluk: {len(s)} karakter",
               f"Taranan düğüm: {nodes}" + stop_note,
               f"Anahtar havuzu (son): {len(key_pool)}"]
    # Kullanıcı durdurduysa uyarı yazılmaz (durduran zaten biliyor; neden `stop_reason`da).
    if stop_reason == "nodes":
        _e(f"⚠ Düğüm sınırına ulaşıldı ({nodes} düğüm) — sonuçlar o ana kadar bulunanlardır; "
           f"derinliği düşürmeyi ya da aileleri daraltmayı deneyin.")
    elif stop_reason == "time":
        _e(f"⚠ Süre bütçesi doldu ({nodes} düğüm) — sonuçlar o ana kadar bulunanlardır.")
    return {"profile": profile, "ranked": ranked, "brute": [], "sweep": sweep,
            "input": s, "depth": levels, "keys": list(key_set),
            "nodes": nodes, "truncated": truncated,
            "other": other_ranked, "other_truncated": other_truncated,
            "stop_reason": stop_reason}


# --------------------------------------------------------------------------- #
# Sık İngilizce kelimeler — _english_score'un kelime-kapsama ölçütü için. Modüle gömülüdür
# (ağ/dosya yok). Uzunluğa, sonra alfabeye göre sıralı; genel sık kelimeler + kripto/bulmaca
# terimleri. Çekimler (-s/-ed/-ing) _build_words içinde türetilir; buraya kök yazmak yeter.
# --------------------------------------------------------------------------- #
_WORDS_RAW = """
am an as at be by do go he if in is it me my no of oh ok on or so to up us we act add age ago aim
air all and ant any are arm art ask ate bad bag bar bat bed bee bet bid big bit box boy bus but buy
can car cat cow cry cup cut dad day did die dig dog dot dry due ear eat egg end era eye fan far fat
fed fee few fit fix fly fog for fox fun fur gap gas get god got gun guy gym had has hat hen her hid
him his hit hop hot how hug ice ill ink its jar job joy key kid kit lab lap law lay led leg let lie
lip log lot low mad man map mat may men met mix mom mud net new nor not now nut odd off oil old one
our out owl own pan pay pen per pet pie pig pin pit pop pot put ran rat raw red rib rid rob rod row
rub rug run sad sat saw say sea see set she shy sin sit six ski sky son spy sum sun tag tap tax tea
ten the tie tin tip toe ton too top toy try tub two use van via war was wax way web wet who why win
won yes yet you zoo able also area army asks atom auto away axis baby back bake ball band bank base
bath bear beat been bend best bike bill bind bird bite bits blow blue boat body bold bomb bone book
boot born boss both bowl bull burn bush busy buys byte cage cake call calm came camp card care case
cash cave cell chat chef chin chip cite city clay club clue coal coat code coin cold come cook cool
cope copy cord core corn cost crew crop crow cube cure cute dare dark dash data date dawn days dead
deal debt deck deep deer deny desk dial dice died dies diet dirt dish dive dock does doll done door
dose down drag draw drew drop drum duck dull dumb dump dust duty each earl earn east easy echo edge
else even ever evil exit eyes face fact fade fail fair fake fall fame fare farm fast fate fear feel
feet fell felt file fill film find fine fire fish fist five flag flat flee flew flip flow fold folk
food fool foot fork form foul four free frog from fuel full fund gain game gang gate gave gear gene
gets gift girl give glad glow glue goal goat goes gold golf gone good grab gray grew grid grin grip
grow gulf hail hair half hall halt hand hang hard harm hash hate have hawk head heal heap hear heat
heel held hell help herb here hero hide high hill hint hire hold hole holy home hook hope horn host
hour howl huge hung hunt hurt icon idea idle inch into iron isle item jail jazz join joke jump jury
just keen keep kept keys kick kill kind king kiss kite knee knew knit knot know lace lack lady laid
lake lamp land lane last late lawn lazy lead leaf leak lean leap left lend lens lent less lets lick
lies life lift like lime line link lion list live load loan lock long look loop lord lose loss lost
loud love luck lung made mail main make male mall many mark mask mass mate maze meal mean meat meet
melt menu mess mild milk mill mind mine miss mist mode mole monk mood moon more moss most moth move
much mule must myth nail name near neck need nest news next nice nine none noon nose note noun null
oath obey okay once only open oval oven over pace pack pads page paid pain pair pale palm park part
pass past path pays peak peel peer pick pile pine pink pipe plan play plot plug plus poem poet poke
pole pond pool poor pope pork port post pour pray prey prop pull pump pure push puts quit quiz race
rack rage raid rail rain ramp rang rank rare rate read real reef rely rent rest rice rich ride ring
riot ripe rise risk road roar robe rock role roll roof room root rope rose rows ruin rule rung runs
rush sack safe sage said sail sake sale salt same sand sang sank save says scan seal seam seat seed
seek seem seen sees self sell send sent sets shed ship shoe shop shot show shut sick side sign silk
sing sink site sits size skin skip slam slap slim slip slot slow snap snow soap soar sock sofa soft
soil sold sole some song soon sort soul soup sour span spin spit spot star stay stem step stir stop
such suit sung sunk sure swam swap sway swim swum tail take tale tall tame tank tape task taxi team
tear tell tend tent term test text than that thee them then they thin this thus tide tile till time
tiny told toll tomb tone took tool tore torn toss tour town trap tray tree trim trip true tube tuck
tune turn twin type ugly undo unit upon urge used user uses vain vary vast veil vein verb very vest
vice view void vote wage wait wake walk wall wand want ward warm warn wash wave ways weak wear weed
week well went wept were west what when whip whom wide wife wild will wind wine wing wink wipe wire
wise wish with woke wolf womb wood word wore work worm worn wrap yard yarn yeah year yell yoga your
zero zone zoom about above abuse admit adopt adult after again agent agree ahead alarm album alert
alike alive alley allow alone along alter among angel anger angle angry ankle apart apple apply
arena argue arise armor array arrow aside asked asset attic avoid awake award aware bacon badge
badly baker basic basis beach beast began begin begun being below bench berry bible birth black
blame blank blast blend bless blind block blood board books boost bound brain brand brave bread
break breed brick brief bring broad broke brown brush build built bunch burst buyer bytes cabin
cable calls candy cargo carry carve cases catch cause cease cedar chain chair chaos charm chart
chase cheap cheat check cheek cheer chess chest chief child chill china chose chunk cigar civil
claim class clean clear clerk click cliff climb cloak clock close cloth cloud clown clues coach
coast cocoa codes coins color comes comic coral couch could count court cover crack craft crane
crash crazy cream creek crime crisp cross crowd crown cruel crumb crush curse curve cycle daily
dairy daisy dance death decay delay demon depth devil diary dirty ditch dizzy doing donor doubt
dough dozen draft drain drama drank drawn dream dress drift drill drink drive drove drown drunk
dwarf dying eager eagle early earth eaten eight elbow elder elect elite ember empty enemy enjoy
enter entry envoy equal equip erase error essay event every exact exile exist extra facts fairy
faith falls false fancy fatal fault favor feast feels fence ferry fetch fever fewer fiber field
fifth fifty fight final finds first fixed flags flame flash fleet flesh float flock flood floor
flora flour flown fluid flute focus foggy force forge forth forty forum found frame fraud fresh
front frost frown fruit fully funds funny gauge ghost giant given gives glass gleam globe glory
glove going grace grade grain grand grant grape grasp grass grave graze great greed green greet
grief grill groan groom gross group grove growl grown grows guard guess guest guide guilt gypsy
habit hands happy hasty haunt haven heard hears heart heavy hello helps hence heron hinge hints
hobby holds holly honey honor horse hotel hours house human humor hurry hutch ideal image imply
index inner input irony issue ivory jelly jewel joint jolly judge juice jumps keeps kills kneel
knife knock known knows label labor lance large laser latch later laugh layer learn least leave
ledge legal lemon level light limit linen lines lists lived lives local lodge lofty logic looks
loose loses loved lover loves lower loyal lucky lunar lunch magic major maker makes manor maple
march marsh match maybe mayor means meant medal media meets melon mercy merit metal might miner
minor minus mirth miser mixed model moist money month moose moral mossy motor mount mourn mouse
mouth moved moves movie muddy music naked names nasty needs nerve never newly niece night noble
noise nonce north noted novel nurse nymph oasis occur ocean offer often olive onion opens opera
orbit order organ other otter ought ounce outer owner oxide paddy paint panel panic paper parts
party patch pause peace pearl pedal penny perch petal phase phone photo piano piece pilot pitch
pizza place plaid plain plane plant plate plays pluck plumb plume point poise poker polar poppy
porch pouch pound power prank prawn press price pride prime print prism prize prone proof prose
proud prove prowl pupil puppy quail quake quart queen query quick quiet quilt quirk quite quote
radio raise rally ranch range rapid ratio raven reach reads ready realm rebel refer reign relax
relic reply rhyme rider ridge rifle right rinse risen risky rival river roast robot rogue rooms
roost rough round route royal ruler rural rusty saint salad sandy satin sauce scale scare scarf
scene scent scope score scout scrap screw seeds seems seize sends sense serum serve seven shack
shade shaft shake shall shame shape share shark sharp shawl shear sheep sheet shelf shell shift
shine shiny shirt shock shook shoot shore short shown shows shrub siege sight silky since siren
sixty skill skirt skull slack slate slave sleek sleep sleet slept slice slide sling slope sloth
smack small smart smash smell smile smoke snack snail snake snare sneak sneer snore solar solid
solve sorry sound south space spade spare spark speak spear speed spell spend spent spice spike
spill spine spite split spoke spoon sport spray squad squat squid stack staff stage stain stair
stake stale stalk stall stamp stand stare stark start state stays steak steal steam steel steep
steer stern stick stiff still sting stock stole stone stood stool stoop stops store stork storm
story stout stove strap straw stray strip stuck study stuff stump style sugar suite sunny super
swamp swarm swear sweep sweet swift swine swing sword syrup tabby table taken takes talks tally
tango tardy taste teach tease teeth tells tenth thank theft their theme there these thick thief
thigh thing think third thorn those three threw throw thumb tidal tiger tight times tired title
toast today token tonic tooth topic torch total totem touch tough tower trace track trade trail
train trait trash tread treat trend trial tribe trick tried tries troop truck truly trust truth
tulip tunic turns tutor twice twine twirl twist udder ulcer uncle under union unity until upper
upset urban usher using usual vague valid value valve vapor vault verse video vigor villa vinyl
viper virus visit vista vital vivid vocal voice vowel wafer wagon waits walks waltz wants waste
watch water wedge weeks weigh weird whale wharf wheat wheel where which while whisk white whole
whose widow width windy witch witty woken woman women woody words works world worry worse worst
worth would wound woven wrath wrist write wrong wrote yacht years yeast yield young yours youth
zebra abroad absorb accept access accuse across action active actual adjust admire advice advise
affair affect afford afraid agency agenda agreed allied almost always amount animal annual answer
anyhow anyone anyway appeal appear around arrest arrive artist ascend asking asleep aspect assess
assign assist assume assure attach attack attend author autumn avenue backed bakery ballot banana
banner barely barrel basket battle beaten beauty became become before begins behalf behind belief
belong beside betray better beyond bigger binary bishop bitter blocks border borrow bother bottle
bottom bought bounce bounty branch breath breeze bridge bright brings broken bubble bucket budget
builds bullet bundle burden bureau butter button buying cactus called camera cancer candle cannot
canvas carbon career carpet carrot castle casual cattle caught cellar center centre chains chance
change charge cheese cherry choice choose chorus chosen church cipher circle circus clever client
clinic closed closer cloudy clumsy coarse coffee collar column combat comedy coming common comply
cookie copper corner cosmic costly cotton county couple course cousin cradle crayon create credit
creepy crisis cruise crypto cuddle custom dagger dainty damage dancer danger daring dealer debate
decade decent decide decode deeply defeat defect defend define degree delete demand denial dental
depart depend deputy derive desert design desire detail detect device devote dialog differ digest
digits dimple dinner direct divide doctor dollar domain donkey double dragon drawer dreamy driven
driver during earthy easily eating editor effect effort eighth either elapse eleven emerge empire
employ enable encode ending energy engage engine enigma enough enrich ensure entail entire entity
equity errand escape estate ethnic evolve exceed except excess expand expect expert export extend
extent fabric facing factor failed fairly fallen family famous farmer fasten father fathom feeble
fellow female fiddle fierce figure filing filter finger finish fiscal flavor flight flower fluffy
flying follow forbid forced forest forget forgot formal format former fossil foster fought fourth
freeze friend frozen frugal fumble future gadget gallop gamble garage garden garlic gather gender
gentle giggle ginger giving glance glider global gloomy goblin golden gospel gossip govern grassy
gravel greedy ground groups growth grumpy guilty guitar halves hammer handle happen harbor hardly
hashed hashes hassle having hazard health heaven height helmet helped hermit hiccup hidden holder
hollow honest horror houses humble hunger hunter hurdle hustle ignore impact import impose income
indeed infant inform injure injury insect insert inside insist insult intend intent invent invest
invite island itself jacket jaguar jargon jersey jigsaw jingle jockey jungle junior kennel kettle
kidnap killed kindly kitten knight ladder lagoon lament latest latter launch lavish lawyer leader
league leaves ledger legacy lender length lessen lesson letter lights likely linked liquid listen
little lively living lizard locate locker lonely looked losing lovely lumber luxury magnet mainly
making mammal manage manner manual marble margin marine marked market master matrix matter mature
meadow medium mellow member memory mental mentor merely merger method metric middle miller mingle
mining minute mirror mishap mobile modern modest modify moment monkey months morsel mostly mother
motion motive moving muffin mumble murder muscle museum muster mutter mutual myself mystic napkin
narrow nation native nature nearby nearly needed needle nephew nibble nickel nights nobody noodle
normal notice notion nozzle nuance nugget number object oblige obtain occupy oddity offers office
online opaque opened oppose option oracle orange origin orphan others outfit outlaw output oxford
oyster packed paddle palace pantry parade parcel pardon parent parrot partly passed pastry patent
paying pebble pencil people pepper period permit person phases phrase picked pickle picnic pigeon
pillow pirate pistol places planet plants played player please plenty plunge pocket poetry points
poison police policy polish polite ponder potato powder powers praise prayer preach prefer pretty
primes prince prison profit prompt proper proven public puddle pulled puppet purple pursue puzzle
quarry quiver rabbit racket raised raisin random ransom rarely rather rating rattle ravine reader
really reason recall recent recipe reckon record reduce reform refuge refuse regard regime region
regret reject rejoin relate relief relish remain remedy remote remove repair repeat replay report
rescue resist resort result retail retain retire return reveal review revolt reward ribbon riddle
riding ripple rising ritual robust rocket rotate rubber rudder ruling rumble runner rustic saddle
safety sailor salary salmon sample saucer savage saving saying scarce scenic scheme school scream
screen scribe scroll search season second secret sector secure seeing seemed seldom select seller
senior series served server serves settle severe sexual shadow shield shiver should shovel showed
shrimp sickle signal signed silent silver simmer simple simply single sister sketch sleepy slight
slogan smooth sneeze soccer social socket solely solved sorrow sought source soviet spaces sparse
speaks speech sphere spider spiral spirit splash spoken sponge spread spring sprout square squash
stable stages stands stanza starts starve statue status stayed steady sticky stitch stolen stormy
strain stream street stress strict strike string stripe stroll strong struck studio submit subtle
suburb sudden suffer summer summit sunset supper supply surely survey switch swivel symbol system
tables tablet tackle tailor taking talent talked tangle target taught temple tenant tender tennis
thanks theory things thinks thirst thirty though thread threat thrill throne thrown thrust ticket
tickle timber timely timing tingle tissue tokens tomato tongue toward tragic travel treaty trench
tricky tripod trophy trying tumble tunnel turkey turned turtle tuxedo twelve twenty twitch umpire
unable unfold unique united unless unlike unveil update uphold uproar upward urgent useful vacant
valley vanish varied vector velvet vendor versus vessel victim violet violin virtue vision visual
volume voyage waffle waited walked walker wallet wander wanted warmth weaken wealth weapon weekly
weight wholly wicked wiggle willow window winner winter wisdom within wizard wobble wonder worker
worthy wrench wright writer writes yellow zipper ability absence academy account achieve acquire
address advance adverse advised adviser against airline airport alcohol already analyst ancient
another answers anxiety anxious anybody appears applied arrange arrival article assault attempt
attract auction average backing balance banking barrier battery bearing beating because becomes
bedroom believe belongs beneath benefit besides between biggest billion binding bitcoin blanket
blossom brother brought burning cabinet caliber calling capable capital captain caption capture
careful carrier caution ceiling central centric century certain chamber changed changes channel
chapter charity charter checked chicken choices chronic ciphers circuit classes classic climate
closing closure clothes collect college columns combine comfort command comment compact company
compare compete complex concept concern concert conduct confirm connect consent consist contact
contain content contest context control convert correct council counsel counter country created
creates creator crucial crystal culture current curtain cutting dealing decided decimal decline
decoded decrypt default defence deficit deliver density deposit desktop despite destroy develop
devoted diamond digital discuss disease display dispute distant diverse divided drawing driving
dropped duality dynamic eastern economy edition elderly element encoded encrypt engaged enhance
entropy essence evening evident exactly examine example excited exclude exhibit expects expense
explain explore express extreme factory faculty failing failure falling farther fashion feather
feature federal feeling fiction fifteen filling finally finance finding fishing fitness flowers
follows foreign forever formula fortune forward founder freedom friends further gallery gateway
general genesis genetic genuine getting gigabit greater growing hanging happens hashing heading
healthy hearing heavily helpful helping herself highway himself history hitting holding holiday
hottest housing however hundred husband illegal illness imagine imaging improve include initial
inquiry insight install instant instead intense interim involve jointly journal journey justice
justify keeping keyword killing kingdom kitchen knowing landing largely lasting leading learned
leaving leisure letters letting liberal liberty library license limited listing logical looking
loyalty machine manager manages married massive maximum meaning measure medical meeting members
mention message million mineral minimal minimum minutes missing mission mistake mixture monitor
monthly morning musical mystery natural needing neither nervous network neutral notable nothing
nowhere nuclear numbers nursing obvious offense offered officer ongoing opening operate opinion
optical organic outcome outdoor outlook outside overall pacific package painted parking partial
partner passage passing passion passive patient pattern payable payment penalty pending pension
percent perfect perform perhaps phoenix picking picture pioneer planned planted plastic playing
pointed popular portion poverty precise predict premier premium prepare present prevent primary
printer privacy private problem proceed process produce product profile program project promise
promote protect protein protest provide publish pulling purpose pushing putting puzzles qualify
quality quarter radical railway raising reached reaches readily reading reality realize receipt
receive recover reflect regular related release remains removal removed replace request require
reserve resolve respect respond restore retired revenue reverse riddles rollout rotated routine
running saddest satisfy satoshi science secrets section segment selling sending serious service
serving session setting seventh several shifted shortly showing silence silicon similar sitting
sixteen skilled smoking society somehow someone speaker special species sponsor squares started
station staying stopped storage strange stretch student studied subject succeed success suggest
summary support suppose supreme surface surgery surplus survive suspect sustain symbols teacher
telecom telling tension theatre therapy thereby thinner thought through tonight totally touched
towards traffic trouble turning typical uniform unknown unusual upgrade upscale utility variety
various vehicle venture version veteran victory viewing village violent virtual visible waiting
walking wallets wanting warning warrant wearing weather webcast website wedding weekend welcome
welfare western whereas whereby whether willing winning without witness working writing written
absolute abstract academic accepted accident accuracy accurate achieved acquired activity actually
addition adequate adjacent adjusted advanced advisory advocate affected aircraft alliance alphabet
although analysis announce anything anywhere apparent appeared appendix approach approval argument
artistic assembly assuming athletic attached attitude attorney audience autonomy aviation bachelor
backward bacteria baseball bathroom becoming behavior believed believes birthday bitcoins blossoms
boundary breaking breeding bringing building bulletin business calendar campaign capacity casualty
catching category cautious cellular ceremony chairman champion changing checksum chemical children
circular civilian clearing clinical clothing collapse colonial colorful commands commence commerce
complain complete composed compound comprise computer conclude concrete conflict confused congrats
congress consider constant consumer continue contract contrary contrast convince corridor coverage
creating creation creative criminal critical crossing cultural currency customer database daughter
daylight deadline deciding decision decoding decrease deferred definite delicate delivery describe
designer detailed diabetes dialogue diameter directly director disabled disaster disclose discount
discover disorder disposal distance distinct district dividend division doctrine document domestic
dominant dominate doubtful dramatic dressing dropping duration dynamics earnings economic educated
efficacy eighteen election electric eligible emerging emphasis employee encoding endeavor engaging
engineer enormous entirely entrance envelope equality equation estimate evaluate eventual everyday
everyone evidence exchange exciting exercise expected explicit exposure extended external facility
familiar featured feedback festival finished firewall flagship flexible floating followed football
foothill forecast foremost formerly fourteen fraction freshman friendly frontier function generate
generous genomics goodwill governor graduate graphics grateful guardian guidance handling happened
hardware heritage highland historic homeless homepage hospital humanity identify identity ideology
illusion imperial incident included includes increase indicate indirect industry informal informed
inherent initiate innocent inspired instance integral intended interact interest interior internal
interval intimate intranet invasion involved isolated judgment judicial junction keyboard landlord
language laughter learning leverage lifetime lighting likewise limiting literary location magazine
magnetic maintain majority marginal marriage material maturity maximize meantime measured medicine
medieval memorial merchant midnight military minimize minister ministry minority mnemonic mobility
modeling moderate momentum monetary moreover mortgage mountain mounting movement multiple national
negative nineteen northern notebook numerous observer occasion offering official offshore operator
opponent opposite optimism optional ordinary organize original overcome overhead overseas overview
painting parallel parental password patented patience peaceful periodic personal persuade petition
physical pipeline planting platform pleasant pleasure politics portable portrait position positive
possible powerful practice precious pregnant presence preserve pressing pressure previous princess
printing priority probable probably problems producer profound progress property proposal prospect
protocol provided provider provides province publicly purchase pursuant quantity question rational
reaching reaction received receiver recovery regional register relation relative relevant reliable
reliance religion remained remember renowned repeated reported reporter republic required research
reserved resident resigned resource response restrict reversed revision rigorous romantic rotation
sampling scenario schedule scrutiny seasonal secondly security sensible sentence separate sequence
sergeant shifting shipping shopping shortage shoulder simplify situated slightly software solution
somebody somewhat southern speaking specific spectrum spending sporting standard standing standout
starting sterling stopping straight strategy strength striking struggle students stunning suburban
suitable superior supposed surgical surprise survival sweeping swimming symbolic sympathy syndrome
tactical tailored takeover tangible taxation teaching tendency terminal terrible thinking thirteen
thorough thousand together tomorrow touching tracking training transfer traveled treasure treasury
triangle tropical turnover ultimate umbrella universe unlawful unlikely valuable variable vertical
victoria violence volatile warranty watching weakness weighted whatever whenever wherever wildlife
wireless withdraw woodland workshop yourself accompany according acquiring addresses admission
advantage adventure advertise affecting afternoon agreement algorithm allowance alongside ambitious
amendment announced apartment apparatus appearing applicant arbitrary architect assistant associate
assurance attending attention attribute authority automatic available awareness backwards beautiful
beginning believing biography breakfast brilliant broadcast calculate candidate carefully causality
celebrate certainly challenge champagne character childhood chocolate cigarette classroom clockwise
collected collector combining commander committee commodity community companion competent complaint
component computing concerned condition conductor confident confusion connected conscious consensus
considers constable construct consumers contained container continent continued continues corporate
correctly counselor countries criticism crossword currently dangerous deception decorated decrypted
dedicated defendant defensive delicious delivered democracy dependent described desirable desperate
detective determine developed different difficult dimension direction directory disappear discovery
discussed dismissal displayed economics education effective efficient elaborate elections electoral
elsewhere emergency emotional employees encounter encourage encrypted equipment essential establish
estimated evolution excellent exception excessive exclusive execution executive exhibited existence
expansion expecting expensive expertise explained explosion extending extension extensive extremely
fantastic fascinate favourite financial following forgotten formation framework frequency furniture
generally gentleman geography gradually guarantee happening hopefully household hurricane identical
imaginary immediate immigrant implement important impressed impulsive incentive including incorrect
increased indicated indicator infection influence initially initiated injection innovator insurance
integrity intensity intention interface interfere interpret interrupt intervene interview introduce
invention inventory invisible irregular isolation jewellery knowledge landscape legendary liability
librarian lifestyle lightning listening literally lowercase machinery magnitude mainframe marketing
mechanism messenger migration miserable moderator narrative naturally necessary negotiate neighbour
newspaper nightmare nominated numerical objective obviously occupancy offensive operating operation
operative orchestra organized otherwise ourselves ownership paragraph partially passenger passwords
perfectly permanent personnel plaintext pollution portfolio potential practical precisely pregnancy
president primarily principal principle procedure processor producing professor programme prominent
promising promotion protected providing provision publisher qualified questions realistic reasoning
reception recommend reduction reference reflected regarding registrar regularly regulator rejection
relevance religious remainder remaining remembers reporting represent reputable requested requiring
resulting retailers satisfied scheduled scientist secondary secretary selection sensitive sentiment
separated seriously signature situation something sometimes somewhere sovereign specially specified
spokesman sponsored statement statistic strategic structure submitted substance suffering suggested
supported supporter surprised suspected sustained technical technique telephone temporary territory
therefore thousands tolerance tradition transform translate transport treatment underline undermine
undertake universal upgrading uppercase vegetable violation voluntary wonderful worldwide yesterday
accordance additional appreciate assumption atmosphere attractive background basketball blockchain
characters ciphertext collection commercial conclusion conference connection considered consistent
continuing correspond decryption definitely definition democratic department depression difference
discussion electronic encryption enthusiasm especially everything everywhere experience expression
foundation generation government importance impossible impression incredible individual instrument
investment leadership limitation literature management membership mysterious particular philosophy
photograph politician population previously production proportion protection psychology punishment
reasonable recognized reflection regulation remarkable remembered repeatedly resistance resolution
restaurant revolution scientific statistics subsequent successful sufficient suggesting suggestion
surprising technology television themselves throughout understand understood university appropriate
association combination comfortable competition concentrate consequence considering cooperation
corporation demonstrate description destruction development distinction educational effectively
electricity engineering environment examination explanation fundamental immediately implication
improvement independent information institution instruction interesting investigate involvement
legislation maintenance mathematics measurement negotiation observation opportunity outstanding
performance perspective possibility preparation recognition remembering requirement responsible
significant substantial surrounding temperature traditional transaction uncertainty considerable
constitution construction contribution conversation disappointed distribution increasingly
independence intelligence manufacturer neighborhood nevertheless occasionally organization
particularly presentation professional relationship satisfaction significance specifically
approximately communication determination entertainment establishment extraordinary international
understanding unfortunately recommendation representative responsibility transportation
congratulations
"""


def _build_words(raw):
    """Kelime kümesi (+ ≥4 harfli köklerin yaygın çekimleri) ve _word_cover'ın önek kümeleri."""
    words = set(raw.split())
    for w in list(words):
        if len(w) < 4:
            continue
        if w.endswith("e"):
            words.update((w + "s", w + "d", w[:-1] + "ing"))
        elif w.endswith("y") and w[-2] not in "aeiou":
            words.update((w[:-1] + "ies", w[:-1] + "ied", w + "ing"))
        elif w.endswith(("s", "x", "ch", "sh")):
            words.update((w + "es", w + "ed", w + "ing"))
        else:
            words.update((w + "s", w + "ed", w + "ing"))
    return (frozenset(words),
            frozenset(w[:3] for w in words if len(w) > 3),
            frozenset(w[:5] for w in words if len(w) > 5),
            frozenset(w[:7] for w in words if len(w) > 7),
            max(map(len, words)))


# "a" ve "i" listede yok: tek harfliler yalnız ayraçla ayrılmış belirteçken sayılır.
_WORDS, _WPRE3, _WPRE5, _WPRE7, _WMAX = _build_words(_WORDS_RAW)


OPERATIONS = [
    AutoAnalyzeOp(), FrequencyOp(), ICOp(), EntropyOp(), CaesarBruteOp(), ChiSquareOp(),
]
