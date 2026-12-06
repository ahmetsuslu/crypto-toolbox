"""Tam brute-force: girdiyi tüm algoritmalardan, maksimum zincir derinliğiyle
ve panodaki her nesneyi anahtar olarak kullanarak geçirir; sonucu ayrı bir
pencerede tüm detaylarıyla gösterir.

Ağır hesaplama bir arka plan thread'inde (BruteWorker) yapılır; UI donmaz.
"""
from __future__ import annotations

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton,
    QApplication,
)

from .rich_output import RichOutput
from .flow import FlowDialog


class BruteWorker(QThread):
    progress = Signal(int, int)   # tamamlanan, toplam
    done = Signal(dict)

    def __init__(self, op, text, keys, depth=5, parent=None):
        super().__init__(parent)
        self.op = op
        self.text = text
        self.keys = keys
        self.depth = depth

    def run(self):
        agg_ranked = {}   # nihai_metin -> (skor, steps, key)
        agg_brute = {}    # metin -> (algo, params, key)
        profile = []
        sweep = []
        total = len(self.keys)
        for i, key in enumerate(self.keys, 1):
            if self.isInterruptionRequested():
                break
            try:
                st = self.op._analyze(self.text, {
                    "depth": self.depth, "intensive": True, "brute": True,
                    "key": key, "top": None,
                    "max_nodes": 40000, "time_budget": 2.5})
            except Exception:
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
        self.done.emit({
            "profile": profile, "keys": self.keys, "depth": self.depth,
            "ranked": ranked, "brute": brute, "input": self.text, "sweep": sweep,
        })


class BruteForceDialog(QDialog):
    def __init__(self, op, text, keys, depth=5, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Tam Brute-Force Sonuçları")
        self.resize(1040, 720)

        v = QVBoxLayout(self)
        self.status = QLabel("Hazırlanıyor…")
        self.bar = QProgressBar()
        self.bar.setRange(0, max(1, len(keys)))
        self.output = RichOutput()
        self.output.flow_requested.connect(self._open_flow)

        btns = QHBoxLayout()
        self.copy_btn = QPushButton("Panoya kopyala")
        self.close_btn = QPushButton("Kapat")
        self.copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(self.output.toPlainText()))
        self.close_btn.clicked.connect(self.accept)
        btns.addStretch()
        btns.addWidget(self.copy_btn)
        btns.addWidget(self.close_btn)

        v.addWidget(self.status)
        v.addWidget(self.bar)
        v.addWidget(self.output, 1)
        v.addLayout(btns)

        self.worker = BruteWorker(op, text, keys, depth, self)
        self.worker.progress.connect(self._on_progress)
        self.worker.done.connect(self._on_done)
        self.worker.start()

    def _open_flow(self, steps, input_text):
        self._flow = FlowDialog(steps, input_text, self)
        self._flow.show()

    def _on_progress(self, d, t):
        self.status.setText(f"Anahtarlar deneniyor…  {d}/{t}")
        self.bar.setValue(d)

    def _on_done(self, res):
        n_rank, n_brute, n_keys = len(res["ranked"]), len(res["brute"]), len(res["keys"])
        self.status.setText(
            f"Bitti · {n_rank} olası çözüm · {n_brute} ham deneme · {n_keys} anahtar · derinlik {res['depth']}")
        self.bar.setValue(self.bar.maximum())
        self.output.set_brute_results(res)

    def closeEvent(self, e):
        if self.worker.isRunning():
            self.worker.requestInterruption()
            self.worker.wait(3000)
        super().closeEvent(e)
