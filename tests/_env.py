"""Testler için yalıtılmış ortam.

HER test modülü ilk iş olarak bunu içe aktarmalıdır::

    from tests import _env

Sağladıkları:
  * Kalıcı veri geçici bir klasöre yönlenir (CRYPTO_TOOLBOX_HOME) → kullanıcının
    gerçek ayarlarına ve panosuna DOKUNULMAZ.
  * Güncelleme denetimi (ağ çağrısı) kapalıdır.
  * Qt "offscreen" çalışır (ekranda pencere açılmaz).

Çalıştırma (proje kökünden)::

    python -m unittest discover -s tests -t . -v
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
HOME = Path(tempfile.mkdtemp(prefix="ctb_test_"))
os.environ["CRYPTO_TOOLBOX_HOME"] = str(HOME)
os.environ["CRYPTO_TOOLBOX_NO_UPDATE"] = "1"
atexit.register(lambda: shutil.rmtree(HOME, ignore_errors=True))

_app = None


def qapp():
    """Tekil QApplication (yoksa oluşturur)."""
    global _app
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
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


def close_window(w):
    """Pencereyi kapatır (durumu geçici klasöre kaydeder) ve yok eder."""
    w.close()
    w.deleteLater()
    pump(10)
