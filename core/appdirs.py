"""Uygulamanın kalıcı veri konumları.

Varsayılan: ayarlar Windows kayıt defterinde (QSettings), pano
``~/.crypto_toolbox/pinboard.json`` dosyasında tutulur.

``CRYPTO_TOOLBOX_HOME`` ortam değişkeni ayarlıysa TÜM kalıcı veri o klasöre
yazılır (``settings.ini`` + ``pinboard.json``). Bu hem taşınabilir kullanım
hem de testlerin kullanıcının gerçek verisine dokunmadan çalışması içindir.
``CRYPTO_TOOLBOX_NO_UPDATE=1`` güncelleme denetimini (ağ çağrısı) kapatır.
"""
from __future__ import annotations

import os
from pathlib import Path

ENV_HOME = "CRYPTO_TOOLBOX_HOME"
ENV_NO_UPDATE = "CRYPTO_TOOLBOX_NO_UPDATE"


def portable_home() -> Path | None:
    """Taşınabilir veri klasörü (ortam değişkeni ayarlıysa), yoksa None."""
    v = os.environ.get(ENV_HOME, "").strip()
    return Path(v) if v else None


def settings_ini() -> Path | None:
    """Taşınabilir modda ayarların yazılacağı INI dosyası; değilse None (kayıt defteri)."""
    home = portable_home()
    return (home / "settings.ini") if home else None


def pinboard_path() -> Path:
    """Pano maddelerinin saklandığı JSON dosyası."""
    home = portable_home()
    if home:
        return home / "pinboard.json"
    return Path.home() / ".crypto_toolbox" / "pinboard.json"


def updates_disabled() -> bool:
    return os.environ.get(ENV_NO_UPDATE, "").strip() not in ("", "0")
