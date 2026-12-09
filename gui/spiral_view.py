"""Spiral kodlama görselleştirici.

Metnin ızgaradaki yerleşimini bir tabloda gösterir ve spiral okuma
yolunu renk gradyanıyla (``spiral_color``: ilk okunan → son okunan) işaretler; lejant aynı
işlevle çizilir. Üstteki seçiciyle saat yönü (⟳) ve saat tersi (⟲) dönüşü arasında geçilir.
Hücre boyu pencereye göre ayarlanır (22–56 px); istenirse hücrede spiral sıra numarası gösterilir.
Altta iki okunuş da düz metin olarak görünür:
  • Satır-majör (ızgaraya yazıldığı gibi)
  • Spiral sıra (seçili yöne göre)
Encode: satır-majör = girdi, spiral = çıktı.
Decode: girdi SPİRAL sıradadır; karakterler spiral yol boyunca hücrelere yerleştirilir,
satır-majör okunuş = çıktı (aracın Decode sonucu), spiral = girdi.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QFont, QFontMetrics, QGuiApplication, QLinearGradient, QPainter, QPixmap,
)
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
    QPlainTextEdit, QStyledItemDelegate, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from core.ops.transform import _spiral_coords
from . import fonts, strings, theme
from .tool_window import ROLE_START, ToolWindow

_CW = "Saat yönü (⟳)"
_CCW = "Saat tersi (⟲)"

# VERİ RENKLERİ (temadan bağımsız; zemin ve yazı birlikte verilir, her temada okunur):
# dolu hücrenin ve lejant uç yazılarının rengi (zemini spiral sırası gradyanıdır).
_CELL_TEXT = "#111111"
#: Hücre boyu sınırları (piksel): resizeEvent'te clamp(min(gen/sütun, yük/satır), 22, 56)
CELL_MIN = 22
CELL_MAX = 56
#: Hücre yazısının hücre boyuna oranı (piksel boyu)
FONT_RATIO = 0.5
#: Hücrenin spiral okuma sıra numarası (1 tabanlı; boş hücrede yok)
ORDER_ROLE = Qt.UserRole + 1
#: Lejant uçlarındaki yazılar
LEGEND_ENDS = ("ilk", "son")

# Gradyan: HSV ton 0 (kırmızımsı) → 0.62 (mavimsi), doygunluk 0.45, parlaklık 1
_HUE_SPAN = 0.62
_SAT = 0.45


def spiral_color(t: float) -> QColor:
    """Spiral okuma sırasının rengi: ``t`` = 0 ilk okunan, 1 son okunan (aralık dışı sınırlanır).
    Hücre zeminleri ve lejant bu tek işlevden boyanır."""
    t = min(1.0, max(0.0, float(t)))
    return QColor.fromHsvF(t * _HUE_SPAN, _SAT, 1.0)


def legend_pixmap(width: int = 220, height: int = 18, dpr: float | None = None) -> QPixmap:
    """Lejant çubuğu: ``spiral_color`` ile boyanmış yatay QLinearGradient; uçlarında "ilk" /
    "son". ``width`` × ``height`` mantıksal piksel; ``dpr`` cihaz piksel oranı (verilmezse
    uygulamanınki) — görüntü round(width·dpr) × round(height·dpr) cihaz pikselinde keskin çizilir.
    En sol cihaz piksel sütunu ``spiral_color(0)``, en sağdaki ``spiral_color(1)``'dir."""
    width, height = max(8, int(width)), max(8, int(height))
    if dpr is None:
        app = QGuiApplication.instance()
        dpr = app.devicePixelRatio() if app is not None else 1.0
    dpr = max(1.0, float(dpr))
    pw, ph = max(8, round(width * dpr)), max(8, round(height * dpr))
    pm = QPixmap(pw, ph)
    # çizim cihaz pikselinde yapılır, oran sonradan verilir (uç sütunlar tam bir cihaz pikseli)
    # piksel merkezleri: ilk sütun x=0.5'te t=0, son sütun x=pw-0.5'te t=1 (uçlar tam eşit)
    grad = QLinearGradient(QPointF(0.5, 0), QPointF(pw - 0.5, 0))
    steps = 32
    for i in range(steps + 1):
        t = i / steps
        grad.setColorAt(t, spiral_color(t))
    p = QPainter(pm)
    p.fillRect(QRectF(0, 0, pw, ph), QBrush(grad))
    # gradyan tablosunun yuvarlaması uçta ±1 sapabilir: uç sütunlar tam renkle
    p.fillRect(QRectF(0, 0, 1, ph), spiral_color(0))
    p.fillRect(QRectF(pw - 1, 0, 1, ph), spiral_color(1))
    f = QFont()
    f.setPixelSize(max(8, round((height - 6) * dpr)))
    p.setFont(f)
    p.setPen(QColor(_CELL_TEXT))
    m = round(6 * dpr)
    inner = QRectF(m, 0, pw - 2 * m, ph)              # uç piksel sütunları yazısız kalır
    p.drawText(inner, Qt.AlignLeft | Qt.AlignVCenter, LEGEND_ENDS[0])
    p.drawText(inner, Qt.AlignRight | Qt.AlignVCenter, LEGEND_ENDS[1])
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


class _CellDelegate(QStyledItemDelegate):
    """Hücre yazısı hücre boyuyla orantılı; istenirse karakterin altında küçük sıra numarası."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.show_order = False
        self.font = fonts.mono_font()
        self.font.setPixelSize(round(CELL_MIN * FONT_RATIO))

    def set_cell(self, cell: int):
        self.font = QFont(self.font)
        self.font.setPixelSize(max(8, round(cell * FONT_RATIO)))

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        option.font = QFont(self.font)
        option.fontMetrics = QFontMetrics(option.font)
        if self.show_order and index.data(ORDER_ROLE) is not None:
            option.displayAlignment = Qt.AlignHCenter | Qt.AlignTop

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        n = index.data(ORDER_ROLE)
        if not self.show_order or n is None:
            return
        painter.save()
        f = QFont(self.font)
        f.setPixelSize(max(7, round(option.rect.height() * 0.3)))
        painter.setFont(f)
        painter.setPen(QColor(_CELL_TEXT))
        painter.drawText(QRectF(option.rect).adjusted(1, 0, -1, -1),
                         Qt.AlignHCenter | Qt.AlignBottom, str(n))
        painter.restore()


class SpiralView(ToolWindow):
    """Spiral görünüm penceresi (ortak pencere tabanı: büyüt / küçült, geometri
    'dlg/spiral/geometry', otomatik varsayılan düğme yok, standart alt satır)."""

    def __init__(self, text, values, parent=None):
        super().__init__("spiral", "🌀 Spiral görünüm", parent)
        self.resize(760, 800)
        self._text = text
        self._direction = values.get("direction", "Decode")
        self._cell = CELL_MIN           # boş ızgarada da CELL_MIN–CELL_MAX aralığında kalır

        mono = fonts.mono_font()
        n = len(text)
        self._cols = int(values.get("cols", 0) or 0) or (max(1, int(round(math.sqrt(n)))) if n else 1)
        self._rows = (-(-n // self._cols)) if n else 0
        pad = (values.get("pad") or "")[:1]
        self._full = text + (pad * (self._rows * self._cols - n) if pad else "")
        self._pad_n = len(self._full) - n

        v = self.body

        top = QHBoxLayout()
        self.info = QLabel()
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        top.addWidget(self.info, 1)
        self.spin_label = QLabel("Dönüş:")
        top.addWidget(self.spin_label)
        self.spin_pick = QComboBox()
        self.spin_pick.addItems([_CW, _CCW])
        self.spin_label.setBuddy(self.spin_pick)
        # aracın mevcut yönünü varsayılan seç
        if str(values.get("spin", "")).startswith("Saat tersi"):
            self.spin_pick.setCurrentText(_CCW)
        self.spin_pick.currentTextChanged.connect(self._render)
        top.addWidget(self.spin_pick)
        v.addLayout(top)

        leg = QHBoxLayout()
        leg.addWidget(QLabel("Renk = spiral okuma sırası:"))
        self.legend_bar = QLabel()
        self._refresh_legend()
        self.legend_bar.setToolTip("Hücre zemini spiral okuma sırasını gösterir: "
                                   "soldaki renk ilk okunan, sağdaki son okunan hücre")
        self.legend_bar.setAccessibleName("Lejant: ilk → son")
        leg.addWidget(self.legend_bar)
        leg.addStretch(1)
        self.order_chk = QCheckBox("Sıra numaralarını göster")
        self.order_chk.setToolTip("Her hücrede karakterin altında spiral okuma sırasını gösterir "
                                  "(hücre ipucunda da yazar)")
        self.order_chk.toggled.connect(self._on_order)
        leg.addWidget(self.order_chk)
        v.addLayout(leg)

        self.table = QTableWidget(self._rows, self._cols)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.table.horizontalHeader().setMinimumSectionSize(1)
        self.table.verticalHeader().setMinimumSectionSize(1)
        self._delegate = _CellDelegate(self.table)
        self.table.setItemDelegate(self._delegate)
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

        # Alt satır (ToolWindow): kopyalar solda, Kapat sağda; Enter hiçbir düğmeyi
        # kendiliğinden tetiklemez (autoDefault kapalı)
        self.add_button("Satır-majörü kopyala",
                        lambda: QApplication.clipboard().setText(self.rm.toPlainText()), ROLE_START)
        self.add_button("Spirali kopyala",
                        lambda: QApplication.clipboard().setText(self.sp.toPlainText()), ROLE_START)
        self.add_button("Kapat", self.accept)

        self._render(self.spin_pick.currentText())
        self._fit_cells(force=True)
        # boş hücre zemini temadan: renk düzeni değişince ızgara yeniden boyanır
        theme.notifier().changed.connect(self._on_theme)

    # ------------------------------------------------------------------ görünüm
    def cell_size(self) -> int:
        """Güncel hücre boyu (piksel, CELL_MIN–CELL_MAX)."""
        return self._cell

    def cell_font(self) -> QFont:
        """Hücre yazısının güncel yazı tipi (piksel boyu hücreyle orantılı)."""
        return QFont(self._delegate.font)

    def show_order(self) -> bool:
        """Hücrelerde sıra numarası gösteriliyor mu?"""
        return self._delegate.show_order

    def _on_order(self, on):
        self._delegate.show_order = bool(on)
        self.table.viewport().update()

    def _fit_cells(self, force=False):
        rows, cols = self._rows, self._cols
        if not rows or not cols:
            return
        vs = self.table.maximumViewportSize()
        cell = max(CELL_MIN, min(CELL_MAX, min(vs.width() // cols, vs.height() // rows)))
        if cell == self._cell and not force:
            return
        self._cell = cell
        self._delegate.set_cell(cell)
        for c in range(cols):
            self.table.setColumnWidth(c, cell)
        for r in range(rows):
            self.table.setRowHeight(r, cell)
        self.table.viewport().update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_cells()

    def showEvent(self, e):
        super().showEvent(e)
        self._refresh_legend()
        self._fit_cells()

    def changeEvent(self, e):
        super().changeEvent(e)
        # pencere başka DPR'li ekrana taşındı (Qt 6.6+): lejant o oranda yeniden çizilir
        if e.type() == getattr(QEvent, "DevicePixelRatioChange", None):
            self._refresh_legend()

    def _refresh_legend(self):
        """Lejantı etiketin cihaz piksel oranında (yüksek DPI'da keskin) yeniden çizer."""
        dpr = self.legend_bar.devicePixelRatioF()
        pm = self.legend_bar.pixmap()
        if pm.isNull() or abs(pm.devicePixelRatio() - dpr) > 1e-6:
            self.legend_bar.setPixmap(legend_pixmap(dpr=dpr))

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
            + f" · yön: <b>{strings.direction_label(self._direction)}</b>")

        for r in range(rows):
            for c in range(cols):
                idx = r * cols + c
                it = QTableWidgetItem()
                it.setTextAlignment(Qt.AlignCenter)
                if idx < m:
                    ch = cell[(r, c)]
                    disp = {" ": "␣", "\n": "⏎", "\t": "⇥"}.get(ch, ch)
                    it.setText(disp)
                    si = spiral_order.get((r, c))
                    t = (si / (total - 1)) if total > 1 and si is not None else 0.0
                    it.setBackground(QBrush(spiral_color(t)))
                    it.setForeground(QBrush(QColor(_CELL_TEXT)))
                    if si is not None:
                        it.setData(ORDER_ROLE, si + 1)
                    it.setToolTip(f"satır {r + 1}, sütun {c + 1}\nsatır-majör #{idx + 1}"
                                  + (f"\nspiral okuma #{si + 1}" if si is not None else ""))
                else:
                    it.setBackground(QBrush(theme.color("readonly_bg")))
                    it.setToolTip(f"satır {r + 1}, sütun {c + 1} (boş)")
                self.table.setItem(r, c, it)

        self.rm_box.setTitle("Satır-majör (ızgaraya yazıldığı gibi)"
                             + (" — ENCODE girdisi" if enc else " — DECODE çıktısı"))
        self.sp_box.setTitle(f"Spiral sıra ({spin})"
                             + (" — ENCODE çıktısı" if enc else " — DECODE girdisi"))
        self.rm.setPlainText(rowmajor_text)
        self.sp.setPlainText(spiral_text)
