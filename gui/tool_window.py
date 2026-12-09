"""Yardımcı pencerelerin ortak tabanı (Tam Brute-Force, çözüm akışı, Spiral görünümü…).

``ToolWindow(name, title, parent=None)``:

- Büyüt / küçült / kapat düğmeli gerçek pencere (bağlam yardımı "?" düğmesi yok).
- Konum ve boyut QSettings ``dlg/<name>/geometry`` anahtarında saklanır: pencere kapatılırken
  (X, Esc, "Kapat", ``accept``/``reject``) kaydedilir, ilk gösterilişte geri yüklenir. Alt
  sınıfın kurucuda verdiği ``resize`` yalnız kayıt yokken geçerlidir.
- Hiçbir ``QPushButton`` "otomatik varsayılan" değildir: Enter bir düğmeyi kendiliğinden
  tetiklemez (bir düğmeyi açıkça ``setDefault(True)`` yapan alt sınıf bunu bilerek seçer).
- Standart alt satır: ``add_button(text, slot, role=...)``. ``role="start"`` düğmeyi satırın
  soluna (birincil eylemler), ``role="end"`` (varsayılan) sağına koyar.
- Esc davranışı alt sınıfa bırakılır (QDialog'un olağan davranışı: ``reject``).

İçerik ``self.body`` (QVBoxLayout) içine eklenir; alt satır her zaman en alttadır.
"""
from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QVBoxLayout

from .settings import settings

#: Alt satırda düğmenin yeri
ROLE_START = "start"
ROLE_END = "end"


def _signal_method(obj, name):
    """``obj``'nin ``name`` adlı sinyalinin QMetaMethod'u (yoksa None)."""
    try:
        mo = obj.metaObject()
        for i in range(mo.methodCount()):
            m = mo.method(i)
            if m.methodType() == m.MethodType.Signal and bytes(m.name()).decode() == name:
                return m
    except (RuntimeError, AttributeError):
        pass
    return None


def signal_connected(obj, name) -> bool:
    """``obj``'nin ``name`` adlı sinyalini dinleyen (bağlı) bir alıcı var mı.

    Dışarıya iş devreden eylem düğmeleri (ör. "Girdiye gönder") dinleyen yokken gizlenir:
    tıklanınca hiçbir şey olmayan düğme gösterilmez.
    """
    m = _signal_method(obj, name)
    try:
        return m is not None and bool(obj.isSignalConnected(m))
    except RuntimeError:
        return False


def sync_action_buttons(buttons, owner, fallback=None):
    """``buttons``: {sinyal adı: düğme}. Sinyalin alıcısı yoksa düğme gizlenir.

    Sinyal ``owner``'da aranır; ``owner`` yoksa ya da bu adla sinyali yoksa ``fallback``'te.
    """
    for name, btn in buttons.items():
        src = owner if owner is not None and _signal_method(owner, name) is not None else fallback
        btn.setVisible(src is not None and signal_connected(src, name))


class ToolWindow(QDialog):
    def __init__(self, name, title, parent=None):
        super().__init__(parent)
        self._name = str(name)
        self._geometry_restored = False
        self.setWindowTitle(title)
        # Açık süsleme listesi (CustomizeWindowHint): başlık, sistem menüsü, küçült/büyüt, kapat;
        # bağlam yardımı ("?") yok. Pencere türü Dialog kalır (üst pencerenin üstünde durur).
        self.setWindowFlags(Qt.Dialog | Qt.CustomizeWindowHint | Qt.WindowTitleHint
                            | Qt.WindowSystemMenuHint | Qt.WindowMinMaxButtonsHint
                            | Qt.WindowCloseButtonHint)

        root = QVBoxLayout(self)
        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        root.addLayout(self.body, 1)
        self.buttons = QHBoxLayout()
        self.buttons.addStretch(1)
        self._n_start = 0           # alt satırda esnekliğin solundaki düğme sayısı
        root.addLayout(self.buttons)

    # ------------------------------------------------------------ alt satır
    def add_button(self, text, slot=None, role=ROLE_END, tip="") -> QPushButton:
        """Alt satıra düğme ekler (``autoDefault`` kapalı) ve döndürür.

        ``slot`` verilirse ``clicked``'e bağlanır. ``role``: ``"start"`` (solda, eklenme
        sırasıyla) ya da ``"end"`` (sağda, eklenme sırasıyla).
        """
        b = QPushButton(text, self)
        b.setAutoDefault(False)
        if tip:
            b.setToolTip(tip)
        if slot is not None:
            b.clicked.connect(slot)
        if role == ROLE_START:
            self.buttons.insertWidget(self._n_start, b)
            self._n_start += 1
        elif role == ROLE_END:
            self.buttons.addWidget(b)
        else:
            raise ValueError(f"bilinmeyen düğme yeri: {role!r}")
        return b

    def disable_auto_default(self):
        """Penceredeki TÜM düğmelerin ``autoDefault``'unu kapatır (sonradan eklenenler dahil)."""
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)

    # ------------------------------------------------------------ geometri
    def settings_key(self) -> str:
        """Geometrinin saklandığı QSettings anahtarı."""
        return f"dlg/{self._name}/geometry"

    def save_geometry(self):
        """Konum ve boyutu kaydeder; kayıt yeri yazılamıyorsa sessizce geçer."""
        try:
            s = settings()
            s.setValue(self.settings_key(), self.saveGeometry())
            s.sync()
        except Exception:
            pass

    def restore_geometry(self) -> bool:
        """Kayıtlı konum/boyutu uygular. Kayıt yoksa ya da bozuksa False (pencere olduğu gibi kalır)."""
        try:
            value = settings().value(self.settings_key())
        except Exception:
            return False
        if not isinstance(value, QByteArray) or value.isEmpty():
            return False
        try:
            return bool(self.restoreGeometry(value))
        except Exception:
            return False

    # ------------------------------------------------------------ Qt olayları
    def setVisible(self, visible):
        if visible:
            self.disable_auto_default()
            if not self._geometry_restored:
                # ilk gösterilişte (alt sınıfın kurucusu varsayılan boyutu verdikten SONRA)
                self._geometry_restored = True
                self.restore_geometry()
        super().setVisible(visible)

    def done(self, r):
        # Esc → reject → done; "Kapat"/accept da buradan geçer (closeEvent çağrılmayabilir)
        if self.isVisible():
            self.save_geometry()
        super().done(r)

    def closeEvent(self, e):
        if self.isVisible():
            self.save_geometry()
        super().closeEvent(e)
