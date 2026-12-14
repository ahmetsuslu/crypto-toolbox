"""Tam Brute-Force'a özel ek adımlar (v1.38).

Otomatik analiz (Magic) bu modülü KULLANMAZ: Magic'in çözücü listesi (`DECODERS`), kaydırma
kümesi (`_SHIFTS`) ve hafif anahtarlı katmanı (`MAGIC_KEYED_FAMILIES`) değişmez. Buradaki
adımlar yalnız `unified_brute` içinden, açık olan aileler için çağrılır.

Her adım (ad, parametre metni, çıktı, kayıt, grup) beşlisidir:

* kayıt = (araç, parametreler, kesin mi) — `_make_step`'in beklediği biçim. Kesin değilse
  (araç temizlenmiş bayt gövdesine uygulandı) adım sonradan `_resolve_specs` ile doğrulanır.
* grup = None → çıktı TAM genişler (sonraki turda her çözücü + anahtarlı şifreler);
  bir ad ("shift", "trans", "bytes", "num", "ckey") → çıktı KISITLI genişler: yalnız anahtarsız
  çözücüler uygulanır ve aynı gruptan bir adım hemen ardından denenmez (kaydırma∘kaydırma,
  Rail∘Scytale, XOR∘ADD gibi taramaların çarpımı olmasın).

Taramalı adımlar (Affine, Rail Fence, tek bayt XOR…) en iyi k çıktıyı verir; kapılı adımlar
(URL, Polybius, Bacon…) yalnız girdi biçimine uyduğunda denenir.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter

from ..rawbytes import decode_lossless, encode_lossless

#: Varsayılanı KAPALI olan aileler (kayıtlı seçimde anahtar yoksa; `enabled=None` çağrıları da
#: bunları çalıştırmaz)
BRUTE_DEFAULT_OFF = frozenset({"legacy_block", "stream"})

#: v1.38'de eklenen aileler (BRUTE_FAMILIES'in sonuna eklenir)
EXTRA_FAMILIES = [
    ("transposition", "Transpozisyon (Rail Fence/Scytale/ters/süzme/konum)"),
    ("bytes", "Bayt işlemleri (tek bayt XOR, ±mod 256, ROL/ROR, NOT)"),
    ("legacy_block", "Eski blok şifreler (DES/3DES/Blowfish/CAST5) — yavaş"),
    ("stream", "Akış şifreleri (RC4/ChaCha20/Salsa20) — yavaş"),
]


#: Anahtarsız ek adımların araç adları (kodlama/gömülü blok aileleri; kaydırma, transpozisyon
#: ve bayt grupları hariç) — testler "kısıtlı adımdan sonra yalnız anahtarsız adım" kuralını
#: bununla denetler
KEYLESS_TOOL_NAMES = frozenset({
    "URL kodlama", "HTML varlıkları", "Quoted-Printable", "Sıkıştırma aç", "Base36", "Base62",
    "Ters çevir", "ASCII85 / Base85", "Sekizli (Octal)", "Polybius karesi",
    "Taban / hex çevirici", "İki sembollü ikili (a/b → metin)", "Bacon şifresi",
    "Kod sayfası dönüştür (EBCDIC…)", "Büyük tamsayı ↔ bayt",
    "★ Harf→rakam→büyük tamsayı→bayt (tek adım)", "Blok çıkar (bilinen biçim)",
})


def family_default(key: str) -> bool:
    """Ailenin varsayılan durumu (kayıtlı seçim yoksa)."""
    return key not in BRUTE_DEFAULT_OFF


#: Taramalı adımların verdiği çıktı sayısı (en iyi k)
TOP_K = 2
#: Uzun metin sınırları (adımlar kesilemez; Durdur'a geç yanıt vermesinler): Base36/62
#: çözümü ve transpozisyon / bayt taramaları bu uzunluğun üstünde denenmez
MAX_INT_LEN = 4096
MAX_SCAN_LEN = 20000
#: Four-square'de sıralı ikilisi denenen en çok başlangıç anahtarı (k·(k−1) ikili)
FSQ_MAX_KEYS = 12
#: Akış kipleri (CFB/OFB/CTR, RC4, ChaCha20…) her anahtarla çıktı verir: yalnız bu kadar
#: okunur çıktı kaydedilir
STREAM_MIN_PRINTABLE = 0.9

_ROT47_PLAIN_RE = re.compile(r"[A-Za-z0-9\s.,'\"!?\-]")
_RADIX_PREFIX_RE = re.compile(r"\b0[xXbBoO][0-9a-fA-F]")
_POLYBIUS_RE = re.compile(r"[1-5]{2}(?:\s*[1-5]{2})+")
_Z85_SET = frozenset("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
                     ".-:+=^!/*?&<>()[]{}@%$#")
_HEX_KEY_RE = re.compile(r"(?:[0-9a-fA-F]{2})+")

#: Harf→rakam alfabeleri (★ tek adım aracı): Magic'in kullandığı `oabcdefghi`/big dışında
_LETTER_ALPHABETS = ("oabcdefghi", "abcdefghij", "jabcdefghi", "jihgfedcba", "ihgfedcbao")

#: ROL n ≡ ROR (8 − n): yalnız sola döndürme denenir
_ROL_NS = range(1, 8)


def _param_names(op):
    return {p.name for p in op.params()}


def _iv_prefix_param(op):
    """Aracın "IV/nonce girdinin başında" bool parametresinin adı (yoksa None)."""
    for p in op.params():
        if p.ptype == "bool" and "başında" in (p.label or ""):
            return p.name
    return None


class ExtraCtx:
    """Bir aramanın ek adım bağlamı: araç örnekleri arama başına YENİ kurulur (iş parçacıkları
    arasında paylaşılmaz)."""

    def __init__(self, on, base_keys=()):
        from .encoding import (Ascii85Op, OctalOp, BaconOp, ROT47Op)
        from .classical import (CaesarOp, PolybiusOp, VigenereOp, GronsfeldOp, SubstitutionOp,
                                ColumnarOp, BifidOp, TrifidOp, HillOp, ADFGVXOp, FourSquareOp)
        from .transform import BigIntBytesOp, LetterBigIntOp, ABBinaryOp, RadixOp
        from .textops import DeinterleaveOp, SelectPositionsOp
        from .bitwise import AddSubOp, RotateOp, NotOp, XOROp
        from .codepage import TranscodeOp
        self.on = on
        self.a85, self.octal, self.bacon, self.rot47 = Ascii85Op(), OctalOp(), BaconOp(), ROT47Op()
        self.caesar, self.poly = CaesarOp(), PolybiusOp()
        self.vig, self.gro, self.sub, self.col = VigenereOp(), GronsfeldOp(), SubstitutionOp(), ColumnarOp()
        self.bif, self.tri, self.hill, self.adf, self.fsq = (BifidOp(), TrifidOp(), HillOp(),
                                                             ADFGVXOp(), FourSquareOp())
        self.bigint, self.letbig, self.ab, self.radix = (BigIntBytesOp(), LetterBigIntOp(),
                                                         ABBinaryOp(), RadixOp())
        self.deint, self.selpos = DeinterleaveOp(), SelectPositionsOp()
        self.addsub, self.rol, self.notop, self.xor = AddSubOp(), RotateOp(), NotOp(), XOROp()
        self.tc = TranscodeOp()
        self.bacon_syms = {"a_sym", "b_sym"} <= _param_names(self.bacon)
        try:
            from .modern import (AESOp, OpenSSLAESOp, DESOp, DES3Op, BlowfishOp, CAST5Op,
                                 RC4Op, ChaCha20Op, Salsa20Op, _HAVE)
        except Exception:
            _HAVE = False
        self.have_crypto = bool(_HAVE)
        if self.have_crypto:
            self.aes, self.osl = AESOp(), OpenSSLAESOp()
            self.des, self.tdes, self.bf, self.cast = DESOp(), DES3Op(), BlowfishOp(), CAST5Op()
            self.rc4, self.chacha, self.salsa = RC4Op(), ChaCha20Op(), Salsa20Op()
        # Four-square ikilileri: yalnız kullanıcının başlangıç anahtarları (tavanla)
        bk = [k for k in dict.fromkeys(base_keys) if k.strip()]
        self.fsq_truncated = len(bk) > FSQ_MAX_KEYS
        bk = bk[:FSQ_MAX_KEYS]
        self.fsq_pairs = [(a, b) for a in bk for b in bk if a != b]
        self._digs = {}

    def digests(self, key):
        d = self._digs.get(key)
        if d is None:
            kb = encode_lossless(key.encode("utf-8", "replace").decode("utf-8"))
            d = self._digs[key] = {"md5": hashlib.md5(kb).hexdigest(),
                                   "sha256": hashlib.sha256(kb).hexdigest()}
        return d


def _try(op, text, kw):
    try:
        r = op.run(text, kw)
    except Exception:
        return None
    return r if r and r != text else None


#: Anahtarlı klasik şifreler: çıktılarına ağır klasik varyantlar (Bifid periyotları, Trifid,
#: Hill, ADFGVX karesi, Four-square ikilileri, anahtarsız Bifid) bir daha uygulanmaz —
#: klasik∘klasik zincirinde bu varyantlar arama ağacını katlar, olasılıkları düşüktür
CLASSICAL_KEYED = frozenset({
    "Vigenère", "Beaufort", "Autokey", "Playfair", "Sütun transpozisyonu", "Four-square",
    "ADFGVX", "Bifid", "Gronsfeld", "Basit yerine koyma", "Straddling checkerboard", "Trifid",
    "Hill"})

#: Four-square ikililerinin denendiği metinler: girdi ya da anahtarsız çözücü çıktısı
_FSQ_AFTER = frozenset({
    "Base64", "Base32", "Base16 / Hex", "Base58 (Bitcoin)", "ASCII85 / Base85", "Base45",
    "İkili (Binary)", "Sekizli (Octal)", "Ondalık (char kodları)", "Mors kodu", "A1Z26",
    "URL kodlama", "HTML varlıkları", "Quoted-Printable", "Sıkıştırma aç", "Polybius karesi",
    "Blok çıkar (bilinen biçim)", "Kod sayfası dönüştür (EBCDIC…)", "Bacon şifresi",
    "İki sembollü ikili (a/b → metin)"})

_SHIFT_TABLES = [str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "".join(chr((i - sh) % 26 + 97) for i in range(26))
    + "".join(chr((i - sh) % 26 + 65) for i in range(26))) for sh in range(26)]


def _ioc(text):
    """Harflerin rastlaşma indisi (≥ 20 harf yoksa None). İngilizce ≈ 0.066, rastgele ≈ 0.038;
    tek alfabeli şifreler (Affine, Caesar…) değiştirmez."""
    c = Counter(ch for ch in text.lower() if "a" <= ch <= "z")
    n = sum(c.values())
    if n < 20:
        return None
    return sum(v * (v - 1) for v in c.values()) / (n * (n - 1))


def _decodes_readable(text):
    """Metnin bir bayt yorumu (Hex/Base64) okunur (≥ %85 yazdırılabilir) metin veriyor mu."""
    from . import analysis as A
    for fmt, body in A._byte_forms(text):
        try:
            raw = A._bytes_from(body, fmt)
        except Exception:
            continue
        if len(raw) >= 4 and A._printable_ratio(decode_lossless(raw)) >= 0.85:
            return True
    return False


def _keyword_alphabet(key, alphabet):
    """Anahtar kelimeden karışık alfabe: anahtarın (alfabede olan) karakterleri tekrarsız, sonra
    alfabenin kalanı."""
    seen = []
    for c in key.upper():
        if c in alphabet and c not in seen:
            seen.append(c)
    return "".join(seen) + "".join(c for c in alphabet if c not in seen)


# --------------------------------------------------------------------------- metin başına
def text_steps(text, ctx, prev_grp=None, poll=None, k=TOP_K, prev_name=None):
    """Anahtarsız ek adımlar (metin başına bir kez): [(ad, param, çıktı, kayıt, grup)].

    `prev_grp`: metni üreten adımın grubu (aynı gruptan adım denenmez); `prev_name`: o adımın
    araç adı (anahtarlı klasik şifre çıktısına ağır klasik varyantlar uygulanmaz)."""
    from . import analysis as A
    on = ctx.on
    out = []

    def add(op, label, kw, grp=None, exact=True, src=text, min_pr=0.0):
        if poll is not None and poll():
            return None
        r = _try(op, src, kw)
        if r is None:
            return None
        if min_pr and A._printable_ratio(r) < min_pr:
            return None
        out.append((op.name, label, r, (op, kw, exact), grp))
        return r

    t = text.strip()
    body = re.sub(r"\s", "", text)
    syms = set(body)
    # Magic'in ucuz adımları (URL, HTML, QP, sıkıştırma, ters Base64, Base36/62, gömülü bloklar)
    # bir kez hesaplanır; bloklar 'embedded', gerisi 'encoding' ailesine
    cheap = (A._magic_cheap(text, MAX_INT_LEN)
             if (on("encoding") or (on("embedded") and A.MAGIC_SIGNATURES)) else [])
    if on("encoding"):
        for nm, label, r, spec in cheap:
            if nm == A._BLOCK_NAME:
                continue
            if "Base36" in nm or "Base62" in nm:
                if A._printable_ratio(r) < 0.95 or not A._readable_ratio(r) >= 0.95:
                    continue
            op, kw, exact = spec
            out.append((nm, label, r, (op, kw, exact), None))
        # Z85
        if len(body) >= 5 and len(body) % 5 == 0 and syms <= _Z85_SET and not body.isalnum():
            add(ctx.a85, "tür=Z85", {"direction": "Decode", "variant": "Z85", "in_fmt": "UTF-8",
                                     "out_fmt": "UTF-8"}, min_pr=0.9)
        # Sekizli, ayraçsız 3'lü gruplar
        if len(body) >= 6 and len(body) % 3 == 0 and body == t and set(body) <= set("01234567"):
            add(ctx.octal, "ayraçsız", {"direction": "Decode", "delim": "", "in_fmt": "UTF-8",
                                        "out_fmt": "UTF-8"}, min_pr=0.9)
        # Polybius (anahtarsız): yalnız 1–5 rakam çiftleri
        if _POLYBIUS_RE.fullmatch(t) and len(body) % 2 == 0:
            add(ctx.poly, "anahtarsız", {"direction": "Decode", "key": "", "delim": ""})
        # Önekli taban (0x.. 0b.. 0o..)
        if _RADIX_PREFIX_RE.search(text):
            add(ctx.radix, "önekten → metin", {"from_base": "Oto (önekten)",
                                               "to_base": "Metin (UTF-8)", "upper": False,
                                               "prefix": False, "pad": False}, min_pr=0.9)
        # İki sembol: Bacon (5'li) ve genel iki sembollü ikili (8/7/5 bit, iki eşleme)
        if len(syms) == 2 and len(body) >= 5:
            s1, s2 = sorted(syms)
            for zero, one in ((s1, s2), (s2, s1)):
                for bits in (8, 7, 5):
                    if len(body) % bits:
                        continue
                    kw = {"direction": "Decode (a/b→metin)", "zero": zero, "one": one,
                          "bits": bits, "ignore_case": False}
                    add(ctx.ab, f"{zero}=0, {one}=1, {bits} bit", kw, min_pr=0.9)
                if len(body) % 5 == 0:
                    if ctx.bacon_syms:
                        kw = {"direction": "Decode", "a_sym": zero, "b_sym": one}
                        add(ctx.bacon, f"A={zero}, B={one}", kw)
                    elif {zero.upper(), one.upper()} == {"A", "B"} and zero.upper() == "A":
                        add(ctx.bacon, "A/B", {"direction": "Decode"})
        # EBCDIC: harfleri başka kod sayfasına yazılmış işaret bloğu
        from .codepage import ebcdic_letters, CODEPAGES
        found = ebcdic_letters(text)
        if found:
            cp, letters = found
            names = {v: kk for kk, v in CODEPAGES.items()}
            tkw = {"src": "Windows-1252 (Batı)", "dst": names.get(cp, cp)}
            if letters != text:
                out.append((ctx.tc.name, f"Windows-1252 → {tkw['dst']}", letters,
                            (ctx.tc, tkw, True), None))
        # Büyük tamsayı → bayt (10'luk / 8'lik), iki bayt sırası — kısıtlı genişler
        if len(body) >= 3 and body.isdigit():
            bases = [("10 (ondalık)", "10")]
            if set(body) <= set("01234567"):
                bases.append(("8 (sekizli)", "8"))
            for base, bl in bases:
                for endian in ("big", "little"):
                    if bl == "10" and endian == "big" and False:
                        continue
                    kw = {"direction": "Decode (sayı→bayt)", "base": base, "endian": endian,
                          "byte_fmt": "UTF-8"}
                    add(ctx.bigint, f"taban={bl}, {endian}-endian", kw, grp="num", min_pr=0.9)
        # Harf→rakam→büyük tamsayı→bayt: diğer alfabeler (+ little-endian)
        letters_only = re.sub(r"\s", "", text).lower()
        if len(letters_only) >= 6 and letters_only.isalpha():
            ls = set(letters_only)
            for alpha in _LETTER_ALPHABETS:
                if not ls <= set(alpha):
                    continue
                for endian in ("big", "little"):
                    if alpha == "oabcdefghi" and endian == "big":
                        continue        # Magic'in çözücüsü zaten dener (DECODERS)
                    kw = {"alphabet": alpha, "endian": endian, "byte_fmt": "UTF-8"}
                    add(ctx.letbig, f"alfabe={alpha}, {endian}-endian", kw, grp="num", min_pr=0.9)
    if on("embedded") and A.MAGIC_SIGNATURES:
        # Metindeki BÜTÜN bilinen bloklar (her biri ayrı çıktı)
        for nm, label, r, spec in cheap:
            if nm == A._BLOCK_NAME:
                op, kw, exact = spec
                out.append((nm, label, r, (op, kw, exact), None))
    if on("shifts") and prev_grp != "shift":
        # ROT47: yalnız düz metin karakterleri dışında işaret payı yüksek ASCII metinde
        if t and all(32 <= ord(c) <= 126 or c in "\r\n\t" for c in t):
            odd = sum(1 for c in body if not _ROT47_PLAIN_RE.match(c))
            if body and odd >= 0.15 * len(body):
                add(ctx.rot47, "—", {}, grp="shift")
        # Affine (311 anahtar, en iyi k) — yalnız harf sıklığı tek alfabeli şifreye uyan metinde
        # (rastlaşma indisi İngilizce'ye yakın; Base64/çok alfabeli çıktılar elenir)
        ioc = _ioc(text)
        if ioc is not None and ioc >= 0.055:
            for nm, label, r, spec, _perm in A._magic_leaf(text, k, poll, which={"aff"}):
                out.append((nm, label, r, spec, "shift"))
        # Caesar'ın atılan kaydırmaları: çıktının bayt yorumu (Base64/Hex) OKUNUR metin
        # veriyorsa (Base64 alfabesi kaydırmayla bozulmadığından yalnız biçim yetmez)
        # Ön koşul: metin Base64/Hex biçiminde ama kendi bayt yorumu okunur DEĞİL (kaydırılmış
        # kodlama); kaydırma hızlı tabloyla, araç kaydı sonradan doğrulanır
        if (any(c.isalpha() for c in t) and 16 <= len(body) <= 4096 and A._byte_forms(text)
                and not _decodes_readable(text)):
            got = 0
            for sh in range(1, 26):
                if got >= TOP_K or (poll is not None and poll()):
                    break
                r = text.translate(_SHIFT_TABLES[sh])
                if r != text and _decodes_readable(r):
                    kw = {"direction": "Decode", "shift": sh}
                    out.append((ctx.caesar.name, f"kaydırma={sh}", r, (ctx.caesar, kw, False),
                                "shift"))
                    got += 1
    long_text = len(text) > MAX_SCAN_LEN
    if on("transposition") and prev_grp != "trans" and not long_text:
        out += _transposition_steps(text, ctx, poll, k)
    if on("bytes") and prev_grp != "bytes" and not long_text:
        out += _byte_steps(text, ctx, poll, k)
    if (on("classical") and prev_grp is None and prev_name not in CLASSICAL_KEYED
            and A._alpha_ok(text)):
        # Bifid anahtarsız (düz 5×5 kare), bir kez; Four-square: başlangıç anahtarlarının
        # sıralı ikilileri. Harf metninde HER ZAMAN çıktı verirler: kısıtlı ("ckey") genişler
        add(ctx.bif, "anahtarsız", {"direction": "Decode", "key": "", "period": 0}, grp="ckey")
        # Four-square ikilileri yalnız girdinin kendisinde ve anahtarsız bir çözücünün
        # çıktısında (her harf metninde k·(k−1) çocuk üretir; derin turlarda ağacı katlar)
        fsq_here = prev_name is None or prev_name in _FSQ_AFTER
        for k1, k2 in (ctx.fsq_pairs if fsq_here else ()):
            if poll is not None and poll():
                break
            add(ctx.fsq, f"anahtar1={k1}, anahtar2={k2}",
                {"direction": "Decode", "key1": k1, "key2": k2}, grp="ckey")
    return out


def _transposition_steps(text, ctx, poll, k):
    """Rail Fence, Scytale, Ters çevir (Magic'in uç adımları) + Süzme ve Konum seç (en iyi k,
    yalnız metnin anlamını İYİLEŞTİRENLER)."""
    from . import analysis as A
    from .scoring import meaning
    out = []
    for nm, label, r, spec, _perm in A._magic_leaf(text, k, poll, which={"rev", "rail", "scy"}):
        out.append((nm, label, r, spec, "trans"))
    if poll is not None and poll():
        return out
    if not A._alpha_ok(text) or len(text) < 20 or A.encodedness(text) >= 1.0:
        return out      # kodlama ara çıktısı (Base64/hex…) süzülmez
    base = meaning(text)
    cands = []
    for stride in range(2, 9):
        for off in range(stride):
            if poll is not None and poll():
                return out
            kw = {"stride": stride, "mode": "Tek akış (offset'ten N'er)", "offset": off,
                  "sep": "\\n", "ignore_ws": False}
            r = _try(ctx.deint, text, kw)
            if r is not None and len(r) >= 8:
                cands.append((meaning(r), ctx.deint, f"adım={stride}, offset={off}", kw, r))
    sp = ctx.selpos
    for seq in sp.SEQS:
        for bas in sp.BASES:
            for mode in sp.MODES:
                if poll is not None and poll():
                    return out
                kw = {"seq": seq, "base": bas, "mode": mode, "ignore_ws": False}
                r = _try(sp, text, kw)
                if r is not None and len(r) >= 8:
                    cands.append((meaning(r), sp, f"{seq.split(' (')[0]}, {bas.split(' (')[0]}, "
                                                  f"{mode.split(' (')[0]}", kw, r))
    cands.sort(key=lambda c: -c[0])
    for m, op, label, kw, r in cands[:k]:
        if m > base:
            out.append((op.name, label, r, (op, kw, True), "trans"))
    return out


def _byte_steps(text, ctx, poll, k):
    """Bayt biçimlerinde (Hex/Base64 gövdesi + metnin kendi baytları) tek bayt XOR (Magic'in
    histogram seçimi), ±mod 256 (histogramla en iyi k), ROL 1–7 ve NOT; yalnız okunur çıktılar,
    anlam puanıyla en iyi k."""
    from . import analysis as A
    from .scoring import meaning
    out = []
    for nm, label, r, spec, _perm in A._magic_leaf(text, k, poll, which={"xor"}):
        out.append((nm, label, r, spec, "bytes"))
    forms = [(fmt, b) for fmt, b in A._byte_forms(text)] + [("UTF-8", text)]
    cands = []
    for fmt, body in forms:
        if poll is not None and poll():
            break
        try:
            raw = A._bytes_from(body, fmt) if fmt != "UTF-8" else encode_lossless(text)
        except Exception:
            continue
        if len(raw) < 4:
            continue
        exact = fmt == "UTF-8"
        src = text if exact else body

        def cand(op, label, kw, rr):
            if rr and rr != text and A._printable_ratio(rr[:512]) >= 0.85:
                cands.append((meaning(rr), op, label, kw, rr, exact))

        # ±mod 256: histogramla en iyi k kaydırma (Topla n ≡ Çıkar 256−n)
        top = Counter(raw).most_common(32)
        scored = sorted(((sum(c * A._XOR_W[(b + n) & 0xFF] for b, c in top), n)
                         for n in range(1, 256)), reverse=True)
        for _sc, n in scored[:k]:
            kw = {"op": "Topla", "n": n, "in_fmt": fmt, "out_fmt": "UTF-8"}
            cand(ctx.addsub, f"+{n} (mod 256), {fmt} girdi", kw,
                 decode_lossless(bytes((b + n) & 0xFF for b in raw)))
        for n in _ROL_NS:
            kw = {"dir": "Sol (ROL)", "n": n, "in_fmt": fmt, "out_fmt": "UTF-8"}
            cand(ctx.rol, f"ROL {n}, {fmt} girdi", kw,
                 decode_lossless(bytes(((b << n) | (b >> (8 - n))) & 0xFF for b in raw)))
        kw = {"in_fmt": fmt, "out_fmt": "UTF-8"}
        cand(ctx.notop, f"{fmt} girdi", kw, decode_lossless(bytes(~b & 0xFF for b in raw)))
        del src
    cands.sort(key=lambda c: -c[0])
    for _m, op, label, kw, r, exact in cands[:k]:
        out.append((op.name, label, r, (op, kw, exact), "bytes"))
    return out


# --------------------------------------------------------------------------- anahtar başına
def keyed_steps(text, key, ctx, base, forms=(), poll=None, prev_name=None):
    """Anahtarlı ek denemeler (bir metin × bir anahtar): [(ad, param, çıktı, kayıt, grup)].

    Klasik varyantlar (Variant Beaufort, anahtar kelimeli alfabe, Bifid periyotları, Trifid,
    Hill, ADFGVX karesi, harf dışı sütun) harf metninde her anahtarla çıktı verir: arama ağacını
    çarpmasınlar diye çıktıları KISITLI ("ckey") genişler. Şifre çözümleri (AES, OpenSSL, eski
    blok, akış, hex XOR) çoğunlukla başarısız olur ya da okunurluk süzgecinden geçer: tam.

    `base`: anahtar kullanıcının başlangıç anahtarı ya da onların birleşimi mi. Anahtar başına
    ÇOĞALTAN denemeler (Bifid periyotları, Trifid, Hill, ADFGVX karesi, AES akış kipleri,
    OpenSSL türetmeleri, isteğe bağlı aileler) yalnız bunlarla yapılır; aramanın kendi
    bulduğu (terfi eden) anahtarlar bugünkü kümeyle sınırlı kalır."""
    from . import analysis as A
    on = ctx.on
    out = []

    def add(name, label, op, kw, src=text, exact=True, min_pr=0.0, grp=None):
        if poll is not None and poll():
            return
        r = _try(op, src, kw)
        if r is None:
            return
        if min_pr and A._printable_ratio(r) < min_pr:
            return
        out.append((name, label, r, (op, kw, exact), grp))

    alpha = A._alpha_ok(text)
    if on("classical"):
        if alpha:
            add("Vigenère", f"anahtar={key}, ters yön (Variant Beaufort)", ctx.vig,
                {"direction": "Encode", "key": key}, grp="ckey")
            if not key.isdigit() and sum(c.isdigit() for c in key) >= 2:
                # araç rakam dışını atar: harf metninde her zaman çıktı verir → kısıtlı
                add("Gronsfeld", f"anahtar={key}", ctx.gro, {"direction": "Decode", "key": key},
                    grp="ckey")
            letters = re.sub(r"[^A-Za-z]", "", key)
            if len(set(letters.upper())) >= 3 and len(set(letters.upper())) < 26:
                abc = _keyword_alphabet(letters, "ABCDEFGHIJKLMNOPQRSTUVWXYZ")
                add("Basit yerine koyma", f"anahtar kelime={key} → {abc}", ctx.sub,
                    {"direction": "Decode", "key": abc}, grp="ckey")
        elif base and len(text) >= 4:
            # Sütun transpozisyonu harf dışı metinde de (saf permütasyon)
            add("Sütun transpozisyonu", f"anahtar={key}", ctx.col,
                {"direction": "Decode", "key": key, "pad": ""}, grp="ckey")
        if base and alpha and prev_name not in CLASSICAL_KEYED:
            for per in (5, 7, 10):
                add("Bifid", f"anahtar={key}, periyot={per}", ctx.bif,
                    {"direction": "Decode", "key": key, "period": per}, grp="ckey")
            tabc = _keyword_alphabet(key, "ABCDEFGHIJKLMNOPQRSTUVWXYZ.")
            if len(text) >= 3:
                n_let = sum(1 for c in text.upper() if c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ.")
                for per in (5, 7, 10, n_let):
                    if per >= 1:
                        add("Trifid", f"anahtar={key} → {tabc}, periyot={per}", ctx.tri,
                            {"direction": "Decode", "key": tabc, "period": per}, grp="ckey")
            hl = re.sub(r"[^A-Za-z]", "", key)
            if len(hl) in (4, 9, 16):
                add("Hill", f"matris={hl.upper()}", ctx.hill,
                    {"direction": "Decode", "matrix": hl.upper(), "pad": ""}, grp="ckey")
            sq = _keyword_alphabet(re.sub(r"[^A-Za-z0-9]", "", key),
                                   "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
            add("ADFGVX", f"kare={sq}, anahtar={key}", ctx.adf,
                {"direction": "Decode", "square": sq, "key": key}, grp="ckey")
    if not ctx.have_crypto:
        return out
    digs = ctx.digests(key)
    if on("xor") and len(key) >= 2 and len(key) % 2 == 0 and _HEX_KEY_RE.fullmatch(key):
        # çift uzunlukta hex anahtar = hex bayt anahtarı
        add("XOR (anahtarlı)", f"anahtar={key} [hex bayt]", ctx.xor,
            {"key": key, "key_fmt": "Hex", "in_fmt": "UTF-8", "out_fmt": "UTF-8"})
        for infmt, bd in forms:
            add("XOR (anahtarlı)", f"anahtar={key} [hex bayt], {infmt} girdi", ctx.xor,
                {"key": key, "key_fmt": "Hex", "in_fmt": infmt, "out_fmt": "UTF-8"},
                src=bd, exact=False)
    bforms = [f for f, _b in forms if f in ("Base64", "Hex")]
    if on("aes"):
        aes = ctx.aes
        hexkey = bool(_HEX_KEY_RE.fullmatch(key)) and len(key) in (32, 48, 64)
        if hexkey:
            for mode in ("ECB", "CBC"):
                for infmt in bforms:
                    add("AES", f"mod={mode}, anahtar={key} [hex], {infmt}, IV=0", aes,
                        {"direction": "Decrypt", "key": key, "key_fmt": "Hex", "mode": mode,
                         "iv": "0" * 32, "iv_fmt": "Hex", "padding": True, "in_fmt": infmt,
                         "out_fmt": "UTF-8"})
        keys = []
        if len(encode_lossless(key)) in (16, 24, 32):
            keys.append((key, key, "UTF-8"))
        keys += [(f"md5({key})", digs["md5"], "Hex"), (f"sha256({key})", digs["sha256"], "Hex")]
        if hexkey:
            keys.append((f"{key} [hex]", key, "Hex"))
        ivp = _iv_prefix_param(aes)
        for klabel, kval, kfmt in keys:
            if ivp:
                # CBC, IV = şifreli metnin ilk bloğu (yaygın zarf) — HER anahtarla (eskiden
                # kayıtsız yoldu; dolgu denetimiyle çoğunlukla hemen elenir). Eski yol gibi
                # ayraçlı hex ('aa:bb:…') de: araç Hex girdide hex dışını atar
                for infmt in ("Base64", "Hex"):
                    add("AES", f"mod=CBC, anahtar={klabel}, {infmt}, IV=ön16", aes,
                        {"direction": "Decrypt", "key": kval, "key_fmt": kfmt, "mode": "CBC",
                         "iv": "0" * 32, "iv_fmt": "Hex", "padding": True, "in_fmt": infmt,
                         "out_fmt": "UTF-8", ivp: True})
            if not base:
                continue
            # akış kipleri (her anahtarla çıktı verirler): yalnız temel anahtarlar, okunur çıktı
            for mode in ("CFB", "OFB", "CTR"):
                for infmt in bforms:
                    kw = {"direction": "Decrypt", "key": kval, "key_fmt": kfmt, "mode": mode,
                          "iv": "0" * 32, "iv_fmt": "Hex", "padding": False,
                          "in_fmt": infmt, "out_fmt": "UTF-8"}
                    add("AES", f"mod={mode}, anahtar={klabel}, {infmt}, IV=0", aes, kw,
                        min_pr=STREAM_MIN_PRINTABLE)
                    if ivp:
                        add("AES", f"mod={mode}, anahtar={klabel}, {infmt}, IV=ön16", aes,
                            dict(kw, **{ivp: True}), min_pr=STREAM_MIN_PRINTABLE)
    if on("openssl") and base:
        salted = A._salted_format(text)
        if salted:
            for pw_label, pw in ((f"sha256hex({key})", digs["sha256"]), (key, key)):
                for cipher, md in (("aes-128-cbc", "sha256"), ("aes-192-cbc", "sha256"),
                                   ("aes-128-cbc", "md5"), ("aes-192-cbc", "md5"),
                                   ("aes-256-cbc", "sha1"), ("aes-256-cbc", "sha512")):
                    kw = {"direction": "Decrypt", "password": pw, "cipher": cipher, "md": md,
                          "kdf": "EVP_BytesToKey", "iter": 10000, "strict_pad": True,
                          "in_fmt": salted, "out_fmt": "UTF-8"}
                    add("OpenSSL AES (enc -pass)", f"parola={pw_label}, {cipher}, md={md}",
                        ctx.osl, kw)
    if on("legacy_block") and base and bforms:
        kb = encode_lossless(key)
        for op, bsz, sizes in ((ctx.des, 8, (8,)), (ctx.tdes, 8, (16, 24)),
                               (ctx.bf, 8, tuple(range(4, 57))), (ctx.cast, 8, tuple(range(5, 17)))):
            ivp = _iv_prefix_param(op)
            cands = []
            if len(kb) in sizes:
                cands.append((key, key, "UTF-8"))
            for dname in ("md5", "sha256"):
                hx = digs[dname]
                for n in sorted(sizes, reverse=True):
                    if 2 * n <= len(hx):
                        cands.append((f"{dname}({key})[:{n}]", hx[:2 * n], "Hex"))
                        break
            for klabel, kval, kfmt in cands:
                for mode in ("ECB", "CBC"):
                    for infmt in bforms:
                        kw = {"direction": "Decrypt", "key": kval, "key_fmt": kfmt, "mode": mode,
                              "iv": "0" * (2 * bsz), "iv_fmt": "Hex", "padding": True,
                              "strict_pad": True, "in_fmt": infmt, "out_fmt": "UTF-8"}
                        add(op.name, f"mod={mode}, anahtar={klabel}, {infmt}, IV=0", op, kw)
                        if mode == "CBC" and ivp:
                            add(op.name, f"mod=CBC, anahtar={klabel}, {infmt}, IV=ön{bsz}", op,
                                dict(kw, **{ivp: True}))
    if on("stream") and base and bforms:
        for klabel, kval, kfmt in ((key, key, "UTF-8"), (f"md5({key})", digs["md5"], "Hex"),
                                   (f"sha256({key})", digs["sha256"], "Hex")):
            for infmt in bforms:
                add(ctx.rc4.name, f"anahtar={klabel}, {infmt}", ctx.rc4,
                    {"direction": "Decrypt", "key": kval, "key_fmt": kfmt, "in_fmt": infmt,
                     "out_fmt": "UTF-8"}, min_pr=STREAM_MIN_PRINTABLE)
        for op in (ctx.chacha, ctx.salsa):
            ivp = _iv_prefix_param(op)
            # ChaCha20 baştaki nonce 8 ya da 12 bayt olabilir (aracın seçeneği)
            plens = ("8", "12") if "prefix_nonce_len" in _param_names(op) else (None,)
            for infmt in bforms:
                kw = {"direction": "Decrypt", "key": digs["sha256"], "key_fmt": "Hex",
                      "nonce": "0" * 16, "nonce_fmt": "Hex", "in_fmt": infmt, "out_fmt": "UTF-8"}
                add(op.name, f"anahtar=sha256({key}), {infmt}, nonce=0", op, kw,
                    min_pr=STREAM_MIN_PRINTABLE)
                if ivp:
                    for pl in plens:
                        kw2 = dict(kw, **{ivp: True})
                        if pl:
                            kw2["prefix_nonce_len"] = pl
                        add(op.name, f"anahtar=sha256({key}), {infmt}, nonce=önek"
                                     + (f" ({pl} bayt)" if pl else ""), op, kw2,
                            min_pr=STREAM_MIN_PRINTABLE)
    return out
