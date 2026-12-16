"""Şifre çözme sonucunun doğrulanması (v1.39).

OpenSSL `enc`, AES-CBC/ECB ve benzerlerinde doğrulama etiketi (MAC) yoktur: yanlış anahtar hata
vermez, rastgele bayt üretir. Doğru çözümü kanıtlamak mümkün değildir ama sonucun TESADÜF olma
ihtimali ölçülebilir. Bu modül, yanlış anahtarın çıktısını tekdüze rastgele bayt kabul ederek
gözlenen özelliklerin tesadüfen çıkma ihtimalini (log10) yaklaşık hesaplar:

* dolgu: PKCS#7 son N bayt = N → 256^−N (N = 1 → 1/256: tek başına kanıt değildir)
* içerik: bütün baytlar bir kümede (yazdırılabilir ASCII ~98, Base64 65, hex 22, rakam 10…) →
  (küme/256)^uzunluk; en güçlü (en küçük) olanı alınır
* imza: bilinen biçim (dosya başlığı, iç içe 'Salted__', sağlamalı WIF/xprv…) → ≈ 2^−32
* MAC (AES-GCM): etiket doğrulandıysa ≈ 2^−128

Toplam: dolgu × en güçlü içerik/imza kanıtı (bağımsız varsayılır; yaklaşık değer). Sonuç
ayrıca kısa bir hükme çevrilir.
"""
from __future__ import annotations

import math
from collections import Counter

from .rawbytes import decode_lossless, encode_lossless

#: Çözme yapan araçlar (adı → doğrulama türü): "padding" (ECB/CBC dolgulu), "mac" (GCM),
#: "stream" (dolgusuz: yalnız içerik kanıtı)
DECRYPT_TOOLS = {
    "OpenSSL AES (enc -pass)": "padding",
    "AES": "padding", "DES": "padding", "3DES (Triple DES)": "padding", "Blowfish": "padding",
    "CAST5 (CAST-128)": "padding",
    "RC4 (ARC4)": "stream", "ChaCha20": "stream", "Salsa20": "stream",
}

_PRINTABLE = frozenset(range(32, 127)) | {9, 10, 13}
_B64 = frozenset(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=")
_HEX = frozenset(b"0123456789abcdefABCDEF")
_DIG = frozenset(b"0123456789")
#: (ad, bayt kümesi) — küçükten büyüğe: en dar uyan küme en güçlü kanıttır
_CLASSES = (("rakam", _DIG), ("hex", _HEX), ("Base64", _B64), ("yazdırılabilir", _PRINTABLE))
_SIG_LOG10 = -32 * math.log10(2)        # bilinen imza / sağlama ≈ 2^−32
_MAC_LOG10 = -128 * math.log10(2)


def pkcs7_len(raw: bytes, block: int):
    """Geçerli PKCS#7 dolgu uzunluğu (1..block) ya da None."""
    if not raw or len(raw) % block:
        return None
    n = raw[-1]
    if not 1 <= n <= block or raw[-n:] != bytes([n]) * n:
        return None
    return n


def entropy(b: bytes) -> float:
    """Bayt başına Shannon entropisi (bit)."""
    if not b:
        return 0.0
    n = len(b)
    return -sum(c / n * math.log2(c / n) for c in Counter(b).values())


def assess(text, pad_len=None, kind="padding", mac_ok=False, signatures=True) -> dict:
    """Bir çözme çıktısının doğrulama özeti. `text`: çözülen HAM baytlar (bytes) — ya da metin
    (str; kayıpsız baytlarına çevrilir). Çıktının gösterim biçimi (Hex/Base64/Oto) DEĞİL, düz
    metnin kendisi ölçülmelidir: rastgele baytın Hex gösterimi 'tümü hex' sayılmasın.

    pad_len: geçerli dolgu uzunluğu (bilinmiyorsa None; 0 = dolgu GEÇERSİZ). kind: "padding" |
    "stream" | "mac". Döner: {"pad", "printable", "entropy", "charset", "signature",
    "log10", "verdict", "level"} — level: "strong" | "good" | "weak" | "chance"."""
    b = text if isinstance(text, (bytes, bytearray)) else encode_lossless(text or "")
    b = bytes(b)
    text = decode_lossless(b)
    n = len(b)
    out = {"pad": pad_len, "printable": 0.0, "entropy": 0.0, "charset": None,
           "signature": None, "address": None, "log10": 0.0, "verdict": "", "level": "chance",
           "kind": kind}
    if mac_ok:
        out["log10"] = _MAC_LOG10
    if not n:
        out["verdict"] = "Çıktı boş"
        return _verdict(out)
    out["printable"] = sum(1 for c in b if c in _PRINTABLE) / n
    out["entropy"] = entropy(b)
    content = 0.0
    bset = set(b)
    for name, cls in _CLASSES:
        if bset <= cls:
            out["charset"] = name
            content = n * math.log10(len(cls) / 256)
            break
    else:
        # çoğunlukla yazdırılabilir (birkaç ham bayt): rastgele baytta bu kadar yazdırılabilir
        # bayt çıkma ihtimalinin üst sınırı (Chernoff: e^(−n·KL(q‖p)))
        q, pp = out["printable"], len(_PRINTABLE) / 256
        if q > pp and n >= 16:
            kl = q * math.log(q / pp) + ((1 - q) * math.log((1 - q) / (1 - pp)) if q < 1 else 0)
            content = -n * kl / math.log(10)
    if signatures:
        try:
            from .ops.signatures import detect
            sigs = detect(text)
        except Exception:
            sigs = []
        if sigs:
            out["signature"] = sigs[0].get("name") or sigs[0].get("id")
            content = min(content, _SIG_LOG10)
    pad = 0.0
    if pad_len:
        pad = -pad_len * math.log10(256)
    out["log10"] = min(out["log10"], pad + content) if not mac_ok else out["log10"]
    out["address"] = _privkey_address(text)
    return _verdict(out)


def _privkey_address(text):
    """Metin bir Bitcoin özel anahtarı (WIF ya da 64 hane hex) ise ondan türetilen P2PKH
    adresi; değilse None. GSMG zarfının ödülü böyle bir anahtar olabilir: adres hemen görünür."""
    t = (text or "").strip()
    try:
        from .ops import bitcoin as btc
        net = "mainnet"
        if len(t) == 64 and all(c in "0123456789abcdefABCDEF" for c in t):
            priv = bytes.fromhex(t)
            if not 1 <= int.from_bytes(priv, "big") < btc._N:
                return None
            comp = True
        elif 50 <= len(t) <= 53 and t[0] in "59KLcer":
            priv, comp, net = btc.wif_decode(t)       # ağ WIF'ten (testnet adresi 1… değil m/n…)
        else:
            return None
        return btc.p2pkh_address(btc.pubkey_from_priv(priv, comp), net)
    except Exception:
        return None


def _verdict(out):
    lg = out["log10"]
    if out.get("pad") == 0 and lg > -6:
        out["level"], out["verdict"] = "chance", "dolgu geçersiz — anahtar büyük olasılıkla yanlış"
    elif out.get("pad") == 0:
        # içerik güçlü ama dolgu yok: doğru anahtar, dolgusuz (-nopad / ham blok) veri olabilir
        out["level"] = "weak"
        out["verdict"] = ("dolgu geçersiz ama içerik güçlü — veri dolgusuz şifrelenmiş olabilir "
                          "('Dolgu' kapalı deneyin)")
    elif lg <= -12:
        out["level"], out["verdict"] = "strong", "kesin sayılır"
    elif lg <= -6:
        out["level"], out["verdict"] = "good", "güçlü"
    elif lg <= -2.5:
        out["level"], out["verdict"] = "weak", "zayıf — başka kanıt gerekir"
    else:
        out["level"], out["verdict"] = "chance", "tesadüf olabilir"
    return out


def _sup(n: int) -> str:
    return str(n).translate(str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹"))


def format_line(a: dict) -> str:
    """Tek satırlık Türkçe özet."""
    parts = []
    if a.get("kind") == "mac":
        parts.append("GCM etiketi doğrulandı")
    elif a.get("pad") == 0:
        parts.append("dolgu GEÇERSİZ")
    elif a.get("pad"):
        p = a["pad"]
        parts.append(f"dolgu {p} bayt" + (" (tek başına kanıt değil)" if p == 1 else ""))
    elif a.get("kind") == "stream":
        parts.append("dolgusuz (yalnız içerik)")
    parts.append(f"yazdırılabilir %{round(100 * a['printable'])}")
    parts.append(f"entropi {a['entropy']:.1f} bit/bayt".replace(".", ","))
    if a.get("charset") and a["charset"] != "yazdırılabilir":
        parts.append(f"tümü {a['charset']}")
    if a.get("signature"):
        parts.append(f"imza: {a['signature']}")
    if a.get("address"):
        parts.append(f"→ Bitcoin adresi {a['address']}")
    lg = a["log10"]
    if a.get("pad") != 0 or lg <= -6:
        chance = "≈ 1" if lg > -1 else f"≈ 10{_sup(round(lg))}"
        parts.append(f"tesadüf ihtimali {chance}")
    return f"Doğrulama: {' · '.join(parts)} → {a['verdict']}"


def assess_step(op, values, src, out):
    """Bir çözme adımının (araç, parametreler, girdi, çıktı) doğrulaması; çözme adımı değilse
    None. Ölçüm çözülen HAM baytlar üzerindedir (çıktı biçiminden bağımsız): dolgulu kiplerde
    aracın `padding_info`'su (dolgu kaldırılmadan önceki ham düz metin), dolgusuzlarda araç
    'Latin-1' çıktıyla bir kez daha çalıştırılır (bayt ↔ karakter birebir)."""
    name = getattr(op, "name", "")
    kind = DECRYPT_TOOLS.get(name)
    if kind is None or not isinstance(values, dict) or not out:
        return None
    if values.get("direction") != "Decrypt":
        return None
    if name == "AES" and values.get("mode") == "GCM":
        return assess(b"", kind="mac", mac_ok=True)
    pad_len = None
    plain = None
    if kind == "padding":
        info = None
        fn = getattr(op, "padding_info", None)
        if fn is not None:
            try:
                info = fn(src, values)
            except Exception:
                info = None
        if info is None:
            kind = "stream"        # dolgusuz kip (CFB/OFB/CTR) ya da 'Dolgu' kapalı
        else:
            raw, block = info
            pad_len = pkcs7_len(raw, block) or 0
            plain = raw[:-pad_len] if pad_len else raw
    if plain is None:
        try:
            plain = op.run(src, dict(values, out_fmt="Latin-1")).encode("latin-1")
        except Exception:
            return None
    return assess(plain, pad_len=pad_len, kind=kind)


def flow_lines(steps, input_text):
    """Aday zincirindeki çözme adımlarının doğrulama satırları (adım kaydı olanlar)."""
    lines = []
    src = input_text
    for i, st in enumerate(steps, 1):
        rec = st[3] if len(st) > 3 and isinstance(st[3], dict) else None
        if rec and rec.get("op") in DECRYPT_TOOLS:
            try:
                op = _registry().get(rec["op"])
                a = assess_step(op, rec.get("values") or {}, src, st[2])
            except Exception:
                a = None
            if a is not None:
                # oran tek anahtar içindir: aramada çok anahtar denendiyse kanıt o kadar zayıflar
                lines.append(f"{i}. adım ({rec['op']}, tek anahtar için) — {format_line(a)}")
        src = st[2]
    return lines


_REG = None


def _registry():
    global _REG
    if _REG is None:
        from .ops import build_registry
        _REG = build_registry()
    return _REG
