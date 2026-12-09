"""UX planı Aşama 4 — kısayol × odak bağlamı matrisi.

Her pencere kısayolu altı odak bağlamında (girdi, parametre, çıktı, araç ağacı, reçete ağacı,
araç arama kutusu) basılır: eylem bir kez tetiklenir, odaktaki düzenlenebilir alana karakter
düşmez, Qt "Ambiguous shortcut overload" uyarısı vermez. Reçete kısayolları (Del, Alt+Yukarı/
Aşağı) yalnız reçete ağacında çalışır. Devre dışı eylemin tuşu alana metin eklemez.
Kısayol kuralları: Ctrl+Alt yok, Ctrl+I yok, tek harfli kısayol yok, aynı tuş iki eylemde yok.
"""
from tests import _env

import unittest
from unittest import mock

from PySide6.QtCore import Qt, qInstallMessageHandler
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

C, S, A, K, N = (Qt.ControlModifier, Qt.ShiftModifier, Qt.AltModifier, Qt.KeypadModifier,
                 Qt.NoModifier)
CIPHER = "LXFOPVEFRNHR"

#: Pencere kısayolları: ad → (eylem özniteliği, tuş, değiştiriciler)
WINDOW_KEYS = {
    "Ctrl+Enter": ("act_run", Qt.Key_Return, C),
    "Ctrl+Enter (tuş takımı)": ("act_run", Qt.Key_Enter, C | K),
    "Ctrl+Shift+Enter": ("act_add_step", Qt.Key_Return, C | S),
    "Ctrl+L": ("act_live", Qt.Key_L, C),
    "Ctrl+B": ("act_brute", Qt.Key_B, C),
    "Ctrl+K": ("act_find_tool", Qt.Key_K, C),
    "Ctrl+G": ("act_focus_key", Qt.Key_G, C),
    "Ctrl+Shift+G": ("act_swap", Qt.Key_G, C | S),
    "Ctrl+Shift+P": ("act_pin_out", Qt.Key_P, C | S),
    "Ctrl+Shift+C": ("act_copy", Qt.Key_C, C | S),
    "Ctrl+F": ("act_find", Qt.Key_F, C),
    "F7": ("act_collapse_tools", Qt.Key_F7, N),
    "F9": ("pano", Qt.Key_F9, N),
    "Esc": ("act_escape", Qt.Key_Escape, N),
    # UX planı Aşama 10: veri kutularının yazı boyutu
    "Ctrl+=": ("act_font_in", Qt.Key_Equal, C),
    "Ctrl+-": ("act_font_out", Qt.Key_Minus, C),
    "Ctrl+0": ("act_font_reset", Qt.Key_0, C),
}
#: Reçete ağacı kısayolları (Qt.WidgetWithChildrenShortcut)
TREE_KEYS = {
    "Del": ("act_step_del", Qt.Key_Delete, N),
    "Alt+Up": ("act_step_up", Qt.Key_Up, A),
    "Alt+Down": ("act_step_down", Qt.Key_Down, A),
    # UX planı Aşama 6b: çoğalt, araya ekle, dalıyla sil
    "Ctrl+D": ("act_step_dup", Qt.Key_D, C),
    "Ins": ("act_step_insert", Qt.Key_Insert, N),
    "Shift+Del": ("act_step_del_branch", Qt.Key_Delete, S),
}
FOCI = ("girdi", "parametre", "çıktı", "araç ağacı", "reçete ağacı", "arama")
EDITABLE = ("girdi", "parametre", "arama")


class _FakeBrute:
    """Tam Brute-Force penceresi yerine (gerçek pencere ve arama açılmasın)."""

    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: None


class ShortcutMatrixTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        import gui.main_window as mw
        cls.patches = [mock.patch.object(mw, "BruteForceDialog", _FakeBrute),
                       mock.patch.object(QApplication, "clipboard"),
                       mock.patch.object(QMessageBox, "question", return_value=QMessageBox.No)]
        for p in cls.patches:
            p.start()
        cls.w = w = _env.make_window()
        _env.show_hidden(w, 150)
        w.activateWindow()
        QApplication.setActiveWindow(w)
        _env.pump(50)
        cls.warnings = []
        cls._prev_handler = qInstallMessageHandler(lambda _t, _c, m: cls.warnings.append(m))

    @classmethod
    def tearDownClass(cls):
        qInstallMessageHandler(cls._prev_handler)
        _env.close_window(cls.w)
        for p in cls.patches:
            p.stop()

    # ---------------------------------------------------------------- yardımcılar
    def action(self, attr):
        return self.w.dock.toggleViewAction() if attr == "pano" else getattr(self.w, attr)

    def key_field(self):
        return self.w.params._widgets["key"][1]

    def setup_focus(self, focus):
        """Her basıştan önce aynı başlangıç: tek araç Vigenère (anahtar LEMON) + iki adımlı
        reçete; reçete ağacı bağlamında kök adım seçili. Odaktaki widget'ı döndürür."""
        w = self.w
        w.find_bar.close_bar()
        if not w.dock.isVisible():
            w.dock.show()
        w.act_collapse_tools.setChecked(False)
        w.live_chk.setChecked(False)
        w.search.setText("")
        w._recipe_clear()
        w.recipe_src = CIPHER
        w._add_to_recipe("ROT13", as_child=False)
        w._add_to_recipe("Atbash", as_child=True)
        w._select_tool_by_name("Vigenère")
        w._set_input_silent(CIPHER)
        w.recipe_src = CIPHER
        self.key_field().setText("LEMON")
        w.run_op()
        _env.pump(5)
        cur = w.input.textCursor()
        cur.setPosition(4)
        w.input.setTextCursor(cur)
        self.key_field().setCursorPosition(2)
        if focus == "reçete ağacı":
            w.recipe_tree.setCurrentItem(w._item_for[id(w.recipe[0])])
            fw = w.recipe_tree
        else:
            fw = {"girdi": w.input, "parametre": self.key_field(), "çıktı": w.output,
                  "araç ağacı": w.tree, "arama": w.search}[focus]
        fw.setFocus()
        _env.pump(5)
        self.assertIs(QApplication.focusWidget(), fw, focus)
        return fw

    @staticmethod
    def text_of(fw):
        """Widget'ın metni; widget silinmişse (ör. adım seçilince parametre paneli yeniden
        kuruldu) None."""
        try:
            for getter in ("toPlainText", "text"):
                f = getattr(fw, getter, None)
                if callable(f):
                    return f()
        except RuntimeError:
            pass
        return None

    def press(self, focus, act, key, mods):
        """(odaktaki widget, tetiklenme sayısı, önceki metin, sonraki metin, belirsizlik var mı)"""
        fw = self.setup_focus(focus)
        fired = []
        slot = lambda *_: fired.append(1)          # noqa: E731
        act.triggered.connect(slot)
        before = self.text_of(fw)
        del self.warnings[:]
        try:
            QTest.keyClick(fw, key, mods)
            _env.pump(10)
        finally:
            act.triggered.disconnect(slot)
        amb = any("mbiguous" in m for m in self.warnings)
        return fw, len(fired), before, self.text_of(fw), amb

    # --------------------------------------------------------------------- testler
    def test_window_shortcuts_fire_once_in_every_focus_context(self):
        for name, (attr, key, mods) in WINDOW_KEYS.items():
            act = self.action(attr)
            for focus in FOCI:
                with self.subTest(kisayol=name, odak=focus):
                    fw, fired, before, after, amb = self.press(focus, act, key, mods)
                    self.assertFalse(amb, "Ambiguous shortcut overload")
                    if attr == "act_add_step" and focus == "reçete ağacı":
                        # adım modunda "mevcut aracı adım olarak ekle" devre dışı
                        self.assertEqual(fired, 0)
                    else:
                        self.assertEqual(fired, 1, "eylem bir kez tetiklenmeli")
                    # "Girdiye taşı" girdiyi, "adım olarak ekle" (eklenen adım seçilir) paneli
                    # ve girdiyi bilerek değiştirir
                    legit = (attr == "act_swap" and focus == "girdi") or attr == "act_add_step"
                    if focus in EDITABLE and not legit:
                        self.assertEqual(after, before, "odaktaki alana karakter düşmemeli")

    def test_swap_shortcut_writes_output_into_input_with_input_focus(self):
        fw = self.setup_focus("girdi")
        out = self.w.output.toPlainText()
        QTest.keyClick(fw, Qt.Key_G, C | S)
        _env.pump(10)
        self.assertEqual(self.w.input.toPlainText(), out)

    def test_recipe_shortcuts_work_only_in_recipe_tree(self):
        for name, (attr, key, mods) in TREE_KEYS.items():
            act = self.action(attr)
            self.assertEqual(act.shortcutContext(), Qt.WidgetWithChildrenShortcut)
            for focus in FOCI:
                with self.subTest(kisayol=name, odak=focus):
                    fw, fired, before, after, amb = self.press(focus, act, key, mods)
                    self.assertFalse(amb, "Ambiguous shortcut overload")
                    self.assertEqual(fired, 1 if focus == "reçete ağacı" else 0)
                    if focus in EDITABLE and attr != "act_step_del":
                        self.assertEqual(after, before)

    def test_up_down_stay_enabled_at_the_ends(self):
        self.setup_focus("reçete ağacı")            # tek kök: hem en üstte hem en altta
        self.assertTrue(self.w.act_step_up.isEnabled())
        self.assertTrue(self.w.act_step_down.isEnabled())
        cur = self.w.recipe_tree.currentItem()
        QTest.keyClick(self.w.recipe_tree, Qt.Key_Down, A)
        _env.pump(10)
        self.assertIs(self.w.recipe_tree.currentItem(), cur, "Alt+Aşağı ağaçta gezinmeye düşmemeli")

    def test_disabled_action_keys_insert_no_text(self):
        keys = dict(WINDOW_KEYS)
        keys.update({k: v for k, v in TREE_KEYS.items() if k != "Del"})
        for name, (attr, key, mods) in keys.items():
            act = self.action(attr)
            for focus in EDITABLE + ("çıktı",):
                with self.subTest(kisayol=name, odak=focus):
                    fw = self.setup_focus(focus)
                    act.setEnabled(False)
                    fired = []
                    slot = lambda *_: fired.append(1)          # noqa: E731
                    act.triggered.connect(slot)
                    before = self.text_of(fw)
                    try:
                        QTest.keyClick(fw, key, mods)
                        _env.pump(10)
                    finally:
                        act.triggered.disconnect(slot)
                        act.setEnabled(True)
                    self.assertEqual(fired, [])
                    self.assertEqual(self.text_of(fw), before, "devre dışı eylemin tuşu metin eklememeli")

    def test_undo_redo_work_only_in_the_recipe_panel(self):
        """Ctrl+Z / Ctrl+Y reçete paneli odaktayken reçeteyi geri alır / yineler; girdi
        kutusunda metnin kendi geri almasıdır (reçete değişmez)."""
        w = self.w
        self.setup_focus("reçete ağacı")
        names = [n["op"].name for n in w._all_nodes()]
        self.assertEqual(names, ["ROT13", "Atbash"])
        del self.warnings[:]
        QTest.keyClick(w.recipe_tree, Qt.Key_Z, C)          # son kayıt: «Atbash» eklendi
        _env.pump(10)
        self.assertEqual([n["op"].name for n in w._all_nodes()], ["ROT13"])
        w.recipe_tree.setFocus()
        _env.pump(5)
        QTest.keyClick(QApplication.focusWidget(), Qt.Key_Y, C)
        _env.pump(10)
        self.assertEqual([n["op"].name for n in w._all_nodes()], ["ROT13", "Atbash"])
        self.assertFalse(any("mbiguous" in m for m in self.warnings))
        fw = self.setup_focus("girdi")
        fw.insertPlainText("X")
        QTest.keyClick(fw, Qt.Key_Z, C)
        _env.pump(10)
        self.assertEqual([n["op"].name for n in w._all_nodes()], ["ROT13", "Atbash"],
                         "girdi kutusunda Ctrl+Z reçeteye dokunmaz")
        self.assertEqual(fw.toPlainText(), CIPHER, "girdinin kendi geri alması")

    def test_find_bar_f3_belongs_to_the_bar(self):
        w = self.w
        self.setup_focus("çıktı")
        w._show_output("abc abc abc")
        QTest.keyClick(w.output, Qt.Key_F, C)
        _env.pump(10)
        self.assertTrue(w.find_bar.is_open())
        w.find_bar.edit.setText("abc")
        _env.pump(400)
        self.assertEqual(w.find_bar.count(), 3)
        first = w.find_bar.current_index()
        del self.warnings[:]
        QTest.keyClick(w.find_bar.edit, Qt.Key_F3, N)
        _env.pump(10)
        self.assertEqual(w.find_bar.current_index(), first % 3 + 1)
        self.assertFalse(any("mbiguous" in m for m in self.warnings))
        QTest.keyClick(w.find_bar.edit, Qt.Key_Escape, N)
        _env.pump(10)
        self.assertFalse(w.find_bar.is_open())


class ShortcutRulesTest(unittest.TestCase):
    """Kurallar: Ctrl+Alt yok (Türkçe Q'da AltGr), Ctrl+I yok (ı/i), tek harfli kısayol yok,
    aynı tuş iki eylemde yok, ipucunda kısayol yazar; F3 pencere kısayolu değildir (FindBar)."""

    @classmethod
    def setUpClass(cls):
        cls.w = _env.make_window()

    @classmethod
    def tearDownClass(cls):
        _env.close_window(cls.w)

    def all_actions(self):
        from PySide6.QtGui import QAction
        return [a for a in self.w.findChildren(QAction) if a.shortcuts()]

    def test_rules(self):
        seen = {}
        for a in self.all_actions():
            for seq in a.shortcuts():
                combo = seq[0]
                mods, key = combo.keyboardModifiers(), combo.key()
                text = seq.toString()
                with self.subTest(eylem=a.text(), tus=text):
                    self.assertFalse(mods & Qt.ControlModifier and mods & Qt.AltModifier,
                                     "Ctrl+Alt kullanılmaz")
                    self.assertNotEqual(seq, QKeySequence("Ctrl+I"))
                    if Qt.Key_A <= key <= Qt.Key_Z or Qt.Key_0 <= key <= Qt.Key_9:
                        self.assertTrue(mods & (Qt.ControlModifier | Qt.AltModifier),
                                        "tek harfli kısayol yok")
                    self.assertNotEqual(seq, QKeySequence("F3"), "F3 arama çubuğunundur")
                    owner = seen.setdefault(text, a)
                    self.assertIs(owner, a, f"{text} iki eylemde: {owner.text()} / {a.text()}")

    def test_catalog_has_the_planned_shortcuts(self):
        w = self.w
        want = {"Ctrl+Return": w.act_run, "Ctrl+Enter": w.act_run,
                "Ctrl+Shift+Return": w.act_add_step, "Ctrl+L": w.act_live, "Ctrl+B": w.act_brute,
                "Ctrl+K": w.act_find_tool, "Ctrl+G": w.act_focus_key, "Ctrl+Shift+G": w.act_swap,
                "Ctrl+Shift+P": w.act_pin_out, "Ctrl+Shift+C": w.act_copy, "Ctrl+F": w.act_find,
                "F7": w.act_collapse_tools, "F9": w.dock.toggleViewAction(), "Esc": w.act_escape,
                "Del": w.act_step_del, "Alt+Up": w.act_step_up, "Alt+Down": w.act_step_down}
        for text, act in want.items():
            with self.subTest(tus=text):
                self.assertIn(QKeySequence(text), act.shortcuts())
        # UX planı Aşama 6b / 10: reçete düzenleme ve geri alma, yazı boyutu
        more = {"Ctrl+D": w.act_step_dup, "Ins": w.act_step_insert,
                "Shift+Del": w.act_step_del_branch, "Ctrl+Z": w.act_undo, "Ctrl+Y": w.act_redo,
                "Ctrl+Shift+Z": w.act_redo, "Ctrl+=": w.act_font_in, "Ctrl++": w.act_font_in,
                "Ctrl+-": w.act_font_out, "Ctrl+0": w.act_font_reset}
        for text, act in more.items():
            with self.subTest(tus=text):
                self.assertIn(QKeySequence(text), act.shortcuts())
        for act in (w.act_step_dup, w.act_step_insert, w.act_step_del_branch, w.act_undo,
                    w.act_redo):
            self.assertEqual(act.shortcutContext(), Qt.WidgetWithChildrenShortcut, act.text())

    def test_tooltips_name_the_shortcut(self):
        w = self.w
        for act, key in ((w.act_run, "Ctrl+Enter"), (w.act_copy, "Ctrl+Shift+C"),
                         (w.act_find, "Ctrl+F"), (w.act_step_del, "Del"),
                         (w.act_brute, "Ctrl+B"), (w.act_live, "Ctrl+L")):
            with self.subTest(eylem=act.text()):
                self.assertIn(f"({QKeySequence(key).toString(QKeySequence.NativeText)})",
                              act.toolTip())

    def test_window_shortcuts_are_window_wide(self):
        w = self.w
        for act in (w.act_run, w.act_live, w.act_brute, w.act_swap, w.act_copy, w.act_find,
                    w.act_add_step, w.act_find_tool, w.act_focus_key, w.act_escape,
                    w.act_font_in, w.act_font_out, w.act_font_reset):
            with self.subTest(eylem=act.text()):
                self.assertEqual(act.shortcutContext(), Qt.WindowShortcut)
                self.assertIn(act, w.actions(), "araç çubuğu gizlense de çalışmalı")


if __name__ == "__main__":
    unittest.main()
