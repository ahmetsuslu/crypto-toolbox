"""Bitcoin adresi bakiye sorgulama (v1.41).

Programın ağa çıkan ilk (otomatik güncelleme dışı) özelliği. Bakiye sorgusu adresi dış bir blok
gezginine gönderir — mempool.space, olmazsa blockstream.info (ikisi de Esplora API biçimi). Yeni
bağımlılık yoktur (urllib). İstekte kullanıcıya ait hiçbir bilgi yoktur; yalnız adres ve genel
bir User-Agent gider.

GSMG verisi bu modülde yoktur; testler gerçek ağ çağrısı yapmaz (urlopen taklit edilir).
"""
from __future__ import annotations

import json
import re
import urllib.request

#: Denenecek Esplora uyumlu gezginler (sırayla; biri başarısız olursa diğeri)
EXPLORERS = (
    ("mempool.space", "https://mempool.space/api/address/"),
    ("blockstream.info", "https://blockstream.info/api/address/"),
)
_UA = "crypto-toolbox"        # genel; kişisel bilgi taşımaz

#: Metinden olası adresleri yakalayan kaba desen (geçerlilik ayrıca denetlenir)
_ADDR_RE = re.compile(r"\b(?:[13][1-9A-HJ-NP-Za-km-z]{25,34}|bc1[02-9ac-hj-np-z]{11,71})\b")


def _valid(addr: str) -> bool:
    """Adres mainnet P2PKH/P2SH (Base58Check) ya da bech32 (bc1) olarak geçerli mi."""
    from .ops import bitcoin as btc
    if addr.startswith("bc1"):
        try:
            from .ops.scoring import bech32_ok
            return bool(bech32_ok(addr))
        except Exception:
            return True
    if addr[:1] in "13":
        try:
            raw = btc.b58check_decode(addr)
            return len(raw) == 21 and raw[0] in (0x00, 0x05)
        except Exception:
            return False
    return False


def extract_addresses(text: str):
    """Metindeki geçerli mainnet Bitcoin adresleri (sırası korunur, yinelenmez)."""
    out = []
    seen = set()
    for m in _ADDR_RE.finditer(text or ""):
        a = m.group(0)
        if a not in seen and _valid(a):
            seen.add(a)
            out.append(a)
    return out


def _proxy_opener(proxy: str):
    if not proxy:
        return urllib.request.urlopen
    handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
    opener = urllib.request.build_opener(handler)
    return opener.open


def _query(base: str, address: str, timeout: float, opener):
    req = urllib.request.Request(base + address, headers={"User-Agent": _UA})
    with opener(req, timeout=timeout) as r:
        return json.load(r)


def fetch_balance(address: str, timeout: float = 15, proxy: str = "") -> dict:
    """Bir adresin bakiyesi. mempool.space → olmazsa blockstream.info. Döner:
    {address, confirmed_sat, received_sat, tx_count, pending_sat, source}. İkisi de başarısız
    olursa ValueError (son hata iletisiyle)."""
    address = address.strip()
    if not _valid(address):
        raise ValueError("Geçerli bir mainnet Bitcoin adresi değil (1…/3…/bc1…).")
    opener = _proxy_opener(proxy)
    errors = []
    for name, base in EXPLORERS:
        try:
            d = _query(base, address, timeout, opener)
            if not isinstance(d, dict) or "chain_stats" not in d:
                raise ValueError("beklenmeyen yanıt")      # bozuk/hata JSON'u → sonraki gezgin
            cs = d.get("chain_stats", {}) or {}
            ms = d.get("mempool_stats", {}) or {}
            confirmed = int(cs.get("funded_txo_sum", 0)) - int(cs.get("spent_txo_sum", 0))
            pending = int(ms.get("funded_txo_sum", 0)) - int(ms.get("spent_txo_sum", 0))
            return {"address": address, "confirmed_sat": confirmed,
                    "received_sat": int(cs.get("funded_txo_sum", 0)),
                    "tx_count": int(cs.get("tx_count", 0)) + int(ms.get("tx_count", 0)),
                    "pending_sat": pending, "source": name}
        except Exception as e:                 # ağ/zaman aşımı/biçim: bir sonraki gezgine
            errors.append(f"{name}: {type(e).__name__}")
    raise ValueError("Bakiye alınamadı (" + "; ".join(errors) + "). Ağ bağlantısını denetleyin.")


def sat_to_btc(sat: int) -> str:
    """Saten → BTC metni (8 hane, Türkçe ondalık virgülü)."""
    sign = "-" if sat < 0 else ""
    sat = abs(int(sat))
    return f"{sign}{sat // 100_000_000},{sat % 100_000_000:08d}"
