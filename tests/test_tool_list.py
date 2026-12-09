"""Araç listesi parçaları (UX planı Aşama 6a / 7): katlamalı arama kuralları, FoldCompleter,
`+` delegate, görünüm seçici ve hızlı ekle penceresi."""
from tests import _env

import unittest

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QMouseEvent, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractItemView, QApplication, QComboBox, QPushButton, QTreeWidget,
    QTreeWidgetItem, QWidget,
)

from core.ops import build_registry
from gui import theme
from gui.tool_list import (
    FAINT_ALPHA, FAVORITE_ROLE, PLUS_COLUMN_WIDTH, ROW_HEIGHT, FoldCompleter, PlusDelegate,
    ViewSwitch, category_hit, fold, resolve_tool,
)
from gui.quick_add import QuickAdd

QUERIES = ["", "  ", "vig", "vigenere", "VIGENÈRE", "Vigenère", "sutun", "IKILI", "ikili", "İkili",
           "ingilizce", "base", "base64", "Base64", " aes ", "aes", "sha", "sha-256", "SHA-256",
           "rot", "rot13", "kirp", "ozet", "mod", "hash", "as", "zzz", "★", "magic", "χ²",
           "(binary)", "xor", "harf", "  Beaufort", "beaufort", "transpozisyon", "ı", "İ", "I"]


def _names_by_category(reg):
    return {c: [o.name for o in reg.by_category(c)] for c in reg.categories()}


def _mouse(view, kind, pos, button=Qt.LeftButton):
    """Görünümün viewport'una gerçek platformun ürettiği sırayla fare olayı gönderir
    (QTest.mouseDClick yalnız DblClick olayını gönderir; gerçek çift tık Press, Release,
    DblClick, Release dizisidir)."""
    if kind == QEvent.MouseMove:
        btn, buttons = Qt.NoButton, (button if button != Qt.NoButton else Qt.NoButton)
    elif kind == QEvent.MouseButtonRelease:
        btn, buttons = button, Qt.NoButton
    else:
        btn, buttons = button, button
    p = QPointF(pos)
    ev = QMouseEvent(kind, p, view.viewport().mapToGlobal(p), btn, buttons, Qt.NoModifier)
    QApplication.sendEvent(view.viewport(), ev)


class MainWindowEquivalenceTest(unittest.TestCase):
    """fold / resolve_tool / category_hit, MainWindow'un bugünkü yöntemleriyle bire bir."""

    @classmethod
    def setUpClass(cls):
        cls.w = _env.make_window()
        cls.names = [o.name for o in cls.w.registry.all()]

    @classmethod
    def tearDownClass(cls):
        _env.close_window(cls.w)

    def test_fold_matches_main_window(self):
        from gui import main_window
        samples = self.names + QUERIES + ["İSTANBUL", "Kırp", "ÇĞÖŞÜ çğöşü", "ﬁ", "Ⅻ"]
        for s in samples:
            self.assertEqual(fold(s), main_window._fold(s), s)

    def test_resolve_tool_matches_main_window(self):
        queries = self.names + [n.upper() for n in self.names] + [fold(n) for n in self.names] \
            + [n[:4] for n in self.names] + QUERIES
        for q in queries:
            got, matches = resolve_tool(self.names, q)
            self.assertEqual(got, self.w._resolve_tool_name(q), repr(q))
            fq = fold(q).strip()
            self.assertEqual(matches, [n for n in self.names if fq and fq in fold(n)], repr(q))

    def test_resolve_tool_lists_ambiguous_matches(self):
        name, matches = resolve_tool(self.names, "base")
        self.assertIsNone(name)
        self.assertIn("Base64", matches)
        self.assertIn("Base32", matches)
        self.assertEqual(resolve_tool(self.names, "zzz"), (None, []))
        self.assertEqual(resolve_tool(self.names, ""), (None, []))
        self.assertEqual(resolve_tool(self.names, "vigenere")[0], "Vigenère")

    def test_category_hit_matches_main_window(self):
        cats = self.w.registry.categories()
        queries = [fold(q).strip() for q in QUERIES] + [fold(c)[:k] for c in cats for k in (2, 3, 5)]
        for q in queries:
            for c in cats:
                self.assertEqual(category_hit(q, c), self.w._category_hit(q, c), (q, c))
        self.assertTrue(category_hit("ozet", "Özet / Hash"))
        self.assertTrue(category_hit("hash", "Özet / Hash"))
        self.assertFalse(category_hit("as", "Klasik"))
        self.assertFalse(category_hit("asi", "Klasik"))      # kelime ortası


class FoldCompleterTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        self.names = [o.name for o in build_registry().all()]
        self.comp = FoldCompleter(self.names)

    def test_suggests_real_names_for_folded_queries(self):
        self.assertEqual(self.comp.matches("vigenere"), ["Vigenère"])
        self.assertEqual(self.comp.matches("sutun"), ["Sütun transpozisyonu"])
        self.assertEqual(self.comp.matches("ingilizce"), ["İngilizce skoru (χ²)"])
        ikili = self.comp.matches("IKILI")
        self.assertIn("İkili (Binary)", ikili)
        self.assertIn("İki sembollü ikili (a/b → metin)", ikili)
        self.assertEqual(self.comp.matches("zzz"), [])

    def test_contains_match_in_registry_order(self):
        fq = "sha"
        self.assertEqual(self.comp.matches("SHA"), [n for n in self.names if fq in fold(n)])

    def test_selected_path_is_real_name(self):
        self.comp.setCompletionPrefix("vigenere")
        idx = self.comp.completionModel().index(0, 0)
        self.assertEqual(self.comp.pathFromIndex(idx), "Vigenère")
        self.assertEqual(self.comp.splitPath("  VİGENÈRE "), ["vigenere"])

    def test_set_names_replaces_list(self):
        self.comp.set_names(["Alpha", "Beta"])
        self.assertEqual(self.comp.names(), ["Alpha", "Beta"])
        self.assertEqual(self.comp.matches("a"), ["Alpha", "Beta"])
        self.assertEqual(self.comp.matches("vig"), [])

    def test_popup_in_editable_combo_shows_and_writes_real_name(self):
        cb = QComboBox()
        self.addCleanup(cb.deleteLater)
        cb.setEditable(True)
        cb.setInsertPolicy(QComboBox.NoInsert)
        cb.addItems(self.names)
        cb.setCurrentIndex(-1)
        comp = FoldCompleter(self.names, cb)
        cb.setCompleter(comp)
        _env.show_hidden(cb, 50)
        cb.lineEdit().setFocus()
        QTest.keyClicks(cb.lineEdit(), "sutun")
        _env.pump(80)
        self.assertEqual(comp.completionModel().rowCount(), 1)
        self.assertTrue(comp.popup().isVisible())
        shown = comp.popup().model().index(0, 0).data(Qt.DisplayRole)
        self.assertEqual(shown, "Sütun transpozisyonu")
        QTest.keyClick(comp.popup(), Qt.Key_Down)
        QTest.keyClick(comp.popup(), Qt.Key_Return)
        _env.pump(50)
        self.assertEqual(cb.lineEdit().text(), "Sütun transpozisyonu")
        comp.popup().hide()
        cb.hide()

    def _pick_in_combo(self, items, names, typed):
        cb = QComboBox()
        self.addCleanup(cb.deleteLater)
        cb.setEditable(True)
        cb.setInsertPolicy(QComboBox.NoInsert)
        cb.addItems(items)
        cb.setCurrentIndex(-1)
        comp = FoldCompleter(names, cb)
        cb.setCompleter(comp)
        _env.show_hidden(cb, 30)
        cb.lineEdit().setFocus()
        QTest.keyClicks(cb.lineEdit(), typed)
        _env.pump(50)
        QTest.keyClick(comp.popup(), Qt.Key_Down)
        QTest.keyClick(comp.popup(), Qt.Key_Return)
        _env.pump(30)
        text = cb.lineEdit().text()
        comp.popup().hide()
        cb.hide()
        return text

    def test_combo_items_must_equal_completer_names(self):
        """Sözleşme koşulu: combo öğeleri tamamlayıcının adlarıyla birebir aynı olmalı. Ayrışırsa
        (combo '★ ad', tamamlayıcı 'ad'; ya da combo boş) seçimde alan BOŞALIR."""
        names = ["Vigenère", "Sütun transpozisyonu"]
        self.assertEqual(self._pick_in_combo(names, names, "sutun"), "Sütun transpozisyonu")
        self.assertEqual(self._pick_in_combo(["★ " + n for n in names], names, "sutun"), "")
        self.assertEqual(self._pick_in_combo([], names, "sutun"), "")


class PlusDelegateTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        self.tree = QTreeWidget()
        self.addCleanup(self._close)
        self.tree.setColumnCount(2)
        self.tree.setHeaderHidden(True)
        reg = build_registry()
        self.fav = QTreeWidgetItem(["★ Favoriler"])
        self.fav.setData(0, Qt.UserRole + 1, True)
        self.tree.addTopLevelItem(self.fav)
        for n in ("Vigenère", "Bifid"):
            ch = QTreeWidgetItem([n])
            ch.setData(0, Qt.UserRole, n)
            ch.setData(0, FAVORITE_ROLE, True)
            self.fav.addChild(ch)
        self.cat = None
        for c in reg.categories():
            top = QTreeWidgetItem([c])
            self.tree.addTopLevelItem(top)
            self.cat = self.cat or top
            for op in reg.by_category(c):
                ch = QTreeWidgetItem([op.name])
                ch.setData(0, Qt.UserRole, op.name)
                top.addChild(ch)
        self.tree.expandAll()
        self.focusable_before = self._focusable()
        self.delegate = PlusDelegate(self.tree).install(self.tree)
        self.tree.resize(320, 700)
        _env.show_hidden(self.tree, 80)
        self.added = []
        self.delegate.add_requested.connect(self.added.append)
        self.changes = []
        self.tree.currentItemChanged.connect(
            lambda c, p: self.changes.append(c.text(0) if c else None))

    def _close(self):
        self.tree.close()
        self.tree.deleteLater()
        _env.pump(5)

    def _focusable(self):
        return [w for w in self.tree.findChildren(QWidget) if w.focusPolicy() & Qt.TabFocus]

    def _tool(self, name):
        return self.tree.findItems(name, Qt.MatchExactly | Qt.MatchRecursive, 0)[0]

    def _center(self, item, col):
        self.tree.scrollToItem(item)
        _env.pump(5)
        return self.tree.visualItemRect(item).center() if col == 0 else \
            self.tree.visualRect(self.tree.indexFromItem(item, 1)).center()

    def test_install_configures_tree_without_widgets(self):
        self.assertIs(self.tree.itemDelegateForColumn(1), self.delegate)
        self.assertTrue(self.tree.hasMouseTracking())
        self.assertEqual(self.tree.columnWidth(1), PLUS_COLUMN_WIDTH)
        self.assertEqual(self.tree.indentation(), 14)
        self.assertEqual(len(self.tree.findChildren(QPushButton)), 0)
        self.assertEqual(len(self.tree.findChildren(QAbstractButton)), 0)

    def test_no_tab_stops_added_for_many_rows(self):
        rows = sum(self.tree.topLevelItem(i).childCount() + 1
                   for i in range(self.tree.topLevelItemCount()))
        self.assertGreaterEqual(rows, 100)
        self.assertEqual(self._focusable(), self.focusable_before)

    def test_size_hint_is_row_height(self):
        idx = self.tree.indexFromItem(self._tool("Base64"), 1)
        opt = self.tree.viewOptions() if hasattr(self.tree, "viewOptions") else None
        from PySide6.QtWidgets import QStyleOptionViewItem
        opt = opt or QStyleOptionViewItem()
        self.assertEqual(self.delegate.sizeHint(opt, idx).height(), ROW_HEIGHT)
        # offscreen'de de satır en az 24 px (tam ölçü gerçek platform testinde)
        self.assertGreaterEqual(self.tree.visualItemRect(self._tool("Base64")).height(), ROW_HEIGHT)

    def test_plus_click_emits_and_keeps_selection(self):
        first = self._tool("AES")
        self.tree.setCurrentItem(first)
        self.changes.clear()
        target = self._tool("Base64")
        QTest.mouseClick(self.tree.viewport(), Qt.LeftButton, Qt.NoModifier, self._center(target, 1))
        _env.pump(20)
        self.assertEqual(self.added, ["Base64"])
        self.assertEqual(self.changes, [])
        self.assertIs(self.tree.currentItem(), first)
        self.assertEqual([i.text(0) for i in self.tree.selectedItems()], ["AES"])

    def test_double_click_on_plus_does_not_select(self):
        first = self._tool("AES")
        self.tree.setCurrentItem(first)
        self.changes.clear()
        p = self._center(self._tool("Bifid"), 1)
        for kind in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease,
                     QEvent.MouseButtonDblClick, QEvent.MouseButtonRelease):
            _mouse(self.tree, kind, p)
        _env.pump(20)
        self.assertEqual(self.changes, [])
        self.assertIs(self.tree.currentItem(), first)
        # çift tık iki tek tık gibi davranır (QPushButton'ın clicked'ı da iki kez yayılırdı)
        self.assertEqual(self.added, ["Bifid", "Bifid"])

    def test_name_column_click_changes_selection(self):
        self.tree.setCurrentItem(self._tool("AES"))
        self.changes.clear()
        QTest.mouseClick(self.tree.viewport(), Qt.LeftButton, Qt.NoModifier,
                         self._center(self._tool("Base64"), 0))
        _env.pump(20)
        self.assertEqual(self.changes, ["Base64"])
        self.assertEqual(self.added, [])

    def test_drag_out_of_plus_does_not_emit(self):
        a, b = self.fav.child(0), self.fav.child(1)        # en üstte: kaydırma yok
        pa, pb = self._center(a, 1), self._center(b, 1)
        self.assertNotEqual(pa, pb)
        _mouse(self.tree, QEvent.MouseButtonPress, pa)
        _mouse(self.tree, QEvent.MouseMove, pb)
        _mouse(self.tree, QEvent.MouseButtonRelease, pb)
        _env.pump(20)
        self.assertEqual(self.added, [])
        _mouse(self.tree, QEvent.MouseButtonPress, pa)
        _mouse(self.tree, QEvent.MouseMove, self._center(a, 0))
        _mouse(self.tree, QEvent.MouseButtonRelease, self._center(a, 0))
        _env.pump(20)
        self.assertEqual(self.added, [])
        self.assertFalse(self.delegate._pressed.isValid())
        _mouse(self.tree, QEvent.MouseButtonPress, pa)       # aynı hücrede bırakış yine çalışır
        _mouse(self.tree, QEvent.MouseButtonRelease, pa)
        self.assertEqual(self.added, [a.text(0)])

    def test_right_press_on_plus_does_not_emit(self):
        p = self._center(self._tool("Base64"), 1)
        QTest.mouseClick(self.tree.viewport(), Qt.RightButton, Qt.NoModifier, p)
        _env.pump(20)
        self.assertEqual(self.added, [])

    def test_category_row_has_no_plus_and_selects(self):
        self.assertEqual(PlusDelegate.tool_name(self.tree.indexFromItem(self.cat, 1)), "")
        self.changes.clear()
        QTest.mouseClick(self.tree.viewport(), Qt.LeftButton, Qt.NoModifier, self._center(self.cat, 1))
        _env.pump(20)
        self.assertEqual(self.added, [])
        self.assertEqual(self.changes, [self.cat.text(0)])

    def _cell_image(self, item):
        self.tree.scrollToItem(item)
        _env.pump(10)
        rect = self.tree.visualRect(self.tree.indexFromItem(item, 1))
        return self.tree.viewport().grab(rect).toImage()

    @staticmethod
    def _ink(img, bg):
        n = 0
        for y in range(img.height()):
            for x in range(img.width()):
                c = img.pixelColor(x, y)
                if abs(c.red() - bg.red()) + abs(c.green() - bg.green()) + abs(c.blue() - bg.blue()) > 60:
                    n += 1
        return n

    def test_plus_drawn_faint_on_tool_rows_and_not_on_categories(self):
        bg = self.tree.palette().color(self.tree.viewport().backgroundRole())
        self.tree.setCurrentItem(None)
        self.tree.clearSelection()
        tool = self._tool("Base64")
        self.assertGreater(self._ink(self._cell_image(tool), bg), 3)
        self.assertEqual(self._ink(self._cell_image(self.cat), bg), 0)

    def test_hover_draws_button(self):
        self.tree.clearSelection()
        tool = self._tool("Base64")
        faint = self._cell_image(tool)
        _mouse(self.tree, QEvent.MouseMove, self._center(tool, 0), Qt.NoButton)
        _env.pump(20)
        self.assertEqual(self.delegate.hovered_index(), self.tree.indexFromItem(tool, 1))
        hot = self._cell_image(tool)
        self.assertNotEqual(faint, hot)
        _mouse(self.tree, QEvent.MouseMove, self.tree.visualItemRect(
            self.tree.itemBelow(tool)).center(), Qt.NoButton)
        _env.pump(20)
        self.assertEqual(self._cell_image(tool), faint)
        QApplication.sendEvent(self.tree.viewport(), QEvent(QEvent.Leave))
        self.assertFalse(self.delegate.hovered_index().isValid())

    def test_hover_follows_scroll(self):
        """Tekerle kaydırınca (imleç kıpırdamadan) düğme görünümü imlecin altındaki satıra geçer."""
        bar = self.tree.verticalScrollBar()
        bar.setValue(0)
        _env.pump(5)
        p = QPoint(100, 150)
        _mouse(self.tree, QEvent.MouseMove, p, Qt.NoButton)
        _env.pump(5)
        before = self.delegate.hovered_index()
        self.assertEqual(before, self.tree.indexAt(p).siblingAtColumn(1))
        self.assertGreater(bar.maximum(), 5)
        per_px = self.tree.verticalScrollMode() == QAbstractItemView.ScrollPerPixel
        step = 5 * ROW_HEIGHT if per_px else 5      # 5 satır
        bar.setValue(bar.value() + step)
        _env.pump(5)
        under = self.tree.indexAt(p).siblingAtColumn(1)
        self.assertNotEqual(under, before)
        self.assertEqual(self.delegate.hovered_index(), under)
        # imleç dışarıdayken kaydırma hover'ı geri getirmez
        QApplication.sendEvent(self.tree.viewport(), QEvent(QEvent.Leave))
        bar.setValue(0)
        _env.pump(5)
        self.assertFalse(self.delegate.hovered_index().isValid())

    def test_install_twice_on_same_tree_is_harmless(self):
        self.assertIs(self.delegate.install(self.tree), self.delegate)
        p = QPoint(100, 150)
        _mouse(self.tree, QEvent.MouseMove, p, Qt.NoButton)
        self.tree.verticalScrollBar().setValue(self.tree.verticalScrollBar().value() + 3)
        _env.pump(5)
        self.assertEqual(self.delegate.hovered_index(), self.tree.indexAt(p).siblingAtColumn(1))
        QTest.mouseClick(self.tree.viewport(), Qt.LeftButton, Qt.NoModifier,
                         self._center(self._tool("Base64"), 1))
        self.assertEqual(self.added, ["Base64"])           # tek bağlantı: tek sinyal

    def test_faint_plus_drawn_pixels_keep_3_to_1_contrast(self):
        """Çizilen soluk `+`'nın en koyu/açık pikseli zemine karşı en az 3:1 (açık ve koyu tema).
        Offscreen renk düzeni ipucunu yok sayar; tema, uygulama paletinin zemininden okunur."""
        app = QApplication.instance()
        old = app.palette()
        self.addCleanup(app.setPalette, old)
        self.tree.clearSelection()
        self.tree.setCurrentItem(None)
        QApplication.sendEvent(self.tree.viewport(), QEvent(QEvent.Leave))
        tool = self._tool("Base64")
        for dark, key in ((False, "light"), (True, "dark")):
            for bg_hex in theme.BACKGROUNDS[key][:2]:
                pal = QPalette(old)
                pal.setColor(QPalette.Base, QColor(bg_hex))
                app.setPalette(pal)
                _env.pump(10)
                self.assertEqual(theme.is_dark(), dark)
                img = self._cell_image(tool)
                bg = QColor(bg_hex)
                self.assertEqual(img.pixelColor(1, 1).name(), bg.name(), (key, bg_hex))
                br = PlusDelegate.button_rect(img.rect())
                best = max(theme.contrast(img.pixelColor(x, y), bg)
                           for x in range(br.left(), br.right() + 1)
                           for y in range(br.top(), br.bottom() + 1))
                self.assertGreaterEqual(best, 3.0, (key, bg_hex))

    def test_favorite_star_drawn(self):
        self.tree.clearSelection()
        bg = self.tree.palette().color(self.tree.viewport().backgroundRole())
        fav_child = self.fav.child(0)
        img = self._cell_image(fav_child)
        sr = PlusDelegate.star_rect(img.rect())
        self.assertGreater(sr.width(), 0)
        star = img.copy(sr)
        self.assertGreater(self._ink(star, bg), 0)
        plain = self._cell_image(self._tool("Base64")).copy(sr)
        self.assertEqual(self._ink(plain, bg), 0)

    def test_faint_plus_keeps_3_to_1_contrast_in_both_themes(self):
        for dark, key in ((False, "light"), (True, "dark")):
            fg = theme.color("muted", dark)
            for bg_hex in theme.BACKGROUNDS[key][:2]:
                bg = QColor(bg_hex)
                mix = QColor(round(fg.red() * FAINT_ALPHA + bg.red() * (1 - FAINT_ALPHA)),
                             round(fg.green() * FAINT_ALPHA + bg.green() * (1 - FAINT_ALPHA)),
                             round(fg.blue() * FAINT_ALPHA + bg.blue() * (1 - FAINT_ALPHA)))
                self.assertGreaterEqual(theme.contrast(mix, bg), 3.0, (key, bg_hex))

    def test_tooltip_on_plus_column(self):
        from PySide6.QtGui import QHelpEvent
        from PySide6.QtWidgets import QStyleOptionViewItem, QToolTip
        item = self._tool("Base64")
        pos = self._center(item, 1)
        ev = QHelpEvent(QEvent.ToolTip, pos, self.tree.viewport().mapToGlobal(pos))
        opt = QStyleOptionViewItem()
        idx = self.tree.indexFromItem(item, 1)
        self.assertTrue(self.delegate.helpEvent(ev, self.tree, opt, idx))
        QToolTip.hideText()


class ViewSwitchTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        self.vs = ViewSwitch()
        self.addCleanup(self.vs.deleteLater)
        self.seen = []
        self.vs.changed.connect(self.seen.append)

    def test_counts_in_texts(self):
        self.vs.set_counts(29, 94)
        self.assertEqual(self.vs.fav_btn.text(), "Favoriler (29)")
        self.assertEqual(self.vs.all_btn.text(), "Tümü (94)")
        self.assertEqual(self.vs.counts(), (29, 94))

    def test_exclusive_and_signal_on_click(self):
        self.assertEqual(self.vs.view(), "favorites")
        self.assertTrue(self.vs.fav_btn.isCheckable() and self.vs.all_btn.isCheckable())
        self.vs.all_btn.click()
        self.assertEqual(self.vs.view(), "all")
        self.assertTrue(self.vs.all_btn.isChecked())
        self.assertFalse(self.vs.fav_btn.isChecked())
        self.vs.all_btn.click()                       # tekli: kendini kaldırmaz
        self.assertTrue(self.vs.all_btn.isChecked())
        self.vs.fav_btn.click()
        self.assertEqual(self.seen, ["all", "favorites"])

    def test_set_view(self):
        self.vs.set_view("all")
        self.assertEqual(self.vs.view(), "all")
        self.vs.set_view("all")                       # değişmedi → sinyal yok
        self.vs.set_view("favorites", emit=False)
        self.assertEqual(self.vs.view(), "favorites")
        self.assertEqual(self.seen, ["all"])
        with self.assertRaises(ValueError):
            self.vs.set_view("x")

    def test_initial_view_argument(self):
        vs = ViewSwitch(view="all")
        self.addCleanup(vs.deleteLater)
        self.assertEqual(vs.view(), "all")


class QuickAddTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        self.reg = build_registry()
        self.qa = QuickAdd(_names_by_category(self.reg))
        self.addCleanup(self._close)
        self.opened, self.added = [], []
        self.qa.open_requested.connect(self.opened.append)
        self.qa.add_requested.connect(self.added.append)
        self.qa.popup_at(QPoint(100, 100))
        _env.pump(30)

    def _close(self):
        self.qa.close()
        self.qa.deleteLater()
        _env.pump(5)

    def _type(self, text):
        self.qa.edit.setText(text)
        _env.pump(5)

    def test_is_popup_with_all_tools_initially(self):
        self.assertTrue(self.qa.windowFlags() & Qt.Popup == Qt.Popup)
        self.assertTrue(self.qa.isVisible())
        self.assertEqual(len(self.qa.visible_names()), len(self.reg.all()))
        self.assertEqual(self.qa.edit.text(), "")

    def test_fold_filter_names(self):
        self._type("vigenere")
        self.assertEqual(self.qa.visible_names(), ["Vigenère"])
        self._type("SUTUN")
        self.assertEqual(self.qa.visible_names(), ["Sütun transpozisyonu"])
        self._type("zzz")
        self.assertEqual(self.qa.visible_names(), [])

    def test_category_word_start_match(self):
        self._type("ozet")
        hashes = [o.name for o in self.reg.by_category("Özet / Hash")]
        self.assertEqual(self.qa.visible_names(), hashes)
        self._type("as")                               # 2 harf: kategori eşleşmesi yok
        self.assertNotIn("Vigenère", self.qa.visible_names())

    def test_arrows_move_and_enter_opens(self):
        self._type("base")
        names = self.qa.visible_names()
        self.assertGreater(len(names), 2)
        self.assertEqual(self.qa.current_name(), names[0])
        QTest.keyClick(self.qa.edit, Qt.Key_Down)
        QTest.keyClick(self.qa.edit, Qt.Key_Down)
        QTest.keyClick(self.qa.edit, Qt.Key_Up)
        self.assertEqual(self.qa.current_name(), names[1])
        QTest.keyClick(self.qa.edit, Qt.Key_Return)
        _env.pump(10)
        self.assertEqual(self.opened, [names[1]])
        self.assertEqual(self.added, [])
        self.assertFalse(self.qa.isVisible())

    def test_shift_enter_adds(self):
        self._type("vig")
        QTest.keyClick(self.qa.edit, Qt.Key_Return, Qt.ShiftModifier)
        _env.pump(10)
        self.assertEqual(self.added, ["Vigenère"])
        self.assertEqual(self.opened, [])
        self.assertFalse(self.qa.isVisible())

    def test_enter_without_match_stays_open(self):
        self._type("zzz")
        QTest.keyClick(self.qa.edit, Qt.Key_Return)
        _env.pump(10)
        self.assertEqual(self.opened, [])
        self.assertTrue(self.qa.isVisible())

    def test_escape_closes(self):
        QTest.keyClick(self.qa.edit, Qt.Key_Escape)
        _env.pump(10)
        self.assertFalse(self.qa.isVisible())
        self.assertEqual(self.opened + self.added, [])

    def test_click_opens(self):
        self._type("bifid")
        it = self.qa.list.item(0)
        QTest.mouseClick(self.qa.list.viewport(), Qt.LeftButton, Qt.NoModifier,
                         self.qa.list.visualItemRect(it).center())
        _env.pump(10)
        self.assertEqual(self.opened, ["Bifid"])

    def test_set_names_and_reopen_clears(self):
        self._type("vig")
        self.qa.set_names({"Grup": ["Alpha", "Beta"]})
        self.assertEqual(self.qa.visible_names(), [])     # "vig" hâlâ yazılı
        self.qa.popup_at(QPoint(10, 10))
        _env.pump(10)
        self.assertEqual(self.qa.edit.text(), "")
        self.assertEqual(self.qa.visible_names(), ["Alpha", "Beta"])

    def test_page_keys_move_by_page(self):
        n = len(self.qa.visible_names())
        page = max(1, self.qa.list.height() // max(1, self.qa.list.sizeHintForRow(0)) - 1)
        self.assertGreater(page, 1)
        self.assertGreater(n, page * 2)
        self.assertEqual(self.qa.list.currentRow(), 0)
        QTest.keyClick(self.qa.edit, Qt.Key_PageDown)
        self.assertEqual(self.qa.list.currentRow(), page)
        QTest.keyClick(self.qa.edit, Qt.Key_PageDown)
        self.assertEqual(self.qa.list.currentRow(), 2 * page)
        QTest.keyClick(self.qa.edit, Qt.Key_PageUp)
        self.assertEqual(self.qa.list.currentRow(), page)
        for _ in range(n):
            QTest.keyClick(self.qa.edit, Qt.Key_PageDown)
        self.assertEqual(self.qa.list.currentRow(), n - 1)    # sonda durur
        for _ in range(n):
            QTest.keyClick(self.qa.edit, Qt.Key_PageUp)
        self.assertEqual(self.qa.list.currentRow(), 0)
        self.assertTrue(self.qa.isVisible())
        self.assertEqual(self.opened + self.added, [])

    def test_set_names_lists_duplicate_name_once(self):
        self.qa.set_names({"A": ["x"], "B": ["x", "y"]})
        self.assertEqual(self.qa.visible_names(), ["x", "y"])
        self._type("x")
        self.assertEqual(self.qa.visible_names(), ["x"])

    def test_set_names_none_is_empty(self):
        self.qa.set_names(None)
        self.assertEqual(self.qa.visible_names(), [])
        qa = QuickAdd(None)
        self.addCleanup(qa.deleteLater)
        self.assertEqual(qa.visible_names(), [])

    def test_popup_stays_on_screen(self):
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.qa.popup_at(QPoint(screen.right() + 500, screen.bottom() + 500))
        _env.pump(10)
        self.assertTrue(screen.contains(self.qa.frameGeometry().topLeft()))


if __name__ == "__main__":
    unittest.main()
