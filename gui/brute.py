"""Tam brute-force: girdiyi tüm algoritmalardan, maksimum zincir derinliğiyle
ve panodaki her nesneyi anahtar olarak kullanarak geçirir; sonucu ayrı bir
pencerede tüm detaylarıyla gösterir.

Pencerede CANLI DÖKÜM vardır: hangi algoritma uygulandı, ne elde edildi — satır
satır akar. Yavaşlatma ekranda (zamanlayıcıyla) yapılır; hesaplama hızını ve
arama bütçesini etkilemez.
"""
from __future__ import annotations

import atexit
import time as _time

from PySide6.QtCore import QThread, Signal, QTimer, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QProgressBar, QPushButton,
    QApplication, QSplitter, QPlainTextEdit, QGroupBox, QLineEdit, QCheckBox, QMessageBox,
)

from .rich_output import RichOutput
from .flow import FlowDialog

# Çalışan aramalar. İş parçacığı pencerenin ÇOCUĞU DEĞİLDİR: pencere kapansa/silinse
# bile bitene kadar burada yaşatılır (çalışan QThread yok edilirse Qt tüm süreci öldürür).
_LIVE = set()


def _wait_workers():
    """Uygulama çıkışında: hâlâ çalışan aramaları durdurur ve bitmelerini bekler."""
    for w in list(_LIVE):
        try:
            w.requestInterruption()
            w.wait()
        except Exception:
            pass


atexit.register(_wait_workers)

# Son kullanılan aile seçimi: oturum içinde açılan sonraki pencere aynı seçimle gelir.
_last_families = {}

# Aramanın bitiş nedeni → (döküm satırının başı, durum satırının sonu)
_STOP_TEXT = {
    "done": ("✔ Tamamlandı — ", "tam tarandı"),
    "user": ("⏹ Durduruldu — ", "kullanıcı durdurdu"),
    "nodes": ("⚠ Düğüm güvenlik sınırına ulaşıldı — ", "erken durdu (düğüm güvenlik sınırı)"),
    "time": ("⚠ Süre bütçesi doldu — ", "erken durdu (süre bütçesi)"),
    "error": ("✖ Hata nedeniyle yarıda kaldı — ", "hata nedeniyle yarıda kaldı"),
}


def _stop_reason(res, interrupted):
    """Sonuç sözlüğünden bitiş nedeni: done | user | nodes | time | error.

    `stop_reason` anahtarı yoksa (eski biçim) `truncated` ve durdurma isteğinden çıkarılır.
    """
    reason = res.get("stop_reason")
    if reason in _STOP_TEXT:
        return reason
    if not res.get("truncated"):
        return "done"
    return "user" if interrupted else "nodes"


class BruteWorker(QThread):
    log = Signal(str)             # canlı döküm satırı
    done = Signal(dict)

    def __init__(self, text, keys, depth=4, enabled=None, parent=None):
        super().__init__(parent)
        self.text = text
        self.keys = keys
        self.depth = depth
        self.enabled = enabled
        self._detached = False    # sahibi pencere bıraktı (sinyaller kesildi)
        self.finished.connect(self._release)

    def _release(self):
        _LIVE.discard(self)

    def run(self):
        from core.ops.analysis import unified_brute
        try:
            res = unified_brute(self.text, self.keys, depth=self.depth,
                                emit=self.log.emit,
                                should_stop=self.isInterruptionRequested,
                                enabled=self.enabled)
        except Exception as ex:
            self.log.emit(f"(hata: {ex})")
            res = {"profile": [], "ranked": [], "brute": [], "sweep": [],
                   "input": self.text, "depth": self.depth, "keys": self.keys,
                   "stop_reason": "error"}
        self.log.emit("")
        reason = _stop_reason(res, self.isInterruptionRequested())
        n_other = len(res.get("other") or [])
        self.log.emit(_STOP_TEXT[reason][0]
                      + f"{len(res.get('ranked', []))} olası çözüm"
                      + (f" + {n_other} diğer okunur çıktı" if n_other else "")
                      + " (o ana kadar).")
        self.done.emit(res)


class BruteForceDialog(QDialog):
    def __init__(self, op, text, keys, depth=4, parent=None):
        # `op` kullanılmaz (arama doğrudan unified_brute ile yapılır); çağıranın
        # (op, text, keys, depth, parent) biçimi bozulmasın diye imzada durur.
        super().__init__(parent)
        self.setWindowTitle("Tam Brute-Force")
        self.resize(1060, 820)
        self._text, self._keys, self._depth = text, keys, depth
        self.worker = None
        self._stopping = False    # Durdur'a basıldı, arama henüz dönmedi
        self._flow = None         # tek akış penceresi (yeniden kullanılır)
        self._closing = False     # X / "Kapat" ile açık kapatma sürüyor (Esc sorusu sorulmaz)

        v = QVBoxLayout(self)

        # Denenecek algoritma aileleri — seçilebilir
        from core.ops.analysis import BRUTE_FAMILIES
        selbox = QGroupBox("Denenecek algoritmalar")
        sg = QGridLayout(selbox)
        self._fam_checks = {}
        for i, (fkey, label) in enumerate(BRUTE_FAMILIES):
            cb = QCheckBox(label)
            cb.setChecked(_last_families.get(fkey, True))
            self._fam_checks[fkey] = cb
            sg.addWidget(cb, i // 2, i % 2)
        v.addWidget(selbox)

        self.status = QLabel("Hazır — denenecek algoritmaları seçip ▶ Başlat'a basın.")
        self.bar = QProgressBar()
        self.bar.setRange(0, 1)
        self.bar.setValue(0)

        split = QSplitter(Qt.Vertical)
        mono = QFont("Consolas"); mono.setStyleHint(QFont.Monospace)

        logbox = QGroupBox("Canlı döküm")
        lv = QVBoxLayout(logbox)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFont(mono)
        self.log_view.setMaximumBlockCount(8000)
        lv.addWidget(self.log_view)

        resbox = QGroupBox("Sonuçlar")
        rv = QVBoxLayout(resbox)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Sonuçlarda ara (ör. btc, seed, last) — binlerce aday içinde bul…")
        # Her tuşta tüm listeyi yeniden çizme: yazma durunca (250 ms) bir kez uygula
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(250)
        self._filter_timer.timeout.connect(self._apply_filter)
        self.filter.textChanged.connect(lambda _t: self._filter_timer.start())
        rv.addWidget(self.filter)
        self.output = RichOutput()
        self.output.flow_requested.connect(self._open_flow)
        rv.addWidget(self.output)

        split.addWidget(logbox)
        split.addWidget(resbox)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)

        btns = QHBoxLayout()
        self.start_btn = QPushButton("▶ Başlat / Yeniden çalıştır")
        self.stop_btn = QPushButton("⏹ Durdur")
        self.stop_btn.setEnabled(False)
        self.stop_btn.setToolTip("Aramayı durdurur; o ana kadar bulunanlar gösterilir")
        self.copy_btn = QPushButton("Sonuçları kopyala")
        self.copy_btn.setToolTip("Yalnız görünen sayfayı değil, (filtreyle eşleşen) TÜM adayları panoya kopyalar")
        self.close_btn = QPushButton("Kapat")
        self.start_btn.clicked.connect(self._start_run)
        self.stop_btn.clicked.connect(self._stop)
        self.copy_btn.clicked.connect(self._copy_results)
        self.close_btn.clicked.connect(self.close)
        # Enter yalnız ilk aramayı başlatır: arama başladıktan sonra hiçbir buton varsayılan
        # değildir (yanlışlıkla Enter, dakikalar süren aramanın sonuçlarını silmesin).
        for b in (self.start_btn, self.stop_btn, self.copy_btn, self.close_btn):
            b.setAutoDefault(False)
        self.start_btn.setDefault(True)
        btns.addWidget(self.start_btn)
        btns.addWidget(self.stop_btn)
        btns.addStretch()
        btns.addWidget(self.copy_btn)
        btns.addWidget(self.close_btn)

        v.addWidget(self.status)
        v.addWidget(self.bar)
        v.addWidget(split, 1)
        v.addLayout(btns)

        # Döküm kuyruğu + zamanlayıcılar (Başlat'ta çalışır). Arama kendiliğinden BAŞLAMAZ:
        # aile kutuları yalnız başlangıçta okunduğu için önce seçim yapılır, sonra Başlat.
        self._logq = []
        self._result = None
        self._t0 = _time.monotonic()
        self._flush = QTimer(self)
        self._flush.setInterval(16)
        self._flush.timeout.connect(self._drain)
        self._clock = QTimer(self)
        self._clock.setInterval(500)
        self._clock.timeout.connect(self._tick)

    def _set_families_enabled(self, on):
        for cb in self._fam_checks.values():
            cb.setEnabled(on)

    def _release_worker(self):
        """Aramayı bırakır: sinyallerini keser ve durmasını ister; BEKLEMEZ (arayüz donmaz).

        İş parçacığı bitene kadar _LIVE içinde yaşar; pencere bu arada güvenle silinebilir.
        """
        w = self.worker
        if w is None or w._detached:
            return
        w._detached = True
        for sig in (w.log, w.done):
            try:
                sig.disconnect()
            except Exception:
                pass
        w.requestInterruption()

    def shutdown(self):
        """Çalışan aramayı durdurur ve iş parçacığını pencereden ayırır.

        Pencere hangi yoldan kapanırsa kapansın (X, Kapat, Esc, ana pencerenin kapanması)
        çağrılabilir; yinelenebilir ve istisna atmaz.
        """
        try:
            self._release_worker()
        except Exception:
            pass
        try:
            self._flush.stop()
            self._clock.stop()
            self._filter_timer.stop()
            if self._result is None and self.worker is not None:
                # yarıda kesildi: pencere açık kalırsa yeniden başlatılabilsin
                self._stopping = False
                self.bar.setRange(0, 1)
                self.stop_btn.setEnabled(False)
                self.start_btn.setEnabled(True)
                self._set_families_enabled(True)
                self.status.setText("Durduruldu.")
        except Exception:
            pass    # pencere (C++ nesnesi) çoktan silinmiş olabilir

    def _start_run(self):
        self._release_worker()   # önceki arama sürüyorsa beklemeden bırak (sonucu yok sayılır)
        enabled = {k: cb.isChecked() for k, cb in self._fam_checks.items()}
        _last_families.update(enabled)
        self._logq = []
        self._result = None
        self._stopping = False
        self.log_view.clear()
        self.output.clear()
        self._t0 = _time.monotonic()
        self.bar.setRange(0, 0)
        self.start_btn.setDefault(False)
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self._set_families_enabled(False)    # seçim yalnız başlangıçta okunur; arama sürerken etkisiz
        self.status.setText("Çalışıyor — canlı döküm akıyor…")
        self.worker = BruteWorker(self._text, self._keys, self._depth, enabled)
        _LIVE.add(self.worker)
        self.worker.log.connect(self._logq.append)
        self.worker.done.connect(self._on_done)
        # pencere closeEvent/done görmeden yok edilirse de (ör. üst pencere silinince) arama dursun
        self.destroyed.connect(self.worker.requestInterruption)
        self.worker.start()
        self._flush.start()
        self._clock.start()

    def _drain(self):
        if self._result is not None:
            # arama bitti/durduruldu: kalan dökümü yavaşlatmadan tek seferde bas, sonuçları hemen göster
            if self._logq:
                rest = self._logq[-self.log_view.maximumBlockCount():]   # görünümde zaten bu kadarı kalır
                del self._logq[:]
                self.log_view.appendPlainText("\n".join(rest))
            self._flush.stop()
            self._clock.stop()
            interrupted = self._stopping
            self._stopping = False
            self.stop_btn.setEnabled(False)
            self.start_btn.setEnabled(True)
            self._set_families_enabled(True)
            r = self._result
            self.output.set_brute_results(r, self.filter.text())
            self.bar.setRange(0, 1)
            self.bar.setValue(1)   # animasyon dursun, tamamlandı
            n_other = len(r.get("other") or [])
            self.status.setText(
                f"Bitti · {len(r.get('ranked', []))} olası çözüm"
                + (f" · {n_other} diğer okunur çıktı" if n_other else "")
                + f" · anahtar havuzu {len(r.get('keys', []))} · "
                f"{r.get('depth', '-')} safha · " + _STOP_TEXT[_stop_reason(r, interrupted)][1])
        elif self._logq:
            # küçük birikimde yavaş (okunur), büyük birikimde hızlanarak yetiş
            n = 1 if len(self._logq) < 120 else max(2, len(self._logq) // 60)
            chunk = self._logq[:n]
            del self._logq[:n]
            self.log_view.appendPlainText("\n".join(chunk))

    def _tick(self):
        if self._result is not None:
            self._clock.stop()
            return
        el = int(_time.monotonic() - self._t0)
        if self._stopping:
            self.status.setText(f"Durduruluyor… {el} sn  (o ana kadar bulunanlar gösterilecek)")
        else:
            self.status.setText(f"Çalışıyor — {el} sn · canlı döküm akıyor…  (Durdur ile kesebilirsiniz)")

    def _stop(self):
        if self.worker is not None and self.worker.isRunning():
            self._stopping = True
            self.worker.requestInterruption()
            self.status.setText("Durduruluyor… (o ana kadar bulunanlar gösterilecek)")
            self.stop_btn.setEnabled(False)

    def _apply_filter(self):
        if self._result is not None and not self._flush.isActive():
            self.output.set_brute_results(self._result, self.filter.text())

    def _copy_results(self):
        # Görünüm adayları sayfa sayfa çizer; panoya (etkin filtreyle eşleşen) TÜM adaylar gider.
        # Pano metninde NUL metnin sonu sayılır (ardındaki adaylar yapıştırılmaz) → görünür simge.
        QApplication.clipboard().setText(self.output.brute_plain_text().replace("\x00", "␀"))

    def _open_flow(self, steps, input_text):
        # Tek akış penceresi yeniden kullanılır (kapatılınca yalnız gizlenir): pencereler birikmez
        dlg = self._flow
        try:
            if dlg is not None:
                dlg.set_flow(steps, input_text)
        except RuntimeError:        # C++ nesnesi silinmiş
            dlg = None
        if dlg is None:
            dlg = self._flow = FlowDialog(steps, input_text, self)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _on_done(self, res):
        src = self.sender()
        if src is not None and src is not self.worker:
            return      # bırakılmış eski bir aramanın gecikmiş sonucu
        self._result = res
        self._drain()   # döküm satırları bu sinyalden önce kuyruğa girdi: beklemeden göster

    def keyPressEvent(self, e):
        # Filtre kutusunda Enter bir butonu tetiklemesin: filtreyi beklemeden uygular
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.focusWidget() is self.filter:
            self._filter_timer.stop()
            self._apply_filter()
            return
        super().keyPressEvent(e)

    def _has_work(self):
        """Kapatınca kaybolacak bir şey var mı: tarama sürüyor ya da sonuç gösteriliyor."""
        w = self.worker
        running = w is not None and self._result is None and not w._detached
        return running or self._result is not None

    def reject(self):
        """Esc: önce filtreyi temizler; tarama sürüyor ya da sonuç varsa kapatmadan önce sorar.

        X ve "Kapat" (açık eylem) sormadan kapatır: QDialog.closeEvent de buraya gelir.
        """
        if not self._closing:
            if self.filter.text():
                self.filter.clear()
                self._filter_timer.stop()
                self._apply_filter()
                return
            if self._has_work():
                running = self._result is None
                ans = QMessageBox.question(
                    self, "Tam Brute-Force",
                    ("Tarama sürüyor; pencere kapanırsa arama durdurulur." if running else
                     "Sonuçlar pencereyle birlikte kaybolur; yeniden görmek için arama baştan "
                     "çalıştırılmalıdır.") + "\n\nPencere kapatılsın mı?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if ans != QMessageBox.Yes:
                    return
        super().reject()

    def done(self, r):
        # Esc → reject() → done() yolunda closeEvent ÇAĞRILMAZ; X/Kapat da buradan geçer
        self.shutdown()
        super().done(r)

    def closeEvent(self, e):
        self.shutdown()
        self._closing = True
        try:
            super().closeEvent(e)
        finally:
            self._closing = False
