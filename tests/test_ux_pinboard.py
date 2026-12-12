"""UX planı Aşama 9 — Pano kartları, anahtar adayı işareti, köken notu, geri alınabilir silme.

P1  Kart düzeni: metin içerik kadar 1–4 satır (kırpılmaz, tamamı ipucunda); not çerçevesiz
    QPlainTextEdit, 1 satırla başlar, en çok 3 satıra büyür; çok satırlı mevcut not bozulmaz.
P2  Kart düğmeleri: "Girdiye", "Anahtar yap", Kopyala, Sil, "•••" (Alana gönder…, Yukarı / Aşağı taşı);
    yatay kaydırma kapalı, 240 px'te her düğme görünür alanda; kart başına en çok BİR Tab durağı.
P3  "anahtar adayı" işareti: data()/kayıt "key"; eski dosyada alan yoksa hepsi aday;
    default_key_flag sınırları; key_texts yalnız işaretliler; all_texts aynen.
P4  Aynı metin ikinci kez eklenmez: var olan kart vurgulanır ve döndürülür.
P5  Alana gönder…: sağlayıcıdan alan listesi; sağlayıcı yoksa öğe devre dışı.
P6  Silme geri alınabilir (item_removed → restore_item aynı konum); move_item sırası kayda yansır.
P7  counts_changed / counts; yönerge etiketi yalnız pano boşken görünür.
(Gerçek platformdaki 240 px ölçütleri: tests/real/layout_pinboard.py)
"""
from tests import _env

import json
import unittest
from unittest import mock

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QApplication, QCheckBox, QFrame, QMenu, QPlainTextEdit, QPushButton,
                               QToolButton, QWidget)

KEY91 = ("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
         "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklm")
BUTTONS = ["Girdiye", "Anahtar yap", "⧉", "✕", "•••"]


class _Base(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        import gui.pinboard as pb
        self.pb = pb
        self.store = pb.STORE
        self._clean()
        self.addCleanup(self._clean)

    def tearDown(self):
        _env.pump(20)

    def _clean(self):
        for f in self.store.parent.glob(self.store.name + "*"):
            f.unlink()

    def panel(self, width=None, show=False):
        p = self.pb.PinboardPanel()
        self.addCleanup(p.deleteLater)
        if width is not None:
            p.resize(width, 700)
        if show:
            _env.show_hidden(p, 60)
        return p

    def disk(self):
        return json.loads(self.store.read_text(encoding="utf-8"))

    def write(self, entries):
        self.store.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")

    @staticmethod
    def texts(p):
        return [it.text for it in p.items]

    @staticmethod
    def actions(menu):
        return {a.text(): a for a in menu.actions() if not a.isSeparator()}


# ------------------------------------------------------------------ P3: anahtar adayı varsayılanı
class DefaultKeyFlagTest(_Base):
    def test_bounds(self):
        f = self.pb.default_key_flag
        self.assertFalse(f("A"), "1 karakter aday değil")
        self.assertTrue(f("AB"))
        self.assertTrue(f("A" * 512))
        self.assertFalse(f("A" * 513))
        self.assertFalse(f(""))
        self.assertFalse(f(bytes(range(256)).decode("latin-1")), "ikili çöp aday değil")
        self.assertEqual(len(KEY91), 91)
        self.assertTrue(f(KEY91), "91 karakterlik harf dizisi (çalışan anahtar) aday")
        self.assertTrue(f("attack at dawn\nLEMON"), "satır sonu yazdırılabilir sayılır")

    def test_ratio_threshold_is_90_percent(self):
        f = self.pb.default_key_flag
        self.assertTrue(f("A" * 9 + "\x00"))            # 9/10 = 0.9
        self.assertFalse(f("A" * 8 + "\x00\x01"))       # 0.8

    def test_just_below_the_threshold_is_not_a_candidate(self):
        f = self.pb.default_key_flag
        self.assertFalse(f("A" * 7 + "\x00"))            # 7/8 = 0.875
        self.assertFalse(f("A" * 17 + "\x00" * 2))       # 17/19 ≈ 0.895
        self.assertTrue(f("A" * 18 + "\x00" * 2))        # 18/20 = 0.9

    def test_turkish_letters_are_printable(self):
        f = self.pb.default_key_flag
        for t in ("çalışkan", "Çağrı", "şifreli metin", "İĞÜŞÖÇ ığüşöç"):
            with self.subTest(t=t):
                self.assertTrue(f(t), "Türkçe harfli madde anahtar adayı sayılır")
        self.assertFalse(f("x\x00" * 5), "denetim karakterleri yazdırılamaz")


# ------------------------------------------------------------------ P3: kayıt biçimi
class KeyFlagStorageTest(_Base):
    def test_legacy_file_loads_and_all_are_candidates(self):
        legacy = [{"text": "LEMON", "note": "eski not"}, {"text": "x", "note": ""},
                  {"text": bytes(range(1, 40)).decode("latin-1"), "note": "ikili"},
                  {"text": "LEMON", "note": "yinelenen kayıt"},
                  {"text": "attack at dawn", "note": "satır 1\nsatır 2\nsatır 3\nsatır 4"}]
        self.write(legacy)
        p = self.panel()
        self.assertEqual(self.texts(p), [e["text"] for e in legacy], "eski dosya AYNEN yüklenir")
        self.assertTrue(all(it.key for it in p.items), "eski dosyada 'key' yok → hepsi anahtar adayı")
        self.assertEqual(p.key_texts(), p.all_texts())
        self.assertEqual([it.note.toPlainText() for it in p.items], [e["note"] for e in legacy])
        self.assertTrue(p.warn.isHidden())
        self.assertEqual(list(self.store.parent.glob(self.store.name + "*.bak")), [])

    def test_key_survives_save_and_load(self):
        p = self.panel()
        p.add_item("LEMON", "n1")
        p.add_item("attack at dawn")
        p.items[0].set_key(False)
        self.assertEqual(self.disk(), [{"text": "LEMON", "note": "n1", "key": False},
                                       {"text": "attack at dawn", "note": "", "key": True}])
        q = self.panel()
        self.assertEqual([it.key for it in q.items], [False, True])
        self.assertEqual(q.key_texts(), ["attack at dawn"])
        self.assertEqual(q.all_texts(), ["LEMON", "attack at dawn"], "all_texts işarete bakmaz")

    def test_non_bool_key_in_file_counts_as_candidate(self):
        self.write([{"text": "A1", "key": "evet"}, {"text": "B2", "key": False}])
        p = self.panel()
        self.assertEqual([it.key for it in p.items], [True, False])

    def test_data_shape(self):
        p = self.panel()
        it = p.add_item("yellowsubmarine", "not")
        self.assertEqual(it.data(), {"text": "yellowsubmarine", "note": "not", "key": True})

    def test_new_item_default_and_explicit_key(self):
        p = self.panel()
        self.assertFalse(p.add_item("x").key, "varsayılan default_key_flag'den gelir")
        self.assertTrue(p.add_item(KEY91).key)
        self.assertFalse(p.add_item("LEMON", key=False).key)
        self.assertTrue(p.add_item("y", key=True).key)
        self.assertIsNone(p.add_item("\n\n"), "boş metin eklenmez")
        self.assertEqual(p.key_texts(), [KEY91, "y"])


# ------------------------------------------------------------------ P4: yineleme
class DuplicateTest(_Base):
    def test_same_text_twice_keeps_one_item_and_highlights_it(self):
        p = self.panel()
        first = p.add_item("LEMON", "Girdi")
        with mock.patch.object(self.pb.PinnedItem, "highlight") as hl:
            again = p.add_item("LEMON", "Vigenère [Decode, key=LEMON] çıktısı")
            self.assertEqual(hl.call_count, 1)
        self.assertIs(again, first)
        self.assertEqual(len(p.items), 1)
        self.assertEqual(p.items[0].note.toPlainText(), "Girdi", "var olan kartın notu değişmez")
        self.assertEqual(len(self.disk()), 1)

    def test_trailing_newline_is_the_same_text_and_drop_highlights(self):
        p = self.panel()
        p.add_item("attack at dawn")
        p.add_item("attack at dawn\n")
        self.assertEqual(self.texts(p), ["attack at dawn"])

    def test_highlight_lasts_about_a_second(self):
        p = self.panel(show=True)
        it = p.add_item("LEMON")
        p.add_item("ROT13")
        self.assertFalse(it.is_highlighted())
        _env.pump(30)
        bg = self.pb.theme.css("info_bg")
        spot = (3, it.height() // 2)           # kartın kenar boşluğu: çerçeve ile çocuklar arası
        self.assertNotEqual(self.pixel(it, *spot), bg)
        p.add_item("LEMON")
        self.assertTrue(it.is_highlighted())
        self.assertEqual(self.pixel(it, *spot), bg, "vurgu kartın zemininde görünür")
        _env.pump(400)
        self.assertTrue(it.is_highlighted())
        _env.pump(900)
        self.assertFalse(it.is_highlighted())
        self.assertNotEqual(self.pixel(it, *spot), bg, "vurgu kalkar")

    @staticmethod
    def pixel(w, x, y):
        from PySide6.QtGui import QColor
        return QColor(w.grab().toImage().pixel(x, y)).name()


# ------------------------------------------------------------------ P7: sayaçlar, yönerge
class CountsTest(_Base):
    def test_counts_changed_and_hint(self):
        p = self.panel()
        got = []
        p.counts_changed.connect(lambda n, k: got.append((n, k)))
        self.assertEqual(p.counts(), (0, 0))
        self.assertFalse(p.hint.isHidden(), "boş panoda yönerge görünür")
        p.add_item("LEMON")
        self.assertTrue(p.hint.isHidden(), "dolu panoda yönerge gizli")
        p.add_item("x")                                  # aday değil
        p.add_item("LEMON")                              # yineleme: sayı değişmez
        p.items[1].set_key(True)
        p.items[0].key_chk.click()                       # kullanıcı işareti kaldırır
        self.assertEqual(p.counts(), (2, 1))
        it = p.items[0]
        it.del_btn.click()
        self.assertEqual(got, [(1, 1), (2, 1), (2, 2), (2, 1), (1, 1)])
        p.clear_all()
        self.assertEqual(got[-1], (0, 0))
        self.assertFalse(p.hint.isHidden())

    def test_key_texts_only_marked_non_blank(self):
        p = self.panel()
        for t in ("LEMON", "  ", "attack at dawn", "yellowsubmarine"):
            p.add_item(t, key=True)
        p.items[2].set_key(False)
        self.assertEqual(p.key_texts(), ["LEMON", "yellowsubmarine"])
        self.assertEqual(p.all_texts(), ["LEMON", "attack at dawn", "yellowsubmarine"])
        self.assertEqual(p.counts(), (4, 2))

    def test_key_toggle_is_saved(self):
        p = self.panel()
        p.add_item("LEMON")
        p.items[0].key_chk.click()
        self.assertEqual(self.disk()[0]["key"], False)


# ------------------------------------------------------------------ P6: silme / geri alma / sıra
class RemoveRestoreMoveTest(_Base):
    def fill(self):
        p = self.panel()
        p.add_item("alpha", "n-a")
        p.add_item("beta", "n-b\nikinci satır")
        p.add_item("gamma", "n-g")
        return p

    def test_remove_emits_and_restore_puts_it_back(self):
        p = self.fill()
        p.items[1].set_key(False)
        got = []
        p.item_removed.connect(got.append)
        p.items[1].del_btn.click()
        self.assertEqual(self.texts(p), ["alpha", "gamma"])
        self.assertEqual(got, [{"text": "beta", "note": "n-b\nikinci satır", "key": False, "index": 1}])
        self.assertEqual([d["text"] for d in self.disk()], ["alpha", "gamma"])
        back = p.restore_item(got[0])
        self.assertIs(back, p.items[1])
        self.assertEqual(self.texts(p), ["alpha", "beta", "gamma"])
        self.assertEqual(back.note.toPlainText(), "n-b\nikinci satır")
        self.assertFalse(back.key)
        self.assertEqual(p.vbox.indexOf(back), 1, "kart aynı yerde görünür")
        self.assertEqual(self.disk()[1], {"text": "beta", "note": "n-b\nikinci satır", "key": False})
        self.assertTrue(back.is_highlighted())

    def test_restore_first_and_last_and_bad_input(self):
        p = self.fill()
        got = []
        p.item_removed.connect(got.append)
        p.remove_item(p.items[0])
        p.remove_item(p.items[-1])
        self.assertEqual(self.texts(p), ["beta"])
        p.restore_item(got[1])
        p.restore_item(got[0])
        self.assertEqual(self.texts(p), ["alpha", "beta", "gamma"])
        self.assertIsNone(p.restore_item({"note": "metinsiz"}))
        self.assertIsNone(p.restore_item(None))
        p.restore_item({"text": "delta", "index": 99})   # konum dışı → sona
        self.assertEqual(self.texts(p)[-1], "delta")

    def test_restored_item_is_live(self):
        p = self.fill()
        got = []
        p.item_removed.connect(got.append)
        p.remove_item(p.items[0])
        back = p.restore_item(got[0])
        sent = []
        p.send_to_input.connect(sent.append)
        back.send_btn.click()
        self.assertEqual(sent, ["alpha"])
        back.note.insertPlainText("!")
        p.flush()
        self.assertEqual(self.disk()[0]["note"], "!n-a")

    def test_move_item_order_is_saved(self):
        p = self.fill()
        g = p.items[2]
        self.assertTrue(p.move_item(g, -1))
        self.assertEqual(self.texts(p), ["alpha", "gamma", "beta"])
        self.assertEqual([p.vbox.indexOf(it) for it in p.items], [0, 1, 2], "görünen sıra = liste sırası")
        self.assertEqual([d["text"] for d in self.disk()], ["alpha", "gamma", "beta"])
        self.assertTrue(p.move_item(g, -5))              # uca kadar
        self.assertEqual(self.texts(p), ["gamma", "alpha", "beta"])
        self.assertFalse(p.move_item(g, -1), "uçta yer değişmez")
        q = self.panel()
        self.assertEqual(self.texts(q), ["gamma", "alpha", "beta"])
        self.assertEqual(q.items[2].note.toPlainText(), "n-b\nikinci satır")

    def test_stretch_stays_last(self):
        p = self.fill()
        p.move_item(p.items[0], +2)
        got = []
        p.item_removed.connect(got.append)
        p.remove_item(p.items[1])
        p.restore_item(got[0])
        last = p.vbox.itemAt(p.vbox.count() - 1)
        self.assertIsNone(last.widget(), "boşluk (stretch) en sonda kalır")
        self.assertEqual(p.vbox.count(), len(p.items) + 1)


# ------------------------------------------------------------------ P2 / P5: düğmeler ve menüler
class CardButtonsTest(_Base):
    def test_buttons_and_their_signals(self):
        p = self.panel()
        it = p.add_item("LEMON")
        self.assertEqual([b.text() for b in it.findChildren(QToolButton)], BUTTONS)
        self.assertEqual(it.findChildren(QPushButton), [], "kartta QPushButton kalmadı")
        self.assertNotIn("Gen.anahtar", " ".join(b.text() for b in it.findChildren(QToolButton)))
        to_in, to_key, removed = [], [], []
        p.send_to_input.connect(to_in.append)
        p.send_to_global_key.connect(to_key.append)
        p.item_removed.connect(removed.append)
        it.send_btn.click()
        it.key_btn.click()
        with mock.patch.object(QApplication, "clipboard") as cb:
            it.copy_btn.click()
        cb.return_value.setText.assert_called_once_with("LEMON")
        self.assertEqual((to_in, to_key), (["LEMON"], ["LEMON"]))
        it.del_btn.click()
        self.assertEqual([d["text"] for d in removed], ["LEMON"])

    def test_more_menu_items(self):
        p = self.panel()
        a = p.add_item("alpha")
        b = p.add_item("beta")
        m = p._more_menu(a)
        self.assertIsInstance(m, QMenu)
        acts = self.actions(m)
        self.assertEqual(list(acts), ["Alana gönder…", "Yukarı taşı", "Aşağı taşı"])
        self.assertFalse(acts["Yukarı taşı"].isEnabled(), "ilk kart yukarı taşınamaz")
        self.assertTrue(acts["Aşağı taşı"].isEnabled())
        acts["Aşağı taşı"].trigger()
        self.assertEqual(self.texts(p), ["beta", "alpha"])
        acts = self.actions(p._more_menu(b))
        self.assertFalse(acts["Yukarı taşı"].isEnabled())
        acts = self.actions(p._more_menu(a))
        self.assertTrue(acts["Yukarı taşı"].isEnabled())
        self.assertFalse(acts["Aşağı taşı"].isEnabled(), "son kart aşağı taşınamaz")

    def test_more_button_opens_a_popup_without_blocking(self):
        p = self.panel(show=True)
        it = p.add_item("alpha")
        with mock.patch.object(QMenu, "popup") as pop, \
                mock.patch.object(QMenu, "exec", side_effect=AssertionError("modal menü yok")):
            it.more_btn.click()
        self.assertEqual(pop.call_count, 1)

    def test_note_context_menu_carries_card_actions(self):
        # Kartın düğmeleri Tab zincirinde değil: klavyeyle notun sağ tık menüsünden ulaşılır
        p = self.panel()
        p.add_item("alpha")
        it = p.add_item("beta", "not")
        m = it.note.context_menu()
        self.assertIs(m.parent(), it.note, "menü notla birlikte silinir")
        acts = self.actions(m)
        for name in ("Girdiye", "Anahtar yap", "Kart metnini kopyala", "Anahtar adayı", "Alana gönder…",
                     "Yukarı taşı", "Aşağı taşı", "Kartı sil"):
            self.assertIn(name, acts)
        self.assertTrue(acts["Anahtar adayı"].isCheckable())
        self.assertTrue(acts["Anahtar adayı"].isChecked())
        sent = []
        p.send_to_input.connect(sent.append)
        acts["Girdiye"].trigger()
        self.assertEqual(sent, ["beta"])
        acts["Anahtar adayı"].trigger()
        self.assertFalse(it.key)
        acts["Yukarı taşı"].trigger()
        self.assertEqual(self.texts(p), ["beta", "alpha"])
        acts["Kartı sil"].trigger()
        self.assertEqual(self.texts(p), ["alpha"])

    def test_note_menu_keeps_card_actions_apart_from_editing(self):
        # Notun düzenleme eylemleri (Copy / Delete …) ile kartınkiler karışmaz: kartınkiler "Kart"
        # bölümünden sonra gelir ve adları kartı söyler
        p = self.panel()
        it = p.add_item("alpha", "not")
        all_acts = it.note.context_menu().actions()
        sections = [i for i, a in enumerate(all_acts) if a.isSeparator() and a.text() == "Kart"]
        self.assertEqual(len(sections), 1, "başlıklı 'Kart' bölümü")
        card = [a.text() for a in all_acts[sections[0] + 1:] if not a.isSeparator()]
        self.assertEqual(card[0], "Girdiye")
        self.assertIn("Kartı sil", card)
        self.assertIn("Kart metnini kopyala", card)
        self.assertNotIn("Sil", card)
        self.assertNotIn("Kopyala", card)
        editing = [a.text() for a in all_acts[:sections[0]] if not a.isSeparator()]
        self.assertTrue(editing, "standart düzenleme eylemleri yerinde")
        self.assertFalse(set(editing) & set(card))

    def test_note_context_menu_is_not_modal(self):
        p = self.panel(show=True)
        it = p.add_item("alpha")
        from PySide6.QtGui import QContextMenuEvent
        from PySide6.QtCore import QPoint
        ev = QContextMenuEvent(QContextMenuEvent.Keyboard, QPoint(2, 2), it.note.mapToGlobal(QPoint(2, 2)))
        with mock.patch.object(QMenu, "popup") as pop, \
                mock.patch.object(QMenu, "exec", side_effect=AssertionError("modal menü yok")):
            it.note.contextMenuEvent(ev)
        self.assertEqual(pop.call_count, 1)


class FieldMenuTest(_Base):
    def test_without_provider_item_is_disabled(self):
        p = self.panel()
        it = p.add_item("LEMON")
        m = p._field_menu(it)
        self.assertIsInstance(m, QMenu)
        self.assertEqual(m.title(), "Alana gönder…")
        self.assertEqual(m.actions(), [])
        self.assertFalse(m.menuAction().isEnabled())
        self.assertFalse(self.actions(p._more_menu(it))["Alana gönder…"].isEnabled())

    def test_provider_lists_fields_and_sends(self):
        p = self.panel()
        it = p.add_item("yellowsubmarine")
        calls = []

        def provider():
            calls.append(1)
            return [("Anahtar", "key"), ("IV", "iv"), ("Tuz & biber", "salt")]
        p.set_field_provider(provider)
        got = []
        p.send_to_field.connect(lambda name, text: got.append((name, text)))
        m = p._field_menu(it)
        self.assertTrue(m.menuAction().isEnabled())
        self.assertEqual([a.text() for a in m.actions()], ["Anahtar", "IV", "Tuz && biber"])
        self.assertEqual([a.data() for a in m.actions()], ["key", "iv", "salt"])
        m.actions()[1].trigger()
        self.assertEqual(got, [("iv", "yellowsubmarine")])
        more = self.actions(p._more_menu(it))["Alana gönder…"]
        self.assertTrue(more.isEnabled())
        self.assertEqual([a.text() for a in more.menu().actions()], ["Anahtar", "IV", "Tuz && biber"])
        self.assertEqual(len(calls), 2, "liste her açılışta yeniden sorulur (o anki form)")

    def test_empty_or_failing_provider_disables(self):
        p = self.panel()
        it = p.add_item("LEMON")
        for prov in (lambda: [], lambda: None, lambda: 1 / 0):
            with self.subTest(prov=prov):
                p.set_field_provider(prov)
                self.assertFalse(p._field_menu(it).menuAction().isEnabled())
        p.set_field_provider(None)
        self.assertFalse(p._field_menu(it).menuAction().isEnabled())

    def test_malformed_provider_entries_are_skipped(self):
        p = self.panel()
        it = p.add_item("LEMON")
        p.set_field_provider(lambda: ["tek", ("a", "b", "c"), None, ("Anahtar", "key"), ["IV", "iv"]])
        m = p._field_menu(it)
        self.assertEqual([a.data() for a in m.actions()], ["key", "iv"])
        for bad in (lambda: ["tek"], lambda: [("a", "b", "c")], lambda: "ab"):
            with self.subTest(bad=bad):
                p.set_field_provider(bad)
                more = self.actions(p._more_menu(it))      # menü yine kurulur
                self.assertFalse(more["Alana gönder…"].isEnabled())
                self.assertIn("Aşağı taşı", more)
                self.assertIn("Kartı sil", self.actions(it.note.context_menu()))


# ------------------------------------------------------------------ P1: kart düzeni
class CardLayoutTest(_Base):
    def test_snippet_grows_one_to_four_lines_and_is_never_cut(self):
        p = self.panel(240, show=True)
        cases = [("LEMON", 1), ("satır 1\nsatır 2", 2), ("a\nb\nc", 3), ("a\nb\nc\nd", 4),
                 ("a\nb\nc\nd\ne\nf", 4), (KEY91 * 3, 4)]
        items = [p.add_item(t) for t, _n in cases]
        _env.pump(80)
        heights = []
        for (t, n), it in zip(cases, items):
            with self.subTest(text=t[:10]):
                s = it.snippet
                self.assertIsInstance(s, QPlainTextEdit)
                self.assertEqual(s.visual_lines(), n)
                self.assertEqual(s.toPlainText(), t, "metin kırpılmaz")
                self.assertEqual(s.toolTip(), t, "tam metin ipucunda")
                self.assertEqual(s.horizontalScrollBar().maximum(), 0)
                more = len(t.split("\n")) > 4 or len(t) > 200
                if more:
                    self.assertGreater(s.verticalScrollBar().maximum(), 0, "uzun metin kart içinde kaydırılır")
                else:
                    self.assertEqual(s.verticalScrollBar().maximum(), 0, "≤ 4 satır kaydırmasız tam görünür")
                heights.append(s.height())
        self.assertEqual(heights[:4], sorted(set(heights[:4])), "her satırla yükseklik artar")
        self.assertEqual(heights[3], heights[4])
        self.assertNotEqual(heights[0], 58, "sabit 58 px kalktı")

    def test_note_grows_one_to_three_lines(self):
        p = self.panel(240, show=True)
        it = p.add_item("LEMON")
        note = it.note
        self.assertIsInstance(note, QPlainTextEdit)
        self.assertEqual(note.frameShape(), QFrame.NoFrame, "not çerçevesiz")
        self.assertEqual(note.visual_lines(), 1)
        h1 = note.height()
        note.setPlainText("bir\niki")
        self.assertEqual(note.visual_lines(), 2)
        h2 = note.height()
        note.setPlainText("bir\niki\nüç")
        h3 = note.height()
        note.setPlainText("bir\niki\nüç\ndört\nbeş")
        _env.pump(30)
        self.assertEqual(note.visual_lines(), 3)
        self.assertEqual(note.height(), h3, "en çok 3 satır")
        self.assertLess(h1, h2)
        self.assertLess(h2, h3)
        self.assertGreater(note.verticalScrollBar().maximum(), 0, "fazlası not içinde kaydırılır")
        note.setPlainText("")
        self.assertEqual(note.height(), h1)

    def test_long_single_line_note_wraps_and_grows(self):
        p = self.panel(240, show=True)
        it = p.add_item("LEMON", "uzun bir not " * 6)
        _env.pump(50)
        self.assertGreaterEqual(it.note.visual_lines(), 2)
        self.assertEqual(it.note.horizontalScrollBar().maximum(), 0)

    def test_existing_multiline_note_is_intact(self):
        note = "satır 1\nsatır 2\n\nsatır 4\n  girintili satır 5"
        self.write([{"text": "LEMON", "note": note}])
        p = self.panel(240, show=True)
        self.assertEqual(p.items[0].note.toPlainText(), note)
        self.assertEqual(p.items[0].note.visual_lines(), 3)
        p.items[0].note.insertPlainText("")
        p.save()
        self.assertEqual(self.disk()[0]["note"], note)

    def test_few_cards_stay_content_height(self):
        # Az kartlı panoda fazla yükseklik boşluğa gider; kartın içinde (düğmelerle metin arasında)
        # boşluk birikmez
        for n in (1, 3):
            with self.subTest(n=n):
                self._clean()
                p = self.panel(240)
                p.resize(240, 800)
                _env.show_hidden(p, 60)
                for i in range(n):
                    p.add_item(f"LEMON{i}", "not")
                _env.pump(80)
                for it in p.items:
                    self.assertLessEqual(abs(it.height() - it.heightForWidth(it.width())), 1)
                    row = it.layout().itemAt(0).geometry()
                    gap = it.snippet.y() - (row.y() + row.height())
                    self.assertLessEqual(gap, it.layout().spacing() + 2, "metin düğme satırının hemen altında")
                stretch = p.vbox.itemAt(p.vbox.count() - 1)
                self.assertGreater(stretch.geometry().height(), 300, "fazla yükseklik en alttaki boşlukta")

    def test_font_change_refits_text_and_note(self):
        from PySide6.QtGui import QFont
        p = self.panel(240, show=True)
        it = p.add_item("a\nb\nc\nd", "bir\niki\nüç")
        _env.pump(50)
        s, n = it.snippet, it.note
        h_s, h_n = s.height(), n.height()
        self.assertEqual(s.verticalScrollBar().maximum(), 0)
        f = QFont(s.font())
        f.setPointSizeF(f.pointSizeF() * 1.6)
        s.setFont(f)
        _env.pump(50)
        self.assertEqual(s.visual_lines(), 4)
        self.assertGreater(s.height(), h_s, "büyük yazıyla kutu büyür")
        self.assertEqual(s.verticalScrollBar().maximum(), 0, "4 satır kaydırmasız tam görünür")
        f = QFont(p.font())
        f.setPointSizeF(f.pointSizeF() * 1.6)
        p.setFont(f)                          # üst öğeden gelen yazı tipi de
        _env.pump(50)
        self.assertGreater(n.height(), h_n)
        self.assertEqual(n.visual_lines(), 3)
        self.assertEqual(n.verticalScrollBar().maximum(), 0)

    def test_lines_follow_the_width_after_narrowing(self):
        # Pano'nun dikey çubuğu belirip kartlar daraldığında satırlar yeni genişlikte dizilir
        p = self.panel(320, show=True)
        items = [p.add_item(KEY91 + str(i)) for i in range(8)]
        _env.pump(80)
        p.resize(240, 700)
        _env.pump(120)
        for it in items:
            s = it.snippet
            lay = s.document().firstBlock().layout()
            want = s.viewport().width() - 2 * s.document().documentMargin()
            self.assertLessEqual(abs(lay.lineAt(0).width() - want), 0.5)

    def test_horizontal_scroll_is_off_and_buttons_fit_240(self):
        p = self.panel(240, show=True)
        for t in ("LEMON", KEY91, "attack at dawn", "x", "satır\n" * 8):
            p.add_item(t, "not")
        _env.pump(80)
        self.assertEqual(p.scroll.horizontalScrollBarPolicy(), Qt.ScrollBarAlwaysOff)
        vp = p.scroll.viewport()
        self.assertLessEqual(p.container.width(), vp.width())
        for it in p.items:
            for w in it.findChildren(QToolButton) + it.findChildren(QCheckBox):
                with self.subTest(item=it.text[:8], w=w.text()):
                    self.assertTrue(w.isVisible())
                    right = w.mapTo(vp, w.rect().topRight()).x()
                    self.assertLessEqual(right, vp.width() - 1)
                    self.assertGreaterEqual(w.width(), w.sizeHint().width(), "düğme metni kırpılmaz")

    def test_wide_panel_keeps_one_button_row(self):
        p = self.panel(420, show=True)
        it = p.add_item("LEMON")
        _env.pump(50)
        tops = {w.mapTo(it, w.rect().center()).y() // 6
                for w in it.findChildren(QToolButton) + [it.key_chk]}
        self.assertEqual(len(tops), 1, "geniş panoda düğmeler ve işaret tek satırda")
        self.assertLess(it.send_btn.mapTo(it, it.send_btn.rect().topLeft()).y(),
                        it.snippet.mapTo(it, it.snippet.rect().topLeft()).y(), "düğmeler üst satırda")


# ------------------------------------------------------------------ P2: Tab zinciri
class TabStopsTest(_Base):
    def test_at_most_one_tab_stop_per_card(self):
        p = self.panel(240, show=True)
        for t in ("LEMON", "attack at dawn", KEY91):
            p.add_item(t, "not")
        _env.pump(50)
        for it in p.items:
            stops = [w for w in it.findChildren(QWidget) if w.isVisible()
                     and w.focusPolicy().value & Qt.TabFocus.value]
            self.assertEqual(stops, [it.note], [type(w).__name__ for w in stops])

    def test_tab_walks_only_the_notes(self):
        p = self.panel(240, show=True)
        for t in ("LEMON", "attack at dawn", KEY91):
            p.add_item(t, "not")
        p.activateWindow()
        QApplication.setActiveWindow(p)
        _env.pump(30)
        p.clear_btn.setFocus()
        _env.pump(10)
        seen = []
        self.assertIs(QApplication.focusWidget(), p.clear_btn)
        # v1.36.4: "Yapıştır" düğmesi de bir duraktır (notlar → Yapıştır → Panoyu boşalt)
        cycle = [it.note for it in p.items] + [p.paste_btn, p.clear_btn]
        n = len(cycle)
        for _ in range(2 * n):
            QTest.keyClick(QApplication.focusWidget(), Qt.Key_Tab)
            self.assertIsNotNone(QApplication.focusWidget(), "odak kayboldu")
            seen.append(QApplication.focusWidget())
        self.assertEqual(seen[:n], cycle[:-2] + cycle[-2:])
        self.assertEqual(seen[n:2 * n], cycle)


if __name__ == "__main__":
    unittest.main()
