"""Reçete / İşlem ağacı: araçları sırayla zincirle.

Girdi → 1. adım → 2. adım → … → çıktı. Her adımın kendi parametreleri vardır;
bir adımın çıktısı bir sonrakinin girdisi olur. Adımlar eklenir, çıkarılır,
yukarı/aşağı taşınır; her adımın ara sonucu ve nihai sonuç görünür.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
    QPlainTextEdit, QScrollArea, QFrame, QGroupBox, QCheckBox, QApplication,
    QInputDialog,
)

from .param_panel import ParamPanel


class RecipeStep(QFrame):
    removed = Signal(object)
    move_up = Signal(object)
    move_down = Signal(object)
    changed = Signal()

    def __init__(self, op, index=0, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.StyledPanel)
        self.op = op
        mono = QFont("Consolas"); mono.setStyleHint(QFont.Monospace)

        v = QVBoxLayout(self)
        v.setContentsMargins(6, 4, 6, 6)
        hdr = QHBoxLayout()
        self.title = QLabel(f"<b>{index}. {op.name}</b>")
        up = QPushButton("↑"); down = QPushButton("↓"); rm = QPushButton("✕")
        for b in (up, down, rm):
            b.setMaximumWidth(30); b.setMaximumHeight(22)
        up.clicked.connect(lambda: self.move_up.emit(self))
        down.clicked.connect(lambda: self.move_down.emit(self))
        rm.clicked.connect(lambda: self.removed.emit(self))
        hdr.addWidget(self.title); hdr.addStretch()
        hdr.addWidget(up); hdr.addWidget(down); hdr.addWidget(rm)
        v.addLayout(hdr)

        self.params = ParamPanel()
        self.params.build(op)
        self.params.changed.connect(self.changed)
        v.addWidget(self.params)

        self.result = QLineEdit()
        self.result.setReadOnly(True)
        self.result.setFont(mono)
        self.result.setPlaceholderText("(ara sonuç)")
        v.addWidget(self.result)

    def set_index(self, i):
        self.title.setText(f"<b>{i}. {self.op.name}</b>")

    def values(self):
        return self.params.values()

    def set_result(self, txt, ok=True):
        self.result.setText(txt.replace("\n", "⏎"))
        self.result.setStyleSheet("" if ok else "color:#d9534f;")
        self.result.setToolTip(txt if ok else "")


class RecipeDialog(QDialog):
    #: nihai sonucu panoya göndermek için (metin)
    send_to_pin = Signal(str)

    def __init__(self, registry, initial_input="", parent=None):
        super().__init__(parent)
        self.registry = registry
        self.setWindowTitle("Reçete / İşlem ağacı")
        self.resize(820, 780)
        self.steps: list[RecipeStep] = []
        mono = QFont("Consolas"); mono.setStyleHint(QFont.Monospace)

        v = QVBoxLayout(self)

        in_box = QGroupBox("Girdi")
        il = QVBoxLayout(in_box)
        self.input = QPlainTextEdit()
        self.input.setFont(mono)
        self.input.setFixedHeight(90)
        self.input.setPlainText(initial_input)
        self.input.textChanged.connect(self._maybe_run)
        il.addWidget(self.input)
        v.addWidget(in_box)

        bar = QHBoxLayout()
        add = QPushButton("+ Adım ekle")
        add.clicked.connect(self._pick_and_add)
        self.live = QCheckBox("Canlı")
        self.live.setChecked(True)
        run = QPushButton("▶ Çalıştır")
        run.clicked.connect(self._run)
        clear = QPushButton("Adımları temizle")
        clear.clicked.connect(self._clear_steps)
        bar.addWidget(add); bar.addWidget(run); bar.addWidget(self.live)
        bar.addStretch(); bar.addWidget(clear)
        v.addLayout(bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.container = QWidget()
        self.vbox = QVBoxLayout(self.container)
        self.vbox.setContentsMargins(2, 2, 2, 2)
        self.vbox.addStretch()
        self.scroll.setWidget(self.container)
        v.addWidget(self.scroll, 1)

        out_box = QGroupBox("Nihai çıktı")
        ol = QVBoxLayout(out_box)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setFont(mono)
        self.output.setFixedHeight(120)
        ol.addWidget(self.output)
        v.addWidget(out_box)

        btns = QHBoxLayout()
        self.copy_btn = QPushButton("Çıktıyı kopyala")
        self.pin_btn = QPushButton("↦ Panoya")
        close = QPushButton("Kapat")
        self.copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(self.output.toPlainText()))
        self.pin_btn.clicked.connect(lambda: self.send_to_pin.emit(self.output.toPlainText()))
        close.clicked.connect(self.accept)
        btns.addStretch(); btns.addWidget(self.pin_btn); btns.addWidget(self.copy_btn); btns.addWidget(close)
        v.addLayout(btns)

    # ------------------------------------------------------------- adım yönetimi
    def _pick_and_add(self):
        names = [o.name for o in self.registry.all()]
        name, ok = QInputDialog.getItem(self, "Adım ekle", "Araç (yazarak filtreleyin):", names, 0, True)
        if ok and name in names:
            self.add_step(self.registry.get(name))

    def add_step(self, op):
        step = RecipeStep(op, len(self.steps) + 1)
        step.removed.connect(self._remove)
        step.move_up.connect(self._move_up)
        step.move_down.connect(self._move_down)
        step.changed.connect(self._maybe_run)
        self.steps.append(step)
        self.vbox.insertWidget(self.vbox.count() - 1, step)
        self._maybe_run()

    def _remove(self, step):
        if step in self.steps:
            self.steps.remove(step)
            step.setParent(None)
            step.deleteLater()
            self._renumber()
            self._maybe_run()

    def _move_up(self, step):
        i = self.steps.index(step)
        if i > 0:
            self.steps[i - 1], self.steps[i] = self.steps[i], self.steps[i - 1]
            self._reorder()

    def _move_down(self, step):
        i = self.steps.index(step)
        if i < len(self.steps) - 1:
            self.steps[i + 1], self.steps[i] = self.steps[i], self.steps[i + 1]
            self._reorder()

    def _reorder(self):
        for s in self.steps:
            self.vbox.removeWidget(s)
        for idx, s in enumerate(self.steps, 1):
            self.vbox.insertWidget(self.vbox.count() - 1, s)
            s.set_index(idx)
        self._maybe_run()

    def _renumber(self):
        for idx, s in enumerate(self.steps, 1):
            s.set_index(idx)

    def _clear_steps(self):
        for s in list(self.steps):
            s.setParent(None); s.deleteLater()
        self.steps.clear()
        self.output.clear()

    # ------------------------------------------------------------- çalıştırma
    def _maybe_run(self):
        if self.live.isChecked():
            self._run()

    def _run(self):
        text = self.input.toPlainText()
        ok = True
        for step in self.steps:
            try:
                text = step.op.run(text, step.values())
                step.set_result(text, True)
            except Exception as e:
                step.set_result(f"[HATA] {type(e).__name__}: {e}", False)
                ok = False
                break
        self.output.setPlainText(text if ok else "(zincir bir adımda hata verdi — kırmızı adıma bakın)")
