"""Bilinen şifreli / kodlanmış / sıkıştırılmış biçimlerin imzayla tanınması.

`detect(metin)`  : metnin KENDİSİ bilinen bir biçim mi (en kesin eşleşmeler önce).
`find_embedded(metin)` : metnin İÇİNDE (mesaj + blok gibi) bilinen biçimde bloklar.

Karar mümkün olduğunca ÇÖZÜLMÜŞ baytlar üzerinden verilir (Base64 / hex önekleri yalnız hızlı ön
süzgeçtir); tek baytlık ya da zayıf imzalar yalnız yapısal bir denetimle kabul edilir. Kaynaklar
(RFC'ler, OpenSSL / CryptoJS / BIP-38 / Electrum belgeleri) her kaydın `source` alanındadır.

Her imza bir sözlüktür:
  id, name, family, kind       — kind: encrypted | encoding | compression | result | hash | weak
  implies                      — algoritma / KDF / yerleşim özeti (Türkçe)
  needs                        — çözmek için gereken ("parola", "anahtar", None)
  verifiable                   — yanlış anahtar anlaşılır mı: "mac" | "padding" | "checksum" | "none"
  tool                         — bu uygulamada çözen araç: (araç adı, değerler) ya da None
  external                     — uygulamada çözücü yoksa dış araç önerisi
  confidence                   — "V" (doğrulandı) | "K" (spesifikasyondan) | "U" (sezgisel)
  span                         — (başlangıç, bitiş): metindeki yeri
  text                         — eşleşen metin parçası (blok)
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import zlib

# --------------------------------------------------------------------------- yardımcılar
_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_B58I = {c: i for i, c in enumerate(_B58)}


def _b58check(s):
    if not s or any(c not in _B58I for c in s):
        return None
    n = 0
    for c in s:
        n = n * 58 + _B58I[c]
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    raw = b"\0" * (len(s) - len(s.lstrip("1"))) + raw
    if len(raw) < 5:
        return None
    body, chk = raw[:-4], raw[-4:]
    if hashlib.sha256(hashlib.sha256(body).digest()).digest()[:4] != chk:
        return None
    return body


def _b64bytes(t, urlsafe=False):
    t = "".join(t.split())
    if urlsafe:
        t = t.replace("-", "+").replace("_", "/")
    t += "=" * (-len(t) % 4)
    try:
        return base64.b64decode(t, validate=True)
    except (binascii.Error, ValueError):
        return None


def _hexbytes(t):
    t = "".join(t.split())
    if len(t) < 2 or len(t) % 2:
        return None
    try:
        return bytes.fromhex(t)
    except ValueError:
        return None


def _sig(id_, name, family, kind, implies, needs=None, verifiable="none", tool=None,
         external="", confidence="V", source=""):
    return {"id": id_, "name": name, "family": family, "kind": kind, "implies": implies,
            "needs": needs, "verifiable": verifiable, "tool": tool, "external": external,
            "confidence": confidence, "source": source}


_OPENSSL_TOOL = "OpenSSL AES (enc -pass)"
_ZIP_TOOL = "Sıkıştırma aç"

# --------------------------------------------------------------------------- bayt imzaları
# (önek baytları, imza oluşturucu (ham baytlar, giriş biçimi) -> imza ya da None)


def _salted(raw, fmt):
    if raw[:8] != b"Salted__" or len(raw) < 32 or (len(raw) - 16) % 16:
        return None
    return _sig("openssl-salted", "OpenSSL enc / CryptoJS (Salted__)", "Parola tabanlı kap", "encrypted",
                "AES-256-CBC (varsayılan) · 8 bayt salt · anahtar+IV: EVP_BytesToKey(md5: CryptoJS ve "
                "OpenSSL < 1.1.0; sha256: OpenSSL ≥ 1.1.0) ya da PBKDF2 (-pbkdf2, 10000 tekrar)",
                needs="parola", verifiable="padding",
                tool=(_OPENSSL_TOOL, {"direction": "Decrypt", "in_fmt": fmt, "cipher": "aes-256-cbc",
                                      "md": "sha256", "kdf": "EVP_BytesToKey"}),
                source="https://docs.openssl.org/3.0/man1/openssl-enc/")


def _gzip(raw, fmt):
    if raw[:3] != b"\x1f\x8b\x08":
        return None
    return _sig("gzip", "gzip", "Sıkıştırma", "compression", "Deflate + CRC32 (şifresiz)",
                verifiable="checksum", tool=(_ZIP_TOOL, {"in_fmt": fmt, "mode": "gzip"}),
                source="https://www.rfc-editor.org/rfc/rfc1952")


def _zlib(raw, fmt):
    if len(raw) < 8 or raw[0] != 0x78 or (raw[0] * 256 + raw[1]) % 31:
        return None
    try:
        zlib.decompressobj().decompress(raw[:64])
    except zlib.error:
        return None
    return _sig("zlib", "zlib", "Sıkıştırma", "compression", "Deflate + Adler-32 (şifresiz)",
                verifiable="checksum", tool=(_ZIP_TOOL, {"in_fmt": fmt, "mode": "zlib"}),
                source="https://www.rfc-editor.org/rfc/rfc1950")


def _bzip2(raw, fmt):
    if raw[:3] != b"BZh" or raw[3:4] not in b"123456789" or raw[4:10] != bytes.fromhex("314159265359"):
        return None
    return _sig("bzip2", "bzip2", "Sıkıştırma", "compression", "BWT + CRC32 (şifresiz)",
                verifiable="checksum", tool=(_ZIP_TOOL, {"in_fmt": fmt, "mode": "bz2"}),
                source="https://sourceware.org/bzip2/")


def _xz(raw, fmt):
    if raw[:6] != b"\xfd7zXZ\x00":
        return None
    return _sig("xz", "xz", "Sıkıştırma", "compression", "LZMA2 (şifresiz)", verifiable="checksum",
                tool=(_ZIP_TOOL, {"in_fmt": fmt, "mode": "xz"}),
                source="https://tukaani.org/xz/xz-file-format.txt")


def _simple(prefix, id_, name, family, kind, implies, needs=None, verifiable="none", external="",
            confidence="V", source="", min_len=0):
    def f(raw, fmt):
        if raw[:len(prefix)] != prefix or len(raw) < max(min_len, len(prefix)):
            return None
        return _sig(id_, name, family, kind, implies, needs=needs, verifiable=verifiable,
                    external=external, confidence=confidence, source=source)
    return f


def _zip(raw, fmt):
    if raw[:4] != b"PK\x03\x04" or len(raw) < 30:
        return None
    flag = raw[6] | raw[7] << 8
    method = raw[8] | raw[9] << 8
    if flag & 1:
        how = ("WinZip AES (PBKDF2-HMAC-SHA1 1000, AES-CTR + HMAC)" if method == 99
               else "ZipCrypto (PKWARE akış şifresi; known-plaintext saldırısına açık)")
        return _sig("zip-encrypted", "ZIP (parolalı)", "Arşiv", "encrypted", how, needs="parola",
                    verifiable="mac" if method == 99 else "checksum",
                    external="7-Zip / unzip / pyzipper; ZipCrypto için bkcrack",
                    source="https://pkware.cachefly.net/webdocs/casestudies/APPNOTE.TXT")
    return _sig("zip", "ZIP arşivi", "Arşiv", "compression", "Şifresiz ZIP (deflate/store)",
                verifiable="checksum", external="7-Zip / unzip",
                source="https://pkware.cachefly.net/webdocs/casestudies/APPNOTE.TXT")


def _fernet(raw, fmt):
    if raw[:1] != b"\x80" or len(raw) < 73 or (len(raw) - 57) % 16:
        return None
    return _sig("fernet", "Fernet belirteci", "Parola tabanlı kap", "encrypted",
                "AES-128-CBC + HMAC-SHA256; 32 baytlık anahtar (ilk 16 imza, son 16 şifre)",
                needs="anahtar (32 bayt, urlsafe Base64)", verifiable="mac",
                external="Python cryptography.fernet",
                source="https://github.com/fernet/spec/blob/master/Spec.md")


def _pgp_len_ok(raw):
    """Eski biçim paket: başlıktaki uzunluk + başlık ≤ toplam ve paket makul (≥ 12 bayt)."""
    if raw[0] & 0x03 == 0:
        n, h = raw[1], 2
    elif raw[0] & 0x03 == 1:
        n, h = raw[1] << 8 | raw[2], 3
    else:
        return False
    return 12 <= n and n + h <= len(raw)


def _pgp(raw, fmt):
    """Eski biçim OpenPGP paket başlığı + yapısal denetim (sürüm baytı)."""
    if len(raw) < 6:
        return None
    b0 = raw[0]
    if b0 == 0x8c and raw[1] == 0x0d and raw[2] == 0x04:          # SKESK v4 (gpg -c)
        algo = {3: "CAST5", 7: "AES-128", 8: "AES-192", 9: "AES-256"}.get(raw[3], f"algo {raw[3]}")
        return _sig("pgp-skesk", "OpenPGP simetrik şifreli ileti (gpg -c)", "OpenPGP", "encrypted",
                    f"{algo} · S2K (salt + tekrar) · MDC/AEAD ile doğrulanır", needs="parola",
                    verifiable="mac", external="gpg --decrypt",
                    source="https://www.rfc-editor.org/rfc/rfc4880#section-5.3")
    if b0 in (0x84, 0x85) and raw[3 if b0 == 0x85 else 2] == 0x03 and _pgp_len_ok(raw):  # PKESK v3
        return _sig("pgp-pkesk", "OpenPGP açık anahtarla şifreli ileti", "OpenPGP", "encrypted",
                    "Alıcının açık anahtarıyla sarılmış oturum anahtarı (alıcı key-id pakette açık)",
                    needs="alıcının gizli anahtarı", verifiable="mac", external="gpg --decrypt",
                    source="https://www.rfc-editor.org/rfc/rfc4880#section-5.1")
    return None


def _bie(raw, fmt):
    if raw[:4] not in (b"BIE1", b"BIE2") or len(raw) < 4 + 33 + 16 + 32:
        return None
    return _sig("electrum-bie", "Electrum şifreli cüzdan (" + raw[:4].decode() + ")", "Kripto para",
                "encrypted", "ECIES: PBKDF2-HMAC-SHA512(parola, 1024) · AES-128-CBC + HMAC-SHA256 · "
                "düz metin zlib'li JSON", needs="cüzdan parolası", verifiable="mac",
                external="Electrum", source="https://github.com/spesmilo/electrum/blob/master/electrum/crypto.py")


_BYTE_RULES = [
    _salted, _bie,
    _simple(b"\x00GITCRYPT\x00", "git-crypt", "git-crypt", "Parola tabanlı kap", "encrypted",
            "AES-256-CTR · nonce = HMAC-SHA1(düz metin)[:12]", needs="git-crypt anahtar dosyası",
            verifiable="checksum", external="git-crypt unlock",
            source="https://github.com/AGWA/git-crypt"),
    _simple(b"age-encryption.org/v1\n", "age", "age", "Parola tabanlı kap", "encrypted",
            "ChaCha20-Poly1305 STREAM · scrypt (parola) ya da X25519 alıcı", needs="parola / kimlik",
            verifiable="mac", external="age -d", confidence="K", source="https://age-encryption.org/v1"),
    _simple(b"7z\xbc\xaf\x27\x1c", "7z", "7-Zip arşivi", "Arşiv", "encrypted",
            "Parolalıysa 7zAES: AES-256-CBC, anahtar = SHA-256 × 2^19", needs="parola (parolalıysa)",
            verifiable="checksum", external="7-Zip", source="https://www.7-zip.org/"),
    _simple(b"Rar!\x1a\x07\x01\x00", "rar5", "RAR 5 arşivi", "Arşiv", "encrypted",
            "Parolalıysa AES-256-CBC + PBKDF2-HMAC-SHA256", needs="parola (parolalıysa)",
            verifiable="mac", external="WinRAR / unrar", confidence="K",
            source="https://www.rarlab.com/technote.htm"),
    _simple(b"Rar!\x1a\x07\x00", "rar4", "RAR 4 arşivi", "Arşiv", "encrypted",
            "Parolalıysa AES-128 + SHA-1 tabanlı KDF", needs="parola (parolalıysa)",
            verifiable="checksum", external="WinRAR / unrar", confidence="K",
            source="https://www.rarlab.com/technote.htm"),
    _zip, _gzip, _bzip2, _xz,
    _simple(b"\x28\xb5\x2f\xfd", "zstd", "zstd", "Sıkıştırma", "compression", "Zstandard (şifresiz)",
            verifiable="checksum", external="zstd -d", source="https://www.rfc-editor.org/rfc/rfc8878"),
    _simple(b"\x04\x22\x4d\x18", "lz4", "LZ4 çerçevesi", "Sıkıştırma", "compression", "LZ4 (şifresiz)",
            external="lz4 -d", source="https://github.com/lz4/lz4/blob/dev/doc/lz4_Frame_format.md"),
    _pgp, _fernet, _zlib,
    _simple(b"\x89PNG\r\n\x1a\n", "png", "PNG görüntüsü", "Dosya", "weak",
            "Görüntü — steganografi aşaması olabilir", source="https://www.garykessler.net/library/file_sigs.html"),
    _simple(b"\xff\xd8\xff", "jpeg", "JPEG görüntüsü", "Dosya", "weak",
            "Görüntü — steganografi aşaması olabilir", source="https://www.garykessler.net/library/file_sigs.html"),
    _simple(b"%PDF-", "pdf", "PDF belgesi", "Dosya", "weak", "Belge",
            source="https://www.garykessler.net/library/file_sigs.html"),
]


def _byte_signature(raw, fmt):
    for rule in _BYTE_RULES:
        sig = rule(raw, fmt)
        if sig is not None:
            return sig
    return None


# --------------------------------------------------------------------------- metin imzaları
_BEGIN_RE = re.compile(r"-----BEGIN ([A-Z0-9 ]{1,60})-----")
_END_RE = re.compile(r"-----END ([A-Z0-9 ]{1,60})-----")


def _armor_blocks(t):
    """(etiket, gövde, başlangıç, bitiş) — her BEGIN için aynı etiketli ilk END (doğrusal)."""
    import bisect
    ends = {}
    for m in _END_RE.finditer(t):
        ends.setdefault(m.group(1), []).append((m.start(), m.end()))
    out = []
    for m in _BEGIN_RE.finditer(t):
        lst = ends.get(m.group(1))
        if not lst:
            continue
        i = bisect.bisect_left(lst, (m.end(), -1))
        if i < len(lst):
            out.append((m.group(1), t[m.end():lst[i][0]], m.start(), lst[i][1]))
    return out
_ARMOR = {
    "PGP MESSAGE": ("pgp-armor", "OpenPGP şifreli ileti (armor)", "encrypted", "parola / gizli anahtar",
                    "gpg --decrypt", "mac"),
    "PGP SIGNED MESSAGE": ("pgp-signed", "OpenPGP imzalı ileti", "weak", None, "gpg --verify", "none"),
    "PGP PRIVATE KEY BLOCK": ("pgp-secret", "OpenPGP gizli anahtar", "encrypted", "parola (korumalıysa)",
                              "gpg --import", "mac"),
    "PGP PUBLIC KEY BLOCK": ("pgp-public", "OpenPGP açık anahtar", "weak", None, "gpg --import", "none"),
    "PGP SIGNATURE": ("pgp-sig", "OpenPGP imza", "weak", None, "gpg --verify", "none"),
    "AGE ENCRYPTED FILE": ("age-armor", "age şifreli dosya (armor)", "encrypted", "parola / kimlik",
                           "age -d", "mac"),
    "ENCRYPTED PRIVATE KEY": ("pkcs8-enc", "PKCS#8 şifreli özel anahtar", "encrypted", "parola",
                              "openssl pkcs8", "padding"),
    "OPENSSH PRIVATE KEY": ("openssh", "OpenSSH özel anahtarı", "encrypted", "parola (korumalıysa)",
                            "ssh-keygen -y", "checksum"),
}


def _text_signatures(t):
    out = []
    for label, body, a0, a1 in _armor_blocks(t):
        info = _ARMOR.get(label)
        if info is None and label.endswith("PRIVATE KEY") and "Proc-Type: 4,ENCRYPTED" in body:
            info = ("pem-legacy-enc", f"Şifreli PEM ({label})", "encrypted", "parola",
                    "openssl rsa / ec", "padding")
        if info is None:
            continue
        id_, name, kind, needs, ext, ver = info
        implies = {"openssh": "bcrypt_pbkdf + aes256-ctr (korumalıysa); çözülen kısımda iki checkint eşleşir",
                   "pem-legacy-enc": "EVP_BytesToKey(MD5, salt = IV'nin ilk 8 baytı) + DEK-Info'daki şifre",
                   "pkcs8-enc": "PBES2: PBKDF2 + AES-CBC (parametreler DER içinde)"}.get(id_, "")
        if id_ == "openssh" and "AAAABG5vbmU" in body.replace("\n", "")[:80]:
            kind, needs, implies = "result", None, "Şifresiz OpenSSH özel anahtarı"
        sig = _sig(id_, name, "Armor", kind, implies, needs=needs, verifiable=ver, external=ext,
                   source="https://www.rfc-editor.org/rfc/rfc7468")
        sig["span"], sig["text"] = (a0, a1), t[a0:a1]
        out.append(sig)
    simple_res = [
        (r"\$ANSIBLE_VAULT;1\.[12];AES256[^\n]*\n[0-9a-f\s]{32,}", "ansible-vault", "Ansible Vault",
         "encrypted", "PBKDF2-HMAC-SHA256 10000 · AES-256-CTR + HMAC-SHA256", "vault parolası",
         "ansible-vault decrypt", "mac"),
        (r"\bv[1-4]\.local\.[A-Za-z0-9_-]{20,}(?:\.[A-Za-z0-9_-]+)?", "paseto-local", "PASETO (local)",
         "encrypted", "v1/v3: AES-256-CTR + HMAC-SHA384 · v2/v4: XChaCha20 (+Poly1305/BLAKE2b)",
         "32 baytlık anahtar", "paseto kütüphanesi", "mac"),
        (r"\$2[abxy]\$\d\d\$[./A-Za-z0-9]{53}", "bcrypt", "bcrypt özeti", "hash",
         "Tek yönlü parola özeti — çözülmez, yalnız kırılır (hashcat 3200)", None, "hashcat / john", "none"),
        (r"\$argon2(?:id|i|d)\$v=\d+\$m=\d+,t=\d+,p=\d+\$[A-Za-z0-9+/]+\$[A-Za-z0-9+/]+", "argon2",
         "Argon2 özeti", "hash", "Tek yönlü parola özeti (PHC biçimi)", None, "hashcat / john", "none"),
        (r"\$(?:6|5)\$(?:rounds=\d+\$)?[./A-Za-z0-9]{1,16}\$[./A-Za-z0-9]{43,86}", "sha-crypt",
         "SHA-crypt özeti ($5$/$6$)", "hash", "Tek yönlü parola özeti (hashcat 7400/1800)", None,
         "hashcat / john", "none"),
        (r"\$(?:1|apr1)\$[./A-Za-z0-9]{1,8}\$[./A-Za-z0-9]{22}", "md5-crypt", "md5crypt özeti",
         "hash", "Tek yönlü parola özeti (hashcat 500/1600)", None, "hashcat / john", "none"),
        (r"\$y\$[./A-Za-z0-9]+\$[./A-Za-z0-9]+\$[./A-Za-z0-9]+", "yescrypt", "yescrypt özeti", "hash",
         "Tek yönlü parola özeti", None, "john", "none"),
        (r"pbkdf2_sha256\$\d+\$[^$\s]+\$[A-Za-z0-9+/=]+", "django-pbkdf2", "Django PBKDF2 özeti", "hash",
         "Tek yönlü parola özeti (hashcat 10000)", None, "hashcat", "none"),
        (r"<~[!-uz\s]+~>", "ascii85", "Ascii85 (Adobe)", "encoding", "Ascii85 kodlaması", None, "", "none"),
        (r"data:[\w/+.-]+;base64,[A-Za-z0-9+/=]+", "data-uri", "data: URI (Base64)", "encoding",
         "MIME tipi + Base64 gövde", None, "", "none"),
    ]
    for head_re, end_re, id_, name, implies, ext, ver in (
            (r"(?m)^begin [0-7]{3} \S[^\n]*\n", r"(?m)^end[ \t]*$", "uuencode", "uuencode",
             "uuencode kodlaması", "uudecode", "none"),
            (r"(?m)^=ybegin [^\n]*\n", r"(?m)^=yend[^\n]*$", "yenc", "yEnc", "yEnc kodlaması (CRC32)",
             "yEnc çözücü", "checksum")):
        import bisect
        ends = [m.end() for m in re.finditer(end_re, t)]
        for m in re.finditer(head_re, t):
            i = bisect.bisect_left(ends, m.end())
            if i >= len(ends):
                continue
            sig = _sig(id_, name, "Metin", "encoding", implies, verifiable=ver, external=ext,
                       confidence="K")
            sig["span"], sig["text"] = (m.start(), ends[i]), t[m.start():ends[i]]
            out.append(sig)
    for pat, id_, name, kind, implies, needs, ext, ver in simple_res:
        for m in re.finditer(pat, t, re.M):
            tool = None
            if id_ == "ascii85":
                tool = ("ASCII85 / Base85", {"direction": "Decode", "variant": "ASCII85"})
            sig = _sig(id_, name, "Metin", kind, implies, needs=needs, verifiable=ver, tool=tool,
                       external=ext, confidence="K")
            sig["span"], sig["text"] = m.span(), m.group(0)
            out.append(sig)
    return out


# JWT / JWE (noktayla ayrılmış base64url; ilk parça JSON başlığı)
_JOSE_RE = re.compile(r"eyJ[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]*){1,4}")


def _jose(t):
    out = []
    for m in _JOSE_RE.finditer(t):
        tok = m.group(0)
        parts = tok.split(".")
        if len(parts) not in (3, 5) and tok.endswith("."):
            tok = tok.rstrip(".")          # cümle sonundaki nokta belirtece ait değil
            parts = tok.split(".")
        head = _b64bytes(parts[0], urlsafe=True)
        try:
            h = json.loads(head.decode("utf-8")) if head else None
        except (ValueError, UnicodeDecodeError):
            h = None
        if not isinstance(h, dict) or "alg" not in h:
            continue
        if len(parts) == 5:
            sig = _sig("jwe", "JWE (şifreli JSON Web belirteci)", "JOSE", "encrypted",
                       f"alg={h.get('alg')} · enc={h.get('enc')}", needs="anahtar / parola (PBES2)",
                       verifiable="mac", external="jose kütüphanesi",
                       source="https://www.rfc-editor.org/rfc/rfc7516")
        elif len(parts) == 3:
            sig = _sig("jwt", "JWT / JWS (imzalı, şifresiz)", "JOSE", "encoding",
                       f"alg={h.get('alg')} — yük base64url ile okunur", verifiable="mac",
                       external="jwt.io", source="https://www.rfc-editor.org/rfc/rfc7519")
        else:
            continue
        sig["span"], sig["text"] = (m.start(), m.start() + len(tok)), tok
        out.append(sig)
    return out


# Base58Check: BIP38, WIF, genişletilmiş anahtarlar
_B58_RE = re.compile(r"(?<![1-9A-HJ-NP-Za-km-z])[1-9A-HJ-NP-Za-km-z]{50,112}(?![1-9A-HJ-NP-Za-km-z])")
_BIP38_FLAGS = {"6PR": "EC-çarpmasız, sıkıştırılmamış", "6PY": "EC-çarpmasız, sıkıştırılmış",
                "6Pf": "EC-çarpmalı, sıkıştırılmamış", "6Pn": "EC-çarpmalı, sıkıştırılmış",
                "6Pg": "EC-çarpmalı + lot/sıra", "6Po": "EC-çarpmalı + lot/sıra"}


def _base58(t):
    out = []
    for m in _B58_RE.finditer(t):
        s = m.group(0)
        body = _b58check(s)
        if body is None:
            continue
        sig = None
        if len(s) == 58 and s.startswith("6P") and len(body) == 39:
            sig = _sig("bip38", "BIP38 şifreli özel anahtar", "Kripto para", "encrypted",
                       f"{_BIP38_FLAGS.get(s[:3], 'BIP38')} · scrypt(16384, 8, 1) + AES-256 · "
                       "addresshash ile doğrulanır", needs="parola", verifiable="mac",
                       external="BIP38 çözücü (ör. bitaddress.org, pycoin)",
                       source="https://github.com/bitcoin/bips/blob/master/bip-0038.mediawiki")
        elif body[:1] == b"\x80" and len(body) in (33, 34):
            sig = _sig("wif", "WIF özel anahtar", "Kripto para", "result",
                       "Şifresiz özel anahtar — adres türetip hedefle karşılaştırın", verifiable="checksum",
                       source="https://en.bitcoin.it/wiki/Wallet_import_format")
        elif len(body) == 78 and s[1:4] == "prv":
            sig = _sig("xprv", "BIP32 genişletilmiş özel anahtar", "Kripto para", "result",
                       "HD kök/alt özel anahtar — adres türetip doğrulayın", verifiable="checksum",
                       source="https://github.com/bitcoin/bips/blob/master/bip-0032.mediawiki")
        if sig is not None:
            sig["span"], sig["text"] = m.span(), s
            out.append(sig)
    return out


# Base64 / hex blokları: metin içinde bilinen ön ekle başlayan koşular
_B64_PREFIXES = ("U2FsdGVkX1", "H4sI", "N3q8rycc", "UEsDB", "QklFM", "jA0E", "hQEMA", "hQIMA",
                 "hF4D", "gAAAAA", "/Td6WFoA", "KLUv/", "BCJNG", "Qlpo", "UmFyIRoHA",
                 "AEdJVENSWVBUA", "YWdlLWVuY3J5cHRpb24ub3JnL3Yx", "iVBORw0KGg", "/9j/", "JVBERi",
                 "eJ", "eN", "eA", "eF")
_B64_START_RE = re.compile("(?<![A-Za-z0-9+/_-])(?:" + "|".join(re.escape(x) for x in sorted(
    {"U2FsdGVkX1", "H4sI", "N3q8rycc", "UEsDB", "QklFM", "jA0E", "hQEMA", "hQIMA", "hF4D",
     "gAAAAA", "/Td6WFoA", "KLUv/", "BCJNG", "Qlpo", "UmFyIRoHA", "AEdJVENSWVBUA",
     "YWdlLWVuY3J5cHRpb24ub3JnL3Yx", "iVBORw0KGg", "/9j/", "JVBERi", "eJ", "eN", "eA", "eF"},
    key=len, reverse=True)) + ")")
_B64_LINE_RE = re.compile(r"[ \t]*[A-Za-z0-9+/_-]+={0,2}[ \t]*")


def _b64_block_lines(t, start):
    """Önekten başlayan Base64 bloğunun satırları: ilk satırın Base64 kısmı + ardından gelen,
    BAŞTAN SONA Base64 olan satırlar (boş satırda ya da '=' dolgusundan sonra durur)."""
    m = re.compile(r"[A-Za-z0-9+/_-]+={0,2}").match(t, start)
    lines = [(m.start(), m.end())]
    pos = m.end()
    if t[m.end() - 1:m.end()] == "=":
        return lines
    while True:
        nl = re.compile(r"[ \t]*\r?\n").match(t, pos)
        if not nl:
            break
        lm = _B64_LINE_RE.fullmatch(t, nl.end(), t.find("\n", nl.end()) if "\n" in t[nl.end():]
                                    else len(t))
        if lm is None:
            # satır sonunda \r olabilir
            e = t.find("\n", nl.end())
            e = len(t) if e < 0 else e
            seg = t[nl.end():e].rstrip("\r")
            if not seg.strip() or not _B64_LINE_RE.fullmatch(seg):
                break
            lines.append((nl.end(), nl.end() + len(seg)))
            pos = nl.end() + len(seg)
        else:
            if not lm.group(0).strip():
                break
            lines.append((lm.start(), lm.end()))
            pos = lm.end()
        if t[pos - 1:pos] == "=" or t[:pos].rstrip()[-1:] == "=":
            break
    return lines
_HEX_RUN_RE = re.compile(r"(?:[0-9a-fA-F]{2}){12,}")
#: Hex metinde tek/iki baytlık imzalar (PGP paket başlığı, Fernet 0x80) tesadüfe açık: kabul edilmez
_WEAK_HEX_IDS = {"pgp-pkesk", "pgp-skesk", "fernet"}


def _blob_signatures(t):
    out = []
    for m in _B64_START_RE.finditer(t):
        lines = _b64_block_lines(t, m.start())
        # Son satır(lar) bloğa ait olmayabilir (ör. altındaki tek sözcüklük "Goodluck" satırı):
        # imza ancak doğru uzunlukta tutar → sondan en çok 3 satır kırparak dene
        for cut in range(0, min(4, len(lines))):
            seg = lines[:len(lines) - cut]
            a, b = seg[0][0], seg[-1][1]
            run = t[a:b]
            raw = _b64bytes(run) or _b64bytes(run, urlsafe=True)
            sig = _byte_signature(raw, "Base64") if raw else None
            if sig is not None:
                sig["span"], sig["text"] = (a, b), run
                out.append(sig)
                break
    for m in _HEX_RUN_RE.finditer(t):
        raw = _hexbytes(m.group(0))
        if raw is None:
            continue
        sig = _byte_signature(raw, "Hex")
        if sig is None or sig["kind"] == "weak" or sig["id"] in _WEAK_HEX_IDS:
            continue
        sig["span"], sig["text"] = m.span(), m.group(0)
        out.append(sig)
    return out


# Yalnız ASCII boşluk/satır sonu ayırır (Unicode \s, U+00A0/U+0085 gibi bayt çiftlerinin geçerli
# UTF-8'ini de ayıraç sayıp bloğu bölerdi)
_SYMBOL_RUN_RE = re.compile(r"[^A-Za-z0-9 \t\r\n]{40,}")


def _symbol_blocks(t):
    """İşaret / ham bayt bloğu (v1.36): harf, rakam ve boşluk İÇERMEYEN en az 40 karakterlik,
    en az 6 farklı simgeli, %20'si ASCII dışı (ham bayt ya da Latin-1 işareti) olan bölüm. Çoğu
    zaman harflerin başka bir kod sayfasına (EBCDIC…) yazılmış ya da simgeyle yerine konmuş halidir."""
    out = []
    for m in _SYMBOL_RUN_RE.finditer(t):
        run = m.group(0)
        if len(set(run)) < 6 or sum(1 for c in run if ord(c) > 127) < 0.2 * len(run):
            continue
        # Latin-1 / ham bayt dışında karakter (Kiril, CJK, emoji, kutu çizimi…) varsa gerçek
        # yazı ya da süsleme: işaret bloğu sayılmaz
        if sum(1 for c in run if ord(c) > 0xFF and not 0xF780 <= ord(c) <= 0xF7FF) > 0.05 * len(run):
            continue
        # Kod sayfası denemesi (7 dönüşüm) burada YAPILMAZ: find_embedded Magic/Brute'ta her ara
        # çıktıda çağrılır. Hangi EBCDIC sayfasının harf verdiğini Magic'in blok aşaması
        # (analysis._symbol_stage) bulur; araç önerisi en yaygın eşleme olan 1141'i açar.
        tool = ("Kod sayfası dönüştür (EBCDIC…)",
                {"src": "Windows-1252 (Batı)", "dst": "EBCDIC 1141 (Almanca, €)"})
        implies = (f"{len(set(run))} farklı simge: harfler başka bir kod sayfasına (EBCDIC…) "
                   "yazılmış ya da simgeyle yerine konmuş olabilir")
        sig = _sig("symblock", "İşaret / ham bayt bloğu", "Metin", "encoding", implies, tool=tool,
                   confidence="U")
        sig["span"], sig["text"] = m.span(), run
        out.append(sig)
    return out


# --------------------------------------------------------------------------- dış API
def find_embedded(text):
    """Metindeki bilinen biçimde bloklar (konum sırasıyla; çakışmada türü daha önemli olan
    — şifreli > sıkıştırılmış > kodlanmış > sonuç > özet > zayıf —, eşitse önce başlayan kalır)."""
    if not text:
        return []
    found = (_text_signatures(text) + _jose(text) + _base58(text) + _blob_signatures(text)
             + _symbol_blocks(text))
    prio = {"encrypted": 5, "compression": 4, "encoding": 3, "result": 2, "hash": 1, "weak": 0}
    found.sort(key=lambda s: (s["span"][0], -(s["span"][1] - s["span"][0])))
    out = []
    for sig in found:
        if out and sig["span"][0] < out[-1]["span"][1]:
            # çakışma: türü daha önemli olan (şifreli > sıkıştırılmış > kodlanmış …) kalır,
            # eşitse önce başlayan / daha uzun olan
            if prio.get(sig["kind"], 0) > prio.get(out[-1]["kind"], 0):
                out[-1] = sig
            continue
        out.append(sig)
    return out


def detect(text):
    """Metnin KENDİSİ (baştaki/sondaki boşluk dışında tamamı) bilinen bir biçimse imzaları."""
    t = (text or "").strip()
    if not t:
        return []
    whole = [s for s in find_embedded(t)
             if s["span"][0] <= 2 and s["span"][1] >= len(t) - 2]
    if whole:
        return whole
    # çıplak hex özet / anahtar (uzunluğa göre — algoritmayı tek başına belirlemez)
    if re.fullmatch(r"[0-9a-fA-F]+", t) and len(t) in (32, 40, 64, 96, 128):
        what = {32: "MD5 / NTLM özeti", 40: "SHA-1 / RIPEMD-160 özeti",
                64: "SHA-256 özeti YA DA 32 baytlık anahtar / özel anahtar",
                96: "SHA-384 özeti", 128: "SHA-512 / BLAKE2b özeti"}[len(t)]
        sig = _sig(f"hex{len(t)}", f"{len(t)} haneli hex", "Özet / anahtar",
                   "result" if len(t) == 64 else "hash", what, confidence="U")
        sig["span"], sig["text"] = (0, len(t)), t
        return [sig]
    return []


def describe(sig):
    """Profil / ipucu için tek satır: 'Biçim: OpenSSL enc … · parola gerekli · doğrulama: dolgu'."""
    ver = {"mac": "MAC ile kesin", "padding": "dolgu (≈1/256 yanlış pozitif)",
           "checksum": "sağlama", "none": "yok"}.get(sig.get("verifiable"), "")
    parts = [sig["name"]]
    if sig.get("implies"):
        parts.append(sig["implies"])
    if sig.get("needs"):
        parts.append(f"gerekli: {sig['needs']}")
    if ver and sig["kind"] in ("encrypted", "compression", "encoding"):
        parts.append(f"doğrulama: {ver}")
    if not sig.get("tool") and sig.get("external"):
        parts.append(f"bu uygulamada çözücü yok — {sig['external']}")
    return " · ".join(parts)


#: "Sonraki aşama" sayılan türler
NEXT_STAGE_KINDS = ("encrypted", "compression", "encoding", "result")


# --------------------------------------------------------------------------- araç: Blok çıkar
from ..operation import Operation, Param  # noqa: E402


def next_stage_blocks(text):
    """Metnin İÇİNDEKİ (tamamını kaplamayan) sonraki aşama blokları: şifreli, sıkıştırılmış,
    kodlanmış ya da sonuç türünde imzalar, konum sırasıyla."""
    t = text or ""
    out = []
    for sig in find_embedded(t):
        if sig["kind"] not in NEXT_STAGE_KINDS:
            continue
        a, b = sig["span"]
        if t[:a].strip() == "" and t[b:].strip() == "":
            continue                # metnin tamamı: çıkarılacak bir şey yok
        out.append(sig)
    return out


class ExtractBlockOp(Operation):
    name = "Blok çıkar (bilinen biçim)"
    category = "Dönüşüm"
    description = ("Metnin içinde gömülü, imzası bilinen bir bloğu (ör. çözülen bir iletinin sonundaki "
                   "'U2FsdGVkX1…' OpenSSL bloğu, PGP/age armor, gzip Base64'ü, BIP38 '6P…' anahtarı) "
                   "olduğu gibi çıkarır. Sıra: metindeki bloklar baştan sona 1, 2, …")

    def params(self):
        return [Param("index", "Blok sırası", "int", default=1, minimum=1, maximum=1000,
                      help="Metindeki kaçıncı bilinen biçim bloğu (baştan 1).")]

    def run(self, data, p):
        blocks = next_stage_blocks(data)
        i = int(p.get("index", 1))
        if not blocks:
            raise ValueError("Metinde bilinen biçimde gömülü blok bulunamadı")
        if not 1 <= i <= len(blocks):
            raise ValueError(f"Metinde {len(blocks)} blok var (istenen sıra: {i})")
        return blocks[i - 1]["text"].strip()


OPERATIONS = [ExtractBlockOp()]
