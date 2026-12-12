"""Kripto Araç Kutusu — masaüstü uygulama giriş noktası.

Çalıştırma:
    python app.py
"""
from __future__ import annotations

import sys
import os
import threading
import time
import traceback
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtGui import QIcon
from core.appdirs import portable_home
from core.version import APP_VERSION
from gui.main_window import MainWindow

_MAX_LOG_BYTES = 1_000_000   # günlük bunu aşınca error.log.old olarak saklanır, yenisi başlar
_reporting = False           # hata kutusu açık (iç olay döngüsünde yeni kutu açılmasın)
_REPEAT_QUIET_S = 5.0        # aynı hata bu süre içinde yinelenirse yalnız günlüğe yazılır
_last_report = ("", 0.0)     # (son bildirilen hata dökümü, kutunun kapandığı an)


def _icon_path():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "assets", "icon.ico")


def _error_log_path() -> Path:
    """Hata günlüğü: kullanıcı veri klasöründe (CRYPTO_TOOLBOX_HOME ayarlıysa orada)."""
    return (portable_home() or Path.home() / ".crypto_toolbox") / "error.log"


def _write_error_log(text: str):
    """Hata dökümünü günlüğün sonuna ekler; yazılan dosyanın yolunu, yazılamazsa None döndürür."""
    try:
        path = _error_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > _MAX_LOG_BYTES:
            os.replace(path, path.with_name(path.name + ".old"))
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"===== {time.strftime('%Y-%m-%d %H:%M:%S')} · v{APP_VERSION} =====\n{text}\n")
        return path
    except Exception:
        return None


def _show_error(summary: str, path):
    box = QMessageBox(QMessageBox.Warning, "Beklenmeyen hata", "", QMessageBox.Ok,
                      QApplication.activeWindow())
    box.setTextFormat(Qt.PlainText)     # hata metni HTML gibi yorumlanmasın
    box.setText("Beklenmeyen bir hata oluştu; son işlem yarıda kalmış olabilir.\n\n" + summary
                + (f"\n\nAyrıntılar günlük dosyasına yazıldı:\n{path}" if path
                   else "\n\n(Günlük dosyasına yazılamadı.)"))
    box.exec()


def _excepthook(etype, value, tb):
    """Yakalanmamış istisnalar (ör. slot içi hata): günlüğe yazılır ve kullanıcıya bildirilir.

    Pencereli exe'de stderr olmadığından bu hatalar başka türlü hiç görünmez. Uygulama
    çalışmaya devam eder; kancanın kendisi asla istisna atmaz.
    """
    global _reporting, _last_report
    try:
        if issubclass(etype, KeyboardInterrupt):
            sys.__excepthook__(etype, value, tb)
            return
        text = "".join(traceback.format_exception(etype, value, tb))
        path = _write_error_log(text)
        if sys.stderr is not None:
            try:
                sys.__excepthook__(etype, value, tb)    # konsoldan çalıştırılıyorsa orada da görünsün
            except Exception:
                pass
        # Kutu yalnız arayüz iş parçacığında ve bir kutu zaten açık değilken gösterilir
        if (_reporting or QApplication.instance() is None
                or threading.current_thread() is not threading.main_thread()):
            return
        # Sürekli yinelenen aynı hata (ör. zamanlayıcı slotu) kutu yağmuruna dönmesin
        if text == _last_report[0] and time.monotonic() - _last_report[1] < _REPEAT_QUIET_S:
            return
        summary = "".join(traceback.format_exception_only(etype, value)).strip()
        _reporting = True
        try:
            _show_error(summary, path)
        finally:
            _reporting = False
            _last_report = (text, time.monotonic())
    except Exception:
        pass


def main():
    try:    # önceki otomatik güncellemeden kalan .old exe ve indirme klasörleri
        from gui.updater import cleanup_after_update
        cleanup_after_update()
    except Exception:
        pass
    app = QApplication(sys.argv)
    app.setApplicationName("Crypto Toolbox")
    try:    # ham bayt karakterlerini (core.rawbytes) her pencerede okunur çizen yazı tipi yedeği
        from gui.rawfont import install as _install_raw_font
        _install_raw_font(app)
    except Exception:
        pass
    sys.excepthook = _excepthook
    icon = QIcon(_icon_path())
    if not icon.isNull():
        app.setWindowIcon(icon)
    win = MainWindow()
    if not icon.isNull():
        win.setWindowIcon(icon)
    win.show()
    if "--update-failed" in sys.argv[1:]:
        # otomatik güncellemenin kurulumu iptal oldu; kurulum eski programı yeniden açtı
        from PySide6.QtCore import QTimer
        QTimer.singleShot(300, win.report_update_failed)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
