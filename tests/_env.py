"""Testler için yalıtılmış ortam.

HER test modülü ilk iş olarak bunu içe aktarmalıdır::

    from tests import _env

Sağladıkları:
  * Kalıcı veri geçici bir klasöre yönlenir (CRYPTO_TOOLBOX_HOME) → kullanıcının
    gerçek ayarlarına ve panosuna DOKUNULMAZ.
  * Güncelleme denetimi (ağ çağrısı) kapalıdır.
  * Qt "offscreen" çalışır (ekranda pencere açılmaz); yazı tipleri sistemden yüklenir,
    böylece ölçüler gerçeğe yakındır.

Çalıştırma (proje kökünden)::

    python -m unittest discover -s tests -t . -v

Piksel ölçütleri (asgari pencere genişliği, bölme yükseklikleri…) gerçek "windows"
platformunda ayrıca sınanır: tests/real/layout_*.py (tests/test_real_platform.py bunları
ayrı bir süreçte, ekranda pencere açmadan çalıştırır).
"""
from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
#: Gerçek pencere sistemiyle (windows11 biçemi, sistem yazı tipleri) mi çalışıyoruz?
REAL = os.environ["QT_QPA_PLATFORM"] == "windows"
# offscreen eklentisi yazı tipi bulamazsa "kutu" yazı tipine düşer ve tüm metin genişlikleri
# gerçeğin ~2 katı ölçülür; sistem yazı tiplerini göster.
_FONTS = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
if not REAL and _FONTS.is_dir():
    os.environ.setdefault("QT_QPA_FONTDIR", str(_FONTS))
HOME = Path(tempfile.mkdtemp(prefix="ctb_test_"))
os.environ["CRYPTO_TOOLBOX_HOME"] = str(HOME)
os.environ["CRYPTO_TOOLBOX_NO_UPDATE"] = "1"
# Mevcut arayüz testleri Otomatik analizin sonucunu run_op'tan hemen sonra okur: test sürecinde
# Magic ana iş parçacığında (senkron) çalışır. İşçiyi sınayan testler bunu kapatır.
os.environ.setdefault("CRYPTO_TOOLBOX_MAGIC_SYNC", "1")
atexit.register(lambda: shutil.rmtree(HOME, ignore_errors=True))

_app = None
_keep_hidden = None


def _install_keep_hidden(app):
    """Gerçek platformda HİÇBİR pencere kullanıcının ekranında belirmesin: her üst düzey
    pencere (uygulamanın kendi açtığı diyaloglar, menüler, ipuçları dahil) ilk gösterilmeden
    önce WA_DontShowOnScreen alır. Yerleşim yine hesaplanır, grab() gerçek görüntüyü verir."""
    global _keep_hidden
    from PySide6.QtCore import QEvent, QObject, Qt
    from PySide6.QtWidgets import QWidget

    class _KeepHidden(QObject):
        def eventFilter(self, obj, ev):
            if ev.type() == QEvent.Polish and isinstance(obj, QWidget) and obj.isWindow():
                obj.setAttribute(Qt.WA_DontShowOnScreen, True)
            return False

    _keep_hidden = _KeepHidden(app)
    app.installEventFilter(_keep_hidden)


def qapp():
    """Tekil QApplication (yoksa oluşturur)."""
    global _app
    from PySide6.QtWidgets import QApplication
    if _app is None and QApplication.instance() is None:
        _app = QApplication([])
        if REAL:
            _install_keep_hidden(_app)
        else:
            from PySide6.QtGui import QFont, QFontDatabase
            if "Segoe UI" in QFontDatabase.families():
                _app.setFont(QFont("Segoe UI", 9))      # Windows'un arayüz yazı tipi
    _app = QApplication.instance()
    return _app


def pump(ms: int = 30):
    """Olay döngüsünü kısa süre çalıştırır.

    Gerçek uygulamada app.exec() ertelenmiş silmeleri (deleteLater) hemen işler;
    burada exec() olmadığından onları da elle boşaltıyoruz.
    """
    from PySide6.QtCore import QCoreApplication, QEvent
    app = qapp()
    end = time.monotonic() + ms / 1000.0
    while True:
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        if time.monotonic() >= end:
            break
        time.sleep(0.003)


def reset_state():
    """Geçici klasördeki kayıtlı ayarları ve panoyu siler (temiz başlangıç)."""
    for name in ("settings.ini", "pinboard.json"):
        try:
            (HOME / name).unlink()
        except FileNotFoundError:
            pass


def make_window(fresh: bool = True):
    """Yalıtılmış bir MainWindow döndürür. fresh=False → önceki testin kaydettiği durumla açar."""
    qapp()
    if fresh:
        reset_state()
    from gui.main_window import MainWindow
    w = MainWindow()
    pump(20)
    return w


def show_hidden(w, ms: int = 200):
    """Pencereyi EKRANDA GÖSTERMEDEN "gösterilmiş" duruma getirir (yerleşim hesaplanır,
    grab() gerçek görüntüyü verir). Gerçek platformda da kullanıcının ekranında bir şey belirmez."""
    from PySide6.QtCore import Qt
    w.setAttribute(Qt.WA_DontShowOnScreen, True)
    w.show()
    pump(ms)
    return w


def close_window(w):
    """Pencereyi kapatır (durumu geçici klasöre kaydeder) ve yok eder."""
    w.close()
    w.deleteLater()
    pump(10)
