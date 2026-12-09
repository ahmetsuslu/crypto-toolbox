"""Otomatik analiz (Magic) için anlam puanı.

`meaning(metin)` 0..1 arası "bu metin anlamlı bir son çıktı mı" puanıdır:
    meaning = max(dil puanı, biçim puanı) × okunurluk kapısı
    dil puanı = max(İngilizce (_english_score, değişmez), Türkçe (tr_score))
    biçim puanı = bilinen biçimler (64 haneli hex, Base58Check adres/WIF, bech32, URL, JSON, kod)

Sıralama puanı: magic_rank(rd, meaning, adım) = 0.15·rd + 0.85·meaning − 0.01·(adım − 1).

Tam Brute-Force ve "İkili dizi → metin" bu modülü KULLANMAZ; `_english_score` değişmez.
Tablolar içe aktarmada bir kez kurulur ve salt okunurdur (iş parçacığından kilitsiz okunur).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter

from .analysis import (_english_score, _printable_ratio, _readable_ratio, _STEP_PENALTY,
                       _caesar_sample)
from . import _quadgrams, _quadgrams_tr

#: `ranked` eşiği: meaning bunun altındaysa aday "diğer okunur çıktılar"a gider.
MEANING_MIN = 0.45

#: Uzun metin puanlanırken metne eşit aralıklarla yayılmış küçük dilimlerden ≈ 4096
#: karakterlik ÖRNEK alınır (Caesar seçimindeki örnekle aynı; puan bir istatistiktir ve
#: 480 KB'lık bir çıktıyı her çözücüde baştan sona puanlamak saniyeler sürer).
#: Çıktının kendisi kısaltılmaz; yalnız puanı örnekten hesaplanır.
def sample(text):
    """Puanlama örneği: uzun metinde yayılmış dilimler, kısa metnin kendisi."""
    return _caesar_sample(text)


# --------------------------------------------------------------------------- #
# İngilizce dörtlü harf tablosu (yalnız Türkçe puanının pahalı adımına KAPI olarak)
# --------------------------------------------------------------------------- #
def _load_quadgrams(mod):
    total = mod.TOTAL
    table = {}
    for tok in mod.DATA.split():
        table[tok[:4]] = math.log10(int(tok[4:]) / total)
    return table, math.log10(0.1 / total)


_QUAD, _QUAD_FLOOR = _load_quadgrams(_quadgrams)
_LET = re.compile(r"[a-z]+")

#: Türkçe DP'si yalnız dörtlü ortalaması bu değerin üstündeyse (ya da Türkçe harf varsa) koşar.
_QUAD_GATE = -6.25


def quad_avg(text):
    """Harf akışı boyunca dörtlü başına ortalama log10 olasılık (yoksa None)."""
    s = "".join(_LET.findall(text.lower()))
    n = len(s) - 3
    if n < 1:
        return None
    g = _QUAD.get
    f = _QUAD_FLOOR
    tot = 0.0
    for i in range(n):
        tot += g(s[i:i + 4], f)
    return tot / n


# --------------------------------------------------------------------------- #
# Türkçe
# --------------------------------------------------------------------------- #
_TR_FOLD = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛI", "cgiosuaiuCGIOSUAIUI")
_TR_SPECIAL = frozenset("çğıöşüÇĞİÖŞÜ")

# Sık Türkçe kelimeler ve kökler (ASCII'ye katlanmış). Kökler ≥ 3 harf, ek zinciriyle eşlenir.
TR_WORDS = frozenset("""
ve ile bir bu su o da de ki mi mu ne ama icin gibi daha cok en her hic hem ya veya ise
olarak sonra once kadar gore diye bile artik simdi bugun yarin dun burada orada nasil neden
niye hangi kim nerede evet hayir tamam lutfen tesekkur merhaba selam iyi kotu guzel buyuk
kucuk yeni eski uzun kisa ben sen biz siz onlar bana sana ona bize size bizim sizin benim senin
onun degil var yok cunku eger ancak fakat yani zaten bazen hep belki
""".split())
TR_STEMS = frozenset("""
gel git yap ol ver al bak gor bil iste soyle konus oku yaz dinle anla bekle calis
baslat basla bitir kullan dene ac kapat sev duy dus kal otur kos yuru dur don bul
gun gece sabah aksam hafta ay yil saat zaman dakika ev okul is sehir ulke yol kapi
pencere masa kitap defter kalem bilgisayar telefon program dosya sifre anahtar mesaj
cevap soru sonuc hata sistem uygulama arac kutu kod veri metin dil insan cocuk anne baba
kardes arkadas ogretmen ogrenci doktor yemek su cay kahve ekmek para fiyat banka hesap
cuzdan adres sayfa bulmaca cozum ipucu gizli acik guvenli onemli gerekli mumkun kolay zor
hizli yavas sicak soguk hava yagmur kar gunes deniz dag orman agac cicek kus kedi kopek
toplanti proje rapor plan karar durum sorun yardim bilgi haber dunya turk turkiye istanbul
ankara izmir universite ders sinav odev ogle aksam yemegi yiyecek icecek alisveris pazar
""".split())
TR_SUFFIXES = frozenset("""
lar ler in un nin nun im um imiz umuz iniz unuz iz uz si su sa se de da te ta den dan ten tan
ye ya yi yu yor iyor uyor mak mek ma me dir dur tir tur ki li lu siz suz ce ca ci cu lik luk
mis mus acak ecek di du ti tu ken le la ini unu ina una inde unda inden undan dik duk tik tuk
ip up arak erek ince unca sin sun eli ali abil ebil
""".split())
_TR_MAXSUF = max(map(len, TR_SUFFIXES))
_TR_TOK = re.compile(r"[a-zçğıöşüâîû]+")

# Türkçe dörtlü harf tablosu (Türk kanunlarının resmî metninden; bkz. tools/gen_quadgrams.py)
_TR_QUAD, _TR_QUAD_FLOOR = _load_quadgrams(_quadgrams_tr)
_TR_LET = re.compile(r"[a-zçğıöşü]+")
#: Türkçe dörtlü ortalamasının 0..1'e izdüşüm aralığı (log10). Ayar yalnız eğitim metni ve
#: eşik külliyatıyla yapıldı; tutma kümesi (Anayasa cümleleri) ayarda kullanılmadı.
_TR_QUAD_LO, _TR_QUAD_HI = -6.2, -4.4

# Türkçe harf sıklığı (küçük bir Türkçe örnek metinden hesaplanmış oranlar)
TR_FREQ = {'a': 0.13891, 'b': 0.0284, 'c': 0.00998, 'd': 0.04758, 'e': 0.07828, 'f': 0.00537,
           'g': 0.01381, 'h': 0.01305, 'i': 0.07751, 'j': 0.0023, 'k': 0.05372, 'l': 0.04375,
           'm': 0.03991, 'n': 0.07291, 'o': 0.0284, 'p': 0.01074, 'r': 0.06754, 's': 0.02456,
           't': 0.03684, 'u': 0.02993, 'v': 0.01151, 'y': 0.03223, 'z': 0.01612,
           '\xe7': 0.01765, '\xf6': 0.00921, '\xfc': 0.02302, 'ğ': 0.01842,
           'ı': 0.03914, 'ş': 0.00921}
_TR_NORM = math.sqrt(sum(v * v for v in TR_FREQ.values()))


def _cred(k):
    """Kısa eşleşmeler (3–4 harf) tesadüfe açık: harf başına daha az sayılır."""
    return k * (0.6 if k == 3 else 0.9 if k == 4 else 1.0) if k >= 3 else k * 0.3


def _tr_tok_cover(f):
    """Bitişik (ASCII'ye katlanmış) belirtecin kök + ek zinciri / kelime ile kapsanması (DP)."""
    n = len(f)
    best = [0.0] * (n + 1)
    for i in range(n):
        b = best[i]
        if b > best[i + 1]:
            best[i + 1] = b
        for k in range(2, min(10, n - i) + 1):
            w = f[i:i + k]
            if w in TR_WORDS and b + _cred(k) > best[i + k]:
                best[i + k] = b + _cred(k)
            if k >= 3 and w in TR_STEMS:
                j = i + k
                c = b + _cred(k)
                if c > best[j]:
                    best[j] = c
                for _ in range(3):          # ek zinciri (en çok 3 ek)
                    hit = False
                    for m in range(min(_TR_MAXSUF, n - j), 0, -1):
                        if f[j:j + m] in TR_SUFFIXES:
                            j += m
                            c += m
                            if c > best[j]:
                                best[j] = c
                            hit = True
                            break
                    if not hit:
                        break
    return best[n]


def _tr_lower(text):
    return text.replace("I", "ı").replace("İ", "i").lower()


def _tr_fold_lower(text):
    """Dörtlü tablosunun anahtar biçimi: Türkçe küçük harf, şapkalı ünlüler düz."""
    return (_tr_lower(text).replace("i\u0307", "i")
            .replace("â", "a").replace("î", "i").replace("û", "u"))


def tr_quad_score(text, K=6.0):
    """0..1 Türkçe dörtlü harf benzerliği. Kısa metin K sözde-gözlemle alt sınıra çekilir
    (tesadüf patlamasın); harf yoğunluğu (rakam/sembol gürültüsü) cezalandırılır."""
    low = _tr_fold_lower(text)
    s = "".join(_TR_LET.findall(low))
    n = len(s) - 3
    if n < 1:
        return 0.0
    g = _TR_QUAD.get
    f = _TR_QUAD_FLOOR
    tot = 0.0
    for i in range(n):
        tot += g(s[i:i + 4], f)
    lo, hi = _TR_QUAD_LO, _TR_QUAD_HI
    a = (tot + lo * K) / (n + K)
    x = (a - lo) / (hi - lo)
    L = sum(1 for ch in low if ch.isalpha())
    lf = (L + sum(map(str.isspace, low))) / max(1, len(low))
    # harf dışı karakter cezası İngilizce puandakinden sert (lf²): URL/yol benzeri metinlerin
    # kaydırması Türkçe dörtlülere tesadüfen uyabiliyor
    v = max(0.0, min(1.0, x)) * lf * lf
    body = text.strip()
    if len(body) > 20 and not any(c.isspace() for c in body) and not body.isalnum():
        v *= 0.85       # boşluksuz + noktalamalı (URL/yol benzeri) metin cümle değildir
    return v


def tr_score(text):
    """0..1 Türkçe-benzerlik: max(dörtlü harf benzerliği, kök/kelime puanı)."""
    q = tr_quad_score(text)
    if q >= MEANING_MIN:
        return q
    return max(q, tr_stem_score(text))


def tr_stem_score(text):
    """0..1 Türkçe-benzerlik: kelime/kök kapsama + harf sıklığı kosinüsü + Türkçe harf oranı."""
    low = _tr_lower(text)
    toks = _TR_TOK.findall(low)
    L = sum(len(t) for t in toks)
    if L < 3:
        return 0.0
    cov = 0.0
    for t in toks:
        f = t.translate(_TR_FOLD)
        if f in TR_WORDS:
            cov += len(t)
        elif len(f) >= 3:
            cov += _tr_tok_cover(f)
    cov /= L
    c = Counter(ch for ch in low if ch.isalpha())
    dot = sum(v * TR_FREQ.get(k, 0.0) for k, v in c.items())
    nq = math.sqrt(sum(v * v for v in c.values()))
    cos = dot / (nq * _TR_NORM) if nq else 0.0
    cos_s = max(0.0, min(1.0, (cos - 0.55) / 0.35))
    sp = sum(1 for ch in text if ch in _TR_SPECIAL)
    sp_s = min(1.0, sp / max(1, len(text)) / 0.04)        # Türkçede ~%5–8 özel harf
    cov_s = max(0.0, min(1.0, (cov - 0.15) / 0.65))
    lf = (L + sum(map(str.isspace, low))) / max(1, len(low))
    raw = 0.65 * cov_s + 0.20 * cos_s + 0.15 * sp_s
    shrink = min(1.0, L / 12.0)                            # çok kısa metinde güven düşük
    return max(0.0, min(1.0, raw * lf * math.sqrt(lf) * shrink))


def lang_score(text):
    """Dil puanı: max(_english_score, Türkçe). İngilizce dörtlü ortalaması yalnız Türkçe kök
    DP'sinin (pahalı) kapısıdır, İngilizce puana karışmaz."""
    e = _english_score(text)
    if e >= 0.6:
        return e
    q = tr_quad_score(text)
    if q >= MEANING_MIN:
        return max(e, q)
    if not any(ch in _TR_SPECIAL for ch in text):
        a = quad_avg(text)
        if a is None or a < _QUAD_GATE:
            return max(e, q)
    return max(e, q, tr_stem_score(text))


# --------------------------------------------------------------------------- #
# Biçim tanıyıcılar
# --------------------------------------------------------------------------- #
_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_B58I = {c: i for i, c in enumerate(_B58)}


def b58decode_check(s):
    """Base58Check gövdesi (sağlama toplamı doğruysa), değilse None."""
    if not s or len(s) > 120 or any(c not in _B58I for c in s):
        return None
    n = 0
    for c in s:
        n = n * 58 + _B58I[c]
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    raw = b"\0" * (len(s) - len(s.lstrip("1"))) + raw
    if len(raw) < 5:
        return None
    body, chk = raw[:-4], raw[-4:]
    if hashlib.sha256(hashlib.sha256(body).digest()).digest()[:4] != chk:
        return None
    return body


_BECH = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def _bech32_polymod(values):
    gen = (0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3)
    chk = 1
    for v in values:
        b = chk >> 25
        chk = (chk & 0x1ffffff) << 5 ^ v
        for i in range(5):
            chk ^= gen[i] if ((b >> i) & 1) else 0
    return chk


def bech32_ok(s):
    if s.lower() != s and s.upper() != s:
        return False
    s = s.lower()
    if not s.startswith(("bc1", "tb1")) or not (14 <= len(s) <= 90):
        return False
    hrp, data = s[:2], s[3:]
    if any(c not in _BECH for c in data):
        return False
    vals = [ord(x) >> 5 for x in hrp] + [0] + [ord(x) & 31 for x in hrp] + [_BECH.index(c) for c in data]
    return _bech32_polymod(vals) in (1, 0x2bc830a3)


_URL = re.compile(r"^(?:(?:https?|ftp)://)?(?:www\.)?[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?"
                  r"(?:\.[a-z0-9-]{1,63})*\.(?:com|org|net|io|edu|gov|tr|de|uk|info|co|me|dev|app"
                  r"|xyz|ai|us|eu|ru|cn|jp|fr|it|nl|biz|onion|bit)(?::\d{1,5})?(?:/[^\s]*)?$", re.I)
_HEX64 = re.compile(r"^(?:0x)?[0-9a-fA-F]{64}$")
_CODE_KW = re.compile(r"\b(?:def|return|function|class|import|const|let|var|if|else|for|while"
                      r"|print|int|void|public|static|self|None|null|true|false)\b")

#: Biçim adları (puan dökümünde gösterilir)
FORMAT_LABELS = {"hex64": "64 haneli hex", "hex64-text": "okunur metnin hex'i",
                 "btc-addr": "Bitcoin adresi", "wif": "WIF özel anahtar",
                 "base58check": "Base58Check", "bech32": "bech32 adresi", "url": "URL",
                 "json": "JSON", "code": "kod"}


def format_detect(text):
    """(biçim, güven 0..1). Güven "bu metin anlamlı bir son çıktı" güvenidir.

    Hex64 tuzağı: gövdesi okunur metne çözülen 64 hex ya da Base58Check bir ARA çıktıdır
    (kodlanmış metin), anahtar/özet değil → düşük puan."""
    t = text.strip()
    if not t:
        return None, 0.0
    if _HEX64.match(t):
        raw = bytes.fromhex(t[2:] if t[:2].lower() == "0x" else t)
        if _printable_ratio(raw.decode("latin-1")) >= 0.9:
            return "hex64-text", 0.05
        return "hex64", 0.9
    if " " not in t and 25 <= len(t) <= 112:
        body = b58decode_check(t)
        if body is not None and len(body) > 4 and _printable_ratio(body.decode("latin-1")) >= 0.9:
            body = None          # Base58Check ile kodlanmış okunur metin: ara çıktı
        if body is not None:
            v = body[0]
            if len(body) == 21 and v in (0x00, 0x05, 0x6f, 0xc4):
                return "btc-addr", 1.0
            if v == 0x80 and len(body) in (33, 34):
                return "wif", 1.0
            return "base58check", 0.95
        if bech32_ok(t):
            return "bech32", 1.0
    if _URL.match(t) and ("/" in t or "www." in t.lower() or t.lower().startswith("http")
                          or re.search(r"[a-z]{3,}\.(?:com|org|net|io)$", t.lower())):
        return "url", 0.95
    if t[:1] in "{[" and t[-1:] in "}]":
        try:
            v = json.loads(t)
            if isinstance(v, (dict, list)) and len(v) >= 1:
                return "json", 0.9
        except Exception:
            pass
    kw = len(_CODE_KW.findall(t))
    punct = sum(t.count(ch) for ch in "(){};=:[]")
    if kw >= 2 and punct >= 3 and _printable_ratio(t) >= 0.98:
        return "code", min(0.85, 0.40 + 0.05 * kw + 0.02 * punct)
    return None, 0.0


def format_score(text):
    return format_detect(text)[1]


# --------------------------------------------------------------------------- #
# Birleşik puanlar
# --------------------------------------------------------------------------- #
def meaning(text, perm=False):
    """Anlam puanı 0..1: max(dil, biçim) × okunurluk kapısı.

    perm=True (Ters çevir, Rail, Scytale, Spiral gibi permütasyon adımlarının çıktısı): yalnız
    dil puanı; biçim puanı kullanılmaz (64 hex'in permütasyonu yine "64 hex" görünür)."""
    if not perm:
        f = format_score(text)
        if f >= 0.9:
            return f
    else:
        f = 0.0
    t = sample(text)
    rd = _readable_ratio(t)
    return max(lang_score(t), f) * (rd if rd < 0.98 else 1.0)


def score_parts(text, perm=False):
    """Puan dökümü: {'en', 'tr', 'format', 'format_label', 'rd', 'meaning'}."""
    fmt, fsc = (None, 0.0) if perm else format_detect(text)
    t = sample(text)
    return {"en": _english_score(t), "tr": tr_score(t), "format": fsc,
            "format_label": FORMAT_LABELS.get(fmt, "") if fmt else "",
            "rd": _readable_ratio(t), "meaning": meaning(text, perm)}


def magic_rank(rd, mean, steps):
    """Magic sıralama puanı: 0.15·okunurluk + 0.85·anlam − adım cezası."""
    return max(0.0, 0.15 * rd + 0.85 * mean - _STEP_PENALTY * (steps - 1))
