"""Çıktı alanı: düz metin + Otomatik analiz için tooltip'li, tıklanabilir görünüm.

- Normal araçlarda düz metin.
- Otomatik analiz (Magic): her aday adım adım (KISALTMADAN) çizilir.
  Bir sonucun üstüne gelince TOOLTIP sadece algoritma adını gösterir.
  Bir sonuca TIKLANINCA o adayın tüm akışı ayrı pencerede açılır (flow_requested).
Tooltip/tıklama aralıkları her render'da sıfırlanır → çıktı değişince güncellenir.
"""
from __future__ import annotations

from PySide6.QtWidgets import QTextEdit, QToolTip
from PySide6.QtGui import QTextCharFormat, QFont, QColor
from PySide6.QtCore import QEvent, Signal, Qt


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

    def setPlainText(self, text):
        self._tips = []
        self._clicks = []
        # Magic/brute görünümünden kalan altı-çizili/renkli "cari format"ı temizle,
        # yoksa düz çıktı da altı çizili ve bağlantı gibi görünür.
        self.setCurrentCharFormat(QTextCharFormat())
        self.viewport().setCursor(Qt.IBeamCursor)
        super().setPlainText(text)

    def event(self, e):
        if e.type() == QEvent.ToolTip:
            idx = self.cursorForPosition(self.viewport().mapFromGlobal(e.globalPos())).position()
            tip = next((t for a, b, t in self._tips if a <= idx < b), None)
            if tip:
                QToolTip.showText(e.globalPos(), tip, self)
            else:
                QToolTip.hideText()
            return True
        return super().event(e)

    def mousePressEvent(self, e):
        idx = self.cursorForPosition(e.pos()).position()
        steps = next((s for a, b, s in self._clicks if a <= idx < b), None)
        if steps:
            self.flow_requested.emit(steps, self._flow_input)
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        # İmleç yalnız gerçekten tıklanabilir (akış) aralıkta el; diğer yerde normal
        idx = self.cursorForPosition(e.pos()).position()
        over = any(a <= idx < b for a, b, _s in self._clicks)
        self.viewport().setCursor(Qt.PointingHandCursor if over else Qt.IBeamCursor)
        super().mouseMoveEvent(e)

    # ------------------------------------------------------------- yardımcılar
    def _begin(self):
        self._tips = []
        self._clicks = []
        self.clear()
        self._cur = self.textCursor()

    def _w(self, text, fmt=None, tip=None, steps=None):
        start = self._cur.position()
        self._cur.insertText(text, fmt or QTextCharFormat())
        end = self._cur.position()
        if tip:
            self._tips.append((start, end, tip))
        if steps is not None:
            self._clicks.append((start, end, steps))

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
        self._w("\n", steps=steps)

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
        if st["note"]:
            nf = QTextCharFormat(); nf.setForeground(QColor("#3a9"))
            self._w("  Not: " + st["note"] + "\n", nf)

        self._w("\nOLASI ÇÖZÜMLER  ", head)
        self._w(f"({len(st['ranked'])} aday · üstüne gel → algoritma · tıkla → tüm akış)\n", hint)

        if not st["ranked"]:
            self._w("  (anlamlı bir kod çözme bulunamadı)\n")
        else:
            items = st["ranked"] if st["top"] is None else st["ranked"][:st["top"]]
            for score, steps in items:
                self._render_candidate(score, steps)

        if st["brute"]:
            self._w("\nBRUTE-FORCE DENEMELERİ\n", head)
            for algo, params, txt in st["brute"]:
                self._w("  • ")
                lab = QTextCharFormat(); lab.setForeground(QColor("#c08cff")); lab.setFontUnderline(True)
                self._w(f"{algo}", lab, tip=f"Algoritma: {algo}\nParametre: {params or '—'}")
                self._w(f": {txt.replace(chr(10), '⏎')}\n")

        if st.get("sweep"):
            self._render_sweep(st["sweep"])
        self._finish()

    # -------------------------------------------------- Tam brute-force görünümü
    def set_brute_results(self, res: dict, filt: str = ""):
        self._begin()
        self._flow_input = res.get("input", "")
        head = QTextCharFormat(); head.setFontWeight(QFont.Bold)
        hint = QTextCharFormat(); hint.setForeground(QColor("#888"))

        self._w("TAM BRUTE-FORCE SONUÇLARI\n", head)
        self._w(f"  Anahtar havuzu: {len(res.get('keys', []))}  ·  safha: {res.get('depth', '-')}\n", hint)
        for ln in res.get("profile", []):
            self._w("  " + ln + "\n")

        ranked = res["ranked"]
        filt = (filt or "").strip().lower()
        if filt:
            ranked = [(sc, st) for sc, st in ranked if filt in st[-1][2].lower()]
            self._w(f"\nOLASI ÇÖZÜMLER — filtre: '{filt}'  ({len(ranked)} eşleşme · tıkla → akış)\n", head)
            shown = ranked
        else:
            self._w(f"\nOLASI ÇÖZÜMLER ({len(ranked)} aday"
                    + (" · ilk 1000 gösteriliyor, filtreleyin" if len(ranked) > 1000 else "")
                    + " · tıkla → akış)\n", head)
            shown = ranked[:1000]
        if not shown:
            self._w("  (eşleşen sonuç yok)\n" if filt else "  (anlamlı sonuç yok)\n")
        for score, steps in shown:
            self._render_candidate(score, steps)

        if not filt and res.get("sweep"):
            self._render_sweep(res["sweep"])
        self._finish()
