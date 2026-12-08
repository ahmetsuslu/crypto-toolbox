"""Seçili aracın parametrelerine göre form widget'larını dinamik üreten panel."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QFormLayout, QLineEdit, QSpinBox, QDoubleSpinBox,
    QCheckBox, QComboBox, QPlainTextEdit, QLabel,
)
from PySide6.QtCore import Signal

from core.operation import Operation, Param
from . import theme


class ParamPanel(QWidget):
    """Bir Operation verildiğinde parametre girişlerini çizer ve değerlerini toplar."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._form = QFormLayout(self)
        self._form.setContentsMargins(8, 8, 8, 8)
        self._widgets: dict[str, tuple[Param, QWidget]] = {}
        self._placeholder = QLabel("Soldan bir araç seçin.")
        self._style_placeholder()
        self._form.addRow(self._placeholder)
        theme.notifier().changed.connect(self._style_placeholder)

    def _style_placeholder(self):
        """Yer tutucu soluk (tema 'muted') renkte; tema değişince yeniden uygulanır."""
        try:
            self._placeholder.setStyleSheet(f"color: {theme.css('muted')};")
        except RuntimeError:
            pass        # yer tutucu formdan kaldırılıp silinmiş

    def _clear(self):
        # takeAt() yalnız öğeyi çıkarır, boş satırı bırakır (her build'de satırlar birikir);
        # bu yüzden satırın kendisi kaldırılır.
        while self._form.rowCount():
            row = self._form.takeRow(0)
            for item in (row.labelItem, row.fieldItem):
                w = item.widget() if item is not None else None
                if w is not None:
                    w.deleteLater()
        self._widgets.clear()

    def reset(self):
        """Formu boşaltır ve 'araç seçilmedi' yer tutucusunu gösterir."""
        self._clear()
        self._placeholder = QLabel("Soldan bir araç seçin.")
        self._style_placeholder()
        self._form.addRow(self._placeholder)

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
                lbl = self._form.labelForField(w)   # ⓘ işaretinin üzerinde de ipucu çıksın
                if lbl is not None:
                    lbl.setToolTip(prm.help)

    @staticmethod
    def num_range(prm: Param):
        """Sayısal parametrenin form alanındaki (alt, üst) sınırı."""
        if prm.ptype == "int":
            return (int(prm.minimum) if prm.minimum is not None else -1_000_000,
                    int(prm.maximum) if prm.maximum is not None else 1_000_000)
        return (prm.minimum if prm.minimum is not None else -1e9,
                prm.maximum if prm.maximum is not None else 1e9)

    def _make_widget(self, prm: Param) -> QWidget:
        pt = prm.ptype
        if pt == "bool":
            w = QCheckBox()
            w.setChecked(bool(prm.default))
            w.toggled.connect(self.changed)
            return w
        if pt == "int":
            w = QSpinBox()
            w.setRange(*self.num_range(prm))
            w.setValue(int(prm.default or 0))
            w.valueChanged.connect(self.changed)
            return w
        if pt == "float":
            w = QDoubleSpinBox()
            w.setRange(*self.num_range(prm))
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

    @classmethod
    def key_field(cls, op: Operation):
        """Genel anahtarın yazılacağı parametrenin adı (yoksa None) — form kurmadan.
        set_key ile aynı kural: _KEYISH sırasındaki ilk alan, tek satırlık metinse."""
        params = {prm.name: prm for prm in op.params()}
        for name in cls._KEYISH:
            prm = params.get(name)
            if prm is not None:
                tek_satir = prm.ptype not in ("bool", "int", "float", "choice", "multiline")
                return name if tek_satir else None
        return None

    def has_key(self) -> bool:
        # set_key yalnız tek satırlık alana yazabilir; yazamayacağı alan "anahtar" sayılmaz
        item = self._key_widget()
        return item is not None and isinstance(item[1], QLineEdit)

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
        """Kayıtlı değerleri widget'lara yükler (sinyal yaymadan). Türü uymayan değer o alanı
        olduğu gibi bırakır; diğer alanların yüklenmesini ve sinyalleri engellemez."""
        for name, (prm, w) in self._widgets.items():
            if name not in values:
                continue
            w.blockSignals(True)
            try:
                self._load_value(w, values[name])
            except Exception:
                pass                    # bozuk/eski kayıt: alan mevcut değerinde kalır
            finally:
                w.blockSignals(False)

    @staticmethod
    def _load_value(w: QWidget, v):
        if isinstance(w, QCheckBox):
            w.setChecked(bool(v))
        elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
            if v is None or isinstance(v, bool):
                return
            num = int(v) if isinstance(w, QSpinBox) else float(v)
            if num != num:              # NaN
                return
            w.setValue(max(w.minimum(), min(w.maximum(), num)))
        elif isinstance(w, QComboBox):
            if not isinstance(v, str) or not v:
                return
            if w.findText(v) < 0:
                # Listede olmayan (eski sürümden kalan) seçenek: sessizce varsayılanı
                # göstermek yerine çalışan değeri göster — gösterilen = çalıştırılan.
                w.addItem(v)
            w.setCurrentText(v)
        elif isinstance(w, QPlainTextEdit):
            w.setPlainText("" if v is None else str(v))
        else:
            w.setText("" if v is None else str(v))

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
