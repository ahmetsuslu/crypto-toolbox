"""Tam brute-force: girdiyi tüm algoritmalardan, maksimum zincir derinliğiyle
ve panodaki her nesneyi anahtar olarak kullanarak geçirir; sonucu ayrı bir
pencerede tüm detaylarıyla gösterir.

Pencerede iki sekme vardır: "Sonuçlar (N)" sıralanabilir, süzülebilir aday tablosudur
(gui.candidates.CandidateTable); "Canlı döküm" hangi algoritmanın uygulandığını ve ne elde
edildiğini satır satır akıtır. Yavaşlatma ekranda (zamanlayıcıyla) yapılır; hesaplama hızını ve
arama bütçesini etkilemez. Arama bitince/durdurulunca Sonuçlar sekmesine geçilir.

Denenecek algoritma aileleri QSettings ``brute/families`` (JSON) anahtarında kalıcıdır.
"""
from __future__ import annotations

import atexit
import json
import time as _time

from PySide6.QtCore import QThread, Signal, QTimer, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit,
    QProgressBar, QSpinBox, QTabWidget, QToolButton, QWidget,
)

from .candidates import CandidateTable, cell_text
from .flow import FlowDialog
from .settings import settings
from .tool_window import ROLE_START, ToolWindow

# Çalışan aramalar. İş parçacığı pencerenin ÇOCUĞU DEĞİLDİR: pencere kapansa/silinse
# bile bitene kadar burada yaşatılır (çalışan QThread yok edilirse Qt tüm süreci öldürür).
_LIVE = set()


def _wait_workers():
    """Uygulama çıkışında: hâlâ çalışan aramaları durdurur ve bitmelerini bekler."""
    for w in list(_LIVE):
        try:
            w.requestInterruption()
            w.wait()
        except Exception:
            pass


atexit.register(_wait_workers)

#: Aile seçiminin saklandığı QSettings anahtarı (JSON: {"encoding": true, …})
FAMILIES_KEY = "brute/families"
#: Brute seçenekleri (v1.36.3): {"combos": anahtarları birleştir, "depth": zincir derinliği 1–9}
OPTIONS_KEY = "brute/options"
DEPTH_MIN, DEPTH_MAX = 1, 9

#: Sekmeler
TAB_RESULTS, TAB_LOG = 0, 1

# Aramanın bitiş nedeni → (döküm satırının başı, durum satırının sonu)
_STOP_TEXT = {
    "done": ("✔ Tamamlandı — ", "tam tarandı"),
    "user": ("⏹ Durduruldu — ", "kullanıcı durdurdu"),
    "nodes": ("⚠ Düğüm güvenlik sınırına ulaşıldı — ", "erken durdu (düğüm güvenlik sınırı)"),
    "time": ("⚠ Süre bütçesi doldu — ", "erken durdu (süre bütçesi)"),
    "error": ("✖ Hata nedeniyle yarıda kaldı — ", "hata nedeniyle yarıda kaldı"),
}


def _stop_reason(res, interrupted):
    """Sonuç sözlüğünden bitiş nedeni: done | user | nodes | time | error.

    `stop_reason` anahtarı yoksa (eski biçim) `truncated` ve durdurma isteğinden çıkarılır.
    """
    reason = res.get("stop_reason")
    if reason in _STOP_TEXT:
        return reason
    if not res.get("truncated"):
        return "done"
    return "user" if interrupted else "nodes"


def load_families() -> dict:
    """Kayıtlı aile seçimi ({aile: bool}); kayıt yoksa ya da bozuksa boş sözlük (hepsi açık)."""
    try:
        raw = settings().value(FAMILIES_KEY, "")
    except Exception:
        return {}
    if isinstance(raw, (list, tuple)):      # INI virgüllü metni liste okuyabilir
        raw = ", ".join(str(x) for x in raw)
    try:
        data = json.loads(str(raw or "") or "{}")
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): bool(v) for k, v in data.items() if isinstance(v, bool)}


def save_families(enabled: dict):
    """Aile seçimini kalıcı kaydeder (eski sürümler bu anahtarı yok sayar)."""
    try:
        s = settings()
        s.setValue(FAMILIES_KEY, json.dumps({k: bool(v) for k, v in enabled.items()}))
        s.sync()
    except Exception:
        pass


def load_options() -> dict:
    """Kayıtlı Brute seçenekleri; kayıt yoksa ya da bozuksa boş sözlük."""
    try:
        data = json.loads(str(settings().value(OPTIONS_KEY, "") or "") or "{}")
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    if isinstance(data.get("combos"), bool):
        out["combos"] = data["combos"]
    d = data.get("depth")
    if isinstance(d, int) and not isinstance(d, bool) and DEPTH_MIN <= d <= DEPTH_MAX:
        out["depth"] = d
    return out


def save_options(opts: dict):
    try:
        s = settings()
        s.setValue(OPTIONS_KEY, json.dumps(opts))
        s.sync()
    except Exception:
        pass


class BruteWorker(QThread):
    log = Signal(str)             # canlı döküm satırı
    done = Signal(dict)

    def __init__(self, text, keys, depth=4, enabled=None, parent=None, combos=None):
        super().__init__(parent)
        # Magic ile aynı: tembel modül tablolarını (çözücü/ucuz/uç adım araçları) ANA iş
        # parçacığında kur — Magic ile Brute aynı anda ilk kez doldurmaya çalışmasın
        from .magic_worker import _warm_up
        _warm_up()
        self.text = text
        self.keys = keys
        self.depth = depth
        self.enabled = enabled
        self.combos = combos
        self._detached = False    # sahibi pencere bıraktı (sinyaller kesildi)
        self.finished.connect(self._release)

    def _release(self):
        _LIVE.discard(self)

    def run(self):
        from core.ops.analysis import unified_brute
        try:
            res = unified_brute(self.text, self.keys, depth=self.depth,
                                emit=self.log.emit,
                                should_stop=self.isInterruptionRequested,
                                enabled=self.enabled, combos=self.combos)
        except Exception as ex:
            self.log.emit(f"(hata: {ex})")
            res = {"profile": [], "ranked": [], "brute": [], "sweep": [],
                   "input": self.text, "depth": self.depth, "keys": self.keys,
                   "stop_reason": "error"}
        self.log.emit("")
        reason = _stop_reason(res, self.isInterruptionRequested())
        n_other = len(res.get("other") or [])
        self.log.emit(_STOP_TEXT[reason][0]
                      + f"{len(res.get('ranked', []))} aday"
                      + (f" + {n_other} diğer okunur çıktı" if n_other else "")
                      + " (o ana kadar).")
        self.done.emit(res)


def _toggle(text):
    """Daraltılabilir bölüm başlığı (ok + metin)."""
    b = QToolButton()
    b.setCheckable(True)
    b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    b.setArrowType(Qt.RightArrow)
    b.setAutoRaise(True)
    b.setText(text)
    return b


class BruteForceDialog(ToolWindow):
    #: Seçili adayın nihai sonucunu girdiye gönder
    send_to_input = Signal(str)
    #: Pano'ya ekle: (metin, not = zincir adı)
    pin_requested = Signal(str, str)
    #: Adayı reçete olarak aç: (adımlar, girdi)
    open_as_recipe = Signal(list, str)

    def __init__(self, op, text, keys, depth=4, parent=None, *, target_label="", autostart=False):
        # `op` kullanılmaz (arama doğrudan unified_brute ile yapılır); çağıranın
        # (op, text, keys, depth, parent) biçimi bozulmasın diye imzada durur.
        super().__init__("brute", "Tam Brute-Force", parent)
        self.resize(1060, 820)
        self._text, self._keys, self._depth = text, keys, depth
        self.worker = None
        self._stopping = False    # Durdur'a basıldı, arama henüz dönmedi
        self._flow = None         # tek akış penceresi (yeniden kullanılır)
        self._closing = False     # X / "Kapat" ile açık kapatma sürüyor (Esc sorusu sorulmaz)
        v = self.body

        # ---- üst satır: hedef + daraltılabilir bölümler
        top = QHBoxLayout()
        what = f"«{target_label}» çıktısı" if target_label else "kaynak metin"
        self.target = QLabel(f"Hedef: {what} ({len(text or '')} kr)")
        self.target.setToolTip(cell_text(text or ""))
        top.addWidget(self.target)
        top.addStretch(1)
        from core.ops.analysis import BRUTE_FAMILIES, family_default
        self.fam_toggle = _toggle("")
        self.fam_toggle.setToolTip("Denenecek algoritma aileleri (seçim kalıcıdır; arama sürerken kilitli)")
        top.addWidget(self.fam_toggle)
        real_keys = [k for k in (keys or []) if k and str(k).strip()]
        self.keys_toggle = _toggle(f"Anahtar adayları ({len(real_keys)})")
        self.keys_toggle.setToolTip("Aramada denenen anahtarlar (başta Pano + genel anahtar). Liste "
                                    "düzenlenebilir: her satır bir anahtar; Başlat bu listeyle arar")
        top.addWidget(self.keys_toggle)
        v.addLayout(top)

        self.fam_box = QWidget()
        sg = QGridLayout(self.fam_box)
        sg.setContentsMargins(18, 0, 0, 0)
        saved = load_families()
        self._fam_checks = {}
        for i, (fkey, label) in enumerate(BRUTE_FAMILIES):
            cb = QCheckBox(label)
            # kayıtsız aile (ör. v1.38'de eklenenler): varsayılanı — isteğe bağlılar kapalı
            cb.setChecked(saved.get(fkey, family_default(fkey)))
            cb.toggled.connect(self._families_changed)
            self._fam_checks[fkey] = cb
            sg.addWidget(cb, i // 2, i % 2)
        # ---- seçenekler (v1.36.3): anahtar birleştirme + zincir derinliği (kalıcı)
        opts = load_options()
        orow = QHBoxLayout()
        self.combos_check = QCheckBox("Anahtarları birleştir (ard arda ekle)")
        self.combos_check.setToolTip(
            "Açıkken anahtar adaylarının (Pano + liste) her sıralı birleşimi de anahtar olarak "
            "denenir: 'jacque' + 'fresco' → 'jacquefresco', 'frescojacque', … Çok anahtarda "
            "arama belirgin uzar; kapalıyken yalnız tek tek anahtarlar denenir.")
        self.combos_check.setChecked(opts.get("combos", True))
        orow.addWidget(self.combos_check)
        orow.addSpacing(24)
        orow.addWidget(QLabel("Zincir derinliği:"))
        self.depth_spin = QSpinBox()
        self.depth_spin.setRange(DEPTH_MIN, DEPTH_MAX)
        self.depth_spin.setValue(opts.get("depth", max(DEPTH_MIN, min(DEPTH_MAX, int(depth or 4)))))
        self.depth_spin.setToolTip("Arka arkaya en çok kaç adım denensin (1–9). Her tur, önceki "
                                   "turun bütün çıktılarını yeniden dener: derinlik arttıkça "
                                   "süre hızla uzar.")
        orow.addWidget(self.depth_spin)
        orow.addStretch(1)
        sg.addLayout(orow, (len(BRUTE_FAMILIES) + 1) // 2, 0, 1, 2)
        v.addWidget(self.fam_box)

        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)
        # Düzenlenebilir anahtar listesi (v1.36.2): her satır bir anahtar; "▶ Başlat / Yeniden
        # çalıştır" bu listeyi okur (Pano'yu ve genel anahtarı değiştirmez). Anahtarın içindeki
        # satır sonu "⏎" olarak gösterilir ve okunurken geri çevrilir.
        self.keys_view = QPlainTextEdit()
        self.keys_view.setFont(mono)
        self.keys_view.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.keys_view.setPlaceholderText("anahtar adayı yok — her satıra bir anahtar yazın "
                                          "(boş bırakılırsa yalnız anahtarsız çözücüler denenir)")
        self.keys_view.setToolTip("Her satır bir anahtar. Düzenleyip ▶ Başlat / Yeniden çalıştır'a "
                                  "basınca arama bu anahtarlarla yapılır; boş satırlar sayılmaz.")
        self.keys_view.setPlainText("\n".join(str(k).replace("\n", "⏎") for k in real_keys))
        self.keys_view.setMaximumHeight(self.keys_view.fontMetrics().lineSpacing() * 6 + 12)
        self.keys_view.textChanged.connect(self._update_keys_title)
        v.addWidget(self.keys_view)

        self.fam_toggle.toggled.connect(lambda on: self._show_section(self.fam_toggle, self.fam_box, on))
        self.keys_toggle.toggled.connect(lambda on: self._show_section(self.keys_toggle, self.keys_view, on))
        # Başlat beklenirken seçim yapılacağı için aileler açık; kendiliğinden başlayınca kapalı
        self.fam_toggle.setChecked(not autostart)
        self._show_section(self.fam_toggle, self.fam_box, not autostart)
        self._show_section(self.keys_toggle, self.keys_view, False)
        self._update_family_title()

        # ---- durum satırı
        srow = QHBoxLayout()
        self.status = QLabel("Hazır — denenecek algoritmaları seçip ▶ Başlat'a basın.")
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.bar.setFixedWidth(200)
        srow.addWidget(self.status, 1)
        srow.addWidget(self.bar)
        v.addLayout(srow)

        # ---- sekmeler: Sonuçlar | Canlı döküm
        self.tabs = QTabWidget()
        self.table = CandidateTable()
        self.table.flow_requested.connect(self._open_flow)
        self.table.send_to_input.connect(self.send_to_input)
        self.table.pin_requested.connect(self.pin_requested)
        self.table.open_as_recipe.connect(self.open_as_recipe)
        self.table.count_changed.connect(self._update_results_title)
        self.table.sync_actions(self)       # eylem düğmeleri bu pencerenin sinyallerine bakar
        self.tabs.addTab(self.table, "Sonuçlar (0)")
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFont(mono)
        self.log_view.setMaximumBlockCount(8000)
        self.tabs.addTab(self.log_view, "Canlı döküm")
        v.addWidget(self.tabs, 1)
        # Eski adlar: sonuç görünümü ve filtre kutusu artık aday tablosunundur
        self.output = self.table
        self.filter = self.table.filter_edit
        self._filter_timer = self.table._filter_timer

        # ---- alt satır
        self.start_btn = self.add_button("▶ Başlat / Yeniden çalıştır", self._start_run, ROLE_START)
        self.stop_btn = self.add_button("⏹ Durdur", self._stop, ROLE_START,
                                        tip="Aramayı durdurur; o ana kadar bulunanlar gösterilir")
        self.stop_btn.setEnabled(False)
        self.copy_btn = self.add_button(
            "Sonuçları kopyala", self._copy_results,
            tip="Filtreyle eşleşen TÜM adayları (metinleri kısaltılmadan) sistem panosuna kopyalar")
        self.close_btn = self.add_button("Kapat", self.close)
        # Enter yalnız ilk aramayı başlatır: arama başladıktan sonra hiçbir buton varsayılan
        # değildir (yanlışlıkla Enter, dakikalar süren aramanın sonuçlarını silmesin).
        self.disable_auto_default()
        self.start_btn.setDefault(True)

        # Döküm kuyruğu + zamanlayıcılar (Başlat'ta çalışır)
        self._logq = []
        self._result = None
        self._t0 = _time.monotonic()
        self._flush = QTimer(self)
        self._flush.setInterval(16)
        self._flush.timeout.connect(self._drain)
        self._clock = QTimer(self)
        self._clock.setInterval(500)
        self._clock.timeout.connect(self._tick)

        if autostart:
            # son (kalıcı) aile seçimiyle kendiliğinden başlar
            self._start_run()

    # ------------------------------------------------------------ bölümler
    @staticmethod
    def _show_section(toggle, widget, on):
        toggle.setArrowType(Qt.DownArrow if on else Qt.RightArrow)
        widget.setVisible(bool(on))

    def _update_family_title(self):
        n = sum(cb.isChecked() for cb in self._fam_checks.values())
        self.fam_toggle.setText(f"Algoritmalar {n}/{len(self._fam_checks)}")

    def _families_changed(self, *_a):
        self._update_family_title()
        save_families(self._enabled_families())

    def _enabled_families(self):
        return {k: cb.isChecked() for k, cb in self._fam_checks.items()}

    def _set_families_enabled(self, on):
        for cb in self._fam_checks.values():
            cb.setEnabled(on)
        self.combos_check.setEnabled(on)
        self.depth_spin.setEnabled(on)
        # anahtar listesi de yalnız başlangıçta okunur: arama sürerken düzenlenemez
        self.keys_view.setReadOnly(not on)

    def edited_keys(self):
        """Anahtar listesindeki anahtarlar (satır başına bir; boş satırlar atlanır, "⏎" → satır sonu)."""
        out = []
        for line in self.keys_view.toPlainText().split("\n"):
            line = line.rstrip("\r")
            if line.strip():
                out.append(line.replace("⏎", "\n"))
        return out

    def _update_keys_title(self):
        self.keys_toggle.setText(f"Anahtar adayları ({len(self.edited_keys())})")

    def _update_results_title(self, visible, total):
        title = f"Sonuçlar ({total})" if visible == total else f"Sonuçlar ({visible}/{total})"
        self.tabs.setTabText(TAB_RESULTS, title)

    # ------------------------------------------------------------ arama
    def has_activity(self) -> bool:
        """Arama sürüyor ya da gösterilen sonuç var mı (kapatınca kaybolacak bir şey)."""
        return self._has_work()

    def _release_worker(self):
        """Aramayı bırakır: sinyallerini keser ve durmasını ister; BEKLEMEZ (arayüz donmaz).

        İş parçacığı bitene kadar _LIVE içinde yaşar; pencere bu arada güvenle silinebilir.
        """
        w = self.worker
        if w is None or w._detached:
            return
        w._detached = True
        for sig in (w.log, w.done):
            try:
                sig.disconnect()
            except Exception:
                pass
        w.requestInterruption()

    def shutdown(self):
        """Çalışan aramayı durdurur ve iş parçacığını pencereden ayırır.

        Pencere hangi yoldan kapanırsa kapansın (X, Kapat, Esc, ana pencerenin kapanması)
        çağrılabilir; yinelenebilir ve istisna atmaz.
        """
        try:
            self._release_worker()
        except Exception:
            pass
        try:
            self._flush.stop()
            self._clock.stop()
            self._filter_timer.stop()
            if self._result is None and self.worker is not None:
                # yarıda kesildi: pencere açık kalırsa yeniden başlatılabilsin
                self._stopping = False
                self.bar.setRange(0, 1)
                self.stop_btn.setEnabled(False)
                self.start_btn.setEnabled(True)
                self._set_families_enabled(True)
                self.status.setText("Durduruldu.")
        except Exception:
            pass    # pencere (C++ nesnesi) çoktan silinmiş olabilir

    def _start_run(self):
        self._release_worker()   # önceki arama sürüyorsa beklemeden bırak (sonucu yok sayılır)
        enabled = self._enabled_families()
        save_families(enabled)
        self._logq = []
        self._result = None
        self._stopping = False
        self.log_view.clear()
        self.table.set_result(None)
        self.tabs.setCurrentIndex(TAB_LOG)
        self._t0 = _time.monotonic()
        self.bar.setRange(0, 0)
        self.start_btn.setDefault(False)
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self._set_families_enabled(False)    # seçim yalnız başlangıçta okunur; arama sürerken etkisiz
        self.status.setText("Çalışıyor — canlı döküm akıyor…")
        self.status.setToolTip("")
        self._keys = self.edited_keys()      # düzenlenmiş liste (her satır bir anahtar)
        self._depth = self.depth_spin.value()
        combos = self.combos_check.isChecked()
        save_options({"combos": combos, "depth": self._depth})
        self.worker = BruteWorker(self._text, self._keys, self._depth, enabled, combos=combos)
        _LIVE.add(self.worker)
        self.worker.log.connect(self._logq.append)
        self.worker.done.connect(self._on_done)
        # pencere closeEvent/done görmeden yok edilirse de (ör. üst pencere silinince) arama dursun
        self.destroyed.connect(self.worker.requestInterruption)
        self.worker.start()
        self._flush.start()
        self._clock.start()

    def _summary(self, r, interrupted):
        """Bitiş özeti: aday sayıları, anahtar havuzu, derinlik, taranan düğüm, bitiş nedeni."""
        n_other = len(r.get("other") or [])
        nodes = r.get("nodes")
        return (f"Bitti · {len(r.get('ranked', []))} aday"
                + (f" · {n_other} diğer okunur çıktı" if n_other else "")
                + f" · anahtar havuzu {len(r.get('keys', []))} · {r.get('depth', '-')} derinlik"
                + (f" · {nodes} düğüm tarandı" if isinstance(nodes, int) else "")
                + " · " + _STOP_TEXT[_stop_reason(r, interrupted)][1])

    def _drain(self):
        if self._result is not None:
            # arama bitti/durduruldu: kalan dökümü yavaşlatmadan tek seferde bas, sonuçları hemen göster
            if self._logq:
                rest = self._logq[-self.log_view.maximumBlockCount():]   # görünümde zaten bu kadarı kalır
                del self._logq[:]
                self.log_view.appendPlainText("\n".join(rest))
            self._flush.stop()
            self._clock.stop()
            interrupted = self._stopping
            self._stopping = False
            self.stop_btn.setEnabled(False)
            self.start_btn.setEnabled(True)
            self._set_families_enabled(True)
            r = self._result
            self.table.set_result(r, self._text)
            self.table.apply_filter_now()
            self.tabs.setCurrentIndex(TAB_RESULTS)
            self.bar.setRange(0, 1)
            self.bar.setValue(1)   # animasyon dursun, tamamlandı
            self.status.setText(self._summary(r, interrupted))
            self.status.setToolTip("\n".join(str(ln) for ln in r.get("profile", [])))
        elif self._logq:
            # küçük birikimde yavaş (okunur), büyük birikimde hızlanarak yetiş
            n = 1 if len(self._logq) < 120 else max(2, len(self._logq) // 60)
            chunk = self._logq[:n]
            del self._logq[:n]
            self.log_view.appendPlainText("\n".join(chunk))

    def _tick(self):
        if self._result is not None:
            self._clock.stop()
            return
        el = int(_time.monotonic() - self._t0)
        if self._stopping:
            self.status.setText(f"Durduruluyor… {el} sn  (o ana kadar bulunanlar gösterilecek)")
        else:
            self.status.setText(f"Çalışıyor — {el} sn · canlı döküm akıyor…  (Durdur ile kesebilirsiniz)")

    def _stop(self):
        if self.worker is not None and self.worker.isRunning():
            self._stopping = True
            self.worker.requestInterruption()
            self.status.setText("Durduruluyor… (o ana kadar bulunanlar gösterilecek)")
            self.stop_btn.setEnabled(False)

    def _apply_filter(self):
        """Bekleyen (gecikmeli) filtreyi hemen uygular."""
        self.table.apply_filter_now()

    def _copy_results(self):
        # Panoya (etkin filtreyle eşleşen) TÜM adaylar gider, metinleri kısaltılmadan.
        # Pano metninde NUL metnin sonu sayılır (ardındaki adaylar yapıştırılmaz) → görünür simge.
        QApplication.clipboard().setText(self.table.plain_text().replace("\x00", "␀"))

    def _open_flow(self, steps, input_text):
        # Tek akış penceresi yeniden kullanılır (kapatılınca yalnız gizlenir): pencereler birikmez
        dlg = self._flow
        try:
            if dlg is not None:
                dlg.set_flow(steps, input_text)
        except RuntimeError:        # C++ nesnesi silinmiş
            dlg = None
        if dlg is None:
            dlg = self._flow = FlowDialog(steps, input_text, self)
            dlg.send_to_input.connect(self.send_to_input)
            dlg.pin_requested.connect(self.pin_requested)
            dlg.open_as_recipe.connect(self.open_as_recipe)
            dlg.sync_actions(self)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _on_done(self, res):
        src = self.sender()
        if src is not None and src is not self.worker:
            return      # bırakılmış eski bir aramanın gecikmiş sonucu
        self._result = res
        self._drain()   # döküm satırları bu sinyalden önce kuyruğa girdi: beklemeden göster

    def keyPressEvent(self, e):
        # Filtre kutusunda Enter bir butonu tetiklemesin: filtreyi beklemeden uygular
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.focusWidget() is self.filter:
            self._apply_filter()
            return
        super().keyPressEvent(e)

    def _has_work(self):
        """Kapatınca kaybolacak bir şey var mı: tarama sürüyor ya da sonuç gösteriliyor."""
        w = self.worker
        running = w is not None and self._result is None and not w._detached
        return running or self._result is not None

    def reject(self):
        """Esc: önce süzgeçleri (metin, asgari puan, tür) temizler; tarama sürüyor ya da sonuç varsa kapatmadan önce sorar.

        X ve "Kapat" (açık eylem) sormadan kapatır: QDialog.closeEvent de buraya gelir.
        """
        if not self._closing:
            if self.table.has_filter():
                # metin, asgari puan ve tür süzgeçlerinin üçü de temizlenir
                self.table.clear_filters()
                return
            if self._has_work():
                running = self._result is None
                ans = QMessageBox.question(
                    self, "Tam Brute-Force",
                    ("Tarama sürüyor; pencere kapanırsa arama durdurulur." if running else
                     "Sonuçlar pencereyle birlikte kaybolur; yeniden görmek için arama baştan "
                     "çalıştırılmalıdır.") + "\n\nPencere kapatılsın mı?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if ans != QMessageBox.Yes:
                    return
        super().reject()

    def done(self, r):
        # Esc → reject() → done() yolunda closeEvent ÇAĞRILMAZ; X/Kapat da buradan geçer
        self.shutdown()
        super().done(r)

    def closeEvent(self, e):
        self.shutdown()
        self._closing = True
        try:
            super().closeEvent(e)
        finally:
            self._closing = False
