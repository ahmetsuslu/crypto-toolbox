"""GitHub deposundan güncelleme denetimi ve otomatik güncelleme (arka planda, engellemeden).

Denetim: depodaki `VERSION` dosyasını okur, yereldeki sürümle karşılaştırır ve daha yenisi
varsa sinyal yayar. Ağ hatalarında sessizce geçer.

Otomatik güncelleme (v1.34): sürüm dosyası bilgisi YALNIZ bu deponun GitHub API'sindeki sürüm
kaydından alınır; dosya HTTPS ile indirilir, boyutu ve SHA-256 özeti API'nin `digest` alanıyla
eşleşmezse silinir ve hiçbir şey çalıştırılmaz. Kurulu sürüm (yanında `unins000.exe`) kurulum
dosyasıyla sessizce üzerine kurulur; taşınabilir exe kendini yenisiyle değiştirir; kaynaktan
çalışan uygulama güncellenmez (bağlantı verilir).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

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


# ----------------------------------------------------------------- otomatik güncelleme
API_RELEASE_URL = (f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}"
                   "/releases/tags/v{version}")
#: İndirme adresi tam olarak bu biçimde olmalı (başka depo/alan adı kabul edilmez)
DOWNLOAD_PREFIX = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/download/"
SETUP_ASSET = "CryptoToolbox-Setup.exe"
PORTABLE_ASSET = "CryptoToolbox.exe"
_MAX_API_BODY = 2_000_000          # sürüm kaydı JSON'u (birkaç KB) için üst sınır
_MAX_ASSET = 400 * 1024 * 1024     # indirilecek dosya için üst sınır
_CHUNK = 256 * 1024
_UA = {"User-Agent": "CryptoToolbox-Updater", "Accept": "application/vnd.github+json"}
_DIGEST_RE = re.compile(r"sha256:([0-9a-f]{64})")
UPDATE_DIR_PREFIX = "ctb-update-"


class UpdateError(Exception):
    """Güncelleme yapılamadı; ileti kullanıcıya gösterilir (uzak içerik GÖMÜLMEZ)."""


def install_kind(frozen=None, exe=None):
    """'installed' (kurulum sihirbazıyla kurulmuş: exe'nin yanında unins000.exe), 'portable'
    (tek exe) ya da 'source' (python app.py — otomatik güncelleme yok)."""
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    if not frozen:
        return "source"
    exe = Path(exe or sys.executable)
    return "installed" if (exe.parent / "unins000.exe").exists() else "portable"


def asset_name(kind):
    return SETUP_ASSET if kind == "installed" else PORTABLE_ASSET


def fetch_asset(version, kind, opener=None):
    """Sürüm kaydından istenen dosyanın (ad, adres, boyut, sha256) bilgisini döndürür."""
    if not _VERSION_RE.fullmatch(version or ""):
        raise UpdateError("geçersiz sürüm numarası")
    version = version.lstrip("v")
    opener = opener or urllib.request.urlopen
    req = urllib.request.Request(API_RELEASE_URL.format(version=version), headers=_UA)
    try:
        with opener(req, timeout=15) as r:
            body = r.read(_MAX_API_BODY + 1)
    except Exception as e:
        raise UpdateError(f"sürüm bilgisi alınamadı ({type(e).__name__})") from None
    if len(body) > _MAX_API_BODY:
        raise UpdateError("sürüm bilgisi beklenenden büyük")
    try:
        data = json.loads(body.decode("utf-8"))
        assets = data["assets"]
    except Exception:
        raise UpdateError("sürüm bilgisi okunamadı") from None
    name = asset_name(kind)
    for a in assets if isinstance(assets, list) else ():
        if not isinstance(a, dict) or a.get("name") != name:
            continue
        url = a.get("browser_download_url")
        size = a.get("size")
        m = _DIGEST_RE.fullmatch(str(a.get("digest") or ""))
        if url != f"{DOWNLOAD_PREFIX}v{version}/{name}":
            raise UpdateError("indirme adresi beklenen depoya ait değil")
        if not isinstance(size, int) or not 0 < size <= _MAX_ASSET:
            raise UpdateError("dosya boyutu geçersiz")
        if m is None:
            raise UpdateError("sürüm kaydında SHA-256 özeti yok; dosya doğrulanamaz")
        return {"name": name, "url": url, "size": size, "sha256": m.group(1),
                "version": version}
    raise UpdateError(f"bu sürümde {name} dosyası yok")


def download(asset, dest_dir, progress=None, cancelled=None, opener=None):
    """Dosyayı `dest_dir`e indirir, boyut + SHA-256 doğrular; doğru değilse siler."""
    opener = opener or urllib.request.urlopen
    path = Path(dest_dir) / asset["name"]
    h = hashlib.sha256()
    got = 0
    ok = False
    try:
        req = urllib.request.Request(asset["url"], headers={"User-Agent": _UA["User-Agent"]})
        with opener(req, timeout=30) as r, open(path, "wb") as f:
            while True:
                if cancelled and cancelled():
                    raise UpdateError("indirme iptal edildi")
                chunk = r.read(_CHUNK)
                if not chunk:
                    break
                got += len(chunk)
                if got > asset["size"]:
                    raise UpdateError("indirilen dosya beklenenden büyük")
                h.update(chunk)
                f.write(chunk)
                if progress:
                    progress(got, asset["size"])
        if cancelled and cancelled():
            raise UpdateError("indirme iptal edildi")
        if got != asset["size"]:
            raise UpdateError("indirilen dosya eksik")
        if h.hexdigest() != asset["sha256"]:
            raise UpdateError("indirilen dosyanın SHA-256 özeti uyuşmuyor; dosya silindi")
        ok = True
        return path
    except UpdateError:
        raise
    except Exception as e:
        raise UpdateError(f"indirme başarısız ({type(e).__name__})") from None
    finally:
        if not ok:
            try:
                path.unlink()
            except OSError:
                pass


def clean_env(env=None):
    """Başlatılacak süreç için ortam: PyInstaller'ın bu sürece ait iç değişkenleri çıkarılır ve
    PYINSTALLER_RESET_ENVIRONMENT=1 konur. Yoksa yeni exe (ya da kurulumun yeniden açtığı
    program) kendini bu sürecin alt süreci sanıp ESKİ sürümün geçici _MEI klasörünü kullanır;
    eski süreç de kapanırken o klasörü silemeyip "Failed to remove temporary directory" der."""
    env = dict(os.environ if env is None else env)
    for k in list(env):
        if k.upper().startswith("_PYI_") or k.upper() == "_MEIPASS2":
            del env[k]
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def _spawn(args):
    """Ayrık süreç başlatır (bu uygulama kapanınca da çalışmaya devam eder)."""
    flags = 0
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(a) for a in args], close_fds=True, creationflags=flags,
                     cwd=str(Path(args[0]).parent), env=clean_env())


def apply_portable(new_exe, exe=None, spawn=_spawn):
    """Taşınabilir exe: yeni dosya önce exe'nin klasörüne geçici adla kopyalanır (geçici klasör
    başka sürücüde olabilir: D:, USB, ağ — taşıma sürücüler arasında yapılamaz), sonra çalışan
    dosya `.old` adına çekilir, yenisi yerine konur ve başlatılır. Bir adım başarısız olursa
    eski dosya yerinde kalır / geri konur."""
    exe = Path(exe or sys.executable)
    old = exe.with_name(exe.name + ".old")
    staged = exe.with_name(exe.name + ".new")
    try:
        shutil.copyfile(new_exe, staged)
        if staged.stat().st_size != Path(new_exe).stat().st_size:
            raise OSError("boyut")
    except OSError:
        try:
            staged.unlink()
        except OSError:
            pass
        raise UpdateError(f"yeni sürüm program klasörüne yazılamadı (yazma izni?): {exe.parent}") from None
    try:
        if old.exists():
            old.unlink()
    except OSError:
        staged.unlink(missing_ok=True)
        raise UpdateError(f"eski yedek silinemedi: {old}") from None
    try:
        os.replace(exe, old)
    except OSError:
        staged.unlink(missing_ok=True)
        raise UpdateError(f"program dosyası yeniden adlandırılamadı (yazma izni?): {exe}") from None
    try:
        os.replace(staged, exe)
    except OSError:
        try:
            os.replace(old, exe)
        except OSError:
            pass
        staged.unlink(missing_ok=True)
        raise UpdateError(f"yeni sürüm yerine konamadı: {exe}") from None
    try:
        Path(new_exe).unlink()
    except OSError:
        pass
    spawn([exe])


def apply_installer(setup, spawn=_spawn):
    """Kurulu sürüm: kurulum dosyası sessiz kipte başlatılır; uygulamayı kapatıp eskisinin
    üzerine kurar ve (RELAUNCH=1) programı yeniden açar."""
    spawn([setup, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS",
           "/RELAUNCH=1"])


def cleanup_after_update(exe=None, tmp=None):
    """Açılışta: önceki güncellemeden kalan `.old` exe ve indirme klasörleri silinir
    (kilitliyse sessizce geçilir)."""
    if getattr(sys, "frozen", False) or exe is not None:
        old = Path(exe or sys.executable)
        old = old.with_name(old.name + ".old")
        try:
            if old.exists():
                old.unlink()
        except OSError:
            pass
    base = Path(tmp or tempfile.gettempdir())
    try:
        for d in base.glob(UPDATE_DIR_PREFIX + "*"):
            for f in d.glob("*"):
                try:
                    f.unlink()
                except OSError:
                    pass
            try:
                d.rmdir()
            except OSError:
                pass
    except OSError:
        pass


class UpdateDownloader(QObject):
    """Sürüm dosyasını arka planda bulur, indirir ve doğrular."""
    #: (indirilen, toplam) bayt
    progress = Signal(int, int)
    #: (yerel_yol)
    finished_ok = Signal(str)
    #: (hata_metni)
    failed = Signal(str)

    def __init__(self, version, kind, parent=None):
        super().__init__(parent)
        self.version, self.kind = version, kind
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            asset = fetch_asset(self.version, self.kind)
            dest = tempfile.mkdtemp(prefix=UPDATE_DIR_PREFIX)
            path = download(asset, dest, lambda a, b: self.progress.emit(a, b),
                            lambda: self._cancel)
            self.finished_ok.emit(str(path))
        except UpdateError as e:
            self.failed.emit(str(e))
        except Exception as e:
            self.failed.emit(f"beklenmeyen hata ({type(e).__name__})")
