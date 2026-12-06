"""GitHub deposundan güncelleme denetimi (arka planda, engellemeden).

Depodaki `VERSION` dosyasını okur, yereldeki sürümle karşılaştırır ve daha
yenisi varsa sinyal yayar. Ağ hatalarında sessizce geçer.
"""
from __future__ import annotations

import re
import threading
import urllib.request

from PySide6.QtCore import QObject, Signal

from core.version import APP_VERSION, GITHUB_OWNER, GITHUB_REPO

RAW_VERSION_URL = (f"https://raw.githubusercontent.com/"
                   f"{GITHUB_OWNER}/{GITHUB_REPO}/main/VERSION")
RELEASES_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases"
REPO_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}"


def _parse(v: str):
    nums = [int(x) for x in re.findall(r"\d+", v)]
    return tuple(nums[:3]) or (0,)


class UpdateChecker(QObject):
    #: (yeni_sürüm, indirme_url) — daha yeni sürüm bulununca
    update_available = Signal(str, str)
    #: (mevcut_sürüm) — zaten günceller
    up_to_date = Signal(str)
    #: (hata_metni) — denetim başarısız
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.current = APP_VERSION

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            req = urllib.request.Request(RAW_VERSION_URL,
                                         headers={"User-Agent": "CryptoToolbox-UpdateCheck"})
            with urllib.request.urlopen(req, timeout=6) as r:
                latest = r.read().decode("utf-8", "replace").strip()
            if not latest:
                raise ValueError("boş sürüm")
            if _parse(latest) > _parse(self.current):
                self.update_available.emit(latest, RELEASES_URL)
            else:
                self.up_to_date.emit(self.current)
        except Exception as e:  # ağ yok / repo yok / zaman aşımı
            self.failed.emit(str(e))
