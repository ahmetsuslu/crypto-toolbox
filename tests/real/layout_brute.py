"""UX planı Aşama 8 — Tam Brute-Force penceresinin piksel ölçütleri gerçek "windows" platformunda
(windows11 biçemi). Pencereler ekranda gösterilmez (tests/_env.show_hidden + WA_DontShowOnScreen).

Elle çalıştırma::

    $env:QT_QPA_PLATFORM = "windows"; python -m unittest discover -s tests/real -t . -p "layout_*.py" -v
"""
from tests import _env

import time
import unittest
from unittest import mock


KEY91 = "LEMON" * 18 + "K"          # 91 karakterlik anahtar
LONG_CHAIN = [(f"Algoritma{i}", "", f"ara{i}") for i in range(11)] + [("ROT13", "", "z")]


def _result(n=200):
    ranked = [(0.999, [("Vigenère", f"anahtar={KEY91}", "")]),            # Anahtar uzun, Sonuç boş
              (0.998, LONG_CHAIN),                                          # Zincir uzun, Anahtar boş
              (0.997, [("Hex", "", "attack at dawn " * 80)])]               # Sonuç uzun
    ranked += [(0.99 - i / n, [("Base64", "—", f"ara {i}"), ("ROT13", "—", f"attack at dawn {i}")])
               for i in range(n)]
    other = [(0.3, [("Hex", "", f"readable token {i}")]) for i in range(n)]
    return {"profile": ["Uzunluk: 28 karakter"], "ranked": ranked, "other": other, "sweep": [],
            "input": "x", "depth": 4, "keys": [""], "nodes": 10, "stop_reason": "done"}


@unittest.skipUnless(_env.REAL, "yalnız gerçek 'windows' platformunda (tests/test_real_platform.py çalıştırır)")
class BruteWindowLayoutTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        from gui.settings import settings
        s = settings()
        s.remove("dlg/brute")
        s.remove("brute/families")
        res = _result()
        patcher = mock.patch("core.ops.analysis.unified_brute", lambda *a, **k: dict(res))
        patcher.start()
        self.addCleanup(patcher.stop)
        from gui.brute import BruteForceDialog
        self.dlg = BruteForceDialog(None, "attack at dawn", ["", "LEMON", KEY91], 4,
                                    target_label="Vigenère", autostart=True)
        # ana pencerenin bağlayacağı sinyaller (bağlanmamış eylem düğmeleri gizlenir)
        self.dlg.send_to_input.connect(lambda _s: None)
        self.dlg.pin_requested.connect(lambda *_a: None)
        self.dlg.open_as_recipe.connect(lambda *_a: None)
        self.addCleanup(self._close)
        self.dlg.resize(1060, 820)
        _env.show_hidden(self.dlg, 100)
        end = time.monotonic() + 10
        while time.monotonic() < end and (self.dlg._result is None or self.dlg._flush.isActive()):
            _env.pump(20)
        self.assertIsNotNone(self.dlg._result)
        _env.pump(100)

    def _close(self):
        self.dlg.shutdown()
        self.dlg.close()
        self.dlg.deleteLater()
        _env.pump(20)

    def test_at_least_18_candidate_rows_are_visible(self):
        v = self.dlg.table.view
        first = v.rowAt(0)
        last = v.rowAt(v.viewport().height() - 1)
        self.assertEqual(first, 0)
        self.assertGreaterEqual(last - first + 1, 18, f"görünen satır {last - first + 1}")

    def test_long_cell_text_stays_inside_its_cell(self):
        from gui.candidates import COL_KEY, COL_LEN, COL_RESULT
        v = self.dlg.table.view
        vp = v.viewport()
        img = vp.grab().toImage()
        for row, col in ((0, COL_RESULT), (1, COL_KEY)):
            r = v.visualRect(self.dlg.table.proxy.index(row, col)).adjusted(2, 2, -2, -2) & vp.rect()
            self.assertGreater(r.width(), 40)
            colours = {img.pixel(x, y) for x in range(r.left(), r.right()) for y in range(r.top(), r.bottom())}
            self.assertEqual(len(colours), 1, f"satır {row} sütun {col}: komşu hücrenin metni taşıyor")
        hdr = v.horizontalHeader()
        self.assertLessEqual(hdr.sectionViewportPosition(COL_LEN) + hdr.sectionSize(COL_LEN), vp.width(),
                             "Uzunluk sütunu ilk görünümde ekranda")

    def test_nothing_overflows_at_1060x820(self):
        d = self.dlg
        self.assertEqual((d.width(), d.height()), (1060, 820))
        self.assertLessEqual(d.minimumSizeHint().width(), 1060)
        self.assertLessEqual(d.minimumSizeHint().height(), 820)
        t = d.table
        for w in (t.filter_edit, t.min_score, t.kind_pick, t.counter, t.to_input_btn, t.flow_btn):
            r = w.geometry()
            self.assertLessEqual(r.right(), w.parentWidget().width(), type(w).__name__)
            self.assertGreaterEqual(w.width(), w.minimumSizeHint().width(), type(w).__name__)
        for b in (d.start_btn, d.stop_btn, d.copy_btn, d.close_btn, d.fam_toggle, d.keys_toggle):
            g = b.geometry()
            self.assertTrue(d.rect().contains(g), b.text())
            self.assertGreaterEqual(b.width(), b.minimumSizeHint().width(), b.text())


if __name__ == "__main__":
    unittest.main()
