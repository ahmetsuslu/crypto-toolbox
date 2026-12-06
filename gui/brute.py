"""Tam brute-force: girdiyi tüm algoritmalardan, maksimum zincir derinliğiyle
ve panodaki her nesneyi anahtar olarak kullanarak geçirir; sonucu ayrı bir
pencerede tüm detaylarıyla gösterir.

Pencerede CANLI DÖKÜM vardır: hangi algoritma uygulandı, ne elde edildi — satır
satır akar. Yavaşlatma ekranda (zamanlayıcıyla) yapılır; hesaplama hızını ve
arama bütçesini etkilemez.
"""
from __future__ import annotations

import time as _time

from PySide6.QtCore import QThread, Signal, QTimer, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QProgressBar, QPushButton,
    QApplication, QSplitter, QPlainTextEdit, QGroupBox, QLineEdit, QCheckBox,
)

from .rich_output import RichOutput
from .flow import FlowDialog


class BruteWorker(QThread):
    progress = Signal(int, int)   # tamamlanan anahtar, toplam
    log = Signal(str)             # canlı döküm satırı
    done = Signal(dict)

    def __init__(self, op, text, keys, depth=20, enabled=None, parent=None):
        super().__init__(parent)
        self.op = op
        self.text = text
        self.keys = keys
        self.depth = depth
        self.enabled = enabled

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
                   "input": self.text, "depth": self.depth, "keys": self.keys}
        self.log.emit("")
        stopped = self.isInterruptionRequested()
        self.log.emit(("⏹ Durduruldu — " if stopped else "✔ Tamamlandı — ")
                      + f"{len(res.get('ranked', []))} olası çözüm (o ana kadar).")
        self.done.emit(res)


class BruteForceDialog(QDialog):
    def __init__(self, op, text, keys, depth=4, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Tam Brute-Force")
        self.resize(1060, 820)
        self._op, self._text, self._keys, self._depth = op, text, keys, depth
        self.worker = None

        v = QVBoxLayout(self)

        # Denenecek algoritma aileleri — seçilebilir
        from core.ops.analysis import BRUTE_FAMILIES
        selbox = QGroupBox("Denenecek algoritmalar")
        sg = QGridLayout(selbox)
        self._fam_checks = {}
        for i, (fkey, label) in enumerate(BRUTE_FAMILIES):
            cb = QCheckBox(label)
            cb.setChecked(True)
            self._fam_checks[fkey] = cb
            sg.addWidget(cb, i // 2, i % 2)
        v.addWidget(selbox)

        self.status = QLabel("Hazır.")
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
        self.filter.textChanged.connect(self._apply_filter)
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
        self.close_btn = QPushButton("Kapat")
        self.start_btn.clicked.connect(self._start_run)
        self.stop_btn.clicked.connect(self._stop)
        self.copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(self.output.toPlainText()))
        self.close_btn.clicked.connect(self.close)
        btns.addWidget(self.start_btn)
        btns.addWidget(self.stop_btn)
        btns.addStretch()
        btns.addWidget(self.copy_btn)
        btns.addWidget(self.close_btn)

        v.addWidget(self.status)
        v.addWidget(self.bar)
        v.addWidget(split, 1)
        v.addLayout(btns)

        # Döküm kuyruğu + zamanlayıcılar (Başlat'ta çalışır)
        self._logq = []
        self._result = None
        self._t0 = _time.monotonic()
        self._flush = QTimer(self)
        self._flush.setInterval(16)
        self._flush.timeout.connect(self._drain)
        self._clock = QTimer(self)
        self._clock.setInterval(500)
        self._clock.timeout.connect(self._tick)
        self._start_run()   # açılışta otomatik başla (tümü seçili)

    def _start_run(self):
        if self.worker is not None and self.worker.isRunning():
            self.worker.requestInterruption()
            self.worker.wait(3000)
        enabled = {k: cb.isChecked() for k, cb in self._fam_checks.items()}
        self._logq = []
        self._result = None
        self.log_view.clear()
        self.output.clear()
        self._t0 = _time.monotonic()
        self.bar.setRange(0, 0)
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.status.setText("Çalışıyor — canlı döküm akıyor…")
        self.worker = BruteWorker(self._op, self._text, self._keys, self._depth, enabled, self)
        self.worker.log.connect(self._logq.append)
        self.worker.done.connect(self._on_done)
        self.worker.start()
        self._flush.start()
        self._clock.start()

    def _drain(self):
        if self._logq:
            # küçük birikimde yavaş (okunur), büyük birikimde hızlanarak yetiş
            n = 1 if len(self._logq) < 120 else max(2, len(self._logq) // 60)
            chunk = self._logq[:n]
            del self._logq[:n]
            self.log_view.appendPlainText("\n".join(chunk))
        elif self._result is not None:
            # döküm bitti, sonuçları göster
            self._flush.stop()
            self._clock.stop()
            self.stop_btn.setEnabled(False)
            self.start_btn.setEnabled(True)
            r = self._result
            self.output.set_brute_results(r, self.filter.text())
            self.bar.setRange(0, 1)
            self.bar.setValue(1)   # animasyon dursun, tamamlandı
            self.status.setText(
                f"Bitti · {len(r['ranked'])} olası çözüm · anahtar havuzu {len(r['keys'])} · "
                f"{r['depth']} safha" + (" · erken durdu (bellek sınırı/Durdur)" if r.get('truncated') else " · tam tarandı"))

    def _tick(self):
        if self._result is None:
            el = int(_time.monotonic() - self._t0)
            self.status.setText(f"Çalışıyor — {el} sn · canlı döküm akıyor…  (Durdur ile kesebilirsiniz)")
        else:
            self._clock.stop()

    def _stop(self):
        if self.worker is not None and self.worker.isRunning():
            self.worker.requestInterruption()
            self.status.setText("Durduruluyor… (o ana kadar bulunanlar gösterilecek)")
            self.stop_btn.setEnabled(False)

    def _apply_filter(self):
        if self._result is not None and not self._flush.isActive():
            self.output.set_brute_results(self._result, self.filter.text())

    def _open_flow(self, steps, input_text):
        self._flow = FlowDialog(steps, input_text, self)
        self._flow.show()

    def _on_progress(self, d, t):
        self.status.setText(f"Anahtarlar deneniyor…  {d}/{t}  (döküm akıyor…)")

    def _on_done(self, res):
        self._result = res

    def closeEvent(self, e):
        self._flush.stop()
        self._clock.stop()
        if self.worker is not None and self.worker.isRunning():
            self.worker.requestInterruption()
            self.worker.wait(3000)
        super().closeEvent(e)
