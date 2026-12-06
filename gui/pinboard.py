"""Sağ taraftaki kalıcı 'Pano': sürükle-bırak ile metin biriktir, not al.

- Girdi/çıktıdan seçilen metni panoya sürükleyip bırakabilir (ya da
  'Panoya' butonuyla ekleyebilirsiniz).
- Her maddenin yanına not yazılır.
- Maddeler ve notlar diske (JSON) kaydedilir; uygulama kapanıp açılınca durur.
"""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPlainTextEdit, QPushButton, QLabel,
    QScrollArea, QFrame,
)

STORE = Path.home() / ".crypto_toolbox" / "pinboard.json"


class PinnedItem(QFrame):
    removed = Signal(object)
    edited = Signal()
    to_input = Signal(str)
    to_global_key = Signal(str)

    def __init__(self, text: str, note: str = "", parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.StyledPanel)
        self.text = text
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)

        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(4)

        self.snippet = QPlainTextEdit()
        self.snippet.setPlainText(text)
        self.snippet.setReadOnly(True)
        self.snippet.setFont(mono)
        self.snippet.setFixedHeight(58)
        self.snippet.setToolTip(text)
        v.addWidget(self.snippet)

        self.note = QPlainTextEdit()
        self.note.setPlainText(note)
        self.note.setPlaceholderText("Not ekle…")
        self.note.setFixedHeight(46)
        self.note.textChanged.connect(self.edited)
        v.addWidget(self.note)

        row = QHBoxLayout()
        row.setSpacing(4)
        send = QPushButton("↦ Girdiye")
        gkey = QPushButton("↦ Gen.anahtar")
        gkey.setToolTip("Bu metni genel anahtar yapar")
        copy = QPushButton("⧉")
        copy.setToolTip("Metni panoya (sistem) kopyala")
        dele = QPushButton("✕")
        dele.setToolTip("Bu maddeyi sil")
        for b in (send, gkey, copy, dele):
            b.setMaximumHeight(24)
        copy.setMaximumWidth(34)
        dele.setMaximumWidth(34)
        send.clicked.connect(lambda: self.to_input.emit(self.text))
        gkey.clicked.connect(lambda: self.to_global_key.emit(self.text))
        copy.clicked.connect(self._copy)
        dele.clicked.connect(lambda: self.removed.emit(self))
        row.addWidget(send)
        row.addWidget(gkey)
        row.addStretch()
        row.addWidget(copy)
        row.addWidget(dele)
        v.addLayout(row)

    def _copy(self):
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(self.text)

    def data(self) -> dict:
        return {"text": self.text, "note": self.note.toPlainText()}


class PinboardPanel(QWidget):
    send_to_input = Signal(str)
    send_to_global_key = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.items: list[PinnedItem] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(4)

        hint = QLabel("Seçili metni buraya sürükleyin\nveya 📌 Panoya butonunu kullanın.")
        hint.setStyleSheet("color:#888;")
        hint.setWordWrap(True)
        outer.addWidget(hint)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setAcceptDrops(True)
        self.container = QWidget()
        self.container.setAcceptDrops(True)
        self.vbox = QVBoxLayout(self.container)
        self.vbox.setContentsMargins(2, 2, 2, 2)
        self.vbox.setSpacing(6)
        self.vbox.addStretch()
        self.scroll.setWidget(self.container)
        outer.addWidget(self.scroll, 1)

        clear = QPushButton("Panoyu temizle")
        clear.clicked.connect(self.clear_all)
        outer.addWidget(clear)

        self.load()

    # ----------------------------------------------------------- sürükle-bırak
    def dragEnterEvent(self, e):
        if e.mimeData().hasText():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasText():
            e.acceptProposedAction()

    def dropEvent(self, e):
        txt = e.mimeData().text()
        if txt and txt.strip():
            self.add_item(txt.replace(" ", "\n"))
            e.acceptProposedAction()

    # -------------------------------------------------------------- madde yönetimi
    def add_item(self, text: str, note: str = "", save: bool = True):
        text = text.rstrip("\n")
        if not text:
            return
        item = PinnedItem(text, note)
        item.removed.connect(self._remove)
        item.edited.connect(self.save)
        item.to_input.connect(self.send_to_input)
        item.to_global_key.connect(self.send_to_global_key)
        self.items.append(item)
        # stretch'ten önce ekle (en sona)
        self.vbox.insertWidget(self.vbox.count() - 1, item)
        if save:
            self.save()

    def _remove(self, item: PinnedItem):
        if item in self.items:
            self.items.remove(item)
            item.setParent(None)
            item.deleteLater()
            self.save()

    def all_texts(self) -> list[str]:
        """Panodaki tüm maddelerin metinleri (brute-force anahtar adayları)."""
        return [it.text for it in self.items if it.text.strip()]

    def clear_all(self):
        for item in list(self.items):
            item.setParent(None)
            item.deleteLater()
        self.items.clear()
        self.save()

    # ------------------------------------------------------------- kalıcılık
    def save(self):
        try:
            STORE.parent.mkdir(parents=True, exist_ok=True)
            data = [it.data() for it in self.items]
            STORE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass  # kayıt başarısızsa sessizce geç

    def load(self):
        try:
            if STORE.exists():
                data = json.loads(STORE.read_text(encoding="utf-8"))
                for entry in data:
                    self.add_item(entry.get("text", ""), entry.get("note", ""), save=False)
        except Exception:
            pass
