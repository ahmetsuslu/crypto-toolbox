"""Bitcoin adresi bakiye sorgulama penceresi.

Adres yapıştırılır (ya da WIF / 64 hane hex özel anahtar → türetilen adresler sorgulanır);
"Bakiye sorgula" her adresi arka planda bir blok gezginine sorar (core.btcbalance). Sorgu adresi
dış servise gönderir; pencere bunu başında bildirir.
"""
from __future__ import annotations

import atexit
import time as _time

from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar, QTreeWidget,
    QTreeWidgetItem,
)

from core import btcbalance
from .tool_window import ROLE_START, ToolWindow

_LIVE = set()


def _wait_workers():
    for w in list(_LIVE):
        try:
            w.requestInterruption()
            w.wait(3000)
        except Exception:
            pass


atexit.register(_wait_workers)


def addresses_from_text(text: str):
    """Girdiden sorgulanacak adresler: doğrudan adresler + WIF/64-hex özel anahtardan türetilen
    (sıkıştırılmış & sıkıştırılmamış P2PKH, bech32). Sıra korunur, yinelenmez."""
    from core.ops import bitcoin as btc
    out, seen = [], set()

    def add(a):
        if a and a not in seen:
            seen.add(a)
            out.append(a)

    for tok in text.replace(",", " ").split():
        t = tok.strip()
        priv = None
        if len(t) == 64 and all(c in "0123456789abcdefABCDEF" for c in t):
            priv = bytes.fromhex(t)
        elif 50 <= len(t) <= 53 and t[:1] in "59KLc":
            try:
                priv, _comp, _net = btc.wif_decode(t)
            except Exception:
                priv = None
        if priv is not None:
            try:
                pc = btc.pubkey_from_priv(priv, True)
                pu = btc.pubkey_from_priv(priv, False)
                add(btc.p2pkh_address(pc))
                add(btc.p2pkh_address(pu))
                add(btc.p2wpkh_address(pc))
            except Exception:
                pass
            continue
    # metinde geçen hazır adresler (regex + geçerlilik)
    for a in btcbalance.extract_addresses(text):
        add(a)
    return out


class BalanceWorker(QThread):
    result = Signal(dict)                    # fetch_balance çıktısı
    failed = Signal(str, str)                # (adres, hata)
    progress = Signal(int, int)              # (tamamlanan, toplam)
    done = Signal()

    def __init__(self, addresses, parent=None):
        super().__init__(parent)
        self.addresses = list(addresses)
        self.finished.connect(lambda: _LIVE.discard(self))

    def run(self):
        _LIVE.add(self)
        total = len(self.addresses)
        for i, addr in enumerate(self.addresses, 1):
            if self.isInterruptionRequested():
                break
            try:
                self.result.emit(btcbalance.fetch_balance(addr, timeout=15))
            except Exception as e:
                self.failed.emit(addr, str(e))
            self.progress.emit(i, total)
            # gezgine kibar: adresler arası küçük gecikme (durdurulabilir)
            for _ in range(10):
                if self.isInterruptionRequested():
                    break
                self.msleep(20)
        self.done.emit()


class BalanceDialog(ToolWindow):
    send_to_input = Signal(str)

    def __init__(self, parent=None, prefill=""):
        super().__init__("balance", "Adres bakiyesi", parent)
        self.worker = None
        self.resize(820, 560)
        self._build()
        if prefill:
            self.input.setPlainText(prefill)

    def _build(self):
        info = QLabel("Sorgular adresleri mempool.space / blockstream.info'ya gönderir "
                      "(o servis adrese baktığınızı görebilir). Yalnız mainnet (1…/3…/bc1…).")
        info.setWordWrap(True)
        info.setStyleSheet("color:#8a5300;")
        self.body.addWidget(info)

        self.body.addWidget(QLabel("Adresler (her satır/boşluk bir adres; WIF ya da 64 hane "
                                   "özel anahtar da olur → adresleri türetilir):"))
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("1DY4jQEcRqQSZiMVEP6ydBHt8mAJGa1yRg\nbc1q…")
        self.input.setFont(QFont(_mono(), 9))
        self.input.setMaximumHeight(120)
        self.body.addWidget(self.input)

        self.bar = QProgressBar()
        self.bar.hide()
        self.body.addWidget(self.bar)
        self.status = QLabel("")
        self.body.addWidget(self.status)

        self.table = QTreeWidget()
        self.table.setHeaderLabels(["Adres", "Bakiye (BTC)", "Bekleyen", "Toplam alınan",
                                    "İşlem", "Kaynak"])
        self.table.setRootIsDecorated(False)
        self.table.setFont(QFont(_mono(), 9))
        self.table.setColumnWidth(0, 330)
        self.table.itemDoubleClicked.connect(self._copy_row)
        self.body.addWidget(self.table, 1)

        self.query_btn = self.add_button("₿ Bakiye sorgula", self._start, ROLE_START)
        self.stop_btn = self.add_button("■ Durdur", self._stop, ROLE_START)
        self.stop_btn.setEnabled(False)
        self.add_button("Temizle", self._clear, ROLE_START)
        self.add_button("Kapat", self.close)

    def _start(self):
        addrs = addresses_from_text(self.input.toPlainText())
        if not addrs:
            self.status.setText("Geçerli adres bulunamadı (1…/3…/bc1… ya da WIF/hex yapıştırın).")
            return
        self.table.clear()
        self.worker = BalanceWorker(addrs)
        self.worker.result.connect(self._on_result)
        self.worker.failed.connect(self._on_failed)
        self.worker.progress.connect(self._on_progress)
        self.worker.done.connect(self._on_done)
        self.bar.setRange(0, len(addrs))
        self.bar.setValue(0)
        self.bar.show()
        self.query_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.input.setReadOnly(True)
        self.status.setText(f"{len(addrs)} adres sorgulanıyor…")
        self._t0 = _time.monotonic()
        self.worker.start()

    def _stop(self):
        if self.worker is not None:
            self.worker.requestInterruption()
            self.stop_btn.setEnabled(False)

    def _on_result(self, d):
        btc = btcbalance.sat_to_btc(d["confirmed_sat"])
        recv = btcbalance.sat_to_btc(d["received_sat"])
        pend = btcbalance.sat_to_btc(d["pending_sat"]) if d.get("pending_sat") else ""
        it = QTreeWidgetItem([d["address"], btc, pend, recv, str(d["tx_count"]), d["source"]])
        if d["confirmed_sat"] > 0:
            for c in range(6):
                it.setForeground(c, Qt.darkGreen)
        elif d.get("pending_sat"):
            # yalnız bekleyen (mempool) para: onaylı 0 ama gelen var → turuncu, "0" sanılmasın
            for c in range(6):
                it.setForeground(c, Qt.darkYellow)
        self.table.addTopLevelItem(it)

    def _on_failed(self, addr, err):
        it = QTreeWidgetItem([addr, "— hata —", "", "", "", ""])
        it.setToolTip(0, err)
        for c in range(6):
            it.setForeground(c, Qt.red)
        self.table.addTopLevelItem(it)

    def _on_progress(self, done, total):
        self.bar.setValue(done)
        self.status.setText(f"{done}/{total} sorgulandı…")

    def _on_done(self):
        self.bar.hide()
        self.stop_btn.setEnabled(False)
        self.query_btn.setEnabled(True)
        self.input.setReadOnly(False)
        self.worker = None
        n = self.table.topLevelItemCount()
        # bakiyesi/bekleyeni olan: onaylı 0 değil YA DA bekleyen sütunu dolu (hata satırı değil)
        funded = sum(1 for i in range(n)
                     if self.table.topLevelItem(i).text(1) not in ("— hata —", "0,00000000")
                     or self.table.topLevelItem(i).text(2))
        self.status.setText(f"Bitti · {n} sonuç · bakiyesi/bekleyeni olan: {funded}")

    def _copy_row(self, item):
        QApplication.clipboard().setText(item.text(0))
        self.status.setText(f"Adres panoya kopyalandı: {item.text(0)}")

    def _clear(self):
        self.input.clear()
        self.table.clear()
        self.status.setText("")

    def closeEvent(self, e):
        if self.worker is not None:
            self.worker.requestInterruption()
            self.worker.wait(3000)
        super().closeEvent(e)


def _mono() -> str:
    try:
        from . import fonts
        return fonts.mono_font(9).family()
    except Exception:
        return "Consolas"
