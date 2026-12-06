"""Spiral kodlama görselleştirici.

Metnin ızgaraya satır-satır yerleşimini bir tabloda gösterir ve spiral okuma
yolunu renk gradyanıyla (koyu = ilk okunan, açık = son okunan) işaretler.
Altta iki okunuş da düz metin olarak görünür:
  • Satır-majör (ızgaraya yazıldığı gibi)
  • Spiral sıra (saat yönü, sol-üstten)
Encode: satır-majör = girdi, spiral = çıktı.  Decode: tam tersi.
"""
from __future__ import annotations

import math

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QColor, QBrush
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QTableWidget, QTableWidgetItem,
    QPlainTextEdit, QPushButton, QApplication, QHeaderView, QGroupBox,
)

from core.ops.transform import _spiral_coords


class SpiralView(QDialog):
    def __init__(self, text, values, parent=None):
        super().__init__(parent)
        self.setWindowTitle("🌀 Spiral görünüm")
        self.resize(760, 760)
        mono = QFont("Consolas"); mono.setStyleHint(QFont.Monospace)

        direction = values.get("direction", "Decode")
        n = len(text)
        cols = int(values.get("cols", 0) or 0) or max(1, int(round(math.sqrt(n)))) if n else 1
        rows = (-(-n // cols)) if n else 0
        pad = (values.get("pad") or "")[:1]
        full = text + (pad * (rows * cols - n) if pad else "")
        m = len(full)

        coords = _spiral_coords(rows, cols) if rows and cols else []
        filled_spiral = [(r, c) for (r, c) in coords if r * cols + c < m]
        spiral_order = {rc: i for i, rc in enumerate(filled_spiral)}
        total = max(1, len(filled_spiral))

        rowmajor_text = full[:m]
        spiral_text = "".join(full[r * cols + c] for r, c in filled_spiral)

        v = QVBoxLayout(self)

        info = QLabel(
            f"<b>{rows}×{cols} ızgara</b> · {n} karakter"
            + (f" · '{pad}' ile {m - n} dolgu" if pad and m > n else "")
            + f" · yön: <b>{direction}</b>")
        info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(info)

        legend = QLabel("Renk = spiral okuma sırası: "
                        "<span style='background:#c0392b;color:#fff'>&nbsp;ilk&nbsp;</span> → "
                        "<span style='background:#ecf0f1'>&nbsp;orta&nbsp;</span> → "
                        "<span style='background:#2471a3;color:#fff'>&nbsp;son&nbsp;</span>"
                        " &nbsp;(hücre ipucunda sıra no)")
        v.addWidget(legend)

        # --- ızgara tablosu ---
        self.table = QTableWidget(rows, cols)
        self.table.horizontalHeader().setVisible(True)
        self.table.verticalHeader().setVisible(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        gf = QFont("Consolas"); gf.setStyleHint(QFont.Monospace); gf.setPointSize(gf.pointSize() + 2)
        for r in range(rows):
            for c in range(cols):
                idx = r * cols + c
                it = QTableWidgetItem()
                it.setTextAlignment(Qt.AlignCenter)
                it.setFont(gf)
                if idx < m:
                    ch = full[idx]
                    disp = {" ": "␣", "\n": "⏎", "\t": "⇥"}.get(ch, ch)
                    it.setText(disp)
                    si = spiral_order.get((r, c))
                    # spiral sırasına göre kırmızı→gri→mavi gradyan
                    t = (si / (total - 1)) if total > 1 and si is not None else 0.0
                    hue = (0.0 + t * 0.62)          # 0=kırmızı … 0.62≈mavi
                    col = QColor.fromHsvF(hue, 0.45, 1.0)
                    it.setBackground(QBrush(col))
                    it.setForeground(QBrush(QColor("#111")))
                    it.setToolTip(f"satır {r}, sütun {c}\nsatır-majör #{idx}\nspiral okuma #{si}")
                else:
                    it.setBackground(QBrush(QColor("#f4f4f4")))
                    it.setToolTip(f"satır {r}, sütun {c} (boş)")
                self.table.setItem(r, c, it)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        for c in range(cols):
            self.table.setColumnWidth(c, 30)
        for r in range(rows):
            self.table.setRowHeight(r, 28)
        v.addWidget(self.table, 1)

        # --- iki okunuş ---
        reads = QHBoxLayout()
        rm_box = QGroupBox("Satır-majör (ızgaraya yazıldığı gibi)"
                           + (" — ENCODE girdisi" if direction == "Encode" else " — DECODE çıktısı"))
        rml = QVBoxLayout(rm_box)
        self.rm = QPlainTextEdit(rowmajor_text); self.rm.setReadOnly(True); self.rm.setFont(mono)
        self.rm.setFixedHeight(90)
        rml.addWidget(self.rm)
        sp_box = QGroupBox("Spiral sıra (saat yönü, sol-üstten)"
                           + (" — ENCODE çıktısı" if direction == "Encode" else " — DECODE girdisi"))
        spl = QVBoxLayout(sp_box)
        self.sp = QPlainTextEdit(spiral_text); self.sp.setReadOnly(True); self.sp.setFont(mono)
        self.sp.setFixedHeight(90)
        spl.addWidget(self.sp)
        reads.addWidget(rm_box); reads.addWidget(sp_box)
        v.addLayout(reads)

        # --- butonlar ---
        btns = QHBoxLayout()
        cp_rm = QPushButton("Satır-majörü kopyala")
        cp_rm.clicked.connect(lambda: QApplication.clipboard().setText(rowmajor_text))
        cp_sp = QPushButton("Spirali kopyala")
        cp_sp.clicked.connect(lambda: QApplication.clipboard().setText(spiral_text))
        close = QPushButton("Kapat"); close.clicked.connect(self.accept)
        btns.addWidget(cp_rm); btns.addWidget(cp_sp); btns.addStretch(); btns.addWidget(close)
        v.addLayout(btns)
