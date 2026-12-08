"""Spiral kodlama görselleştirici.

Metnin ızgaradaki yerleşimini bir tabloda gösterir ve spiral okuma
yolunu renk gradyanıyla (koyu = ilk okunan, açık = son okunan) işaretler.
Üstteki seçiciyle saat yönü (⟳) ve saat tersi (⟲) görünümü arasında geçilir.
Altta iki okunuş da düz metin olarak görünür:
  • Satır-majör (ızgaraya yazıldığı gibi)
  • Spiral sıra (seçili yöne göre)
Encode: satır-majör = girdi, spiral = çıktı.
Decode: girdi SPİRAL sıradadır; karakterler spiral yol boyunca hücrelere yerleştirilir,
satır-majör okunuş = çıktı (aracın Decode sonucu), spiral = girdi.
"""
from __future__ import annotations

import math

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QColor, QBrush
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QTableWidget, QTableWidgetItem,
    QPlainTextEdit, QPushButton, QApplication, QHeaderView, QGroupBox, QComboBox,
)

from core.ops.transform import _spiral_coords
from . import theme

_CW = "Saat yönü (⟳)"
_CCW = "Saat tersi (⟲)"

# VERİ RENKLERİ (temadan bağımsız; zemin ve yazı birlikte verilir, her temada okunur):
# dolu hücrenin yazısı (zemini spiral sırası gradyanıdır) ve lejant örnekleri.
_CELL_TEXT = "#111111"
_LEGEND = ("Renk = spiral okuma sırası: "
           "<span style='background:#c0392b;color:#fff'>&nbsp;ilk&nbsp;</span> → "
           "<span style='background:#ecf0f1;color:#111'>&nbsp;orta&nbsp;</span> → "
           "<span style='background:#2471a3;color:#fff'>&nbsp;son&nbsp;</span>"
           " &nbsp;(hücre ipucunda sıra no)")


class SpiralView(QDialog):
    def __init__(self, text, values, parent=None):
        super().__init__(parent)
        self.setWindowTitle("🌀 Spiral görünüm")
        self.resize(760, 800)
        self._text = text
        self._direction = values.get("direction", "Decode")

        mono = QFont("Consolas"); mono.setStyleHint(QFont.Monospace)
        n = len(text)
        self._cols = int(values.get("cols", 0) or 0) or (max(1, int(round(math.sqrt(n)))) if n else 1)
        self._rows = (-(-n // self._cols)) if n else 0
        pad = (values.get("pad") or "")[:1]
        self._full = text + (pad * (self._rows * self._cols - n) if pad else "")
        self._pad_n = len(self._full) - n

        v = QVBoxLayout(self)

        top = QHBoxLayout()
        self.info = QLabel()
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        top.addWidget(self.info, 1)
        top.addWidget(QLabel("Yön:"))
        self.spin_pick = QComboBox()
        self.spin_pick.addItems([_CW, _CCW])
        # aracın mevcut yönünü varsayılan seç
        if str(values.get("spin", "")).startswith("Saat tersi"):
            self.spin_pick.setCurrentText(_CCW)
        self.spin_pick.currentTextChanged.connect(self._render)
        top.addWidget(self.spin_pick)
        v.addLayout(top)

        legend = QLabel(_LEGEND)
        v.addWidget(legend)

        self.table = QTableWidget(self._rows, self._cols)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        v.addWidget(self.table, 1)

        reads = QHBoxLayout()
        self.rm_box = QGroupBox()
        rml = QVBoxLayout(self.rm_box)
        self.rm = QPlainTextEdit(); self.rm.setReadOnly(True); self.rm.setFont(mono)
        self.rm.setFixedHeight(90); rml.addWidget(self.rm)
        self.sp_box = QGroupBox()
        spl = QVBoxLayout(self.sp_box)
        self.sp = QPlainTextEdit(); self.sp.setReadOnly(True); self.sp.setFont(mono)
        self.sp.setFixedHeight(90); spl.addWidget(self.sp)
        reads.addWidget(self.rm_box); reads.addWidget(self.sp_box)
        v.addLayout(reads)

        btns = QHBoxLayout()
        cp_rm = QPushButton("Satır-majörü kopyala")
        cp_rm.clicked.connect(lambda: QApplication.clipboard().setText(self.rm.toPlainText()))
        cp_sp = QPushButton("Spirali kopyala")
        cp_sp.clicked.connect(lambda: QApplication.clipboard().setText(self.sp.toPlainText()))
        close = QPushButton("Kapat"); close.clicked.connect(self.accept)
        for b in (cp_rm, cp_sp, close):
            b.setAutoDefault(False)     # Enter hiçbir düğmeyi kendiliğinden tetiklemez
        btns.addWidget(cp_rm); btns.addWidget(cp_sp); btns.addStretch(); btns.addWidget(close)
        v.addLayout(btns)

        self._render(self.spin_pick.currentText())
        # boş hücre zemini temadan: renk düzeni değişince ızgara yeniden boyanır
        theme.notifier().changed.connect(self._on_theme)

    def _on_theme(self):
        self._render(self.spin_pick.currentText())

    def _render(self, spin):
        clockwise = not str(spin).startswith("Saat tersi")
        rows, cols, full = self._rows, self._cols, self._full
        m = len(full)
        n = len(self._text)

        coords = _spiral_coords(rows, cols, clockwise) if rows and cols else []
        filled_spiral = [(r, c) for (r, c) in coords if r * cols + c < m]
        spiral_order = {rc: i for i, rc in enumerate(filled_spiral)}
        total = max(1, len(filled_spiral))

        enc = (self._direction == "Encode")
        if enc:
            # girdi ızgaraya satır-majör yazılır, spiral sırayla okunur
            cell = {(i // cols, i % cols): full[i] for i in range(m)}
        else:
            # Decode: girdi spiral sıradadır → spiral yol boyunca yerleştirilir (araçla aynı)
            cell = {rc: full[i] for i, rc in enumerate(filled_spiral)}
        rowmajor_text = "".join(cell[(i // cols, i % cols)] for i in range(m))
        spiral_text = "".join(cell[rc] for rc in filled_spiral)

        self.info.setText(
            f"<b>{rows}×{cols} ızgara</b> · {n} karakter"
            + (f" · {self._pad_n} dolgu" if self._pad_n else "")
            + f" · yön: <b>{self._direction}</b>")

        gf = QFont("Consolas"); gf.setStyleHint(QFont.Monospace); gf.setPointSize(gf.pointSize() + 2)
        for r in range(rows):
            for c in range(cols):
                idx = r * cols + c
                it = QTableWidgetItem()
                it.setTextAlignment(Qt.AlignCenter)
                it.setFont(gf)
                if idx < m:
                    ch = cell[(r, c)]
                    disp = {" ": "␣", "\n": "⏎", "\t": "⇥"}.get(ch, ch)
                    it.setText(disp)
                    si = spiral_order.get((r, c))
                    t = (si / (total - 1)) if total > 1 and si is not None else 0.0
                    it.setBackground(QBrush(QColor.fromHsvF(0.0 + t * 0.62, 0.45, 1.0)))
                    it.setForeground(QBrush(QColor(_CELL_TEXT)))
                    it.setToolTip(f"satır {r}, sütun {c}\nsatır-majör #{idx}\nspiral okuma #{si}")
                else:
                    it.setBackground(QBrush(theme.color("readonly_bg")))
                    it.setToolTip(f"satır {r}, sütun {c} (boş)")
                self.table.setItem(r, c, it)
        for c in range(cols):
            self.table.setColumnWidth(c, 30)
        for r in range(rows):
            self.table.setRowHeight(r, 28)

        self.rm_box.setTitle("Satır-majör (ızgaraya yazıldığı gibi)"
                             + (" — ENCODE girdisi" if enc else " — DECODE çıktısı"))
        self.sp_box.setTitle(f"Spiral sıra ({spin})"
                             + (" — ENCODE çıktısı" if enc else " — DECODE girdisi"))
        self.rm.setPlainText(rowmajor_text)
        self.sp.setPlainText(spiral_text)
