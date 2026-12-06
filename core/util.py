"""Girdi/çıktı bayt dönüşümleri ve ortak yardımcılar.

GUI'deki çalışma tamponu her zaman bir `str`'dir. Bayt tabanlı araçlar
(AES, hash'ler, XOR vb.) girdiyi bir "giriş formatı" parametresiyle
bayta çevirir ve sonucu bir "çıkış formatı" parametresiyle metne döker.
"""
from __future__ import annotations

import base64
import binascii

# GUI'de açılır listelerde kullanılacak standart format adları
BYTE_INPUT_FORMATS = ["UTF-8", "Latin-1", "Hex", "Base64", "Ondalık (boşluklu)"]
BYTE_OUTPUT_FORMATS = ["UTF-8", "Latin-1", "Hex", "Base64", "Ondalık (boşluklu)"]


def to_bytes(data: str, fmt: str) -> bytes:
    """Metni verilen formata göre bayt dizisine çevirir."""
    fmt = (fmt or "UTF-8").strip()
    if fmt == "UTF-8":
        return data.encode("utf-8")
    if fmt == "Latin-1":
        return data.encode("latin-1", errors="replace")
    if fmt == "Hex":
        cleaned = "".join(ch for ch in data if ch not in " \t\r\n:,-")
        return binascii.unhexlify(cleaned)
    if fmt == "Base64":
        return base64.b64decode(data.strip() + "=" * ((4 - len(data.strip()) % 4) % 4))
    if fmt.startswith("Ondalık"):
        parts = data.replace(",", " ").split()
        return bytes(int(x) for x in parts)
    raise ValueError(f"Bilinmeyen giriş formatı: {fmt}")


def from_bytes(b: bytes, fmt: str) -> str:
    """Bayt dizisini verilen formata göre metne çevirir."""
    fmt = (fmt or "UTF-8").strip()
    if fmt == "UTF-8":
        return b.decode("utf-8", errors="replace")
    if fmt == "Latin-1":
        return b.decode("latin-1")
    if fmt == "Hex":
        return b.hex()
    if fmt == "Base64":
        return base64.b64encode(b).decode("ascii")
    if fmt.startswith("Ondalık"):
        return " ".join(str(x) for x in b)
    raise ValueError(f"Bilinmeyen çıkış formatı: {fmt}")


def only_alpha(text: str) -> str:
    return "".join(ch for ch in text if ch.isalpha())
