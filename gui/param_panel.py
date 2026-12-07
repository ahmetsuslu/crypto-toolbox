"""Seçili aracın parametrelerine göre form widget'larını dinamik üreten panel."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QFormLayout, QLineEdit, QSpinBox, QDoubleSpinBox,
    QCheckBox, QComboBox, QPlainTextEdit, QLabel,
)
from PySide6.QtCore import Signal

from core.operation import Operation, Param


class ParamPanel(QWidget):
    """Bir Operation verildiğinde parametre girişlerini çizer ve değerlerini toplar."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._form = QFormLayout(self)
        self._form.setContentsMargins(8, 8, 8, 8)
        self._widgets: dict[str, tuple[Param, QWidget]] = {}
        self._placeholder = QLabel("Soldan bir araç seçin.")
        self._placeholder.setStyleSheet("color: #888;")
        self._form.addRow(self._placeholder)

    def _clear(self):
        while self._form.count():
            item = self._form.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self._widgets.clear()

    def build(self, op: Operation):
        self._clear()
        params = op.params()
        if not params:
            self._form.addRow(QLabel("Bu araç için parametre yok."))
            return
        for prm in params:
            w = self._make_widget(prm)
            self._widgets[prm.name] = (prm, w)
            label = prm.label + ("  ⓘ" if prm.help else "")
            self._form.addRow(label, w)
            if prm.help:
                w.setToolTip(prm.help)

    def _make_widget(self, prm: Param) -> QWidget:
        pt = prm.ptype
        if pt == "bool":
            w = QCheckBox()
            w.setChecked(bool(prm.default))
            w.toggled.connect(self.changed)
            return w
        if pt == "int":
            w = QSpinBox()
            w.setRange(int(prm.minimum) if prm.minimum is not None else -1_000_000,
                       int(prm.maximum) if prm.maximum is not None else 1_000_000)
            w.setValue(int(prm.default or 0))
            w.valueChanged.connect(self.changed)
            return w
        if pt == "float":
            w = QDoubleSpinBox()
            w.setRange(prm.minimum if prm.minimum is not None else -1e9,
                       prm.maximum if prm.maximum is not None else 1e9)
            w.setDecimals(4)
            w.setValue(float(prm.default or 0))
            w.valueChanged.connect(self.changed)
            return w
        if pt == "choice":
            w = QComboBox()
            w.addItems(prm.choices or [])
            if prm.default in (prm.choices or []):
                w.setCurrentText(prm.default)
            w.currentTextChanged.connect(self.changed)
            return w
        if pt == "multiline":
            w = QPlainTextEdit()
            w.setPlainText(str(prm.default or ""))
            if prm.placeholder:
                w.setPlaceholderText(prm.placeholder)
            w.setFixedHeight(90)
            w.textChanged.connect(self.changed)
            return w
        # text / password
        w = QLineEdit()
        w.setText(str(prm.default or ""))
        if prm.placeholder:
            w.setPlaceholderText(prm.placeholder)
        if pt == "password":
            w.setEchoMode(QLineEdit.Password)
        w.textChanged.connect(self.changed)
        return w

    #: Genel anahtarın basılacağı alan adları (öncelik sırasıyla)
    _KEYISH = ("key", "password", "pass", "passphrase")

    def _key_widget(self):
        for name in self._KEYISH:
            if name in self._widgets:
                return self._widgets[name]
        return None

    def has_key(self) -> bool:
        return self._key_widget() is not None

    def set_key(self, text: str):
        """Genel anahtarı, varsa anahtar/parola alanına yazar (sinyalsiz).
        'key' yoksa 'password'/'pass' alanı da hedeflenir (ör. OpenSSL AES)."""
        item = self._key_widget()
        if not item:
            return
        _, w = item
        if isinstance(w, QLineEdit):
            w.blockSignals(True)
            w.setText(text)
            w.blockSignals(False)

    def set_values(self, values: dict):
        """Kayıtlı değerleri widget'lara yükler (sinyal yaymadan)."""
        for name, (prm, w) in self._widgets.items():
            if name not in values:
                continue
            v = values[name]
            w.blockSignals(True)
            if isinstance(w, QCheckBox):
                w.setChecked(bool(v))
            elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
                w.setValue(v if v is not None else 0)
            elif isinstance(w, QComboBox):
                w.setCurrentText(str(v))
            elif isinstance(w, QPlainTextEdit):
                w.setPlainText(str(v))
            else:
                w.setText(str(v))
            w.blockSignals(False)

    def values(self) -> dict:
        out = {}
        for name, (prm, w) in self._widgets.items():
            if isinstance(w, QCheckBox):
                out[name] = w.isChecked()
            elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
                out[name] = w.value()
            elif isinstance(w, QComboBox):
                out[name] = w.currentText()
            elif isinstance(w, QPlainTextEdit):
                out[name] = w.toPlainText()
            else:
                out[name] = w.text()
        return out
