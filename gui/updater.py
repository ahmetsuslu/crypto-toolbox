"""GitHub deposundan güncelleme denetimi (arka planda, engellemeden).

Depodaki `VERSION` dosyasını okur, yereldeki sürümle karşılaştırır ve daha
yenisi varsa sinyal yayar. Ağ hatalarında sessizce geçer.
"""
from __future__ import annotations

import re
import threading
import urllib.request

from PySide6.QtCore import QObject, Signal

from core.appdirs import updates_disabled
from core.version import APP_VERSION, GITHUB_OWNER, GITHUB_REPO

RAW_VERSION_URL = (f"https://raw.githubusercontent.com/"
                   f"{GITHUB_OWNER}/{GITHUB_REPO}/main/VERSION")
RELEASES_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases"
REPO_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}"


# Uzak VERSION dosyasının kabul edilen TEK biçimi: 2-4 sayısal bileşen (başta "v" olabilir).
# Başka her yanıt (vekil/engelleme sayfası, HTML, ön-sürüm eki…) denetim hatası sayılır.
_VERSION_RE = re.compile(r"v?([0-9]{1,9}(?:\.[0-9]{1,9}){1,3})")
_MAX_BODY = 64      # yanıttan okunan en çok bayt (sürüm dizesi birkaç karakterdir)


def _parse(v: str):
    """Sürümü karşılaştırılabilir demete çevirir; eksik bileşenler 0 sayılır (1.24 == 1.24.0)."""
    nums = [int(x) for x in re.findall(r"\d+", v)][:4]
    return tuple(nums + [0] * (4 - len(nums)))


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
        if updates_disabled():      # CRYPTO_TOOLBOX_NO_UPDATE=1 (testler / çevrimdışı kullanım)
            return
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            req = urllib.request.Request(RAW_VERSION_URL,
                                         headers={"User-Agent": "CryptoToolbox-UpdateCheck"})
            with urllib.request.urlopen(req, timeout=6) as r:
                body = r.read(_MAX_BODY + 1)
            m = (_VERSION_RE.fullmatch(body.decode("utf-8-sig", "replace").strip())
                 if len(body) <= _MAX_BODY else None)
            if m is None:
                # uzak içerik iletiye KONMAZ (arayüzde zengin metin olarak yorumlanabilir)
                raise ValueError("sunucudan sürüm numarası yerine beklenmeyen bir yanıt geldi")
            latest = m.group(1)
            if _parse(latest) > _parse(self.current):
                self.update_available.emit(latest, RELEASES_URL)
            else:
                self.up_to_date.emit(self.current)
        except Exception as e:  # ağ yok / repo yok / zaman aşımı
            self.failed.emit(str(e))
