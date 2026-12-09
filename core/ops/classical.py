"""Klasik şifreler — tamamı native (ek bağımlılık yok).

Caesar/ROT, Atbash, Affine, Vigenère, Beaufort, Autokey, Gronsfeld,
Basit yerine koyma, Rail Fence, Sütun transpozisyonu, Scytale, Polybius,
Bifid, Trifid, Playfair, Four-square, ADFGVX, Hill, Straddling checkerboard.
"""
from __future__ import annotations

import re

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


def _az_base(ch):
    """ASCII harfin taban kodu (A-Z: 65, a-z: 97); başka her karakter için None.

    str.isalpha/isupper Unicode harflerde de True döner (ş, İ, я, 中 ...); onlar
    mod 26'ya katlanırsa geri dönüşsüz bozulur. Bu yüzden yalnız A-Z/a-z dönüştürülür.
    """
    if "A" <= ch <= "Z":
        return 65
    if "a" <= ch <= "z":
        return 97
    return None


def _only_az(text):
    """Yalnız ASCII harfleri bırakır ve büyük harfe çevirir."""
    return "".join(ch for ch in text if _az_base(ch)).upper()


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
            base = _az_base(ch)
            if base:
                out.append(chr((ord(ch) - base + s) % 26 + base))
            else:
                out.append(ch)
        return "".join(out)


class AtbashOp(Operation):
    name = "Atbash"
    category = "Klasik"

    def run(self, data, p):
        out = []
        for ch in data:
            base = _az_base(ch)
            if base:
                out.append(chr(base + 25 - (ord(ch) - base)))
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
        ainv = _modinv(a, 26)  # Encode'da da denetlenir: tersi yoksa çıktı geri çözülemez
        out = []
        if p["direction"] == "Encode":
            for ch in data:
                base = _az_base(ch)
                if base:
                    out.append(chr((a * (ord(ch) - base) + b) % 26 + base))
                else:
                    out.append(ch)
        else:
            for ch in data:
                base = _az_base(ch)
                if base:
                    out.append(chr((ainv * (ord(ch) - base - b)) % 26 + base))
                else:
                    out.append(ch)
        return "".join(out)


# --------------------------------------------------------------------------- #
# Çok alfabeli
# --------------------------------------------------------------------------- #
def _poly(data, key, mode, kind):
    key = _only_az(key)
    if not key:
        raise ValueError("Anahtar boş olamaz (A-Z harfi içermiyor)")
    out, ki = [], 0
    stream = list(key)  # autokey için büyüyebilir
    for ch in data:
        base = _az_base(ch)
        if base:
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
    description = "Kendi tersidir: Encode ve Decode aynı sonucu verir (Yön etkisizdir)."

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
        digits = [int(c) for c in p["key"] if c in "0123456789"]
        if not digits:
            raise ValueError("Anahtar boş olamaz (rakam içermiyor)")
        out, ki = [], 0
        for ch in data:
            base = _az_base(ch)
            if base:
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
        key = _only_az(p["key"])
        if len(key) != 26:
            raise ValueError("Anahtar alfabe tam 26 harf (A-Z) olmalı")
        if len(set(key)) != 26:
            raise ValueError("Anahtar alfabe A-Z'nin 26 farklı harfi olmalı (tekrarlanan harf var)")
        enc = {a: b for a, b in zip(AZ, key)}
        dec = {b: a for a, b in zip(AZ, key)}
        table = enc if p["direction"] == "Encode" else dec
        out = []
        for ch in data:
            base = _az_base(ch)
            if base:
                m = table[ch.upper()]
                out.append(m if base == 65 else m.lower())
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
            buckets = [[] for _ in range(rails)]
            for ch, rr in zip(data, pattern):
                buckets[rr].append(ch)
            return "".join("".join(b) for b in buckets)
        counts = [pattern.count(i) for i in range(rails)]
        pos = 0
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


def _col_key(key):
    """Transpozisyon anahtarını normalize eder: büyük harf, yalnız harf/rakam.

    Yalnız a-z büyütülür; ASCII dışı harfler olduğu gibi tek sütun kalır
    (str.upper 'ß' -> 'SS' ile sütun sayısını, 'ı' -> 'I' ile sırayı değiştirirdi).
    """
    out = []
    for ch in key:
        if _az_base(ch):
            out.append(ch.upper())
        elif ch in "0123456789" or (ch > "\x7f" and ch.isalpha()):
            out.append(ch)
    key = "".join(out)
    if not key:
        raise ValueError("Anahtar boş olamaz (harf/rakam içermiyor)")
    return key


def _col_order(key):
    return sorted(range(len(key)), key=lambda i: (key[i], i))


def _columnar_encode(text, key):
    """Sütunları anahtar sırasıyla okur; son satır eksikse sütunlar düzensiz kalır."""
    cols = len(key)
    return "".join(text[c::cols] for c in _col_order(key))


def _columnar_decode(text, key):
    """_columnar_encode'un tersi; düzensiz (dolgusuz) sütun uzunluklarını hesaba katar."""
    cols = len(key)
    base, extra = divmod(len(text), cols)
    grid_cols = [""] * cols
    pos = 0
    for c in _col_order(key):
        n = base + (1 if c < extra else 0)  # ilk `extra` sütun bir harf uzundur
        grid_cols[c] = text[pos:pos + n]
        pos += n
    out = []
    for r in range(base + (1 if extra else 0)):
        for c in range(cols):
            if r < len(grid_cols[c]):
                out.append(grid_cols[c][r])
    return "".join(out)


class ColumnarOp(Operation):
    name = "Sütun transpozisyonu"
    category = "Klasik"

    def params(self):
        return [DIR, Param("key", "Anahtar kelime", "text", default="ZEBRA"),
                Param("pad", "Dolgu karakteri (yalnız Encode; boş = dolgusuz)", "text", default="X")]

    def run(self, data, p):
        key = _col_key(p["key"])
        if p["direction"] == "Encode":
            pad = (p.get("pad", "X") or "")[:1]
            text = data
            if pad:
                text += pad * (-len(text) % len(key))
            return _columnar_encode(text, key)
        return _columnar_decode(data, key)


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
        return self._dec(data, cols)

    def _dec(self, data, cols):
        rows = -(-len(data) // cols)
        grid = [""] * cols
        idx = 0
        base, extra = divmod(len(data), cols)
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
    kw = keyword.upper()
    if "J" not in alphabet:
        kw = kw.replace("J", "I")  # 25'lik karede J = I (metin tarafıyla aynı kural)
    seen = []
    for ch in kw + alphabet:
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
        digs = [c for c in data if c in "0123456789"]
        if len(digs) % 2:
            raise ValueError(f"Geçersiz Polybius metni: rakam sayısı tek ({len(digs)}); "
                             "her harf iki rakamdır")
        out = []
        for i in range(0, len(digs), 2):
            r, c = int(digs[i]), int(digs[i + 1])
            if not (1 <= r <= 5 and 1 <= c <= 5):
                raise ValueError(f"Geçersiz Polybius kodu: {r}{c} — rakamlar 1-5 olmalı")
            out.append(sq[(r - 1) * 5 + (c - 1)])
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
        if not coords:
            return ""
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
        key = _col_key(p["key"])
        if p["direction"] == "Encode":
            frac = []
            for ch in data.upper():
                if ch in sq:
                    i = sq.index(ch)
                    frac.append(labels[i // 6] + labels[i % 6])
            frac = "".join(frac)
            # Standart ADFGVX dolgusuzdur ('A' dolgusu geçerli bir etiket olduğundan
            # çözümde sahte harf üretirdi).
            return _columnar_encode(frac, key)
        cipher = []
        for ch in data.upper():
            if ch in labels:
                cipher.append(ch)
            elif ch.isalpha():
                # Ayraçlar (boşluk, noktalama, rakam) atılır; yabancı HARF ise metin ADFGVX
                # değildir — sessizce süzülürse her metinden çöp aday çıkar (kaba kuvvet).
                raise ValueError("ADFGVX metni yalnız A D F G V X harflerinden oluşmalı "
                                 f"(geçersiz harf: {ch})")
        frac = _columnar_decode("".join(cipher), key)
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
        text = _only_az(data).replace("J", "I")
        if p["direction"] == "Encode":
            filler = _only_az((p.get("filler") or "X")[:1]).replace("J", "I")
            if not filler:
                raise ValueError("Dolgu harfi A-Z arasında bir harf olmalı")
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
                # genel anahtar Anahtar 1'e yazılır; Anahtar 2 elle girilir
                Param("key1", "Anahtar 1 (sağ-üst)", "text", default="EXAMPLE", role="key"),
                Param("key2", "Anahtar 2 (sol-alt)", "text", default="KEYWORD")]

    def run(self, data, p):
        alpha = "ABCDEFGHIKLMNOPQRSTUVWXYZ"
        plain = _square("", alpha)
        s1 = _square(p["key1"], alpha)
        s2 = _square(p["key2"], alpha)
        text = _only_az(data).replace("J", "I")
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
    """Tam sayı determinant — kesirsiz (Bareiss) eliminasyon, O(n³)."""
    n = len(m)
    if n == 0:
        return 1  # boş matris (1×1'in minörü)
    a = [row[:] for row in m]
    sign, prev = 1, 1
    for k in range(n - 1):
        if a[k][k] == 0:
            swap = next((i for i in range(k + 1, n) if a[i][k] != 0), None)
            if swap is None:
                return 0
            a[k], a[swap] = a[swap], a[k]
            sign = -sign
        for i in range(k + 1, n):
            for j in range(k + 1, n):
                a[i][j] = (a[i][j] * a[k][k] - a[i][k] * a[k][j]) // prev  # tam bölünür
        prev = a[k][k]
    return sign * a[n - 1][n - 1]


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
    description = ("Anahtar matrisi satır satır, boşlukla: '3 3 2 5' = 2×2. "
                   "Harf anahtarı da olur (GYBNQKURP = 3×3, A=0 … Z=25).")

    def params(self):
        return [DIR, Param("matrix", "Anahtar matris", "text", default="3 3 2 5"),
                Param("pad", "Dolgu", "text", default="X")]

    def run(self, data, p):
        spec = p["matrix"]
        # ayraç serbest (boşluk , ; [ ] satır sonu); '-' yalnız sayı başında eksi işaretidir
        nums = [int(x) % 26 for x in re.findall(r"(?<![0-9])-?[0-9]+", spec)]
        if nums and any(c.isalpha() for c in spec):
            # ikisi birlikteyse harfler sessizce yok sayılırdı ('A1' -> 1×1 birim matris)
            raise ValueError("Anahtar matris ya sayılardan ya da harflerden oluşmalı "
                             "(harf ve rakam birlikte verilmiş)")
        if not nums:
            nums = [ord(c) - 65 for c in _only_az(spec)]  # harf anahtarı
        if not nums:
            raise ValueError("Anahtar matris boş olamaz")
        n = int(round(len(nums) ** 0.5))
        if n * n != len(nums):
            raise ValueError("Matris kare olmalı (4, 9, 16 ... eleman)")
        M = [nums[i * n:(i + 1) * n] for i in range(n)]
        det = _mat_det(M) % 26
        if det % 2 == 0 or det % 13 == 0:
            raise ValueError(f"Matris mod 26 tersinir değil (determinant {det}); tersi yok")
        text = _only_az(data)
        if p["direction"] == "Decode":
            M = _mat_inv_mod(M, 26)
            if len(text) % n:
                raise ValueError(f"Şifreli metin uzunluğu ({len(text)} harf) "
                                 f"matris boyutunun ({n}) katı olmalı")
        elif len(text) % n:
            pad = _only_az((p.get("pad") or "X")[:1])
            if not pad:
                raise ValueError("Dolgu harfi A-Z arasında bir harf olmalı")
            text += pad * (-len(text) % n)
        out = []
        for i in range(0, len(text), n):
            vec = [ord(c) - 65 for c in text[i:i + n]]
            for r in range(n):
                out.append(chr(sum(M[r][c] * vec[c] for c in range(n)) % 26 + 65))
        return "".join(out)


#: Straddling tablosunda "kullanılmayan hücre" işaretleri (çözümde hiç üretilmez)
_SCB_HOLES = ".-_—·/"
#: Kompakt anahtarda yerini koruyan yer tutucular (eski 28 hücrelik düzenin iki ek hücresi)
_SCB_FILLERS = "./"


def _scb_board_cells(text):
    """Tablo metnini satırlara böler: her satır 10 hücre. Satır başında isteğe bağlı "4:" ya da
    '"4" :' öneki o satırın kaçış rakamını verir; rakam olmayan etiket ("üst:") atılır. Hücreler
    bitişik ("F.UB.CDORA") ya da boşlukla ayrılmış ("F — U B — C D O R A") yazılabilir. Yalnız
    0–9 başlığından oluşan satır ("sütun: 0 1 2 … 9") atlanır.
    Dönüş: [(önek|None, [10 hücre]), ...]."""
    rows = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        pref = None
        m = re.match(r"""^["']?([^\s:="']+)["']?\s*[:=]\s*(.*)$""", line)
        if m:
            label, line = m.group(1), m.group(2).strip()
            if label.isdigit() and len(label) == 1:
                pref = label
        parts = line.split()
        if [c for c in line if not c.isspace()] == list("0123456789"):
            continue                                   # sütun başlığı

        cells = parts if len(parts) == 10 and all(len(c) == 1 for c in parts) else list(line.replace(" ", ""))
        if len(cells) != 10:
            raise ValueError(f"Tablo {n}. satır 10 hücre olmalı, {len(cells)} hücre var: {raw.strip()!r}")
        rows.append((pref, [c.upper() for c in cells]))
    return rows


class StraddlingCheckerboardOp(Operation):
    name = "Straddling checkerboard"
    category = "Klasik"
    description = ("Fraksiyonlama: harfler 1 veya 2 rakamlık kodlara çevrilir. Üst satırdaki boş "
                   "sütunların rakamları kaçıştır: sonraki rakamla birlikte o rakamın satırından "
                   "harf okunur. Tablo ya 'Tablo' alanına satır satır yazılır ya da anahtar + iki "
                   "boş sütunla kurulur (anahtardaki '.' ve '/' yerini korur).")

    def params(self):
        no_board = lambda v: not str(v.get("board") or "").strip()  # noqa: E731
        key = Param("key", "Anahtar (harf düzeni)", "text", default="",
                    help="Tablo hücreleri sırayla: üst satırın 8 dolu sütunu, sonra 1. ve 2. boş "
                         "sütun rakamının satırları (10'ar hücre). Eksik harfler alfabe sırasıyla "
                         "eklenir. '.' ve '/' yazıldığı yerde kalır (ör. "
                         "'ETAONRISBCDFGHJKLMPQUVWXYZ./', boş sütunlar 2 ve 6).")
        b1 = Param("blank1", "1. boş sütun (0-9)", "int", default=2, minimum=0, maximum=9)
        b2 = Param("blank2", "2. boş sütun (0-9)", "int", default=6, minimum=0, maximum=9)
        board = Param("board", "Tablo (satır satır; doluysa anahtar ve boş sütunlar kullanılmaz)",
                      "multiline", default="",
                      help="İlk satır üst satırın 10 sütunu (0-9); boş sütunlar '.', '-' ya da '—' "
                           "ile gösterilir ve kaçış rakamlarıdır. Sonraki her satır bir kaçış "
                           "rakamının 10 hücresidir; '4: MVPS/JQZXW' gibi önekle rakamı belirtilir, "
                           "öneksiz satırlar boş sütunlara küçükten büyüğe eşlenir. '.', '/', '-', "
                           "'_', '—', '·' hücreleri kullanılmaz (çözümde çıkmaz).")
        for prm in (key, b1, b2):
            prm.active_if = no_board
        return [DIR, key, b1, b2, board]

    # ------------------------------------------------------------------ tablo kurulumu
    @staticmethod
    def _cells(key):
        """Kompakt anahtar → 28 hücre: harfler (tekrar atılır), '.' ve '/' yazıldığı sırada; sonra
        eksik harfler alfabe sırasıyla, en sonda yazılmamış '.' / '/'. Anahtarda '.' ya da '/'
        yoksa eski düzenle (``_square`` + './') birebir aynıdır."""
        cells = []
        for ch in (key or "").upper():
            if (ch in AZ or ch in _SCB_FILLERS) and ch not in cells:
                cells.append(ch)
        letters_tail = [ch for ch in AZ if ch not in cells]
        if not any(ch in _SCB_FILLERS for ch in cells):
            # eski düzen: harfler + kalan alfabe + './'
            return cells + letters_tail + list(_SCB_FILLERS)
        # Yer tutucu yazılmışsa: yazılan sıra korunur; kalan harfler ve yer tutucular sona
        return cells + letters_tail + [f for f in _SCB_FILLERS if f not in cells]

    def _board(self, key, b1, b2):
        if b1 == b2:
            raise ValueError("Boş sütunlar farklı olmalı (1. ve 2. boş sütun aynı)")
        chars = self._cells(key)                                          # 28 hücre
        # Anahtara AÇIKÇA yazılan '.' / '/' kullanılmayan hücredir (ne kodlanır ne çözülür);
        # yazılmamışsa eski düzendeki gibi tablonun son iki sembolüdür.
        holes = {ch for ch in (key or "") if ch in _SCB_FILLERS}
        codes = [str(c) for c in range(10) if c not in (b1, b2)]        # üst satır: 8 sütun
        codes += [f"{pref}{c}" for pref in (b1, b2) for c in range(10)]
        enc, dec = {}, {}
        for sym, code in zip(chars, codes):
            if sym not in holes:
                enc[sym] = code
                dec[code] = sym
        return enc, dec, {str(b1), str(b2)}

    def _board_from_table(self, text):
        """'Tablo' alanından (enc, dec, kaçış rakamları). Kullanılmayan hücreler (_SCB_HOLES) ne
        kodlanır ne çözülür."""
        rows = _scb_board_cells(text)
        if not rows:
            raise ValueError("Tablo boş")
        top_pref, top = rows[0]
        if top_pref is not None:
            raise ValueError("Tablonun ilk satırı üst satırdır; önek almaz")
        escapes = [str(c) for c in range(10) if top[c] in _SCB_HOLES]
        if not escapes:
            raise ValueError("Üst satırda boş (kaçış) sütun yok: boş sütunları '.', '-' ya da '—' ile gösterin")
        extra = rows[1:]
        if len(extra) != len(escapes):
            raise ValueError(f"Üst satırda {len(escapes)} boş sütun ({', '.join(escapes)}) var; "
                             f"her biri için bir satır gerekir, {len(extra)} satır verildi")
        free = [e for e in escapes if e not in {p for p, _ in extra if p is not None}]
        assigned = {}
        for pref, cells in extra:
            if pref is None:
                pref = free.pop(0)
            elif pref not in escapes:
                raise ValueError(f"'{pref}:' satırı: {pref} üst satırda boş sütun değil "
                                 f"(kaçış rakamları: {', '.join(escapes)})")
            if pref in assigned:
                raise ValueError(f"{pref} kaçış rakamı için iki satır verildi")
            assigned[pref] = cells
        enc, dec = {}, {}

        def put(sym, code):
            if sym in _SCB_HOLES:
                return
            if sym in enc:
                raise ValueError(f"'{sym}' tabloda iki kez var ({enc[sym]} ve {code})")
            enc[sym] = code
            dec[code] = sym

        for c in range(10):
            put(top[c], str(c))
        for pref in escapes:
            for c, sym in enumerate(assigned[pref]):
                put(sym, f"{pref}{c}")
        return enc, dec, set(escapes)

    # ------------------------------------------------------------------ çalıştırma
    def run(self, data, p):
        board = str(p.get("board") or "").strip()
        if board:
            enc, dec, escapes = self._board_from_table(board)
        else:
            enc, dec, escapes = self._board(p["key"], p["blank1"], p["blank2"])
        if p["direction"] == "Encode":
            return "".join(enc.get(ch, "") for ch in data.upper())
        digits = "".join(c for c in data if c.isdigit())
        out, i = [], 0
        while i < len(digits):
            d = digits[i]
            if d in escapes and i + 1 < len(digits):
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
