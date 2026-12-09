"""UX planı Aşama 5 / Aşama 3 / Aşama 10 — parametre paneli: etkisiz alanları gizleme, içerik
yüksekliği, genel anahtara bağlı alan, hatalı alan işareti ve yön gösterimi."""
from tests import _env

import unittest
from unittest import mock

from core.operation import Operation, Param
from core.ops.classical import VigenereOp
from core.ops.modern import OpenSSLAESOp
from core.ops.transform import SpiralOp

MANUAL = ("zero", "one", "order", "reverse_all", "matrix", "encoding", "pad")


def _manual(v):
    return v["mode"] == "Manuel"


class CondOp(Operation):
    """Koşullu örnek araç: 9 parametre, 7'si yalnız 'Manuel' modda etkili."""
    name = "Koşullu örnek"

    def params(self):
        ps = [Param("mode", "Mod", "choice", default="Otomatik", choices=["Otomatik", "Manuel"]),
              Param("zero", "Sıfır", "text", default="0"),
              Param("one", "Bir", "text", default="1"),
              Param("order", "Bit sırası", "choice", default="MSB", choices=["MSB", "LSB"]),
              Param("reverse_all", "Tümünü ters çevir", "bool", default=False),
              Param("matrix", "Matris", "text", default=""),
              Param("encoding", "Kodlama", "choice", default="UTF-8", choices=["UTF-8", "Latin-1"]),
              Param("pad", "Dolgu", "int", default=0, minimum=0, maximum=8),
              Param("note", "Not", "text", default="")]
        # Param.active_if alanı çekirdekte olmasa da panel getattr ile okur: öznitelik olarak ver
        for p in ps:
            if p.name in MANUAL:
                p.active_if = _manual
        return ps


class MultiOp(Operation):
    name = "Çok satırlı koşullu örnek"

    def params(self):
        ps = [Param("mode", "Mod", "choice", default="Kapalı", choices=["Kapalı", "Açık"]),
              Param("body", "Gövde", "multiline", default="")]
        ps[1].active_if = lambda v: v["mode"] == "Açık"
        return ps


class _Base(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        from gui.param_panel import ParamPanel
        self.ParamPanel = ParamPanel
        self.pp = ParamPanel()
        self.addCleanup(self.pp.deleteLater)

    def field(self, name):
        return self.pp._widgets[name][1]

    def record(self, signal):
        got = []
        signal.connect(lambda *a: got.append(a))
        return got


# --------------------------------------------------------------------- gizleme
class HideInactiveTest(_Base):
    def test_rows_follow_mode_and_values_stay_complete(self):
        self.pp.build(CondOp())
        self.assertEqual(self.pp.hidden_names(), list(MANUAL))
        for name in MANUAL:
            self.assertFalse(self.pp._form.isRowVisible(self.field(name)), name)
        for name in ("mode", "note"):
            self.assertTrue(self.pp._form.isRowVisible(self.field(name)), name)
        self.assertEqual(len(self.pp.values()), 9, "gizli alanlar da values()'ta")
        self.field("mode").setCurrentText("Manuel")
        self.assertEqual(self.pp.hidden_names(), [])
        for name in MANUAL:
            self.assertTrue(self.pp._form.isRowVisible(self.field(name)), name)
        self.assertEqual(len(self.pp.values()), 9)
        self.field("mode").setCurrentText("Otomatik")
        self.assertEqual(len(self.pp.hidden_names()), 7)

    def test_hidden_values_are_returned_unchanged(self):
        self.pp.build(CondOp())
        self.pp.set_values({"mode": "Manuel", "zero": "a", "one": "b"})
        self.field("mode").setCurrentText("Otomatik")
        v = self.pp.values()
        self.assertEqual((v["zero"], v["one"], v["mode"]), ("a", "b", "Otomatik"))

    def test_hidden_note_text_and_visibility(self):
        self.pp.build(CondOp())
        note = self.pp.hidden_note
        self.assertTrue(note.text().startswith("7 ayar bu seçimde etkisiz olduğu için gizli — "),
                        note.text())
        self.assertTrue(note.text().endswith(": Manuel ile açılır"), note.text())
        self.assertFalse(note.isHidden())
        self.field("mode").setCurrentText("Manuel")
        self.assertTrue(note.isHidden(), "gizli alan yokken not görünmez")
        self.pp.build(VigenereOp())
        self.assertTrue(self.pp.hidden_note.isHidden())
        self.assertEqual(self.pp.hidden_names(), [])

    def test_note_is_muted_and_follows_theme(self):
        from gui import theme
        self.pp.build(CondOp())
        self.assertIn(theme.css("muted", False), self.pp.hidden_note.styleSheet())
        with mock.patch("gui.theme.is_dark", return_value=True):
            theme.notifier().changed.emit()
            self.assertIn(theme.css("muted", True), self.pp.hidden_note.styleSheet())
        theme.notifier().changed.emit()
        self.assertIn(theme.css("muted", False), self.pp.hidden_note.styleSheet())

    def test_content_height_shrinks_and_grows_with_signal(self):
        self.pp.build(CondOp())
        heights = self.record(self.pp.height_changed)
        auto_h = self.pp.content_height()
        self.field("mode").setCurrentText("Manuel")
        manual_h = self.pp.content_height()
        self.assertGreater(manual_h, auto_h + 6 * 18, (auto_h, manual_h))
        self.assertEqual(len(heights), 1)
        self.field("mode").setCurrentText("Otomatik")
        self.assertEqual(self.pp.content_height(), auto_h)
        self.assertEqual(len(heights), 2)
        self.field("note").setText("attack at dawn")      # görünürlük değişmedi
        self.assertEqual(len(heights), 2, "görünürlük aynıyken height_changed yayılmamalı")

    def test_content_height_counts_visible_rows(self):
        self.pp.build(VigenereOp())
        h_vig = self.pp.content_height()
        self.pp.build(SpiralOp())
        h_sp = self.pp.content_height()
        self.assertEqual(len(VigenereOp().params()), 2)
        self.assertEqual(len(SpiralOp().params()), 4)
        self.assertGreater(h_sp, h_vig)
        self.pp.reset()
        self.assertGreater(self.pp.content_height(), 0)
        self.assertLess(self.pp.content_height(), h_vig)

    def test_build_and_reset_emit_height_changed(self):
        heights = self.record(self.pp.height_changed)
        self.pp.build(VigenereOp())
        self.assertEqual(len(heights), 1)
        self.pp.reset()
        self.assertEqual(len(heights), 2)

    def test_changed_is_not_emitted_extra(self):
        self.pp.build(CondOp())
        fired = self.record(self.pp.changed)
        heights = self.record(self.pp.height_changed)
        self.field("mode").setCurrentText("Manuel")
        self.assertEqual(len(fired), 1, "gizleme/gösterme ek 'changed' yaymamalı")
        self.assertEqual(len(heights), 1)
        self.pp.set_values({"mode": "Otomatik"})
        self.assertEqual(len(fired), 1, "set_values sinyalsizdir")
        self.assertEqual(len(self.pp.hidden_names()), 7, "set_values sonrası görünürlük güncel")
        self.assertEqual(len(heights), 2)

    def test_changed_receivers_see_updated_visibility(self):
        """Panelin kendi gizleme işi, 'changed'e sonradan bağlanan (ana pencere) dinleyiciden önce biter."""
        self.pp.build(CondOp())
        seen = []
        self.pp.changed.connect(lambda: seen.append(list(self.pp.hidden_names())))
        self.field("mode").setCurrentText("Manuel")
        self.assertEqual(seen, [[]])

    def test_focus_is_kept_when_rows_toggle(self):
        from PySide6.QtWidgets import QWidget, QVBoxLayout
        host = QWidget()
        self.addCleanup(host.deleteLater)
        QVBoxLayout(host).addWidget(self.pp)
        self.pp.build(CondOp())
        _env.show_hidden(host, 50)
        combo = self.field("mode")
        combo.setFocus()
        _env.pump(20)
        self.assertIs(host.focusWidget(), combo)
        combo.setCurrentText("Manuel")
        _env.pump(20)
        self.assertIs(host.focusWidget(), combo, "satırları göstermek odağı taşımamalı")
        combo.setCurrentText("Otomatik")
        _env.pump(20)
        self.assertIs(host.focusWidget(), combo, "gizleme yeniden kurmadığı için odak yerinde")

    def _focus_host(self):
        from PySide6.QtWidgets import QWidget, QVBoxLayout
        host = QWidget()
        self.addCleanup(host.deleteLater)
        QVBoxLayout(host).addWidget(self.pp)
        self.pp.build(CondOp())
        self.pp.set_values({"mode": "Manuel"})
        _env.show_hidden(host, 50)
        return host

    def test_focus_leaves_a_row_that_gets_hidden(self):
        """Odaktaki alanın satırı gizlenirse odak gizli alanda kalmaz: üstteki en yakın görünür
        alana (burada Mod) geçer; panelin dışına çıkmaz."""
        host = self._focus_host()
        for name in ("zero", "matrix"):
            self.pp.set_values({"mode": "Manuel"})
            self.field(name).setFocus()
            _env.pump(20)
            self.assertIs(host.focusWidget(), self.field(name))
            self.pp.set_values({"mode": "Otomatik"})         # setFocus çağrılmadan
            _env.pump(20)
            fw = host.focusWidget()
            self.assertIs(fw, self.field("mode"), name)
            self.assertTrue(fw.isVisibleTo(host))

    def test_focus_inside_spinbox_editor_moves_too(self):
        host = self._focus_host()
        spin = self.field("pad")
        spin.lineEdit().setFocus()                          # odak alanın iç düzenleyicisinde
        _env.pump(20)
        self.assertTrue(spin.isAncestorOf(host.focusWidget()))
        self.pp.set_values({"mode": "Otomatik"})
        _env.pump(20)
        self.assertIs(host.focusWidget(), self.field("mode"))

    def test_focus_moves_down_when_no_visible_field_above(self):
        class Top(Operation):
            name = "Üstte koşullu örnek"

            def params(self):
                ps = [Param("a", "A", "text", default=""), Param("on", "Açık", "bool", default=True),
                      Param("b", "B", "text", default="")]
                ps[0].active_if = lambda v: v["on"]
                return ps

        from PySide6.QtWidgets import QWidget, QVBoxLayout
        host = QWidget()
        self.addCleanup(host.deleteLater)
        QVBoxLayout(host).addWidget(self.pp)
        self.pp.build(Top())
        _env.show_hidden(host, 50)
        self.field("a").setFocus()
        _env.pump(20)
        self.pp.set_values({"on": False})
        _env.pump(20)
        self.assertEqual(self.pp.hidden_names(), ["a"])
        self.assertIs(host.focusWidget(), self.field("on"))

    def test_focus_on_a_visible_field_is_not_moved(self):
        host = self._focus_host()
        self.field("note").setFocus()
        _env.pump(20)
        self.pp.set_values({"mode": "Otomatik"})
        _env.pump(20)
        self.assertIs(host.focusWidget(), self.field("note"))

    def test_failing_or_missing_predicate_keeps_row_visible(self):
        class Bad(Operation):
            name = "Hatalı yüklem"

            def params(self):
                ps = [Param("a", "A", "text", default=""), Param("b", "B", "text", default="")]
                ps[0].active_if = lambda v: v["yok"] == 1          # KeyError
                return ps

        self.pp.build(Bad())
        self.assertEqual(self.pp.hidden_names(), [])
        self.assertTrue(self.pp.hidden_note.isHidden())

    def test_core_is_active_helper_is_used_when_present(self):
        """Çekirdekte is_active varsa yüklem onunla değerlendirilir; Param.active_if özniteliği o
        sırada doğrudan çağrılmaz; yardımcı istisna atarsa satır görünür kalır."""
        import core.operation as core_op
        calls = []

        def helper(prm, values):
            calls.append((prm.name, values["mode"]))
            return prm.name != "note"

        with mock.patch.object(core_op, "is_active", helper, create=True):
            self.pp.build(CondOp())
            self.assertEqual(self.pp.hidden_names(), ["note"], "active_if değil, yardımcı belirler")
            self.assertIn(("zero", "Otomatik"), calls)
            calls.clear()
            self.field("mode").setCurrentText("Manuel")
            self.assertIn(("zero", "Manuel"), calls, "yardımcıya güncel değerler gider")

        def boom(prm, values):
            raise RuntimeError("yüklem hatası")

        with mock.patch.object(core_op, "is_active", boom, create=True):
            self.pp.build(CondOp())
            self.assertEqual(self.pp.hidden_names(), [])
            self.assertTrue(self.pp.hidden_note.isHidden())

    def test_multiline_stays_fixed_height(self):
        self.pp.build(MultiOp())
        body = self.field("body")
        self.assertEqual((body.minimumHeight(), body.maximumHeight()), (90, 90))
        self.assertEqual(self.pp.hidden_names(), ["body"])
        h0 = self.pp.content_height()
        note_h = self.pp.hidden_note.sizeHint().height()
        self.field("mode").setCurrentText("Açık")
        # gövde (90 px) görünür, "gizli" notu kalkar
        self.assertGreaterEqual(self.pp.content_height() - h0, 90 - note_h)
        self.assertEqual((body.minimumHeight(), body.maximumHeight()), (90, 90))

    def test_rebuild_does_not_accumulate_rows_with_note(self):
        counts = []
        for _ in range(5):
            for op in (CondOp(), VigenereOp(), SpiralOp()):
                self.pp.build(op)
                _env.pump(5)
                counts.append(self.pp._form.rowCount())
        self.assertLessEqual(max(counts), 10, counts)
        self.pp.reset()
        _env.pump(5)
        self.assertEqual(self.pp._form.rowCount(), 1)
        self.assertTrue(self.pp.hidden_note.isHidden())

    def test_real_tools_without_predicates_hide_nothing(self):
        from core.ops import build_registry
        for op in build_registry().all():
            self.pp.build(op)
            conds = [p.name for p in op.params() if getattr(p, "active_if", None) is not None]
            if not conds:
                self.assertEqual(self.pp.hidden_names(), [], op.name)


# ------------------------------------------------------- içerik yüksekliği (offscreen)
class ContentHeightLayoutTest(_Base):
    def _actual_bottom(self):
        m = self.pp._form.contentsMargins()
        bottoms = []
        for i in range(self.pp._form.rowCount()):
            for role in (self.pp._form.ItemRole.LabelRole, self.pp._form.ItemRole.FieldRole,
                         self.pp._form.ItemRole.SpanningRole):
                it = self.pp._form.itemAt(i, role)
                w = it.widget() if it is not None else None
                if w is not None and not w.isHidden():
                    bottoms.append(w.geometry().bottom() + 1)
        return max(bottoms) + m.bottom()

    def test_content_height_matches_layout(self):
        from PySide6.QtWidgets import QWidget
        host = QWidget()
        self.addCleanup(host.deleteLater)
        self.pp.setParent(host)
        for mode in ("Manuel", "Otomatik"):
            self.pp.build(CondOp())
            self.pp.set_values({"mode": mode})
            h = self.pp.content_height()
            self.pp.setGeometry(0, 0, 520, h)
            _env.show_hidden(host, 30)
            self.assertLessEqual(abs(self._actual_bottom() - h), 4, mode)


# ------------------------------------------------------------- bağlı anahtar
class KeyLinkTest(_Base):
    def linked_vigenere(self, own="KEY", shown="LEMON"):
        self.pp.build(VigenereOp())
        self.pp.set_values({"key": own})
        self.pp.set_key_link(shown)
        return self.field("key")

    def icon_button(self, field):
        from PySide6.QtWidgets import QToolButton
        btns = [b for b in field.findChildren(QToolButton) if b.defaultAction() in field.actions()]
        self.assertEqual(len(btns), 1)
        return btns[0]

    def test_link_shows_global_key_read_only_keeps_own_value(self):
        from gui import theme
        f = self.linked_vigenere()
        self.assertTrue(self.pp.key_linked())
        self.assertTrue(f.isReadOnly())
        self.assertEqual(f.text(), "LEMON")
        self.assertEqual(self.pp.values()["key"], "KEY")
        self.assertEqual(self.pp.own_key(), "KEY")
        self.assertIn(theme.css("readonly_bg", theme.is_dark()), f.styleSheet())
        acts = f.actions()
        self.assertEqual(len(acts), 1)
        self.assertEqual(acts[0].toolTip(), "Genel anahtara bağlı — bağı çözmek için tıklayın")
        self.assertFalse(acts[0].icon().isNull())

    def test_icon_is_leading(self):
        from PySide6.QtWidgets import QWidget, QVBoxLayout
        host = QWidget()
        self.addCleanup(host.deleteLater)
        QVBoxLayout(host).addWidget(self.pp)
        f = self.linked_vigenere()
        _env.show_hidden(host, 30)
        btn = self.icon_button(f)
        self.assertLess(btn.geometry().center().x(), f.width() // 2, "ikon alanın başında")

    def test_unlink_restores_own_value(self):
        f = self.linked_vigenere()
        self.pp.set_key_link(None)
        self.assertFalse(self.pp.key_linked())
        self.assertFalse(f.isReadOnly())
        self.assertEqual(f.text(), "KEY")
        self.assertEqual(self.pp.values()["key"], "KEY")
        self.assertEqual(f.styleSheet(), "")
        acts = f.actions()
        self.assertEqual(len(acts), 1, "ikon kalır, 'bağla' durumuna döner")
        self.assertEqual(acts[0].toolTip(), "Genel anahtara bağla")

    def test_link_and_unlink_do_not_emit_changed(self):
        self.pp.build(VigenereOp())
        fired = self.record(self.pp.changed)
        self.pp.set_key_link("LEMON")
        self.pp.set_key_link("ORANGE")
        self.pp.set_key_link(None)
        self.assertEqual(fired, [])

    def test_relink_with_new_text_updates_display_only(self):
        f = self.linked_vigenere()
        self.pp.set_key_link("ORANGE")
        self.assertEqual(f.text(), "ORANGE")
        self.assertEqual(self.pp.own_key(), "KEY")
        self.pp.set_key_link(None)
        self.assertEqual(f.text(), "KEY")

    def test_set_values_while_linked_updates_own_value_only(self):
        f = self.linked_vigenere()
        self.pp.set_values({"key": "ZZZZZ"})
        self.assertEqual(f.text(), "LEMON")
        self.assertEqual(self.pp.values()["key"], "ZZZZZ")
        self.assertEqual(self.pp.own_key(), "ZZZZZ")
        self.pp.set_values({"key": None})
        self.assertEqual(self.pp.own_key(), "")
        self.pp.set_values({"key": "ZZZZZ"})
        self.pp.set_key_link(None)
        self.assertEqual(f.text(), "ZZZZZ")

    def test_typing_is_impossible_and_does_not_break_link(self):
        from PySide6.QtTest import QTest
        f = self.linked_vigenere()
        fired = self.record(self.pp.changed)
        QTest.keyClicks(f, "abc")
        self.assertEqual(f.text(), "LEMON")
        self.assertTrue(self.pp.key_linked())
        self.assertEqual(fired, [])

    def test_icon_click_emits_requested_state_without_changing_it(self):
        from PySide6.QtWidgets import QWidget, QVBoxLayout
        host = QWidget()
        self.addCleanup(host.deleteLater)
        QVBoxLayout(host).addWidget(self.pp)
        f = self.linked_vigenere()
        _env.show_hidden(host, 30)
        toggles = self.record(self.pp.key_link_toggled)
        self.icon_button(f).click()                     # salt-okunurken de tıklanır
        self.assertEqual(toggles, [(False,)])
        self.assertTrue(self.pp.key_linked(), "panel bağı kendisi değiştirmez")
        self.assertEqual(f.text(), "LEMON")
        self.pp.set_key_link(None)
        self.icon_button(f).click()
        self.assertEqual(toggles, [(False,), (True,)])
        self.assertFalse(self.pp.key_linked())

    def test_tool_without_key_field_is_silent(self):
        self.pp.build(SpiralOp())
        before = self.pp.values()
        toggles = self.record(self.pp.key_link_toggled)
        self.pp.set_key_link("LEMON")
        self.assertFalse(self.pp.key_linked())
        self.assertEqual(self.pp.values(), before)
        self.assertEqual(self.pp.own_key(), "")
        for _prm, w in self.pp._widgets.values():
            self.assertEqual(w.actions(), [])
        self.pp.set_key_link(None)
        self.assertEqual(toggles, [])

    def test_build_drops_link(self):
        self.linked_vigenere()
        self.pp.build(VigenereOp())
        self.assertFalse(self.pp.key_linked())
        f = self.field("key")
        self.assertFalse(f.isReadOnly())
        self.assertEqual(f.actions(), [], "ikon set_key_link çağrılınca kurulur")
        self.pp.set_key_link("LEMON")
        self.pp.reset()
        self.assertFalse(self.pp.key_linked())

    def test_own_key_is_typed_text_when_unlinked(self):
        from PySide6.QtTest import QTest
        self.pp.build(VigenereOp())
        self.field("key").clear()
        QTest.keyClicks(self.field("key"), "LEMON")
        self.assertEqual(self.pp.own_key(), "LEMON")
        self.pp.set_key_link("ORANGE")
        self.assertEqual(self.pp.own_key(), "LEMON")
        self.pp.set_key_link(None)
        self.field("key").setText("PEAR")
        self.assertEqual(self.pp.own_key(), "PEAR", "bağ çözülünce alanın güncel metni")

    def test_context_menu_offers_link_action_for_keyboard(self):
        """Bağı klavyeyle değiştirme yolu: alanın bağlam menüsünde (Menü tuşu / Shift+F10)
        ikonla aynı eylem bulunur; tetiklenince yalnız key_link_toggled yayılır."""
        from gui.param_panel import MENU_LINKED, MENU_UNLINKED
        f = self.linked_vigenere()
        toggles = self.record(self.pp.key_link_toggled)
        menu = self.pp.key_menu(f)
        self.addCleanup(menu.deleteLater)
        act = menu.actions()[-1]
        self.assertIs(act, f.actions()[0], "ikonla aynı eylem")
        self.assertEqual(act.text(), MENU_LINKED)
        act.trigger()
        self.assertEqual(toggles, [(False,)])
        self.assertTrue(self.pp.key_linked(), "panel bağı kendisi değiştirmez")
        self.pp.set_key_link(None)
        self.assertEqual(act.text(), MENU_UNLINKED)
        act.trigger()
        self.assertEqual(toggles, [(False,), (True,)])

    def test_keyboard_context_menu_event_opens_menu_with_action(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QContextMenuEvent
        from PySide6.QtWidgets import QApplication
        f = self.linked_vigenere()
        shown = []

        def fake_exec(menu, _pos):
            shown.append([x.text() for x in menu.actions() if not x.isSeparator()])

        with mock.patch("gui.param_panel._exec_menu", fake_exec):
            ev = QContextMenuEvent(QContextMenuEvent.Keyboard, QPoint(2, 2), f.mapToGlobal(QPoint(2, 2)))
            QApplication.sendEvent(f, ev)
        self.assertEqual(len(shown), 1)
        self.assertEqual(shown[0][-1], "Genel anahtar bağını çöz")
        self.assertGreater(len(shown[0]), 1, "standart düzenleme eylemleri de menüde")

    def test_context_menu_has_no_link_action_before_linking(self):
        self.pp.build(VigenereOp())
        menu = self.pp.key_menu(self.field("key"))
        self.addCleanup(menu.deleteLater)
        self.assertNotIn("Genel anahtara bağla", [a.text() for a in menu.actions()])

    def test_external_style_sheet_is_kept_on_key_field(self):
        from gui import theme
        self.pp.build(VigenereOp())
        f = self.field("key")
        f.setStyleSheet("QLineEdit { font-weight: bold; }")
        self.pp.set_key_link("LEMON")
        self.assertIn("font-weight: bold", f.styleSheet())
        self.assertIn(theme.css("readonly_bg"), f.styleSheet())
        with mock.patch("gui.theme.is_dark", return_value=True):
            theme.notifier().changed.emit()
            self.assertIn(theme.css("readonly_bg", True), f.styleSheet())
            self.assertIn("font-weight: bold", f.styleSheet())
        self.pp.set_key_link(None)
        self.assertEqual(f.styleSheet(), "QLineEdit { font-weight: bold; }")

    def test_theme_change_keeps_style_sheets_of_other_fields(self):
        """Tema değişince panel yalnız kendi biçem verdiği alana dokunur."""
        from gui import theme
        self.pp.build(VigenereOp())
        combo = self.field("direction")
        combo.setStyleSheet("QComboBox { font-weight: bold; }")
        self.pp.set_key_link("LEMON")
        theme.notifier().changed.emit()
        self.pp.set_key_link(None)
        theme.notifier().changed.emit()
        self.assertEqual(combo.styleSheet(), "QComboBox { font-weight: bold; }")

    def test_password_field_links_too(self):
        self.pp.build(OpenSSLAESOp())
        self.pp.set_values({"password": "kendi"})
        self.pp.set_key_link("genel")
        f = self.field("password")
        self.assertTrue(f.isReadOnly())
        self.assertEqual(f.text(), "genel")
        self.assertEqual(self.pp.values()["password"], "kendi")

    def test_set_key_old_path(self):
        self.pp.build(VigenereOp())
        self.pp.set_key("ABC")                          # bağsız: eski davranış
        self.assertEqual(self.pp.values()["key"], "ABC")
        self.pp.set_key_link("LEMON")
        self.pp.set_key("ORANGE")                       # bağlıyken: yalnız gösterilen
        self.assertEqual(self.field("key").text(), "ORANGE")
        self.assertEqual(self.pp.values()["key"], "ABC")

    def test_readonly_background_follows_theme(self):
        from gui import theme
        f = self.linked_vigenere()
        with mock.patch("gui.theme.is_dark", return_value=True):
            theme.notifier().changed.emit()
            self.assertIn(theme.css("readonly_bg", True), f.styleSheet())
        theme.notifier().changed.emit()
        self.assertIn(theme.css("readonly_bg", False), f.styleSheet())

    def test_link_icon_changes_with_state(self):
        f = self.linked_vigenere()
        img_linked = f.actions()[0].icon().pixmap(16, 16).toImage()
        self.pp.set_key_link(None)
        img_free = f.actions()[0].icon().pixmap(16, 16).toImage()
        self.assertNotEqual(img_linked, img_free)

    def test_link_icon_states_differ_in_shape_not_only_color(self):
        """16 px'te iki durum aynı renkte çizilse de ayırt edilir: bağlıyken halkalar ortada iç
        içe, bağsızken ortada boşluk var."""
        from PySide6.QtGui import QColor
        from gui.param_panel import _chain_icon
        black = QColor("black")

        def centre_alpha(linked):
            img = _chain_icon(linked, black).pixmap(16, 16).toImage()
            return max(img.pixelColor(x, y).alpha() for x in (7, 8) for y in (7, 8))

        self.assertGreater(centre_alpha(True), 150)
        self.assertLess(centre_alpha(False), 40)


# ------------------------------------------------------------- anahtar alanı kuralı
class KeyFieldRuleTest(_Base):
    class TwoKeys(Operation):
        name = "İki anahtarlı örnek"

        def params(self):
            ps = [Param("key1", "Anahtar 1", "text", default=""),
                  Param("key2", "Anahtar 2", "text", default=""),
                  Param("key", "Diğer", "text", default="")]
            ps[0].role = "key"
            return ps

    def test_core_key_param_is_used_when_present(self):
        import core.operation as core_op
        with mock.patch.object(core_op, "key_param", lambda op: "key2", create=True):
            self.assertEqual(self.ParamPanel.key_field(self.TwoKeys()), "key2")
            self.pp.build(self.TwoKeys())
            self.assertTrue(self.pp.has_key())
            self.pp.set_key("LEMON")
            self.assertEqual(self.pp.values()["key2"], "LEMON")
            self.pp.set_key_link("ORANGE")
            self.assertEqual(self.field("key2").text(), "ORANGE")
            self.assertFalse(self.field("key1").isReadOnly())

    def test_role_is_honoured_without_core_helper(self):
        import core.operation as core_op
        with mock.patch.object(core_op, "key_param", None, create=True):
            self.assertEqual(self.ParamPanel.key_field(self.TwoKeys()), "key1")
            self.assertEqual(self.ParamPanel.key_field(VigenereOp()), "key")
            self.assertEqual(self.ParamPanel.key_field(OpenSSLAESOp()), "password")
            self.assertIsNone(self.ParamPanel.key_field(SpiralOp()))
            self.pp.build(self.TwoKeys())
            self.pp.set_key("X")
            self.assertEqual(self.pp.values()["key1"], "X")

    def test_local_rule_skips_multiline_keyish_field(self):
        """Yerel kural (çekirdekte key_param yokken) çekirdek tarifiyle aynı: _KEYISH sırasındaki ilk
        TEK SATIRLIK metin alanı. Çok satırlı 'key' atlanır, sonraki 'password' seçilir."""
        import core.operation as core_op

        class MultiKey(Operation):
            name = "Çok satırlı anahtar örneği"

            def params(self):
                return [Param("key", "Anahtar", "multiline", default=""),
                        Param("password", "Parola", "text", default=""),
                        Param("pass", "Diğer", "text", default="")]

        with mock.patch.object(core_op, "key_param", None, create=True):
            self.assertEqual(self.ParamPanel.key_field(MultiKey()), "password")
            self.pp.build(MultiKey())
            self.assertTrue(self.pp.has_key())
            self.pp.set_key("LEMON")
            self.assertEqual(self.pp.values()["password"], "LEMON")
            self.assertEqual(self.pp.values()["key"], "")

    def test_has_key_follows_key_field_for_every_tool(self):
        from core.ops import build_registry
        for op in build_registry().all():
            self.pp.build(op)
            self.assertEqual(self.pp.has_key(), self.ParamPanel.key_field(op) is not None, op.name)


# ----------------------------------------------------------------- hatalı alan
class InvalidMarkTest(_Base):
    def mark(self, name):
        return self.pp._marks.get(name)

    def test_mark_and_clear(self):
        from gui import theme
        self.pp.build(VigenereOp())
        self.pp.mark_invalid(["key", "yok"])
        self.assertEqual(self.pp.invalid_names(), ["key"])
        m = self.mark("key")
        self.assertIsNotNone(m)
        self.assertIs(m.parentWidget(), self.field("key"))
        self.assertFalse(m.isHidden())
        self.assertEqual(m.color(), theme.color("err"))
        from PySide6.QtCore import Qt
        self.assertTrue(m.testAttribute(Qt.WA_TransparentForMouseEvents), "fare alttaki alana gider")
        self.assertEqual(self.field("key").styleSheet(), "", "alanın kendi biçemi bozulmaz")
        self.assertIsNone(self.mark("direction"))
        self.pp.clear_invalid()
        self.assertEqual(self.pp.invalid_names(), [])
        self.assertIsNone(self.mark("key"))
        _env.pump(5)
        self.assertEqual([c for c in self.field("key").children()
                          if type(c).__name__ == "_InvalidFrame"], [])

    def test_marks_combo_spin_and_checkbox(self):
        from PySide6.QtWidgets import QWidget
        from core.ops import build_registry
        host = QWidget()
        self.addCleanup(host.deleteLater)
        self.pp.setParent(host)
        self.pp.resize(520, 420)
        op = build_registry().get("AES")
        self.pp.build(op)
        _env.show_hidden(host, 30)
        names = ["key_fmt", "iv", "padding", "direction"]
        self.pp.mark_invalid(names)
        for n in names:
            self.assertIsNotNone(self.mark(n), n)
            self.assertEqual(self.field(n).styleSheet(), "", n)
        combo = self.field("key_fmt")
        self.assertEqual(self.mark("key_fmt").geometry(), combo.rect(), "çerçeve alanı kaplar")
        self.assertLess(self.mark("padding").width(), 40, "onay kutusunda yalnız kutucuk")
        self.pp.mark_invalid(["iv"])                    # yeni işaret öncekinin yerine geçer
        self.assertEqual(self.pp.invalid_names(), ["iv"])
        self.assertIsNone(self.mark("key_fmt"))
        self.assertIsNotNone(self.mark("iv"))

    def test_mark_follows_field_size(self):
        from PySide6.QtWidgets import QWidget
        host = QWidget()
        self.addCleanup(host.deleteLater)
        self.pp.setParent(host)
        self.pp.build(VigenereOp())
        self.pp.mark_invalid(["key"])
        _env.show_hidden(host, 20)
        for width in (300, 600):
            self.pp.resize(width, 200)
            _env.pump(20)
            self.assertEqual(self.mark("key").geometry(), self.field("key").rect(), width)

    def test_build_clears_mark(self):
        self.pp.build(VigenereOp())
        self.pp.mark_invalid(["key"])
        self.pp.build(VigenereOp())
        self.assertEqual(self.pp.invalid_names(), [])
        self.assertEqual(self.pp._marks, {})
        self.pp.mark_invalid(["key"])
        self.pp.reset()
        self.assertEqual(self.pp.invalid_names(), [])

    def test_mark_combines_with_link(self):
        from gui import theme
        self.pp.build(VigenereOp())
        self.pp.set_key_link("LEMON")
        self.pp.mark_invalid(["key"])
        self.assertIn(theme.css("readonly_bg"), self.field("key").styleSheet())
        self.assertIsNotNone(self.mark("key"))
        self.pp.set_key_link(None)
        self.assertEqual(self.field("key").styleSheet(), "")
        self.assertIsNotNone(self.mark("key"), "bağı çözmek işareti kaldırmaz")
        self.pp.clear_invalid()
        self.assertIsNone(self.mark("key"))

    def test_mark_follows_theme(self):
        from gui import theme
        self.pp.build(VigenereOp())
        self.pp.mark_invalid(["key"])
        with mock.patch("gui.theme.is_dark", return_value=True):
            theme.notifier().changed.emit()
            self.assertEqual(self.mark("key").color(), theme.color("err", True))
        self.assertEqual(self.mark("key").color(), theme.color("err", False))

    def test_mark_is_painted_in_error_color(self):
        from PySide6.QtWidgets import QWidget
        from gui import theme
        host = QWidget()
        self.addCleanup(host.deleteLater)
        self.pp.setParent(host)
        self.pp.resize(400, 120)
        self.pp.build(VigenereOp())
        self.pp.mark_invalid(["key"])
        _env.show_hidden(host, 30)
        f = self.field("key")
        img = f.grab().toImage()
        err = theme.color("err")
        y = f.height() // 2
        px = img.pixelColor(1 * img.width() // f.width(), y * img.height() // f.height())
        self.assertLess(abs(px.red() - err.red()) + abs(px.green() - err.green())
                        + abs(px.blue() - err.blue()), 90, px.name())

    def test_first_marked_field_is_scrolled_into_view(self):
        from PySide6.QtWidgets import QScrollArea
        from core.ops import build_registry
        sa = QScrollArea()
        self.addCleanup(sa.deleteLater)
        sa.setWidgetResizable(True)
        sa.setWidget(self.pp)
        sa.resize(420, 110)
        self.pp.build(build_registry().get("AES"))
        _env.show_hidden(sa, 50)
        bar = sa.verticalScrollBar()
        self.assertEqual(bar.value(), 0)
        self.assertGreater(bar.maximum(), 0)
        self.pp.mark_invalid(["out_fmt", "key"])
        _env.pump(20)
        self.assertGreater(bar.value(), 0)
        f = self.field("out_fmt")
        top = f.mapTo(sa.viewport(), f.rect().topLeft()).y()
        self.assertGreaterEqual(top, 0)
        self.assertLessEqual(top + f.height(), sa.viewport().height())

    def test_single_name_string_is_accepted(self):
        self.pp.build(VigenereOp())
        self.pp.mark_invalid("key")
        self.assertEqual(self.pp.invalid_names(), ["key"])
        self.assertIsNotNone(self.mark("key"))

    def test_marked_hidden_field_is_shown_until_cleared(self):
        self.pp.build(CondOp())
        heights = self.record(self.pp.height_changed)
        self.pp.mark_invalid(["zero"])
        self.assertTrue(self.pp._form.isRowVisible(self.field("zero")), "hatalı ayar gizli kalmaz")
        self.assertNotIn("zero", self.pp.hidden_names())
        self.assertEqual(self.pp.hidden_note.text(),
                         "6 ayar bu seçimde etkisiz olduğu için gizli — Mod: Manuel ile açılır")
        self.assertEqual(len(heights), 1)
        self.field("note").setText("attack at dawn")       # changed → gizleme yeniden; işaret sürer
        self.assertTrue(self.pp._form.isRowVisible(self.field("zero")))
        self.pp.clear_invalid()
        self.assertFalse(self.pp._form.isRowVisible(self.field("zero")))
        self.assertEqual(len(self.pp.hidden_names()), 7)
        self.assertEqual(len(heights), 2)

    def test_marked_hidden_field_is_scrolled_into_view(self):
        from PySide6.QtWidgets import QScrollArea
        sa = QScrollArea()
        self.addCleanup(sa.deleteLater)
        sa.setWidgetResizable(True)
        sa.setWidget(self.pp)
        sa.resize(420, 90)
        self.pp.build(CondOp())
        self.pp.set_values({"note": "attack at dawn"})
        _env.show_hidden(sa, 50)
        self.pp.mark_invalid(["pad"])                       # Otomatik'te gizli olan son ayar
        _env.pump(30)
        f = self.field("pad")
        self.assertTrue(f.isVisibleTo(sa))
        top = f.mapTo(sa.viewport(), f.rect().topLeft()).y()
        self.assertGreaterEqual(top, 0)
        self.assertLessEqual(top + f.height(), sa.viewport().height())

    def test_mark_without_scroll_area_is_safe(self):
        self.pp.build(VigenereOp())
        self.pp.mark_invalid(["key"])
        self.pp.mark_invalid([])
        self.assertEqual(self.pp.invalid_names(), [])


# ------------------------------------------------------------------- yön gösterimi
class DirectionDisplayTest(_Base):
    def test_decode_encode_shown_in_turkish(self):
        self.pp.build(VigenereOp())
        combo = self.field("direction")
        self.assertEqual(sorted(combo.itemText(i) for i in range(combo.count())),
                         ["Çöz (Decode)", "Şifrele (Encode)"])
        self.assertEqual(combo.currentText(), "Çöz (Decode)")
        self.assertEqual(self.pp.values()["direction"], "Decode")
        self.pp.set_values({"direction": "Encode"})
        self.assertEqual(combo.currentText(), "Şifrele (Encode)")
        self.assertEqual(self.pp.values()["direction"], "Encode")

    def test_decrypt_encrypt_shown_in_turkish(self):
        self.pp.build(OpenSSLAESOp())
        combo = self.field("direction")
        self.assertEqual(combo.currentText(), "Çöz (Decrypt)")
        self.assertEqual(self.pp.values()["direction"], "Decrypt")
        self.pp.set_values({"direction": "Encrypt"})
        self.assertEqual(combo.currentText(), "Şifrele (Encrypt)")
        self.assertEqual(self.pp.values()["direction"], "Encrypt")

    def test_user_change_emits_changed_once_with_internal_value(self):
        self.pp.build(VigenereOp())
        fired = self.record(self.pp.changed)
        combo = self.field("direction")
        combo.setCurrentIndex(combo.findData("Encode"))
        self.assertEqual(len(fired), 1)
        self.assertEqual(self.pp.values()["direction"], "Encode")

    def test_unknown_old_value_is_kept(self):
        self.pp.build(VigenereOp())
        combo = self.field("direction")
        self.pp.set_values({"direction": "Eski yön"})
        self.assertEqual(self.pp.values()["direction"], "Eski yön")
        self.assertEqual(combo.currentText(), "Eski yön")
        self.assertEqual(combo.count(), 3)
        self.pp.set_values({"direction": "Eski yön"})
        self.assertEqual(combo.count(), 3, "yinelenince çoğalmaz")
        self.pp.set_values({"direction": "Decode"})
        self.assertEqual(self.pp.values()["direction"], "Decode")

    def test_other_choices_are_unchanged(self):
        class Other(Operation):
            name = "Yön benzeri"

            def params(self):
                return [Param("mode", "Mod", "choice", default="Decode", choices=["Encode", "Decode"]),
                        Param("direction", "Yön", "choice", default="Decode (harf→rakam)",
                              choices=["Decode (harf→rakam)", "Encode (rakam→harf)"]),
                        Param("direction2", "Yön", "choice", default="Decode",
                              choices=["Encode", "Decode", "Auto"])]

        self.pp.build(Other())
        for name in ("mode", "direction", "direction2"):
            combo = self.field(name)
            texts = [combo.itemText(i) for i in range(combo.count())]
            self.assertTrue(all("Çöz" not in t and "Şifrele" not in t for t in texts), name)
        self.assertEqual(self.pp.values(),
                         {"mode": "Decode", "direction": "Decode (harf→rakam)", "direction2": "Decode"})

    def test_every_tool_reports_same_values_as_before(self):
        """Yön gösterimi değişse de kayıtlı reçeteler aynı sonucu verir: her araçta values()
        varsayılanları aynen döndürür ve her yön değeri geri yüklenebilir."""
        from core.ops import build_registry
        seen = 0
        for op in build_registry().all():
            self.pp.build(op)
            for prm in op.params():
                if prm.ptype == "choice":
                    want = prm.default if prm.default in (prm.choices or []) else (prm.choices or [""])[0]
                    self.assertEqual(self.pp.values()[prm.name], want, f"{op.name}.{prm.name}")
            d = next((p for p in op.params() if p.name == "direction"), None)
            if d is not None:
                for c in d.choices:
                    self.pp.set_values({"direction": c})
                    self.assertEqual(self.pp.values()["direction"], c, op.name)
                    seen += 1
        self.assertGreater(seen, 20)


if __name__ == "__main__":
    unittest.main()
