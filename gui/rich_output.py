"""Çıktı alanı: düz metin + Otomatik analiz için tooltip'li zengin görünüm.

Normal araçlarda düz metin gösterir. Otomatik analiz (Magic) sonucu için her
adayı adım adım (ara sonuçlarıyla, KISALTMADAN) çizer; her sonucun üstüne
gelince o adımın algoritması, parametresi ve tam sonucu bir tooltip ile çıkar.

Tooltip'ler aralık tabanlıdır ve her yeniden-render'da sıfırlanır; böylece çıktı
değiştiğinde tooltip de güncellenir.
"""
from __future__ import annotations

from PySide6.QtWidgets import QTextEdit, QToolTip
from PySide6.QtGui import QTextCharFormat, QFont, QColor
from PySide6.QtCore import QEvent


class RichOutput(QTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setMouseTracking(True)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)
        self.setFont(mono)
        self._tips = []  # (başlangıç, bitiş, ipucu)

    # Düz metin gösterilince eski tooltip aralıklarını temizle
    def setPlainText(self, text):
        self._tips = []
        super().setPlainText(text)

    # İmlecin altındaki aralığın ipucunu göster
    def event(self, e):
        if e.type() == QEvent.ToolTip:
            pos = self.viewport().mapFromGlobal(e.globalPos())
            idx = self.cursorForPosition(pos).position()
            tip = None
            for a, b, t in self._tips:
                if a <= idx < b:
                    tip = t
                    break
            if tip:
                QToolTip.showText(e.globalPos(), tip, self)
            else:
                QToolTip.hideText()
            return True
        return super().event(e)

    # ------------------------------------------------------------- Magic görünümü
    def set_magic(self, st: dict):
        self._tips = []
        self.clear()
        cur = self.textCursor()
        plain = QTextCharFormat()

        def w(text, fmt=None, tip=None):
            start = cur.position()
            cur.insertText(text, fmt or plain)
            if tip:
                self._tips.append((start, cur.position(), tip))

        if st.get("empty"):
            w("(girdi boş)")
            return

        head = QTextCharFormat()
        head.setFontWeight(QFont.Bold)
        hint = QTextCharFormat()
        hint.setForeground(QColor("#888"))
        arrow = QTextCharFormat()
        arrow.setForeground(QColor("#888"))

        w("GİRDİ PROFİLİ\n", head)
        for ln in st["profile"]:
            w("  " + ln + "\n")
        if st["note"]:
            nf = QTextCharFormat()
            nf.setForeground(QColor("#3a9"))
            w("  Not: " + st["note"] + "\n", nf)

        w("\nOLASI ÇÖZÜMLER  ", head)
        w("(bir sonucun üstüne gelin → algoritma + parametre)\n", hint)

        if not st["ranked"]:
            w("  (anlamlı bir kod çözme bulunamadı — aşağıdaki brute-force'a bakın)\n")
        else:
            for score, steps in st["ranked"][:st["top"]]:
                scf = QTextCharFormat()
                scf.setFontWeight(QFont.Bold)
                scf.setForeground(QColor("#2d8" if score >= 0.7 else "#aa7"))
                w(f"  [{score*100:5.1f}%] ", scf)
                for i, (algo, params, res) in enumerate(steps):
                    if i > 0:
                        w("  →  ", arrow)
                    last = (i == len(steps) - 1)
                    tok = QTextCharFormat()
                    tok.setForeground(QColor("#2d8" if last else "#4ea1ff"))
                    tok.setFontUnderline(True)
                    tip = f"Adım {i+1}: {algo}\nParametre: {params or '—'}\n\nSonuç:\n{res}"
                    w(res.replace("\n", "⏎"), tok, tip)   # TAM sonuç, kısaltma yok
                w("\n")

        if st["brute"]:
            w("\nBRUTE-FORCE DENEMELERİ  ", head)
            w("(algoritma adının üstüne gelin → parametre)\n", hint)
            for algo, params, txt in st["brute"]:
                w("  • ")
                lab = QTextCharFormat()
                lab.setForeground(QColor("#c08cff"))
                lab.setFontUnderline(True)
                w(f"{algo}", lab, f"{algo}\nParametre: {params or '—'}")
                w(f": {txt.replace(chr(10), '⏎')}\n")   # TAM sonuç

        cur.movePosition(cur.MoveOperation.Start)
        self.setTextCursor(cur)

    # -------------------------------------------------- Tam brute-force görünümü
    def set_brute_results(self, res: dict):
        self._tips = []
        self.clear()
        cur = self.textCursor()
        plain = QTextCharFormat()

        def w(text, fmt=None, tip=None):
            start = cur.position()
            cur.insertText(text, fmt or plain)
            if tip:
                self._tips.append((start, cur.position(), tip))

        head = QTextCharFormat()
        head.setFontWeight(QFont.Bold)
        hint = QTextCharFormat()
        hint.setForeground(QColor("#888"))
        arrow = QTextCharFormat()
        arrow.setForeground(QColor("#888"))
        keyf = QTextCharFormat()
        keyf.setForeground(QColor("#e0a040"))

        w("TAM BRUTE-FORCE SONUÇLARI\n", head)
        w(f"  Denenen anahtar sayısı: {len(res['keys'])}  ·  zincir derinliği: {res.get('depth', 5)}\n", hint)
        for ln in res.get("profile", []):
            w("  " + ln + "\n")

        w("\nOLASI ÇÖZÜMLER (tüm anahtarlar · skora göre)\n", head)
        if not res["ranked"]:
            w("  (anlamlı sonuç yok)\n")
        for score, steps, key in res["ranked"]:
            scf = QTextCharFormat()
            scf.setFontWeight(QFont.Bold)
            scf.setForeground(QColor("#2d8" if score >= 0.7 else "#aa7"))
            w(f"  [{score*100:5.1f}%] ", scf)
            if key:
                w(f"[anahtar: {key}] ", keyf)
            for i, (algo, params, resu) in enumerate(steps):
                if i > 0:
                    w("  →  ", arrow)
                last = (i == len(steps) - 1)
                tok = QTextCharFormat()
                tok.setForeground(QColor("#2d8" if last else "#4ea1ff"))
                tok.setFontUnderline(True)
                tip = f"Adım {i+1}: {algo}\nParametre: {params or '—'}"
                if key:
                    tip += f"\nAnahtar: {key}"
                tip += f"\n\nSonuç:\n{resu}"
                w(resu.replace("\n", "⏎"), tok, tip)
            w("\n")

        if res["brute"]:
            w("\nANAHTARLI/PARAMETRİK DENEMELER (tüm anahtarlar · ham)\n", head)
            for algo, params, txt, key in res["brute"]:
                w("  • ")
                lab = QTextCharFormat()
                lab.setForeground(QColor("#c08cff"))
                lab.setFontUnderline(True)
                tip = f"{algo}\nParametre: {params or '—'}"
                if key:
                    tip += f"\nAnahtar: {key}"
                w(f"{algo}", lab, tip)
                w(f": {txt.replace(chr(10), '⏎')}")
                if key:
                    w(f"   [anahtar: {key}]", keyf)
                w("\n")

        cur.movePosition(cur.MoveOperation.Start)
        self.setTextCursor(cur)
