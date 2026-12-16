"""Modern simetrik/asimetrik şifreler — pycryptodome ile.

AES, DES, 3DES, Blowfish, CAST5, ARC4 (RC4), ChaCha20, Salsa20, RSA.
pycryptodome kurulu değilse araçlar yine listelenir ama çalıştırılınca
kurulum uyarısı verir.
"""
from __future__ import annotations

import hashlib
from dataclasses import replace
from types import MappingProxyType

from ..rawbytes import encode_lossless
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


#: Giriş/çıkış formatını yöne göre seçen seçenek (arayüz varsayılanı)
AUTO = "Oto (yöne göre)"
_ZERO_NOTE = ("Boş bırakılırsa tamamı sıfır değer kullanılır "
              "(çözmede 'IV=0' denemesi için; gerçek şifrelemede güvenli değildir).")

DIR = Param("direction", "Yön", "choice", default="Decrypt", choices=["Encrypt", "Decrypt"])
# Akış şifreleri: ad aynı ('direction'), yalnız açıklama farklı
DIR_STREAM = Param("direction", "Yön", "choice", default="Decrypt", choices=["Encrypt", "Decrypt"],
                   help="Akış şifresinde şifreleme ve çözme aynı işlemdir; yön sonucu değiştirmez, "
                        "yalnızca 'Oto' giriş/çıkış formatını belirler.")
KEYFMT = Param("key_fmt", "Anahtar formatı", "choice", default="UTF-8",
               choices=["UTF-8", "Hex", "Base64"])

# Blok şifre alanlarının etkinlik koşulları (yalnız arayüz ipucu; run() değerleri yine alır)
def _uses_iv(v):
    """ECB dışındaki her mod IV/nonce kullanır (GCM: nonce)."""
    return v.get("mode") != "ECB"


def _uses_padding(v):
    """PKCS7 dolgusu yalnız ECB/CBC'de geçerlidir."""
    return v.get("mode") in ("ECB", "CBC")


# Yalnız blok şifre ailesinde kullanılır (koşulu bu aileye özgüdür)
IVFMT = Param("iv_fmt", "IV formatı", "choice", default="Hex", choices=["Hex", "UTF-8", "Base64"],
              active_if=_uses_iv)
#: IV/nonce şifreli metnin başında mı? Kayıtta yoksa False (eski davranış: alandan okunur).
_PREFIX_LABEL = "IV/nonce girdinin başında"
_PREFIX_HELP = ("Açıkken Decrypt, IV/nonce'u çözülmüş şifreli metin baytlarının BAŞINDAN alır ve "
                "kalanı çözer ('IV / Nonce' alanı yok sayılır); Encrypt kullandığı IV/nonce'u çıktı "
                "baytlarının başına ekler (Base64/Hex kodlamasından önce), böylece gidiş-dönüş tutar.")
IV_PREFIX = Param("iv_prefix", _PREFIX_LABEL, "bool", default=False,
                  help=_PREFIX_HELP + " Uzunluk: blok boyu (AES 16, DES/3DES/Blowfish/CAST5 8); "
                       "AES-GCM'de 12 bayt nonce. ECB'de etkisizdir.",
                  active_if=_uses_iv)
OUT = Param("out_fmt", "Çıkış formatı", "choice", default=AUTO, choices=[AUTO] + BYTE_OUTPUT_FORMATS,
            help="Oto: Encrypt → Base64; Decrypt → UTF-8 (geçerli UTF-8 değilse Hex).")


def _key(example, sizes=""):
    return Param("key", "Anahtar", "text", default=example, placeholder=example,
                 help="Anahtar, 'Anahtar formatı' seçimine göre yorumlanır. UTF-8: her karakter "
                      "1 bayt (ASCII) sayılır; hex anahtar yapıştırıyorsanız formatı Hex yapın "
                      "(32 haneli hex UTF-8 bırakılırsa 16 değil 32 baytlık anahtar olur)."
                      + (" " + sizes if sizes else ""))


def _iv(example):
    return Param("iv", "IV / Nonce", "text", default=example, placeholder=example,
                 help="CBC/CFB/CFB8/OFB: IV (blok boyu kadar). CTR: tam blok başlangıç sayacı "
                      "(blok boyu kadar; OpenSSL -iv ile aynı). GCM: nonce (genelde 12 bayt). "
                      "ECB'de yok sayılır. " + _ZERO_NOTE,
                 active_if=_uses_iv)


def _in():
    return Param("in_fmt", "Giriş formatı", "choice", default=AUTO, choices=[AUTO] + BYTE_INPUT_FORMATS,
                 help="Oto: Encrypt → UTF-8; Decrypt → girdi tümüyle geçerli Hex ise Hex, değilse Base64 "
                      "(ikisi de değilse hata). Çözerken (Decrypt) şifreli metin genelde Base64 veya Hex'tir. "
                      "Dikkat: yalnız 0-9 / a-f hanelerinden oluşan kısa bir Base64 metni (ör. '1c29') "
                      "ya da '0x' ile başlayıp hex haneleriyle süren kısa bir Base64 metni (ör. '0xe0') "
                      "Oto'da Hex sayılır; böyle bir girdiyi çözerken formatı elle Base64 seçin.")


_B64_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=")


def _looks_hex(data):
    """Metin tümüyle geçerli Hex mi (Hex ayrıştırıcısı kabul ediyor ve en az bir bayt veriyor mu)?"""
    try:
        return bool(to_bytes(data, "Hex"))
    except Exception:
        return False


def _read(data, p, encrypt):
    """Girdiyi 'in_fmt'e göre bayta çevirir. Anahtar yoksa eski varsayılan (UTF-8) geçerlidir."""
    fmt = p.get("in_fmt", "UTF-8")
    if fmt != AUTO:
        return to_bytes(data, fmt)
    if encrypt:
        return to_bytes(data, "UTF-8")
    if _looks_hex(data):
        return to_bytes(data, "Hex")
    # Base64 (URL-güvenli alfabe ve satır sonları dahil); başka karakter varsa şifreli metin değildir
    b64 = "".join(data.split()).replace("-", "+").replace("_", "/")
    try:
        if not set(b64) <= _B64_CHARS:
            raise ValueError(b64)
        return to_bytes(b64, "Base64")
    except Exception:
        raise ValueError(
            "Girdi geçerli Hex ya da Base64 değil. Decrypt şifreli metin bekler; düz metni "
            "şifrelemek için Yön'ü Encrypt yapın ya da 'Giriş formatı'nı elle seçin.") from None


def _write(b, p, encrypt):
    """Sonucu 'out_fmt'e göre metne çevirir. Anahtar yoksa eski varsayılan (Base64) geçerlidir."""
    fmt = p.get("out_fmt", "Base64")
    if fmt == AUTO:
        if encrypt:
            fmt = "Base64"
        else:
            try:
                return b.decode("utf-8")
            except UnicodeDecodeError:
                fmt = "Hex"
    return from_bytes(b, fmt)


def _iv_bytes(text, fmt, default):
    """IV/nonce metnini bayta çevirir; boş alan → `default` (tamamı sıfır).

    Hex/Base64'te yalnız boşluk içeren alan da boş sayılır (UTF-8'de boşluk veridir)."""
    text = text or ""
    if not text or (fmt != "UTF-8" and not text.strip()):
        return default
    return to_bytes(text, fmt)


#: Dolgu denetimi: arayüz varsayılanı açık; run() içinde anahtar yoksa kapalı (eski davranış)
#: Bu parametre eklenmeden önce kaydedilmiş reçete düğümlerinde / son araç parametrelerinde
#: anahtar yoktur; arayüz eksik anahtarı params() varsayılanıyla (True) değil, aracın
#: `legacy_defaults` eşlemesindeki eski davranış değeriyle doldurmalıdır.
#: Eşleme birden çok araçta paylaşılır; yerinde değiştirilmesin diye salt-okunurdur.
_LEGACY_DEFAULTS = MappingProxyType({"strict_pad": False})
STRICT = Param("strict_pad", "Dolgu geçersizse hata ver", "bool", default=True,
               help="Çözmede PKCS7 dolgusu geçersizse (yanlış anahtar/parola/IV/mod'un en ucuz "
                    "işareti) hata verir. Kapatılırsa ham çözülmüş bloklar olduğu gibi gösterilir.")
# STRICT OpenSSL AES ile paylaşılır; blok şifrelerin koşullu kopyası (ad ve varsayılan aynı)
_STRICT_BLOCK = replace(STRICT, active_if=_uses_padding)


class _BlockCipher(Operation):
    category = "Modern şifreler"
    _mod = None
    _modes = ["ECB", "CBC", "CFB", "CFB8", "OFB", "CTR"]
    _block = 16
    key_example = ""
    key_sizes = ""
    iv_example = ""
    #: Kayıtta bulunmayan parametreler için eski davranış değerleri (bkz. STRICT)
    legacy_defaults = _LEGACY_DEFAULTS

    def params(self):
        return [DIR, _key(self.key_example, self.key_sizes), KEYFMT,
                Param("mode", "Mod", "choice", default="CBC", choices=self._modes,
                      help="CFB = tam blok geri besleme (CFB-128 / 8 baytlık bloklarda CFB-64; "
                           "OpenSSL -cfb ile aynı). CFB8 = 8 bit geri besleme (OpenSSL -cfb8)."),
                _iv(self.iv_example), IVFMT, IV_PREFIX,
                Param("padding", "Dolgu (PKCS7)", "bool", default=True,
                      help="Yalnız ECB/CBC'de geçerlidir (diğer modlarda etkisizdir). Decrypt'te sonda "
                           "geçerli PKCS7 dolgusu varsa kaldırılır; dolgusuz/ham veri (ör. anahtar "
                           "bloğu) çözerken kapatın, yoksa sondaki 01 / 02 02 … baytları silinebilir.",
                      active_if=_uses_padding),
                _STRICT_BLOCK,
                _in(), OUT]

    def _ctr(self, key, iv):
        # Tam blok sayaç (NIST SP800-38A / OpenSSL -iv): IV'nin tamamı başlangıç sayaç bloğudur
        if len(iv) != self._block:
            raise ValueError(f"CTR: IV (başlangıç sayacı) {self._block} bayt olmalı; "
                             f"verilen {len(iv)} bayt.")
        M = self._mod
        return M.new(key, M.MODE_CTR, nonce=b"", initial_value=int.from_bytes(iv, "big"))

    def _make(self, mode, key, iv):
        M = self._mod
        modes = {
            "ECB": lambda: M.new(key, M.MODE_ECB),
            "CBC": lambda: M.new(key, M.MODE_CBC, iv),
            "CFB": lambda: M.new(key, M.MODE_CFB, iv, segment_size=self._block * 8),
            "CFB8": lambda: M.new(key, M.MODE_CFB, iv, segment_size=8),
            "OFB": lambda: M.new(key, M.MODE_OFB, iv),
            "CTR": lambda: self._ctr(key, iv),
        }
        return modes[mode]()

    @staticmethod
    def _split_prefix(b, size):
        """Şifreli metnin başındaki `size` baytlık IV/nonce'u ayırır."""
        if len(b) < size:
            raise ValueError(f"'{_PREFIX_LABEL}' açık: şifreli metin en az {size} bayt (IV/nonce) "
                             f"olmalı; girdi yalnız {len(b)} bayt.")
        return b[:size], b[size:]

    def _iv_of(self, p, size):
        try:
            return _iv_bytes(p["iv"], p["iv_fmt"], b"\x00" * size)
        except Exception as e:
            raise ValueError(f"IV alanı çözümlenemedi (IV formatı: {p['iv_fmt']}): {e}") from e

    def _decrypt_raw(self, data, p, key, mode, prefix, iv):
        b = _read(data, p, False)
        if prefix:
            iv, b = self._split_prefix(b, self._block)
        cipher = self._make(mode, key, iv)      # anahtar/IV uzunluğu hataları önce gelsin
        if mode in ("ECB", "CBC") and len(b) % self._block:
            raise ValueError(
                f"Şifreli metin {len(b)} bayt; {mode} çözmede {self._block} baytın katı olmalı. "
                "Giriş formatı (Hex/Base64/UTF-8) yanlış seçilmiş ya da girdi şifreli metin değil "
                "(düz metni şifrelemek için Yön = Encrypt).")
        return cipher.decrypt(b)

    def padding_info(self, data, p):
        """Doğrulama için: çözmede dolgu kaldırılmadan önceki ham düz metin ve blok boyu
        (dolgu yalnız ECB/CBC + 'Dolgu' açıkken anlamlı; değilse None)."""
        _need()
        mode = p["mode"]
        if p.get("direction") != "Decrypt" or mode not in ("ECB", "CBC") or not p.get("padding"):
            return None
        key = to_bytes(p["key"], p["key_fmt"])
        prefix = bool(p.get("iv_prefix", False)) and mode != "ECB"
        iv = b"" if (mode == "ECB" or prefix) else self._iv_of(p, self._block)
        return self._decrypt_raw(data, p, key, mode, prefix, iv), self._block

    def run(self, data, p):
        _need()
        key = to_bytes(p["key"], p["key_fmt"])
        mode = p["mode"]
        prefix = bool(p.get("iv_prefix", False)) and mode != "ECB"
        encrypt = p["direction"] == "Encrypt"
        # ECB IV kullanmaz: alan ayrıştırılmaz (yarım yazılmış/bozuk IV ECB'yi düşürmesin).
        # IV girdinin başındaysa çözmede alan yok sayılır (ayrıştırılmaz).
        if mode == "ECB" or (prefix and not encrypt):
            iv = b""
        else:
            iv = self._iv_of(p, self._block)
        if encrypt:
            b = _read(data, p, True)
            if p["padding"] and mode in ("ECB", "CBC"):
                b = pad(b, self._block)
            ct = self._make(mode, key, iv).encrypt(b)
            return _write(iv + ct if prefix else ct, p, True)
        pt = self._decrypt_raw(data, p, key, mode, prefix, iv)
        if pt and p["padding"] and mode in ("ECB", "CBC"):
            try:
                pt = unpad(pt, self._block)
            except ValueError:
                if p.get("strict_pad", False):
                    raise ValueError(
                        "Dolgu geçersiz — anahtar, IV ya da mod büyük olasılıkla yanlış. "
                        "(Veri dolgusuz şifrelendiyse 'Dolgu (PKCS7)' kutusunu kapatın; ham çıktıyı "
                        "görmek için 'Dolgu geçersizse hata ver' kutusunu kapatın.)") from None
        return _write(pt, p, False)


class AESOp(_BlockCipher):
    name = "AES"
    description = ("Anahtar 16/24/32 bayt (AES-128/192/256). GCM: çıktı/girdi = şifreli metin + "
                   "16 bayt etiket (bitişik), nonce 'IV / Nonce' alanından (genelde 12 bayt).")
    _mod = AES if _HAVE else None
    _modes = ["ECB", "CBC", "CFB", "CFB8", "OFB", "CTR", "GCM"]
    _block = 16
    key_example = "gizli-anahtar-16"              # 16 bayt (AES-128); bilerek hex'e benzemez
    key_sizes = "AES: 16/24/32 bayt (AES-128/192/256)."
    iv_example = "000102030405060708090a0b0c0d0e0f"  # 16 bayt (hex)

    def run(self, data, p):
        _need()
        if p["mode"] != "GCM":
            return super().run(data, p)
        # GCM ayrı ele alınır: şifreli metne 16 baytlık etiket eklenir
        key = to_bytes(p["key"], p["key_fmt"])
        prefix = bool(p.get("iv_prefix", False))
        if p["direction"] == "Encrypt":
            nonce = self._iv_of(p, 12)
            if prefix and len(nonce) != 12:
                # Decrypt baştan tam 12 bayt keser: gidiş-dönüş için önekli nonce 12 bayt olmalı
                raise ValueError("GCM'de 'IV/nonce girdinin başında' açıkken nonce 12 bayt olmalı "
                                 f"(IV alanı {len(nonce)} bayt).")
            b = _read(data, p, True)
            c = AES.new(key, AES.MODE_GCM, nonce=nonce)
            ct, tag = c.encrypt_and_digest(b)
            return _write((nonce if prefix else b"") + ct + tag, p, True)
        raw = _read(data, p, False)
        if prefix:
            nonce, raw = self._split_prefix(raw, 12)
        else:
            nonce = self._iv_of(p, 12)
        if len(raw) < 16:
            raise ValueError("GCM girdisi 'şifreli metin + 16 bayt etiket' olmalı; "
                             f"girdi yalnız {len(raw)} bayt.")
        ct, tag = raw[:-16], raw[-16:]
        c = AES.new(key, AES.MODE_GCM, nonce=nonce)
        try:
            pt = c.decrypt_and_verify(ct, tag)
        except ValueError as e:
            raise ValueError(
                f"GCM etiket doğrulaması başarısız ({e}): anahtar ya da IV yanlış, veya etiket "
                "eksik/ayrı. Girdi 'şifreli metin + 16 bayt etiket' (bitişik) olmalı.") from None
        return _write(pt, p, False)


class DESOp(_BlockCipher):
    name = "DES"
    _mod = DES if _HAVE else None
    _block = 8
    key_example = "8bytekey"               # 8 bayt
    key_sizes = "DES: 8 bayt."
    iv_example = "0001020304050607"        # 8 bayt (hex)


class DES3Op(_BlockCipher):
    name = "3DES (Triple DES)"
    _mod = DES3 if _HAVE else None
    _block = 8
    key_example = "gizli-anahtar-3des-24-bt"  # 24 bayt
    key_sizes = "3DES: 16 ya da 24 bayt."
    iv_example = "0001020304050607"


class BlowfishOp(_BlockCipher):
    name = "Blowfish"
    _mod = Blowfish if _HAVE else None
    _block = 8
    key_example = "blowfkey"               # 8 bayt (4–56 arası olabilir)
    key_sizes = "Blowfish: 4–56 bayt."
    iv_example = "0001020304050607"


class CAST5Op(_BlockCipher):
    name = "CAST5 (CAST-128)"
    _mod = CAST if _HAVE else None
    _block = 8
    key_example = "cast5key"               # 5–16 bayt
    key_sizes = "CAST5: 5–16 bayt."
    iv_example = "0001020304050607"


class _StreamCipher(Operation):
    category = "Modern şifreler"
    key_example = "secretkey"
    key_sizes = ""

    def params(self):
        return [DIR_STREAM, _key(self.key_example, self.key_sizes), KEYFMT, _in(), OUT]

    def _cipher(self, key):
        raise NotImplementedError

    def run(self, data, p):
        _need()
        key = to_bytes(p["key"], p["key_fmt"])
        enc = p["direction"] == "Encrypt"
        b = _read(data, p, enc)
        out = self._cipher(key).encrypt(b) if enc else self._cipher(key).decrypt(b)
        return _write(out, p, enc)


class RC4Op(_StreamCipher):
    name = "RC4 (ARC4)"

    def _cipher(self, key):
        return ARC4.new(key)


class ChaCha20Op(Operation):
    name = "ChaCha20"
    category = "Modern şifreler"

    def params(self):
        return [DIR_STREAM, _key("gizli-anahtar-32-bayt-uzunlukta!", "ChaCha20: 32 bayt."), KEYFMT,
                Param("nonce", "Nonce (8/12 bayt)", "text", default="0001020304050607",
                      placeholder="0001020304050607", help=_ZERO_NOTE),
                Param("nonce_fmt", "Nonce formatı", "choice", default="Hex",
                      choices=["Hex", "UTF-8", "Base64"]),
                Param("iv_prefix", _PREFIX_LABEL, "bool", default=False,
                      help=_PREFIX_HELP + " Baştaki nonce uzunluğu 'Baştaki nonce uzunluğu' alanından."),
                Param("prefix_nonce_len", "Baştaki nonce uzunluğu (bayt)", "choice", default="8",
                      choices=["8", "12"],
                      help="Yalnız 'IV/nonce girdinin başında' açıkken Decrypt'te kullanılır: 8 bayt "
                           "(orijinal ChaCha20) ya da 12 bayt (RFC 7539). Encrypt'te başa eklenen "
                           "nonce, 'Nonce' alanındaki değerdir."),
                _in(), OUT]

    def run(self, data, p):
        _need()
        key = to_bytes(p["key"], p["key_fmt"])
        enc = p["direction"] == "Encrypt"
        prefix = bool(p.get("iv_prefix", False))
        b = _read(data, p, enc)
        if prefix and not enc:
            nonce, b = _BlockCipher._split_prefix(b, int(p.get("prefix_nonce_len", "8")))
        else:
            nonce = _iv_bytes(p["nonce"], p["nonce_fmt"], b"\x00" * 8)
        c = ChaCha20.new(key=key, nonce=nonce)
        out = c.encrypt(b) if enc else c.decrypt(b)
        if prefix and enc:
            out = nonce + out
        return _write(out, p, enc)


class Salsa20Op(Operation):
    name = "Salsa20"
    category = "Modern şifreler"

    def params(self):
        return [DIR_STREAM, _key("gizli-anahtar-32-bayt-uzunlukta!", "Salsa20: 16 ya da 32 bayt."), KEYFMT,
                Param("nonce", "Nonce (8 bayt)", "text", default="0001020304050607",
                      placeholder="0001020304050607", help=_ZERO_NOTE),
                Param("nonce_fmt", "Nonce formatı", "choice", default="Hex",
                      choices=["Hex", "UTF-8", "Base64"]),
                Param("iv_prefix", _PREFIX_LABEL, "bool", default=False,
                      help=_PREFIX_HELP + " Salsa20: 8 bayt."),
                _in(), OUT]

    def run(self, data, p):
        _need()
        key = to_bytes(p["key"], p["key_fmt"])
        enc = p["direction"] == "Encrypt"
        prefix = bool(p.get("iv_prefix", False))
        b = _read(data, p, enc)
        if prefix and not enc:
            nonce, b = _BlockCipher._split_prefix(b, 8)
        else:
            nonce = _iv_bytes(p["nonce"], p["nonce_fmt"], b"\x00" * 8)
        c = Salsa20.new(key=key, nonce=nonce)
        out = c.encrypt(b) if enc else c.decrypt(b)
        if prefix and enc:
            out = nonce + out
        return _write(out, p, enc)


class RSAOp(Operation):
    name = "RSA (PKCS1-OAEP)"
    category = "Modern şifreler"
    description = ("PEM anahtarı yapıştırın. Encrypt=açık anahtar, Decrypt=özel anahtar. "
                   "Yalnız OAEP (SHA-1) dolgusu; PKCS#1 v1.5 ve parola korumalı anahtar "
                   "desteklenmez. Şifreleme rastgeledir: her çalıştırmada farklı çıktı üretir.")

    def params(self):
        return [DIR,
                Param("pem", "PEM anahtar", "multiline", default="",
                      placeholder="-----BEGIN PUBLIC KEY-----\n...\n-----END PUBLIC KEY-----",
                      help="Encrypt için açık anahtar, Decrypt için özel anahtar yapıştırın."),
                _in(), OUT]

    def run(self, data, p):
        _need()
        pem = p["pem"].strip()
        if not pem:
            raise ValueError("PEM anahtar alanı boş.")
        if "ENCRYPTED" in pem:
            raise ValueError("Parola korumalı (ENCRYPTED) anahtar desteklenmiyor. Önce parolayı "
                             "kaldırın: openssl pkey -in sifreli.key -out acik.key")
        try:
            key = RSA.import_key(pem)
        except Exception as e:
            # Kesik/bozuk anahtarda kütüphane ham IndexError vb. verebiliyor
            raise ValueError(
                f"Anahtar çözümlenemedi ({type(e).__name__}: {e}). PEM ya da OpenSSH biçiminde "
                "TAM anahtar yapıştırın (başı/sonu kesilmemiş olmalı).") from None
        cipher = PKCS1_OAEP.new(key)
        if p["direction"] == "Encrypt":
            b = _read(data, p, True)
            limit = key.size_in_bytes() - 42            # OAEP (SHA-1): k - 2·20 - 2
            if limit < 1:
                raise ValueError(
                    f"Anahtar çok kısa ({key.size_in_bits()} bit); OAEP (SHA-1) en az 43 baytlık "
                    "(344 bit) anahtar ister. Anahtar kesik yapıştırılmış olabilir.")
            if len(b) > limit:
                raise ValueError(
                    f"Düz metin {len(b)} bayt; bu anahtarla ({key.size_in_bits()} bit) OAEP (SHA-1) "
                    f"en çok {limit} bayt şifreleyebilir. Daha uzun veri için önce simetrik bir "
                    "şifre (ör. AES) kullanın.")
            return _write(cipher.encrypt(b), p, True)
        if not key.has_private():
            raise ValueError("Decrypt için özel anahtar gerekir; yapıştırılan anahtar açık anahtar.")
        b = _read(data, p, False)
        try:
            pt = cipher.decrypt(b)
        except ValueError as e:
            low = str(e).lower()
            if "incorrect length" in low:
                raise ValueError(
                    f"Şifreli metin {len(b)} bayt; anahtar boyu kadar ({key.size_in_bytes()} bayt) "
                    "olmalı. Giriş formatını (Hex/Base64) denetleyin.") from None
            if "incorrect decryption" not in low:
                raise
            raise ValueError(
                "Çözme başarısız: anahtar yanlış ya da şifreli metin OAEP (SHA-1) ile üretilmemiş "
                "(openssl pkeyutl öntanımlı olarak PKCS#1 v1.5 kullanır; bu araç yalnız OAEP çözer).") from None
        return _write(pt, p, False)


def _evp_bytes_to_key(password, salt, md_name, key_len, iv_len):
    """OpenSSL EVP_BytesToKey (iter=1): parola+salt'tan anahtar ve IV türetir."""
    import hashlib
    d = b""
    prev = b""
    while len(d) < key_len + iv_len:
        prev = hashlib.new(md_name, prev + password + salt).digest()
        d += prev
    return d[:key_len], d[key_len:key_len + iv_len]


#: PBKDF2 sonuçlarının küçük önbelleği: aynı parola/salt ile art arda çalıştırmada (doğrulama
#: satırı, yazarken çalıştırma, reçete yenileme) yüksek tekrar sayısı yeniden hesaplanmasın
_PBKDF2_CACHE = {}
_PBKDF2_CACHE_MAX = 32


def _openssl_key_iv(pw, salt, md, key_len, p):
    """openssl enc anahtar + IV: EVP_BytesToKey (iter=1) ya da -pbkdf2 (PBKDF2-HMAC-md, iter)."""
    if p.get("kdf", "EVP_BytesToKey") == "PBKDF2":
        it = max(1, int(p.get("iter", 10000)))
        ck = (bytes(pw), bytes(salt), md, key_len, it)
        dk = _PBKDF2_CACHE.get(ck)
        if dk is None:
            dk = hashlib.pbkdf2_hmac(md, pw, salt, it, key_len + 16)
            if len(_PBKDF2_CACHE) >= _PBKDF2_CACHE_MAX:
                _PBKDF2_CACHE.pop(next(iter(_PBKDF2_CACHE)))
            _PBKDF2_CACHE[ck] = dk
        return dk[:key_len], dk[key_len:]
    return _evp_bytes_to_key(pw, salt, md, key_len, 16)


class OpenSSLAESOp(Operation):
    name = "OpenSSL AES (enc -pass)"
    category = "Modern şifreler"
    description = ("openssl enc -aes-256-cbc -md sha256 -pass pass:PAROLA ile uyumlu. "
                   "'Salted__' başlığı + EVP_BytesToKey ile paroladan anahtar+IV türetir. "
                   "GSMG zarfları için: parola = sha256hex(cevap). "
                   "Anahtar türetme: EVP_BytesToKey (iter=1, varsayılan) ya da -pbkdf2 / -iter N. "
                   "Encrypt çıktısı tek satır Base64'tür; openssl ile açarken -a -A kullanın.")
    #: Kayıtta bulunmayan parametreler için eski davranış değerleri (bkz. STRICT)
    legacy_defaults = _LEGACY_DEFAULTS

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
                Param("kdf", "Anahtar türetme", "choice", default="EVP_BytesToKey",
                      choices=["EVP_BytesToKey", "PBKDF2"],
                      help="EVP_BytesToKey: openssl enc'in varsayılanı (CryptoJS de bunu md5 ile "
                           "kullanır). PBKDF2: openssl enc -pbkdf2 [-iter N]."),
                Param("iter", "PBKDF2 tekrar sayısı (-iter)", "int", default=10000, minimum=1,
                      maximum=10_000_000,
                      help="Yalnız 'Anahtar türetme: PBKDF2' iken kullanılır. openssl enc -pbkdf2 "
                           "varsayılanı 10000."),
                STRICT,
                Param("in_fmt", "Giriş formatı", "choice", default="Base64", choices=["Base64", "Hex"],
                      help="Şifreli metnin formatı (Decrypt girdisi). Encrypt'te etkisizdir: "
                           "düz metin her zaman UTF-8 metin olarak alınır."),
                Param("out_fmt", "Çıkış formatı", "choice", default="UTF-8",
                      choices=["UTF-8", "Latin-1", "Hex", "Base64"],
                      help="Decrypt: düz metnin gösterimi. Encrypt: şifreli metin yalnız Base64 ya da "
                           "Hex olur (UTF-8/Latin-1 seçiliyse Base64 üretilir).")]

    @staticmethod
    def _decrypt_raw(data, p, pw, md, key_len):
        in_fmt = p["in_fmt"]
        # Hex çıktıyla şifrelenip Base64 seçili bırakılmış girdi: saf hex ve 'Salted__'
        # (53616c7465645f5f) ile başlıyorsa Hex'tir (aynı dizgi Base64 olarak çöp verir)
        if (in_fmt == "Base64" and _looks_hex(data)
                and "".join(data.split()).lower().startswith("53616c7465645f5f")):
            in_fmt = "Hex"
        raw = to_bytes(data, in_fmt)
        if raw[:8] == b"Salted__":
            salt, ct = raw[8:16], raw[16:]
        else:
            salt, ct = b"", raw
        key, iv = _openssl_key_iv(pw, salt, md, key_len, p)
        if not ct or len(ct) % 16:
            raise ValueError("Şifreli metin blok boyunun katı değil (çözme için)")
        return AES.new(key, AES.MODE_CBC, iv).decrypt(ct)

    @staticmethod
    def _password(p):
        pw_str = p["password"]
        if p.get("pw_sha256"):
            pw_str = hashlib.sha256(encode_lossless(pw_str)).hexdigest()
        return encode_lossless(pw_str)

    def padding_info(self, data, p):
        """Doğrulama için: dolgu kaldırılmadan önceki ham düz metin ve blok boyu (16)."""
        _need()
        if p.get("direction") != "Decrypt":
            return None
        key_len = {"aes-128-cbc": 16, "aes-192-cbc": 24, "aes-256-cbc": 32}[p["cipher"]]
        return self._decrypt_raw(data, p, self._password(p), p["md"], key_len), 16

    def run(self, data, p):
        _need()
        key_len = {"aes-128-cbc": 16, "aes-192-cbc": 24, "aes-256-cbc": 32}[p["cipher"]]
        md = p["md"]
        pw = self._password(p)
        if p["direction"] == "Decrypt":
            pt = self._decrypt_raw(data, p, pw, md, key_len)
            try:
                pt = unpad(pt, 16)
            except ValueError:
                if p.get("strict_pad", False):
                    raise ValueError(
                        "Dolgu geçersiz — parola, şifre, KDF özeti (-md) ya da anahtar türetme büyük "
                        "olasılıkla yanlış (openssl: 'bad decrypt'). Veri -pbkdf2 / -iter ile "
                        "üretildiyse 'Anahtar türetme: PBKDF2' seçip tekrar sayısını girin. "
                        "Ham çıktıyı görmek için 'Dolgu geçersizse hata ver' kutusunu kapatın.") from None
            return from_bytes(pt, p["out_fmt"])
        # Encrypt (openssl uyumlu: Salted__ + rastgele 8 bayt salt)
        import os as _os
        salt = _os.urandom(8)
        key, iv = _openssl_key_iv(pw, salt, md, key_len, p)
        ct = AES.new(key, AES.MODE_CBC, iv).encrypt(pad(to_bytes(data, "UTF-8"), 16))
        return from_bytes(b"Salted__" + salt + ct, p["out_fmt"] if p["out_fmt"] in ("Base64", "Hex") else "Base64")


OPERATIONS = [
    AESOp(), DESOp(), DES3Op(), BlowfishOp(), CAST5Op(),
    RC4Op(), ChaCha20Op(), Salsa20Op(), RSAOp(), OpenSSLAESOp(),
]
