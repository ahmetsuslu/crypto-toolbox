"""Çıktı alanı: düz metin + Otomatik analiz için ipuçlu, tıklanabilir görünüm.

- Normal araçlarda düz metin.
- Otomatik analiz (Magic): her aday adım adım (KISALTMADAN) çizilir:
  ``  [ 85.0%] [anahtar: K] Base64 → ROT13:  sonuç1  →  nihai   akış ›``
  Bir sonucun üstüne gelince ipucu algoritma adını gösterir. Adayın tüm akışı yalnız
  PUANA ya da satır sonundaki "akış ›" belirtecine düz sol tıkla, bırakışta hemen açılır
  (flow_requested). Sonuç metni seçilebilir düz metindir: tık akış açmaz, çift tık kelime seçer.
  Adım ``(algo, params, res)`` ya da dördüncü öğeli ``(algo, params, res, spec)`` olabilir;
  sinyaller adımları olduğu gibi taşır.
- Tam brute-force: çizilen aday SAYISI sınırlıdır; kalanlara liste içindeki
  "sonrakiler ▸ / ◂ öncekiler" bağlantılarıyla ulaşılır. Kopyalama için
  brute_plain_text() TÜM adayları (sayfalamadan) düz metin olarak verir.
- Uygulanabilir adaylar (set_candidates, ör. İkili dizi → metin otomatik modu):
  ``[Uygula]  [ 76.0%] etiket:  tam metin``; "[Uygula]" tıkı apply_requested(ayar sözlüğü).
- Aday seçimi: zengin görünümde bir aday SATIRINA düz sol tık (metin seçme sürüklemesi hariç)
  o adayı seçili yapar ve satırı vurgular; aday dışındaki bir yere tık seçimi kaldırır.
  Seçim yeniden çizimde (sayfa, filtre, tema) aynı aday hâlâ görünüyorsa korunur.
  Sağ tık menüsü adayı girdiye / Pano'ya / reçeteye / akışa gönderir.
İpucu/tıklama aralıkları her çizimde sıfırlanır → çıktı değişince güncellenir.
Renkler gui.theme rollerinden okunur; tema değişince son zengin görünüm yeniden çizilir.
"""
from __future__ import annotations

import bisect

from PySide6.QtWidgets import QTextEdit, QToolTip, QApplication, QMenu
from PySide6.QtGui import QTextCharFormat, QFont, QTextCursor, QTextFormat, QKeySequence
from PySide6.QtCore import QEvent, Signal, Qt, QPointF

from core import rawbytes as R

from . import theme
from .rawfont import RawHighlighter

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
#: Uygulanabilir adayın başındaki belirteç (düz metin kopyasında yer almaz)
APPLY_MARK = "[Uygula]"
_APPLY_TIP = "Bu ayarı uygula"
#: Seçili aday satırının zemin rolü (üzerindeki tüm metin rolleri her temada ≥ 4.5:1 okunur)
SELECTION_BG = "info_bg"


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
    #: Seçili aday değişti (seçim kalkınca da); seçili aday: selected_candidate()
    candidate_selected = Signal()
    #: "Sonucu girdiye gönder": adayın nihai metni
    send_to_input = Signal(str)
    #: "Pano'ya ekle": (metin, not) — not "<zincir> zinciri" ya da uygulanabilir adayın etiketi
    pin_requested = Signal(str, str)
    #: "Reçete olarak aç": (adımlar olduğu gibi, girdi metni)
    open_as_recipe = Signal(list, str)
    #: Otomatik analiz adayından devam: (adımlar, girdi) — sonuç yeni girdi olur, adımlar önek
    continue_magic = Signal(list, str)
    #: Adayın sonucunu genel anahtar yap
    make_global_key = Signal(str)
    #: Pano'ya anahtar adayı olarak ekle: (metin, not)
    pin_as_key = Signal(str, str)
    #: Adayı araca gönder: (adımlar, girdi, araç adı)
    send_to_tool = Signal(list, str, str)
    #: Bilinen biçimi çöz: (blok metni, araç adı, araç değerleri)
    solve_format = Signal(str, str, dict)
    #: Uygulanabilir adayın "[Uygula]" belirteci / "Bu ayarı uygula": adayın ayar sözlüğü
    apply_requested = Signal(dict)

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
        self._applies = []  # (başlangıç, bitiş, ayar sözlüğü) — "[Uygula]" belirteçleri
        self._rows = []    # (satır başı, satır sonu, aday sözlüğü) — seçilebilir aday satırları
        self._sel = None   # seçili aday sözlüğü (görünümdeki satırın sözlüğü)
        self._sel_range = None   # seçili satırın (başlangıç, bitiş) belge aralığı
        self._flow_input = ""
        self._press_pos = None   # sol tuşun basıldığı yer (tık / sürükleme ayrımı)
        self._pages = []   # (başlangıç, bitiş, (bölüm, sayfa başlangıçları)) — sayfa bağlantıları
        self._brute = None  # GÖSTERİLEN brute sonucu (res, filt): sayfa bağlantısı ve kopya bunu kullanır
        self._magic = None  # GÖSTERİLEN Magic durumu (tema değişince yeniden çizilir)
        self._cands = None  # GÖSTERİLEN uygulanabilir adaylar (başlık, adaylar, not)
        self._page = {}     # bölüm → [önceki sayfaların başlangıçları…, gösterilen sayfanınki]
        self._cur = None
        self._in_block = False   # zengin çizim sürüyor (tek düzenleme bloğu)
        self._plain = None  # düz metin üretimi sürerken parça listesi (_w belgeye yazmaz)
        theme.notifier().changed.connect(self._on_theme)
        # ham baytlar (bkz. core.rawbytes) yazı tipi yedeğiyle okunur çizilir; burada yalnız boyanır
        self._raw_hl = RawHighlighter(self.document())
        self._src_text = None

    def _on_theme(self):
        """Renk düzeni değişti: son zengin görünüm etkin temanın renkleriyle yeniden çizilir
        (metin, gösterilen sayfa, seçili aday ve kaydırma konumu aynı kalır). Düz metin etkilenmez."""
        if not self._is_rich():
            return
        bar = self.verticalScrollBar()
        pos = bar.value()
        if self._brute is not None:
            self._draw_brute()
        elif self._magic is not None:
            self.set_magic(self._magic)
        else:
            self.set_candidates(*self._cands)
        bar.setValue(pos)

    def _is_rich(self):
        return self._brute is not None or self._magic is not None or self._cands is not None

    def setPlainText(self, text):
        self._end_block()
        self._reset()
        self._src_text = text    # hex eylemleri için özgün metin (Qt CR/CRLF'yi LF yapar)
        # Magic/brute görünümünden kalan altı-çizili/renkli "cari format"ı temizle,
        # yoksa düz çıktı da altı çizili ve bağlantı gibi görünür.
        self.setCurrentCharFormat(QTextCharFormat())
        self.viewport().setCursor(Qt.IBeamCursor)
        super().setPlainText(text)
        self._select(None)      # düz metin görünümünde seçili aday yoktur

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

    def _row_at(self, pos):
        """Görünümdeki noktanın hizasındaki aday satırı (başlangıç, bitiş, aday) ya da None.

        Satırın sağındaki boşluk da satıra aittir (vurgu tüm genişliği kaplar); satırlar arası
        başlıklar, boş satırlar ve belgenin altındaki boşluk aday değildir. Aday metnindeki
        ``\\r`` / U+2029 belgeyi bloklara böler: adayın aralığındaki HER blok o adaya aittir.
        """
        if not self._rows:
            return None
        p = QPointF(pos) + QPointF(self.horizontalScrollBar().value(), self.verticalScrollBar().value())
        layout = self.document().documentLayout()
        idx = layout.hitTest(p, Qt.FuzzyHit)
        if idx < 0:
            return None
        block = self.document().findBlock(idx)
        rect = layout.blockBoundingRect(block)
        if not rect.top() <= p.y() < rect.bottom():
            return None
        i = bisect.bisect_right(self._rows, block.position(), key=lambda r: r[0]) - 1
        if i >= 0 and self._rows[i][0] <= block.position() <= self._rows[i][1]:
            return self._rows[i]
        return None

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
            tip = self._raw_tip(idx) or self._find(self._tips, idx)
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
            row = self._row_at(pos)
            if row is not None:
                self._select(row)       # aday satırında çift tık: kelime seçer, aday da seçili olur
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
            # Aday satırına tık adayı seçer; aday dışına (başlık, boş satır, alt boşluk) tık seçimi
            # kaldırır. Akış / uygula sinyali seçimden SONRA yayılır (dinleyici seçimi görür).
            self._select(self._row_at(pos))
            apply = self._find(self._applies, idx)
            if apply is not None:
                self.apply_requested.emit(apply)
                return
            steps = self._find(self._clicks, idx)
            if steps and not self.textCursor().hasSelection():
                self.flow_requested.emit(steps, self._flow_input)

    def mouseMoveEvent(self, e):
        # İmleç yalnız gerçekten tıklanabilir (akış / uygula / sayfa bağlantısı) aralıkta el; diğer yerde normal
        idx = self._index_at(e.position().toPoint())
        over = (self._find(self._clicks, idx) is not None or self._find(self._pages, idx) is not None
                or self._find(self._applies, idx) is not None)
        self.viewport().setCursor(Qt.PointingHandCursor if over else Qt.IBeamCursor)
        super().mouseMoveEvent(e)

    # ------------------------------------------------------------- aday seçimi
    def selected_candidate(self):
        """Seçili aday ya da None (düz metin görünümünde her zaman None).

        Magic / brute adayı: ``{"score", "steps", "key", "result", "chain", "input"}`` — steps
        adımları olduğu gibi (dördüncü öğeyle) taşır, result nihai metin, chain "A → B", input
        adayın çözdüğü girdi metni (akış / "Reçete olarak aç" bunu kullanır).
        Uygulanabilir aday: ``{"score", "label", "result", "apply"}``.
        """
        if self._sel is None or not self._is_rich():
            return None
        return dict(self._sel)

    def clear_selection_candidate(self):
        """Aday seçimini kaldırır (seçim varsa candidate_selected yayılır)."""
        self._select(None)

    def _select(self, row):
        """row = (başlangıç, bitiş, aday) ya da None. Seçim değiştiyse candidate_selected yayar."""
        prev = self._sel
        if row is None:
            self._sel, self._sel_range = None, None
        else:
            self._sel_range, self._sel = (row[0], row[1]), row[2]
        self._paint_selection()
        if self._sel is not prev:
            self.candidate_selected.emit()

    def _paint_selection(self):
        """Seçili satırı tema zemin rolüyle tüm genişlikte vurgular (seçim yoksa vurgu kalkar)."""
        if self._sel_range is None:
            self.setExtraSelections([])
            return
        a, b = self._sel_range
        sel = QTextEdit.ExtraSelection()
        cur = QTextCursor(self.document())
        cur.setPosition(a)
        # satır sonu da seçime girer: FullWidthSelection yalnız satır sonunu içeren seçimi
        # görünümün sağ kenarına kadar uzatır (sarılan satırların her görsel satırı dahil)
        cur.setPosition(min(b + 1, self.document().characterCount() - 1), QTextCursor.KeepAnchor)
        sel.cursor = cur
        fmt = QTextCharFormat()
        fmt.setBackground(theme.color(SELECTION_BG))
        fmt.setProperty(QTextFormat.FullWidthSelection, True)
        sel.format = fmt
        self.setExtraSelections([sel])

    @staticmethod
    def _same(a, b):
        """İki aday sözlüğü AYNI aday mı (aynı adım / ayar nesnesi, puan ve girdi)?"""
        obj = "apply" if "apply" in a else "steps"
        return (a.get(obj) is b.get(obj) and a.get("score") == b.get("score")
                and a.get("input") == b.get("input") and a.keys() == b.keys())

    @staticmethod
    def _ident(d):
        """Puandan bağımsız aday kimliği: (girdi, [(algoritma, parametre)…], nihai sonuç).
        Canlı yeniden çalışmada puan değişse de aynı zincir seçili kalır."""
        steps = d.get("steps") if isinstance(d, dict) else None
        if not steps:
            return None
        return (d.get("input"), tuple((str(s[0]), str(s[1])) for s in steps), str(steps[-1][2]))

    def _reselect(self):
        """Yeniden çizimden sonra: önceki seçili aday hâlâ görünüyorsa yeni satırında seçili
        kalır (sinyal yok); görünmüyorsa seçim kalkar (candidate_selected yayılır)."""
        prev = self._sel
        if prev is None:
            self._paint_selection()
            return
        row = (next((r for r in self._rows if self._same(r[2], prev)), None)
               or next((r for r in self._rows if r[2] == prev), None)
               or next((r for r in self._rows if self._ident(r[2]) == self._ident(prev)
                        and self._ident(prev) is not None), None))
        if row is None:
            self._select(None)
        else:
            self._sel_range, self._sel = (row[0], row[1]), row[2]
            self._paint_selection()

    # ------------------------------------------------------------- sağ tık menüsü
    def contextMenuEvent(self, e):
        menu = self._menu_at(e.pos())
        if menu is None:
            # düz metin: Qt'nin standart menüsü + hex eylemleri (seçili ya da tüm metin)
            menu = self.createStandardContextMenu(e.pos())
            self._add_hex_actions(menu, None)
        self._exec_menu(menu, e.globalPos())
        menu.deleteLater()

    def _menu_at(self, pos):
        """Görünümdeki noktanın sağ tık menüsü: aday satırında aday menüsü (aday seçili olur),
        zengin görünümün başka yerinde standart eylemler + tüm rapor; düz metinde None."""
        if not self._is_rich():
            return None
        row = self._row_at(pos)
        if row is not None:
            self._select(row)               # menü hangi aday için açıldıysa o seçili görünür
            return self._candidate_menu(row[2])
        return self._report_menu()

    @staticmethod
    def _exec_menu(menu, global_pos):
        menu.exec(global_pos)

    def _candidate_menu(self, candidate) -> QMenu:
        """Aday satırının sağ tık menüsü (gösterilmez; contextMenuEvent gösterir)."""
        menu = QMenu(self)
        result = candidate.get("result", "")
        if "apply" in candidate:
            apply = candidate["apply"]
            menu.addAction("Bu ayarı uygula", lambda: self.apply_requested.emit(apply))
            menu.addAction("Sonucu girdiye gönder", lambda: self.send_to_input.emit(result))
            menu.addAction("Pano'ya ekle",
                           lambda: self.pin_requested.emit(result, candidate.get("label", "")))
        else:
            steps = candidate.get("steps") or []
            note = f"{candidate.get('chain', '')} zinciri"
            inp = candidate.get("input", self._flow_input)
            menu.addAction("Sonucu girdiye gönder", lambda: self.send_to_input.emit(result))
            menu.addAction("Pano'ya ekle", lambda: self.pin_requested.emit(result, note))
            menu.addAction("Reçete olarak aç", lambda: self.open_as_recipe.emit(steps, inp))
            menu.addAction("Akışı göster", lambda: self.flow_requested.emit(steps, inp))
            self._add_format_actions(menu, result)
            self._add_hex_actions(menu, result)
            if self._magic is not None and self._brute is None:
                menu.addSeparator()
                menu.addAction("Bu adaydan Magic'e devam et",
                               lambda: self.continue_magic.emit(steps, inp))
                menu.addAction("Genel anahtar yap", lambda: self.make_global_key.emit(result))
                menu.addAction("Pano'ya anahtar adayı olarak ekle",
                               lambda: self.pin_as_key.emit(result, note))
                tools = self.tool_provider() if callable(self.tool_provider) else []
                if tools:
                    sub = menu.addMenu("Bu adayı araca gönder")
                    for name in tools:
                        sub.addAction(name, lambda n=name: self.send_to_tool.emit(steps, inp, n))
        menu.addSeparator()
        self._add_standard(menu)
        return menu

    def _add_format_actions(self, menu, result):
        """Sonuç (ya da içindeki blok) bilinen bir biçimse: 'Bu biçimi çöz: …' eylemleri.
        Bu uygulamada çözücüsü olmayan biçim etkisiz eylem olarak dış aracı söyler."""
        from core.ops.signatures import detect, next_stage_blocks
        sigs = detect(result) or next_stage_blocks(result)
        if not sigs:
            return
        menu.addSeparator()
        for sig in sigs[:6]:
            if sig.get("tool"):
                tool, values = sig["tool"]
                block = sig["text"].strip()
                menu.addAction(f"Bu biçimi çöz: {sig['name']}",
                               lambda b=block, t=tool, v=dict(values): self.solve_format.emit(b, t, v))
            else:
                ext = sig.get("external") or "dış araç"
                act = menu.addAction(f"{sig['name']}: bu uygulamada çözücü yok ({ext})")
                act.setEnabled(False)

    def _report_menu(self) -> QMenu:
        """Zengin görünümde aday dışındaki yerin menüsü: standart eylemler + tüm rapor."""
        menu = QMenu(self)
        self._add_standard(menu)
        return menu

    def _add_standard(self, menu):
        """Kopyala / Tümünü seç, ayırıcı, Tüm raporu kopyala."""
        act = menu.addAction("Kopyala", self.copy)
        act.setShortcut(QKeySequence.Copy)
        act.setEnabled(self.textCursor().hasSelection())
        act = menu.addAction("Tümünü seç", self.selectAll)
        act.setShortcut(QKeySequence.SelectAll)
        menu.addSeparator()
        menu.addAction("Tüm raporu kopyala", self._copy_report)

    def _copy_report(self):
        # rapor insan içindir: ham baytlar Latin-1 harfiyle (başka uygulamada da okunur kalsın)
        QApplication.clipboard().setText(R.to_display(self._report_text()).replace("\x00", "␀"))

    def _report_text(self) -> str:
        """Gösterilen raporun TAMAMI düz metin olarak: brute'ta tüm adaylar (brute_plain_text);
        tıklanabilir belirteçler ("akış ›", "[Uygula]") yer almaz."""
        if self._brute is not None:
            return self.brute_plain_text()
        if self._magic is None and self._cands is None:
            return self.toPlainText()
        self._plain = parts = []
        try:
            if self._magic is not None:
                self._write_magic(self._magic)
            else:
                self._write_candidates(*self._cands)
        finally:
            self._plain = None
        return "".join(parts)

    # ------------------------------------------------------------- ham baytlar
    def _raw_tip(self, idx):
        """İmlecin altındaki karakter ham baytsa "ham bayt 0xCE (206)"."""
        if idx is None or idx < 0:
            return None
        ch = self.document().characterAt(idx)
        return f"ham bayt 0x{R.raw_byte(ch):02X} ({R.raw_byte(ch)})" if ch and R.is_raw(ch) else None

    def _hex_source(self, result):
        if result is not None:
            return result
        cur = self.textCursor()
        if cur.hasSelection():
            return cur.selection().toPlainText()
        if self._src_text is not None and not self._is_rich():
            return self._src_text
        return self.toPlainText()

    def _add_hex_actions(self, menu, result):
        """"Hex olarak kopyala" / "Hex dökümü…": adayın sonucu (result) ya da seçili/tüm metin;
        ham baytlar özgün değerleriyle."""
        menu.addSeparator()
        menu.addAction("Hex olarak kopyala", lambda: QApplication.clipboard().setText(
            R.encode_lossless(self._hex_source(result)).hex()))
        menu.addAction("Hex dökümü…", lambda: show_hexdump(
            self, R.encode_lossless(self._hex_source(result))))

    # ------------------------------------------------------------- yardımcılar
    def _reset(self):
        """Gösterilen zengin görünümün durumunu bırakır (seçili aday HARİÇ; onu çağıran yönetir)."""
        self._brute = None   # gösterilen brute sonucu kalmadı (kopyalanmaz; belleği de bırakılır)
        self._magic = None
        self._cands = None
        # ipucu/tıklama aralıkları silinen metne aittir: boş belgede asılı kalmasın
        self._tips = []
        self._clicks = []
        self._pages = []
        self._applies = []
        self._rows = []
        self._sel_range = None
        self._src_text = None
        self.setExtraSelections([])

    def clear(self):
        self._end_block()   # önceki çizim hatayla yarıda kaldıysa bloğu açık bırakma
        self._reset()
        super().clear()
        self._select(None)

    def _begin(self, brute=None):
        """Zengin çizimi başlatır. brute: çizilecek görünüm bir brute sonucuysa (res, filt).

        Seçili aday burada BIRAKILMAZ: _finish onu yeni görünümde arar (bulamazsa kaldırır)."""
        self._end_block()
        self._reset()
        super().clear()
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

    def _w(self, text, fmt=None, tip=None, steps=None, page=None, apply=None):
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
        if apply is not None:
            self._applies.append((start, end, apply))

    #: "Bu adayı araca gönder" alt menüsünün araç listesini veren işlev (ana pencere kurar)
    tool_provider = None

    def _render_candidate(self, score, steps, key=None, parts=None):
        """Aday satırı: ``  [ 85.0%] [anahtar: K] A → B:  sonuç1  →  nihai   akış ›``.

        Ara ve nihai sonuçlar TAM yazılır (satır sonu → ⏎). Tıklanabilir olan yalnız puan ve
        "akış ›" belirtecidir; belirteç düz metin kopyasında (brute_plain_text) yer almaz.
        Adım üçlü ya da dörtlü olabilir (``algo, params, res, *spec``). Satır seçilebilir adaydır.
        """
        line = self._cur.position() if self._plain is None else None
        self._w("  ")
        tip = _FLOW_TIP
        if parts:
            # Puan dökümü (Otomatik analiz): dil ve biçim bileşenleri
            fl = parts.get("format_label")
            tip = (f"İngilizce {parts.get('en', 0):.2f} · Türkçe {parts.get('tr', 0):.2f}"
                   + (f" · Biçim: {fl}" if fl else "")
                   + f" · okunurluk {parts.get('rd', 0):.2f}" + chr(10) + _FLOW_TIP)
        self._w(f"[{score*100:5.1f}%]", _fmt("ok" if score >= 0.7 else "muted", bold=True),
                tip=tip, steps=steps)
        self._w(" ")
        if key:
            self._w(f"[anahtar: {key}] ", _fmt("key"))
        muted = _fmt("muted")
        chain = " → ".join(step[0] for step in steps)
        if steps:
            self._w(chain + ":  ", muted)
        for i, step in enumerate(steps):
            algo, _params, res, *_rest = step
            if i > 0:
                self._w("  →  ", muted)
            last = (i == len(steps) - 1)
            self._w(res.replace("\n", "⏎"), _fmt("ok" if last else "link"), tip=f"Algoritma: {algo}")
        if self._plain is None:
            self._w("   ")
            self._w(FLOW_MARK, _fmt("link"), tip=_FLOW_TIP, steps=steps)
            self._rows.append((line, self._cur.position(),
                               {"score": score, "steps": steps, "key": key or None,
                                "result": steps[-1][2] if steps else "", "chain": chain,
                                "input": self._flow_input}))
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
        self._reselect()

    def _abort(self):
        """Zengin çizim yarıda hata verdi: yarım metin düz metin olarak kalır (aday satırı,
        tıklama hedefi, tema yeniden çizimi yok) ve seçili aday kalkar (candidate_selected)."""
        self._end_block()
        self._reset()
        self._select(None)

    # ------------------------------------------------------------- Magic görünümü
    def set_magic(self, st: dict):
        self._begin()
        try:
            self._flow_input = st.get("input", "")
            self._write_magic(st)
            self._finish()
        except BaseException:
            self._abort()
            raise
        self._magic = st     # yalnız başarıyla çizilen durum tema değişiminde yeniden çizilir

    def _write_magic(self, st):
        """Magic görünümünü _w ile yazar (belgeye ya da düz metin parçalarına)."""
        if st.get("empty"):
            self._w("(girdi boş)")
            return

        head = _fmt(bold=True)
        hint = _fmt("muted")

        self._w("GİRDİ PROFİLİ\n", head)
        for ln in st["profile"]:
            self._w("  " + ln + "\n")
        if st.get("note"):
            self._w("  Not: " + st["note"] + "\n", _fmt("note"))

        self._w("\nADAYLAR  ", head)
        self._w(f"({len(st['ranked'])} aday · {_CLICK_HINT})\n", hint)

        if not st["ranked"]:
            self._w("  (anlamlı bir kod çözme bulunamadı)\n")
        else:
            from core.ops.analysis import magic_key_label
            top = st.get("top")
            items = st["ranked"] if top is None else st["ranked"][:top]
            from core.ops.analysis import next_stage_label
            parts = st.get("score_parts") or {}
            nxt = st.get("next_stage") or {}
            for score, steps in items:
                self._render_candidate(score, steps, magic_key_label(steps) or None,
                                       parts.get(steps[-1][2]) if steps else None)
                if steps and steps[-1][2] in nxt:
                    self._w("      ⤷ sonraki aşama: " + next_stage_label(nxt[steps[-1][2]]) + "\n",
                            _fmt("note"))

        other = st.get("other") or []
        if other:
            # v1.30: anlam puanı eşiğin altında kalan okunur çıktılar silinmez, burada listelenir
            self._w("\nDİĞER OKUNUR ÇIKTILAR  ", head)
            self._w(f"({len(other)} aday · {_CLICK_HINT})\n", hint)
            self._w("  (anlam puanı düşük ama okunur: kısa metin, anahtar, ara çıktı, başka dil vb.; "
                    "sıra: okunurluğu yüksek ve az adımlı olan önce, yüzde bir olasılık değildir)\n", hint)
            for score, steps in other:
                self._render_candidate(score, steps)

        if st.get("sweep"):
            self._render_sweep(st["sweep"])

    # ------------------------------------------------- uygulanabilir adaylar
    def set_candidates(self, header_lines: list, candidates: list, note: str = ""):
        """Uygulanabilir aday listesi (ör. İkili dizi → metin otomatik modu).

        header_lines: başlık satırları (ilki kalın, kalanlar soluk). candidates:
        ``(puan 0–1, etiket, tam metin, ayar sözlüğü)``. Her aday satırı
        ``[Uygula]  [ 76.0%] etiket:  tam metin`` — metin kırpılmaz (satır sonu → ⏎).
        "[Uygula]" tıkı apply_requested(ayar sözlüğü) yayar; satır seçilebilir adaydır.
        """
        cands = (list(header_lines), list(candidates), note)
        self._begin()
        try:
            self._flow_input = ""
            self._write_candidates(*cands)
            self._finish()
        except BaseException:
            self._abort()
            raise
        self._cands = cands

    def _write_candidates(self, header_lines, candidates, note=""):
        for i, ln in enumerate(header_lines):
            self._w(ln + "\n", _fmt(bold=True) if i == 0 else _fmt("muted"))
        if note:
            self._w("Not: " + note + "\n", _fmt("note"))
        if not candidates:
            self._w("  (aday yok)\n", _fmt("muted"))
        link = _fmt("link", bold=True)
        muted = _fmt("muted")
        for score, label, text, apply in candidates:
            line = self._cur.position() if self._plain is None else None
            if self._plain is None:
                self._w(APPLY_MARK, link, tip=_APPLY_TIP, apply=apply)
                self._w("  ")
            self._w(f"[{score*100:5.1f}%]", _fmt("ok" if score >= 0.7 else "muted", bold=True))
            self._w(" ")
            self._w(f"{label}:", muted)
            self._w("  ")
            self._w(text.replace("\n", "⏎"))
            if self._plain is None:
                self._rows.append((line, self._cur.position(),
                                   {"score": score, "label": label, "result": text, "apply": apply}))
            self._w("\n")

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
        try:
            self._flow_input = self._brute[0].get("input", "")
            heads = self._write_brute()
            self._finish()
        except BaseException:
            self._abort()       # gösterilen brute sonucu da bırakılır (tema değişimi yeniden denemez)
            raise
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
        self._w(f"  Anahtar havuzu: {len(res.get('keys', []))}  ·  derinlik: {res.get('depth', '-')}\n", hint)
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

        shown, prev, more, rest = section("ranked", "ADAYLAR", ranked)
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
            # "aday" yüzdeleriyle karşılaştırılmasın diye filtreli görünümde de yazılır.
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
            size = sum(len(step[2]) for step in item[1])
            if out and chars + size > _MAX_SHOWN_CHARS:
                break
            out.append(item)
            chars += size
        return out


def show_hexdump(parent, data: bytes, title: str = "Hex dökümü"):
    """Baytların klasik dökümü (konum | hex | metin) salt-okunur bir pencerede."""
    from PySide6.QtWidgets import QDialog, QVBoxLayout, QPlainTextEdit, QDialogButtonBox, QLabel
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    lay = QVBoxLayout(dlg)
    lay.addWidget(QLabel(f"{len(data)} bayt · metin sütununda ASCII dışı baytlar Latin-1 harfi, "
                         "denetim baytları '.'"))
    view = QPlainTextEdit(R.hexdump(data))
    view.setReadOnly(True)
    view.setLineWrapMode(QPlainTextEdit.NoWrap)
    mono = QFont("Consolas")
    mono.setStyleHint(QFont.Monospace)
    view.setFont(mono)
    lay.addWidget(view)
    bb = QDialogButtonBox(QDialogButtonBox.Close)
    copy = bb.addButton("Dökümü kopyala", QDialogButtonBox.ActionRole)
    copy.clicked.connect(lambda: QApplication.clipboard().setText(view.toPlainText()))
    bb.rejected.connect(dlg.reject)
    lay.addWidget(bb)
    # metin sütunu kesilmesin: en uzun satır + kenar boşlukları + kaydırma çubuğu
    from PySide6.QtGui import QFontMetrics
    fm = QFontMetrics(view.font())
    first = R.hexdump(data[:16]) or " " * 78
    w = fm.horizontalAdvance(first + "  ") + view.verticalScrollBar().sizeHint().width() + 60
    dlg.resize(max(820, w), 540)
    dlg.setAttribute(Qt.WA_DeleteOnClose)
    dlg.show()
    return dlg
