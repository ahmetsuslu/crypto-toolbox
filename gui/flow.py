"""Bir adayın tüm akışını (adım adım) gösteren pencere ve ortak akış metni.

Bir sonuca tıklanınca açılır: girdiden başlayarak her adımda hangi algoritmanın
hangi parametreyle uygulandığı ve o adımın tam sonucu gösterilir (kısaltma yok).
Pencere yeniden kullanılabilir: set_flow() var olan pencereyi yeni akışla doldurur.

``format_flow`` metni pencere ile aday tablosunun ayrıntı paneli için ortaktır. Adım
``(algoritma, parametre metni, sonuç)`` üçlüsü ya da dördüncü öğesi
``{"op": kayıt adı, "values": tam parametre sözlüğü}`` olan dörtlüdür.
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QPlainTextEdit

from .tool_window import ROLE_START, ToolWindow, sync_action_buttons


def _spec(step):
    """Adımın isteğe bağlı dördüncü öğesi (sözlük değilse None)."""
    if len(step) > 3 and isinstance(step[3], dict):
        return step[3]
    return None


def chain_name(steps) -> str:
    """Zincirin adı: algoritma adları sırayla (``Base64 → ROT13``)."""
    return " → ".join(str(step[0]) for step in (steps or []))


def _full_params(step, params):
    """Dördüncü öğedeki TAM parametrelerden, parametre metninde tam geçmeyenler (ör. eski
    biçimde kısaltılmış anahtar) ``ad=değer`` olarak; hepsi metinde varsa boş."""
    spec = _spec(step)
    values = spec.get("values") if spec else None
    shown = str(params or "")
    if not isinstance(values, dict) or "…" not in shown:
        return ""
    missing = []
    for name, value in values.items():
        text = value if isinstance(value, str) else None
        if text and text not in shown:
            missing.append(f"{name}={text}")
    return ", ".join(missing)


def format_flow(steps, input_text="") -> str:
    """Akışın düz metni: girdi, her adım (algoritma, parametre, tam sonuç), nihai sonuç.

    Hiçbir metin kısaltılmaz; satır sonları ``⏎`` ile tek satırda gösterilir.
    """
    steps = list(steps or [])
    lines = [f"Tam akış — {len(steps)} adım", ""]
    if input_text:
        lines.append("GİRDİ:")
        lines.append("  " + str(input_text).replace("\n", "⏎"))
        lines.append("")
    for i, step in enumerate(steps, 1):
        algo, params, res, *_rest = step
        pstr = f"  [{params}]" if params and params != "—" else ""
        lines.append(f"ADIM {i} — {algo}{pstr}")
        full = _full_params(step, params)
        if full:
            lines.append(f"  tam parametreler: {full}".replace("\n", "⏎"))
        lines.append("  ↳ " + str(res).replace("\n", "⏎"))
        lines.append("")
    final = str(steps[-1][2]) if steps else ""
    lines.append("NİHAİ SONUÇ:")
    lines.append("  " + final.replace("\n", "⏎"))
    return "\n".join(lines)


class FlowDialog(ToolWindow):
    #: Nihai sonucu girdiye gönder
    send_to_input = Signal(str)
    #: Nihai sonucu Pano'ya ekle: (metin, not = zincir adı)
    pin_requested = Signal(str, str)
    #: Akışı reçete olarak aç: (adımlar, girdi)
    open_as_recipe = Signal(list, str)

    def __init__(self, steps, input_text="", parent=None):
        super().__init__("flow", "Çözüm akışı", parent)
        self.resize(820, 560)
        self._steps = []
        self._input = ""

        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)
        self.view = QPlainTextEdit()
        from .rawfont import RawHighlighter
        self._raw_hl = RawHighlighter(self.view.document())   # ham baytları boyar
        self.view.setReadOnly(True)
        self.view.setFont(mono)
        self.body.addWidget(self.view, 1)

        self.to_input_btn = self.add_button(
            "Nihai sonucu girdiye", lambda: self.send_to_input.emit(self.final_text()), ROLE_START,
            tip="Nihai sonucu ana penceredeki girdi kutusuna yazar")
        self.pin_btn = self.add_button(
            "Pano'ya ekle", lambda: self.pin_requested.emit(self.final_text(), chain_name(self._steps)),
            ROLE_START, tip="Nihai sonucu zincir adıyla birlikte Pano'ya ekler")
        self.recipe_btn = self.add_button(
            "Reçete olarak aç", lambda: self.open_as_recipe.emit(list(self._steps), self._input),
            ROLE_START, tip="Akışın adımlarını reçete olarak kurar")
        self.add_button("Nihai sonucu kopyala",
                        lambda: QApplication.clipboard().setText(self.final_text()))
        self.add_button("Tüm akışı kopyala",
                        lambda: QApplication.clipboard().setText(self.view.toPlainText()))
        self.add_button("Kapat", self.accept)
        self._action_owner = None

        self.set_flow(steps, input_text)

    def sync_actions(self, owner=None):
        """Dışarıya iş devreden düğmeler ("Nihai sonucu girdiye", "Pano'ya ekle", "Reçete olarak
        aç") sinyallerini dinleyen yoksa gizlenir. ``owner`` verilirse (ör. sinyalleri kendi
        sinyallerine aktaran pencere) dinleyen orada aranır. Gösterilişte kendiliğinden çağrılır."""
        if owner is not None:
            self._action_owner = owner
        sync_action_buttons({"send_to_input": self.to_input_btn, "pin_requested": self.pin_btn,
                             "open_as_recipe": self.recipe_btn}, self._action_owner, self)

    def showEvent(self, e):
        self.sync_actions()
        super().showEvent(e)

    def steps(self) -> list:
        """Gösterilen akışın adımları (kopya)."""
        return list(self._steps)

    def input_text(self) -> str:
        """Gösterilen akışın girdisi."""
        return self._input

    def final_text(self) -> str:
        """Gösterilen akışın nihai sonucu (akış boşsa boş metin)."""
        return str(self._steps[-1][2]) if self._steps else ""

    def set_flow(self, steps, input_text=""):
        """Pencereyi verilen akışla (yeniden) doldurur; açık pencere yeniden kullanılabilir."""
        self._steps = list(steps or [])
        self._input = input_text or ""
        self.view.setPlainText(format_flow(self._steps, self._input))
        has = bool(self._steps)
        for b in (self.to_input_btn, self.pin_btn, self.recipe_btn):
            b.setEnabled(has)
