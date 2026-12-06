"""Bir adayın tüm akışını (adım adım) gösteren pencere.

Bir sonuca tıklanınca açılır: girdiden başlayarak her adımda hangi algoritmanın
hangi parametreyle uygulandığı ve o adımın tam sonucu gösterilir (kısaltma yok).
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
        v = QVBoxLayout(self)

        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setFont(mono)
        v.addWidget(self.view, 1)

        lines = [f"Tam akış — {len(steps)} adım", ""]
        if input_text:
            lines.append("GİRDİ:")
            lines.append("  " + input_text.replace("\n", "⏎"))
            lines.append("")
        for i, (algo, params, res) in enumerate(steps, 1):
            pstr = f"  [{params}]" if params and params != "—" else ""
            lines.append(f"ADIM {i} — {algo}{pstr}")
            lines.append("  ↳ " + res.replace("\n", "⏎"))
            lines.append("")
        lines.append("NİHAİ SONUÇ:")
        lines.append("  " + (steps[-1][2].replace("\n", "⏎") if steps else ""))
        self.view.setPlainText("\n".join(lines))

        btns = QHBoxLayout()
        copy = QPushButton("Nihai sonucu kopyala")
        copyall = QPushButton("Tüm akışı kopyala")
        close = QPushButton("Kapat")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(steps[-1][2] if steps else ""))
        copyall.clicked.connect(lambda: QApplication.clipboard().setText(self.view.toPlainText()))
        close.clicked.connect(self.accept)
        btns.addStretch()
        btns.addWidget(copy)
        btns.addWidget(copyall)
        btns.addWidget(close)
        v.addLayout(btns)
