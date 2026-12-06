"""Modern simetrik/asimetrik şifreler — pycryptodome ile.

AES, DES, 3DES, Blowfish, CAST5, ARC4 (RC4), ChaCha20, Salsa20, RSA.
pycryptodome kurulu değilse araçlar yine listelenir ama çalıştırılınca
kurulum uyarısı verir.
"""
from __future__ import annotations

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


OPERATIONS = [
    AESOp(), DESOp(), DES3Op(), BlowfishOp(), CAST5Op(),
    RC4Op(), ChaCha20Op(), Salsa20Op(), RSAOp(),
]
