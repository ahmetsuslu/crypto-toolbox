"""Çıktı alanı: düz metin + Otomatik analiz için tooltip'li zengin görünüm.

Normal araçlarda düz metin gösterir. Otomatik analiz (Magic) sonucu için her
adayı 'sonuç1 → sonuç2 → … → sonuçN' biçiminde çizer; her sonucun üstüne
gelince o adımın algoritması, parametresi ve tam sonucu bir tooltip ile çıkar.
"""
from __future__ import annotations

from PySide6.QtWidgets import QTextEdit, QToolTip
from PySide6.QtGui import QTextCharFormat, QFont, QColor
from PySide6.QtCore import QEvent


def _tok(text, n=28):
    text = text.replace("\n", "⏎")
    return text if len(text) <= n else text[:n] + "…"


class RichOutput(QTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)
        self.setFont(mono)

    # Metin üzerinde tooltip: imlecin altındaki karakter biçiminin ipucu
    def event(self, e):
        if e.type() == QEvent.ToolTip:
            pos = self.viewport().mapFromGlobal(e.globalPos())
            cur = self.cursorForPosition(pos)
            tip = cur.charFormat().toolTip()
            if tip:
                QToolTip.showText(e.globalPos(), tip, self)
            else:
                QToolTip.hideText()
            return True
        return super().event(e)

    # ------------------------------------------------------------- Magic görünümü
    def set_magic(self, st: dict):
        self.clear()
        cur = self.textCursor()
        plain = QTextCharFormat()

        def w(text, fmt=None):
            cur.insertText(text, fmt or plain)

        if st.get("empty"):
            w("(girdi boş)")
            return

        head = QTextCharFormat()
        head.setFontWeight(QFont.Bold)

        w("GİRDİ PROFİLİ\n", head)
        for ln in st["profile"]:
            w("  " + ln + "\n")
        if st["note"]:
            nf = QTextCharFormat()
            nf.setForeground(QColor("#3a9"))
            w("  Not: " + st["note"] + "\n", nf)

        w("\nOLASI ÇÖZÜMLER  ", head)
        hint = QTextCharFormat()
        hint.setForeground(QColor("#888"))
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
                        arrow = QTextCharFormat()
                        arrow.setForeground(QColor("#888"))
                        w("  →  ", arrow)
                    last = (i == len(steps) - 1)
                    tok = QTextCharFormat()
                    tok.setForeground(QColor("#2d8" if last else "#4ea1ff"))
                    tok.setFontUnderline(True)
                    tok.setToolTip(f"Adım {i+1}: {algo}\nParametre: {params or '—'}\n\nSonuç:\n{res}")
                    # Son adımın (nihai) tam sonucu, ara adımlar kısaltılır
                    w(res.replace("\n", "⏎") if last else _tok(res), tok)
                w("\n")

        if st["brute"]:
            w("\nBRUTE-FORCE DENEMELERİ  ", head)
            w("(üstüne gelin → detay)\n", hint)
            for algo, params, txt in st["brute"]:
                w("  • ")
                lab = QTextCharFormat()
                lab.setForeground(QColor("#c08cff"))
                lab.setFontUnderline(True)
                lab.setToolTip(f"{algo}\nParametre: {params or '—'}\n\nSonuç:\n{txt}")
                w(f"{algo}", lab)
                w(f": {txt.replace(chr(10), '⏎')}\n")
        cur.movePosition(cur.MoveOperation.Start)
        self.setTextCursor(cur)
