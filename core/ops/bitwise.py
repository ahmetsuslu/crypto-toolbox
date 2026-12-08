"""Bit düzeyi işlemler: XOR, NOT, AND/OR, döndürme, toplama/çıkarma, ters çevirme."""
from __future__ import annotations

from ..operation import Operation, Param
from ..util import to_bytes, from_bytes, BYTE_INPUT_FORMATS, BYTE_OUTPUT_FORMATS

IN = Param("in_fmt", "Giriş formatı", "choice", default="UTF-8", choices=BYTE_INPUT_FORMATS)
OUT = Param("out_fmt", "Çıkış formatı", "choice", default="UTF-8", choices=BYTE_OUTPUT_FORMATS)
KEYFMT = Param("key_fmt", "Anahtar formatı", "choice", default="UTF-8",
               choices=["UTF-8", "Hex", "Base64", "Ondalık (boşluklu)"])
# Varsayılan anahtar boştur: '00' / '0F' gibi hex görünümlü bir varsayılan, varsayılan anahtar
# formatı (UTF-8) ile metin olarak uygulanıp beklenmeyen bir maske üretiyordu.
KEY_HINT = "ör. gizli — hex maske için 0F yazıp Anahtar formatı: Hex seçin"
# Yazdırılabilir ASCII + satır sonu/sekme (tek bayt brute-force süzgeci)
_PRINTABLE = bytes(range(32, 127)) + b"\r\n\t"


class XOROp(Operation):
    name = "XOR (anahtarlı)"
    category = "Bit işlemleri"
    description = "Tekrarlayan anahtarla XOR."

    def params(self):
        return [Param("key", "Anahtar", "text", default="", placeholder=KEY_HINT), KEYFMT, IN, OUT]

    def run(self, data, p):
        b = to_bytes(data, p["in_fmt"])
        key = to_bytes(p["key"], p["key_fmt"])
        if not key:
            raise ValueError("Anahtar boş olamaz")
        out = bytes(c ^ key[i % len(key)] for i, c in enumerate(b))
        return from_bytes(out, p["out_fmt"])


class XORBruteOp(Operation):
    name = "XOR tek bayt brute-force"
    category = "Bit işlemleri"
    description = "0–255 arası tüm tek baytlık anahtarları dener, sonuçları listeler."

    def params(self):
        return [IN, Param("printable", "Sadece yazdırılabilir", "bool", default=True)]

    def run(self, data, p):
        b = to_bytes(data, p["in_fmt"])
        lines = []
        for k in range(256):
            # Bayt bayt Python döngüsü büyük girdide arayüzü donduruyordu; tablo çevirisi
            # aynı sonucu verir (yazdırılabilirlik de bayt düzeyinde eşdeğerdir).
            res = b.translate(bytes(c ^ k for c in range(256)))
            if p["printable"] and res.translate(None, _PRINTABLE):
                continue
            try:
                txt = res.decode("utf-8")
            except UnicodeDecodeError:
                txt = res.decode("latin-1")
            lines.append(f"{k:3d} (0x{k:02x}): {txt}")
        return "\n".join(lines) if lines else "(yazdırılabilir sonuç yok)"


class NotOp(Operation):
    name = "NOT (bit tersi)"
    category = "Bit işlemleri"

    def params(self):
        return [IN, OUT]

    def run(self, data, p):
        b = to_bytes(data, p["in_fmt"])
        return from_bytes(bytes((~c) & 0xFF for c in b), p["out_fmt"])


class AndOrOp(Operation):
    name = "AND / OR (anahtarlı)"
    category = "Bit işlemleri"

    def params(self):
        return [Param("op", "İşlem", "choice", default="AND", choices=["AND", "OR"]),
                Param("key", "Anahtar", "text", default="", placeholder=KEY_HINT), KEYFMT, IN, OUT]

    def run(self, data, p):
        b = to_bytes(data, p["in_fmt"])
        key = to_bytes(p["key"], p["key_fmt"])
        if not key:
            raise ValueError("Anahtar boş olamaz")
        if p["op"] == "AND":
            out = bytes(c & key[i % len(key)] for i, c in enumerate(b))
        else:
            out = bytes(c | key[i % len(key)] for i, c in enumerate(b))
        return from_bytes(out, p["out_fmt"])


class RotateOp(Operation):
    name = "Bit döndürme (ROL/ROR)"
    category = "Bit işlemleri"

    def params(self):
        return [Param("dir", "Yön", "choice", default="Sol (ROL)", choices=["Sol (ROL)", "Sağ (ROR)"]),
                Param("n", "Bit sayısı", "int", default=1, minimum=1, maximum=7), IN, OUT]

    def run(self, data, p):
        b = to_bytes(data, p["in_fmt"])
        n = p["n"] % 8
        if p["dir"].startswith("Sol"):
            out = bytes(((c << n) | (c >> (8 - n))) & 0xFF for c in b)
        else:
            out = bytes(((c >> n) | (c << (8 - n))) & 0xFF for c in b)
        return from_bytes(out, p["out_fmt"])


class AddSubOp(Operation):
    name = "Toplama / Çıkarma (mod 256)"
    category = "Bit işlemleri"

    def params(self):
        return [Param("op", "İşlem", "choice", default="Topla", choices=["Topla", "Çıkar"]),
                Param("n", "Değer", "int", default=1, minimum=0, maximum=255), IN, OUT]

    def run(self, data, p):
        b = to_bytes(data, p["in_fmt"])
        n = p["n"] if p["op"] == "Topla" else -p["n"]
        return from_bytes(bytes((c + n) & 0xFF for c in b), p["out_fmt"])


class ReverseOp(Operation):
    name = "Ters çevir"
    category = "Bit işlemleri"

    def params(self):
        return [Param("unit", "Birim", "choice", default="Karakter",
                      choices=["Karakter", "Bayt", "Bit (her baytta)"]), IN, OUT]

    def run(self, data, p):
        if p["unit"] == "Karakter":
            return data[::-1]
        b = to_bytes(data, p["in_fmt"])
        if p["unit"] == "Bayt":
            return from_bytes(b[::-1], p["out_fmt"])
        out = bytes(int(format(c, "08b")[::-1], 2) for c in b)
        return from_bytes(out, p["out_fmt"])


OPERATIONS = [
    XOROp(), XORBruteOp(), NotOp(), AndOrOp(), RotateOp(), AddSubOp(), ReverseOp(),
]
