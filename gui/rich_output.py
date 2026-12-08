"""Çıktı alanı: düz metin + Otomatik analiz için ipuçlu, tıklanabilir görünüm.

- Normal araçlarda düz metin.
- Otomatik analiz (Magic): her aday adım adım (KISALTMADAN) çizilir:
  ``  [ 85.0%] [anahtar: K] Base64 → ROT13:  sonuç1  →  nihai   akış ›``
  Bir sonucun üstüne gelince ipucu algoritma adını gösterir. Adayın tüm akışı yalnız
  PUANA ya da satır sonundaki "akış ›" belirtecine düz sol tıkla, bırakışta hemen açılır
  (flow_requested). Sonuç metni seçilebilir düz metindir: tık akış açmaz, çift tık kelime seçer.
- Tam brute-force: çizilen aday SAYISI sınırlıdır; kalanlara liste içindeki
  "sonrakiler ▸ / ◂ öncekiler" bağlantılarıyla ulaşılır. Kopyalama için
  brute_plain_text() TÜM adayları (sayfalamadan) düz metin olarak verir.
İpucu/tıklama aralıkları her çizimde sıfırlanır → çıktı değişince güncellenir.
Renkler gui.theme rollerinden okunur; tema değişince son zengin görünüm yeniden çizilir.
"""
from __future__ import annotations

import bisect

from PySide6.QtWidgets import QTextEdit, QToolTip, QApplication
from PySide6.QtGui import QTextCharFormat, QFont, QTextCursor
from PySide6.QtCore import QEvent, Signal, Qt, QPointF

from . import theme

# Brute-force görünümünde bir başlık altında ÇİZİLEN aday sayısının üst sınırı. Aday
# metni asla kırpılmaz; yalnız gösterilen aday SAYISI sınırlanır ve başlıkta belirtilir.
_MAX_SHOWN = 1000
# Çok uzun adaylarda (uzun girdi) arayüzün donmaması için toplam karakter bütçesi:
# aşıldığında yine aday sayısı azaltılır (en az bir aday her zaman TAM gösterilir).
# Sınır yalnız bir SAYFAYI belirler: kalan adaylar "sonrakiler ▸" bağlantısıyla çizilir.
_MAX_SHOWN_CHARS = 400_000

#: Adayın tüm akışını açan belirteç (satır sonunda; düz metin kopyasında yer almaz)
FLOW_MARK = "akış ›"
_FLOW_TIP = "Tüm akışı göster"
#: Aday listesi başlıklarındaki tıklama ipucu
_CLICK_HINT = "puana ya da «akış ›» işaretine tıkla → tüm akış"


def _fmt(role=None, bold=False, underline=False):
    """Tema rolünden renkli karakter biçimi."""
    f = QTextCharFormat()
    if role:
        f.setForeground(theme.color(role))
    if bold:
        f.setFontWeight(QFont.Bold)
    if underline:
        f.setFontUnderline(True)
    return f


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
        self._pages = []   # (başlangıç, bitiş, (bölüm, sayfa başlangıçları)) — sayfa bağlantıları
        self._brute = None  # GÖSTERİLEN brute sonucu (res, filt): sayfa bağlantısı ve kopya bunu kullanır
        self._magic = None  # GÖSTERİLEN Magic durumu (tema değişince yeniden çizilir)
        self._page = {}     # bölüm → [önceki sayfaların başlangıçları…, gösterilen sayfanınki]
        self._cur = None
        self._in_block = False   # zengin çizim sürüyor (tek düzenleme bloğu)
        self._plain = None  # düz metin üretimi sürerken parça listesi (_w belgeye yazmaz)
        theme.notifier().changed.connect(self._on_theme)

    def _on_theme(self):
        """Renk düzeni değişti: son zengin görünüm etkin temanın renkleriyle yeniden çizilir
        (metin, gösterilen sayfa ve kaydırma konumu aynı kalır). Düz metin etkilenmez."""
        if self._brute is None and self._magic is None:
            return
        bar = self.verticalScrollBar()
        pos = bar.value()
        if self._brute is not None:
            self._draw_brute()
        else:
            self.set_magic(self._magic)
        bar.setValue(pos)

    def setPlainText(self, text):
        self._end_block()
        self._brute = None
        self._magic = None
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
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        # Çift tıklama kelime seçer (sonuç metni tıklanabilir değildir: akış açılmaz)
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

    def mouseReleaseEvent(self, e):
        press, self._press_pos = self._press_pos, None
        pos = e.position().toPoint()
        super().mouseReleaseEvent(e)
        # Akış yalnız DÜZ SOL TIKLA açılır: sağ/orta tık (menü, yapıştırma), Shift+tık (seçimi
        # uzatır) ve sürükleyerek metin seçme açmaz. Tıklanabilir olan yalnız puan ve "akış ›"
        # belirtecidir (seçilebilir metinle çakışmaz): beklemeden, bırakışta açılır.
        if (e.button() == Qt.LeftButton and press is not None
                and not e.modifiers() & Qt.ShiftModifier
                and (pos - press).manhattanLength() < QApplication.startDragDistance()):
            idx = self._index_at(pos)
            page = self._find(self._pages, idx)
            if page:
                # seçim denetiminden ÖNCE: Qt hızlı tıkı üçlü tık sayıp satırı seçmiş olsa da tık sayılır
                self._show_page(*page)
                return
            steps = self._find(self._clicks, idx)
            if steps and not self.textCursor().hasSelection():
                self.flow_requested.emit(steps, self._flow_input)

    def mouseMoveEvent(self, e):
        # İmleç yalnız gerçekten tıklanabilir (akış / sayfa bağlantısı) aralıkta el; diğer yerde normal
        idx = self._index_at(e.position().toPoint())
        over = self._find(self._clicks, idx) is not None or self._find(self._pages, idx) is not None
        self.viewport().setCursor(Qt.PointingHandCursor if over else Qt.IBeamCursor)
        super().mouseMoveEvent(e)

    # ------------------------------------------------------------- yardımcılar
    def clear(self):
        self._end_block()   # önceki çizim hatayla yarıda kaldıysa bloğu açık bırakma
        self._brute = None   # gösterilen brute sonucu kalmadı (kopyalanmaz; belleği de bırakılır)
        self._magic = None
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
        """Aday satırı: ``  [ 85.0%] [anahtar: K] A → B:  sonuç1  →  nihai   akış ›``.

        Ara ve nihai sonuçlar TAM yazılır (satır sonu → ⏎). Tıklanabilir olan yalnız puan ve
        "akış ›" belirtecidir; belirteç düz metin kopyasında (brute_plain_text) yer almaz.
        """
        self._w("  ")
        self._w(f"[{score*100:5.1f}%]", _fmt("ok" if score >= 0.7 else "muted", bold=True),
                tip=_FLOW_TIP, steps=steps)
        self._w(" ")
        if key:
            self._w(f"[anahtar: {key}] ", _fmt("key"))
        muted = _fmt("muted")
        if steps:
            self._w(" → ".join(algo for algo, _params, _res in steps) + ":  ", muted)
        for i, (algo, _params, res) in enumerate(steps):
            if i > 0:
                self._w("  →  ", muted)
            last = (i == len(steps) - 1)
            self._w(res.replace("\n", "⏎"), _fmt("ok" if last else "link"), tip=f"Algoritma: {algo}")
        if self._plain is None:
            self._w("   ")
            self._w(FLOW_MARK, _fmt("link"), tip=_FLOW_TIP, steps=steps)
        self._w("\n")   # satır sonu tıklanabilir değil (sağdaki boşluk akış açmasın)

    def _render_sweep(self, sweep):
        head = _fmt(bold=True)
        muted = _fmt("muted")
        ok_n = sum(1 for _n, r in sweep if r is not None)
        self._w(f"\nİLK TUR — tüm çözücüler girdiye uygulandı  ", head)
        self._w(f"({ok_n}/{len(sweep)} uygulandı)\n", muted)
        for name, res in sweep:
            self._w("  • ")
            if res is None:
                self._w(name, muted, tip=f"Algoritma: {name}")
                self._w("  (bu girdiye uygulanamadı)\n", muted)
            else:
                self._w(name, _fmt("link"), tip=f"Algoritma: {name}")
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
            self._magic = st
            return

        head = _fmt(bold=True)
        hint = _fmt("muted")

        self._w("GİRDİ PROFİLİ\n", head)
        for ln in st["profile"]:
            self._w("  " + ln + "\n")
        if st.get("note"):
            self._w("  Not: " + st["note"] + "\n", _fmt("note"))

        self._w("\nOLASI ÇÖZÜMLER  ", head)
        self._w(f"({len(st['ranked'])} aday · {_CLICK_HINT})\n", hint)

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
        self._magic = st     # yalnız başarıyla çizilen durum tema değişiminde yeniden çizilir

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
        sayfa bağlantıları, sayfa notları ve satır sonundaki "akış ›" belirteci yoktur. Brute sonucu gösterilmiyorsa görünen metin.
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
        head = _fmt(bold=True)
        hint = _fmt("muted")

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

        # Sayfa bağlantıları gerçek gezinme bağlantısıdır: altı çizili kalan tek parça bunlardır
        link = _fmt("link", underline=True)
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
            # Başlık kalın; parantez içi (sayı + tıklama ipucu) Otomatik analizdeki gibi soluk ve normal ağırlıkta
            if filt:
                self._w(f"{title} — filtre: '{filt}'  ", head)
                self._w(f"({len(items)} eşleşme{cut}{extra} · {_CLICK_HINT})\n", hint)
            else:
                self._w(f"{title} ", head)
                self._w(f"({len(items)} aday{cut}{extra} · {_CLICK_HINT})\n", hint)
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
