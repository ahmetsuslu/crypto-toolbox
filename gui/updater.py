"""GitHub deposundan güncelleme denetimi ve otomatik güncelleme (arka planda, engellemeden).

Denetim (v1.34.2): GitHub API'deki EN SON YAYIN kaydının etiketini (tag_name) okur. Depodaki
`VERSION` dosyası kullanılmaz: raw.githubusercontent.com onu 5 dk önbellekte tutar ve dosya,
sürüm dosyaları yüklenmeden önce değişir (yeni sürüm görünür ama indirilemez). Yayın kaydı ise
ancak yayın oluşturulunca görünür. Ağ hatalarında sessizce geçer.

Otomatik güncelleme (v1.34): sürüm dosyası bilgisi YALNIZ bu deponun GitHub API'sindeki sürüm
kaydından alınır; dosya HTTPS ile indirilir, boyutu ve SHA-256 özeti API'nin `digest` alanıyla
eşleşmezse silinir ve hiçbir şey çalıştırılmaz. Kurulu sürüm (yanında `unins000.exe`) kurulum
dosyasıyla sessizce üzerine kurulur; taşınabilir exe kendini yenisiyle değiştirir; kaynaktan
çalışan uygulama güncellenmez (bağlantı verilir).
"""
from __future__ import annotations

import base64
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

LATEST_RELEASE_URL = (f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}"
                      "/releases/latest")
RELEASES_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases"
REPO_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}"


# Uzak VERSION dosyasının kabul edilen TEK biçimi: 2-4 sayısal bileşen (başta "v" olabilir).
# Başka her yanıt (vekil/engelleme sayfası, HTML, ön-sürüm eki…) denetim hatası sayılır.
_VERSION_RE = re.compile(r"v?([0-9]{1,9}(?:\.[0-9]{1,9}){1,3})")
_MAX_LATEST = 1_000_000     # en son yayın kaydı JSON'u (birkaç KB) için üst sınır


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
            req = urllib.request.Request(LATEST_RELEASE_URL, headers={
                "User-Agent": "CryptoToolbox-UpdateCheck", "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=8) as r:
                body = r.read(_MAX_LATEST + 1)
            tag = None
            if len(body) <= _MAX_LATEST:
                try:
                    tag = json.loads(body.decode("utf-8")).get("tag_name")
                except Exception:
                    tag = None
            m = _VERSION_RE.fullmatch(tag.strip()) if isinstance(tag, str) else None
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


def _spawn(args, cwd=None, env_extra=None):
    """Ayrık süreç başlatır (bu uygulama kapanınca da çalışmaya devam eder)."""
    flags = 0
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        if Path(str(args[0])).name.lower() == "powershell.exe":
            flags |= subprocess.CREATE_NO_WINDOW
            flags &= ~subprocess.DETACHED_PROCESS     # ikisi birlikte verilemez
    subprocess.Popen([str(a) for a in args], close_fds=True, creationflags=flags,
                     cwd=cwd or str(Path(str(args[0])).parent),
                     env={**clean_env(), **(env_extra or {})})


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


UPDATE_FAILED_ARG = "--update-failed"


def _powershell():
    """PowerShell'in TAM yolu: çıplak ad, CreateProcess'in arama sırası yüzünden programın ya da
    çalışma klasörünün içindeki başka bir powershell.exe'yi çalıştırabilirdi."""
    root = os.environ.get("SystemRoot") or os.environ.get("windir") or r"C:\Windows"
    return os.path.join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")


#: Betik SABİTTİR; yollar betiğe gömülmez, ortam değişkeniyle geçer (yollardaki ’ ‘ ' ; $ `
#: gibi karakterler betiği bozamaz ya da betiğe kod sokamaz). Kurulum başlatılamazsa (dosya
#: silinmiş, engellenmiş) eski program '--update-failed' ile yeniden açılır.
_INSTALLER_SCRIPT = (
    "$ErrorActionPreference = 'Stop'; "
    "if ($env:CTB_WAIT_PIDS) { Wait-Process -Id ($env:CTB_WAIT_PIDS -split ',') -Timeout 120 "
    "-ErrorAction SilentlyContinue }; "
    "try { "
    "if (-not (Test-Path -LiteralPath $env:CTB_SETUP -PathType Leaf)) { throw 'setup missing' }; "
    "Start-Process -FilePath $env:CTB_SETUP -ArgumentList @('/SILENT', '/SUPPRESSMSGBOXES', "
    "'/NORESTART', '/CLOSEAPPLICATIONS', '/RELAUNCH=1', ('\"/OLDEXE=' + $env:CTB_OLDEXE + '\"')) "
    "} catch { "
    "if ($env:CTB_OLDEXE -and (Test-Path -LiteralPath $env:CTB_OLDEXE -PathType Leaf)) { "
    "Start-Process -FilePath $env:CTB_OLDEXE -ArgumentList '--update-failed' } }"
)


def installer_command(setup, wait_pids, old_exe):
    """Kurulumu başlatan ayrık komut ve ortamı: (komut, betik, ek_ortam). Kurulum, bu
    uygulamanın süreçleri (Python süreci ve PyInstaller başlatıcısı) TAMAMEN kapandıktan sonra
    çalışır; yoksa kurulum açık exe'yi kapatamayıp iptal olur (v1.34.0'da görüldü). Bekleme
    120 sn ile sınırlıdır. OLDEXE: kurulum iptal olursa eski program yeniden açılır (bkz. .iss)."""
    pids = ",".join(str(int(p)) for p in wait_pids if p)
    env = {"CTB_SETUP": str(setup), "CTB_OLDEXE": str(old_exe), "CTB_WAIT_PIDS": pids}
    enc = base64.b64encode(_INSTALLER_SCRIPT.encode("utf-16-le")).decode("ascii")
    cmd = [_powershell(), "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
           "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc]
    return cmd, _INSTALLER_SCRIPT, env


def _proc_path(pid):
    """Sürecin exe yolu (Windows); bulunamazsa None."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, int(pid))    # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            buf = ctypes.create_unicode_buffer(32768)
            size = wintypes.DWORD(len(buf))
            if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return buf.value
        finally:
            k32.CloseHandle(h)
    except Exception:
        return None
    return None


def _own_pids():
    """Beklenecek süreçler: bu süreç ve (tek dosyalık exe'de) onu başlatan PyInstaller
    başlatıcısı — yalnız ebeveyn AYNI exe ise (Gezgin gibi bir ebeveyn beklenmez)."""
    pids = [os.getpid()]
    if getattr(sys, "frozen", False):
        try:
            ppid = os.getppid()
            pp = _proc_path(ppid)
            if pp and os.path.normcase(os.path.abspath(pp)) == os.path.normcase(
                    os.path.abspath(sys.executable)):
                pids.append(ppid)
        except (AttributeError, OSError):
            pass
    return pids


def apply_installer(setup, spawn=_spawn, wait_pids=None, old_exe=None):
    """Kurulu sürüm: bu uygulama kapandıktan sonra kurulum sessiz kipte başlar, eskisinin
    üzerine kurar ve (RELAUNCH=1) programı yeniden açar; iptal olursa eskisini açar."""
    if not Path(setup).is_file():
        raise UpdateError("indirilen kurulum dosyası bulunamadı (virüs programı silmiş olabilir)")
    cmd, _script, env = installer_command(setup, _own_pids() if wait_pids is None else wait_pids,
                                          old_exe or sys.executable)
    spawn(cmd, cwd=str(Path(setup).parent), env_extra=env)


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
