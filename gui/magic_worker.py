"""Otomatik analizi (Magic) arka plan iş parçacığında çalıştıran işçi.

Ana pencere her başlatmada bir NESİL numarası verir; sonuç geldiğinde yalnız en son neslin
sonucu ekrana yazılır (eski nesil atılır). Qt nesnelerine yalnız ana iş parçacığından dokunulur:
işçi yalnız sinyal yayar.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QThread, Signal

#: Bitmesi beklenmeden bırakılmış (sahibi yeni nesil başlattı / pencere kapandı) işçiler:
#: iş parçacığı bitene kadar Python nesnesi çöp toplanmasın.
_LIVE = set()


def _responsive_switching():
    """Arka plan araması CPU'yu sürekli kullanır; Python'un iş parçacıkları arasında GIL'i
    devretme aralığı (varsayılan 5 ms) ana iş parçacığının (arayüz) sırasını geciktirir. Aralık
    2 ms'ye indirilir: arayüz olaylarına daha sık sıra gelir (ek yük ihmal edilebilir)."""
    import sys
    if sys.getswitchinterval() > 0.002:
        sys.setswitchinterval(0.002)


def _warm_up():
    """Tembel doldurulan modül tablolarını ANA iş parçacığında bir kez kurar (işçi ile reçete
    aynı anda ilk kez doldurmaya çalışmasın): çözücü → araç eşlemesi, puan tabloları."""
    from core.ops import analysis
    analysis._decoder_ops()
    analysis._cheap_ops()
    analysis._leaf_ops()
    from core.ops import scoring  # noqa: F401  (dörtlü tabloları içe aktarmada kurulur)


class MagicWorker(QThread):
    #: (nesil, anlık görüntü) — arama sürerken en çok ~250 ms'de bir
    progress = Signal(int, dict)
    #: (nesil, sonuç sözlüğü) — `rich()` dönüşü ya da {"error": metin}
    done = Signal(int, dict)

    def __init__(self, gen, op, text, values, parent=None):
        super().__init__(parent)
        _warm_up()
        _responsive_switching()
        self.gen = gen
        self.op = op
        self.text = text
        self.values = dict(values)
        _LIVE.add(self)
        self.finished.connect(self._release)

    def _release(self):
        _LIVE.discard(self)

    def compute(self):
        """Aramayı bu iş parçacığında yapar ve sonucu döndürür (testlerin senkron kancası)."""
        return self.op.rich(self.text, self.values,
                            should_stop=self.isInterruptionRequested,
                            progress=lambda snap: self.progress.emit(self.gen, snap))

    def run(self):
        try:
            st = self.compute()
        except Exception as ex:          # arayüz hata bandında gösterir
            st = {"error": f"{type(ex).__name__}: {ex}"}
        self.done.emit(self.gen, st)


def stop_worker(worker, wait_ms=200):
    """Çalışan işçiye durma isteği gönderir ve kısa bir süre bekler. Bitmezse `_LIVE`de kalır
    (sinyalleri yine gelir ama eski nesil olduğu için atılır)."""
    if worker is None:
        return
    worker.requestInterruption()
    if wait_ms:
        worker.wait(wait_ms)


# ------------------------------------------------------------------ ilerleme şeridi
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton, QSizePolicy  # noqa: E402


class MagicCrumb(QFrame):
    """'Önceki: Base64 → Vigenère [LEMON] › şimdi  [× unut]' — Magic'e devam edilen adayın
    zinciri (önek). Varsayılan gizli."""

    forget_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("magicCrumb")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 0, 4, 0)
        lay.setSpacing(6)
        self.label = QLabel()
        self.label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.label.setWordWrap(True)
        self.forget_btn = QToolButton()
        self.forget_btn.setText("× unut")
        self.forget_btn.setToolTip("Önceki zinciri unut: sonraki 'Reçete olarak aç' yalnız yeni adımları kurar")
        self.forget_btn.clicked.connect(self.forget_requested)
        lay.addWidget(self.label, 1)
        lay.addWidget(self.forget_btn, 0)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.hide()

    def set_prefix(self, steps):
        if not steps:
            self.label.clear()
            self.hide()
            return
        from core.ops.analysis import magic_key_label
        parts = []
        for st in steps:
            kl = magic_key_label([st])
            parts.append(str(st[0]) + (f" [{kl.split(' · ')[0]}]" if kl else ""))   # tek adım: tek anahtar
        self.label.setText("Önceki: " + " → ".join(parts) + " › şimdi")
        self.show()


class MagicStrip(QFrame):
    """Çıktının üstündeki ince şerit: Otomatik analiz sürerken "Taranıyor · N düğüm · x sn ·
    [Durdur]", bitince durma nedeni. Varsayılan gizli."""

    stop_requested = Signal()
    #: Dolan bütçeyi 2 katına çıkar ("time" | "nodes")
    grow_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("magicStrip")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 2, 4, 2)
        lay.setSpacing(6)
        self.label = QLabel()
        self.label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.label.setWordWrap(True)
        self.stop_btn = QToolButton()
        self.stop_btn.setText("Durdur")
        self.stop_btn.setToolTip("Aramayı durdurur; o ana kadar bulunan adaylar gösterilir")
        self.stop_btn.clicked.connect(self.stop_requested)
        self.grow_btn = QToolButton()
        self.grow_btn.setText("Bütçeyi 2× artır")
        self.grow_btn.setToolTip("Dolan sınırı (süre ya da düğüm) iki katına çıkarır ve aramayı "
                                 "yeniden başlatır; yeni değer kalıcıdır")
        self.grow_btn.clicked.connect(lambda: self.grow_requested.emit(self._reason))
        self.grow_btn.hide()
        self._reason = ""
        lay.addWidget(self.label, 1)
        lay.addWidget(self.grow_btn, 0)
        lay.addWidget(self.stop_btn, 0)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._running = False
        self.hide()

    def set_running(self, text):
        self._running = True
        self.grow_btn.hide()
        self.label.setText(text)
        self.stop_btn.setVisible(True)
        self.stop_btn.setEnabled(True)
        self.show()

    def set_finished(self, text, reason=""):
        self._running = False
        self.stop_btn.setVisible(False)
        self._reason = reason if reason in ("time", "nodes") else ""
        self.grow_btn.setVisible(bool(self._reason))
        if text:
            self.label.setText(text)
            self.show()
        else:
            self.hide()

    def is_running(self):
        return self._running
