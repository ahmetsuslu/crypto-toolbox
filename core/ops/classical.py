"""Klasik şifreler — tamamı native (ek bağımlılık yok).

Caesar/ROT, Atbash, Affine, Vigenère, Beaufort, Autokey, Gronsfeld,
Basit yerine koyma, Rail Fence, Sütun transpozisyonu, Scytale, Polybius,
Bifid, Trifid, Playfair, Four-square, ADFGVX, Hill.
"""
from __future__ import annotations

from ..operation import Operation, Param
from ..util import only_alpha

AZ = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
DIR = Param("direction", "Yön", "choice", default="Decode", choices=["Encode", "Decode"])


def _egcd(a, b):
    if b == 0:
        return a, 1, 0
    g, x, y = _egcd(b, a % b)
    return g, y, x - (a // b) * y


def _modinv(a, m):
    g, x, _ = _egcd(a % m, m)
    if g != 1:
        raise ValueError(f"{a} sayısının mod {m} tersi yok")
    return x % m


# --------------------------------------------------------------------------- #
# Tek harf kaydırmalı
# --------------------------------------------------------------------------- #
class CaesarOp(Operation):
    name = "Caesar / ROT-N"
    category = "Klasik"

    def params(self):
        return [DIR, Param("shift", "Kaydırma", "int", default=3, minimum=0, maximum=25)]

    def run(self, data, p):
        s = p["shift"] if p["direction"] == "Encode" else -p["shift"]
        out = []
        for ch in data:
            if ch.isupper():
                out.append(chr((ord(ch) - 65 + s) % 26 + 65))
            elif ch.islower():
                out.append(chr((ord(ch) - 97 + s) % 26 + 97))
            else:
                out.append(ch)
        return "".join(out)


class AtbashOp(Operation):
    name = "Atbash"
    category = "Klasik"

    def run(self, data, p):
        out = []
        for ch in data:
            if ch.isupper():
                out.append(chr(90 - (ord(ch) - 65)))
            elif ch.islower():
                out.append(chr(122 - (ord(ch) - 97)))
            else:
                out.append(ch)
        return "".join(out)


class AffineOp(Operation):
    name = "Affine"
    category = "Klasik"
    description = "y = a·x + b (mod 26). a, 26 ile aralarında asal olmalı."

    def params(self):
        return [DIR,
                Param("a", "a", "int", default=5, minimum=1, maximum=25),
                Param("b", "b", "int", default=8, minimum=0, maximum=25)]

    def run(self, data, p):
        a, b = p["a"], p["b"]
        out = []
        if p["direction"] == "Encode":
            for ch in data:
                if ch.isalpha():
                    base = 65 if ch.isupper() else 97
                    out.append(chr((a * (ord(ch) - base) + b) % 26 + base))
                else:
                    out.append(ch)
        else:
            ainv = _modinv(a, 26)
            for ch in data:
                if ch.isalpha():
                    base = 65 if ch.isupper() else 97
                    out.append(chr((ainv * (ord(ch) - base - b)) % 26 + base))
                else:
                    out.append(ch)
        return "".join(out)


# --------------------------------------------------------------------------- #
# Çok alfabeli
# --------------------------------------------------------------------------- #
def _poly(data, key, mode, kind):
    key = only_alpha(key).upper()
    if not key:
        return data
    out, ki = [], 0
    stream = list(key)  # autokey için büyüyebilir
    for ch in data:
        if ch.isalpha():
            base = 65 if ch.isupper() else 97
            x = ord(ch) - base
            k = ord(stream[ki % len(stream)]) - 65
            if kind == "vigenere":
                y = (x + k) % 26 if mode == "Encode" else (x - k) % 26
            elif kind == "beaufort":
                y = (k - x) % 26  # kendi tersi
            elif kind == "autokey":
                if mode == "Encode":
                    y = (x + k) % 26
                    stream.append(chr(x + 65))  # düz metin anahtara eklenir
                else:
                    y = (x - k) % 26
                    stream.append(chr(y + 65))
            out.append(chr(y + base))
            ki += 1
        else:
            out.append(ch)
    return "".join(out)


class VigenereOp(Operation):
    name = "Vigenère"
    category = "Klasik"

    def params(self):
        return [DIR, Param("key", "Anahtar", "text", default="KEY")]

    def run(self, data, p):
        return _poly(data, p["key"], p["direction"], "vigenere")


class BeaufortOp(Operation):
    name = "Beaufort"
    category = "Klasik"

    def params(self):
        return [DIR, Param("key", "Anahtar", "text", default="KEY")]

    def run(self, data, p):
        return _poly(data, p["key"], p["direction"], "beaufort")


class AutokeyOp(Operation):
    name = "Autokey"
    category = "Klasik"

    def params(self):
        return [DIR, Param("key", "Anahtar (priming)", "text", default="KEY")]

    def run(self, data, p):
        return _poly(data, p["key"], p["direction"], "autokey")


class GronsfeldOp(Operation):
    name = "Gronsfeld"
    category = "Klasik"
    description = "Rakamlardan oluşan sayısal anahtarlı Vigenère."

    def params(self):
        return [DIR, Param("key", "Sayısal anahtar", "text", default="31415")]

    def run(self, data, p):
        digits = [int(c) for c in p["key"] if c.isdigit()]
        if not digits:
            return data
        out, ki = [], 0
        for ch in data:
            if ch.isalpha():
                base = 65 if ch.isupper() else 97
                k = digits[ki % len(digits)]
                s = k if p["direction"] == "Encode" else -k
                out.append(chr((ord(ch) - base + s) % 26 + base))
                ki += 1
            else:
                out.append(ch)
        return "".join(out)


class SubstitutionOp(Operation):
    name = "Basit yerine koyma"
    category = "Klasik"
    description = "26 harflik anahtar alfabesi (A->key[0], B->key[1], ...)."

    def params(self):
        return [DIR, Param("key", "Anahtar alfabe (26 harf)", "text",
                           default="QWERTYUIOPASDFGHJKLZXCVBNM")]

    def run(self, data, p):
        key = only_alpha(p["key"]).upper()
        if len(key) != 26:
            raise ValueError("Anahtar alfabe tam 26 harf olmalı")
        enc = {a: b for a, b in zip(AZ, key)}
        dec = {b: a for a, b in zip(AZ, key)}
        table = enc if p["direction"] == "Encode" else dec
        out = []
        for ch in data:
            if ch.isalpha():
                m = table.get(ch.upper(), ch.upper())
                out.append(m if ch.isupper() else m.lower())
            else:
                out.append(ch)
        return "".join(out)


# --------------------------------------------------------------------------- #
# Transpozisyon
# --------------------------------------------------------------------------- #
class RailFenceOp(Operation):
    name = "Rail Fence (zikzak)"
    category = "Klasik"

    def params(self):
        return [DIR, Param("rails", "Ray sayısı", "int", default=3, minimum=2, maximum=50),
                Param("offset", "Başlangıç ofseti", "int", default=0, minimum=0, maximum=100)]

    def run(self, data, p):
        rails, off = p["rails"], p["offset"]
        n = len(data)
        pattern = []
        r, d = 0, 1
        for _ in range(off):
            r += d
            if r == 0 or r == rails - 1:
                d = -d
        for _ in range(n):
            pattern.append(r)
            r += d
            if r == 0 or r == rails - 1:
                d = -d
        if p["direction"] == "Encode":
            buckets = [""] * rails
            for ch, rr in zip(data, pattern):
                buckets[rr] += ch
            return "".join(buckets)
        counts = [pattern.count(i) for i in range(rails)]
        idx, pos = [], 0
        slices = []
        for c in counts:
            slices.append(data[pos:pos + c])
            pos += c
        ptr = [0] * rails
        out = []
        for rr in pattern:
            out.append(slices[rr][ptr[rr]])
            ptr[rr] += 1
        return "".join(out)


class ColumnarOp(Operation):
    name = "Sütun transpozisyonu"
    category = "Klasik"

    def params(self):
        return [DIR, Param("key", "Anahtar kelime", "text", default="ZEBRA"),
                Param("pad", "Dolgu karakteri", "text", default="X")]

    def run(self, data, p):
        key = p["key"]
        order = sorted(range(len(key)), key=lambda i: (key[i], i))
        cols = len(key)
        if p["direction"] == "Encode":
            text = data
            rows = -(-len(text) // cols)
            pad = p["pad"] or "X"
            text = text + pad * (rows * cols - len(text))
            grid = [text[i * cols:(i + 1) * cols] for i in range(rows)]
            out = []
            for c in order:
                for row in grid:
                    out.append(row[c])
            return "".join(out)
        text = data
        rows = -(-len(text) // cols)
        base = len(text) // cols
        extra = len(text) % cols
        col_len = {}
        # şifreli metinde sütun uzunlukları (dolgusuz varsayımı)
        # basitlik için eşit uzunluk (dolgulu encode ile uyumlu)
        each = len(text) // cols
        chunks = [text[i * each:(i + 1) * each] for i in range(cols)]
        grid_cols = [None] * cols
        for pos, c in enumerate(order):
            grid_cols[c] = chunks[pos]
        out = []
        for r in range(each):
            for c in range(cols):
                out.append(grid_cols[c][r])
        return "".join(out)


class ScytaleOp(Operation):
    name = "Scytale"
    category = "Klasik"

    def params(self):
        return [DIR, Param("cols", "Sarım (sütun)", "int", default=4, minimum=2, maximum=100)]

    def run(self, data, p):
        cols = p["cols"]
        if p["direction"] == "Encode":
            rows = -(-len(data) // cols)
            out = []
            for c in range(cols):
                for r in range(rows):
                    i = r * cols + c
                    if i < len(data):
                        out.append(data[i])
            return "".join(out)
        rows = -(-len(data) // cols)
        return ColumnarOp().run(data, {"direction": "Decode", "key": "0" * 0 or "A", "pad": ""}) if False else self._dec(data, cols)

    def _dec(self, data, cols):
        rows = -(-len(data) // cols)
        grid = [""] * cols
        idx = 0
        full = len(data)
        base = full // cols
        extra = full % cols
        lengths = [base + (1 if c < extra else 0) for c in range(cols)]
        for c in range(cols):
            grid[c] = data[idx:idx + lengths[c]]
            idx += lengths[c]
        out = []
        for r in range(rows):
            for c in range(cols):
                if r < len(grid[c]):
                    out.append(grid[c][r])
        return "".join(out)


# --------------------------------------------------------------------------- #
# Polybius tabanlı
# --------------------------------------------------------------------------- #
def _square(keyword, alphabet):
    seen = []
    for ch in (keyword + alphabet).upper():
        if ch in alphabet and ch not in seen:
            seen.append(ch)
    return seen


class PolybiusOp(Operation):
    name = "Polybius karesi"
    category = "Klasik"

    def params(self):
        return [DIR, Param("key", "Anahtar kelime", "text", default=""),
                Param("delim", "Ayraç (encode)", "text", default="")]

    def run(self, data, p):
        alpha = "ABCDEFGHIKLMNOPQRSTUVWXYZ"  # J yok
        sq = _square(p["key"], alpha)
        if p["direction"] == "Encode":
            out = []
            for ch in data.upper().replace("J", "I"):
                if ch in sq:
                    i = sq.index(ch)
                    out.append(f"{i//5+1}{i%5+1}")
            return p["delim"].join(out)
        digs = [c for c in data if c.isdigit()]
        out = []
        for i in range(0, len(digs) - 1, 2):
            r, c = int(digs[i]) - 1, int(digs[i + 1]) - 1
            out.append(sq[r * 5 + c])
        return "".join(out)


class BifidOp(Operation):
    name = "Bifid"
    category = "Klasik"

    def params(self):
        return [DIR, Param("key", "Anahtar kelime", "text", default=""),
                Param("period", "Periyot (0 = tüm metin, CyberChef uyumlu)", "int",
                      default=0, minimum=0, maximum=1000,
                      help="CyberChef'in Bifid'i periyotsuzdur = 0 kullanın.")]

    def run(self, data, p):
        alpha = "ABCDEFGHIKLMNOPQRSTUVWXYZ"
        sq = _square(p["key"], alpha)
        text = only_alpha(data).upper().replace("J", "I")
        coords = [(sq.index(c) // 5, sq.index(c) % 5) for c in text if c in sq]
        period = p["period"] or len(coords)
        out = []
        if p["direction"] == "Encode":
            for i in range(0, len(coords), period):
                block = coords[i:i + period]
                rows = [a for a, b in block]
                colz = [b for a, b in block]
                seq = rows + colz
                for j in range(0, len(seq), 2):
                    out.append(sq[seq[j] * 5 + seq[j + 1]])
        else:
            for i in range(0, len(coords), period):
                block = coords[i:i + period]
                flat = []
                for a, b in block:
                    flat.append(a)
                    flat.append(b)
                half = len(flat) // 2
                rows, colz = flat[:half], flat[half:]
                for r, c in zip(rows, colz):
                    out.append(sq[r * 5 + c])
        return "".join(out)


class TrifidOp(Operation):
    name = "Trifid"
    category = "Klasik"

    def params(self):
        return [DIR, Param("key", "Anahtar (27 harf/sembol)", "text",
                           default="ABCDEFGHIJKLMNOPQRSTUVWXYZ."),
                Param("period", "Periyot", "int", default=5, minimum=1, maximum=100)]

    def run(self, data, p):
        sq = []
        for ch in (p["key"]).upper():
            if ch not in sq:
                sq.append(ch)
        if len(sq) < 27:
            raise ValueError("Trifid alfabesi 27 sembol olmalı")
        sq = sq[:27]
        text = [c for c in data.upper() if c in sq]
        coords = []
        for c in text:
            i = sq.index(c)
            coords.append((i // 9, (i // 3) % 3, i % 3))
        period = p["period"]
        out = []
        if p["direction"] == "Encode":
            for i in range(0, len(coords), period):
                block = coords[i:i + period]
                seq = [a for a, b, c in block] + [b for a, b, c in block] + [c for a, b, c in block]
                for j in range(0, len(seq), 3):
                    out.append(sq[seq[j] * 9 + seq[j + 1] * 3 + seq[j + 2]])
        else:
            for i in range(0, len(coords), period):
                block = coords[i:i + period]
                flat = []
                for a, b, c in block:
                    flat += [a, b, c]
                third = len(flat) // 3
                a1, a2, a3 = flat[:third], flat[third:2 * third], flat[2 * third:]
                for x, y, z in zip(a1, a2, a3):
                    out.append(sq[x * 9 + y * 3 + z])
        return "".join(out)


class ADFGVXOp(Operation):
    name = "ADFGVX"
    category = "Klasik"
    description = "6×6 Polybius (harf+rakam) + sütun transpozisyonu."

    def params(self):
        return [DIR,
                Param("square", "Kare anahtarı (36 sembol)", "text",
                      default="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"),
                Param("key", "Transpozisyon anahtarı", "text", default="GERMAN")]

    def run(self, data, p):
        labels = "ADFGVX"
        alpha = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
        sq = []
        for ch in (p["square"] + alpha).upper():
            if ch in alpha and ch not in sq:
                sq.append(ch)
        sq = sq[:36]
        if p["direction"] == "Encode":
            frac = []
            for ch in data.upper():
                if ch in sq:
                    i = sq.index(ch)
                    frac.append(labels[i // 6] + labels[i % 6])
            frac = "".join(frac)
            return ColumnarOp().run(frac, {"direction": "Encode", "key": p["key"], "pad": "A"})
        frac = ColumnarOp().run(data, {"direction": "Decode", "key": p["key"], "pad": ""})
        out = []
        for i in range(0, len(frac) - 1, 2):
            r = labels.index(frac[i])
            c = labels.index(frac[i + 1])
            out.append(sq[r * 6 + c])
        return "".join(out)


# --------------------------------------------------------------------------- #
# Digraf
# --------------------------------------------------------------------------- #
class PlayfairOp(Operation):
    name = "Playfair"
    category = "Klasik"

    def params(self):
        return [DIR, Param("key", "Anahtar kelime", "text", default="MONARCHY"),
                Param("filler", "Dolgu harfi", "text", default="X")]

    def run(self, data, p):
        alpha = "ABCDEFGHIKLMNOPQRSTUVWXYZ"
        sq = _square(p["key"], alpha)
        pos = {sq[i]: (i // 5, i % 5) for i in range(25)}
        filler = (p["filler"] or "X").upper()[0]
        text = only_alpha(data).upper().replace("J", "I")
        if p["direction"] == "Encode":
            pairs = []
            i = 0
            while i < len(text):
                a = text[i]
                b = text[i + 1] if i + 1 < len(text) else filler
                if a == b:
                    b = filler
                    i += 1
                else:
                    i += 2
                pairs.append((a, b))
            step = 1
        else:
            pairs = [(text[i], text[i + 1]) for i in range(0, len(text) - 1, 2)]
            step = -1
        out = []
        for a, b in pairs:
            ra, ca = pos[a]
            rb, cb = pos[b]
            if ra == rb:
                out.append(sq[ra * 5 + (ca + step) % 5])
                out.append(sq[rb * 5 + (cb + step) % 5])
            elif ca == cb:
                out.append(sq[((ra + step) % 5) * 5 + ca])
                out.append(sq[((rb + step) % 5) * 5 + cb])
            else:
                out.append(sq[ra * 5 + cb])
                out.append(sq[rb * 5 + ca])
        return "".join(out)


class FourSquareOp(Operation):
    name = "Four-square"
    category = "Klasik"

    def params(self):
        return [DIR,
                Param("key1", "Anahtar 1 (sağ-üst)", "text", default="EXAMPLE"),
                Param("key2", "Anahtar 2 (sol-alt)", "text", default="KEYWORD")]

    def run(self, data, p):
        alpha = "ABCDEFGHIKLMNOPQRSTUVWXYZ"
        plain = _square("", alpha)
        s1 = _square(p["key1"], alpha)
        s2 = _square(p["key2"], alpha)
        text = only_alpha(data).upper().replace("J", "I")
        if len(text) % 2:
            text += "X"
        out = []
        for i in range(0, len(text), 2):
            a, b = text[i], text[i + 1]
            ra, ca = plain.index(a) // 5, plain.index(a) % 5
            rb, cb = plain.index(b) // 5, plain.index(b) % 5
            if p["direction"] == "Encode":
                out.append(s1[ra * 5 + cb])
                out.append(s2[rb * 5 + ca])
            else:
                # çözümde harfler s1/s2'den okunur, düz kareye yazılır
                ra, ca = s1.index(a) // 5, s1.index(a) % 5
                rb, cb = s2.index(b) // 5, s2.index(b) % 5
                out.append(plain[ra * 5 + cb])
                out.append(plain[rb * 5 + ca])
        return "".join(out)


# --------------------------------------------------------------------------- #
# Hill
# --------------------------------------------------------------------------- #
def _mat_minor(m, i, j):
    return [row[:j] + row[j + 1:] for k, row in enumerate(m) if k != i]


def _mat_det(m):
    n = len(m)
    if n == 1:
        return m[0][0]
    if n == 2:
        return m[0][0] * m[1][1] - m[0][1] * m[1][0]
    return sum(((-1) ** j) * m[0][j] * _mat_det(_mat_minor(m, 0, j)) for j in range(n))


def _mat_inv_mod(m, mod):
    n = len(m)
    det = _mat_det(m) % mod
    det_inv = _modinv(det, mod)
    cof = [[((-1) ** (i + j)) * _mat_det(_mat_minor(m, i, j)) for j in range(n)] for i in range(n)]
    adj = [[cof[j][i] % mod for j in range(n)] for i in range(n)]
    return [[(det_inv * adj[i][j]) % mod for j in range(n)] for i in range(n)]


class HillOp(Operation):
    name = "Hill"
    category = "Klasik"
    description = "Anahtar matrisi satır satır, boşlukla: '3 3 2 5' = 2×2."

    def params(self):
        return [DIR, Param("matrix", "Anahtar matris", "text", default="3 3 2 5"),
                Param("pad", "Dolgu", "text", default="X")]

    def run(self, data, p):
        nums = [int(x) % 26 for x in p["matrix"].replace(",", " ").split()]
        n = int(round(len(nums) ** 0.5))
        if n * n != len(nums):
            raise ValueError("Matris kare olmalı (4, 9, 16 ... eleman)")
        M = [nums[i * n:(i + 1) * n] for i in range(n)]
        if p["direction"] == "Decode":
            M = _mat_inv_mod(M, 26)
        text = only_alpha(data).upper()
        pad = (p["pad"] or "X").upper()[0]
        while len(text) % n:
            text += pad
        out = []
        for i in range(0, len(text), n):
            vec = [ord(c) - 65 for c in text[i:i + n]]
            for r in range(n):
                out.append(chr(sum(M[r][c] * vec[c] for c in range(n)) % 26 + 65))
        return "".join(out)


class StraddlingCheckerboardOp(Operation):
    name = "Straddling checkerboard"
    category = "Klasik"
    description = ("Fraksiyonlama: harfler 1 veya 2 rakamlık kodlara çevrilir. "
                   "İki 'boş sütun' rakamı, iki ek satırı ön-ekler.")

    def params(self):
        return [DIR,
                Param("key", "Anahtar (harf düzeni)", "text", default=""),
                Param("blank1", "1. boş sütun (0-9)", "int", default=2, minimum=0, maximum=9),
                Param("blank2", "2. boş sütun (0-9)", "int", default=6, minimum=0, maximum=9)]

    def _board(self, key, b1, b2):
        if b1 == b2:
            b2 = (b2 + 1) % 10
        chars = _square(key, "ABCDEFGHIJKLMNOPQRSTUVWXYZ") + [".", "/"]  # 28 hücre
        top_cols = [c for c in range(10) if c not in (b1, b2)]           # 8 sütun
        enc, dec = {}, {}
        i = 0
        for c in top_cols:
            enc[chars[i]] = str(c); dec[str(c)] = chars[i]; i += 1
        for pref in (b1, b2):
            for c in range(10):
                code = f"{pref}{c}"
                enc[chars[i]] = code; dec[code] = chars[i]; i += 1
        return enc, dec, b1, b2

    def run(self, data, p):
        enc, dec, b1, b2 = self._board(p["key"], p["blank1"], p["blank2"])
        if p["direction"] == "Encode":
            return "".join(enc.get(ch, "") for ch in data.upper())
        digits = "".join(c for c in data if c.isdigit())
        blanks = {str(b1), str(b2)}
        out, i = [], 0
        while i < len(digits):
            d = digits[i]
            if d in blanks and i + 1 < len(digits):
                out.append(dec.get(digits[i:i + 2], "?")); i += 2
            else:
                out.append(dec.get(d, "?")); i += 1
        return "".join(out)


OPERATIONS = [
    CaesarOp(), AtbashOp(), AffineOp(),
    VigenereOp(), BeaufortOp(), AutokeyOp(), GronsfeldOp(), SubstitutionOp(),
    RailFenceOp(), ColumnarOp(), ScytaleOp(),
    PolybiusOp(), BifidOp(), TrifidOp(), ADFGVXOp(),
    PlayfairOp(), FourSquareOp(), HillOp(), StraddlingCheckerboardOp(),
]
