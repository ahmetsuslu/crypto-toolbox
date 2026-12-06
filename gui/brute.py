"""Tam brute-force: girdiyi tüm algoritmalardan, maksimum zincir derinliğiyle
ve panodaki her nesneyi anahtar olarak kullanarak geçirir; sonucu ayrı bir
pencerede tüm detaylarıyla gösterir.

Pencerede CANLI DÖKÜM vardır: hangi algoritma uygulandı, ne elde edildi — satır
satır akar. Yavaşlatma ekranda (zamanlayıcıyla) yapılır; hesaplama hızını ve
arama bütçesini etkilemez.
"""
from __future__ import annotations

from PySide6.QtCore import QThread, Signal, QTimer, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton,
    QApplication, QSplitter, QPlainTextEdit, QGroupBox,
)

from .rich_output import RichOutput
from .flow import FlowDialog


class BruteWorker(QThread):
    progress = Signal(int, int)   # tamamlanan anahtar, toplam
    log = Signal(str)             # canlı döküm satırı
    done = Signal(dict)

    def __init__(self, op, text, keys, depth=20, parent=None):
        super().__init__(parent)
        self.op = op
        self.text = text
        self.keys = keys
        self.depth = depth

    def run(self):
        agg_ranked = {}
        agg_brute = {}
        profile = []
        sweep = []
        total = len(self.keys)
        for i, key in enumerate(self.keys, 1):
            if self.isInterruptionRequested():
                self.log.emit("⏹ İptal edildi.")
                break
            kl = key if key else "(anahtarsız)"
            self.log.emit("")
            self.log.emit(f"━━━ Anahtar {i}/{total}: {kl} ━━━")
            try:
                st = self.op._analyze(self.text, {
                    "depth": self.depth, "intensive": True, "brute": True,
                    "key": key, "top": None,
                    "max_nodes": 40000, "time_budget": 2.5,
                    "progress": self.log.emit})
            except Exception as ex:
                self.log.emit(f"   (hata: {ex})")
                self.progress.emit(i, total)
                continue
            if not profile:
                profile = st.get("profile", [])
            if not sweep:
                sweep = st.get("sweep", [])
            for score, steps in st.get("ranked", []):
                final = steps[-1][2]
                if final not in agg_ranked or score > agg_ranked[final][0]:
                    agg_ranked[final] = (score, steps, key)
            for algo, params, txt in st.get("brute", []):
                if txt not in agg_brute:
                    agg_brute[txt] = (algo, params, key)
            self.progress.emit(i, total)

        ranked = sorted(agg_ranked.values(), key=lambda x: x[0], reverse=True)
        brute = [(algo, params, txt, key) for txt, (algo, params, key) in agg_brute.items()]
        self.log.emit("")
        self.log.emit(f"✔ Tamamlandı — {len(ranked)} olası çözüm, {len(brute)} ham deneme.")
        self.done.emit({
            "profile": profile, "keys": self.keys, "depth": self.depth,
            "ranked": ranked, "brute": brute, "input": self.text, "sweep": sweep,
        })


class BruteForceDialog(QDialog):
    def __init__(self, op, text, keys, depth=20, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Tam Brute-Force")
        self.resize(1060, 760)

        v = QVBoxLayout(self)
        self.status = QLabel("Başlıyor…")
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)   # belirsiz/animasyonlu — akış sürerken çalışıyor hissi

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
        self.output = RichOutput()
        self.output.flow_requested.connect(self._open_flow)
        rv.addWidget(self.output)

        split.addWidget(logbox)
        split.addWidget(resbox)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)

        btns = QHBoxLayout()
        self.copy_btn = QPushButton("Sonuçları kopyala")
        self.close_btn = QPushButton("Kapat")
        self.copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(self.output.toPlainText()))
        self.close_btn.clicked.connect(self.close)
        btns.addStretch()
        btns.addWidget(self.copy_btn)
        btns.addWidget(self.close_btn)

        v.addWidget(self.status)
        v.addWidget(self.bar)
        v.addWidget(split, 1)
        v.addLayout(btns)

        # Canlı döküm kuyruğu + ekrana yavaş akış
        self._logq = []
        self._result = None
        self._flush = QTimer(self)
        self._flush.setInterval(16)   # ~60 Hz tik
        self._flush.timeout.connect(self._drain)
        self._flush.start()

        self.worker = BruteWorker(op, text, keys, depth, self)
        self.worker.progress.connect(self._on_progress)
        self.worker.log.connect(self._logq.append)
        self.worker.done.connect(self._on_done)
        self.worker.start()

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
            r = self._result
            self.output.set_brute_results(r)
            self.bar.setRange(0, 1)
            self.bar.setValue(1)   # animasyon dursun, tamamlandı
            self.status.setText(
                f"Bitti · {len(r['ranked'])} olası çözüm · {len(r['brute'])} ham deneme · "
                f"{len(r['keys'])} anahtar · derinlik {r['depth']}")

    def _open_flow(self, steps, input_text):
        self._flow = FlowDialog(steps, input_text, self)
        self._flow.show()

    def _on_progress(self, d, t):
        self.status.setText(f"Anahtarlar deneniyor…  {d}/{t}  (döküm akıyor…)")

    def _on_done(self, res):
        self._result = res

    def closeEvent(self, e):
        self._flush.stop()
        if self.worker.isRunning():
            self.worker.requestInterruption()
            self.worker.wait(3000)
        super().closeEvent(e)
