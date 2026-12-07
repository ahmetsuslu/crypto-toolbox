"""Modern simetrik/asimetrik şifreler — pycryptodome ile.

AES, DES, 3DES, Blowfish, CAST5, ARC4 (RC4), ChaCha20, Salsa20, RSA.
pycryptodome kurulu değilse araçlar yine listelenir ama çalıştırılınca
kurulum uyarısı verir.
"""
from __future__ import annotations

import hashlib

from ..operation import Operation, Param
from ..util import to_bytes, from_bytes, BYTE_INPUT_FORMATS, BYTE_OUTPUT_FORMATS

try:
    from Crypto.Cipher import (AES, DES, DES3, Blowfish, CAST, ARC4,
                               ChaCha20, Salsa20, PKCS1_OAEP)
    from Crypto.PublicKey import RSA
    from Crypto.Util.Padding import pad, unpad
    _HAVE = True
    _ERR = ""
except Exception as e:  # pragma: no cover
    _HAVE = False
    _ERR = str(e)


def _need():
    if not _HAVE:
        raise RuntimeError(
            "Bu araç 'pycryptodome' gerektiriyor. Kurulum: "
            "python -m pip install pycryptodome  (" + _ERR + ")")


DIR = Param("direction", "Yön", "choice", default="Decrypt", choices=["Encrypt", "Decrypt"])
KEYFMT = Param("key_fmt", "Anahtar formatı", "choice", default="UTF-8",
               choices=["UTF-8", "Hex", "Base64"])
IVFMT = Param("iv_fmt", "IV formatı", "choice", default="Hex", choices=["Hex", "UTF-8", "Base64"])
OUT = Param("out_fmt", "Çıkış formatı", "choice", default="Base64", choices=BYTE_OUTPUT_FORMATS)


def _key(example):
    return Param("key", "Anahtar", "text", default=example, placeholder=example,
                 help="Anahtar, 'Anahtar formatı' seçimine göre yorumlanır.")


def _iv(example):
    return Param("iv", "IV / Nonce", "text", default=example, placeholder=example,
                 help="CBC/CFB/OFB modlarında gerekli; ECB'de yok sayılır.")


def _in():
    return Param("in_fmt", "Giriş formatı", "choice", default="UTF-8", choices=BYTE_INPUT_FORMATS,
                 help="Çözerken (Decrypt) şifreli metin genelde Base64 veya Hex'tir.")


class _BlockCipher(Operation):
    category = "Modern şifreler"
    _mod = None
    _modes = ["ECB", "CBC", "CFB", "OFB", "CTR"]
    _block = 16
    key_example = ""
    iv_example = ""

    def params(self):
        return [DIR, _key(self.key_example), KEYFMT,
                Param("mode", "Mod", "choice", default="CBC", choices=self._modes),
                _iv(self.iv_example), IVFMT,
                Param("padding", "Dolgu (PKCS7)", "bool", default=True),
                _in(), OUT]

    def _make(self, mode, key, iv):
        M = self._mod
        modes = {
            "ECB": lambda: M.new(key, M.MODE_ECB),
            "CBC": lambda: M.new(key, M.MODE_CBC, iv),
            "CFB": lambda: M.new(key, M.MODE_CFB, iv),
            "OFB": lambda: M.new(key, M.MODE_OFB, iv),
            "CTR": lambda: M.new(key, M.MODE_CTR, nonce=iv[:self._block // 2] if iv else b""),
        }
        return modes[mode]()

    def run(self, data, p):
        _need()
        key = to_bytes(p["key"], p["key_fmt"])
        iv = to_bytes(p["iv"], p["iv_fmt"]) if p["iv"] else b"\x00" * self._block
        mode = p["mode"]
        if p["direction"] == "Encrypt":
            b = to_bytes(data, p["in_fmt"])
            if p["padding"] and mode in ("ECB", "CBC"):
                b = pad(b, self._block)
            ct = self._make(mode, key, iv).encrypt(b)
            return from_bytes(ct, p["out_fmt"])
        b = to_bytes(data, p["in_fmt"])
        pt = self._make(mode, key, iv).decrypt(b)
        if p["padding"] and mode in ("ECB", "CBC"):
            try:
                pt = unpad(pt, self._block)
            except ValueError:
                pass
        return from_bytes(pt, p["out_fmt"])


class AESOp(_BlockCipher):
    name = "AES"
    _mod = AES if _HAVE else None
    _modes = ["ECB", "CBC", "CFB", "OFB", "CTR", "GCM"]
    _block = 16
    key_example = "0123456789abcdef"              # 16 bayt (AES-128)
    iv_example = "000102030405060708090a0b0c0d0e0f"  # 16 bayt (hex)

    def run(self, data, p):
        _need()
        if p["mode"] != "GCM":
            return super().run(data, p)
        # GCM ayrı ele alınır: şifreli metne 16 baytlık etiket eklenir
        key = to_bytes(p["key"], p["key_fmt"])
        nonce = to_bytes(p["iv"], p["iv_fmt"]) if p["iv"] else b"\x00" * 12
        if p["direction"] == "Encrypt":
            b = to_bytes(data, p["in_fmt"])
            c = AES.new(key, AES.MODE_GCM, nonce=nonce)
            ct, tag = c.encrypt_and_digest(b)
            return from_bytes(ct + tag, p["out_fmt"])
        raw = to_bytes(data, p["in_fmt"])
        ct, tag = raw[:-16], raw[-16:]
        c = AES.new(key, AES.MODE_GCM, nonce=nonce)
        pt = c.decrypt_and_verify(ct, tag)
        return from_bytes(pt, p["out_fmt"])


class DESOp(_BlockCipher):
    name = "DES"
    _mod = DES if _HAVE else None
    _block = 8
    key_example = "8bytekey"               # 8 bayt
    iv_example = "0001020304050607"        # 8 bayt (hex)


class DES3Op(_BlockCipher):
    name = "3DES (Triple DES)"
    _mod = DES3 if _HAVE else None
    _block = 8
    key_example = "0123456789abcdef01234567"  # 24 bayt
    iv_example = "0001020304050607"


class BlowfishOp(_BlockCipher):
    name = "Blowfish"
    _mod = Blowfish if _HAVE else None
    _block = 8
    key_example = "blowfkey"               # 8 bayt (4–56 arası olabilir)
    iv_example = "0001020304050607"


class CAST5Op(_BlockCipher):
    name = "CAST5 (CAST-128)"
    _mod = CAST if _HAVE else None
    _block = 8
    key_example = "cast5key"               # 5–16 bayt
    iv_example = "0001020304050607"


class _StreamCipher(Operation):
    category = "Modern şifreler"
    key_example = "secretkey"

    def params(self):
        return [DIR, _key(self.key_example), KEYFMT, _in(), OUT]

    def _cipher(self, key):
        raise NotImplementedError

    def run(self, data, p):
        _need()
        key = to_bytes(p["key"], p["key_fmt"])
        b = to_bytes(data, p["in_fmt"])
        out = self._cipher(key).encrypt(b) if p["direction"] == "Encrypt" else self._cipher(key).decrypt(b)
        return from_bytes(out, p["out_fmt"])


class RC4Op(_StreamCipher):
    name = "RC4 (ARC4)"

    def _cipher(self, key):
        return ARC4.new(key)


class ChaCha20Op(Operation):
    name = "ChaCha20"
    category = "Modern şifreler"

    def params(self):
        return [DIR, _key("0123456789abcdef0123456789abcdef"), KEYFMT,
                Param("nonce", "Nonce (8/12 bayt)", "text", default="0001020304050607",
                      placeholder="0001020304050607"),
                Param("nonce_fmt", "Nonce formatı", "choice", default="Hex",
                      choices=["Hex", "UTF-8", "Base64"]),
                _in(), OUT]

    def run(self, data, p):
        _need()
        key = to_bytes(p["key"], p["key_fmt"])
        nonce = to_bytes(p["nonce"], p["nonce_fmt"]) if p["nonce"] else b"\x00" * 8
        b = to_bytes(data, p["in_fmt"])
        c = ChaCha20.new(key=key, nonce=nonce)
        out = c.encrypt(b) if p["direction"] == "Encrypt" else c.decrypt(b)
        return from_bytes(out, p["out_fmt"])


class Salsa20Op(Operation):
    name = "Salsa20"
    category = "Modern şifreler"

    def params(self):
        return [DIR, _key("0123456789abcdef0123456789abcdef"), KEYFMT,
                Param("nonce", "Nonce (8 bayt)", "text", default="0001020304050607",
                      placeholder="0001020304050607"),
                Param("nonce_fmt", "Nonce formatı", "choice", default="Hex",
                      choices=["Hex", "UTF-8", "Base64"]),
                _in(), OUT]

    def run(self, data, p):
        _need()
        key = to_bytes(p["key"], p["key_fmt"])
        nonce = to_bytes(p["nonce"], p["nonce_fmt"]) if p["nonce"] else b"\x00" * 8
        b = to_bytes(data, p["in_fmt"])
        c = Salsa20.new(key=key, nonce=nonce)
        out = c.encrypt(b) if p["direction"] == "Encrypt" else c.decrypt(b)
        return from_bytes(out, p["out_fmt"])


class RSAOp(Operation):
    name = "RSA (PKCS1-OAEP)"
    category = "Modern şifreler"
    description = "PEM anahtarı yapıştırın. Encrypt=açık anahtar, Decrypt=özel anahtar."

    def params(self):
        return [DIR,
                Param("pem", "PEM anahtar", "multiline", default="",
                      placeholder="-----BEGIN PUBLIC KEY-----\n...\n-----END PUBLIC KEY-----",
                      help="Encrypt için açık anahtar, Decrypt için özel anahtar yapıştırın."),
                _in(), OUT]

    def run(self, data, p):
        _need()
        key = RSA.import_key(p["pem"].strip())
        cipher = PKCS1_OAEP.new(key)
        if p["direction"] == "Encrypt":
            b = to_bytes(data, p["in_fmt"])
            return from_bytes(cipher.encrypt(b), p["out_fmt"])
        b = to_bytes(data, p["in_fmt"])
        return from_bytes(cipher.decrypt(b), p["out_fmt"])


def _evp_bytes_to_key(password, salt, md_name, key_len, iv_len):
    """OpenSSL EVP_BytesToKey (iter=1): parola+salt'tan anahtar ve IV türetir."""
    import hashlib
    d = b""
    prev = b""
    while len(d) < key_len + iv_len:
        prev = hashlib.new(md_name, prev + password + salt).digest()
        d += prev
    return d[:key_len], d[key_len:key_len + iv_len]


class OpenSSLAESOp(Operation):
    name = "OpenSSL AES (enc -pass)"
    category = "Modern şifreler"
    description = ("openssl enc -aes-256-cbc -md sha256 -pass pass:PAROLA ile uyumlu. "
                   "'Salted__' başlığı + EVP_BytesToKey ile paroladan anahtar+IV türetir. "
                   "GSMG zarfları için: parola = sha256hex(cevap).")

    def params(self):
        return [Param("direction", "Yön", "choice", default="Decrypt", choices=["Decrypt", "Encrypt"]),
                Param("password", "Parola", "text", default="",
                      placeholder="örn. cevap ya da sha256hex(cevap)"),
                Param("pw_sha256", "Parolayı sha256hex'e çevir (GSMG zarf kuralı)", "bool",
                      default=False,
                      help="İşaretliyse gerçek parola = sha256hex(yazdığın parola). "
                           "GSMG zarfları parola=sha256hex(cevap) kullanır; cevabı yaz, bunu işaretle."),
                Param("cipher", "Şifre", "choice", default="aes-256-cbc",
                      choices=["aes-256-cbc", "aes-192-cbc", "aes-128-cbc"]),
                Param("md", "KDF özeti (-md)", "choice", default="sha256",
                      choices=["sha256", "md5", "sha1", "sha512"]),
                Param("in_fmt", "Giriş formatı", "choice", default="Base64", choices=["Base64", "Hex"]),
                Param("out_fmt", "Çıkış formatı", "choice", default="UTF-8",
                      choices=["UTF-8", "Latin-1", "Hex", "Base64"])]

    def run(self, data, p):
        _need()
        key_len = {"aes-128-cbc": 16, "aes-192-cbc": 24, "aes-256-cbc": 32}[p["cipher"]]
        md = p["md"]
        pw_str = p["password"]
        if p.get("pw_sha256"):
            pw_str = hashlib.sha256(pw_str.encode("utf-8")).hexdigest()
        pw = pw_str.encode("utf-8")
        if p["direction"] == "Decrypt":
            raw = to_bytes(data, p["in_fmt"])
            if raw[:8] == b"Salted__":
                salt, ct = raw[8:16], raw[16:]
            else:
                salt, ct = b"", raw
            key, iv = _evp_bytes_to_key(pw, salt, md, key_len, 16)
            if not ct or len(ct) % 16:
                raise ValueError("Şifreli metin blok boyunun katı değil (çözme için)")
            pt = AES.new(key, AES.MODE_CBC, iv).decrypt(ct)
            try:
                pt = unpad(pt, 16)
            except ValueError:
                pass
            return from_bytes(pt, p["out_fmt"])
        # Encrypt (openssl uyumlu: Salted__ + rastgele 8 bayt salt)
        import os as _os
        salt = _os.urandom(8)
        key, iv = _evp_bytes_to_key(pw, salt, md, key_len, 16)
        ct = AES.new(key, AES.MODE_CBC, iv).encrypt(pad(to_bytes(data, "UTF-8"), 16))
        return from_bytes(b"Salted__" + salt + ct, p["out_fmt"] if p["out_fmt"] in ("Base64", "Hex") else "Base64")


OPERATIONS = [
    AESOp(), DESOp(), DES3Op(), BlowfishOp(), CAST5Op(),
    RC4Op(), ChaCha20Op(), Salsa20Op(), RSAOp(), OpenSSLAESOp(),
]
