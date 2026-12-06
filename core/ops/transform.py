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

from ..operation import Operation, Param
from ..util import to_bytes, from_bytes

_BASES = {"10 (ondalık)": 10, "16 (hex)": 16, "8 (sekizli)": 8, "2 (ikili)": 2}
_DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"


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
        if p["ignore_case"]:
            alpha = alpha.lower()
        pos = {ch: i for i, ch in enumerate(alpha)}
        out = []
        if p["direction"].startswith("Decode"):
            for ch in data:
                key = ch.lower() if p["ignore_case"] else ch
                if key in pos:
                    out.append(str(pos[key]))
                elif p["keep_unknown"]:
                    out.append(ch)
            return "".join(out)
        # Encode: rakam/sayı → harf
        i = 0
        while i < len(data):
            ch = data[i]
            if ch.isdigit():
                v = int(ch)
                if v < len(alpha):
                    out.append(alpha[v])
                i += 1
            elif p["keep_unknown"]:
                out.append(ch)
                i += 1
            else:
                i += 1
        return "".join(out)


class BigIntBytesOp(Operation):
    name = "Büyük tamsayı ↔ bayt"
    category = "Dönüşüm"
    description = ("Girdinin tamamını TEK bir büyük tamsayı olarak okur ve "
                   "baytlara çevirir (ör. 63 haneli ondalık → 26 baytlık ASCII). "
                   "Decode = sayı→bayt, Encode = bayt→sayı.")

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
            clean = "".join(ch for ch in data if ch in valid)
            if not clean:
                raise ValueError("Geçerli rakam bulunamadı")
            n = int(clean, base)
            length = max(1, (n.bit_length() + 7) // 8)
            b = n.to_bytes(length, p["endian"])
            return from_bytes(b, p["byte_fmt"])
        b = to_bytes(data, p["byte_fmt"])
        n = int.from_bytes(b, p["endian"])
        if base == 10:
            return str(n)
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
                   "gruplar hâlinde ASCII'ye çevirir. Örn: abbababb → 'm'.")

    def params(self):
        return [Param("direction", "Yön", "choice", default="Decode (a/b→metin)",
                      choices=["Decode (a/b→metin)", "Encode (metin→a/b)"]),
                Param("zero", "0 sembolü", "text", default="a"),
                Param("one", "1 sembolü", "text", default="b"),
                Param("bits", "Grup bit sayısı", "int", default=8, minimum=1, maximum=32),
                Param("ignore_case", "Büyük/küçük duyarsız", "bool", default=True)]

    def run(self, data, p):
        z = (p["zero"] or "a")[:1]
        o = (p["one"] or "b")[:1]
        if p["ignore_case"]:
            z, o = z.lower(), o.lower()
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
                out.append(chr(int("".join(bits[i:i + n]), 2)))
            return "".join(out)
        # Encode
        out = []
        for ch in data:
            b = format(ord(ch), "0{}b".format(n))[-n:]
            out.append("".join(o if x == "1" else z for x in b))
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
            if i < m:
                grid[r][c] = text[i]
        return "".join(grid[r][c] for r in range(rows) for c in range(cols)
                        if r * cols + c < m)


class RadixOp(Operation):
    name = "Taban / hex çevirici"
    category = "Dönüşüm"
    description = ("Metin ve sayıları tabanlar arası çevirir: Metin↔hex/ikili/sekizli/ondalık "
                   "ve sayı↔sayı (255 ↔ ff ↔ 11111111). 0x/0b/0o önekleri 'Oto'da algılanır.")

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
        if fb.startswith("Oto"):
            if t.startswith("0x"):
                return int(t, 16)
            if t.startswith("0b"):
                return int(t, 2)
            if t.startswith("0o"):
                return int(t, 8)
            return int(t, 10)
        base = int(fb.split()[0])
        return int(re.sub(r"^0[xbo]", "", t), base)

    def _bytestream(self, data, base):
        if base == 16:
            h = re.sub(r"[^0-9a-fA-F]", "", data)
            return [int(h[i:i + 2], 16) for i in range(0, len(h) - len(h) % 2, 2)]
        if base == 2:
            b = re.sub(r"[^01]", "", data)
            return [int(b[i:i + 8], 2) for i in range(0, len(b) - len(b) % 8, 8)]
        return [int(t) for t in re.split(r"[\s,]+", data.strip()) if t]

    def _fmt(self, n, base, p, pad2=False):
        neg = n < 0
        n = abs(n)
        if base == 10:
            s = str(n)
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
            nums, src_byte = list(data.encode("utf-8")), True
        elif text_out:
            nums, src_byte = self._bytestream(data, int(fb.split()[0])), True
        else:
            nums = [self._parse(t, fb) for t in re.split(r"[\s,]+", data.strip()) if t]
            src_byte = False

        if text_out:
            return bytes(n & 0xFF for n in nums).decode("utf-8", "replace")
        tb = int(tbs.split()[0])
        parts = [self._fmt(n, tb, p, pad2=src_byte) for n in nums]
        if src_byte and tb in (16, 2) and not p["prefix"]:
            return "".join(parts)   # bayt akışı → bitişik
        return " ".join(parts)


OPERATIONS = [LetterDigitOp(), BigIntBytesOp(), LetterBigIntOp(), ABBinaryOp(),
              SpiralOp(), RadixOp()]
