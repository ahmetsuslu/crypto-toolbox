"""Özet (hash) ve HMAC araçları."""
from __future__ import annotations

import hashlib
import hmac
import zlib

from ..operation import Operation, Param
from ..util import to_bytes, BYTE_INPUT_FORMATS

IN = Param("in_fmt", "Giriş formatı", "choice", default="UTF-8", choices=BYTE_INPUT_FORMATS)

# hashlib'in bu platformda sunduğu tüm algoritmalar + CRC/Adler
_ALGOS = sorted(hashlib.algorithms_available)
_HASH_CHOICES = [a for a in _ALGOS if not a.startswith("shake")] + ["shake_128", "shake_256", "crc32", "adler32"]


def _new_hash(algo: str):
    """hashlib nesnesi; algoritma bu platformda yoksa anlaşılır hata verir."""
    try:
        return hashlib.new(algo)
    except ValueError:
        # Algoritma listesi platforma bağlıdır; başka makinede kaydedilmiş bir seçim burada olmayabilir
        raise ValueError(f"Bu sistemde desteklenmeyen özet algoritması: {algo}") from None


def _digest(b: bytes, algo: str, length: int = 32) -> str:
    """Tek özet (hex). `length` yalnız SHAKE için çıkış bayt sayısıdır."""
    if algo == "crc32":
        return format(zlib.crc32(b) & 0xFFFFFFFF, "08x")
    if algo == "adler32":
        return format(zlib.adler32(b) & 0xFFFFFFFF, "08x")
    h = _new_hash(algo)
    h.update(b)
    if algo.startswith("shake"):
        return h.hexdigest(length)
    return h.hexdigest()


def _chain(data: str, p: dict, algo: str, length: int = 32) -> str:
    """Girdiyi özetler; 'Tekrar' > 1 ise çıktının hex METNİNİ yeniden özetler."""
    out = _digest(to_bytes(data, p["in_fmt"]), algo, length)
    for _ in range(max(1, int(p.get("iterations", 1))) - 1):
        out = _digest(out.encode("ascii"), algo, length)
    return out


class HashOp(Operation):
    name = "Hash (tüm algoritmalar)"
    category = "Özet / Hash"
    description = "Açılır listeden seçilen her algoritma: MD5, SHA ailesi, BLAKE2, RIPEMD, SHAKE, CRC32, Adler32 ..."

    def params(self):
        return [Param("algo", "Algoritma", "choice", default="sha256", choices=_HASH_CHOICES),
                Param("length", "SHAKE çıkış (bayt)", "int", default=32, minimum=1, maximum=512,
                      help="Yalnızca shake_128 / shake_256 için geçerlidir; diğer algoritmalarda etkisizdir."),
                Param("iterations", "Tekrar (iterasyon)", "int", default=1, minimum=1, maximum=10000,
                      help="Çıktıyı (hex metni) tekrar hashler: ör. 5 → algo(algo(algo(algo(algo(x)))))"),
                IN]

    def run(self, data, p):
        return _chain(data, p, p["algo"], p["length"])


class _FixedHash(Operation):
    """Tek, sabit algoritmalı standart özet (anahtarsız)."""
    category = "Özet / Hash"

    def __init__(self, label, algo):
        self.name = label
        self.algo = algo
        self.description = f"Standart {label} özeti (anahtarsız)."

    def params(self):
        a = self.algo
        return [IN,
                Param("iterations", "Tekrar (iterasyon)", "int", default=1, minimum=1, maximum=10000,
                      help=f"Çıktıyı (hex metni) tekrar hashler: ör. 5 → {a}({a}({a}({a}({a}(x)))))")]

    def run(self, data, p):
        return _chain(data, p, self.algo)


# Listede kendi başına görünecek standart algoritmalar
_FIXED = [
    ("MD5", "md5"), ("SHA-1", "sha1"), ("SHA-224", "sha224"),
    ("SHA-256", "sha256"), ("SHA-384", "sha384"), ("SHA-512", "sha512"),
    ("SHA3-256", "sha3_256"), ("SHA3-512", "sha3_512"),
    ("BLAKE2b", "blake2b"), ("BLAKE2s", "blake2s"),
    ("CRC32", "crc32"), ("Adler-32", "adler32"),
]
# OpenSSL varsa eklenecek yaygın ekstralar
for _lbl, _algo in [("RIPEMD-160", "ripemd160"), ("MD4", "md4"),
                    ("Whirlpool", "whirlpool"), ("SM3", "sm3")]:
    if _algo in hashlib.algorithms_available:
        _FIXED.append((_lbl, _algo))

_FIXED_OPS = [_FixedHash(lbl, algo) for lbl, algo in _FIXED]


class HMACOp(Operation):
    name = "HMAC"
    category = "Özet / Hash"

    def params(self):
        algos = [a for a in _ALGOS if not a.startswith("shake")]
        return [Param("algo", "Algoritma", "choice", default="sha256", choices=sorted(algos)),
                Param("key", "Anahtar", "text", default="secret"),
                Param("key_fmt", "Anahtar formatı", "choice", default="UTF-8",
                      choices=["UTF-8", "Hex", "Base64"]),
                IN]

    def run(self, data, p):
        b = to_bytes(data, p["in_fmt"])
        key = to_bytes(p["key"], p["key_fmt"])
        _new_hash(p["algo"])
        return hmac.new(key, b, p["algo"]).hexdigest()


OPERATIONS = _FIXED_OPS + [HashOp(), HMACOp()]
