"""Karşılaştır penceresi: reçete adımlarının (kardeşler ya da bir dalın yaprakları) çıktılarını
tek tabloda yan yana gösterir.

Sütunlar: Yol | Parametreler | Çıktı | Uzunluk. Başlığa tıklayarak sıralanır (Uzunluk SAYISAL).
Hücre metni kesilmez ("…" yok, sığmayan yatay kaydırılır); yalnız 4 096 karakteri aşan çıktı
hücrede "ilk 4 096 + · toplam N kr — tamamı ortadaki Çıktı'da" olarak gösterilir, ipucunda ve
"Tümünü kopyala"da TAM metin vardır. Satıra çift tıklamak (ya da Enter) ``row_activated``
sinyaliyle satırın ``node_id``'sini verir (çağıran o adımı seçer).
Metin sütunları Türkçe harf sırasıyla ve büyük/küçük harf ayırmadan sıralanır.
"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QCollator, QLocale, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from . import fonts, strings

#: Sütun başlıkları
COLUMNS = ("Yol", "Parametreler", "Çıktı", "Uzunluk")
#: Yol ve Parametreler sütunlarının ilk genişlik üst sınırı (px)
PARAM_COL_MAX = 280
COL_PATH, COL_PARAMS, COL_OUTPUT, COL_LEN = range(4)
#: Hücrede gösterilen en uzun çıktı (karakter); tamamı ipucunda, kopyada ve ortadaki Çıktı'da
CELL_LIMIT = 4096

#: Uzunluk sütunu görsel olarak Çıktı'dan önce durur (görünen sıra Yol | Parametreler | Uzunluk |
#: Çıktı): çok geniş olabilen Çıktı, Uzunluk'u kaydırma alanının dışına itmesin. Sütun numaraları,
#: başlıklar ve kopya sırası COLUMNS'taki gibi kalır; False → görünen sıra da COLUMNS'taki gibi.
LEN_BEFORE_OUTPUT = True

_ROW_ROLE = Qt.UserRole          # satırın self._rows içindeki sırası (node_id Qt'ye verilmez)
_LEN_ROLE = Qt.UserRole + 1      # sayısal uzunluk (sıralama)


def _count(n: int) -> str:
    """10000 → "10 000" (binlik ayırıcı boşluk)."""
    return f"{n:,}".replace(",", " ")


def cell_text(text: str, limit: int = CELL_LIMIT) -> str:
    """Hücre gösterimi: ``limit``'i aşan metin ilk ``limit`` karakter + açık toplam notu."""
    text = "" if text is None else str(text)
    if len(text) <= limit:
        return text
    return f"{text[:limit]} · toplam {_count(len(text))} kr — tamamı ortadaki Çıktı'da"


def _tsv_field(text: str) -> str:
    """Sekmeyle ayrılmış tablo alanı: sekme, satır sonu ya da çift tırnak içeren alan çift tırnağa
    alınır (içteki ``"`` → ``""``); elektronik tablolar bu biçimi tek hücre olarak okur, metin
    kırpılmaz ve satırlar/sütunlar kaymaz."""
    if any(ch in text for ch in '\t\n\r"'):
        return '"' + text.replace('"', '""') + '"'
    return text


def tsv_line(fields) -> str:
    """Alanları ``_tsv_field`` ile kaçışlayıp sekmeyle birleştirir."""
    return "\t".join(_tsv_field("" if f is None else str(f)) for f in fields)


_collator = None


def _text_collator() -> QCollator:
    """Metin sütunları için Türkçe, büyük/küçük harf ayırmayan, sayıları sayı gibi dizen karşılaştırıcı."""
    global _collator
    if _collator is None:
        _collator = QCollator(QLocale(QLocale.Turkish, QLocale.Turkey))
        _collator.setCaseSensitivity(Qt.CaseInsensitive)
        _collator.setNumericMode(True)
    return _collator


class _Item(QTreeWidgetItem):
    """Uzunluk sütununu SAYISAL, diğerlerini Türkçe harf sırasıyla (büyük/küçük harf ayırmadan)
    sıralar; eşit sayılan metinlerde kod noktası sırası belirleyicidir."""

    def __lt__(self, other):
        tree = self.treeWidget()
        col = tree.sortColumn() if tree is not None else 0
        if col == COL_LEN:
            return (self.data(COL_LEN, _LEN_ROLE) or 0) < (other.data(COL_LEN, _LEN_ROLE) or 0)
        a, b = self.text(col), other.text(col)
        r = _text_collator().compare(a, b)
        return r < 0 if r else a < b


class CompareWindow(QDialog):
    """Çıktı karşılaştırma tablosu (kipsiz pencere).

    ``rows``: ``[{"path": str, "params": str, "output": str, "node_id": Any}, …]``;
    eksik alan boş kabul edilir. ``node_id`` herhangi bir nesne olabilir (döngüsel sözlük
    dahil); Qt'ye verilmez, ``row_activated`` ile aynen geri döner."""

    #: Satır etkinleştirildi (çift tık / Enter): satırın node_id'si
    row_activated = Signal(object)

    def __init__(self, rows: list[dict], title: str = "Karşılaştır", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(False)
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.resize(900, 420)
        self._rows: list[dict] = []

        v = QVBoxLayout(self)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(len(COLUMNS))
        self.tree.setHeaderLabels(list(COLUMNS))
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setTextElideMode(Qt.ElideNone)
        self.tree.setWordWrap(False)
        self.tree.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tree.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hdr = self.tree.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(QHeaderView.Interactive)
        hdr.setSortIndicator(-1, Qt.AscendingOrder)      # başlangıçta verilen sıra korunur
        if LEN_BEFORE_OUTPUT:       # bkz. LEN_BEFORE_OUTPUT
            hdr.moveSection(hdr.visualIndex(COL_LEN), hdr.visualIndex(COL_OUTPUT))
        self.tree.setSortingEnabled(True)
        self.tree.itemActivated.connect(self._on_activated)
        v.addWidget(self.tree, 1)

        bar = QHBoxLayout()
        self.status = QLabel()
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        bar.addWidget(self.status, 1)
        self.copy_btn = QPushButton(strings.TUMUNU_KOPYALA)
        self.copy_btn.setToolTip("Tabloyu kırpmadan, sekmeyle ayrılmış olarak kopyalar "
                                 "(görünen sırayla; ilk satır başlıklar; çok satırlı ya da sekmeli "
                                 "hücre çift tırnak içinde)")
        self.copy_btn.clicked.connect(self._copy_all)
        close = QPushButton("Kapat")
        close.clicked.connect(self.close)
        for b in (self.copy_btn, close):
            b.setAutoDefault(False)          # Enter tablodaki satırı etkinleştirir, düğmeyi değil
        bar.addWidget(self.copy_btn)
        bar.addWidget(close)
        v.addLayout(bar)

        self.set_rows(rows)

    # ------------------------------------------------------------------ veri
    def set_rows(self, rows: list[dict]) -> None:
        """Tabloyu verilen satırlarla yeniden kurar (sıralama ölçütü korunur)."""
        self._rows = [dict(r) for r in (rows or [])]
        sorting = self.tree.isSortingEnabled()
        self.tree.setSortingEnabled(False)
        self.tree.clear()
        mono = fonts.mono_font()             # çıktılar alt alta karakter karakter karşılaştırılır
        for i, r in enumerate(self._rows):
            path = str(r.get("path", "") or "")
            params = str(r.get("params", "") or "")
            out = r.get("output", "")
            out = "" if out is None else str(out)
            it = _Item([path, params, cell_text(out), str(len(out))])
            it.setData(COL_PATH, _ROW_ROLE, i)
            it.setData(COL_LEN, _LEN_ROLE, len(out))
            it.setTextAlignment(COL_LEN, Qt.AlignRight | Qt.AlignVCenter)
            it.setFont(COL_OUTPUT, mono)
            it.setToolTip(COL_PATH, path)
            if params:
                it.setToolTip(COL_PARAMS, params)
            if out:
                it.setToolTip(COL_OUTPUT, out)
            self.tree.addTopLevelItem(it)
        self.tree.setSortingEnabled(sorting)
        for c in range(len(COLUMNS)):
            self.tree.resizeColumnToContents(c)
            if c in (COL_PATH, COL_PARAMS):
                # Uzun yol/anahtar Çıktı'yı görünür alanın dışına itmesin: ilk genişlik sınırlı,
                # sütun sürüklenerek genişler, tam metin ipucunda ve kopyada.
                self.tree.setColumnWidth(c, min(self.tree.columnWidth(c), PARAM_COL_MAX))
        self.status.setText(f"{len(self._rows)} satır")

    def row(self, item: QTreeWidgetItem) -> dict:
        """Tablo satırının kaynak sözlüğü."""
        return self._rows[item.data(COL_PATH, _ROW_ROLE)]

    def copy_text(self) -> str:
        """Tablonun TAM metni (kırpmasız), sekmeyle ayrılmış; görünen sırayla, ilk satır başlıklar.
        Sekme, satır sonu ya da çift tırnak içeren alan çift tırnağa alınır (``tsv_line``)."""
        lines = [tsv_line(COLUMNS)]
        for i in range(self.tree.topLevelItemCount()):
            r = self.row(self.tree.topLevelItem(i))
            out = r.get("output", "")
            out = "" if out is None else str(out)
            lines.append(tsv_line((r.get("path", "") or "", r.get("params", "") or "",
                                   out, len(out))))
        return "\n".join(lines)

    # ------------------------------------------------------------------ eylemler
    def _copy_all(self):
        QApplication.clipboard().setText(self.copy_text())
        self.status.setText(f"{len(self._rows)} satır · {strings.KOPYALANDI}")

    def _on_activated(self, item, _col=0):
        self.row_activated.emit(self.row(item).get("node_id"))
