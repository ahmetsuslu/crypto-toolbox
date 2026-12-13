"""Girdi düzenleme / temizleme araçları.

Boşluk silme, kırpma, büyük-küçük harf, bul-değiştir, karakter filtreleme,
satır işlemleri, gruplama vb. Çıktıyı "⇅ Çıktıyı girdiye taşı" ile başka bir
araca girdi yapmak için tasarlandı.
"""
from __future__ import annotations

import re
import unicodedata

from ..operation import Operation, Param


class RemoveWhitespaceOp(Operation):
    name = "Boşlukları sil"
    category = "Metin düzenleme"

    def params(self):
        return [Param("what", "Ne silinsin", "choice", default="Tüm boşluklar",
                      choices=["Tüm boşluklar", "Sadece boşluk ( )", "Satır sonları",
                               "Sekmeler (tab)", "Boşluk + satır sonu"])]

    def run(self, data, p):
        w = p["what"]
        if w == "Tüm boşluklar":
            return re.sub(r"\s+", "", data)
        if w == "Sadece boşluk ( )":
            return data.replace(" ", "")
        if w == "Satır sonları":
            return data.replace("\r", "").replace("\n", "")
        if w == "Sekmeler (tab)":
            return data.replace("\t", "")
        return re.sub(r"[ \r\n]+", "", data)


class TrimOp(Operation):
    name = "Kırp (trim)"
    category = "Metin düzenleme"

    def params(self):
        return [Param("mode", "Kapsam", "choice", default="Tüm metin",
                      choices=["Tüm metin", "Her satır"]),
                Param("side", "Taraf", "choice", default="Her iki",
                      choices=["Her iki", "Sol", "Sağ"])]

    def _strip(self, s, side):
        if side == "Sol":
            return s.lstrip()
        if side == "Sağ":
            return s.rstrip()
        return s.strip()

    def run(self, data, p):
        if p["mode"] == "Her satır":
            return "\n".join(self._strip(line, p["side"]) for line in data.splitlines())
        return self._strip(data, p["side"])


class CollapseSpacesOp(Operation):
    name = "Fazla boşlukları birleştir"
    category = "Metin düzenleme"
    description = "Peş peşe boşlukları tek boşluğa indirir."

    def run(self, data, p):
        return re.sub(r"[ \t]+", " ", data)


class ChangeCaseOp(Operation):
    name = "Büyük / küçük harf"
    category = "Metin düzenleme"
    description = ("Baş harf: her sözcüğün ilk harfi büyük. Cümle: her cümlenin ilk harfi "
                   "büyük, kalanı küçük. 'Türkçe' açıkken I↔ı ve İ↔i eşlenir.")

    _TR_SWAP = {"I": "ı", "İ": "i", "i": "İ", "ı": "I"}
    _WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*")       # kesme işareti sözcüğü bölmez
    # Cümle başı: metnin/satırın başı ya da [.!?…] + boşluk; ardından yalnız boşluk gelip
    # harfe varılır (1. grup). Harf isteğe bağlı: boşluk dizisi harfle bitmese de TEK eşleşmede
    # tüketilir, yoksa uzun boş satır dizilerinde her konumdan yeniden taranır (kuadratik).
    _SENTENCE = re.compile(r"(?:^|(?<=[.!?…])\s|\n)\s*([^\W\d_]?)")

    def params(self):
        return [Param("case", "Dönüşüm", "choice", default="Büyük (UPPER)",
                      choices=["Büyük (UPPER)", "Küçük (lower)", "Baş harf (Title)",
                               "Cümle (Capitalize)", "Ters (sWAP)"]),
                Param("turkish", "Türkçe (I↔ı, İ↔i)", "bool", default=False,
                      help="Açıkken I→ı, İ→i, i→İ, ı→I. Kapalıyken evrensel kural (I↔i); "
                           "'İ' her iki durumda da tek 'i' olur (uzunluk korunur).")]

    @staticmethod
    def _upper(s, tr):
        if tr:
            s = s.replace("i", "İ").replace("ı", "I")
        return s.upper()

    @staticmethod
    def _lower(s, tr):
        # 'İ'.lower() iki kod noktası ('i' + U+0307) üretir ve sonraki konumları kaydırır
        s = s.replace("İ", "i")
        if tr:
            s = s.replace("I", "ı")
        return s.lower()

    def _last_up(self, s, tr):
        """s'nin son karakterini (harf) büyütür; önündeki boşluk/noktalama aynen kalır."""
        ch = s[-1]
        if tr:
            ch = ch.replace("i", "İ").replace("ı", "I")
        return s[:-1] + ch.title()

    def run(self, data, p):
        c = p["case"]
        tr = bool(p.get("turkish", False))
        if c.startswith("Büyük"):
            return self._upper(data, tr)
        if c.startswith("Küçük"):
            return self._lower(data, tr)
        if c.startswith("Baş"):
            return self._WORD.sub(
                lambda m: self._last_up(m.group(0)[:1], tr) + self._lower(m.group(0)[1:], tr),
                data)
        if c.startswith("Cümle"):
            # Cümle başındaki harf ÖZGÜN metinden büyütülür: önce küçültülürse 'İ' → 'i' → 'I'
            # olur (nokta kaybolur). Kalanı küçültülmüş metinden gelir; uzunluklar eşittir.
            low = self._lower(data, tr)
            out, prev = [], 0
            for m in self._SENTENCE.finditer(data):
                if m.group(1):
                    i = m.start(1)
                    out += [low[prev:i], self._last_up(m.group(1), tr)]
                    prev = i + 1
            out.append(low[prev:])
            return "".join(out)
        if tr:
            return "".join(self._TR_SWAP.get(ch) or ch.swapcase() for ch in data)
        return "i".join(part.swapcase() for part in data.split("İ"))


class FindReplaceOp(Operation):
    name = "Bul ve değiştir"
    category = "Metin düzenleme"

    def params(self):
        return [Param("find", "Bul", "text", default=""),
                Param("repl", "Değiştir", "text", default=""),
                Param("regex", "Düzenli ifade (regex)", "bool", default=False),
                Param("ignorecase", "Büyük/küçük duyarsız", "bool", default=False)]

    def run(self, data, p):
        if not p["find"]:
            return data
        if p["regex"]:
            flags = re.IGNORECASE if p["ignorecase"] else 0
            return re.sub(p["find"], p["repl"], data, flags=flags)
        if p["ignorecase"]:
            return re.sub(re.escape(p["find"]), p["repl"].replace("\\", "\\\\"), data, flags=re.IGNORECASE)
        return data.replace(p["find"], p["repl"])


class RemoveCharsOp(Operation):
    name = "Karakterleri sil"
    category = "Metin düzenleme"
    description = "Verilen karakter kümesindeki tüm karakterleri siler."

    def params(self):
        return [Param("chars", "Silinecek karakterler", "text", default="-: ,")]

    def run(self, data, p):
        drop = set(p["chars"])
        return "".join(ch for ch in data if ch not in drop)


class KeepOnlyOp(Operation):
    name = "Sadece belirli karakterleri tut"
    category = "Metin düzenleme"
    description = "Seçilen sınıfın dışındaki her şeyi atar (hex, base64 vb. temizlemek için)."

    def params(self):
        return [Param("klass", "Tutulacak sınıf", "choice", default="Hex (0-9a-f)",
                      choices=["Hex (0-9a-f)", "Rakam (0-9)", "Harf (A-Za-z)",
                               "Alfanümerik", "Base64 karakterleri", "İkili (0/1)",
                               "Yazdırılabilir ASCII", "Özel (aşağıda)"]),
                Param("custom", "Özel beyaz liste", "text", default="")]

    def run(self, data, p):
        k = p["klass"]
        if k.startswith("Hex"):
            allowed = set("0123456789abcdefABCDEF")
        elif k.startswith("Rakam"):
            allowed = set("0123456789")
        elif k.startswith("Harf"):
            allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")
        elif k.startswith("Alfanümerik"):
            allowed = set("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")
        elif k.startswith("Base64"):
            allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=")
        elif k.startswith("İkili"):
            allowed = set("01")
        elif k.startswith("Yazdırılabilir"):
            return "".join(ch for ch in data if 32 <= ord(ch) < 127)
        else:
            allowed = set(p["custom"])
        return "".join(ch for ch in data if ch in allowed)


class LineOpsOp(Operation):
    name = "Satır işlemleri"
    category = "Metin düzenleme"

    def params(self):
        return [Param("op", "İşlem", "choice", default="Benzersiz (unique)",
                      choices=["Sırala (A→Z)", "Sırala (Z→A)", "Benzersiz (unique)",
                               "Ters sırala", "Boş satırları sil", "Sırala + benzersiz"])]

    def run(self, data, p):
        lines = data.splitlines()
        op = p["op"]
        if op == "Sırala (A→Z)":
            lines = sorted(lines)
        elif op == "Sırala (Z→A)":
            lines = sorted(lines, reverse=True)
        elif op == "Benzersiz (unique)":
            seen, out = set(), []
            for ln in lines:
                if ln not in seen:
                    seen.add(ln); out.append(ln)
            lines = out
        elif op == "Ters sırala":
            lines = lines[::-1]
        elif op == "Boş satırları sil":
            lines = [ln for ln in lines if ln.strip()]
        elif op == "Sırala + benzersiz":
            lines = sorted(set(lines))
        return "\n".join(lines)


class FilterLinesOp(Operation):
    name = "Satırları filtrele"
    category = "Metin düzenleme"

    def params(self):
        return [Param("mode", "Koşul", "choice", default="İçerenler",
                      choices=["İçerenler", "İçermeyenler", "Regex eşleşenler"]),
                Param("pattern", "Metin / desen", "text", default="")]

    def run(self, data, p):
        pat = p["pattern"]
        lines = data.splitlines()
        if not pat:
            return data
        if p["mode"] == "İçerenler":
            return "\n".join(l for l in lines if pat in l)
        if p["mode"] == "İçermeyenler":
            return "\n".join(l for l in lines if pat not in l)
        rx = re.compile(pat)
        return "\n".join(l for l in lines if rx.search(l))


class ChunkOp(Operation):
    name = "Gruplara böl"
    category = "Metin düzenleme"
    description = "Her N karakterde bir ayraç ekler (örn. hex'i 2'şerli gruplamak)."

    def params(self):
        return [Param("n", "Grup boyutu", "int", default=2, minimum=1, maximum=1000),
                Param("delim", "Ayraç", "text", default=" "),
                Param("strip_ws", "Önce boşlukları sil", "bool", default=True)]

    def run(self, data, p):
        s = re.sub(r"\s+", "", data) if p["strip_ws"] else data
        n = p["n"]
        return p["delim"].join(s[i:i + n] for i in range(0, len(s), n))


class NormalizeUnicodeOp(Operation):
    name = "Unicode normalleştir"
    category = "Metin düzenleme"
    description = "NFC/NFKC/NFD/NFKD; gizli/kontrol karakterlerini isteğe bağlı siler."

    def params(self):
        return [Param("form", "Biçim", "choice", default="NFKC",
                      choices=["NFC", "NFKC", "NFD", "NFKD"]),
                Param("strip_ctrl", "Kontrol/görünmez karakterleri sil", "bool", default=False)]

    def run(self, data, p):
        out = unicodedata.normalize(p["form"], data)
        if p["strip_ctrl"]:
            out = "".join(ch for ch in out if unicodedata.category(ch)[0] != "C" or ch in "\r\n\t")
        return out


class DeinterleaveOp(Operation):
    name = "Süzme / ayrıştırma (her N'inci)"
    category = "Metin düzenleme"
    description = ("İç içe geçmiş dizileri ayırır. 'Tek akış': offset'ten başlayıp "
                   "N'er atlayarak karakter alır (ör. N=2, offset=0 → çift konumlar). "
                   "'Tüm akışları ayır': N akışı ayrı satırlarda verir "
                   "(ayraçta \\n, \\r, \\t kaçışları geçerli).")

    def params(self):
        return [Param("stride", "Adım (N)", "int", default=2, minimum=1, maximum=100),
                Param("mode", "Mod", "choice", default="Tek akış (offset'ten N'er)",
                      choices=["Tek akış (offset'ten N'er)", "Tüm akışları ayır"]),
                Param("offset", "Offset (tek akış)", "int", default=0, minimum=0, maximum=99,
                      active_if=lambda v: str(v.get("mode", "Tek")).startswith("Tek")),
                Param("sep", "Akış ayracı (tüm akışlar)", "text", default="\\n",
                      active_if=lambda v: not str(v.get("mode", "Tek")).startswith("Tek")),
                Param("ignore_ws", "Boşlukları yok say", "bool", default=False)]

    def run(self, data, p):
        s = re.sub(r"\s", "", data) if p["ignore_ws"] else data
        n = max(1, int(p["stride"]))
        if p["mode"].startswith("Tek"):
            return s[max(0, int(p["offset"]))::n]    # offset ≥ N: baştaki karakterler atlanır
        sep = ((p["sep"] or "\\n").replace("\\n", "\n").replace("\\t", "\t")
               .replace("\\r", "\r"))
        return sep.join(s[i::n] for i in range(n))


def _primes_upto(n: int) -> bytearray:
    """Eratosthenes eleği: is_p[k] = 1 ⇔ k asal (0 ≤ k ≤ n)."""
    is_p = bytearray([1]) * (n + 1)
    is_p[:2] = bytearray(min(2, n + 1))
    k = 2
    while k * k <= n:
        if is_p[k]:
            is_p[k * k::k] = bytearray(len(range(k * k, n + 1, k)))
        k += 1
    return is_p


def _sequence_set(kind: str, n: int) -> set:
    """`kind` dizisinin n'ye kadar (dahil) olan pozitif üyeleri."""
    if kind.startswith("Asal"):
        is_p = _primes_upto(n)
        return {k for k in range(2, n + 1) if is_p[k]}
    out = set()
    if kind.startswith("Fibonacci"):
        a, b = 1, 2
        while a <= n:
            out.add(a)
            a, b = b, a + b
    elif kind.startswith("Kare"):
        k = 1
        while k * k <= n:
            out.add(k * k)
            k += 1
    elif kind.startswith("Üçgen"):
        k = 1
        while k * (k + 1) // 2 <= n:
            out.add(k * (k + 1) // 2)
            k += 1
    else:
        raise ValueError(f"Bilinmeyen dizi: {kind}")
    return out


def _clusters(data: str):
    """Harf + ardından gelen birleşen işaretler (ör. 'e' + U+0301) TEK konum sayılır; yoksa
    seçim harfi düşürüp aksanı yalnız bırakabilirdi."""
    i, n = 0, len(data)
    while i < n:
        j = i + 1
        while j < n and unicodedata.combining(data[j]):
            j += 1
        yield data[i:j]
        i = j


class SelectPositionsOp(Operation):
    name = "Konum seç (asal, Fibonacci…)"
    category = "Metin düzenleme"
    description = ("Sırası bir sayı dizisinde olan karakterleri alır ya da çıkarır. Asal: 2, 3, 5, "
                   "7, 11…; Fibonacci: 1, 2, 3, 5, 8…; kare: 1, 4, 9…; üçgen: 1, 3, 6, 10…. "
                   "'1'den say' ile ilk karakter 1. konumdur (asal seçimi 2., 3., 5. karakterleri "
                   "alır); '0'dan say' ile ilk karakter 0. konumdur. 'Boşlukları yok say' açıkken "
                   "konumlar yalnız boşluk olmayan karakterlerde sayılır; boşluklar hiç seçilmez "
                   "('Seçilenleri al'da düşer, 'çıkar'da yerinde kalır). Aksanlı harf (ayrık "
                   "birleşen işaretli olsa da) tek karakter sayılır.")

    SEQS = ["Asal sayılar (2, 3, 5, 7, 11…)", "Fibonacci (1, 2, 3, 5, 8…)",
            "Kare sayılar (1, 4, 9, 16…)", "Üçgen sayılar (1, 3, 6, 10…)"]
    BASES = ["1'den say (ilk karakter = 1)", "0'dan say (ilk karakter = 0)"]
    MODES = ["Seçilenleri al", "Seçilenleri çıkar (gerisi kalır)"]

    def params(self):
        return [Param("seq", "Dizi", "choice", default=self.SEQS[0], choices=self.SEQS),
                Param("base", "Sayım", "choice", default=self.BASES[0], choices=self.BASES),
                Param("mode", "İşlem", "choice", default=self.MODES[0], choices=self.MODES),
                Param("ignore_ws", "Boşlukları yok say", "bool", default=False)]

    def run(self, data, p):
        start = 0 if str(p.get("base") or "1").startswith("0") else 1
        keep = not str(p.get("mode") or "Seçilenleri al").startswith("Seçilenleri çıkar")
        ignore_ws = bool(p.get("ignore_ws"))
        counted = sum(1 for ch in _clusters(data) if not (ignore_ws and ch.isspace()))
        chosen = _sequence_set(str(p.get("seq") or self.SEQS[0]), counted - 1 + start)
        out = []
        pos = start
        for ch in _clusters(data):
            if ignore_ws and ch.isspace():
                if not keep:
                    out.append(ch)
                continue
            if (pos in chosen) == keep:
                out.append(ch)
            pos += 1
        return "".join(out)


class ConstantTextOp(Operation):
    name = "Sabit metin"
    category = "Metin düzenleme"
    description = ("Girdiden bağımsız, yazılan metni döndürür (yeniden hesaplanmayan bir ara "
                   "sonucu reçetede sabitlemek için).")

    def params(self):
        return [Param("text", "Metin", "multiline", default="")]

    def run(self, data, p):
        return str(p.get("text") or "")


OPERATIONS = [
    RemoveWhitespaceOp(), TrimOp(), CollapseSpacesOp(), ChangeCaseOp(),
    FindReplaceOp(), RemoveCharsOp(), KeepOnlyOp(), LineOpsOp(),
    FilterLinesOp(), ChunkOp(), NormalizeUnicodeOp(), DeinterleaveOp(),
    SelectPositionsOp(), ConstantTextOp(),
]
