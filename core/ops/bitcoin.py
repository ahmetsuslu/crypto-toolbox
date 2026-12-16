"""Bitcoin cüzdan araçları (v1.40): WIF, adres türetme, BIP39 tohum/mnemonic, BIP32 HD.

Tasarım: yeni bağımlılık YOK. secp256k1 nokta çarpımı saf Python'dur; `coincurve` (hızlı C
eklentisi) kuruluysa genel anahtar türetmede kullanılır, yoksa saf Python'a düşülür (exe'de de
çalışır). ripemd160 `hashlib`'ten; bech32 kodlaması burada; sha256/hmac/pbkdf2 standart kütüphane.

GSMG verisi bu modülde YOKTUR; testler yalnız genel (BIP/Bitcoin) test vektörleri kullanır.
"""
from __future__ import annotations

import hashlib
import hmac
import unicodedata

from ..operation import Operation, Param
from ..rawbytes import encode_lossless

# --------------------------------------------------------------------------- secp256k1
_P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_GX = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
_GY = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8

try:
    from coincurve import PrivateKey as _CCPriv       # hızlı C eklentisi (varsa)
    from coincurve import PublicKey as _CCPub
    HAVE_FAST = True
except Exception:          # pragma: no cover - ortama bağlı
    _CCPriv = _CCPub = None
    HAVE_FAST = False


def _inv(a, m=_P):
    return pow(a, -1, m)


def _pt_add(p, q):
    """İki eğri noktasının toplamı (None = sonsuzdaki nokta / O)."""
    if p is None:
        return q
    if q is None:
        return p
    if p[0] == q[0] and (p[1] + q[1]) % _P == 0:
        return None
    if p == q:
        m = (3 * p[0] * p[0]) * _inv(2 * p[1]) % _P
    else:
        m = (q[1] - p[1]) * _inv(q[0] - p[0]) % _P
    x = (m * m - p[0] - q[0]) % _P
    return (x, (m * (p[0] - x) - p[1]) % _P)


def _pt_mul(k, point=None):
    """k·G (ya da k·point). Çift-ve-topla; k, [1, N-1] aralığında olmalı."""
    r = None
    a = (_GX, _GY) if point is None else point
    while k:
        if k & 1:
            r = _pt_add(r, a)
        a = _pt_add(a, a)
        k >>= 1
    return r


def pubkey_from_priv(priv: bytes, compressed=True) -> bytes:
    """32 baytlık özel anahtardan SEC genel anahtar (33 bayt sıkıştırılmış / 65 bayt değil)."""
    d = int.from_bytes(priv, "big")
    if not 1 <= d < _N:
        raise ValueError("Özel anahtar 1 ile eğri mertebesi (n) arasında olmalı.")
    if HAVE_FAST:
        pk = _CCPriv(priv)
        return pk.public_key.format(compressed)
    x, y = _pt_mul(d)
    if compressed:
        return bytes([2 + (y & 1)]) + x.to_bytes(32, "big")
    return b"\x04" + x.to_bytes(32, "big") + y.to_bytes(32, "big")


def _pub_point(pub: bytes):
    """SEC genel anahtar baytını (x, y) noktasına çözer (sıkıştırılmışı açar)."""
    if len(pub) == 65 and pub[0] == 4:
        x, y = int.from_bytes(pub[1:33], "big"), int.from_bytes(pub[33:], "big")
        if x >= _P or y >= _P or (y * y - (pow(x, 3, _P) + 7)) % _P != 0:
            raise ValueError("Genel anahtar secp256k1 eğrisi üzerinde değil (geçersiz).")
        return x, y
    if len(pub) == 33 and pub[0] in (2, 3):
        x = int.from_bytes(pub[1:], "big")
        if x >= _P:
            raise ValueError("Genel anahtar x değeri alan dışı (geçersiz).")
        y2 = (pow(x, 3, _P) + 7) % _P
        y = pow(y2, (_P + 1) // 4, _P)
        if (y * y - y2) % _P != 0:
            raise ValueError("Genel anahtar secp256k1 eğrisi üzerinde değil (x karekökü yok).")
        if (y & 1) != (pub[0] & 1):
            y = _P - y
        return x, y
    raise ValueError("Genel anahtar 33 (sıkıştırılmış) ya da 65 (sıkıştırılmamış) bayt olmalı.")


def pub_compress(pub: bytes, compressed=True) -> bytes:
    x, y = _pub_point(pub)
    if compressed:
        return bytes([2 + (y & 1)]) + x.to_bytes(32, "big")
    return b"\x04" + x.to_bytes(32, "big") + y.to_bytes(32, "big")


# --------------------------------------------------------------------------- hash / base58
def sha256(b: bytes) -> bytes:
    return hashlib.sha256(b).digest()


def hash256(b: bytes) -> bytes:
    return sha256(sha256(b))


def hash160(b: bytes) -> bytes:
    return hashlib.new("ripemd160", sha256(b)).digest()


_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_B58I = {c: i for i, c in enumerate(_B58)}


def b58encode(raw: bytes) -> str:
    n = int.from_bytes(raw, "big")
    s = ""
    while n:
        n, r = divmod(n, 58)
        s = _B58[r] + s
    return "1" * (len(raw) - len(raw.lstrip(b"\0"))) + s


def b58decode(s: str) -> bytes:
    if not s or any(c not in _B58I for c in s):
        raise ValueError("Base58 olmayan karakter.")
    n = 0
    for c in s:
        n = n * 58 + _B58I[c]
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    return b"\0" * (len(s) - len(s.lstrip("1"))) + raw


def b58check_encode(payload: bytes) -> str:
    return b58encode(payload + hash256(payload)[:4])


def b58check_decode(s: str) -> bytes:
    raw = b58decode(s)
    if len(raw) < 5 or hash256(raw[:-4])[:4] != raw[-4:]:
        raise ValueError("Base58Check sağlaması tutmuyor.")
    return raw[:-4]


# --------------------------------------------------------------------------- bech32 (BIP173/350)
_BECH = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def _bech32_polymod(values):
    gen = (0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3)
    chk = 1
    for v in values:
        b = chk >> 25
        chk = (chk & 0x1ffffff) << 5 ^ v
        for i in range(5):
            chk ^= gen[i] if ((b >> i) & 1) else 0
    return chk


def _bech32_hrp_expand(hrp):
    return [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]


def _bech32_encode(hrp, data, spec_const):
    combined = data + [0, 0, 0, 0, 0, 0]
    pm = _bech32_polymod(_bech32_hrp_expand(hrp) + combined) ^ spec_const
    chk = [(pm >> 5 * (5 - i)) & 31 for i in range(6)]
    return hrp + "1" + "".join(_BECH[d] for d in data + chk)


def _convertbits(data, frm, to, pad=True):
    acc = 0
    bits = 0
    ret = []
    maxv = (1 << to) - 1
    for v in data:
        acc = (acc << frm) | v
        bits += frm
        while bits >= to:
            bits -= to
            ret.append((acc >> bits) & maxv)
    if pad and bits:
        ret.append((acc << (to - bits)) & maxv)
    return ret


def segwit_encode(hrp, witver, witprog) -> str:
    """SegWit adresi (v0 = bech32, v1+ = bech32m)."""
    const = 1 if witver == 0 else 0x2bc830a3
    return _bech32_encode(hrp, [witver] + _convertbits(list(witprog), 8, 5), const)


# --------------------------------------------------------------------------- WIF
#: ağ → (adres sürüm baytı, WIF baytı, p2sh baytı, bech32 HRP)
NETWORKS = {
    "mainnet": (0x00, 0x80, 0x05, "bc"),
    "testnet": (0x6F, 0xEF, 0xC4, "tb"),
}


def wif_encode(priv: bytes, compressed=True, network="mainnet") -> str:
    if len(priv) != 32:
        raise ValueError("Özel anahtar 32 bayt (64 hane hex) olmalı.")
    wif_byte = NETWORKS[network][1]
    payload = bytes([wif_byte]) + priv + (b"\x01" if compressed else b"")
    return b58check_encode(payload)


def wif_decode(wif: str):
    """WIF → (özel anahtar 32 bayt, sıkıştırılmış mı, ağ adı)."""
    raw = b58check_decode(wif.strip())
    for name, (_a, wb, _s, _h) in NETWORKS.items():
        if raw[0] == wb:
            network = name
            break
    else:
        raise ValueError("WIF sürüm baytı tanınmadı (mainnet 0x80 / testnet 0xEF değil).")
    body = raw[1:]
    if len(body) == 33 and body[-1] == 1:
        return body[:32], True, network
    if len(body) == 32:
        return body, False, network
    raise ValueError("WIF gövdesi 32 ya da 33 (sıkıştırılmış) bayt olmalı.")


# --------------------------------------------------------------------------- adresler
def p2pkh_address(pub: bytes, network="mainnet") -> str:
    return b58check_encode(bytes([NETWORKS[network][0]]) + hash160(pub))


def p2sh_p2wpkh_address(pub: bytes, network="mainnet") -> str:
    """Sıkıştırılmış anahtar zorunlu (SegWit): P2SH içinde P2WPKH (3… adres)."""
    redeem = b"\x00\x14" + hash160(pub_compress(pub, True))
    return b58check_encode(bytes([NETWORKS[network][2]]) + hash160(redeem))


def p2wpkh_address(pub: bytes, network="mainnet") -> str:
    """Yerel SegWit v0 (bc1… adres); sıkıştırılmış anahtar zorunlu."""
    return segwit_encode(NETWORKS[network][3], 0, hash160(pub_compress(pub, True)))


def all_addresses(pub: bytes, network="mainnet") -> dict:
    return {"p2pkh": p2pkh_address(pub, network),
            "p2sh": p2sh_p2wpkh_address(pub, network),
            "bech32": p2wpkh_address(pub, network)}


# --------------------------------------------------------------------------- BIP39
def mnemonic_to_seed(mnemonic: str, passphrase="") -> bytes:
    # BIP-0039: mnemonic ve parola PBKDF2 öncesi UTF-8 NFKD ile normalleştirilir — aksi hâlde
    # ASCII dışı parolada (ör. Türkçe 'ş','ı') standart cüzdanlarla farklı tohum çıkar
    mn = unicodedata.normalize("NFKD", mnemonic.strip())
    salt = unicodedata.normalize("NFKD", "mnemonic" + passphrase)
    return hashlib.pbkdf2_hmac("sha512", mn.encode("utf-8"), salt.encode("utf-8"), 2048, 64)


def entropy_to_mnemonic(entropy: bytes) -> str:
    from ._bip39_words import WORDS
    if len(entropy) not in (16, 20, 24, 28, 32):
        raise ValueError("Entropi 16/20/24/28/32 bayt (128–256 bit) olmalı.")
    chk_bits = len(entropy) * 8 // 32
    bits = "".join(f"{b:08b}" for b in entropy)
    bits += "".join(f"{b:08b}" for b in sha256(entropy))[:chk_bits]
    return " ".join(WORDS[int(bits[i:i + 11], 2)] for i in range(0, len(bits), 11))


def mnemonic_to_entropy(mnemonic: str) -> bytes:
    from ._bip39_words import WORDS, INDEX
    words = mnemonic.split()
    if len(words) not in (12, 15, 18, 21, 24):
        raise ValueError("Kelime sayısı 12/15/18/21/24 olmalı.")
    bad = [w for w in words if w not in INDEX]
    if bad:
        raise ValueError(f"Kelime listesinde olmayan: {', '.join(bad[:5])}")
    bits = "".join(f"{INDEX[w]:011b}" for w in words)
    ent_bits = len(bits) * 32 // 33
    ent = int(bits[:ent_bits], 2).to_bytes(ent_bits // 8, "big")
    chk = bits[ent_bits:]
    want = "".join(f"{b:08b}" for b in sha256(ent))[:len(chk)]
    if chk != want:
        raise ValueError("BIP39 sağlama biti tutmuyor (kelimeler ya da sıra yanlış).")
    return ent


# --------------------------------------------------------------------------- BIP32
_XKEY_VER = {"xprv": 0x0488ADE4, "xpub": 0x0488B21E,
             "tprv": 0x04358394, "tpub": 0x043587CF}
_HARD = 0x80000000


class _XKey:
    __slots__ = ("priv", "pub", "chain", "depth", "fpr", "child", "testnet")

    def __init__(self, priv, pub, chain, depth=0, fpr=b"\0\0\0\0", child=0, testnet=False):
        self.priv = priv        # 32 bayt ya da None (yalnız genel)
        self.pub = pub          # 33 bayt sıkıştırılmış
        self.chain = chain
        self.depth = depth
        self.fpr = fpr
        self.child = child
        self.testnet = testnet

    @property
    def fingerprint(self):
        return hash160(self.pub)[:4]


def bip32_from_seed(seed: bytes, testnet=False) -> _XKey:
    I = hmac.new(b"Bitcoin seed", seed, hashlib.sha512).digest()
    priv = I[:32]
    if not 1 <= int.from_bytes(priv, "big") < _N:
        raise ValueError("Geçersiz tohum (türetilen anahtar aralık dışı).")
    return _XKey(priv, pubkey_from_priv(priv, True), I[32:], testnet=testnet)


def bip32_parse(xkey: str) -> _XKey:
    raw = b58check_decode(xkey.strip())
    if len(raw) != 78:
        raise ValueError("Genişletilmiş anahtar 78 bayt olmalı.")
    ver = int.from_bytes(raw[:4], "big")
    name = {v: k for k, v in _XKEY_VER.items()}.get(ver)
    if name is None:
        raise ValueError("Tanınmayan xprv/xpub sürümü.")
    testnet = name[0] == "t"
    depth, fpr, child = raw[4], raw[5:9], int.from_bytes(raw[9:13], "big")
    chain, key = raw[13:45], raw[45:78]
    if name[1:] == "prv":
        return _XKey(key[1:], pubkey_from_priv(key[1:], True), chain, depth, fpr, child, testnet)
    return _XKey(None, key, chain, depth, fpr, child, testnet)


def bip32_serialize(k: _XKey, private=False) -> str:
    if private and k.priv is None:
        raise ValueError("Bu anahtarda özel kısım yok (xpub'dan xprv üretilemez).")
    pre = "t" if k.testnet else "x"
    ver = _XKEY_VER[pre + ("prv" if private else "pub")]
    keydata = (b"\x00" + k.priv) if private else k.pub
    raw = (ver.to_bytes(4, "big") + bytes([k.depth]) + k.fpr
           + k.child.to_bytes(4, "big") + k.chain + keydata)
    return b58check_encode(raw)


def bip32_ckd(k: _XKey, index: int) -> _XKey:
    hardened = index >= _HARD
    if hardened:
        if k.priv is None:
            raise ValueError(f"Sertleşmiş türetme (index {index - _HARD}') özel anahtar ister.")
        data = b"\x00" + k.priv + index.to_bytes(4, "big")
    else:
        data = k.pub + index.to_bytes(4, "big")
    I = hmac.new(k.chain, data, hashlib.sha512).digest()
    il = int.from_bytes(I[:32], "big")
    if il >= _N:
        raise ValueError("Türetme sonucu aralık dışı (son derece ender; index'i artırın).")
    if k.priv is not None:
        child_priv = (il + int.from_bytes(k.priv, "big")) % _N
        if child_priv == 0:
            raise ValueError("Türetme sonucu sıfır (ender; index'i artırın).")
        cp = child_priv.to_bytes(32, "big")
        return _XKey(cp, pubkey_from_priv(cp, True), I[32:], k.depth + 1,
                     k.fingerprint, index, k.testnet)
    point = _pt_add(_pub_point(k.pub), _pt_mul(il))
    if point is None:
        raise ValueError("Türetme sonucu sonsuzdaki nokta (ender; index'i artırın).")
    cpub = bytes([2 + (point[1] & 1)]) + point[0].to_bytes(32, "big")
    return _XKey(None, cpub, I[32:], k.depth + 1, k.fingerprint, index, k.testnet)


def parse_path(path: str):
    """m/44'/0'/0'/0/0 → [0x8000002C, 0x80000000, 0x80000000, 0, 0]."""
    parts = path.strip().replace(" ", "").split("/")
    if parts and parts[0] in ("m", "M", ""):
        parts = parts[1:]
    out = []
    for p in parts:
        if not p:
            continue
        hard = p[-1] in ("'", "h", "H")
        num = p[:-1] if hard else p
        if not num.isdigit():
            raise ValueError(f"Yol parçası geçersiz: {p!r}")
        out.append(int(num) + (_HARD if hard else 0))
    return out


def bip32_derive(k: _XKey, path: str) -> _XKey:
    for idx in parse_path(path):
        k = bip32_ckd(k, idx)
    return k


# =========================================================================== Araçlar
_HEX64 = set("0123456789abcdefABCDEF")


def _read_priv(text: str):
    """Metinden özel anahtar → (32 bayt, sıkıştırılmış mı, ağ). Hex girdide sıkıştırma bilgisi
    yoktur: varsayılan sıkıştırılmış, mainnet."""
    t = text.strip()
    if len(t) == 64 and all(c in _HEX64 for c in t):
        return bytes.fromhex(t), True, "mainnet"
    try:
        return wif_decode(t)
    except Exception:
        raise ValueError("Özel anahtar 64 hane hex ya da WIF olmalı.")


class WifOp(Operation):
    name = "WIF özel anahtar"
    category = "Kripto para (Bitcoin)"
    description = ("WIF (Wallet Import Format) ↔ 64 hane hex özel anahtar. Decode: WIF'i çözer "
                   "(sıkıştırılmış bayrağı ve ağ bilgisiyle). Encode: hex anahtarı WIF yapar. "
                   "Base58Check sağlaması doğrulanır/üretilir.")

    def params(self):
        return [Param("direction", "Yön", "choice", default="Decode (WIF→hex)",
                      choices=["Decode (WIF→hex)", "Encode (hex→WIF)"]),
                Param("compressed", "Sıkıştırılmış anahtar", "bool", default=True,
                      active_if=lambda v: str(v.get("direction", "")).startswith("Encode")),
                Param("network", "Ağ", "choice", default="mainnet",
                      choices=["mainnet", "testnet"],
                      active_if=lambda v: str(v.get("direction", "")).startswith("Encode"))]

    def run(self, data, p):
        if str(p.get("direction", "")).startswith("Encode"):
            priv = bytes.fromhex(data.strip()) if all(
                c in _HEX64 for c in data.strip()) and len(data.strip()) == 64 else None
            if priv is None:
                raise ValueError("Encode için girdi 64 hane hex özel anahtar olmalı.")
            return wif_encode(priv, bool(p.get("compressed", True)),
                              p.get("network", "mainnet"))
        priv, comp, net = wif_decode(data)
        return (f"{priv.hex()}\n"
                f"# sıkıştırılmış: {'evet' if comp else 'hayır'} · ağ: {net}")


class PrivToAddrOp(Operation):
    name = "Özel anahtar → adres"
    category = "Kripto para (Bitcoin)"
    description = ("64 hane hex ya da WIF özel anahtardan genel anahtar ve adresleri türetir: "
                   "P2PKH (1…), P2SH-P2WPKH (3…), yerel SegWit bech32 (bc1…). secp256k1 ile.")

    def params(self):
        return [Param("network", "Ağ", "choice", default="mainnet",
                      choices=["mainnet", "testnet"]),
                Param("output", "Çıktı", "choice", default="Tüm rapor",
                      choices=["Tüm rapor", "Yalnız P2PKH (1…)", "Yalnız bech32 (bc1…)"])]

    def run(self, data, p):
        priv, comp, wif_net = _read_priv(data)
        # WIF ağ bilgisi taşır; parametredeki ağ yalnız hex girdide belirleyicidir
        net = wif_net if data.strip() and not (len(data.strip()) == 64) else p.get("network", "mainnet")
        pub_c = pubkey_from_priv(priv, True)
        pub_u = pubkey_from_priv(priv, False)
        a_c = all_addresses(pub_c, net)
        # Sıkıştırılmamış anahtarın P2PKH'ı AYRI bir adrestir (farklı para): bunu da göster
        p2pkh_u = p2pkh_address(pub_u, net)
        primary = a_c["p2pkh"] if comp else p2pkh_u
        out = p.get("output", "Tüm rapor")
        if out.startswith("Yalnız P2PKH"):
            return primary
        if out.startswith("Yalnız bech32"):
            return a_c["bech32"]        # SegWit yalnız sıkıştırılmış anahtarla
        used = "sıkıştırılmış" if comp else "sıkıştırılmamış"
        return ("\n".join([
            f"Özel anahtar (hex): {priv.hex()}  ·  bu anahtar: {used}  ·  ağ: {net}",
            f"WIF (sıkıştırılmış):   {wif_encode(priv, True, net)}",
            f"WIF (sıkıştırılmamış): {wif_encode(priv, False, net)}",
            f"Genel anahtar (sıkıştırılmış):   {pub_c.hex()}",
            f"Genel anahtar (sıkıştırılmamış): {pub_u.hex()}",
            f"P2PKH sıkıştırılmış   (1…):   {a_c['p2pkh']}",
            f"P2PKH sıkıştırılmamış (1…):   {p2pkh_u}",
            f"P2SH-P2WPKH           (3…):   {a_c['p2sh']}",
            f"bech32 (yerel SegWit) (bc1…): {a_c['bech32']}",
        ]))


class PubToAddrOp(Operation):
    name = "Genel anahtar → adres"
    category = "Kripto para (Bitcoin)"
    description = ("SEC genel anahtardan (33 bayt sıkıştırılmış / 65 bayt sıkıştırılmamış, hex) "
                   "hash160 ve adresleri türetir: P2PKH (1…), P2SH-P2WPKH (3…), bech32 (bc1…).")

    def params(self):
        return [Param("network", "Ağ", "choice", default="mainnet",
                      choices=["mainnet", "testnet"])]

    def run(self, data, p):
        try:
            pub = bytes.fromhex("".join(data.split()))
        except ValueError:
            raise ValueError("Genel anahtar hex olmalı.")
        _pub_point(pub)         # geçerlilik
        net = p.get("network", "mainnet")
        a = all_addresses(pub, net)
        return ("\n".join([
            f"hash160: {hash160(pub).hex()}",
            f"P2PKH   (1…):   {a['p2pkh']}",
            f"P2SH    (3…):   {a['p2sh']}",
            f"bech32  (bc1…): {a['bech32']}",
        ]))


class Bip39Op(Operation):
    name = "BIP39 tohum / mnemonic"
    category = "Kripto para (Bitcoin)"
    description = ("BIP39 kelime öbeği (mnemonic) araçları: mnemonic → 512-bit tohum (seed; "
                   "parola destekli), mnemonic ↔ entropi (hex), sağlama doğrulaması. "
                   "Tohumdan HD anahtar için 'BIP32 HD türetme' aracını kullanın.")

    def params(self):
        return [Param("direction", "İşlem", "choice", default="Mnemonic → tohum",
                      choices=["Mnemonic → tohum", "Mnemonic → entropi", "Entropi → mnemonic",
                               "Mnemonic doğrula"]),
                Param("passphrase", "Parola (isteğe bağlı)", "text", default="",
                      active_if=lambda v: str(v.get("direction", "")).startswith("Mnemonic → tohum"))]

    def run(self, data, p):
        d = p.get("direction", "Mnemonic → tohum")
        if d == "Entropi → mnemonic":
            ent = bytes.fromhex("".join(data.split()))
            return entropy_to_mnemonic(ent)
        if d == "Mnemonic → entropi":
            return mnemonic_to_entropy(data).hex()
        if d == "Mnemonic doğrula":
            try:
                ent = mnemonic_to_entropy(data)
                words = len(data.split())
                return f"GEÇERLİ · {words} kelime · {len(ent) * 8} bit entropi · {ent.hex()}"
            except ValueError as e:
                return f"GEÇERSİZ — {e}"
        mnemonic_to_entropy(data)       # doğrula (geçersizse hata)
        return mnemonic_to_seed(data, p.get("passphrase", "")).hex()


class Bip32Op(Operation):
    name = "BIP32 HD türetme"
    category = "Kripto para (Bitcoin)"
    description = ("Hiyerarşik belirlenimci (HD) cüzdan: tohum (hex) ya da xprv/xpub'dan bir yol "
                   "boyunca (ör. m/44'/0'/0'/0/0) alt anahtar türetir. Çıktı: xprv, xpub ve "
                   "(özel varsa) adres. Sertleşmiş türetme: sayıdan sonra ' ya da h.")

    def params(self):
        return [Param("source", "Kaynak", "choice", default="Tohum (hex)",
                      choices=["Tohum (hex)", "xprv / xpub"]),
                Param("path", "Türetme yolu", "text", default="m/44'/0'/0'/0/0",
                      placeholder="m/44'/0'/0'/0/0"),
                Param("network", "Ağ", "choice", default="mainnet",
                      choices=["mainnet", "testnet"],
                      active_if=lambda v: str(v.get("source", "")).startswith("Tohum"))]

    def run(self, data, p):
        if str(p.get("source", "")).startswith("Tohum"):
            seed = bytes.fromhex("".join(data.split()))
            if len(seed) < 16:
                raise ValueError("Tohum en az 16 bayt (hex) olmalı.")
            k = bip32_from_seed(seed, p.get("network", "mainnet") == "testnet")
        else:
            k = bip32_parse(data)
        k = bip32_derive(k, p.get("path", "m"))
        lines = [f"Yol: {p.get('path', 'm')}", f"Derinlik: {k.depth}"]
        if k.priv is not None:
            lines.append(f"xprv: {bip32_serialize(k, True)}")
        lines.append(f"xpub: {bip32_serialize(k, False)}")
        net = "testnet" if k.testnet else "mainnet"
        if k.priv is not None:
            lines.append(f"Özel anahtar (hex): {k.priv.hex()}")
            lines.append(f"WIF: {wif_encode(k.priv, True, net)}")
        a = all_addresses(k.pub, net)
        lines.append(f"P2PKH (1…): {a['p2pkh']}")
        lines.append(f"bech32 (bc1…): {a['bech32']}")
        return "\n".join(lines)


OPERATIONS = [WifOp(), PrivToAddrOp(), PubToAddrOp(), Bip39Op(), Bip32Op()]
