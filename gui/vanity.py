"""Özel (vanity) Bitcoin adresi üretme penceresi.

Rastgele özel anahtar üretir, adresini hesaplar ve istenen önekle (ör. ``1GSMG``) başlayana
kadar dener — yani üretim değil ARAMA'dır; zorluk önek uzunluğuyla üstel artar. Arama arka plan
iş parçacığındadır (``VanityWorker``); pencere ilerleme ve Durdur sağlar.

GÜVENLİK: üretilen özel anahtar gerçek paraya erişimdir. Anahtarlar yalnız bellekte/ekranda
tutulur, hiçbir yere yazılmaz; pencere kullanıcıyı uyarır. Anahtar üretimi ``secrets`` ile
(kriptografik olarak güvenli) yapılır.
"""
from __future__ import annotations

import atexit
import secrets
import time as _time

from PySide6.QtCore import QThread, Signal, QTimer, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QProgressBar, QWidget,
)

from core.ops import bitcoin as btc
from .tool_window import ROLE_START, ToolWindow

_LIVE = set()


def _wait_workers():
    for w in list(_LIVE):
        try:
            w.requestInterruption()
            w.wait(2000)
        except Exception:
            pass


atexit.register(_wait_workers)


#: Adres türü → (etiket, sabit ön ek, aranabilir alfabe, "karakter başına" zorluk tabanı)
_BECH_CHARSET = set("qpzry9x8gf2tvdw0s3jn54khce6mua7l")
_B58_CHARSET = set(btc._B58)


def prefix_check(kind: str, user_prefix: str, case_sensitive: bool):
    """İstenen öneki doğrular; (sabit_ön_ek, aranan_kısım, zorluk_tabanı, hata) döndürür.

    kind: "p2pkh" (1…) ya da "bech32" (bc1q…). Hata varsa son öğe mesajdır, diğerleri None."""
    up = user_prefix.strip()
    if kind == "bech32":
        fixed = "bc1q"
        want = up
        if want.lower().startswith("bc1q"):
            want = want[4:]
        elif want.lower().startswith("bc1"):
            want = want[3:]
        want = want.lower()         # bech32 yalnız küçük harf
        bad = [c for c in want if c not in _BECH_CHARSET]
        if bad:
            return None, None, None, (f"bech32 adreslerde şu karakterler yok: {''.join(sorted(set(bad)))} "
                                      "(alfabe: qpzry9x8gf2tvdw0s3jn54khce6mua7l; büyük harf ve 1 b i o yok)")
        return fixed, want, 32, None
    # p2pkh
    fixed = "1"
    want = up[1:] if up.startswith("1") else up
    probe = want if case_sensitive else want
    bad = [c for c in want if c not in _B58_CHARSET]
    if bad:
        return None, None, None, (f"Base58'de olmayan karakter: {''.join(sorted(set(bad)))} "
                                  "(0 O I l yoktur)")
    return fixed, want, 58, None


class VanityWorker(QThread):
    progress = Signal(int, float)           # (denenen, hız/sn)
    found = Signal(str, str, str)           # (adres, özel anahtar hex, WIF)
    done = Signal(str)                      # durma nedeni

    def __init__(self, kind, want, case_sensitive, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.want = want if case_sensitive else want.lower()
        self.case_sensitive = case_sensitive
        self._tries = 0
        self.finished.connect(lambda: _LIVE.discard(self))

    def _match(self, addr: str) -> bool:
        body = addr[len(self._fixed):]
        if not self.case_sensitive:
            body = body.lower()
        return body.startswith(self.want)

    def run(self):
        _LIVE.add(self)
        self._fixed = "bc1q" if self.kind == "bech32" else "1"
        t0 = _time.monotonic()
        last = t0
        n = 0
        try:
            while not self.isInterruptionRequested():
                priv = secrets.token_bytes(32)
                d = int.from_bytes(priv, "big")
                if not 1 <= d < btc._N:
                    continue
                pub = btc.pubkey_from_priv(priv, True)
                addr = (btc.p2wpkh_address(pub) if self.kind == "bech32"
                        else btc.p2pkh_address(pub))
                n += 1
                if self._match(addr):
                    self.found.emit(addr, priv.hex(), btc.wif_encode(priv, True))
                now = _time.monotonic()
                if now - last >= 0.25:
                    self.progress.emit(n, n / max(1e-6, now - t0))
                    last = now
        except Exception as e:                  # pragma: no cover
            self.done.emit(f"hata: {e}")
            return
        self.done.emit("durduruldu")


def _fmt_duration(sec: float) -> str:
    if sec < 1:
        return "bir saniyeden az"
    if sec < 90:
        return f"~{round(sec)} saniye"
    if sec < 5400:
        return f"~{round(sec / 60)} dakika"
    if sec < 172800:
        return f"~{sec / 3600:.1f} saat".replace(".", ",")
    return f"~{round(sec / 86400)} gün"


class VanityDialog(ToolWindow):
    #: (adres, özel anahtar hex, WIF) — "Girdiye gönder" için ana pencere bağlanır
    send_to_input = Signal(str)

    def __init__(self, parent=None, rate_hint=0):
        super().__init__("vanity", "Özel (vanity) adres üret", parent)
        self._rate_hint = rate_hint or 1500      # ölçülene kadar kaba tahmin (saf Python)
        self.worker = None
        self._results = []
        self.resize(760, 560)
        self._build()
        self._estimate()

    def _build(self):
        row = QHBoxLayout()
        row.addWidget(QLabel("Önek:"))
        self.prefix = QLineEdit()
        self.prefix.setPlaceholderText("örn. GSMG  (adres 1GSMG… ile başlar)")
        self.prefix.textChanged.connect(self._estimate)
        row.addWidget(self.prefix, 1)
        row.addWidget(QLabel("Tür:"))
        self.kind = QComboBox()
        self.kind.addItems(["P2PKH (1…)", "SegWit (bc1q…)"])
        self.kind.currentIndexChanged.connect(self._estimate)
        row.addWidget(self.kind)
        self.case = QCheckBox("Büyük/küçük harf duyarlı")
        self.case.setChecked(True)
        self.case.toggled.connect(self._estimate)
        row.addWidget(self.case)
        self.body.addLayout(row)

        self.est = QLabel()
        self.est.setWordWrap(True)
        self.body.addWidget(self.est)

        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.hide()
        self.body.addWidget(self.bar)
        self.status = QLabel("")
        self.body.addWidget(self.status)

        self.body.addWidget(QLabel("Bulunanlar (çift tık → özel anahtarı girdiye gönder):"))
        self.list = QListWidget()
        self.list.setFont(QFont(_mono(), 9))
        self.list.itemDoubleClicked.connect(self._emit_item)
        self.body.addWidget(self.list, 1)

        warn = QLabel("⚠ Üretilen özel anahtar gerçek paraya erişimdir. Güvenli sakla, kimseyle "
                      "paylaşma. Bu pencere anahtarı diske yazmaz; 'Seçileni kopyala' ya da çift "
                      "tık ile dışarı aktarırsan panoya/girdiye geçer (oradan sen sorumlusun).")
        warn.setWordWrap(True)
        warn.setStyleSheet("color:#b3261e;")
        self.body.addWidget(warn)

        self.start_btn = self.add_button("▶ Başlat", self._start, ROLE_START)
        self.stop_btn = self.add_button("■ Durdur", self._stop, ROLE_START)
        self.stop_btn.setEnabled(False)
        self.copy_btn = self.add_button("Seçileni kopyala", self._copy, ROLE_START)
        self.add_button("Kapat", self.close)

    # ------------------------------------------------------------- tahmin
    def _current(self):
        kind = "bech32" if self.kind.currentIndex() == 1 else "p2pkh"
        return prefix_check(kind, self.prefix.text(), self.case.isChecked())

    def _estimate(self):
        fixed, want, base, err = self._current()
        if err:
            self.est.setText("⚠ " + err)
            self.start_btn.setEnabled(False)
            return
        self.start_btn.setEnabled(bool(want) and self.worker is None)
        if not want:
            self.est.setText("Bir önek yazın.")
            return
        # bech32 çıktı yalnız küçük harftir → büyük/küçük harf duyarsızlığı kolaylık getirmez.
        # Base58'de çoğu harfin iki hâli de vardır → duyarsızda harf başına ~2 kat kolaylaşır.
        import re
        letters = (len(re.findall(r"[A-Za-z]", want))
                   if (not self.case.isChecked() and base == 58) else 0)
        tries = base ** len(want) / (2 ** letters)
        secs = tries / max(1, self._rate_hint)
        self.est.setText(
            f"Aranan: {fixed}{want}…  ·  ortalama ~{_human(tries)} deneme (yaklaşık; ilk "
            f"karaktere göre değişir)  ·  tahmini süre {_fmt_duration(secs)} "
            f"(hız ~{_human(self._rate_hint)}/sn). Her ek karakter süreyi ~"
            + ("32" if base == 32 else "58") + " katına çıkarır.")

    # ------------------------------------------------------------- arama
    def _start(self):
        fixed, want, base, err = self._current()
        if err or not want:
            return
        kind = "bech32" if self.kind.currentIndex() == 1 else "p2pkh"
        self.worker = VanityWorker(kind, want, self.case.isChecked())
        self.worker.progress.connect(self._on_progress)
        self.worker.found.connect(self._on_found)
        self.worker.done.connect(self._on_done)
        self._t0 = _time.monotonic()
        self.worker.start()
        self.bar.show()
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        for w in (self.prefix, self.kind, self.case):
            w.setEnabled(False)
        self.status.setText("Aranıyor…")

    def _stop(self):
        if self.worker is not None:
            self.worker.requestInterruption()
            self.stop_btn.setEnabled(False)

    def _on_progress(self, tried, rate):
        self._rate_hint = max(self._rate_hint, int(rate)) if rate > 0 else self._rate_hint
        el = _time.monotonic() - self._t0
        self.status.setText(f"{_human(tried)} denendi · {_human(int(rate))}/sn · "
                            f"{_fmt_duration(el)} geçti · bulunan: {len(self._results)}")

    def _on_found(self, addr, priv_hex, wif):
        self._results.append((addr, priv_hex, wif))
        it = QListWidgetItem(f"{addr}   WIF={wif}")
        it.setData(Qt.UserRole, priv_hex)
        it.setData(Qt.UserRole + 1, (addr, wif))
        self.list.addItem(it)
        self.list.scrollToBottom()

    def _on_done(self, reason):
        self.bar.hide()
        self.stop_btn.setEnabled(False)
        self.start_btn.setEnabled(True)
        for w in (self.prefix, self.kind, self.case):
            w.setEnabled(True)
        self.worker = None
        self.status.setText(f"Durdu ({reason}) · bulunan: {len(self._results)}")

    def _emit_item(self, item):
        self.send_to_input.emit(item.data(Qt.UserRole))

    def _copy(self):
        it = self.list.currentItem()
        if it is None and self.list.count():
            it = self.list.item(self.list.count() - 1)
        if it is not None:
            addr, wif = it.data(Qt.UserRole + 1)
            QApplication.clipboard().setText(
                f"adres: {addr}\nözel anahtar (hex): {it.data(Qt.UserRole)}\nWIF: {wif}")
            self.status.setText("Seçilen anahtar panoya kopyalandı.")

    def closeEvent(self, e):
        if self.worker is not None:
            self.worker.requestInterruption()
            self.worker.wait(2000)
        super().closeEvent(e)


def _human(n) -> str:
    n = float(n)
    for unit, div in (("milyar", 1e9), ("milyon", 1e6), ("bin", 1e3)):
        if n >= div:
            return f"{n / div:.1f}".replace(".", ",").rstrip("0").rstrip(",") + " " + unit
    return str(int(n))


def _mono() -> str:
    try:
        from . import fonts
        return fonts.mono_font(9).family()
    except Exception:
        return "Consolas"
