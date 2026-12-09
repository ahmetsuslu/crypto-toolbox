"""Arayüz terimleri: aynı kavram her yerde aynı sözcükle yazılır (tek yerden).

Kurallar:
  * "Pano" yalnız sağ paneldir (sabitlenen metinler). Sistem panosuna kopyalama için
    "kopyalandı" denir; "panoya kopyalandı" yazılmaz.
  * Reçete ağacında "adım / alt adım / üst adım".
  * Brute-Force arama yüksekliği "derinlik" ("safha" değil).
  * Çözüm önerisi "aday" ("olası çözüm" değil).
  * "Genel anahtar" kısaltılmaz ("Gen.anahtar" değil).
"""
from __future__ import annotations

#: Sağ panel (sabitlenen metinler)
PANO = "Pano"
#: Sistem panosuna kopyalama bildirimi
KOPYALANDI = "kopyalandı"
TUMUNU_KOPYALA = "Tümünü kopyala"

#: Reçete
RECETE = "Reçete"
ADIM = "adım"
ALT_ADIM = "alt adım"
UST_ADIM = "üst adım"
DAL = "dal"
YAPRAK = "yaprak"

#: Arama / sonuçlar
DERINLIK = "derinlik"
ADAY = "aday"
ADAYLAR = "adaylar"
ANAHTAR_ADAYI = "anahtar adayı"

#: Anahtar
GENEL_ANAHTAR = "Genel anahtar"
ANAHTAR = "Anahtar"

#: Kutular
GIRDI = "Girdi"
CIKTI = "Çıktı"

#: Artık kullanılmayan terimler (arayüz metninde geçmemeli) → yerine geçen
RETIRED = {
    "safha": DERINLIK,
    "olası çözüm": ADAY,
    "Gen.anahtar": GENEL_ANAHTAR,
    "panoya kopyalandı": KOPYALANDI,
}

#: İki seçenekli yön parametresinin gösterimi (iç değer ve kayıtlar aynı kalır)
DIRECTION_LABELS = {
    "Decode": "Çöz (Decode)",
    "Encode": "Şifrele (Encode)",
    "Decrypt": "Çöz (Decrypt)",
    "Encrypt": "Şifrele (Encrypt)",
}
_DIRECTION_VALUES = {v: k for k, v in DIRECTION_LABELS.items()}


def direction_label(value) -> str:
    """Yön değerinin arayüz gösterimi: "Decode" → "Çöz (Decode)". Bilinmeyen değer aynen döner
    (``None`` → "")."""
    if value is None:
        return ""
    s = str(value)
    return DIRECTION_LABELS.get(s, s)


def direction_value(label) -> str:
    """``direction_label``'ın tersi: "Çöz (Decode)" → "Decode". Bilinmeyen gösterim aynen döner."""
    if label is None:
        return ""
    s = str(label)
    return _DIRECTION_VALUES.get(s, s)
