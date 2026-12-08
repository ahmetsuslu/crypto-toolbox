"""Bir adayın tüm akışını (adım adım) gösteren pencere.

Bir sonuca tıklanınca açılır: girdiden başlayarak her adımda hangi algoritmanın
hangi parametreyle uygulandığı ve o adımın tam sonucu gösterilir (kısaltma yok).
Pencere yeniden kullanılabilir: set_flow() var olan pencereyi yeni akışla doldurur.
"""
from __future__ import annotations

from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPlainTextEdit, QPushButton, QApplication,
)


class FlowDialog(QDialog):
    def __init__(self, steps, input_text="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Çözüm akışı")
        self.resize(820, 560)
        self._steps = []
        v = QVBoxLayout(self)

        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setFont(mono)
        v.addWidget(self.view, 1)

        btns = QHBoxLayout()
        copy = QPushButton("Nihai sonucu kopyala")
        copyall = QPushButton("Tüm akışı kopyala")
        close = QPushButton("Kapat")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.final_text()))
        copyall.clicked.connect(lambda: QApplication.clipboard().setText(self.view.toPlainText()))
        close.clicked.connect(self.accept)
        for b in (copy, copyall, close):
            b.setAutoDefault(False)     # Enter hiçbir düğmeyi kendiliğinden tetiklemez
        btns.addStretch()
        btns.addWidget(copy)
        btns.addWidget(copyall)
        btns.addWidget(close)
        v.addLayout(btns)

        self.set_flow(steps, input_text)

    def final_text(self) -> str:
        """Gösterilen akışın nihai sonucu (akış boşsa boş metin)."""
        return self._steps[-1][2] if self._steps else ""

    def set_flow(self, steps, input_text=""):
        """Pencereyi verilen akışla (yeniden) doldurur; açık pencere yeniden kullanılabilir."""
        self._steps = list(steps or [])
        lines = [f"Tam akış — {len(self._steps)} adım", ""]
        if input_text:
            lines.append("GİRDİ:")
            lines.append("  " + input_text.replace("\n", "⏎"))
            lines.append("")
        for i, (algo, params, res) in enumerate(self._steps, 1):
            pstr = f"  [{params}]" if params and params != "—" else ""
            lines.append(f"ADIM {i} — {algo}{pstr}")
            lines.append("  ↳ " + res.replace("\n", "⏎"))
            lines.append("")
        lines.append("NİHAİ SONUÇ:")
        lines.append("  " + self.final_text().replace("\n", "⏎"))
        self.view.setPlainText("\n".join(lines))
