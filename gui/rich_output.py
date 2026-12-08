"""Çıktı alanı: düz metin + Otomatik analiz için tooltip'li, tıklanabilir görünüm.

- Normal araçlarda düz metin.
- Otomatik analiz (Magic): her aday adım adım (KISALTMADAN) çizilir.
  Bir sonucun üstüne gelince TOOLTIP sadece algoritma adını gösterir.
  Bir sonuca TIKLANINCA o adayın tüm akışı ayrı pencerede açılır (flow_requested).
  Çift tıklama kelime seçer; akış penceresi açmaz.
- Tam brute-force: çizilen aday SAYISI sınırlıdır; kalanlara liste içindeki
  "sonrakiler ▸ / ◂ öncekiler" bağlantılarıyla ulaşılır. Kopyalama için
  brute_plain_text() TÜM adayları (sayfalamadan) düz metin olarak verir.
Tooltip/tıklama aralıkları her render'da sıfırlanır → çıktı değişince güncellenir.
"""
from __future__ import annotations

import bisect
import time

from PySide6.QtWidgets import QTextEdit, QToolTip, QApplication
from PySide6.QtGui import QTextCharFormat, QFont, QColor, QTextCursor
from PySide6.QtCore import QEvent, Signal, Qt, QPointF, QTimer

# Brute-force görünümünde bir başlık altında ÇİZİLEN aday sayısının üst sınırı. Aday
# metni asla kırpılmaz; yalnız gösterilen aday SAYISI sınırlanır ve başlıkta belirtilir.
_MAX_SHOWN = 1000
# Çok uzun adaylarda (uzun girdi) arayüzün donmaması için toplam karakter bütçesi:
# aşıldığında yine aday sayısı azaltılır (en az bir aday her zaman TAM gösterilir).
# Sınır yalnız bir SAYFAYI belirler: kalan adaylar "sonrakiler ▸" bağlantısıyla çizilir.
_MAX_SHOWN_CHARS = 400_000


class RichOutput(QTextEdit):
    flow_requested = Signal(list, str)   # steps, input_text

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setMouseTracking(True)
        self.viewport().setCursor(Qt.IBeamCursor)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)
        self.setFont(mono)
        self._tips = []    # (başlangıç, bitiş, ipucu)
        self._clicks = []  # (başlangıç, bitiş, steps)
        self._flow_input = ""
        self._press_pos = None   # sol tuşun basıldığı yer (tık / sürükleme ayrımı)
        self._press_t = 0.0      # ... ve anı (tek tık / çift tık ayrımı)
        # Tek tık akışı açar, çift tık kelime seçer: tıkın akışı, çift tıklama süresi
        # dolup ikinci tık gelmeyince yayılır.
        self._pending_flow = None
        self._flow_timer = QTimer(self)
        self._flow_timer.setSingleShot(True)
        self._flow_timer.timeout.connect(self._emit_flow)
        self._pages = []   # (başlangıç, bitiş, (bölüm, sayfa başlangıçları)) — sayfa bağlantıları
        self._brute = None  # GÖSTERİLEN brute sonucu (res, filt): sayfa bağlantısı ve kopya bunu kullanır
        self._page = {}     # bölüm → [önceki sayfaların başlangıçları…, gösterilen sayfanınki]
        self._cur = None
        self._in_block = False   # zengin çizim sürüyor (tek düzenleme bloğu)
        self._plain = None  # düz metin üretimi sürerken parça listesi (_w belgeye yazmaz)

    def setPlainText(self, text):
        self._end_block()
        self._cancel_flow()     # eski çıktıdaki tık yeni çıktı için pencere açmasın
        self._brute = None
        self._tips = []
        self._clicks = []
        self._pages = []
        # Magic/brute görünümünden kalan altı-çizili/renkli "cari format"ı temizle,
        # yoksa düz çıktı da altı çizili ve bağlantı gibi görünür.
        self.setCurrentCharFormat(QTextCharFormat())
        self.viewport().setCursor(Qt.IBeamCursor)
        super().setPlainText(text)

    def _index_at(self, pos):
        """Görünümdeki (viewport) noktanın ÜSTÜNDE durduğu karakterin belge konumu.

        Nokta bir karakterin üstünde değilse (satır sonundan sonraki boşluk, alt boşluk) -1.
        """
        p = QPointF(pos) + QPointF(self.horizontalScrollBar().value(), self.verticalScrollBar().value())
        idx = self.document().documentLayout().hitTest(p, Qt.ExactHit)
        if idx > 0:
            # hitTest en yakın karakter SINIRINI verir; nokta sınırın solundaysa önceki karakterdir
            cur = QTextCursor(self.document())
            cur.setPosition(idx)
            if pos.x() < self.cursorRect(cur).x():
                idx -= 1
        return idx

    @staticmethod
    def _find(ranges, idx):
        """Sıralı (başlangıç, bitiş, değer) aralıklarından idx'i içerenin değeri (ikili arama)."""
        i = bisect.bisect_right(ranges, idx, key=lambda r: r[0]) - 1
        if i >= 0 and ranges[i][0] <= idx < ranges[i][1]:
            return ranges[i][2]
        return None

    def event(self, e):
        if e.type() == QEvent.ToolTip:
            idx = self._index_at(self.viewport().mapFromGlobal(e.globalPos()))
            tip = self._find(self._tips, idx)
            if tip:
                QToolTip.showText(e.globalPos(), tip, self)
            else:
                QToolTip.hideText()
            return True
        return super().event(e)

    def mousePressEvent(self, e):
        self._press_pos = e.position().toPoint() if e.button() == Qt.LeftButton else None
        self._press_t = time.monotonic()
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        # Çift tıklama kelime seçer: ilk tıkın bekleyen akış penceresi açılmaz
        self._cancel_flow()
        if e.button() == Qt.LeftButton and not e.modifiers() & Qt.ShiftModifier:
            pos = e.position().toPoint()
            page = self._find(self._pages, self._index_at(pos))
            if page:
                # Sayfa bağlantısına hızlı art arda tıklamada Qt her ikinci basışı yalnız çift
                # tıklama olarak yollar: kelime seçmez, bir tık daha sayılır.
                self._show_page(*page)
            if page or self._on_nav_line(pos):
                # Bağlantının yanı da kelime seçmez: listenin sonunu/başını aşan hızlı tıklar
                # gezinme satırını (bağlantı metnini) seçili bırakmasın.
                e.accept()
                return
        super().mouseDoubleClickEvent(e)

    def _on_nav_line(self, pos):
        """Nokta bir gezinme satırının (sayfa bağlantısı içeren satır) hizasında mı?"""
        if not self._pages:
            return False
        block = self.cursorForPosition(pos).block()
        i = bisect.bisect_left(self._pages, block.position(), key=lambda r: r[0])
        return i < len(self._pages) and self._pages[i][0] < block.position() + block.length()

    def _emit_flow(self):
        pending, self._pending_flow = self._pending_flow, None
        if pending:
            self.flow_requested.emit(*pending)

    def _cancel_flow(self):
        """Bekleyen tek tıkın akışını iptal eder (çift tık, gizlenme, çıktının değişmesi)."""
        self._flow_timer.stop()
        self._pending_flow = None

    def hideEvent(self, e):
        # görünüm gizlendikten sonra bekleyen tık pencere açmasın
        self._cancel_flow()
        super().hideEvent(e)

    def mouseReleaseEvent(self, e):
        press, self._press_pos = self._press_pos, None
        pos = e.position().toPoint()
        super().mouseReleaseEvent(e)
        # Akış yalnız DÜZ SOL TIKLA açılır: sağ/orta tık (menü, yapıştırma) ve sürükleyerek
        # metin seçme açmaz.
        if (e.button() == Qt.LeftButton and press is not None
                and (pos - press).manhattanLength() < QApplication.startDragDistance()):
            idx = self._index_at(pos)
            page = self._find(self._pages, idx)
            if page and not e.modifiers() & Qt.ShiftModifier:   # Shift+tık seçimi uzatır, tık sayılmaz
                # seçim denetiminden ÖNCE: Qt hızlı tıkı üçlü tık sayıp satırı seçmiş olsa da tık sayılır
                self._show_page(*page)
                return
            steps = self._find(self._clicks, idx)
            if steps and not self.textCursor().hasSelection():
                # Hemen açma: çift tıklama süresi içinde ikinci tık gelirse bu bir kelime
                # seçmedir (mouseDoubleClickEvent bekleyen akışı iptal eder).
                self._pending_flow = (steps, self._flow_input)
                waited = int((time.monotonic() - self._press_t) * 1000)
                self._flow_timer.start(max(0, QApplication.doubleClickInterval() - waited))

    def mouseMoveEvent(self, e):
        # İmleç yalnız gerçekten tıklanabilir (akış / sayfa bağlantısı) aralıkta el; diğer yerde normal
        idx = self._index_at(e.position().toPoint())
        over = self._find(self._clicks, idx) is not None or self._find(self._pages, idx) is not None
        self.viewport().setCursor(Qt.PointingHandCursor if over else Qt.IBeamCursor)
        super().mouseMoveEvent(e)

    # ------------------------------------------------------------- yardımcılar
    def clear(self):
        self._end_block()   # önceki çizim hatayla yarıda kaldıysa bloğu açık bırakma
        self._cancel_flow()  # silinen çıktıdaki tık pencere açmasın
        self._brute = None   # gösterilen brute sonucu kalmadı (kopyalanmaz; belleği de bırakılır)
        # ipucu/tıklama aralıkları silinen metne aittir: boş belgede asılı kalmasın
        self._tips = []
        self._clicks = []
        self._pages = []
        super().clear()

    def _begin(self, brute=None):
        """Zengin çizimi başlatır. brute: çizilecek görünüm bir brute sonucuysa (res, filt)."""
        self.clear()
        self._brute = brute
        self._cur = self.textCursor()
        # Binlerce parça tek düzenleme bloğunda eklenir: yerleşim ve textChanged her
        # parçada değil, çizim sonunda bir kez çalışır (büyük listelerde belirgin hız).
        self._cur.beginEditBlock()
        self._in_block = True

    def _end_block(self):
        if self._in_block:
            self._in_block = False
            self._cur.endEditBlock()

    def _w(self, text, fmt=None, tip=None, steps=None, page=None):
        if self._plain is not None:     # düz metin üretimi (brute_plain_text): belgeye dokunulmaz
            self._plain.append(text)
            return
        start = self._cur.position()
        self._cur.insertText(text, fmt or QTextCharFormat())
        end = self._cur.position()
        if tip:
            self._tips.append((start, end, tip))
        if steps is not None:
            self._clicks.append((start, end, steps))
        if page is not None:
            self._pages.append((start, end, page))

    def _render_candidate(self, score, steps, key=None):
        scf = QTextCharFormat()
        scf.setFontWeight(QFont.Bold)
        scf.setForeground(QColor("#2d8" if score >= 0.7 else "#aa7"))
        self._w(f"  [{score*100:5.1f}%] ", scf, steps=steps)
        if key:
            kf = QTextCharFormat()
            kf.setForeground(QColor("#e0a040"))
            self._w(f"[anahtar: {key}] ", kf, steps=steps)
        arrow = QTextCharFormat()
        arrow.setForeground(QColor("#888"))
        for i, (algo, _params, res) in enumerate(steps):
            if i > 0:
                self._w("  →  ", arrow, steps=steps)
            last = (i == len(steps) - 1)
            tok = QTextCharFormat()
            tok.setForeground(QColor("#2d8" if last else "#4ea1ff"))
            tok.setFontUnderline(True)
            self._w(res.replace("\n", "⏎"), tok, tip=f"Algoritma: {algo}  (tıkla → tüm akış)", steps=steps)
        self._w("\n")   # satır sonu tıklanabilir değil (sağdaki boşluk akış açmasın)

    def _render_sweep(self, sweep):
        head = QTextCharFormat(); head.setFontWeight(QFont.Bold)
        hint = QTextCharFormat(); hint.setForeground(QColor("#888"))
        grey = QTextCharFormat(); grey.setForeground(QColor("#777"))
        ok_n = sum(1 for _n, r in sweep if r is not None)
        self._w(f"\nİLK TUR — tüm çözücüler girdiye uygulandı  ", head)
        self._w(f"({ok_n}/{len(sweep)} uygulandı)\n", hint)
        for name, res in sweep:
            self._w("  • ")
            lab = QTextCharFormat(); lab.setFontUnderline(True)
            if res is None:
                lab.setForeground(QColor("#777"))
                self._w(name, lab, tip=f"Algoritma: {name}")
                self._w("  (bu girdiye uygulanamadı)\n", grey)
            else:
                lab.setForeground(QColor("#6cf"))
                self._w(name, lab, tip=f"Algoritma: {name}")
                self._w(": " + res.replace("\n", "⏎") + "\n")

    def _finish(self):
        self._end_block()
        self._cur.movePosition(self._cur.MoveOperation.Start)
        self.setTextCursor(self._cur)

    # ------------------------------------------------------------- Magic görünümü
    def set_magic(self, st: dict):
        self._begin()
        self._flow_input = st.get("input", "")
        if st.get("empty"):
            self._w("(girdi boş)")
            self._finish()
            return

        head = QTextCharFormat(); head.setFontWeight(QFont.Bold)
        hint = QTextCharFormat(); hint.setForeground(QColor("#888"))

        self._w("GİRDİ PROFİLİ\n", head)
        for ln in st["profile"]:
            self._w("  " + ln + "\n")
        if st.get("note"):
            nf = QTextCharFormat(); nf.setForeground(QColor("#3a9"))
            self._w("  Not: " + st["note"] + "\n", nf)

        self._w("\nOLASI ÇÖZÜMLER  ", head)
        self._w(f"({len(st['ranked'])} aday · üstüne gel → algoritma · tıkla → tüm akış)\n", hint)

        if not st["ranked"]:
            self._w("  (anlamlı bir kod çözme bulunamadı)\n")
        else:
            top = st.get("top")
            items = st["ranked"] if top is None else st["ranked"][:top]
            for score, steps in items:
                self._render_candidate(score, steps)

        if st.get("sweep"):
            self._render_sweep(st["sweep"])
        self._finish()

    # -------------------------------------------------- Tam brute-force görünümü
    def set_brute_results(self, res: dict, filt: str = ""):
        self._brute = (res, filt)
        self._page = {}     # yeni sonuç / yeni filtre: her bölüm baştan gösterilir
        self._draw_brute()

    def _show_page(self, key, starts):
        """'sonrakiler ▸ / ◂ öncekiler' bağlantısı: bölümü istenen adaydan başlatıp yeniden çizer."""
        if self._brute is not None:
            self._page[key] = starts
            self._draw_brute(focus=key)

    def brute_plain_text(self) -> str:
        """Gösterilen brute sonucunun TAMAMI düz metin olarak ("Sonuçları kopyala" için).

        Ekran aday SAYISINI sayfalara böler; burada (etkin filtreyle eşleşen) TÜM adaylar,
        metinleri kırpılmadan yer alır. Satırlar ekrandakiyle aynı koddan üretilir; yalnız
        sayfa bağlantıları ve sayfa notları yoktur. Brute sonucu gösterilmiyorsa görünen metin.
        """
        if self._brute is None:
            return self.toPlainText()
        self._plain = parts = []
        try:
            self._write_brute(full=True)
        finally:
            self._plain = None
        return "".join(parts)

    def _draw_brute(self, focus=None):
        self._begin(self._brute)
        self._flow_input = self._brute[0].get("input", "")
        heads = self._write_brute()
        self._finish()
        if focus in heads:
            # sayfa değişti: o bölümün başlığı görünümün en üstüne gelsin
            cur = QTextCursor(self.document())
            cur.setPosition(heads[focus])
            self.setTextCursor(cur)
            bar = self.verticalScrollBar()
            bar.setValue(bar.value() + self.cursorRect(cur).top())

    def _write_brute(self, full=False):
        """Brute görünümünü _w ile yazar; bölüm → başlık satırının belge konumu sözlüğünü döndürür.

        full=False: ekrandaki sayfa (aday sayısı/karakter sınırı + sayfa bağlantıları).
        full=True: sayfalama yok, TÜM adaylar (düz metin kopyası).
        """
        res, filt = self._brute
        head = QTextCharFormat(); head.setFontWeight(QFont.Bold)
        hint = QTextCharFormat(); hint.setForeground(QColor("#888"))

        self._w("TAM BRUTE-FORCE SONUÇLARI\n", head)
        self._w(f"  Anahtar havuzu: {len(res.get('keys', []))}  ·  safha: {res.get('depth', '-')}\n", hint)
        for ln in res.get("profile", []):
            self._w("  " + ln + "\n")

        ranked = res.get("ranked") or []
        # İngilizce eşiğini geçemeyen ama okunur çıktılar (kısa metin, anahtar, hex, Türkçe vb.)
        other = res.get("other") or []
        filt = (filt or "").strip().lower()
        if filt:
            # filtre İKİ listede de arar: aranan çıktı çoğu zaman İngilizce cümle değildir
            ranked = [(sc, st) for sc, st in ranked if st and filt in st[-1][2].lower()]
            other = [(sc, st) for sc, st in other if st and filt in st[-1][2].lower()]

        link = QTextCharFormat(); link.setForeground(QColor("#4ea1ff")); link.setFontUnderline(True)
        unit = "eşleşme" if filt else "aday"
        heads = {}      # bölüm → başlık satırının belge konumu

        def section(key, title, items, extra=""):
            """Bölüm başlığını yazar; (çizilecek adaylar, önceki sayfa, sonraki sayfa, kalan sayı) döndürür."""
            if full:
                starts, shown = [0], items
            else:
                starts = self._page.get(key) or [0]
                if starts[-1] >= len(items):
                    starts = [0]
                shown = self._cap(items, starts[-1])
            start = starts[-1]
            end = start + len(shown)
            if start:
                cut = f" · {start + 1}–{end} gösteriliyor"
            elif end < len(items):
                cut = f" · ilk {len(shown)} gösteriliyor, " + ("filtreyi daraltın" if filt else "filtreleyin")
            else:
                cut = ""
            self._w("\n")
            if not full:
                heads[key] = self._cur.position()
            if filt:
                self._w(f"{title} — filtre: '{filt}'  ({len(items)} eşleşme{cut}{extra} · tıkla → akış)\n", head)
            else:
                self._w(f"{title} ({len(items)} aday{cut}{extra} · tıkla → akış)\n", head)
            prev = (key, starts[:-1]) if len(starts) > 1 else None
            more = (key, starts + [end]) if end < len(items) else None
            return shown, prev, more, len(items) - end

        def nav(prev, more, rest=0):
            """Sayfa bağlantıları: çizilmeyen adaylara ulaşmanın yolu (yalnız liste kesildiyse)."""
            if not (prev or more):
                return
            self._w("  ")
            if rest:
                self._w(f"{rest} {unit} daha  ·  ", hint)
            if prev:
                self._w("◂ öncekiler", link, tip="Önceki adayları göster", page=prev)
            elif not rest:
                # İlk sayfa: "sonrakiler ▸" öbür sayfalardakiyle aynı sütunda durur. Yoksa hızlı art
                # arda "◂ öncekiler" tıklanırken ilk sayfada imlecin altına ileri bağlantısı gelir
                # ve görünüm 1. ↔ 2. sayfa arasında seker.
                self._w(" " * len("◂ öncekiler  ·  "))
            if prev and more:
                self._w("  ·  ", hint)
            if more:
                self._w("sonrakiler ▸", link, tip="Sonraki adayları göster", page=more)
            self._w("\n")

        shown, prev, more, rest = section("ranked", "OLASI ÇÖZÜMLER", ranked)
        nav(prev, more)
        if not shown:
            self._w("  (eşleşen sonuç yok)\n" if filt else "  (anlamlı sonuç yok)\n")
        for score, steps in shown:
            self._render_candidate(score, steps)
        nav(None, more, rest)

        if other:
            shown, prev, more, rest = section("other", "DİĞER OKUNUR ÇIKTILAR", other,
                                              " · liste üst sınıra ulaştı" if res.get("other_truncated") else "")
            # Bu bölümün yüzdesi bir sıralama anahtarıdır (okunurluk − adım cezası), olasılık değil:
            # "olası çözüm" yüzdeleriyle karşılaştırılmasın diye filtreli görünümde de yazılır.
            if not filt:
                self._w("  (İngilizce skoru düşük ama okunur: kısa metin, anahtar, hex, başka dil vb.)\n", hint)
            self._w("  (sıra: okunurluğu yüksek ve az adımlı olan önce; yüzde bir olasılık değildir)\n", hint)
            nav(prev, more)
            for score, steps in shown:
                self._render_candidate(score, steps)
            nav(None, more, rest)

        if not filt and res.get("sweep"):
            self._render_sweep(res["sweep"])
        return heads

    @staticmethod
    def _cap(items, start=0):
        """Çizilecek adayları sınırlar (aday sayısı + toplam karakter). Aday METNİ kırpılmaz."""
        out, chars = [], 0
        for i in range(start, len(items)):
            item = items[i]
            if len(out) >= _MAX_SHOWN:
                break
            size = sum(len(r) for _algo, _params, r in item[1])
            if out and chars + size > _MAX_SHOWN_CHARS:
                break
            out.append(item)
            chars += size
        return out
