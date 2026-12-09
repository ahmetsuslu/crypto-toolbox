"""Uygulama ayarlarına (QSettings) tek giriş noktası.

Ana pencere ve yardımcı pencereler (Tam Brute-Force, akış, Spiral…) aynı kaynağı kullanır:
taşınabilir modda (``CRYPTO_TOOLBOX_HOME`` ayarlıysa) INI dosyası, değilse sistemin kayıt
yeri (Windows'ta kayıt defteri). Testler ``tests/_env`` ile hep geçici INI dosyasına yazar.
"""
from __future__ import annotations

from PySide6.QtCore import QSettings

from core.appdirs import settings_ini


def settings() -> QSettings:
    """Uygulamanın QSettings nesnesi (``MainWindow._settings`` ile aynı kural)."""
    ini = settings_ini()        # CRYPTO_TOOLBOX_HOME ayarlıysa INI dosyası (taşınabilir/test)
    if ini is not None:
        return QSettings(str(ini), QSettings.IniFormat)
    return QSettings("CryptoToolbox", "CryptoToolbox")
