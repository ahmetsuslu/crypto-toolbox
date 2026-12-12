"""Sayısal/temsil dönüşümleri.

Harf↔rakam eşlemesi (özel alfabe) ve "tek büyük tamsayı ↔ bayt" dönüşümü.
Bu ikisi zincirlendiğinde, harflerin rakamlara haritalanıp tek bir dev
ondalık sayı olarak baytlara (ASCII) çözüldüğü şemalar da çözülür.

Örnek:
  girdi = "bcdbcbbf..." (yalnız bir alfabedeki harfler)
  1) Harf↔rakam  (alfabe "oabcdefghi": o=0,a=1…i=9, Decode)  → ondalık sayı
  2) Büyük tamsayı↔bayt (taban 10, big-endian, Decode)      → ASCII metin
"""
from __future__ import annotations

import re
import sys

from ..operation import Operation, Param
from ..rawbytes import decode_lossless, encode_lossless
from ..util import to_bytes, from_bytes

# CPython 3.11+ ondalık int↔str dönüşümünü 4300 haneyle sınırlar; "tek büyük tamsayı"
# araçları daha uzun sayılarla da çalışmalı (taban 2/8/16 zaten sınırsız). Dönüşüm
# kuadratik olduğundan sınır büsbütün kaldırılmaz: 200 000 hane ≈ 0,5 sn, 1 000 000
# hane 12 sn sürer ve hesap arayüz iş parçacığında yapılır.
_MAX_DEC_DIGITS = 200_000
if hasattr(sys, "set_int_max_str_digits"):
    sys.set_int_max_str_digits(_MAX_DEC_DIGITS)

_BASES = {"10 (ondalık)": 10, "16 (hex)": 16, "8 (sekizli)": 8, "2 (ikili)": 2}
_DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"
_PREFIXES = {16: "0x", 8: "0o", 2: "0b"}


def _too_long():
    return ValueError(f"Sayı çok uzun: ondalık dönüşüm en çok {_MAX_DEC_DIGITS} haneyle "
                      f"sınırlı (taban 2/8/16'da sınır yok)")


def _dec_str(n):
    """str(n); hane sınırı aşılırsa anlaşılır hata."""
    try:
        return str(n)
    except ValueError:
        raise _too_long() from None


def _safe_chr(v):
    """chr(v); Unicode aralığı dışındaki ve yalnız (surrogate) değerler için U+FFFD."""
    if v > 0x10FFFF or 0xD800 <= v <= 0xDFFF:
        return chr(0xFFFD)
    return chr(v)


class LetterDigitOp(Operation):
    name = "Harf ↔ rakam eşlemesi"
    category = "Dönüşüm"
    description = ("Harfleri bir alfabedeki konumlarına göre rakama çevirir. "
                   "Varsayılan 'oabcdefghi' → o=0, a=1, … i=9. "
                   "Decode = harf→rakam, Encode = rakam→harf.")

    def params(self):
        return [Param("direction", "Yön", "choice", default="Decode (harf→rakam)",
                      choices=["Decode (harf→rakam)", "Encode (rakam→harf)"]),
                Param("alphabet", "Konum alfabesi", "text", default="oabcdefghi",
                      help="Soldan sağa 0,1,2,… değerlerini temsil eder."),
                Param("ignore_case", "Büyük/küçük duyarsız", "bool", default=True),
                Param("keep_unknown", "Tanınmayanları koru", "bool", default=False)]

    def run(self, data, p):
        alpha = p["alphabet"]
        if len(alpha) > 10:
            # konum ≥ 10 çok haneli olur; ayraçsız rakam dizisi geri çözülemez
            raise ValueError(f"Konum alfabesi en çok 10 karakter olabilir (her harf tek "
                             f"rakama karşılık gelir); verilen {len(alpha)} karakter")
        # Konumlar özgün alfabe üzerinden: lower() bazı harfleri ('İ') iki kod
        # noktasına açar, tüm dizgeye uygulanırsa sonraki konumlar kayar.
        pos = {(ch.lower() if p["ignore_case"] else ch): i for i, ch in enumerate(alpha)}
        out = []
        if p["direction"].startswith("Decode"):
            for ch in data:
                key = ch.lower() if p["ignore_case"] else ch
                if key in pos:
                    out.append(str(pos[key]))
                elif p["keep_unknown"]:
                    out.append(ch)
            return "".join(out)
        # Encode: rakam → harf (alfabe yazıldığı gibi)
        for ch in data:
            if ch.isdecimal() and int(ch) < len(alpha):
                out.append(alpha[int(ch)])
            elif p["keep_unknown"]:
                out.append(ch)
        return "".join(out)


class BigIntBytesOp(Operation):
    name = "Büyük tamsayı ↔ bayt"
    category = "Dönüşüm"
    description = ("Girdinin tamamını TEK bir büyük tamsayı olarak okur ve "
                   "baytlara çevirir (ör. 63 haneli ondalık → 26 baytlık ASCII). "
                   "Decode = sayı→bayt, Encode = bayt→sayı. Boşluk ve '_' ayraç sayılır; "
                   "tabana uymayan karakter hatadır. Sayı uzunluk taşımaz: baştaki "
                   "(little-endian'da sondaki) sıfır baytlar geri dönüşte kaybolur.")

    def params(self):
        return [Param("direction", "Yön", "choice", default="Decode (sayı→bayt)",
                      choices=["Decode (sayı→bayt)", "Encode (bayt→sayı)"]),
                Param("base", "Sayı tabanı", "choice", default="10 (ondalık)",
                      choices=list(_BASES.keys())),
                Param("endian", "Bayt sırası", "choice", default="big",
                      choices=["big", "little"]),
                Param("byte_fmt", "Bayt ↔ metin formatı", "choice", default="UTF-8",
                      choices=["UTF-8", "Latin-1", "Hex", "Base64"])]

    def run(self, data, p):
        base = _BASES[p["base"]]
        valid = set(_DIGITS[:base]) | set(_DIGITS[:base].upper())
        if p["direction"].startswith("Decode"):
            # ayraçlar (boşluk, '_') ve tabanın kendi öneki dışında her karakter hane olmalı
            clean = "".join(ch for ch in data if not ch.isspace() and ch != "_")
            if clean[:2].lower() == _PREFIXES.get(base):
                clean = clean[2:]
            if not clean:
                raise ValueError("Geçerli rakam bulunamadı")
            bad = next((ch for ch in clean if ch not in valid), None)
            if bad is not None:
                raise ValueError(f"Taban {base} için geçersiz karakter: {bad!r} "
                                 f"(işaret, ondalık ayraç ve başka tabanın öneki desteklenmez)")
            try:
                n = int(clean, base)
            except ValueError:                  # haneler doğrulandı: geriye yalnız uzunluk kalır
                raise _too_long() from None
            length = max(1, (n.bit_length() + 7) // 8)
            b = n.to_bytes(length, p["endian"])
            return from_bytes(b, p["byte_fmt"])
        b = to_bytes(data, p["byte_fmt"])
        n = int.from_bytes(b, p["endian"])
        if base == 10:
            return _dec_str(n)
        if base == 16:
            return format(n, "x")
        if base == 8:
            return format(n, "o")
        return format(n, "b")


class LetterBigIntOp(Operation):
    name = "★ Harf→rakam→büyük tamsayı→bayt (tek adım)"
    category = "Dönüşüm"
    description = ("Harf→rakam ve büyük tamsayı→bayt adımlarını tek seferde yapar: "
                   "harfler bir alfabedeki konumlarına göre rakama, tüm diziliş tek "
                   "bir büyük ondalık sayıya, o da baytlara (ASCII) çevrilir.")

    def params(self):
        return [Param("alphabet", "Konum alfabesi", "text", default="oabcdefghi"),
                Param("endian", "Bayt sırası", "choice", default="big",
                      choices=["big", "little"]),
                Param("byte_fmt", "Çıkış formatı", "choice", default="UTF-8",
                      choices=["UTF-8", "Latin-1", "Hex", "Base64"])]

    def run(self, data, p):
        digits = LetterDigitOp().run(data, {
            "direction": "Decode (harf→rakam)", "alphabet": p["alphabet"],
            "ignore_case": True, "keep_unknown": False})
        return BigIntBytesOp().run(digits, {
            "direction": "Decode (sayı→bayt)", "base": "10 (ondalık)",
            "endian": p["endian"], "byte_fmt": p["byte_fmt"]})


class ABBinaryOp(Operation):
    name = "İki sembollü ikili (a/b → metin)"
    category = "Dönüşüm"
    description = ("İki harfi ikili bite eşler (varsayılan a=0, b=1), N-bitlik "
                   "gruplar hâlinde ASCII'ye çevirir. Örn: abbabbab → 'm'.")

    def params(self):
        return [Param("direction", "Yön", "choice", default="Decode (a/b→metin)",
                      choices=["Decode (a/b→metin)", "Encode (metin→a/b)"]),
                Param("zero", "0 sembolü", "text", default="a"),
                Param("one", "1 sembolü", "text", default="b"),
                Param("bits", "Grup bit sayısı", "int", default=8, minimum=1, maximum=32),
                Param("ignore_case", "Büyük/küçük duyarsız", "bool", default=True)]

    def run(self, data, p):
        z_out = z = (p["zero"] or "a")[:1]
        o_out = o = (p["one"] or "b")[:1]
        if p["ignore_case"]:
            z, o = z.lower(), o.lower()
        if z == o:
            raise ValueError("0 ve 1 sembolü aynı olamaz")
        n = int(p["bits"])
        if p["direction"].startswith("Decode"):
            bits = []
            for ch in data:
                c = ch.lower() if p["ignore_case"] else ch
                if c == z:
                    bits.append("0")
                elif c == o:
                    bits.append("1")
            out = []
            for i in range(0, len(bits) - len(bits) % n, n):
                out.append(_safe_chr(int("".join(bits[i:i + n]), 2)))
            return "".join(out)
        # Encode (semboller yazıldığı gibi; taşan karakter sessizce kesilmez)
        out = []
        for ch in data:
            if ord(ch) >> n:
                raise ValueError(f"{ch!r} (U+{ord(ch):04X}) {n} bite sığmıyor; "
                                 f"grup bit sayısını artırın")
            b = format(ord(ch), "0{}b".format(n))
            out.append("".join(o_out if x == "1" else z_out for x in b))
        return "".join(out)


def _spiral_coords(rows, cols, clockwise=True):
    """Sol-üstten başlayan spiral sıra: (satır, sütun) listesi.

    clockwise=True  → saat yönü (⟳): önce üst satır sağa.
    clockwise=False → saat tersi (⟲): önce sol sütun aşağı.
    """
    top, left, bottom, right = 0, 0, rows - 1, cols - 1
    coords = []
    if clockwise:
        while top <= bottom and left <= right:
            for c in range(left, right + 1):
                coords.append((top, c))
            top += 1
            for r in range(top, bottom + 1):
                coords.append((r, right))
            right -= 1
            if top <= bottom:
                for c in range(right, left - 1, -1):
                    coords.append((bottom, c))
                bottom -= 1
            if left <= right:
                for r in range(bottom, top - 1, -1):
                    coords.append((r, left))
                left += 1
    else:
        while top <= bottom and left <= right:
            for r in range(top, bottom + 1):
                coords.append((r, left))
            left += 1
            for c in range(left, right + 1):
                coords.append((bottom, c))
            bottom -= 1
            if left <= right:
                for r in range(bottom, top - 1, -1):
                    coords.append((r, right))
                right -= 1
            if top <= bottom:
                for c in range(right, left - 1, -1):
                    coords.append((top, c))
                top += 1
    return coords


class SpiralOp(Operation):
    name = "Spiral kodlama"
    category = "Dönüşüm"
    description = ("Metni bir ızgaraya satır-satır yazıp spiral (saat yönü, sol-üst) "
                   "sırayla okur. Decode tersini yapar. Sütun sayısı ayarlanır.")

    def params(self):
        return [Param("direction", "Yön", "choice", default="Decode",
                      choices=["Encode", "Decode"]),
                Param("spin", "Spiral yönü", "choice", default="Saat yönü (⟳)",
                      choices=["Saat yönü (⟳)", "Saat tersi (⟲)"]),
                Param("cols", "Sütun sayısı (0 = karekök)", "int", default=0, minimum=0, maximum=1000),
                Param("pad", "Dolgu karakteri", "text", default="")]

    def run(self, data, p):
        text = data
        n = len(text)
        if n == 0:
            return ""
        import math as _m
        cols = int(p["cols"]) or max(1, int(round(_m.sqrt(n))))
        rows = -(-n // cols)
        pad = (p["pad"] or "")[:1]
        if pad:
            text = text + pad * (rows * cols - n)
        clockwise = not str(p.get("spin", "")).startswith("Saat tersi")
        coords = _spiral_coords(rows, cols, clockwise)
        m = len(text)
        # Dolu hücreler = satır-majör ilk m konum (son satır eksik olabilir)
        filled_spiral = [(r, c) for (r, c) in coords if r * cols + c < m]
        if p["direction"] == "Encode":
            # ızgara satır-majör dolu, çıktı spiral sırayla (yalnız dolu hücreler)
            return "".join(text[r * cols + c] for r, c in filled_spiral)
        # Decode: spiral sıradaki karakterleri dolu hücrelere yerleştir, satır-majör oku
        grid = [[""] * cols for _ in range(rows)]
        for i, (r, c) in enumerate(filled_spiral):
            grid[r][c] = text[i]
        return "".join(grid[r][c] for r in range(rows) for c in range(cols)
                        if r * cols + c < m)


def _tok_repr(tok):
    """Hata iletisinde belirteç: 60 karakteri aşanın yalnız başı ve toplam uzunluğu yazılır."""
    if len(tok) <= 60:
        return repr(tok)
    return f"{tok[:60]!r} ile başlayan {len(tok)} karakterlik belirteç"


def _not_a_byte(tok):
    return ValueError(f"{_tok_repr(tok)} tek bayta sığmıyor (0–255); → Metin için her "
                      f"belirteç bir bayt olmalı")


class RadixOp(Operation):
    name = "Taban / hex çevirici"
    category = "Dönüşüm"
    description = ("Metin ve sayıları tabanlar arası çevirir: Metin↔hex/ikili/sekizli/ondalık "
                   "ve sayı↔sayı (255 ↔ ff ↔ 11111111). 0x/0b/0o önekleri 'Oto'da algılanır; "
                   "taban seçiliyken yalnız o tabanın kendi öneki kabul edilir. → Metin: "
                   "ondalık/sekizli belirteç tek bayttır (0–255); önekli hex/ikili belirteç "
                   "hanelerine göre baytlara açılır.")

    _BASES_IN = ["Metin (UTF-8)", "Oto (önekten)", "2 (ikili)", "8 (sekizli)", "10 (ondalık)", "16 (hex)"]
    _BASES_OUT = ["Metin (UTF-8)", "2 (ikili)", "8 (sekizli)", "10 (ondalık)", "16 (hex)"]

    def params(self):
        return [Param("from_base", "Giriş", "choice", default="Metin (UTF-8)", choices=self._BASES_IN),
                Param("to_base", "Çıkış", "choice", default="16 (hex)", choices=self._BASES_OUT),
                Param("upper", "Hex büyük harf", "bool", default=False),
                Param("prefix", "Önek ekle (0x/0b/0o)", "bool", default=False),
                Param("pad", "Hex'i çift haneye tamamla", "bool", default=False)]

    def _parse(self, tok, fb):
        t = tok.strip().lower()
        neg = t.startswith("-")
        if neg or t.startswith("+"):
            t = t[1:]
        if fb.startswith("Oto"):
            base = {"0x": 16, "0b": 2, "0o": 8}.get(t[:2], 10)
        else:
            base = int(fb.split()[0])
        # önek yalnız tabanın kendi önekiyse soyulur ('0b' geçerli bir hex sayıdır)
        pre = _PREFIXES.get(base)
        prefixed = t[:2] == pre
        if prefixed:
            t = t[2:]
        try:
            # int() fazlasını da okur: tek işaret, o da önekten önce ('0x-5', '--5' değil); önek
            # bir kez ('0x0x10' değil); önekli sayıda yalnız ASCII haneler ('0x٤١' değil: → Metin
            # haneleri ASCII kalıbıyla baytlara açar)
            if t[:1] in ("+", "-") or t[:2] == pre or (prefixed and not t.isascii()):
                raise ValueError
            n = int(t, base)
        except ValueError:
            if base == 10 and len(t) > _MAX_DEC_DIGITS and t.isdecimal():
                raise _too_long() from None
            raise ValueError(f"{_tok_repr(tok.strip())} taban {base} için geçerli bir sayı "
                             f"değil") from None
        return -n if neg else n

    def _tokens(self, data, fb):
        return [self._parse(t, fb) for t in re.split(r"[\s,]+", data.strip()) if t]

    _STREAM = {16: ("0-9a-fA-F", "xX", 2), 2: ("01", "bB", 8)}     # haneler, önek harfi, genişlik
    _STREAM_CHARS = {16: "0123456789abcdefABCDEF", 2: "01"}       # aynı haneler, düz küme

    def _bytestream(self, data, fb):
        """→ Metin yolu: girdiyi bayt değerleri (0..255) listesine çevirir."""
        base = 0 if fb.startswith("Oto") else int(fb.split()[0])
        if base in self._STREAM:
            digits, pre, width = self._STREAM[base]
            chars = self._STREAM_CHARS[base]
            pfx = rf"(?<![{digits}])0[{pre}]"
            if re.search(pfx, data):
                # önekli belirteçler ayrı ayrı okunur; kısa olan soldan sıfırla tamamlanır
                # ('0xA 0xD' → 0A 0D), uzun olan birden çok bayta açılır ('0x4865' → 48 65).
                # Önekli belirteç Oto'daki gibi tek sayıdır: belirteç başındaki işaret ona aittir,
                # '_' hanelerini gruplar ('-0x41' bayta sığmaz, '0x1_0' → 10); '-', '_' … yalnız
                # öneksiz hanelerin ayracıdır, önceki sayıya bitişik '-' de ayraçtır
                # ('0x48-0x65' → 48 65). Bitişik önek harfi ve ASCII olmayan rakam da belirtece
                # girer ki '0x41_0x42' / '0x0x10' sessizce bölünmesin, '0x٤١' boş çıkmasın
                # (geçersiz sayı → hata).
                runs = []
                for m in re.finditer(rf"((?:(?<!\w)[+-]{{1,2}})?{pfx}(?:[{digits}{pre}_]|(?![0-9])\d)*)"
                                     rf"|[{digits}]+", data):
                    r = m.group()
                    if m.group(1):
                        if len(r) == 2:             # yalın önek ('0x 48 65'): eskisi gibi ayraç
                            continue
                        body = r[2:]
                        if r[0] == "0" and not body.strip(chars):
                            r = body                # yalın '0x41': her zaman geçerli, ayrıştırma gereksiz
                        else:
                            if self._parse(r, fb) < 0:
                                raise _not_a_byte(r)
                            # eksi işaretli olan (geriye yalnız -0 kalır) Oto'daki gibi tek bayttır
                            r = "0" if r[0] == "-" else r.lstrip("+")[2:].replace("_", "")
                    runs.append(r.zfill(-(-len(r) // width) * width))
                s = "".join(runs)
            else:
                # öneksiz hane akışı (bitişik ya da ayraçlı)
                s = re.sub(rf"[^{digits}]", "", data)
            return [int(s[i:i + width], base) for i in range(0, len(s) - len(s) % width, width)]
        # sekizli / ondalık / Oto: her belirteç bir bayt (kendi tabanında okunur)
        out = []
        for tok in re.split(r"[\s,]+", data.strip()):
            if not tok:
                continue
            n = self._parse(tok, fb)
            pre = "" if base else tok.lstrip("+")[:2].lower()      # önek yalnız Oto'da ayırt edilir
            if n >= 0 and pre in ("0x", "0b"):   # önekli hex/ikili: o tabanın kuralıyla
                # _parse belirteci doğruladı (ASCII haneler, tek önek): hanelere doğrudan açılır
                # ('0x4865' → 48 65, '0b101' → 05), akış yolunu yeniden çalıştırmaya gerek yok
                b = 16 if pre == "0x" else 2
                w = self._STREAM[b][2]
                h = tok.lstrip("+")[2:].replace("_", "")
                h = h.zfill(-(-len(h) // w) * w)
                out.extend(int(h[i:i + w], b) for i in range(0, len(h), w))
            elif 0 <= n <= 0xFF:
                out.append(n)
            else:                                # maskelemek sessizce başka bir bayt üretirdi
                raise _not_a_byte(tok)
        return out

    def _fmt(self, n, base, p, pad2=False):
        neg = n < 0
        n = abs(n)
        if base == 10:
            s = _dec_str(n)
        elif base == 16:
            s = format(n, "x")
            if pad2 or p["pad"]:
                if len(s) % 2:
                    s = "0" + s
            if p["upper"]:
                s = s.upper()
        elif base == 8:
            s = format(n, "o")
        else:
            s = format(n, "b")
            if pad2:
                s = s.zfill(8)
        if p["prefix"]:
            s = {2: "0b", 8: "0o", 16: "0x", 10: ""}[base] + s
        return ("-" + s) if neg else s

    def run(self, data, p):
        fb, tbs = p["from_base"], p["to_base"]
        text_in = fb.startswith("Metin")
        text_out = tbs.startswith("Metin")

        if text_in:
            nums, src_byte = list(encode_lossless(data)), True
        elif text_out:
            nums, src_byte = self._bytestream(data, fb), True
        else:
            nums, src_byte = self._tokens(data, fb), False

        if text_out:
            return decode_lossless(bytes(nums))
        tb = int(tbs.split()[0])
        parts = [self._fmt(n, tb, p, pad2=src_byte) for n in nums]
        if src_byte and tb in (16, 2) and not p["prefix"]:
            return "".join(parts)   # bayt akışı → bitişik
        return " ".join(parts)


def _bits_from(s, zero, one):
    """İki sembolü 0/1'e eşler; eşleşmeyen karakterleri (boşluk vb.) atar."""
    m = {zero: "0", one: "1"}
    return "".join(m[c] for c in s if c in m)


def _grid_bits(data, zero, one, layout="row"):
    """Matris/satır yapısını koruyarak bit dizisi üretir.

    layout:
      "row"         → satır-majör (düz; girdideki okuma sırası)
      "col"         → sütun-majör (matrisi transpoze ederek sütun-sütun okur)
      "spiral_cw"   → saat yönü (⟳) spiral, sol-üstten
      "spiral_ccw"  → saat tersi (⟲) spiral, sol-üstten
    Satırlar eşit uzunlukta olmak zorunda değil; yalnız spiral düzgün dikdörtgen
    ister (değilse ValueError).
    """
    m = {zero: "0", one: "1"}
    rows = []
    for line in data.splitlines():
        row = [m[c] for c in line if c in m]
        if row:
            rows.append(row)
    if not rows:
        return ""
    if layout == "row":
        return "".join("".join(r) for r in rows)
    if layout == "col":
        maxc = max(len(r) for r in rows)
        return "".join(rows[ri][c] for c in range(maxc)
                       for ri in range(len(rows)) if c < len(rows[ri]))
    # spiral: düzgün dikdörtgen gerekli (sessizce satır-majöre düşmek yanıltıcı olur)
    w = len(rows[0])
    if any(len(r) != w for r in rows):
        raise ValueError("Spiral okuma için satırlar eşit uzunlukta olmalı "
                         "(ya da 'Sütun sayısı' girin)")
    coords = _spiral_coords(len(rows), w, clockwise=(layout == "spiral_cw"))
    return "".join(rows[r][c] for (r, c) in coords)


def _factor_shapes(n, max_shapes=40):
    """n uzunluğu için (satır, sütun) matris çiftleri; r,c ≥ 2 (kare dahil, kare şart değil).

    max_shapes aşılırsa kareye en yakın boyutlar tutulur (bir ızgara için en olası
    olanlar); kalanların sırası değişmez.
    """
    shapes = []
    r = 2
    while r * r <= n:
        if n % r == 0:
            c = n // r
            shapes.append((r, c))
            if c != r:
                shapes.append((c, r))   # devrik boyut da (ör. 14×14 dışı 2×98/98×2)
        r += 1
    if len(shapes) > max_shapes:
        keep = set(sorted(shapes, key=lambda rc: abs(rc[0] - rc[1]))[:max_shapes])
        shapes = [rc for rc in shapes if rc in keep]
    return shapes


def _read_shape(bits, r, c, layout):
    """Düz bit dizisini r×c matrise (satır-majör) dizip verilen düzende okur."""
    grid = [bits[i * c:(i + 1) * c] for i in range(r)]
    if layout == "col":
        return "".join(grid[ri][ci] for ci in range(c) for ri in range(r))
    coords = _spiral_coords(r, c, clockwise=(layout == "spiral_cw"))
    return "".join(grid[rr][cc] for (rr, cc) in coords)


def _bits_to_text(bits, bpg, lsb, reverse_all, encoding, pad):
    """Bit dizisini metne çevirir (bkz. BinaryToTextOp parametreleri)."""
    if reverse_all:
        bits = bits[::-1]
    r = len(bits) % bpg
    if r:
        if pad == "left0":
            bits = "0" * (bpg - r) + bits
        elif pad == "right0":
            bits = bits + "0" * (bpg - r)
        else:  # drop
            bits = bits[:len(bits) - r]
    if not bits:
        return ""
    vals = []
    for i in range(0, len(bits), bpg):
        chunk = bits[i:i + bpg]
        if lsb:
            chunk = chunk[::-1]
        vals.append(int(chunk, 2))
    if all(v < 256 for v in vals):
        return decode_lossless(bytes(vals), encoding)
    return "".join(_safe_chr(v) for v in vals)      # bpg>8: kod noktası


def _manual_mode(v):
    """İkili dizi → metin: Manuel moda özgü alanların etkinlik koşulu."""
    return v.get("mode") == "Manuel"


#: Otomatik modun okuma düzenleri → (aday etiketi, Manuel moddaki "Matris okuma" seçeneği)
_AUTO_SHAPES = (("col", "sütun-majör", "Sütun-majör (transpoze)"),
                ("spiral_cw", "spiral⟳", "Spiral ⟳ (saat yönü)"),
                ("spiral_ccw", "spiral⟲", "Spiral ⟲ (saat tersi)"))
_ROW_MATRIX = "Satır-majör (düz)"


class BinaryToTextOp(Operation):
    name = "İkili dizi → metin (çok yönlü)"
    category = "Dönüşüm"
    description = ("İki sembollü diziyi (0/1, a/b…) metne çevirir. Manuel: sembol eşleme, "
                   "grup bit sayısı (5/6/7/8), bit sırası (MSB/LSB), tüm-biti-ters, kodlama, "
                   "dolgu. Otomatik: tüm makul ayarları deneyip okunabilirliğe göre sıralar.")

    _PAD = {"At (drop)": "drop", "Sola 0 ekle": "left0", "Sağa 0 ekle": "right0"}

    def params(self):
        # Otomatik modda yalnız Mod ve Grup bit sayısı etkilidir; diğerleri Manuel'e özgüdür
        man = _manual_mode
        return [
            Param("mode", "Mod", "choice", default="Otomatik tespit",
                  choices=["Otomatik tespit", "Manuel"]),
            Param("zero", "0 sembolü (boş = oto)", "text", default="", active_if=man),
            Param("one", "1 sembolü (boş = oto)", "text", default="", active_if=man),
            Param("bits", "Grup bit sayısı", "int", default=8, minimum=1, maximum=32,
                  help="Manuel modda doğrudan kullanılır. Otomatik modda 8/7/5'in yanı sıra "
                       "bu değer de denenir (değiştirince yeniden hesaplanır)."),
            Param("order", "Grup içi bit sırası", "choice", default="MSB (normal)",
                  choices=["MSB (normal)", "LSB (grup ters)"], active_if=man),
            Param("reverse_all", "Önce tüm biti ters çevir", "bool", default=False, active_if=man),
            Param("matrix", "Matris okuma", "choice", default="Satır-majör (düz)",
                  choices=["Satır-majör (düz)", "Sütun-majör (transpoze)",
                           "Spiral ⟳ (saat yönü)", "Spiral ⟲ (saat tersi)"], active_if=man),
            Param("cols", "Sütun sayısı (0 = satır sonlarından)", "int", default=0,
                  minimum=0, maximum=100000,
                  help="Manuel mod: düz (tek satır) diziyi bu genişlikte matrise dizer; "
                       "otomatik modun önerdiği R×C için C. 0 = matris girdideki satır sonlarından.",
                  active_if=man),
            Param("encoding", "Kodlama", "choice", default="ascii",
                  choices=["ascii", "latin-1", "utf-8"], active_if=man),
            Param("pad", "Eksik grup", "choice", default="At (drop)",
                  choices=["At (drop)", "Sola 0 ekle", "Sağa 0 ekle"], active_if=man),
        ]

    def run(self, data, p):
        s = re.sub(r"\s+", "", data)
        if not s:
            return ""
        distinct = sorted(set(s))
        multiline = len(data.strip().splitlines()) > 1
        # Hatalar istisna olarak bildirilir: dizge dönerse arayüz bunu başarılı sonuç
        # sayar ve reçetede bir sonraki adıma veri diye aktarır.
        if p["mode"].startswith("Otomatik"):
            if len(distinct) != 2:
                raise ValueError(f"İkili dizi tam 2 farklı karakter içermeli; "
                                 f"bulunan {len(distinct)}: {''.join(distinct)[:30]}")
            # Otomatik mod yalnız girdiye ve bit sayısına bakar; diğer alanlar değişince
            # (arayüz her değişiklikte yeniden çalıştırır) aynı ağır hesabı yineleme.
            return self._auto_result(data, p)[1]
        # Manuel
        zero = (p["zero"] or "")[:1]
        one = (p["one"] or "")[:1]
        if not zero or not one:
            if len(distinct) != 2:
                raise ValueError("Sembol belirtilmedi ve dizi tam 2 farklı karakter içermiyor "
                                 f"(bulunan {len(distinct)}). 0/1 sembollerini elle girin.")
            a, b = distinct
            given = zero or one
            if given and given not in distinct:
                raise ValueError(f"{given!r} sembolü girdide yok (girdideki semboller: "
                                 f"{a!r}, {b!r})")
            if not zero:
                zero = a if a != one else b
            if not one:
                one = b if b != zero else a
        if zero == one:
            raise ValueError("0 ve 1 sembolü aynı olamaz")
        bpg = max(1, int(p["bits"]))
        lsb = str(p["order"]).startswith("LSB")
        pad = self._PAD.get(p["pad"], "drop")
        layout = self._layout(p.get("matrix", ""))
        cols = int(p.get("cols", 0) or 0)
        if cols > 0:                              # düz diziyi R×cols matrise diz
            bits = _bits_from(s, zero, one)
            if bits and layout != "row":
                if len(bits) % cols:
                    raise ValueError(f"{len(bits)} bit {cols} sütuna tam bölünmüyor "
                                     f"(sütun sayısı bit sayısını bölmeli)")
                bits = _read_shape(bits, len(bits) // cols, cols, layout)
        else:                                     # matris girdideki satır sonlarından
            bits = _grid_bits(data, zero, one, layout)
        if not bits:
            raise ValueError("Girdi verilen 0/1 sembolleriyle eşleşmiyor")
        return _bits_to_text(bits, bpg, lsb, bool(p["reverse_all"]), p["encoding"], pad)

    @staticmethod
    def _layout(mx):
        mx = str(mx)
        if mx.startswith("Sütun"):
            return "col"
        if "⟳" in mx:
            return "spiral_cw"
        if "⟲" in mx:
            return "spiral_ccw"
        return "row"

    _auto_cache = None      # (anahtar, (adaylar, çıktı)): son otomatik sonuç

    def _auto_result(self, data, p):
        """Otomatik modun (adaylar, metin çıktısı) çifti; girdi ve bit sayısı değişmedikçe önbellekten.

        Girdi tam 2 farklı (boşluk dışı) karakter içermezse ValueError."""
        s = re.sub(r"\s+", "", data)
        distinct = sorted(set(s))
        if len(distinct) != 2:
            raise ValueError(f"İkili dizi tam 2 farklı karakter içermeli; "
                             f"bulunan {len(distinct)}: {''.join(distinct)[:30]}")
        multiline = len(data.strip().splitlines()) > 1
        key = (data, max(1, int(p.get("bits", 8))))
        cached = self._auto_cache
        if cached is None or cached[0] != key:
            cands, meta = self._auto_cands(data, s, distinct, multiline, key[1])
            cached = (key, (cands, self._auto_text(s, distinct, multiline, cands, meta)))
            self._auto_cache = cached
        return cached[1]

    def candidates(self, data, p):
        """Otomatik modun TÜM adayları, skora göre azalan: [(skor, etiket, tam_metin, apply_dict)].

        apply_dict, aracı Manuel modda aynı metne götüren parametrelerdir (mode="Manuel",
        zero, one, bits, order, reverse_all, matrix, cols, encoding, pad): aracın varsayılan
        değerleriyle birleştirilip run() edilince tam_metin'i verir. Metin kırpılmaz. Otomatik
        modun metin çıktısı bu listenin ilk 10 adayından üretilir. Girdi tam 2 farklı karakter
        içermezse ValueError; boş girdi → []. Her çağrı yeni liste ve yeni apply_dict
        sözlükleri döndürür (yerinde değiştirmek önbelleği ve sonraki çağrıları etkilemez).
        """
        if not re.sub(r"\s+", "", data):
            return []
        return [(sc, label, text, dict(apply))
                for sc, label, text, apply in self._auto_result(data, p)[0]]

    @staticmethod
    def _apply_dict(zero, one, bpg, lsb, rev, matrix, cols):
        return {"mode": "Manuel", "zero": zero, "one": one, "bits": bpg,
                "order": "LSB (grup ters)" if lsb else "MSB (normal)", "reverse_all": rev,
                "matrix": matrix, "cols": cols, "encoding": "ascii", "pad": "At (drop)"}

    def _auto_cands(self, data, s, distinct, multiline, user_bits=8):
        """Otomatik modun aday listesi ve başlık bilgisi: ([(skor, etiket, metin, apply)], meta)."""
        from .analysis import _english_score, _printable_ratio
        # Varsayılan 8/7/5 + kullanıcının seçtiği grup bit sayısı (büyükten küçüğe)
        bpgs = sorted({8, 7, 5, user_bits}, reverse=True)
        cands = []
        n_shapes = 0
        all_shapes = None                       # None → matris denemesi yapılmadı
        a, b = distinct
        for zero, one in ((a, b), (b, a)):
            base = _bits_from(s, zero, one)
            seen = set()
            readouts = []                       # (etiket, bitdizisi, matris seçeneği, sütun)

            def add(label, bits0, matrix=_ROW_MATRIX, cols=0):
                if bits0 and bits0 not in seen:
                    seen.add(bits0)
                    readouts.append((label, bits0, matrix, cols))

            add("satır-majör", base)
            if multiline:                        # girdi zaten matris biçiminde verildiyse
                for lay, tag, mx in _AUTO_SHAPES:
                    try:
                        add(f"{tag} (verilen)", _grid_bits(data, zero, one, lay), mx)
                    except ValueError:           # dikdörtgen değil: spiral okunamaz
                        pass
            if len(base) <= 20000:               # düz diziyi olası matrislere diz (kare şart değil)
                shapes = _factor_shapes(len(base))
                n_shapes = len(shapes)
                all_shapes = len(_factor_shapes(len(base), max_shapes=10 ** 9))
                for (r, c) in shapes:
                    for lay, tag, mx in _AUTO_SHAPES:
                        add(f"{tag} {r}×{c}", _read_shape(base, r, c, lay), mx, c)

            for label, bits0, matrix, cols in readouts:
                for bpg in bpgs:
                    for lsb in (False, True):
                        for rev in (False, True):
                            txt = _bits_to_text(bits0, bpg, lsb, rev, "ascii", "drop")
                            if not txt:
                                continue
                            sc = _printable_ratio(txt) * 0.4 + _english_score(txt) * 0.6
                            tag = (f"'{zero}'=0 '{one}'=1 · {bpg}bit · {'LSB' if lsb else 'MSB'} · "
                                   f"{label}" + (" · ters-bit" if rev else ""))
                            cands.append((sc, tag, txt,
                                          self._apply_dict(zero, one, bpg, lsb, rev, matrix, cols)))
        if not cands:
            raise ValueError("Çözülebilir aday üretilemedi")
        cands.sort(key=lambda t: t[0], reverse=True)
        return cands, (bpgs, n_shapes, all_shapes)

    @staticmethod
    def _auto_text(s, distinct, multiline, cands, meta):
        """Otomatik modun metin çıktısı (başlık + skora göre ilk 10 aday)."""
        bpgs, n_shapes, all_shapes = meta
        a, b = distinct
        head = f"# Otomatik ikili→metin · {len(s)} hane · semboller: '{a}' / '{b}'"
        if multiline:
            head += " · verilen matris + "
        else:
            head += " · "
        if all_shapes is None:
            head += "matris denemesi atlandı (20000 bitten uzun) · "
        elif all_shapes > n_shapes:
            head += (f"{all_shapes} boyuttan {n_shapes} matris boyutu (kareye en yakınlar; "
                     f"satır/sütun/spiral) · ")
        else:
            head += f"{n_shapes} olası matris boyutu (satır/sütun/spiral) · "
        head += f"{'/'.join(map(str, bpgs))} bit denendi"
        shown = cands[:10]
        lines = [head, f"# (skora göre en olası {len(shown)} / {len(cands)} aday; manuel modda bu "
                       f"ayarları girebilirsin — R×C için 'Sütun sayısı' = C)", ""]
        for sc, tag, txt, _apply in shown:
            disp = txt.replace("\n", "⏎")          # aday metni kırpılmaz
            lines.append(f"[{sc:.2f}] {tag}\n        {disp}")
        return "\n".join(lines)

OPERATIONS = [LetterDigitOp(), BigIntBytesOp(), LetterBigIntOp(), ABBinaryOp(),
              SpiralOp(), RadixOp(), BinaryToTextOp()]
