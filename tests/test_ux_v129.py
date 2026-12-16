"""UX planı Aşama 6 + 7 + 8 + 9 + 10 (v1.29.0) — ana pencere kabul senaryoları.

A6: reçete ağacı iki sütun ("Adım" | "Çıktı", kesmesiz; 4 096 hücre sınırı, uzun parametre
belirteci), kılavuz ve boş durum, katlamalı seçici ve sessiz başarısızlık yok, adım düzenleme
eylemleri (çoğalt, araya ekle, yalnız adımı sil, dalıyla sil, devre dışı, taşı), geri alma, `+`
ile ekleme kuralı, reçete konumu (Altta / Yanda / Ayrı pencere).
A7: Favoriler | Tümü, kategorilerin kayıtlı açık / kapalı durumu, favori işlemi, çizilen `+`,
klavye, hızlı ekle. A8: Tam Brute-Force penceresi, zengin çıktı eylemleri, ikili dizi adayları,
"Reçete olarak aç", rapor uç adım, akış penceresi. A9: Pano köken notu, alana gönder, silmeyi geri
al, sayaçlar, anahtarlarla dallandır, karşılaştır. A10: Spiral penceresi, yazı boyutu, terimler,
tema, ikonlar. Kalıcılık: yeni anahtarlar isteğe bağlı, eski anahtarlar korunur.

Kısayol matrisi: tests/test_shortcuts.py. Piksel ölçütleri: tests/real/layout_v129.py.
"""
from tests import _env

import json
import tracemalloc
import unittest
from unittest import mock

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QHeaderView, QLabel, QMessageBox,
                               QPushButton, QToolButton)

TEXT = "ATTACKATDAWN"
B64 = "SGVsbG8gV29ybGQ="


class _Base(unittest.TestCase):
    def setUp(self):
        self.w = _env.make_window()

    def tearDown(self):
        try:
            _env.close_window(self.w)
        except RuntimeError:            # test pencereyi kendisi kapattı
            pass

    def tool(self, name, text, **over):
        op = self.w.registry.get(name)
        vals = self.w._default_values(op)
        vals.update(over)
        return op.run(text, vals)

    def add(self, name, parent=None):
        self.w.current_step = parent
        self.w.recipe_pick.setCurrentText(name)
        self.w._add_picked(as_child=parent is not None)
        _env.pump(20)
        return (parent["children"] if parent else self.w.recipe)[-1]

    def select_node(self, node):
        self.w.recipe_tree.setCurrentItem(self.w._item_for[id(node)])
        _env.pump(20)

    def field(self, name):
        return self.w.params._widgets[name][1]

    def item(self, node):
        return self.w._item_for[id(node)]

    def show(self):
        _env.show_hidden(self.w, 150)
        self.w.activateWindow()
        QApplication.setActiveWindow(self.w)
        _env.pump(50)

    def ser(self):
        return json.dumps(self.w._serialize_recipe(), ensure_ascii=False, sort_keys=True)

    def names(self):
        return [n["op"].name for n in self.w._all_nodes()]

    def msg(self):
        return self.w.statusBar().currentMessage()

    def ask(self, answer):
        return mock.patch.object(QMessageBox, "question", return_value=answer)


# ============================================================== Aşama 6a
class TwoColumnTreeTest(_Base):
    """A6a: "Adım" | "Çıktı", ElideNone, yatay kaydırma; çıktı kısaltılmaz (4 096 sınırı +
    açık toplam notu), uzun parametre değeri belirteçle; A3 görünümleri korunur."""

    def test_columns_and_no_elide(self):
        rt = self.w.recipe_tree
        self.assertEqual(rt.columnCount(), 2)
        self.assertEqual([rt.headerItem().text(0), rt.headerItem().text(1)], ["Adım", "Çıktı"])
        self.assertFalse(rt.isHeaderHidden())
        self.assertEqual(rt.textElideMode(), Qt.ElideNone)
        self.assertFalse(rt.header().stretchLastSection())
        # Genişlikleri _fit_recipe_columns verir (kullanıcı da sürükleyebilir)
        for c in (0, 1):
            self.assertEqual(rt.header().sectionResizeMode(c), QHeaderView.Interactive)
        self.assertEqual(rt.horizontalScrollMode(), QAbstractItemView.ScrollPerPixel)
        # dar "Adım" sütununun kesmesiz metni hücrede kırpılır ("Çıktı"nın üstüne taşmaz)
        from gui.main_window import _ClipCellDelegate
        self.assertIsInstance(rt.itemDelegateForColumn(0), _ClipCellDelegate)

    def test_both_columns_readable_at_default_width(self):
        """Uzun adım özetleri "Çıktı"yı görünür alanın dışına itmez: "Adım" en çok %60;
        "Çıktı" en az kalan alan kadar (boş ağaçta da başlık alanı kaplar); uzun çıktı kendi
        genişliğinde (yatay kaydırma)."""
        self.w.resize(1680, 1040)
        self.show()
        rt = self.w.recipe_tree
        hdr = rt.header()
        vw = rt.viewport().width()
        self.assertGreaterEqual(hdr.sectionSize(0) + hdr.sectionSize(1), vw, "boş ağaç")
        self.w.input.setPlainText(TEXT)
        root = self.add("Sütun transpozisyonu")
        node = root
        for name in ("Beaufort", "Bifid", "Hill"):
            node = self.add(name, node)
        _env.pump(20)
        vw = rt.viewport().width()
        self.assertLessEqual(hdr.sectionSize(0), int(vw * 0.6) + 1)
        self.assertGreater(rt.sizeHintForColumn(0), hdr.sectionSize(0), "özet sütundan uzun")
        self.assertGreaterEqual(vw - hdr.sectionViewportPosition(1), vw * 0.4 - 1,
                                "Çıktı sütunu görünür alanda")
        self.assertGreaterEqual(hdr.sectionSize(1), rt.sizeHintForColumn(1))
        # uzun çıktı: sütun içeriği kadar (kesilmez), yatay kaydırılır
        self.w._recipe_clear()
        self.w.input.setPlainText("attack at dawn " * 40)
        self.add("ROT13")
        vw = rt.viewport().width()
        self.assertGreater(hdr.sectionSize(1), vw)
        self.assertGreaterEqual(hdr.sectionSize(1), rt.sizeHintForColumn(1))
        self.assertGreater(rt.horizontalScrollBar().maximum(), 0)

    def test_dragged_step_column_width_is_kept_until_layout_reset(self):
        self.show()
        hdr = self.w.recipe_tree.header()
        self.w.input.setPlainText(TEXT)
        self.add("ROT13")
        hdr.resizeSection(0, 233)                   # kullanıcı sürükledi
        self.add("Vigenère")
        self.w._run_recipe()
        self.assertEqual(hdr.sectionSize(0), 233)
        self.w.act_reset_layout.trigger()
        _env.pump(20)
        self.assertNotEqual(hdr.sectionSize(0), 233)

    def test_output_cell_size_from_character_count(self):
        """"Çıktı" hücresinin boyu eş aralıklı karakter sayısından (metin düzeni kurulmaz)."""
        from PySide6.QtGui import QFontMetrics
        self.w.input.setPlainText("a" * 500)
        node = self.add("ROT13")
        it = self.item(node)
        adv = QFontMetrics(it.font(1)).horizontalAdvance("0")
        hint = self.w.recipe_tree.sizeHintForColumn(1)
        self.assertGreaterEqual(hint, adv * 500)
        self.assertLessEqual(hint, adv * 500 + 40)

    def test_symbol_glyphs_do_not_open_every_font_file(self):
        """Kalın hedef öğede '⚠' ve çıktıda seyrek karakterler: yazı tiplerinde simge ailesi
        önce aranır; Qt yedek glif için yüklü aileleri tek tek açmaz (offscreen'de her aile ayrı
        dosya tanıtıcısı tutar; 512'lik CRT sınırı tam pakette dolardı)."""
        import sys
        self.assertIn("Segoe UI Symbol", self.w.output.font().families())
        self.assertIn("Segoe UI Symbol", self.w.input.font().families())
        if sys.platform != "win32":
            return
        import msvcrt

        def open_fds():
            n = 0
            for i in range(3, 2048):
                try:
                    msvcrt.get_osfhandle(i)
                    n += 1
                except OSError:
                    pass
            return n

        self.w.input.setPlainText("ab\ncd")
        before = open_fds()
        node = self.add("OpenSSL AES (enc -pass)")          # hatalı, kalın hedef: "⚠ …"
        self.assertTrue(self.item(node).text(0).startswith("⚠"))
        self.assertTrue(self.item(node).font(0).bold())
        self.assertIn("Segoe UI Symbol", self.item(node).font(0).families())
        self.w.recipe_target = None
        rot = self.add("ROT13")                              # çıktıda '⏎' (eş aralıklı)
        self.assertIn("⏎", self.item(rot).text(1))
        vig = self.add("Vigenère", rot)                      # uzun anahtar: '⟨91 kr⟩' (kalın)
        self.select_node(vig)
        self.w.params.key_link_toggled.emit(False)
        self.field("key").setText("LEMON" * 18 + "X")
        _env.pump(20)
        self.assertIn("⟨91 kr⟩", self.item(vig).text(0))
        self.assertLess(open_fds() - before, 20)

    def test_500_chars_shown_whole_and_10000_with_total_note(self):
        self.w.input.setPlainText("a" * 500)
        node = self.add("ROT13")
        it = self.item(node)
        self.assertEqual(len(it.text(1)), 500)
        self.assertEqual(it.text(1), "n" * 500)
        self.assertNotIn("…", it.text(1))
        self.assertNotIn("…", it.text(0))
        self.w._select_tool_by_name("ROT13")
        self.w.input.setPlainText("a" * 10000)
        self.w._run_recipe()
        it = self.item(node)
        self.assertTrue(it.text(1).startswith("n" * 4096 + " · toplam 10 000 kr — tamamı "
                                              "ortadaki Çıktı'da"), it.text(1)[4090:4200])
        self.assertEqual(it.toolTip(1), it.text(1), "ipucu aynı sınırla")
        self.assertNotIn("…", it.text(1))

    def test_newlines_shown_as_return_mark_in_mono_font(self):
        self.w.input.setPlainText("ab\ncd")
        node = self.add("ROT13")
        it = self.item(node)
        self.assertEqual(it.text(1), "no⏎pq")
        from gui import fonts
        self.assertEqual(it.font(1).family(), fonts.mono_family())

    def test_long_parameter_uses_marker_full_value_in_tooltip(self):
        key = "LEMON" * 18 + "X"                    # 91 karakter
        self.w.input.setPlainText(TEXT)
        node = self.add("Vigenère")
        self.select_node(node)
        self.w.params.key_link_toggled.emit(False)
        self.field("key").setText(key)
        _env.pump(20)
        it = self.item(node)
        self.assertIn("key=⟨91 kr⟩", it.text(0))
        self.assertIn("Decode", it.text(0), "yön her zaman yazılır")
        self.assertNotIn(key, it.text(0))
        self.assertIn(f"key={key}", it.toolTip(0), "tam değer ipucunda")
        self.field("key").setText("LEMON")
        _env.pump(20)
        self.assertIn("key=LEMON", self.item(node).text(0))

    def test_only_non_default_other_params_are_summarised(self):
        self.w.input.setPlainText(TEXT)
        node = self.add("Caesar / ROT-N")
        self.assertNotIn("shift", self.item(node).text(0))
        self.select_node(node)
        self.field("shift").setValue(5)
        _env.pump(20)
        self.assertIn("shift=5", self.item(node).text(0))

    def test_error_blocked_and_global_views_kept(self):
        self.w.input.setPlainText("Hello")
        root = self.add("Base64")                   # 'Hello' geçerli Base64 değil → hata
        child = self.add("ROT13", root)
        self.assertTrue(self.item(root).text(0).startswith("⚠"))
        self.assertEqual(self.item(child).text(0), "ROT13  (üst adım hatalı — çalışmadı)")
        self.assertTrue(self.item(child).font(0).italic())
        self.w.use_global_key.setChecked(True)
        self.w.global_key.setText("GENEL")
        _env.pump(20)
        vig = self.add("Vigenère")
        self.assertTrue(self.item(vig).text(0).startswith("Vigenère (genel)"))

    def test_disabled_step_is_struck_through_and_passes_input(self):
        self.w.input.setPlainText("Hello")
        root = self.add("ROT13")
        child = self.add("Atbash", root)
        self.select_node(root)
        self.w.act_step_disable.trigger()
        _env.pump(20)
        self.assertTrue(root["disabled"])
        self.assertTrue(self.item(root).font(0).strikeOut())
        self.assertTrue(self.w.act_step_disable.isChecked())
        self.assertEqual(root["result"], "Hello")
        self.assertEqual(child["result"], self.tool("Atbash", "Hello"))
        self.assertIn("Devre dışı", self.item(root).toolTip(0))

    def test_constant_step_is_marked(self):
        self.w.input.setPlainText("x")
        node = self.add("Sabit metin")
        self.assertIn("yeniden hesaplanmaz", self.item(node).text(0))

    def test_empty_key_is_written_as_empty_not_cut(self):
        """Boş anahtar yarım kalmış "key=" değil "key=(boş)" (ipucunda da)."""
        self.w.input.setPlainText(TEXT)
        node = self.add("Bifid")
        self.select_node(node)
        self.w.params.key_link_toggled.emit(False)
        self.field("key").setText("")
        _env.pump(20)
        it = self.item(node)
        self.assertFalse(node.get("error"), it.text(0))
        self.assertIn("key=(boş)", it.text(0))
        self.assertIn("key=(boş)", it.toolTip(0))
        self.assertFalse(it.text(0).rstrip().endswith("key="))

    def test_star_prefix_is_not_shown_in_titles_and_messages(self):
        """'★ ' öneki yalnız kayıt adında: bağlam şeridi, Çıktı başlığı, durum iletisi ve reçete
        ağacı aynı görünen adı kullanır (Tümü'ndeki turuncu favori yıldızıyla karışmaz)."""
        magic = "★ Otomatik analiz (Magic)"
        self.w.input.setPlainText(B64)
        self.w._select_tool_by_name(magic)
        _env.pump(50)
        self.assertEqual(self.w.current_op.name, magic)
        shown = "Otomatik analiz (Magic)"
        self.assertEqual(self.w.op_title.toolTip() or self.w.op_title.text(), shown)
        self.assertEqual(self.w.out_box.title(), f"Çıktı — {shown}")
        self.assertNotIn("★", self.msg())
        node = self.add(magic)
        self.assertTrue(self.item(node).text(0).startswith(shown))
        self.assertEqual(self.w.out_box.title(), f"Çıktı — adım: {shown}")
        self.assertEqual([a.text() for a, _n in self.w._crumb_actions], [shown])
        self.assertEqual(node["op"].name, magic, "kayıt adı aynı")


class GuideAndEmptyStateTest(_Base):
    """A6a: kılavuz "?" düğmesinde; boş ağaçta soluk yönerge."""

    def test_guide_button_and_empty_label(self):
        self.show()
        self.assertIn("Ctrl+D", self.w.recipe_help.toolTip())
        self.assertEqual(self.w.recipe_help.accessibleName(), "Reçete kılavuzu")
        with mock.patch("gui.main_window.QToolTip.showText") as tip:
            self.w.recipe_help.click()
        self.assertEqual(tip.call_count, 1)
        self.assertTrue(self.w.recipe_empty.isVisible())
        text = self.w.recipe_empty.text()
        self.assertIn("+\u00a0ile adım ekleyin.", text)
        # iki cümle iki satırda; '+ = alt adım' bölünmez boşluklarla tek parça
        self.assertEqual(text.count("\n"), 1)
        self.assertIn("+\u00a0=\u00a0alt\u00a0adım", text)
        # "?" ve Yenile bölümün üst satırında (UX planı: "Reçete [Yenile] [?]")
        self.assertLess(self.w.recipe_help.mapTo(self.w.recipe_box, self.w.recipe_help.rect().topLeft()).y(),
                        self.w.recipe_tree.mapTo(self.w.recipe_box, self.w.recipe_tree.rect().topLeft()).y())
        self.assertLess(self.w.recipe_run.mapTo(self.w.recipe_box, self.w.recipe_run.rect().topLeft()).y(),
                        self.w.recipe_tree.mapTo(self.w.recipe_box, self.w.recipe_tree.rect().topLeft()).y())
        self.add("ROT13")
        self.assertFalse(self.w.recipe_empty.isVisible())
        self.w._recipe_clear()
        self.assertTrue(self.w.recipe_empty.isVisible())


class PickerTest(_Base):
    """A6a: FoldCompleter; "vig" + Enter Vigenère ekler; "zzz" eklemez, liste ve çerçeve."""

    def test_completer_is_fold_completer_with_combo_names(self):
        from gui.tool_list import FoldCompleter
        comp = self.w.recipe_pick.completer()
        self.assertIsInstance(comp, FoldCompleter)
        combo = [self.w.recipe_pick.itemText(i) for i in range(self.w.recipe_pick.count())]
        self.assertEqual(comp.names(), combo)
        self.assertIn("Sütun transpozisyonu", comp.matches("sutun"))
        self.assertIn("Vigenère", comp.matches("vigenere"))

    def test_vig_enter_adds_vigenere(self):
        self.show()
        le = self.w.recipe_pick.lineEdit()
        le.setFocus()
        QTest.keyClicks(le, "vig")
        _env.pump(20)
        QTest.keyClick(le, Qt.Key_Return)
        _env.pump(20)
        self.w.recipe_pick.completer().popup().hide()
        self.assertEqual(self.names(), ["Vigenère"])
        self.assertFalse(self.w.pick_error_frame.isVisible())

    def test_enter_adds_under_the_target(self):
        root = self.add("ROT13")
        self.assertIs(self.w.recipe_target, root)
        self.w.recipe_pick.setEditText("atbash")
        self.w._on_pick_return()
        self.assertEqual([c["op"].name for c in root["children"]], ["Atbash"])

    def test_zzz_enter_adds_nothing_and_shows_list_and_frame(self):
        from gui import theme
        self.show()
        le = self.w.recipe_pick.lineEdit()
        le.setFocus()
        pick = self.w.recipe_pick
        geo = (pick.height(), pick.sizeHint().height(), self.w.recipe_tree.y())
        QTest.keyClicks(le, "zzz")
        QTest.keyClick(le, Qt.Key_Return)
        _env.pump(20)
        try:
            self.assertEqual(self.w.recipe, [])
            frame = self.w.pick_error_frame
            self.assertTrue(frame.isVisible())
            self.assertIn(theme.css("err"), frame.styleSheet())
            self.assertEqual(frame.geometry(), pick.rect())
            # çerçeve seçicinin biçemini / yüksekliğini değiştirmez: altındaki satırlar zıplamaz
            self.assertEqual(pick.styleSheet(), "")
            self.assertEqual((pick.height(), pick.sizeHint().height(), self.w.recipe_tree.y()), geo)
            self.assertTrue(frame.testAttribute(Qt.WA_TransparentForMouseEvents))
            self.assertTrue(self.w.recipe_pick.view().isVisible(), "liste açılır")
            self.assertIn("araç yok", self.msg())
        finally:
            self.w.recipe_pick.hidePopup()
            _env.pump(10)
        QTest.keyClick(le, Qt.Key_Backspace)        # yazmaya başlayınca çerçeve kalkar
        self.assertFalse(self.w.pick_error_frame.isVisible())

    def test_ambiguous_shows_matches(self):
        self.w.recipe_pick.setEditText("ikili")
        with mock.patch.object(self.w.recipe_pick.completer(), "complete") as comp:
            self.w._on_pick_return()
        self.assertEqual(comp.call_count, 1)
        self.assertEqual(self.w.recipe, [])
        self.assertIn("birden çok", self.msg())


# ============================================================== Aşama 6b
class EditActionsTest(_Base):
    """A6b: düzenleme eylemleri saf işlevler üzerinden; her eylem geri alınabilir."""

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText("Hello")
        self.root = self.add("ROT13")
        self.mid = self.add("Atbash", self.root)
        self.leaf1 = self.add("Base64", self.mid)
        self.leaf2 = self.add("ROT13", self.mid)
        self.select_node(self.mid)

    def roundtrip(self, action, label=None):
        """serileştir → eylem → geri al → serileştir eşit; yinele eylemin sonucunu verir."""
        before = self.ser()
        action()
        _env.pump(20)
        after = self.ser()
        self.assertNotEqual(after, before, "eylem reçeteyi değiştirmeli")
        if label:
            self.assertEqual(self.w.act_undo.text(), f"Geri al: {label}")
        self.w._recipe_undo()
        _env.pump(20)
        self.assertEqual(self.ser(), before)
        self.w._recipe_redo()
        _env.pump(20)
        self.assertEqual(self.ser(), after)
        self.w._recipe_undo()
        _env.pump(20)
        self.assertEqual(self.ser(), before)

    def test_delete_only_reparents_children(self):
        self.w.act_step_del.trigger()
        _env.pump(20)
        self.assertEqual([c["op"].name for c in self.root["children"]], ["Base64", "ROT13"])
        for c in self.root["children"]:
            self.assertIs(c["parent"], self.root)
        self.assertIsNone(self.w.current_step)

    def test_duplicate_values_equal_but_separate(self):
        self.w.act_step_dup.trigger()
        _env.pump(20)
        sibs = self.root["children"]
        self.assertEqual([c["op"].name for c in sibs], ["Atbash", "Atbash"])
        cp = sibs[1]
        self.assertEqual(cp["values"], self.mid["values"])
        self.assertIsNot(cp["values"], self.mid["values"])
        self.assertEqual(cp["children"], [], "yalnız adım çoğaltılır")
        self.assertIs(self.w.current_step, cp)

    def test_every_action_roundtrips(self):
        w = self.w
        cases = [
            ("çoğalt", lambda: w.act_step_dup.trigger(), "«Atbash» çoğaltıldı"),
            ("dalıyla çoğalt", lambda: w.act_step_dup_branch.trigger(), "«Atbash» çoğaltıldı"),
            ("araya ekle", lambda: (w.recipe_pick.setEditText("Base32"),
                                    w.act_step_insert.trigger()), "«Base32» araya eklendi"),
            ("yalnız adımı sil", lambda: w.act_step_del.trigger(), "«Atbash» silindi"),
            ("dalıyla sil", lambda: w._step_remove(), "«Atbash» dalıyla silindi"),
            ("taşı", lambda: (self.select_node(w._node_at([0, 0, 1])),
                              w.act_step_up.trigger()),
             "«ROT13» taşındı"),
            ("devre dışı", lambda: w.act_step_disable.trigger(), "«Atbash» devre dışı bırakıldı"),
            ("ekle", lambda: w._add_to_recipe("MD5"), "«MD5» eklendi"),
            ("boşalt", lambda: w._recipe_clear(), "Reçete boşaltıldı"),
        ]
        for name, action, label in cases:
            with self.subTest(eylem=name):
                self.select_node(w._node_at([0, 0]))
                self.roundtrip(action, label)

    def test_shift_del_asks_and_undo_brings_branch_back(self):
        self.select_node(self.mid)
        before = self.ser()
        with self.ask(QMessageBox.Yes) as q:
            self.w.act_step_del_branch.trigger()
        self.assertEqual(q.call_count, 1)
        self.assertEqual(self.root["children"], [])
        self.w._recipe_undo()
        self.assertEqual(self.ser(), before)

    def test_clear_asks_and_is_undoable(self):
        before = self.ser()
        with self.ask(QMessageBox.Yes) as q:
            self.w.recipe_clear.click()
        self.assertEqual(q.call_count, 1)
        self.assertIn("Ctrl+Z", q.call_args.args[2])
        self.assertEqual(self.w.recipe, [])
        self.w._recipe_undo()
        self.assertEqual(self.ser(), before)

    def test_param_typing_is_one_record_within_600ms(self):
        root = self.root
        self.select_node(self.leaf1)
        n = len(self.w._undo)
        before = self.ser()
        self.field("urlsafe").setChecked(True)
        self.field("urlsafe").setChecked(False)
        self.field("urlsafe").setChecked(True)
        _env.pump(20)
        self.assertEqual(len(self.w._undo), n + 1, "art arda yazım tek kayıt")
        self.assertEqual(self.w.act_undo.text(), "Geri al: «Base64» parametreleri")
        self.w._param_undo_timer.timeout.emit()      # 600 ms doldu
        self.field("urlsafe").setChecked(False)
        _env.pump(20)
        self.assertEqual(len(self.w._undo), n + 2, "600 ms sonra yeni kayıt")
        self.w._recipe_undo()
        self.w._recipe_undo()
        self.assertEqual(self.ser(), before)
        self.assertIs(self.w._node_at([0]), self.w.recipe[0])
        self.assertIsNot(self.w.recipe[0], root, "geri alma ağacı yeniden kurar")

    def test_undo_restores_selection_by_path(self):
        self.select_node(self.leaf2)
        self.w.act_step_dup.trigger()
        _env.pump(20)
        self.w._recipe_undo()
        _env.pump(20)
        self.assertEqual(self.w._node_path(self.w.current_step), [0, 0, 1])
        self.assertEqual(self.w.current_step["op"].name, "ROT13")

    def test_undo_actions_disabled_when_empty_and_labelled(self):
        self.w._undo.clear()
        self.w._refresh_undo_actions()
        self.assertFalse(self.w.act_undo.isEnabled())
        self.assertEqual(self.w.act_undo.text(), "Geri al")
        self.assertFalse(self.w.act_redo.isEnabled())
        self.w._add_to_recipe("Beaufort")
        self.select_node(self.w.recipe_target)
        self.w.act_step_del.trigger()
        self.assertEqual(self.w.act_undo.text(), "Geri al: «Beaufort» silindi")
        self.assertIn("Ctrl+Z", self.w.act_undo.toolTip())

    def test_undo_limit_is_50(self):
        for _ in range(60):
            self.w._record("x")
        self.assertEqual(len(self.w._undo), 50)

    def test_records_share_the_source_text_and_stay_small(self):
        big = "Q" * 1_000_000
        self.w._recipe_clear()
        self.w.recipe_src = big
        tracemalloc.start()
        try:
            base = tracemalloc.take_snapshot()
            for i in range(50):
                self.w._record(f"k{i}", with_src=(i % 2 == 0))
            grown = sum(s.size_diff for s in
                        tracemalloc.take_snapshot().compare_to(base, "filename"))
        finally:
            tracemalloc.stop()
        self.assertLessEqual(grown, 2_000_000, f"50 kayıt {grown} bayt")
        snaps = [snap for _label, snap in self.w._undo._undo]
        self.assertTrue(all(s[1] is big for s in snaps if s[1] is not None),
                        "kaynak metin kopyalanmaz (aynı nesne)")

    def test_insert_needs_a_tool_and_rejects_report(self):
        self.w.recipe_pick.setEditText("")
        n = len(self.names())
        self.w.act_step_insert.trigger()
        self.assertEqual(len(self.names()), n)
        self.w.recipe_pick.setEditText("★ Otomatik analiz (Magic)")
        self.w.act_step_insert.trigger()
        self.assertEqual(len(self.names()), n)
        self.assertIn("Rapor zincirlenmez", self.msg())

    def test_context_menu_has_the_edit_actions(self):
        menus = []
        pos = self.w.recipe_tree.visualItemRect(self.item(self.mid)).center()
        with mock.patch.object(self.w, "_exec_menu", lambda m, p: menus.append(m)):
            self.w._recipe_menu(pos)
        acts = menus[0].actions()
        for a in (self.w.act_step_dup, self.w.act_step_insert, self.w.act_step_disable,
                  self.w.act_step_del, self.w.act_step_del_branch, self.w.act_step_up,
                  self.w.act_branch_keys, self.w.act_cmp_siblings, self.w.act_cmp_leaves):
            self.assertIn(a, acts, a.text())
        menu = self.w.recipe_main_menu.actions()
        for a in (self.w.act_undo, self.w.act_redo, self.w.act_step_dup, self.w.act_step_insert,
                  self.w.act_step_del_branch, self.w.act_branch_keys, self.w.act_cmp_leaves):
            self.assertIn(a, menu, a.text())


class AddRuleTest(_Base):
    """A6b: `+` ile eklenen araç o an açıksa ekrandaki parametreleri, değilse son
    parametrelerini ('toolParams') alır."""

    def test_open_tool_gives_screen_values(self):
        self.w.input.setPlainText(TEXT)
        self.w._select_tool_by_name("Vigenère")
        self.field("key").setText("LEMON")
        _env.pump(20)
        self.w._plus.add_requested.emit("Vigenère")
        _env.pump(20)
        self.assertEqual(self.w.recipe[0]["values"]["key"], "LEMON")

    def test_other_tool_gives_remembered_values(self):
        self.w.input.setPlainText(TEXT)
        self.w._select_tool_by_name("Vigenère")
        self.field("key").setText("ORANGE")
        _env.pump(20)
        self.w._select_tool_by_name("ROT13")
        self.w._plus.add_requested.emit("Vigenère")
        _env.pump(20)
        self.assertEqual(self.w.recipe[0]["values"]["key"], "ORANGE")

    def test_report_step_takes_no_children(self):
        self.w.input.setPlainText(B64)
        magic = self.add("★ Otomatik analiz (Magic)")
        self.assertIs(self.w.recipe_target, magic)
        self.w._add_to_recipe("ROT13")
        self.assertEqual(magic["children"], [])
        self.assertEqual(self.msg(), "Rapor zincirlenmez — bir adayı seçip Reçete olarak açın")


# ============================================================== Aşama 6c
class RecipePositionTest(_Base):
    """A6c: Altta / Yanda / Ayrı pencere; kalıcı; ayrı pencere kapanınca sol sütuna döner."""

    def test_menu_and_default(self):
        texts = [a.text() for a in self.w.recipe_pos_menu.actions()]
        self.assertEqual(texts, ["Altta", "Yanda", "Ayrı pencere"])
        self.assertTrue(self.w.recipe_pos_actions["bottom"].isChecked())
        self.assertEqual(self.w.left_split.orientation(), Qt.Vertical)

    def test_side_layout_and_persistence(self):
        self.show()
        self.w.recipe_pos_actions["side"].trigger()
        _env.pump(20)
        self.assertEqual(self.w.left_split.orientation(), Qt.Horizontal)
        self.assertEqual(self.w.left_split.widget(1), self.w.recipe_box)
        self.assertGreater(self.w.recipe_tree.height(), self.w.tree.height() * 0.8)
        _env.close_window(self.w)
        st = self.w._settings()
        self.assertEqual(st.value("recipePos"), "side")
        self.w = _env.make_window(fresh=False)
        _env.pump(50)
        self.assertEqual(self.w.left_split.orientation(), Qt.Horizontal)
        self.assertTrue(self.w.recipe_pos_actions["side"].isChecked())
        self.w.act_reset_layout.trigger()
        self.assertEqual(self.w.left_split.orientation(), Qt.Vertical)
        self.assertTrue(self.w.recipe_pos_actions["bottom"].isChecked())

    def test_window_detach_close_returns_and_selection_works(self):
        self.show()
        self.w.input.setPlainText("Hello")
        root = self.add("ROT13")
        child = self.add("Atbash", root)
        self.w.recipe_pos_actions["window"].trigger()
        _env.pump(30)
        box = self.w.recipe_box
        self.assertTrue(box.isWindow())
        self.assertEqual(self.w.left_split.count(), 1)
        self.select_node(root)
        self.assertIs(self.w.current_step, root)
        box.close()                                 # kapatınca sol sütuna döner
        _env.pump(30)
        self.assertFalse(box.isWindow())
        self.assertIs(self.w.left_split.widget(1), box)
        self.assertTrue(self.w.recipe_pos_actions["bottom"].isChecked())
        self.select_node(child)
        self.assertIs(self.w.current_step, child)
        self.assertEqual(self.w.output.toPlainText(), child["result"])

    def test_window_position_is_restored_and_main_close_cleans_up(self):
        self.show()
        self.w.recipe_pos_actions["window"].trigger()
        _env.pump(20)
        _env.close_window(self.w)                   # ayrı pencere kalmaz
        self.assertEqual(self.w._settings().value("recipePos"), "window")
        self.assertIsNotNone(self.w._settings().value("recipeWin"))
        self.w = _env.make_window(fresh=False)
        _env.pump(50)
        self.assertTrue(self.w.recipe_box.isWindow())
        self.w.recipe_pos_actions["bottom"].trigger()
        self.assertFalse(self.w.recipe_box.isWindow())

    def _set_bottom_ratios(self):
        w = self.w
        w.resize(1600, 1000)
        self.show()
        w.main_split.setSizes([520, 830])
        w.left_split.setSizes([205, 716])
        _env.pump(20)
        return w.main_split.sizes(), w.left_split.sizes()

    def test_bottom_ratios_survive_other_positions_and_are_saved(self):
        """"Altta"nın kullanıcı oranları Yanda / Ayrı pencere gidiş-dönüşünde ve kapanışta
        korunur; varsayılanı yalnız "Yerleşimi sıfırla" verir."""
        main, left = self._set_bottom_ratios()
        for other in ("side", "window"):
            with self.subTest(other=other):
                self.w.recipe_pos_actions[other].trigger()
                _env.pump(30)
                self.w.recipe_pos_actions["bottom"].trigger()
                _env.pump(30)
                self.assertEqual(self.w.main_split.sizes(), main)
                self.assertEqual(self.w.left_split.sizes(), left)
        # Yanda iken kapatılır: 'mainSplit' / 'leftSplit' Altta oranlarını taşır
        self.w.recipe_pos_actions["side"].trigger()
        _env.pump(30)
        _env.close_window(self.w)
        self.w = _env.make_window(fresh=False)
        self.w.resize(1600, 1000)
        self.show()
        self.assertTrue(self.w.recipe_pos_actions["side"].isChecked())
        self.w.recipe_pos_actions["bottom"].trigger()
        _env.pump(30)
        self.assertEqual(self.w.main_split.sizes(), main)
        self.assertEqual(self.w.left_split.sizes(), left)
        self.w.act_reset_layout.trigger()
        _env.pump(20)
        self.assertEqual(self.w.main_split.sizes()[0], self.w._LEFT_W)

    def test_window_mode_uses_bottom_left_width_not_side_width(self):
        """Yanda → Ayrı pencere: sol sütunda yalnız araç listesi var; Yanda'nın geniş sütunu
        değil "Altta" genişliği kalır (yeniden açılışta da)."""
        main, _left = self._set_bottom_ratios()
        self.w.recipe_pos_actions["side"].trigger()
        _env.pump(30)
        self.assertGreater(self.w.main_split.sizes()[0], main[0])
        self.w.recipe_pos_actions["window"].trigger()
        _env.pump(30)
        self.assertEqual(self.w.main_split.sizes()[0], main[0])
        _env.close_window(self.w)
        self.w = _env.make_window(fresh=False)
        self.w.resize(1600, 1000)
        self.show()
        self.assertTrue(self.w.recipe_box.isWindow())
        self.assertEqual(self.w.main_split.sizes()[0], main[0])

    def test_window_mode_disables_collapse_and_ctrl_k_searches(self):
        """Ayrı pencere kipinde F7'nin daraltacağı reçete sol sütunda yok: eylem kapalı ve
        işaretsiz; Ctrl+K "Hızlı ekle" yerine görünen arama kutusuna gider."""
        self.show()
        self.w.recipe_pos_actions["window"].trigger()
        _env.pump(30)
        act = self.w.act_collapse_tools
        self.assertFalse(act.isEnabled())
        act.trigger()
        self.assertFalse(act.isChecked())
        self.w.act_collapse_tools.setChecked(True)          # programatik işaret de eşitlenir
        self.assertFalse(act.isChecked())
        self.w.activateWindow()
        with mock.patch.object(self.w, "_open_quick_add") as quick:
            self.w._focus_tool_search()
        quick.assert_not_called()
        _env.pump(20)
        self.assertIs(QApplication.focusWidget(), self.w.search)
        self.w.recipe_pos_actions["bottom"].trigger()
        _env.pump(20)
        self.assertTrue(act.isEnabled())


# ============================================================== Aşama 7
class ToolListTest(_Base):
    """A7: Favoriler | Tümü; arama Tümü'nde; favori ağacı kurmadan; `+` çizilir; satır 24 px."""

    def visible(self):
        out = []
        for it in self.w._tool_items():
            if it.data(0, Qt.UserRole) and not it.isHidden() and \
                    (it.parent() is None or not it.parent().isHidden()):
                out.append(it.data(0, Qt.UserRole))
        return out

    def test_view_switch_counts_and_persistence(self):
        vs = self.w.view_switch
        total = len(self.w.registry.all())
        favs = [n for n in self.w.favorites if self.w.registry.get(n) is not None]
        self.assertEqual(vs.all_btn.text(), f"Tümü ({total})")
        self.assertEqual(vs.fav_btn.text(), f"Favoriler ({len(favs)})")
        self.assertEqual(self.w.tree.topLevelItemCount(), len(favs))
        vs.all_btn.click()
        self.assertEqual(self.w.tree.topLevelItemCount(), len(self.w.registry.categories()))
        _env.close_window(self.w)
        self.assertEqual(self.w._settings().value("toolView"), "all")
        self.w = _env.make_window(fresh=False)
        self.assertEqual(self.w.view_switch.view(), "all")

    def test_categories_not_expanded_unconditionally_and_state_is_kept(self):
        self.w.view_switch.set_view("all")
        tops = [self.w.tree.topLevelItem(i) for i in range(self.w.tree.topLevelItemCount())]
        self.assertEqual(len(tops), 9)      # v1.40: Kripto para (Bitcoin) kategorisi eklendi
        self.assertFalse(any(t.isExpanded() for t in tops), "ilk açılışta hepsi kapalı")
        tops[1].setExpanded(True)
        name = tops[1].text(0)
        cats = {t.text(0) for t in tops}
        _env.close_window(self.w)
        self.assertEqual(set(json.loads(self.w._settings().value("collapsedCats"))),
                         cats - {name})
        self.w = _env.make_window(fresh=False)
        self.w.view_switch.set_view("all")
        exp = [self.w.tree.topLevelItem(i).text(0) for i in range(self.w.tree.topLevelItemCount())
               if self.w.tree.topLevelItem(i).isExpanded()]
        self.assertEqual(exp, [name])

    def test_search_switches_to_all_and_vigen_is_one_row(self):
        self.w.search.setText("vigen")
        self.assertEqual(self.w.view_switch.view(), "all")
        self.assertEqual(self.visible(), ["Vigenère"])
        self.w.search.setText("")
        self.assertEqual(self.w.view_switch.view(), "favorites")

    def test_select_tool_by_name_finds_top_level_and_non_favorites(self):
        self.w.input.setPlainText(TEXT)
        self.w._select_tool_by_name("Vigenère")              # Favoriler: üst düzey satır
        cur = self.w.tree.currentItem()
        self.assertIsNone(cur.parent())
        self.assertEqual(cur.data(0, Qt.UserRole), "Vigenère")
        self.w._select_tool_by_name("ROT47")                 # favori değil: görünüm aynı
        self.assertEqual(self.w.current_op.name, "ROT47")
        self.assertEqual(self.w.view_switch.view(), "favorites")
        self.assertIsNone(self.w.tree.currentItem())

    def test_star_prefix_only_stripped_in_display(self):
        it = self.w._find_tool_item("★ Otomatik analiz (Magic)")
        self.assertEqual(it.text(0), "Otomatik analiz (Magic)")
        self.assertEqual(it.data(0, Qt.UserRole), "★ Otomatik analiz (Magic)")

    def test_favorite_star_in_all_view(self):
        from gui.tool_list import FAVORITE_ROLE
        self.w.view_switch.set_view("all")
        self.assertTrue(self.w._find_tool_item("Vigenère").data(0, FAVORITE_ROLE))
        self.assertFalse(self.w._find_tool_item("ROT47").data(0, FAVORITE_ROLE))

    def test_favorite_toggle_keeps_scroll_and_does_not_rebuild(self):
        self.show()
        self.w.resize(1000, 650)
        _env.pump(30)
        self.w.view_switch.set_view("all")
        for i in range(self.w.tree.topLevelItemCount()):
            self.w.tree.topLevelItem(i).setExpanded(True)
        _env.pump(20)
        bar = self.w.tree.verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        bar.setValue(bar.maximum() // 2)
        v = bar.value()
        first = self.w.tree.topLevelItem(0)
        with mock.patch.object(self.w, "_populate_tree") as pop:
            self.w._set_favorite("ROT47", True)
        self.assertEqual(pop.call_count, 0, "ağaç baştan kurulmaz")
        self.assertEqual(bar.value(), v)
        self.assertIs(self.w.tree.topLevelItem(0), first)
        self.w._set_favorite("ROT47", False)
        self.assertEqual(bar.value(), v)

    def test_no_push_buttons_and_24px_rows(self):
        self.show()
        self.assertEqual(self.w.tree.findChildren(QPushButton), [])
        it = self.w.tree.topLevelItem(0)
        self.assertEqual(self.w.tree.visualItemRect(it).height(), 24)

    def test_plus_click_adds_without_changing_selection(self):
        self.show()
        self.w.input.setPlainText(TEXT)
        self.w._select_tool_by_name("Vigenère")
        sel = []
        self.w.tree.currentItemChanged.connect(lambda *a: sel.append(a))
        it = self.w._find_tool_item("Beaufort")
        rect = self.w.tree.visualRect(self.w.tree.indexFromItem(it, 1))
        center = self.w._plus.button_rect(rect).center()
        QTest.mouseClick(self.w.tree.viewport(), Qt.LeftButton, Qt.NoModifier, center)
        _env.pump(20)
        self.assertEqual(self.names(), ["Beaufort"])
        self.assertEqual(sel, [], "`+` seçimi değiştirmez")
        self.assertEqual(self.w._plus.tip, "«Beaufort» altına ekle")


class ToolKeyboardTest(_Base):
    """A7: arama kutusunda Enter / Shift+Enter / Aşağı / Esc; listede Enter / Insert."""

    def test_search_keys(self):
        self.show()
        s = self.w.search
        s.setFocus()
        QTest.keyClicks(s, "atbas")
        QTest.keyClick(s, Qt.Key_Return)
        _env.pump(20)
        self.assertEqual(self.w.current_op.name, "Atbash")
        self.assertIs(QApplication.focusWidget(), self.w.input)
        s.setFocus()
        QTest.keyClick(s, Qt.Key_Return, Qt.ShiftModifier)
        _env.pump(20)
        self.assertEqual(self.names(), ["Atbash"])
        s.setFocus()
        QTest.keyClick(s, Qt.Key_Down)
        _env.pump(10)
        self.assertIs(QApplication.focusWidget(), self.w.tree)
        s.setFocus()
        QTest.keyClick(s, Qt.Key_Escape)
        _env.pump(10)
        self.assertEqual(s.text(), "")

    def test_tree_enter_and_insert(self):
        self.show()
        self.w.input.setPlainText(TEXT)
        it = self.w._find_tool_item("Beaufort")
        self.w.tree.setFocus()
        self.w.tree.blockSignals(True)
        self.w.tree.setCurrentItem(it)
        self.w.tree.blockSignals(False)
        QTest.keyClick(self.w.tree, Qt.Key_Return)
        _env.pump(20)
        self.assertEqual(self.w.current_op.name, "Beaufort")
        self.assertIs(QApplication.focusWidget(), self.w.input)
        self.w.tree.setFocus()
        QTest.keyClick(self.w.tree, Qt.Key_Insert)
        _env.pump(20)
        self.assertEqual(self.names(), ["Beaufort"])


class QuickAddTest(_Base):
    """A7: araç listesi daraltılmışken Ctrl+K hızlı ekle penceresini açar."""

    def test_ctrl_k_opens_quick_add_when_collapsed(self):
        self.show()
        self.w.act_collapse_tools.setChecked(True)
        self.w.act_find_tool.trigger()
        _env.pump(20)
        qa = self.w._quick_add
        try:
            self.assertIsNotNone(qa)
            self.assertTrue(qa.isVisible())
            self.assertTrue(self.w.act_collapse_tools.isChecked(), "liste daraltılmış kalır")
            self.assertIn("Vigenère", qa.visible_names())
        finally:
            qa.close()
            _env.pump(10)
        self.w.input.setPlainText(TEXT)
        qa.open_requested.emit("Beaufort")
        self.assertEqual(self.w.current_op.name, "Beaufort")
        qa.add_requested.emit("Atbash")
        self.assertEqual(self.names(), ["Atbash"])

    def test_ctrl_k_focuses_search_when_list_is_open(self):
        self.show()
        self.w.act_find_tool.trigger()
        _env.pump(10)
        self.assertIs(QApplication.focusWidget(), self.w.search)
        self.assertIsNone(self.w._quick_add)


# ============================================================== Aşama 8
class BruteWindowTest(_Base):
    """A8: Tam Brute-Force ebeveynsiz, kendiliğinden başlar; sinyaller gösterilmeden bağlanır;
    tekrar basmada etkinlik varsa onay; ana pencere kapanınca kapanır."""

    def setUp(self):
        super().setUp()
        from gui.brute import BruteForceDialog
        p = mock.patch.object(BruteForceDialog, "_start_run", autospec=True)
        self.start = p.start()
        self.addCleanup(p.stop)
        self.w.input.setPlainText(B64)

    def test_open_connect_and_reopen(self):
        from gui.brute import BruteForceDialog
        from gui.tool_window import signal_connected
        self.w.pinboard.add_item("LEMON")
        at_show = {}
        real_show = BruteForceDialog.show

        def spy_show(dlg):                  # bağlantılar pencere GÖSTERİLİRKEN hazır olmalı
            for sig in ("send_to_input", "pin_requested", "open_as_recipe"):
                at_show[sig] = signal_connected(dlg, sig)
            return real_show(dlg)

        with mock.patch.object(BruteForceDialog, "show", spy_show):
            self.w._run_brute()
        self.assertEqual(at_show, {"send_to_input": True, "pin_requested": True,
                                   "open_as_recipe": True})
        dlg = self.w._brute_dlg
        self.assertEqual(self.start.call_count, 0, "v1.37.1: açılınca başlamaz")
        self.assertIsNone(dlg.parent())
        for sig in ("send_to_input", "pin_requested", "open_as_recipe"):
            self.assertTrue(signal_connected(dlg, sig), sig)
        self.assertEqual(dlg._keys, ["", "LEMON"])
        # tekrar basma: etkinlik varsa sorar; Hayır → aynı pencere
        with mock.patch.object(type(dlg), "has_activity", return_value=True), \
                self.ask(QMessageBox.No) as q:
            self.w._run_brute()
        self.assertEqual(q.call_count, 1)
        self.assertIs(self.w._brute_dlg, dlg)
        with mock.patch.object(type(dlg), "has_activity", return_value=True), \
                self.ask(QMessageBox.Yes):
            self.w._run_brute()
        self.assertIsNot(self.w._brute_dlg, dlg)
        new = self.w._brute_dlg
        live = self.w._live
        self.w.close()
        _env.pump(20)
        self.assertIsNone(live(new), "ana pencere kapanınca kapanır (silinir)")

    def test_signals_route_to_input_pinboard_and_recipe(self):
        self.w._run_brute()
        dlg = self.w._brute_dlg
        dlg.send_to_input.emit("Hello World")
        self.assertEqual(self.w.input.toPlainText(), "Hello World")
        dlg.pin_requested.emit("Hello World", "Base64 zinciri")
        it = self.w.pinboard.find_item("Hello World")
        self.assertEqual(it.note.toPlainText(), "Base64 zinciri")
        self.w._recipe_clear()
        dlg.open_as_recipe.emit([("Base64", "—", "Hello World",
                                  {"op": "Base64", "values": {"direction": "Decode"}})], B64)
        self.assertEqual(self.names(), ["Base64"])
        dlg.close()


class RichOutputActionsTest(_Base):
    """A8: zengin görünümde Çıktı şeridi eylemleri yalnız seçili adaya uygulanır."""

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText(B64)
        self.w._select_tool_by_name("★ Otomatik analiz (Magic)")
        _env.pump(20)
        self.assertTrue(self.w._rich_output())

    def pick(self, i=0):
        self.w.output._select(self.w.output._rows[i])
        _env.pump(5)
        return self.w.output.selected_candidate()

    def test_disabled_without_selection_then_acts_on_candidate(self):
        w = self.w
        for a in (w.act_swap, w.act_pin_out, w.act_copy):
            self.assertFalse(a.isEnabled(), a.text())
            self.assertEqual(a.toolTip(), "Önce bir aday seçin")
        cand = self.pick()
        for a in (w.act_swap, w.act_pin_out, w.act_copy):
            self.assertTrue(a.isEnabled(), a.text())
            self.assertNotEqual(a.toolTip(), "Önce bir aday seçin")
        self.assertEqual(w.act_copy.text(), "Adayı kopyala")
        clip = mock.Mock()
        with mock.patch.object(QApplication, "clipboard", return_value=clip):
            w.act_copy.trigger()
        clip.setText.assert_called_once_with(cand["result"])
        w.act_pin_out.trigger()
        item = w.pinboard.find_item(cand["result"])
        self.assertEqual(item.note.toPlainText(), f"{cand['chain']} zinciri")
        w.act_swap.trigger()                        # aday → girdi ≤ 2 tık
        self.assertEqual(w.input.toPlainText(), cand["result"])

    def test_open_as_recipe_from_candidate_uses_candidate_input(self):
        cand = self.pick()
        self.w.output.open_as_recipe.emit(cand["steps"], cand["input"])
        _env.pump(20)
        leaf = self.w.current_step
        self.assertEqual(leaf["result"], cand["result"])
        self.assertEqual(self.w.recipe_src, cand["input"])


class BinaryCandidatesTest(_Base):
    """A8: İkili dizi otomatik modu adayları [Uygula]'lı; uygulayınca Mod = Manuel ve çıktı
    adayın tam metni; aday metinlerinde '…' yok."""

    def test_apply_candidate(self):
        bits = "0100100001101001" * 3                 # "HiHiHi"
        self.w.input.setPlainText(bits)
        self.w._select_tool_by_name("İkili dizi → metin (çok yönlü)")
        _env.pump(20)
        out = self.w.output
        self.assertTrue(self.w._rich_output())
        self.assertNotIn("…", out.toPlainText())
        op = self.w.current_op
        cands = op.candidates(bits, self.w.params.values())
        self.assertEqual(len(out._rows), len(cands), "TÜM adaylar")
        target = next(c for c in cands if c[2] == "HiHiHi")
        out.apply_requested.emit(target[3])
        _env.pump(20)
        self.assertEqual(self.w.params.values()["mode"], "Manuel")
        self.assertEqual(out.toPlainText(), "HiHiHi")
        self.assertFalse(self.w._rich_output())


class OpenAsRecipeTest(_Base):
    """A8: "Reçete olarak aç": Base64 adayı gerçek Base64 adımı; eşleşmeyen adım "Sabit metin";
    son sonuç adayın metni; tek geri alma kaydı; reçete kaynağı aday girdisi."""

    def test_base64_candidate_becomes_real_step(self):
        op = self.w.registry.get("★ Otomatik analiz (Magic)")
        st = op.rich(B64, self.w._default_values(op))
        steps = next(s for _sc, s in st["ranked"] if s[0][0] == "Base64")
        self.w._open_as_recipe(steps, st["input"])
        _env.pump(20)
        self.assertEqual(self.names()[0], "Base64")
        self.assertEqual(self.w.recipe[0]["values"]["direction"], "Decode")
        self.assertEqual(self.w.recipe_src, st["input"])
        self.assertEqual(self.w.current_step["result"], steps[-1][2])
        self.assertEqual(self.w.output.toPlainText(), "Hello World")

    def test_unmatched_step_becomes_constant_and_one_undo(self):
        self.w.input.setPlainText("önceki")
        self.add("ROT13")
        before = self.ser()
        src_before = self.w.recipe_src
        steps = [("Base64", "Decode", "Hello World",
                  {"op": "Base64", "values": {"direction": "Decode"}}),
                 ("Gizemli çözücü", "—", "sonuç metni"),
                 ("Caesar / ROT-N", "7", "Ebiil")]          # kayıtsız: 26 kaydırma denenir
        with self.ask(QMessageBox.Yes):
            self.w._open_as_recipe(steps, B64)
        _env.pump(20)
        self.assertEqual(self.names(), ["Base64", "Sabit metin", "Sabit metin"])
        # varsayılandan (3) farklı kaydırma: eşleşme 26 kaydırma aramasından gelmeli
        steps2 = steps[:2] + [("Caesar / ROT-N", "7", self.tool("Caesar / ROT-N",
                                                                "sonuç metni", shift=7))]
        self.w._recipe_undo()
        self.assertEqual(self.ser(), before, "tek geri alma kaydı")
        self.assertEqual(self.w.recipe_src, src_before)
        with self.ask(QMessageBox.Yes):
            self.w._open_as_recipe(steps2, B64)
        self.assertEqual(self.names(), ["Base64", "Sabit metin", "Caesar / ROT-N"])
        leaf = self.w.recipe[0]["children"][0]["children"][0]
        self.assertEqual(self.w._default_values(leaf["op"])["shift"], 3)
        self.assertEqual(leaf["values"]["shift"], 7)
        self.assertEqual(leaf["result"], steps2[-1][2])
        const = self.w.recipe[0]["children"][0]
        self.assertEqual(const["values"]["text"], "sonuç metni")

    def test_replacing_a_recipe_asks(self):
        self.add("ROT13")
        with self.ask(QMessageBox.No) as q:
            self.w._open_as_recipe([("Base64", "", "Hello World")], B64)
        self.assertEqual(q.call_count, 1)
        self.assertEqual(self.names(), ["ROT13"])


class FlowWindowTest(_Base):
    """A8: akış penceresinin eylemleri gösterilmeden bağlanır (düğmeler görünür)."""

    def test_flow_buttons_visible_and_wired(self):
        self.show()
        self.w._open_flow([("Base64", "—", "Hello World",
                            {"op": "Base64", "values": {"direction": "Decode"}})], B64)
        dlg = self.w._flow_dlg
        _env.pump(20)
        for b in (dlg.to_input_btn, dlg.pin_btn, dlg.recipe_btn):
            self.assertTrue(b.isVisible(), b.text())
        dlg.to_input_btn.click()
        self.assertEqual(self.w.input.toPlainText(), "Hello World")
        dlg.pin_btn.click()
        self.assertEqual(self.w.pinboard.find_item("Hello World").note.toPlainText(), "Base64")
        dlg.recipe_btn.click()
        self.assertEqual(self.names(), ["Base64"])
        dlg.close()


# ============================================================== Aşama 9
class PinboardIntegrationTest(_Base):
    """A9: köken notu, yinelemede vurgu, alana gönder, silmeyi geri al, sayaçlar."""

    def test_origin_notes(self):
        w = self.w
        w.input.setPlainText(TEXT)
        w._select_tool_by_name("Vigenère")
        self.field("key").setText("LEMON")
        _env.pump(20)
        w._pin_from(w.output)
        it = w.pinboard.find_item(w.output.toPlainText())
        self.assertEqual(it.note.toPlainText(), "Vigenère [Decode, key=LEMON] çıktısı")
        w._pin_from(w.input)
        self.assertEqual(w.pinboard.find_item(TEXT).note.toPlainText(), "Girdi")
        root = self.add("ROT13")
        child = self.add("Atbash", root)
        self.select_node(child)
        w._pin_from(w.output)
        self.assertEqual(w.pinboard.find_item(child["result"]).note.toPlainText(),
                         "Reçete: ROT13 › Atbash")

    def test_duplicate_is_highlighted_not_added(self):
        w = self.w
        w.input.setPlainText("aynı metin")
        w._pin_from(w.input)
        w._pin_from(w.input)
        self.assertEqual(w.pinboard.counts()[0], 1)
        self.assertTrue(w.pinboard.items[0].is_highlighted())
        self.assertIn("zaten var", self.msg())

    def test_send_to_field_runs_tool(self):
        w = self.w
        w.input.setPlainText(TEXT)
        w._select_tool_by_name("Vigenère")
        fields = w._text_fields()
        self.assertEqual([n for _l, n in fields], ["key"], "görünen metin parametreleri")
        w.pinboard.send_to_field.emit("key", "LEMON")
        _env.pump(20)
        self.assertEqual(self.field("key").text(), "LEMON")
        self.assertEqual(w.output.toPlainText(), self.tool("Vigenère", TEXT, key="LEMON"))

    def test_removed_item_can_be_restored_from_status_bar(self):
        w = self.w
        self.show()
        w.pinboard.add_item("LEMON", note="not")
        item = w.pinboard.items[0]
        w.pinboard.remove_item(item)
        _env.pump(10)
        self.assertTrue(w.pin_undo.isVisible())
        self.assertIn("Geri al", w.pin_undo.text())
        self.assertEqual(w._pin_undo_timer.interval(), 6000)
        w.pin_undo.linkActivated.emit("undo")
        self.assertFalse(w.pin_undo.isVisible())
        self.assertEqual(w.pinboard.all_texts(), ["LEMON"])
        self.assertEqual(w.pinboard.items[0].note.toPlainText(), "not")

    def test_counts_in_dock_title_and_status_bar(self):
        w = self.w
        w.pinboard.add_item("LEMON")
        w.pinboard.add_item("uzun bir not satırı değil", key=False)
        self.assertEqual(w.dock.windowTitle(), "📌 Pano · 2 madde · 1 anahtar adayı")
        self.assertEqual(w.pin_status.text(), "Pano: 2")
        self.assertEqual(w.dock.toggleViewAction().text(), "📌 Pano")

    def test_dock_title_fits_beside_its_buttons(self):
        """Dar Pano'da (iki basamaklı sayılar) başlık kesilmez: sığan en uzun biçim seçilir ve
        yüzdür / kapat düğmelerine değmez; genişleyince tam biçime döner. Tam sayılar durum
        çubuğundaki "Pano: N" ipucunda."""
        from PySide6.QtWidgets import QAbstractButton
        w = self.w
        w.resize(1280, 800)
        self.show()
        for i in range(15):
            w.pinboard.add_item(f"anahtar{i}")
        _env.pump(20)
        w.resizeDocks([w.dock], [240], Qt.Horizontal)
        _env.pump(50)
        title = w.dock.windowTitle()
        self.assertTrue(title.startswith("📌 Pano · 15"), title)
        self.assertNotEqual(title, "📌 Pano · 15 madde · 15 anahtar adayı")
        btn_x = min(b.x() for b in w.dock.findChildren(QAbstractButton)
                    if b.objectName().startswith("qt_dockwidget_") and b.isVisible())
        self.assertLess(w.dock.fontMetrics().horizontalAdvance(title), btn_x)
        self.assertIn("15 madde · 15 anahtar adayı", w.pin_status.toolTip())
        w.resizeDocks([w.dock], [520], Qt.Horizontal)
        _env.pump(50)
        self.assertEqual(w.dock.windowTitle(), "📌 Pano · 15 madde · 15 anahtar adayı")


class BranchAndCompareTest(_Base):
    """A9: anahtar adaylarıyla dallandır (3 → 3 kardeş, tek geri alma) ve karşılaştır."""

    def setUp(self):
        super().setUp()
        self.w.input.setPlainText(TEXT)
        self.node = self.add("Vigenère")
        self.leaf = self.add("ROT13", self.node)
        self.select_node(self.node)
        for k in ("LEMON", "ORANGE", "KIWI"):
            self.w.pinboard.add_item(k)

    def test_branch_three_keys_single_undo(self):
        before = self.ser()
        with mock.patch.object(self.w, "_pick_branch_keys",
                               side_effect=lambda keys: (list(keys), False)) as pick:
            self.w.act_branch_keys.trigger()
        self.assertEqual(pick.call_args.args[0], ["LEMON", "ORANGE", "KIWI"])
        sibs = self.w.recipe
        self.assertEqual([n["values"]["key"] for n in sibs[1:]], ["LEMON", "ORANGE", "KIWI"])
        self.assertTrue(all(n["key_linked"] is False for n in sibs[1:]))
        self.assertTrue(all(n["children"] == [] for n in sibs[1:]))
        self.w._recipe_undo()
        self.assertEqual(self.ser(), before)

    def test_branch_with_children_and_limit(self):
        for i in range(25):
            self.w.pinboard.add_item(f"KEY{i:02d}")
        with mock.patch.object(self.w, "_pick_branch_keys",
                               side_effect=lambda keys: (list(keys), True)):
            self.w.act_branch_keys.trigger()
        self.assertEqual(len(self.w.recipe), 1 + 20)
        self.assertTrue(all(len(n["children"]) == 1 for n in self.w.recipe))
        self.assertIn("atlandı", self.msg())

    def test_branch_dialog_buttons_are_turkish(self):
        from PySide6.QtWidgets import QDialogButtonBox
        dlg, lst, _branch = self.w._branch_keys_dialog(["LEMON", "ORANGE"])
        bb = dlg.findChild(QDialogButtonBox)
        self.assertEqual(bb.button(QDialogButtonBox.Ok).text(), "Dallandır")
        self.assertEqual(bb.button(QDialogButtonBox.Cancel).text(), "Vazgeç")
        self.assertEqual(lst.count(), 2)

    def test_branch_disabled_without_key_param(self):
        self.assertTrue(self.w.act_branch_keys.isEnabled())
        self.select_node(self.leaf)
        self.assertFalse(self.w.act_branch_keys.isEnabled())

    def test_compare_siblings_and_leaves(self):
        from gui.compare import CompareWindow
        with mock.patch.object(self.w, "_pick_branch_keys",
                               side_effect=lambda keys: (list(keys)[:2], True)):
            self.w.act_branch_keys.trigger()
        self.select_node(self.w.recipe[0])
        self.w.act_cmp_siblings.trigger()
        dlg = self.w._compare_dlg
        self.assertIsInstance(dlg, CompareWindow)
        self.assertEqual(dlg.tree.topLevelItemCount(), 3)
        rows = [dlg.row(dlg.tree.topLevelItem(i)) for i in range(3)]
        self.assertEqual([r["output"] for r in rows], [n["result"] for n in self.w.recipe])
        self.assertIn("key=ORANGE", rows[2]["params"])
        dlg.row_activated.emit(self.w.recipe[2])
        self.assertIs(self.w.current_step, self.w.recipe[2])
        self.w.act_cmp_leaves.trigger()
        self.assertEqual(dlg.tree.topLevelItemCount(), 1)
        self.assertEqual(dlg.row(dlg.tree.topLevelItem(0))["path"], "Vigenère › ROT13")
        dlg.close()


# ============================================================== Aşama 10
class PolishTest(_Base):
    """A10: Spiral penceresi ToolWindow; eş aralıklı yazı ve kalıcı boyut; terimler; tema;
    ikonlar."""

    def test_spiral_is_a_tool_window(self):
        from gui.tool_window import ToolWindow
        self.w.input.setPlainText("ABCDEFGHI")
        self.w._select_tool_by_name("Spiral kodlama")
        self.w._open_spiral_view()
        dlg = self.w._spiral_dlg
        self.assertIsInstance(dlg, ToolWindow)
        self.assertEqual(dlg.settings_key(), "dlg/spiral/geometry")
        dlg.close()
        _env.pump(20)

    def test_mono_fonts_and_zoom_persist(self):
        from gui import fonts
        w = self.w
        fam = fonts.mono_family()
        self.assertEqual(w.input.font().family(), fam)
        self.assertEqual(w.output.font().family(), fam)
        w.pinboard.add_item("LEMON")
        self.assertEqual(w.pinboard.items[0].snippet.font().family(), fam)
        pt = w.input.font().pointSizeF()
        w.act_font_in.trigger()
        w.act_font_in.trigger()
        self.assertEqual(w.input.font().pointSizeF(), pt + 2)
        self.assertEqual(w.output.font().pointSizeF(), pt + 2)
        self.assertEqual(w.pinboard.items[0].snippet.font().pointSizeF(), pt + 2)
        _env.close_window(w)
        self.w = _env.make_window(fresh=False)
        self.assertEqual(self.w.input.font().pointSizeF(), pt + 2, "yeniden açılışta korunur")
        self.w.act_font_reset.trigger()
        self.assertEqual(self.w.input.font().pointSizeF(), fonts.DEFAULT_PT)

    def test_no_retired_terms_in_window_texts(self):
        from gui import strings
        w = self.w
        texts = []
        for a in w.findChildren(QAction):
            texts += [a.text(), a.toolTip(), a.iconText()]
        for lbl in w.findChildren(QLabel):
            texts += [lbl.text(), lbl.toolTip()]
        for b in w.findChildren(QToolButton):
            texts += [b.text(), b.toolTip()]
        blob = "\n".join(t for t in texts if t)
        for old in strings.RETIRED:
            self.assertNotIn(old, blob, old)
        w.input.setPlainText("abc")
        w._select_tool_by_name("ROT13")
        with mock.patch.object(QApplication, "clipboard"):
            w._copy()
        self.assertEqual(self.msg(), "Çıktı kopyalandı")

    def test_theme_menu_persists(self):
        from gui import theme
        self.addCleanup(theme.set_mode, "system")
        texts = [a.text() for a in self.w.theme_menu.actions()]
        self.assertEqual(texts, ["Sistem", "Açık", "Koyu"])
        self.assertTrue(self.w.theme_actions["system"].isChecked())
        self.w.theme_actions["dark"].trigger()
        self.assertEqual(theme.get_mode(), "dark")
        self.assertTrue(theme.is_dark())
        _env.close_window(self.w)
        self.assertEqual(self.w._settings().value("theme"), "dark")
        theme.set_mode("system")
        self.w = _env.make_window(fresh=False)
        self.assertEqual(theme.get_mode(), "dark", "açılışta uygulanır")
        self.assertTrue(self.w.theme_actions["dark"].isChecked())
        self.w.theme_actions["system"].trigger()
        self.assertEqual(theme.get_mode(), "system")

    def test_dark_theme_text_roles_contrast(self):
        from gui import theme
        # ana pencerenin kullandığı metin rolleri, koyu temanın olağan zeminlerinde
        for role in ("muted", "link", "err", "warn", "key", "accent"):
            for b in theme.BACKGROUNDS["dark"]:
                with self.subTest(rol=role, zemin=b):
                    self.assertGreaterEqual(theme.contrast(theme.css(role, dark=True), b), 4.5)

    def test_universal_actions_are_icons_with_names(self):
        w = self.w
        for btn, act in ((w.step_up, w.act_step_up), (w.step_down, w.act_step_down),
                         (w.step_del, w.act_step_del), (w.recipe_run, w.act_recipe_run),
                         (w.copy_btn, w.act_copy)):
            with self.subTest(eylem=act.text()):
                self.assertFalse(act.icon().isNull())
                self.assertEqual(btn.toolButtonStyle(), Qt.ToolButtonIconOnly)
                self.assertTrue(btn.accessibleName())
                self.assertTrue(btn.toolTip())
        for btn in (w.step_dup, w.recipe_clear, w.add_root_btn):
            self.assertEqual(btn.toolButtonStyle(), Qt.ToolButtonTextOnly, btn.text())


# ============================================================== kalıcılık
class PersistenceTest(_Base):
    """Yeni anahtarlar isteğe bağlı; eski anahtarlar silinmez / yeniden adlandırılmaz; v1.28
    kaydı aynen açılır; 'disabled' yalnız True iken yazılır (eski sürüm alanı yok sayar)."""

    OLD_KEYS = ("geometry", "windowState", "mainSplit", "ioSplit2", "leftSplit", "live",
                "wrapOutput", "useGlobalKey", "globalKey", "lastTool", "lastToolParams",
                "toolParams", "lastNode", "inputText", "outputText", "recipeSrc", "recipe",
                "keyUnlinked", "pinboardHidden", "pinboardHiddenState")
    NEW_KEYS = ("recipePos", "toolView", "collapsedCats", "ioFontPt", "theme")

    def test_v128_settings_open_and_keys_are_kept(self):
        w = self.w
        w.input.setPlainText(TEXT)
        root = self.add("Vigenère")
        self.add("ROT13", root)
        _env.close_window(w)
        st = w._settings()
        for k in self.NEW_KEYS:                     # v1.28 kaydı: yeni anahtar yok
            st.remove(k)
        st.sync()
        self.w = _env.make_window(fresh=False)
        _env.pump(50)
        self.assertEqual(self.names(), ["Vigenère", "ROT13"])
        self.assertEqual(self.w.view_switch.view(), "favorites")
        self.assertTrue(self.w.recipe_pos_actions["bottom"].isChecked())
        _env.close_window(self.w)
        st = self.w._settings()
        keys = set(st.allKeys())
        for k in self.OLD_KEYS:
            self.assertIn(k, keys, f"eski anahtar korunur: {k}")
        for k in self.NEW_KEYS:
            self.assertIn(k, keys)
        self.w = _env.make_window(fresh=False)

    def test_disabled_flag_only_when_true(self):
        self.w.input.setPlainText(TEXT)
        node = self.add("ROT13")
        data = self.w._serialize_recipe()
        self.assertNotIn("disabled", data[0])
        node["disabled"] = True
        data = self.w._serialize_recipe()
        self.assertIs(data[0]["disabled"], True)
        self.assertEqual(set(data[0]) - {"disabled"}, {"op", "values", "children"},
                         "eski sürümün bildiği alanlar aynen")


if __name__ == "__main__":
    unittest.main()
