"""UX planı Aşama 5 — parametre panelinin içerik yüksekliği gerçek "windows" platformunda.

``ParamPanel.content_height()`` kaydırma alanını içerik kadar boyutlamak için kullanılır; gerçek
biçemde (windows11) yerleşimin istediği yükseklikle en çok 4 px farklı olmalı. Elle çalıştırma::

    $env:QT_QPA_PLATFORM = "windows"; python -m unittest discover -s tests/real -t . -p "layout_*.py" -v
"""
from tests import _env

import unittest

from PySide6.QtWidgets import QFormLayout

from core.operation import Operation, Param

MANUAL = ("zero", "one", "order", "reverse_all", "matrix", "encoding", "pad")


def _manual(v):
    return v["mode"] == "Manuel"


class NineParams(Operation):
    """9 parametreli örnek: her alan türünden; 7'si yalnız 'Manuel' modda etkili."""
    name = "Dokuz parametreli örnek"

    def params(self):
        ps = [Param("mode", "Mod", "choice", default="Manuel", choices=["Otomatik", "Manuel"]),
              Param("zero", "Sıfır", "text", default="0"),
              Param("one", "Bir", "text", default="1"),
              Param("order", "Bit sırası", "choice", default="MSB", choices=["MSB", "LSB"]),
              Param("reverse_all", "Tümünü ters çevir", "bool", default=False),
              Param("matrix", "Matris", "multiline", default=""),
              Param("encoding", "Kodlama", "choice", default="UTF-8", choices=["UTF-8", "Latin-1"]),
              Param("pad", "Dolgu", "float", default=0.0),
              Param("note", "Not", "int", default=0)]
        for p in ps:
            if p.name in MANUAL:
                p.active_if = _manual
        return ps


@unittest.skipUnless(_env.REAL, "yalnız gerçek 'windows' platformunda (tests/test_real_platform.py çalıştırır)")
class ContentHeightRealTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        from PySide6.QtWidgets import QWidget
        from gui.param_panel import ParamPanel
        self.host = QWidget()
        self.addCleanup(self.host.deleteLater)
        self.pp = ParamPanel(self.host)

    def actual_bottom(self):
        """Görünen son satırın alt kenarı + formun alt kenar boşluğu (gerçek yerleşim)."""
        form = self.pp._form
        role_t = QFormLayout.ItemRole
        roles = (role_t.LabelRole, role_t.FieldRole, role_t.SpanningRole)
        bottoms = []
        for i in range(form.rowCount()):
            for role in roles:
                it = form.itemAt(i, role)
                w = it.widget() if it is not None else None
                if w is not None and not w.isHidden():
                    bottoms.append(w.geometry().bottom() + 1)
        return max(bottoms) + form.contentsMargins().bottom()

    def measure(self, mode):
        self.pp.build(NineParams())
        self.pp.set_values({"mode": mode})
        h = self.pp.content_height()
        self.pp.setGeometry(0, 0, 560, h)
        self.host.resize(560, h)
        _env.show_hidden(self.host, 60)
        return h, self.actual_bottom()

    def test_all_nine_rows_visible(self):
        h, real = self.measure("Manuel")
        self.assertEqual(self.pp.hidden_names(), [])
        self.assertLessEqual(abs(real - h), 4, (h, real))
        for _prm, w in self.pp._widgets.values():
            self.assertTrue(w.isVisible())
            self.assertGreaterEqual(w.height(), min(w.sizeHint().height(), w.maximumHeight()) - 1,
                                    "alan sıkıştırılmamalı")

    def test_hidden_rows_and_note(self):
        full, _ = self.measure("Manuel")
        h, real = self.measure("Otomatik")
        self.assertEqual(len(self.pp.hidden_names()), 7)
        self.assertTrue(self.pp.hidden_note.isVisible())
        self.assertLessEqual(abs(real - h), 4, (h, real))
        self.assertLess(h, full - 150, (h, full))


if __name__ == "__main__":
    unittest.main()
