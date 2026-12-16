"""Aday tablosu: Tam Brute-Force (ve benzeri aramaların) sonuç listesi.

- ``CandidateModel`` — sütunlar Puan | Zincir | Anahtar | Sonuç | Uzunluk. ``set_result(res)``
  ``ranked`` (adaylar) ve ``other`` (diğer okunur çıktılar) listelerini tek tabloda,
  ``kind`` bilgisiyle tutar. ``Qt.UserRole`` hücrenin TAM ham değerini verir (puan/uzunluk
  sayı, metinler kısaltılmamış). Sıralama modelin kendisinde yapılır (Python ``sorted``):
  40 000 satırda Qt'nin satır satır karşılaştırması saniyeler sürer.
- ``CandidateFilter`` — metin (tüm sütunlar; büyük/küçük harf ve Türkçe İ/ı duyarsız),
  asgari puan ve tür süzgeci. Eşleşme bir kez Python'da hesaplanır; Qt yalnız hazır maskeyi okur.
- ``CandidateTable`` — filtre satırı + tablo + ayrıntı paneli (``format_flow``) ve eylemler.

Veri kısaltılmaz: hücre metni 4 096 karakteri aşarsa ilk 4 096 karakter ve açık bir
"toplam N kr — tamamı ayrıntıda" notu gösterilir (onaylı istisna); tam metin ayrıntı
panelinde, ``Qt.UserRole``'da, ``plain_text()``'te ve kopyalarda durur.
"""
from __future__ import annotations

import re

from PySide6.QtCore import (
    QAbstractTableModel, QEvent, QItemSelectionModel, QModelIndex, QRect, QSortFilterProxyModel, Qt,
    QTimer, Signal,
)
from PySide6.QtGui import QFont, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDoubleSpinBox, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QPlainTextEdit, QPushButton, QSplitter, QStyledItemDelegate, QTableView,
    QVBoxLayout, QWidget,
)

from . import theme
from .flow import chain_name, format_flow
from .tool_window import sync_action_buttons

#: Hücrede gösterilen en uzun metin (karakter). Aşan metin açık bir notla biter.
CELL_LIMIT = 4096

#: Sütunlar
COL_SCORE, COL_CHAIN, COL_KEY, COL_RESULT, COL_LEN = range(5)
HEADERS = ("Puan", "Zincir", "Anahtar", "Sonuç", "Uzunluk")
#: Adayın türünü veren rol ("ranked" | "other")
KIND_ROLE = Qt.UserRole + 1
KINDS = ("ranked", "other")

_FOLD = str.maketrans({"İ": "i", "I": "i", "ı": "i"})
# Parametre metnindeki anahtar: "anahtar=" ile başlar; çekirdeğin ekleyebildiği sonraki parçalardan
# biri (", boş=26", ", Hex girdi", ", Base64, IV=0", ", ad=değer") gelene kadar sürer. Anahtarın kendi
# virgülleri ("a,b,c", "1, 2, 3") anahtarda kalır.
_KEY_RE = re.compile(
    r"anahtar(?:×2)?=(.*?)(?=, (?:[^\W\d][\w-]*=|(?:Base64|Hex|UTF-8|Latin-1)(?:,| girdi|$))|$)")
_SPEC_KEYS = ("key", "key1", "password", "passphrase")

# Satır alanları (demet: oluşturma ve okuma hızlı)
_OID, _SCORE, _STEPS, _KEY, _CHAIN, _RESULT, _KIND, _HAY, _RFOLD, _CFOLD, _KFOLD = range(11)


def fold(s) -> str:
    """Arama/sıralama için katlanmış metin: küçük harf, Türkçe İ/I/ı → i."""
    return str(s).translate(_FOLD).lower()


def cell_text(s) -> str:
    """Hücrede gösterilecek metin: satır sonu ``⏎``; 4 096 karakteri aşan metin ilk 4 096
    karakter + `` · toplam N kr — tamamı ayrıntıda``. "…" kullanılmaz."""
    s = "" if s is None else str(s)
    n = len(s)
    if n > CELL_LIMIT:
        return s[:CELL_LIMIT].replace("\n", "⏎") + f" · toplam {n} kr — tamamı ayrıntıda"
    return s.replace("\n", "⏎")


def _step_key(step):
    """Adımda kullanılan anahtar (yoksa boş).

    Önce adımın dördüncü öğesindeki tam değer (``values['key'|'key1'|'password'|'passphrase']``);
    yoksa parametre metnindeki ``anahtar=…`` (çekirdeğin bugünkü biçimi, uzun anahtar orada
    kısaltılmış olabilir).
    """
    spec = step[3] if len(step) > 3 and isinstance(step[3], dict) else None
    # Otomatik analizin anahtarlı adımı kullanıcının anahtarını (türetilmişse özeti değil) taşır
    origin = spec.get("key_origin") if spec else None
    if isinstance(origin, str) and origin:
        derive = spec.get("derive")
        return origin if derive in (None, "", "raw") else f"{origin} ({derive})"
    values = spec.get("values") if spec else None
    if isinstance(values, dict):
        for name in _SPEC_KEYS:
            v = values.get(name)
            if isinstance(v, str) and v:
                return v
    params = str(step[1]) if len(step) > 1 and step[1] is not None else ""
    m = _KEY_RE.search(params)
    return m.group(1).strip() if m else ""


def _clean_steps(steps):
    """Adımları (ad, parametre, sonuç[, belirtim]) demetlerine çevirir; biçimi bozuksa ValueError."""
    out = []
    for st in steps:
        if isinstance(st, (str, bytes)) or len(st) < 3:
            raise ValueError("adım en az (ad, parametre, sonuç) olmalı")
        out.append(tuple(st))
    return out


def _chain_key(steps):
    keys = []
    for st in steps:
        k = _step_key(st)
        if k and k not in keys:
            keys.append(k)
    return " · ".join(keys)


def _score_text(score):
    return f"{score * 100:.1f}%"


class CandidateModel(QAbstractTableModel):
    """Aday satırları. Satır sırası ``sort`` ile değişir; ``candidate(row)`` o anki sıradaki adayı verir."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows = []         # özgün sıra (oid = indeks)
        self._order = []        # gösterim sırası
        self._res = None
        self.generation = 0     # her set_result'ta artar (süzgeç maskesi buna göre yenilenir)

    # ------------------------------------------------------------- veri
    def set_result(self, res):
        """Brute sonucunu yükler (``None`` → boş tablo). ``ranked`` önce, sonra ``other``."""
        rows = []
        if res:
            oid = 0
            for kind in KINDS:
                items = res.get(kind) or []
                if not isinstance(items, (list, tuple)):
                    continue
                for item in items:
                    # bozuk/eksik aday satırı atlanır (pencere yarıda kalmasın)
                    try:
                        score = float(item[0])
                        steps = _clean_steps(item[1] or [])
                        chain = chain_name(steps)
                        key = _chain_key(steps)
                    except (TypeError, IndexError, ValueError, KeyError):
                        continue
                    if score != score:          # NaN
                        continue
                    result = str(steps[-1][2]) if steps else ""
                    params = " ".join(str(st[1]) for st in steps if st[1])
                    cf, kf = fold(chain), fold(key)
                    hay = "\x1f".join((_score_text(score), cf, fold(params), kf, str(len(result))))
                    rows.append((oid, score, steps, key, chain, result, kind, hay, fold(result), cf, kf))
                    oid += 1
        self.beginResetModel()
        self._res = res or None
        self._rows = rows
        self._order = list(rows)
        self.generation += 1
        self.endResetModel()

    def result(self):
        """Yüklü sonuç sözlüğü (yoksa None)."""
        return self._res

    def total(self) -> int:
        return len(self._rows)

    def rows(self):
        """Gösterim sırasındaki satır demetleri (iç kullanım: süzgeç ve düz metin)."""
        return self._order

    def candidate(self, row) -> dict:
        """Gösterim sırasındaki ``row``. aday: score, steps, key, chain, result, kind."""
        r = self._order[row]
        return {"score": r[_SCORE], "steps": list(r[_STEPS]), "key": r[_KEY], "chain": r[_CHAIN],
                "result": r[_RESULT], "kind": r[_KIND]}

    # ------------------------------------------------------------- Qt modeli
    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._order)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal:
            if role == Qt.DisplayRole:
                return HEADERS[section]
            if role == Qt.ToolTipRole:
                return ("Adaylarda İngilizce benzerliği; diğer okunur çıktılarda sıralama "
                        "puanı (olasılık değildir)" if section == COL_SCORE else None)
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        r = self._order[index.row()]
        c = index.column()
        if role == Qt.DisplayRole:
            if c == COL_SCORE:
                return _score_text(r[_SCORE])
            if c == COL_CHAIN:
                return cell_text(r[_CHAIN])
            if c == COL_KEY:
                return cell_text(r[_KEY])
            if c == COL_RESULT:
                return cell_text(r[_RESULT])
            return str(len(r[_RESULT]))
        if role == Qt.UserRole:
            return (r[_SCORE], r[_CHAIN], r[_KEY], r[_RESULT], len(r[_RESULT]))[c]
        if role == KIND_ROLE:
            return r[_KIND]
        if role == Qt.TextAlignmentRole and c in (COL_SCORE, COL_LEN):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if role == Qt.ForegroundRole and c == COL_SCORE:
            if r[_KIND] == "other":
                return theme.color("muted")
            return theme.color("ok") if r[_SCORE] >= 0.7 else None
        if role == Qt.ToolTipRole:
            if c == COL_SCORE:
                return ("İngilizce-benzeri aday" if r[_KIND] == "ranked" else
                        "Diğer okunur çıktı — yüzde bir sıralama puanıdır, olasılık değildir")
            if c == COL_CHAIN:
                lines = []
                for i, st in enumerate(r[_STEPS], 1):
                    p = st[1] if len(st) > 1 else ""
                    lines.append(f"{i}. {st[0]}" + (f"  [{p}]" if p and p != "—" else ""))
                return cell_text("\n".join(lines)).replace("⏎", "\n")
            if c == COL_KEY and r[_KEY]:
                return cell_text(r[_KEY])
            if c == COL_RESULT:
                return f"Tam metin ayrıntı panelinde ({len(r[_RESULT])} kr)"
        return None

    def sort(self, column, order=Qt.AscendingOrder):
        """Satırları sıralar (sayısal: Puan, Uzunluk; metinsel: büyük/küçük harf duyarsız).

        Puan sıralamasında adaylar diğer okunur çıktılardan önce gelir (azalan sırada).
        ``column < 0`` → özgün sıra. Seçim (kalıcı indeksler) korunur.
        """
        if column == COL_SCORE:
            key = lambda r: (r[_KIND] == "ranked", r[_SCORE])  # noqa: E731
        elif column == COL_CHAIN:
            key = lambda r: r[_CFOLD]                           # noqa: E731
        elif column == COL_KEY:
            key = lambda r: r[_KFOLD]                           # noqa: E731
        elif column == COL_RESULT:
            key = lambda r: r[_RFOLD]                           # noqa: E731
        elif column == COL_LEN:
            key = lambda r: len(r[_RESULT])                     # noqa: E731
        else:
            key = None
        self.layoutAboutToBeChanged.emit()
        old_oids = [r[_OID] for r in self._order]
        if key is None:
            self._order = list(self._rows)
        else:
            # kararlı: eşit değerde özgün sıra korunur (reverse=True da kararlıdır)
            self._order = sorted(self._rows, key=key, reverse=(order == Qt.DescendingOrder))
        new_pos = {r[_OID]: i for i, r in enumerate(self._order)}
        old_list = self.persistentIndexList()
        new_list = []
        for idx in old_list:
            row = idx.row()
            if 0 <= row < len(old_oids):
                new_list.append(self.index(new_pos[old_oids[row]], idx.column()))
            else:
                new_list.append(QModelIndex())
        if old_list:
            self.changePersistentIndexList(old_list, new_list)
        self.layoutChanged.emit()


class CandidateFilter(QSortFilterProxyModel):
    """Metin + asgari puan + tür süzgeci. Sıralama kaynağa (``CandidateModel.sort``) devredilir."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._needle = ""
        self._min = None
        self._kinds = set(KINDS)
        self._mask = None       # oid → kabul (None: hepsi kabul)
        self._gen = None        # maskenin hesaplandığı model kuşağı

    # ------------------------------------------------------------- ölçütler
    def set_text(self, s):
        """Tüm sütunlarda arar (büyük/küçük harf ve Türkçe İ/ı duyarsız)."""
        needle = fold((s or "").strip())
        if needle != self._needle:
            self._needle = needle
            self._refilter()

    def text(self) -> str:
        return self._needle

    def set_min_score(self, value):
        """Puanı bundan düşük adayları gizler (0–1 arası ham puan; ``None``/0 → süzgeç yok)."""
        value = float(value) if value else None
        if value != self._min:
            self._min = value
            self._refilter()

    def set_kinds(self, kinds):
        """Gösterilecek türler: {"ranked", "other"} alt kümesi."""
        kinds = set(kinds or ()) & set(KINDS)
        if kinds != self._kinds:
            self._kinds = kinds
            self._refilter()

    def is_active(self) -> bool:
        return bool(self._needle) or self._min is not None or self._kinds != set(KINDS)

    # ------------------------------------------------------------- iç işleyiş
    def _compute(self):
        src = self.sourceModel()
        self._gen = getattr(src, "generation", None)
        if src is None or not self.is_active():
            self._mask = None
            return
        needle, low, kinds = self._needle, self._min, self._kinds
        rows = src._rows
        mask = [True] * len(rows)
        for r in rows:
            ok = r[_KIND] in kinds
            if ok and low is not None:
                ok = r[_SCORE] >= low
            if ok and needle:
                ok = needle in r[_HAY] or needle in r[_RFOLD]
            mask[r[_OID]] = ok
        self._mask = mask

    def _refilter(self):
        begin = getattr(self, "beginFilterChange", None)
        if begin is not None:
            begin()
            self._compute()
            self.endFilterChange()
        else:
            self._compute()
            self.invalidateFilter()

    def filterAcceptsRow(self, row, parent):
        src = self.sourceModel()
        if self._gen != src.generation:
            self._compute()
        mask = self._mask
        if mask is None:
            return True
        return mask[src._order[row][_OID]]

    def sort(self, column, order=Qt.AscendingOrder):
        src = self.sourceModel()
        if src is not None:
            src.sort(column, order)


class _ClipDelegate(QStyledItemDelegate):
    """Hücre metnini hücre sınırında keser.

    Kısaltma kapalıyken (``ElideNone``) bazı biçemler (windows11) uzun metni komşu hücrelerin
    üstüne taşırır; metin kısaltılmaz, yalnız hücrenin dışına çizilmez (tamamı ayrıntı panelinde,
    ipucunda ve Ctrl+C'de; sütun genişletilebilir).
    """

    def paint(self, painter, option, index):
        painter.save()
        try:
            painter.setClipRect(option.rect, Qt.IntersectClip)
            self._paint_cell(painter, option, index)
        finally:
            painter.restore()

    def _paint_cell(self, painter, option, index):
        super().paint(painter, option, index)


class _ScoreDelegate(_ClipDelegate):
    """Puan hücresi: sayı + altta puanla orantılı ince çubuk."""

    def _paint_cell(self, painter, option, index):
        super()._paint_cell(painter, option, index)
        score = index.data(Qt.UserRole)
        if score is None:
            return
        kind = index.data(KIND_ROLE)
        frac = max(0.0, min(1.0, float(score)))
        r = option.rect.adjusted(4, 0, -4, -2)
        w = int(round(r.width() * frac))
        if w <= 0:
            return
        role = "muted" if kind == "other" else ("ok" if score >= 0.7 else "link")
        painter.fillRect(QRect(r.left(), r.bottom() - 2, w, 3), theme.color(role))


class CandidateTable(QWidget):
    """Filtre satırı + aday tablosu + ayrıntı paneli."""

    send_to_input = Signal(str)          # adayın nihai sonucu
    pin_requested = Signal(str, str)     # (nihai sonuç, not = zincir adı)
    open_as_recipe = Signal(list, str)   # (adımlar, girdi)
    flow_requested = Signal(list, str)   # (adımlar, girdi)
    count_changed = Signal(int, int)     # (görünen, toplam)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._input = ""
        self._natural = {}          # içerikten ölçülen sütun genişlikleri
        self._auto_fit = False      # ölçüm pencere genişliğine kendiliğinden dağıtılsın mı
        self._fitting = False       # sütun genişliğini program ayarlıyor (kullanıcı değil)
        self.model = CandidateModel(self)
        self.proxy = CandidateFilter(self)
        self.proxy.setSourceModel(self.model)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)

        # ---- filtre satırı
        top = QHBoxLayout()
        self.filter_edit = QLineEdit()
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.setPlaceholderText("Adaylarda ara — zincir, anahtar, sonuç (ör. btc, seed, Bifid)")
        top.addWidget(self.filter_edit, 1)
        top.addWidget(QLabel("Asgari puan:"))
        self.min_score = QDoubleSpinBox()
        self.min_score.setRange(0, 100)
        self.min_score.setDecimals(0)
        self.min_score.setSingleStep(5)
        self.min_score.setSuffix(" %")
        self.min_score.setToolTip("Puanı bundan düşük adaylar gizlenir (0 = süzgeç yok)")
        top.addWidget(self.min_score)
        self.kind_pick = QComboBox()
        self.kind_pick.addItem("Tüm adaylar", "ranked,other")
        self.kind_pick.addItem("İngilizce-benzeri adaylar", "ranked")
        self.kind_pick.addItem("Diğer okunur çıktılar", "other")
        self.kind_pick.setToolTip("Gösterilecek aday türü")
        top.addWidget(self.kind_pick)
        self.counter = QLabel("0 aday")
        self.counter.setStyleSheet(f"color:{theme.css('muted')};")
        self.counter.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        # sayı değişince satır kıpırdamasın: en geniş biçime yer ayır
        self.counter.setMinimumWidth(self.counter.fontMetrics().horizontalAdvance("000000 / 000000 aday") + 8)
        top.addWidget(self.counter)
        v.addLayout(top)

        # Her tuşta süzme: yazma durunca (250 ms) bir kez
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(250)
        self._filter_timer.timeout.connect(self.apply_filter_now)
        self.filter_edit.textChanged.connect(lambda _t: self._filter_timer.start())
        self.filter_edit.returnPressed.connect(self.apply_filter_now)
        self.min_score.valueChanged.connect(lambda val: self._set_min(val))
        self.kind_pick.currentIndexChanged.connect(lambda _i: self._set_kinds_from_pick())

        # ---- tablo
        self.view = QTableView()
        self.view.setModel(self.proxy)
        self.view.setTextElideMode(Qt.ElideNone)
        self.view.setWordWrap(False)
        self.view.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.view.setVerticalScrollMode(QAbstractItemView.ScrollPerItem)
        self.view.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.view.setSelectionMode(QAbstractItemView.SingleSelection)
        self.view.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.view.setAlternatingRowColors(True)
        self.view.verticalHeader().hide()
        self.view.verticalHeader().setDefaultSectionSize(self.view.fontMetrics().height() + 6)
        self.view.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        hdr = self.view.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.Interactive)
        hdr.setStretchLastSection(False)
        # geniş sütunda ortalanmış başlık görünür alanın dışına kayar
        hdr.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hdr.setSortIndicator(-1, Qt.AscendingOrder)       # açılışta özgün sıra (puana göre)
        self.view.setSortingEnabled(True)
        self.view.setItemDelegate(_ClipDelegate(self.view))
        self.view.setItemDelegateForColumn(COL_SCORE, _ScoreDelegate(self.view))
        self.view.selectionModel().currentRowChanged.connect(lambda *_a: self._show_detail())
        self.view.selectionModel().selectionChanged.connect(lambda *_a: self._show_detail())
        self.view.doubleClicked.connect(lambda _i: self._emit_flow())
        self.view.installEventFilter(self)
        self.view.viewport().installEventFilter(self)
        hdr.sectionResized.connect(self._section_resized)

        # ---- ayrıntı paneli
        detail = QWidget()
        dv = QVBoxLayout(detail)
        dv.setContentsMargins(0, 0, 0, 0)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)
        self.detail = QPlainTextEdit()
        from .rawfont import RawHighlighter
        self._detail_raw_hl = RawHighlighter(self.detail.document())   # ham baytları boyar
        self.detail.setReadOnly(True)
        self.detail.setFont(mono)
        dv.addWidget(self.detail, 1)
        acts = QHBoxLayout()
        self.to_input_btn = self._button("Girdiye gönder", lambda: self._emit_selected("input"),
                                         "Seçili adayın nihai sonucunu girdi kutusuna yazar")
        self.pin_btn = self._button("Pano'ya ekle", lambda: self._emit_selected("pin"),
                                    "Seçili adayın nihai sonucunu zincir adıyla Pano'ya ekler")
        self.recipe_btn = self._button("Reçete olarak aç", lambda: self._emit_selected("recipe"),
                                       "Seçili adayın adımlarını reçete olarak kurar")
        self.flow_btn = self._button("Akışı aç", self._emit_flow,
                                     "Seçili adayın tüm akışını ayrı pencerede gösterir (çift tık / Enter)")
        for b in (self.to_input_btn, self.pin_btn, self.recipe_btn, self.flow_btn):
            acts.addWidget(b)
        acts.addStretch(1)
        dv.addLayout(acts)

        self.split = QSplitter(Qt.Vertical)
        self.split.setChildrenCollapsible(False)
        self.split.addWidget(self.view)
        self.split.addWidget(detail)
        self.split.setStretchFactor(0, 4)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([520, 130])
        v.addWidget(self.split, 1)

        self._action_owner = None
        theme.notifier().changed.connect(self._on_theme)
        self._show_detail()
        self._update_counter()

    def sync_actions(self, owner=None):
        """Eylem düğmelerinden sinyalini dinleyen olmayanlar gizlenir (tıklanınca bir şey
        olmayan düğme gösterilmez). ``owner`` verilirse (sinyalleri kendi sinyallerine aktaran
        pencere) dinleyen orada aranır. Gösterilişte kendiliğinden çağrılır."""
        if owner is not None:
            self._action_owner = owner
        sync_action_buttons({"send_to_input": self.to_input_btn, "pin_requested": self.pin_btn,
                             "open_as_recipe": self.recipe_btn, "flow_requested": self.flow_btn},
                            self._action_owner, self)

    def showEvent(self, e):
        self.sync_actions()
        super().showEvent(e)

    def _button(self, text, slot, tip):
        b = QPushButton(text)
        b.setAutoDefault(False)
        b.setToolTip(tip)
        b.clicked.connect(slot)
        return b

    # ------------------------------------------------------------- genel arayüz
    def set_result(self, res, input_text=""):
        """Sonucu yükler (``None`` → boş). Sütun genişlikleri bir kez içerikten hesaplanır."""
        self._input = input_text or ((res or {}).get("input") or "")
        hdr = self.view.horizontalHeader()
        hdr.setSortIndicator(-1, Qt.AscendingOrder)
        self.model.set_result(res)
        if self.model.total():
            self._fit_columns()
        self._show_detail()
        self._update_counter()

    def clear(self):
        self.set_result(None)

    def result(self):
        return self.model.result()

    def input_text(self) -> str:
        return self._input

    def filter_text(self) -> str:
        return self.filter_edit.text()

    def set_filter_text(self, s):
        """Filtre kutusunu doldurur ve beklemeden uygular."""
        self.filter_edit.setText(s or "")
        self.apply_filter_now()

    def apply_filter_now(self):
        """Bekleyen (gecikmeli) metin filtresini hemen uygular."""
        self._filter_timer.stop()
        self._refilter(lambda: self.proxy.set_text(self.filter_edit.text()))

    def has_filter(self) -> bool:
        """Metin (bekleyen dahil), asgari puan ya da tür süzgeçlerinden biri etkin mi."""
        return bool(self.filter_edit.text().strip()) or self.proxy.is_active()

    def clear_filters(self):
        """Üç süzgeci de (metin, asgari puan, tür) sıfırlar ve hemen uygular."""
        def reset():
            for w in (self.filter_edit, self.min_score, self.kind_pick):
                w.blockSignals(True)
            try:
                self._filter_timer.stop()
                self.filter_edit.clear()
                self.min_score.setValue(0)
                self.kind_pick.setCurrentIndex(0)
            finally:
                for w in (self.filter_edit, self.min_score, self.kind_pick):
                    w.blockSignals(False)
            self.proxy.set_text("")
            self.proxy.set_min_score(None)
            self.proxy.set_kinds(KINDS)
        self._refilter(reset)

    def visible_count(self) -> int:
        return self.proxy.rowCount()

    def total_count(self) -> int:
        return self.model.total()

    def current_candidate(self):
        """Seçili aday (dict) ya da None."""
        idx = self.view.selectionModel().selectedRows()
        if not idx:
            return None
        src = self.proxy.mapToSource(idx[0])
        return self.model.candidate(src.row()) if src.isValid() else None

    def select_row(self, row):
        """Görünen ``row``. satırı seçer (yoksa seçimi kaldırır)."""
        if 0 <= row < self.proxy.rowCount():
            self.view.selectRow(row)
            self.view.scrollTo(self.proxy.index(row, 0))
        else:
            self.view.clearSelection()

    def plain_text(self) -> str:
        """Filtreye uyan TÜM adaylar düz metin olarak (kırpma yok; tablo sırasıyla).

        Sonuç yüklü değilse boş metin.
        """
        res = self.model.result()
        if res is None:
            return ""
        out = []
        w = out.append
        w("TAM BRUTE-FORCE SONUÇLARI\n")
        w(f"  Anahtar havuzu: {len(res.get('keys', []))}  ·  derinlik: {res.get('depth', '-')}\n")
        for ln in res.get("profile", []):
            w("  " + str(ln) + "\n")
        active = self.proxy.is_active()
        desc = self._filter_desc()
        shown = {k: [] for k in KINDS}
        for row in range(self.proxy.rowCount()):
            r = self.model.rows()[self.proxy.mapToSource(self.proxy.index(row, 0)).row()]
            shown[r[_KIND]].append(r)
        total = {k: 0 for k in KINDS}
        for r in self.model.rows():
            total[r[_KIND]] += 1
        unit = "eşleşme" if active else "aday"
        if "ranked" in self.proxy._kinds:
            w("\nADAYLAR" + (f" — {desc}" if desc else "") + f" ({len(shown['ranked'])} {unit})\n")
            if not shown["ranked"]:
                w("  (eşleşen sonuç yok)\n" if active else "  (anlamlı sonuç yok)\n")
            for r in shown["ranked"]:
                w(self._plain_line(r))
        if "other" in self.proxy._kinds and (shown["other"] if active else total["other"]):
            trunc = " · liste üst sınıra ulaştı" if res.get("other_truncated") else ""
            w("\nDİĞER OKUNUR ÇIKTILAR" + (f" — {desc}" if desc else "")
              + f" ({len(shown['other'])} {unit}{trunc})\n")
            if not active:
                w("  (İngilizce skoru düşük ama okunur: kısa metin, anahtar, hex, başka dil vb.)\n")
            w("  (sıra: okunurluğu yüksek ve az adımlı olan önce; yüzde bir olasılık değildir)\n")
            for r in shown["other"]:
                w(self._plain_line(r))
        if not active and res.get("sweep"):
            w(self._sweep_text(res["sweep"]))
        return "".join(out)

    # Eski RichOutput arayüzüyle uyum (Brute penceresinin `output` adı bu tabloyu gösterir)
    def set_brute_results(self, res, filt=""):
        """``set_result(res)`` + verilen filtre metnini hemen uygular."""
        self.set_result(res, (res or {}).get("input") or "")
        if filt != self.filter_edit.text():
            self.filter_edit.blockSignals(True)
            self.filter_edit.setText(filt or "")
            self.filter_edit.blockSignals(False)
        self.apply_filter_now()

    def toPlainText(self) -> str:      # noqa: N802 (Qt adlandırmasıyla uyum)
        return self.plain_text()

    def brute_plain_text(self) -> str:
        return self.plain_text()

    # ------------------------------------------------------------- iç işleyiş
    def _set_min(self, percent):
        self._refilter(lambda: self.proxy.set_min_score(percent / 100.0 if percent else None))

    def _set_kinds_from_pick(self):
        self._refilter(lambda: self.proxy.set_kinds(str(self.kind_pick.currentData() or "").split(",")))

    def _selected_oid(self):
        idx = self.view.selectionModel().selectedRows()
        if not idx:
            return None
        src = self.proxy.mapToSource(idx[0])
        return self.model.rows()[src.row()][_OID] if src.isValid() else None

    def _refilter(self, change):
        """Süzgeci değiştirir. Seçili aday gizlenirse seçim KALDIRILIR: Qt seçimi komşu satıra
        kaydırır, eylem düğmeleri de kullanıcının seçmediği adayı taşırdı (aday yalnız açık
        seçimle taşınır)."""
        before = self._selected_oid()
        change()
        if before is not None and self._selected_oid() != before:
            row = self._proxy_row_of(before)
            sm = self.view.selectionModel()
            if row < 0:
                sm.clearSelection()
                sm.setCurrentIndex(QModelIndex(), QItemSelectionModel.NoUpdate)
            else:
                self.view.selectRow(row)
        self._after_filter()

    def _proxy_row_of(self, oid):
        """Adayın görünen satırı (gizliyse -1)."""
        for pos, r in enumerate(self.model.rows()):
            if r[_OID] == oid:
                return self.proxy.mapFromSource(self.model.index(pos, 0)).row()
        return -1

    def _after_filter(self, *_a):
        self._update_counter()
        self._show_detail()

    def _filter_desc(self):
        parts = []
        if self.proxy.text():
            parts.append(f"filtre: '{self.filter_edit.text().strip()}'")
        if self.proxy._min is not None:
            parts.append(f"asgari puan {self.proxy._min * 100:.0f}%")
        return ", ".join(parts)

    @staticmethod
    def _plain_line(r):
        steps = r[_STEPS]
        line = [f"  [{r[_SCORE] * 100:5.1f}%] "]
        if r[_KEY]:
            line.append(f"[anahtar: {r[_KEY]}] ")
        if steps:
            line.append(" → ".join(str(st[0]) for st in steps) + ":  ")
        line.append("  →  ".join(str(st[2]).replace("\n", "⏎") for st in steps))
        line.append("\n")
        return "".join(line)

    @staticmethod
    def _sweep_text(sweep):
        ok_n = sum(1 for _n, r in sweep if r is not None)
        out = [f"\nİLK TUR — tüm çözücüler girdiye uygulandı  ({ok_n}/{len(sweep)} uygulandı)\n"]
        for name, res in sweep:
            if res is None:
                out.append(f"  • {name}  (bu girdiye uygulanamadı)\n")
            else:
                out.append(f"  • {name}: " + str(res).replace("\n", "⏎") + "\n")
        return "".join(out)

    def _fit_columns(self):
        """Sütun genişliği bir kez içerikten (ilk 200 satır) ölçülür, sonra elle ayarlanır.

        Uzun metin sütunları (Zincir, Anahtar, Sonuç) ilk görünümde tablonun genişliğine sığacak
        biçimde başlar; Uzunluk sütunu ekran dışına itilmez. Kullanıcı bir sütunu elle
        genişletene dek pencere boyutu değişince bu ölçüm yeniden dağıtılır (yeniden ölçülmez).
        Metin kısaltılmaz: tamamı yatay kaydırmayla, sütun kenarını sürükleyerek, ipucunda ve
        ayrıntı panelinde görülür.
        """
        hdr = self.view.horizontalHeader()
        hdr.setResizeContentsPrecision(200)
        self._fitting = True
        try:
            self.view.resizeColumnsToContents()
        finally:
            self._fitting = False
        pad = self.view.fontMetrics().averageCharWidth() * 2     # biçemin hücre dolgusu payı
        self._natural = {c: hdr.sectionSize(c) + pad for c in range(len(HEADERS))}
        self._auto_fit = True
        self._apply_widths()
        hdr.setSectionResizeMode(QHeaderView.Interactive)

    #: İçerikten ölçülen genişliğin başlangıç tavanı (px)
    _CAPS = {COL_CHAIN: 420, COL_KEY: 320}
    #: Dar pencerede bile başlangıçta korunan en dar genişlik (px; içerik daha darsa içerik kadar)
    _MINS = {COL_CHAIN: 160, COL_KEY: 120, COL_RESULT: 320}

    def _apply_widths(self):
        """Ölçülen genişlikleri tablonun o anki genişliğine dağıtır."""
        width = dict(self._natural)
        width[COL_SCORE] = max(width[COL_SCORE], 72)
        for col, cap in self._CAPS.items():
            width[col] = min(width[col], cap)
        room = self._view_width() - width[COL_SCORE] - width[COL_LEN]
        width[COL_RESULT] = min(width[COL_RESULT],
                                max(room - width[COL_CHAIN] - width[COL_KEY], self._MINS[COL_RESULT]))
        excess = width[COL_CHAIN] + width[COL_KEY] + width[COL_RESULT] - room
        if excess > 0:
            # dar pencere: Zincir ve Anahtar, payları oranında en dar genişliklerine doğru daralır
            spare = {c: max(0, width[c] - self._MINS[c]) for c in (COL_CHAIN, COL_KEY)}
            total = sum(spare.values())
            if total:
                for c, sp in spare.items():
                    width[c] -= min(sp, -(-excess * sp // total))
        hdr = self.view.horizontalHeader()
        self._fitting = True
        try:
            for col, w in width.items():
                hdr.resizeSection(col, w)
        finally:
            self._fitting = False

    def _section_resized(self, *_a):
        if not self._fitting:
            self._auto_fit = False      # kullanıcı sütunu elle ayarladı: artık dokunulmaz

    def _view_width(self):
        """Tablonun kullanılabilir genişliği (henüz gösterilmediyse pencere genişliğinden tahmin)."""
        if self.view.isVisible():
            return self.view.viewport().width()
        return (max(self.width(), 640) - 2 * self.view.frameWidth()
                - self.view.verticalScrollBar().sizeHint().width())

    def _update_counter(self):
        vis, tot = self.visible_count(), self.total_count()
        self.counter.setText(f"{vis} aday" if vis == tot else f"{vis} / {tot} aday")
        self.count_changed.emit(vis, tot)

    def _show_detail(self):
        c = self.current_candidate()
        has = c is not None
        for b in (self.to_input_btn, self.pin_btn, self.recipe_btn, self.flow_btn):
            b.setEnabled(has)
        if has:
            text = format_flow(c["steps"], self._input)
            # v1.39: çözme adımlarının doğrulaması (dolgu / içerik → tesadüf ihtimali)
            try:
                from core.verify import flow_lines
                vl = flow_lines(c["steps"], self._input)
            except Exception:
                vl = []
            if vl:
                text = "\n".join(vl) + "\n\n" + text
        else:
            text = self._overview()
        if self.detail.toPlainText() != text:
            self.detail.setPlainText(text)

    def _overview(self):
        res = self.model.result()
        if res is None:
            return ""
        lines = ["Bir aday seçin: tüm akışı burada görünür (çift tık / Enter → ayrı pencere).", ""]
        lines += [str(ln) for ln in res.get("profile", [])]
        text = "\n".join(lines)
        if res.get("sweep"):
            text += "\n" + self._sweep_text(res["sweep"])
        return text

    def _emit_selected(self, what):
        c = self.current_candidate()
        if c is None:
            return
        if what == "input":
            self.send_to_input.emit(c["result"])
        elif what == "pin":
            self.pin_requested.emit(c["result"], c["chain"])
        elif what == "recipe":
            self.open_as_recipe.emit(c["steps"], self._input)

    def _emit_flow(self):
        c = self.current_candidate()
        if c is not None:
            self.flow_requested.emit(c["steps"], self._input)

    def _copy_current_cell(self):
        idx = self.view.currentIndex()
        if not idx.isValid():
            return
        value = idx.data(Qt.UserRole)
        QApplication.clipboard().setText(str(value).replace("\x00", "␀"))

    def eventFilter(self, obj, ev):
        if (ev.type() == QEvent.Resize and self._auto_fit and self.model.total()
                and obj is self.view.viewport()):
            self._apply_widths()
        if obj is self.view and ev.type() == QEvent.KeyPress:
            if ev.key() in (Qt.Key_Return, Qt.Key_Enter) and self.current_candidate() is not None:
                self._emit_flow()
                return True
            if ev.matches(QKeySequence.Copy):
                self._copy_current_cell()       # hücrenin TAM değeri (gösterilen 4 096 değil)
                return True
        return super().eventFilter(obj, ev)

    def _on_theme(self):
        try:
            self.counter.setStyleSheet(f"color:{theme.css('muted')};")
            self.view.viewport().update()
        except RuntimeError:
            pass        # pencere silinmiş
