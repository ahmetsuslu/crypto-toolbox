"""Sağ taraftaki kalıcı 'Pano': sürükle-bırak ile metin biriktir, not al.

- Girdi/çıktıdan seçilen metni panoya sürükleyip bırakabilir (ya da
  'Panoya' butonuyla ekleyebilirsiniz).
- Her maddenin yanına not yazılır.
- Maddeler ve notlar diske (JSON) kaydedilir; uygulama kapanıp açılınca durur.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPlainTextEdit, QPushButton, QLabel,
    QScrollArea, QFrame, QMessageBox, QApplication,
)

from core.appdirs import pinboard_path
from . import theme

STORE = pinboard_path()   # CRYPTO_TOOLBOX_HOME ayarlıysa o klasörde


class _NoteEdit(QPlainTextEdit):
    """Madde notu: başka bir kutudan sürüklenip bırakılan metin nota KOPYALANIR.

    Düzenlenebilir kutudan sürüklemede önerilen eylem "taşı"dır; olduğu gibi kabul edilirse
    Qt seçili metni kaynak kutudan (ör. Girdi) siler. Notun kendi içindeki sürükleme taşıma kalır.

    Tab nota sekme yazmaz, odağı sonraki alana geçirir (klavye zinciri notta takılmasın).
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTabChangesFocus(True)

    def _copy_if_foreign(self, e):
        if e.isAccepted() and e.source() not in (self, self.viewport()):
            e.setDropAction(Qt.CopyAction)
            e.accept()

    def dragEnterEvent(self, e):
        super().dragEnterEvent(e)
        self._copy_if_foreign(e)

    def dragMoveEvent(self, e):
        super().dragMoveEvent(e)
        self._copy_if_foreign(e)

    def dropEvent(self, e):
        super().dropEvent(e)
        self._copy_if_foreign(e)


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

        self.note = _NoteEdit()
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
    #: (ileti) — pano dosyası okunamadı / kaydedilemedi
    storage_problem = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.items: list[PinnedItem] = []
        self._load_warn = ""
        self._save_warn = ""
        # Not yazarken her tuşta tüm dosyayı yeniden yazma: yazma durunca bir kez kaydet
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(500)
        self._save_timer.timeout.connect(self.save)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.flush)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(4)

        self.hint = QLabel("Seçili metni buraya sürükleyin\nveya 📌 Panoya butonunu kullanın.")
        self.hint.setWordWrap(True)
        outer.addWidget(self.hint)

        self.warn = QLabel()     # yalnız kayıt/yükleme sorununda görünür
        self.warn.setWordWrap(True)
        self.warn.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.warn.hide()
        outer.addWidget(self.warn)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setAcceptDrops(True)
        # Görünmeyen Tab durağı olmasın: odak maddelerin metin alanlarına gider, QScrollArea odaklanan
        # çocuğu kendisi görünür kaydırır; tekerlek kaydırması odak istemez.
        self.scroll.setFocusPolicy(Qt.NoFocus)
        self.container = QWidget()
        self.container.setAcceptDrops(True)
        self.vbox = QVBoxLayout(self.container)
        self.vbox.setContentsMargins(2, 2, 2, 2)
        self.vbox.setSpacing(6)
        self.vbox.addStretch()
        self.scroll.setWidget(self.container)
        outer.addWidget(self.scroll, 1)

        self.clear_btn = QPushButton("Panoyu boşalt…")
        self.clear_btn.setToolTip("Tüm maddeleri ve notları siler (önce sorar; pano dosyası yedeklenir)")
        self.clear_btn.clicked.connect(self._confirm_clear)
        outer.addWidget(self.clear_btn)

        self._apply_colors()
        theme.notifier().changed.connect(self._apply_colors)
        self.load()

    def _apply_colors(self):
        """Yönerge soluk ('muted'), uyarı hata ('err') renginde; tema değişince yeniden uygulanır."""
        self.hint.setStyleSheet(f"color:{theme.css('muted')};")
        self.warn.setStyleSheet(f"color:{theme.css('err')};")

    # ----------------------------------------------------------- sürükle-bırak
    # Her zaman KOPYALA: düzenlenebilir kutudan sürüklemede önerilen eylem "taşı"dır;
    # kabul edilirse Qt seçili metni kaynak kutudan siler.
    def dragEnterEvent(self, e):
        if e.mimeData().hasText():
            e.setDropAction(Qt.CopyAction)
            e.accept()

    def dragMoveEvent(self, e):
        if e.mimeData().hasText():
            e.setDropAction(Qt.CopyAction)
            e.accept()

    def dropEvent(self, e):
        txt = e.mimeData().text()
        if txt and txt.strip():
            self.add_item(txt.replace("\u2029", "\n"))   # Qt'nin paragraf ayırıcısı → satır sonu
            e.setDropAction(Qt.CopyAction)
            e.accept()

    # -------------------------------------------------------------- madde yönetimi
    def add_item(self, text: str, note: str = "", save: bool = True):
        text = text.rstrip("\n")
        if not text:
            return
        item = PinnedItem(text, note)
        item.removed.connect(self._remove)
        item.edited.connect(self._save_timer.start)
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

    def _confirm_clear(self):
        """'Panoyu boşalt…' butonu: önce sorar; silmeden önce pano dosyasını yedekler.

        Yedek adı soruda yazar. "Hayır" → hiçbir şey (yedek dahil) değişmez.
        """
        if not self.items:
            return
        self.save()     # bekleyen not dahil: yedek ekrandakinin aynısı olsun
        try:
            raw = STORE.read_bytes()
        except Exception:
            raw = json.dumps([it.data() for it in self.items], ensure_ascii=False, indent=2).encode("utf-8")
        target = self._backup_target(raw)
        where = (f"Silmeden önce pano '{target.name}' adıyla yedeklenir ({target.parent})."
                 if target is not None else "Pano yedeklenemeyecek.")
        ans = QMessageBox.question(
            self, "Panoyu boşalt",
            f"Panodaki {len(self.items)} madde ve notları silinsin mi?\n\n{where}",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ans != QMessageBox.Yes:
            return
        if target is None or self._backup(raw, target) is None:
            self._set_warn(save="Pano yedeklenemediği için boşaltılmadı.")
            return
        self.clear_all()

    # ------------------------------------------------------------- kalıcılık
    def _set_warn(self, load=None, save=None):
        if load is not None:
            self._load_warn = load
        if save is not None:
            self._save_warn = save
        msgs = [m for m in (self._load_warn, self._save_warn) if m]
        self.warn.setText("\n".join("⚠ " + m for m in msgs))
        self.warn.setVisible(bool(msgs))
        new = load or save
        if new:
            self.storage_problem.emit(new)

    def save(self):
        self._save_timer.stop()
        try:
            STORE.parent.mkdir(parents=True, exist_ok=True)
            data = [it.data() for it in self.items]
            # Önce geçici dosyaya yaz, sonra atomik değiştir: yazım yarıda kesilirse eski dosya durur
            tmp = STORE.with_name(STORE.name + ".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(json.dumps(data, ensure_ascii=False, indent=2))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, STORE)
        except Exception as ex:
            self._set_warn(save=f"Pano kaydedilemedi: {ex}")
        else:
            if self._save_warn:
                self._set_warn(save="")

    def flush(self):
        """Bekleyen (geciktirilmiş) not kaydını hemen yazar."""
        if self._save_timer.isActive():
            self.save()

    def hideEvent(self, e):
        self.flush()    # pencere kapanırken son yazılan not kaybolmasın
        super().hideEvent(e)

    @staticmethod
    def _backup_target(raw: bytes):
        """`raw` içeriğinin yedekleneceği yol: pinboard.json.bak; o ad başka içerikle doluysa
        zaman damgalı ad. Dosya yazılmaz. Belirlenemezse None."""
        try:
            bak = STORE.with_name(STORE.name + ".bak")
            if bak.exists() and bak.read_bytes() != raw:
                bak = STORE.with_name(f"{STORE.name}.{time.strftime('%Y%m%d-%H%M%S')}.bak")
            return bak
        except Exception:
            return None

    def _backup(self, raw: bytes, target=None):
        """Pano dosyasının içeriğini (okunamayan dosya ya da boşaltılan pano) yedekler; yedeğin
        yolunu döndürür (yazılamazsa None). Aynı içerikli yedek zaten varsa yeniden yazılmaz."""
        try:
            bak = target if target is not None else self._backup_target(raw)
            if bak is None:
                return None
            if not (bak.exists() and bak.read_bytes() == raw):
                bak.write_bytes(raw)
            return bak
        except Exception:
            return None

    def load(self):
        try:
            if not STORE.exists():
                return
            raw = STORE.read_bytes()
        except Exception as ex:
            self._set_warn(load=f"Pano dosyası okunamadı: {ex}")
            return
        if not raw.strip():
            return      # boş dosya = boş pano
        bad = 0
        try:
            data = json.loads(raw.decode("utf-8-sig"))
            if not isinstance(data, list):
                raise ValueError("kök öğe liste değil")
        except Exception:
            data, bad = [], -1
        for entry in data:
            # Kayıtlar tek tek doğrulanır: bozuk bir kayıt diğerlerinin yüklenmesini engellemez
            text = entry.get("text") if isinstance(entry, dict) else None
            if not isinstance(text, str):
                bad += 1
                continue
            note = entry.get("note", "")
            self.add_item(text, note if isinstance(note, str) else "", save=False)
        if bad:
            # Sonraki ilk kayıt dosyanın üzerine yazacağı için özgün içerik saklanır
            bak = self._backup(raw)
            what = "Pano dosyası çözülemedi" if bad < 0 else f"Pano dosyasında {bad} bozuk kayıt atlandı"
            self._set_warn(load=what + (f"; özgün dosya '{bak.name}' adıyla yedeklendi ({bak.parent})."
                                        if bak else "; yedeği de alınamadı."))
