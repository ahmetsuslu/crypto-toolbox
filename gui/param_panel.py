"""Seçili aracın parametrelerine göre form widget'larını dinamik üreten panel.

Ek görünümler (UX planı Aşama 3 / 5 / 10):
  * Etkisiz alanları gizleme: ``Param.active_if(values)`` False olan satır gizlenir, değeri
    ``values()``'ta kalır; altta "N ayar … gizli" notu görünür.
  * İçerik yüksekliği: ``content_height()`` görünen satırların istediği yükseklik; görünür satır
    kümesi değişince ``height_changed`` yayılır (kaydırma alanı buna göre boyutlanır).
  * Genel anahtara bağlı alan: ``set_key_link(metin | None)``; alan salt-okunur, başında zincir
    ikonu. İkona tıklamak ``key_link_toggled(bool)`` yayar; bağı sahibi (ana pencere) değiştirir.
  * Hatalı alan işareti: ``mark_invalid(adlar)`` / ``clear_invalid()``; işaretli alan etkisiz
    olsa da gizlenmez (kullanıcı hatalı ayarı görebilsin).
  * Yön gösterimi: iki seçenekli ``direction`` listesi "Çöz (Decode)" / "Şifrele (Encode)" gösterir;
    iç değer (``Decode`` …) aynen kalır.
"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QFormLayout, QLineEdit, QSpinBox, QDoubleSpinBox,
    QCheckBox, QComboBox, QPlainTextEdit, QLabel, QMenu, QScrollArea, QStyle, QStyleOptionButton,
    QToolButton,
)
from PySide6.QtCore import QEvent, QRectF, Qt, Signal
from PySide6.QtGui import QIcon, QPainter, QPen, QPixmap

import core.operation as _core
from core.operation import Operation, Param
from . import theme

#: İki seçenekli yön listesinin gösterim metinleri (iç değer → görünen)
DIRECTION_TEXT = {
    "Decode": "Çöz (Decode)",
    "Encode": "Şifrele (Encode)",
    "Decrypt": "Çöz (Decrypt)",
    "Encrypt": "Şifrele (Encrypt)",
}
_DIRECTION_PAIRS = ({"Decode", "Encode"}, {"Decrypt", "Encrypt"})

TIP_LINKED = "Genel anahtara bağlı — bağı çözmek için tıklayın"
TIP_UNLINKED = "Genel anahtara bağla"
#: Anahtar alanının sağ tık menüsündeki (klavyeyle: Menü tuşu / Shift+F10) bağ eyleminin metni
MENU_LINKED = "Genel anahtar bağını çöz"
MENU_UNLINKED = "Genel anahtara bağla"

#: Tek satırlık metin olmayan türler (genel anahtar bunlara yazılamaz)
_NOT_SINGLE_LINE = ("bool", "int", "float", "choice", "multiline")


def _is_active(prm: Param, values: dict) -> bool:
    """Parametre bu değerlerle etkili mi? Yüklem yoksa ya da istisna atarsa True."""
    helper = getattr(_core, "is_active", None)
    if callable(helper):
        try:
            return bool(helper(prm, values))
        except Exception:
            return True
    pred = getattr(prm, "active_if", None)
    if pred is None:
        return True
    try:
        return bool(pred(values))
    except Exception:
        return True


def _chain_icon(linked: bool, color) -> QIcon:
    """Zincir ikonu: bağlıyken iç içe geçmiş iki halka; bağsızken iki uca çekilmiş, arası
    belirgin boş iki kısa halka (16 px'te renge bakmadan da ayırt edilir)."""
    icon = QIcon()
    for size in (16, 24, 32):
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(color, max(1.4, size / 9.0))
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.translate(size / 2.0, size / 2.0)
        p.rotate(-45)
        s = float(size)
        h = s * 0.36
        r = h / 2.0
        if linked:
            p.drawRoundedRect(QRectF(-s * 0.44, -h / 2, s * 0.52, h), r, r)
            p.drawRoundedRect(QRectF(-s * 0.08, -h / 2, s * 0.52, h), r, r)
        else:
            # halkalar birbirine değmez; ortada halka boyunun yarısı kadar boşluk kalır
            p.drawRoundedRect(QRectF(-s * 0.50, -h / 2, s * 0.34, h), r, r)
            p.drawRoundedRect(QRectF(s * 0.16, -h / 2, s * 0.34, h), r, r)
        p.end()
        icon.addPixmap(pm)
    return icon


def _exec_menu(menu: QMenu, pos):
    """Bağlam menüsünü açar (testlerde modal döngü yerine taklit edilebilsin diye ayrı)."""
    menu.exec(pos)


class _InvalidFrame(QWidget):
    """Hatalı alanın üstüne çizilen hata rengi çerçeve. Alanın kendi biçemine (yerel görünüm,
    açılır ok, onay kutusu) dokunmaz; fareyi ve odağı alttaki alana bırakır."""

    def __init__(self, field: QWidget):
        super().__init__(field)
        self._field = field
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.NoFocus)
        field.installEventFilter(self)
        self._sync()
        self.show()
        self.raise_()

    @staticmethod
    def color():
        return theme.color("err")

    def _sync(self):
        f = self._field
        if isinstance(f, QCheckBox):
            # Satır boyu uzanan onay kutusunda yalnız kutucuk çerçevelenir
            opt = QStyleOptionButton()
            opt.initFrom(f)
            r = f.style().subElementRect(QStyle.SE_CheckBoxIndicator, opt, f)
            # çocuk pencere alanın dışına taşamaz (kırpılır): alanın sınırlarında kalsın
            self.setGeometry(r.adjusted(-3, -3, 3, 3).intersected(f.rect()))
        else:
            self.setGeometry(f.rect())
        self.raise_()

    def eventFilter(self, obj, ev):
        if obj is self._field and ev.type() in (QEvent.Resize, QEvent.Show, QEvent.StyleChange):
            self._sync()
        return False

    def detach(self):
        self._field.removeEventFilter(self)
        self.hide()
        self.deleteLater()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(self.color(), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 4, 4)
        p.end()


class ParamPanel(QWidget):
    """Bir Operation verildiğinde parametre girişlerini çizer ve değerlerini toplar."""

    changed = Signal()
    #: Görünen satır kümesi (dolayısıyla content_height) değişti
    height_changed = Signal()
    #: Kullanıcı anahtar alanındaki zincir ikonuna tıkladı; argüman istenen YENİ durum
    #: (True = bağla). Panel bağı kendisi değiştirmez: sahibi set_key_link ile uygular.
    key_link_toggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._form = QFormLayout(self)
        self._form.setContentsMargins(8, 8, 8, 8)
        self._widgets: dict[str, tuple[Param, QWidget]] = {}
        self._key_name: str | None = None
        self._key_link: str | None = None       # bağlıyken gösterilen genel anahtar
        self._own_key = ""                      # bağlıyken kullanıcının kendi saklı değeri
        self._link_action = None
        self._invalid: list[str] = []
        self._marks: dict[str, _InvalidFrame] = {}
        self._hidden: list[str] = []
        #: "Gelişmiş" bölümünün aç/kapa düğmesi (aracın gelişmiş alanı varsa); açıklık oturum
        #: boyunca araç değişse de korunur
        self._adv_btn = None
        self._adv_open = False
        #: Panelin kendi biçem verdiği alanlar → o alanın panel dokunmadan önceki stil sayfası
        #: (panel yalnız bunlara dokunur; dışarıdan verilen biçem tema değişiminde silinmez)
        self._styled: dict[str, str] = {}
        #: Gizli alan varken formun altında görünen soluk not (formdan çıkarılsa da silinmez)
        self.hidden_note = QLabel(self)
        self.hidden_note.setObjectName("hidden_note")
        self.hidden_note.setWordWrap(False)
        self.hidden_note.hide()
        self._placeholder = QLabel("Soldan bir araç seçin.")
        self._style_placeholder()
        self._form.addRow(self._placeholder)
        # Panelin kendi gizleme işi, sonradan bağlanan dinleyicilerden (ana pencere) önce çalışır
        self.changed.connect(self._apply_active)
        theme.notifier().changed.connect(self._style_placeholder)
        theme.notifier().changed.connect(self._restyle_all)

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
                if w is self.hidden_note:
                    w.hide()                    # kalıcı not: silinmez, sonraki build yeniden ekler
                elif w is not None:
                    w.deleteLater()
        self._adv_btn = None
        self._widgets.clear()
        self._marks.clear()                     # çerçeveler alanlarıyla birlikte silinir
        self._key_name = None
        self._key_link = None
        self._own_key = ""
        self._link_action = None
        self._invalid = []
        self._hidden = []
        self._styled = {}

    def reset(self):
        """Formu boşaltır ve 'araç seçilmedi' yer tutucusunu gösterir."""
        self._clear()
        self._placeholder = QLabel("Soldan bir araç seçin.")
        self._style_placeholder()
        self._form.addRow(self._placeholder)
        self.height_changed.emit()

    def build(self, op: Operation):
        """Paneli aracın alanlarıyla kurar. Görünür panel kurulum boyunca GİZLENİR: görünür
        bir üste eklenen alanları Qt olay döngüsünde kendiliğinden gösterir
        (QLayout.addChildWidget) ve etkisiz diye gizlenen satırlar yeniden görünürdü."""
        shown = not self.isHidden()
        if shown:
            self.hide()
        try:
            self._build(op)
        finally:
            if shown:
                self.show()

    def _build(self, op: Operation):
        self._clear()
        params = op.params()
        if not params:
            self._form.addRow(QLabel("Bu araç için parametre yok."))
            self.height_changed.emit()
            return
        basic = [prm for prm in params if not getattr(prm, "advanced", False)]
        adv = [prm for prm in params if getattr(prm, "advanced", False)]
        for i, prm in enumerate(basic + adv):
            if adv and i == len(basic):
                btn = QToolButton()
                btn.setObjectName("advancedToggle")
                btn.setCheckable(True)
                btn.setChecked(self._adv_open)
                btn.setAutoRaise(True)
                btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
                btn.setArrowType(Qt.DownArrow if self._adv_open else Qt.RightArrow)
                btn.setText(f"Gelişmiş ({len(adv)} ayar)")
                btn.setToolTip("Arama bütçesi ve sınırları: açınca görünür, kapalıyken de geçerlidir")
                btn.toggled.connect(self._on_advanced)
                self._adv_btn = btn
                self._form.addRow(btn)
            w = self._make_widget(prm)
            self._widgets[prm.name] = (prm, w)
            label = prm.label + ("  ⓘ" if prm.help else "")
            self._form.addRow(label, w)
            if prm.help:
                w.setToolTip(prm.help)
                lbl = self._form.labelForField(w)   # ⓘ işaretinin üzerinde de ipucu çıksın
                if lbl is not None:
                    lbl.setToolTip(prm.help)
        self._key_name = self.key_field(op)
        self._form.addRow(self.hidden_note)
        self._style_note()
        self._apply_active(force=True)

    # ------------------------------------------------------------ gizleme / yükseklik
    def _apply_active(self, force: bool = False):
        """Etkisiz (``active_if`` False) satırları gizler, diğerlerini gösterir. Hatalı olarak
        işaretli alan etkisiz olsa da görünür kalır. Değerlere ve sinyallere dokunmaz; görünür
        satır kümesi değişince (ya da ``force``) height_changed yayar."""
        if not self._widgets:
            return
        vals = self.values()
        active = {name: _is_active(prm, vals) or name in self._invalid
                  for name, (prm, _w) in self._widgets.items()}
        # "Gizli" notu yalnız etkisiz alanları sayar; katlanmış Gelişmiş bölümü ayrıca gösterilir
        hidden = [name for name, vis in active.items() if not vis]
        shown = {name: vis and (self._adv_open or not getattr(prm, "advanced", False)
                                or name in self._invalid)
                 for (name, vis), (prm, _w) in zip(active.items(), self._widgets.values())}
        self._keep_focus(shown)
        for name, (_prm, w) in self._widgets.items():
            # Kurulumda (force) her satıra açıkça uygulanır: görünür panele yeni eklenen satır
            # henüz gösterilmemişken isRowVisible yanıltıcı olabilir
            if force or self._form.isRowVisible(w) != shown[name]:
                self._form.setRowVisible(w, shown[name])
        if hidden != self._hidden or force:
            self._hidden = hidden
            n = len(hidden)
            note = f"{n} ayar bu seçimde etkisiz olduğu için gizli"
            opener = self._opener(vals, hidden) if n else ""
            self.hidden_note.setText(note + (f" — {opener} ile açılır" if opener else ""))
            self._form.setRowVisible(self.hidden_note, n > 0)
            self.height_changed.emit()

    def _on_advanced(self, on):
        self._adv_open = bool(on)
        if self._adv_btn is not None:
            self._adv_btn.setArrowType(Qt.DownArrow if on else Qt.RightArrow)
        self._apply_active(force=True)

    def _opener(self, vals: dict, hidden: list) -> str:
        """Gizli alanların en çoğunu açan tek seçim ("Mod: Manuel"); yoksa "". Görünür açılır
        listelerin diğer seçenekleri denenir (yüklemler saf: değerlere dokunulmaz)."""
        best, best_n = "", 0
        for name, (prm, _w) in self._widgets.items():
            if name in hidden or prm.ptype != "choice" or not prm.choices:
                continue
            for choice in prm.choices:
                if choice == vals.get(name):
                    continue
                trial = dict(vals, **{name: choice})
                n = sum(1 for h in hidden if _is_active(self._widgets[h][0], trial))
                if n > best_n:
                    best, best_n = f"{prm.label}: {choice}", n
        return best

    def _keep_focus(self, shown: dict):
        """Odak gizlenecek bir alandaysa, gizlemeden önce en yakın görünür alana (önce üstteki,
        yoksa alttaki) taşınır — odak gizli alanda ya da panelin dışında kalmasın."""
        fw = self.window().focusWidget()
        if fw is None:
            return
        names = list(self._widgets)
        idx = next((i for i, n in enumerate(names)
                    if not shown[n] and self._form.isRowVisible(self._widgets[n][1])
                    and (fw is self._widgets[n][1] or self._widgets[n][1].isAncestorOf(fw))), None)
        if idx is None:
            return
        for n in names[idx - 1::-1] if idx else []:
            if shown[n]:
                self._widgets[n][1].setFocus(Qt.OtherFocusReason)
                return
        for n in names[idx + 1:]:
            if shown[n]:
                self._widgets[n][1].setFocus(Qt.OtherFocusReason)
                return
        self.setFocus(Qt.OtherFocusReason)

    def hidden_names(self) -> list[str]:
        """Bu seçimde etkisiz olduğu için gizlenen parametre adları (form sırasıyla)."""
        return list(self._hidden)

    def _style_note(self):
        self.hidden_note.setStyleSheet(f"color: {theme.css('muted')};")

    def content_height(self) -> int:
        """Görünen satırların (ve varsa gizli alan notunun) istediği toplam yükseklik — kaydırma
        alanının içerik kadar boyutlanması için."""
        self._form.invalidate()
        return self._form.sizeHint().height()

    @staticmethod
    def num_range(prm: Param):
        """Sayısal parametrenin form alanındaki (alt, üst) sınırı."""
        if prm.ptype == "int":
            return (int(prm.minimum) if prm.minimum is not None else -1_000_000,
                    int(prm.maximum) if prm.maximum is not None else 1_000_000)
        return (prm.minimum if prm.minimum is not None else -1e9,
                prm.maximum if prm.maximum is not None else 1e9)

    @staticmethod
    def _is_direction(prm: Param) -> bool:
        """Yön gösterimi uygulanacak alan mı: adı 'direction', tam iki seçenek, {Decode, Encode}
        ya da {Decrypt, Encrypt}."""
        ch = prm.choices or []
        return prm.name == "direction" and len(ch) == 2 and set(ch) in _DIRECTION_PAIRS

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
            # Ondalık hane: aralık ve varsayılan tek haneyle yazılabiliyorsa 1 (ör. "3,0" sn,
            # "3,0000" değil), değilse 4
            nums = [v for v in (prm.default, prm.minimum, prm.maximum) if v is not None]
            one = all(abs(float(v) * 10 - round(float(v) * 10)) < 1e-9 for v in nums)
            w.setDecimals(1 if one else 4)
            if one:
                w.setSingleStep(0.5)
            w.setValue(float(prm.default or 0))
            w.valueChanged.connect(self.changed)
            return w
        if pt == "choice":
            w = QComboBox()
            if self._is_direction(prm):
                # Görünen metin Türkçe, iç değer (kayıtlarda ve çalıştırmada) aynı kalır
                for c in prm.choices:
                    w.addItem(DIRECTION_TEXT[c], c)
                i = w.findData(prm.default)
                if i >= 0:
                    w.setCurrentIndex(i)
            else:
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

    # ------------------------------------------------------------------ genel anahtar
    #: Genel anahtarın basılacağı alan adları (öncelik sırasıyla)
    _KEYISH = ("key", "password", "pass", "passphrase")

    def _key_widget(self):
        if self._key_name is None:
            return None
        return self._widgets.get(self._key_name)

    def _key_line(self):
        """Genel anahtarın yazılabileceği tek satırlık alan (yoksa None)."""
        item = self._key_widget()
        if item is not None and isinstance(item[1], QLineEdit):
            return item[1]
        return None

    @classmethod
    def key_field(cls, op: Operation):
        """Genel anahtarın yazılacağı parametrenin adı (yoksa None) — form kurmadan.
        Çekirdekte ``key_param`` varsa o kullanılır; yoksa aynı kural burada: ``role == "key"``
        olan ilk parametre, o da yoksa _KEYISH sırasındaki ilk tek satırlık metin alanı."""
        helper = getattr(_core, "key_param", None)
        if callable(helper):
            return helper(op)
        params = op.params()
        for prm in params:
            if getattr(prm, "role", "") == "key":
                return prm.name
        by_name = {prm.name: prm for prm in params}
        for name in cls._KEYISH:
            prm = by_name.get(name)
            if prm is not None and prm.ptype not in _NOT_SINGLE_LINE:
                return name
        return None

    def has_key(self) -> bool:
        # set_key yalnız tek satırlık alana yazabilir; yazamayacağı alan "anahtar" sayılmaz
        return self._key_line() is not None

    def set_key(self, text: str):
        """Genel anahtarı, varsa anahtar/parola alanına yazar (sinyalsiz).
        'key' yoksa 'password'/'pass' alanı da hedeflenir (ör. OpenSSL AES).
        Alan genel anahtara bağlıysa yalnız gösterilen metin değişir; kendi değer korunur."""
        w = self._key_line()
        if w is None:
            return
        if self._key_link is not None:
            self._key_link = "" if text is None else str(text)
        w.blockSignals(True)
        w.setText(text)
        w.blockSignals(False)

    def set_key_link(self, text):
        """Anahtar alanını genel anahtara bağlar (``text`` = gösterilecek genel anahtar) ya da
        ``None`` ile bağı çözer. Bağlıyken alan salt-okunur, soluk zeminli ve başında zincir
        ikonu vardır; ``values()`` kullanıcının kendi değerini döndürür. Sinyal yaymaz.
        Anahtar alanı olmayan araçta hiçbir şey yapmaz."""
        w = self._key_line()
        if w is None:
            return
        if text is not None:
            if self._key_link is None:
                self._own_key = w.text()
            self._key_link = str(text)
            shown = self._key_link
        else:
            if self._key_link is not None:
                shown = self._own_key
            else:
                shown = w.text()
            self._key_link = None
            self._own_key = ""
        w.blockSignals(True)
        w.setReadOnly(self._key_link is not None)
        if w.text() != shown:
            w.setText(shown)
        w.blockSignals(False)
        if self._link_action is None:
            self._link_action = w.addAction(QIcon(), QLineEdit.LeadingPosition)
            self._link_action.triggered.connect(self._on_link_icon)
            w.installEventFilter(self)          # sağ tık / klavye menüsüne aynı eylem eklenir
        self._style_link_action()
        self._restyle(self._key_name)

    def _on_link_icon(self):
        self.key_link_toggled.emit(not self.key_linked())

    def _style_link_action(self):
        a = self._link_action
        if a is None:
            return
        linked = self.key_linked()
        a.setIcon(_chain_icon(linked, theme.color("link" if linked else "muted")))
        a.setText(MENU_LINKED if linked else MENU_UNLINKED)
        a.setToolTip(TIP_LINKED if linked else TIP_UNLINKED)

    def key_menu(self, w: QLineEdit) -> QMenu:
        """Anahtar alanının bağlam menüsü: alanın standart menüsü + zincir ikonunun eylemi.
        Bağı klavyeyle de değiştirebilmek içindir (Menü tuşu / Shift+F10); eylem ikonla aynıdır,
        yani yalnız ``key_link_toggled`` yayar."""
        menu = w.createStandardContextMenu()
        if self._link_action is not None:
            menu.addSeparator()
            menu.addAction(self._link_action)
        return menu

    def eventFilter(self, obj, ev):
        if (ev.type() == QEvent.ContextMenu and self._link_action is not None
                and obj is self._key_line()):
            menu = self.key_menu(obj)
            try:
                _exec_menu(menu, ev.globalPos())
            finally:
                menu.deleteLater()
            return True
        return super().eventFilter(obj, ev)

    def key_linked(self) -> bool:
        """Anahtar alanı genel anahtara bağlı mı?"""
        return self._key_link is not None

    def own_key(self) -> str:
        """Kullanıcının bu alana kendi yazdığı anahtar (bağlıyken de); anahtar alanı yoksa ''."""
        if self._key_link is not None:
            return self._own_key
        w = self._key_line()
        return w.text() if w is not None else ""

    # ------------------------------------------------------------------ hatalı alan
    def mark_invalid(self, names):
        """Verilen alanları hata rengi çerçeveyle işaretler (öncekilerin yerine geçer); ilk
        işaretli alanı, panel bir kaydırma alanındaysa görünür kılar. Bilinmeyen ad yok sayılır;
        tek bir ad dize olarak da verilebilir. Etkisiz olduğu için gizli bir alan işaretlenirse
        satırı işaret kalkana dek görünür (kullanıcı hatalı ayarı görmeli)."""
        if isinstance(names, str):
            names = [names]
        self._invalid = [n for n in dict.fromkeys(names or []) if n in self._widgets]
        for n in [n for n in self._marks if n not in self._invalid]:
            self._marks.pop(n).detach()
        for n in self._invalid:
            if n not in self._marks:
                self._marks[n] = _InvalidFrame(self._widgets[n][1])
        self._apply_active()
        if self._invalid:
            self._ensure_visible(self._widgets[self._invalid[0]][1])

    def clear_invalid(self):
        """Hatalı alan işaretlerini kaldırır."""
        self.mark_invalid([])

    def invalid_names(self) -> list[str]:
        """Şu an hatalı olarak işaretli alan adları."""
        return list(self._invalid)

    def _ensure_visible(self, w: QWidget):
        p = self.parentWidget()
        while p is not None:
            if isinstance(p, QScrollArea):
                p.ensureWidgetVisible(w)
                return
            p = p.parentWidget()

    # ------------------------------------------------------------------ biçem
    def _restyle(self, name):
        """Alanın biçemi durumundan kurulur: bağlı anahtar → soluk zemin (hata çerçevesi ayrı
        bir katmanda çizilir; alanın yerel görünümü bozulmaz). Panel yalnız kendi biçem verdiği
        alana dokunur; alanın önceki stil sayfası korunur ve biçem kalkınca geri yüklenir."""
        item = self._widgets.get(name) if name is not None else None
        if item is None:
            return
        w = item[1]
        rules = []
        if name == self._key_name and self._key_link is not None:
            rules.append(f"background-color: {theme.css('readonly_bg')};")
        if rules:
            base = self._styled.setdefault(name, w.styleSheet())
            cls = w.metaObject().className()
            own = f"{cls} {{ {' '.join(rules)} }}"
            w.setStyleSheet(f"{base}\n{own}" if base else own)
        elif name in self._styled:
            w.setStyleSheet(self._styled.pop(name))

    def _restyle_all(self):
        """Tema değişince rollerden okunan renkler yeniden uygulanır."""
        try:
            self._style_note()
            for name in list(self._styled):
                self._restyle(name)
            for mark in self._marks.values():
                mark.update()
            self._style_link_action()
        except RuntimeError:
            pass        # panel ya da alanları silinmiş

    # ------------------------------------------------------------------ değerler
    def set_values(self, values: dict):
        """Kayıtlı değerleri widget'lara yükler (sinyal yaymadan). Türü uymayan değer o alanı
        olduğu gibi bırakır; diğer alanların yüklenmesini ve sinyalleri engellemez.
        Anahtar alanı genel anahtara bağlıysa kendi saklı değer güncellenir, görünen metin değişmez."""
        for name, (prm, w) in self._widgets.items():
            if name not in values:
                continue
            if name == self._key_name and self._key_link is not None:
                v = values[name]
                self._own_key = "" if v is None else str(v)
                continue
            w.blockSignals(True)
            try:
                self._load_value(w, values[name])
            except Exception:
                pass                    # bozuk/eski kayıt: alan mevcut değerinde kalır
            finally:
                w.blockSignals(False)
        self._apply_active()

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
            i = w.findData(v)           # yön gösterimi: iç değer öğe verisinde
            if i < 0:
                i = w.findText(v)
            if i < 0:
                # Listede olmayan (eski sürümden kalan) seçenek: sessizce varsayılanı
                # göstermek yerine çalışan değeri göster — gösterilen = çalıştırılan.
                w.addItem(v, v if w.itemData(0) is not None else None)
                i = w.count() - 1
            w.setCurrentIndex(i)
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
                data = w.currentData()
                out[name] = data if isinstance(data, str) else w.currentText()
            elif isinstance(w, QPlainTextEdit):
                out[name] = w.toPlainText()
            elif name == self._key_name and self._key_link is not None:
                out[name] = self._own_key       # genel anahtar çalıştırmada ayrıca çözümlenir
            else:
                out[name] = w.text()
        return out
