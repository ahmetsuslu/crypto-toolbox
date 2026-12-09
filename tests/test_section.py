"""gui/section.py: bölüm başlık şeridi, istatistik etiketi, hata bandı, çıktıda arama (UX planı Aşama 3-4)."""
from tests import _env

import time
import unittest
from unittest import mock

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QAction, QKeyEvent, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QPlainTextEdit, QSizePolicy, QTextEdit,
                               QToolButton, QVBoxLayout, QWidget)

from gui import section, theme
from gui.rich_output import RichOutput
from gui.section import (ErrorBand, FindBar, SectionHeader, StatsLabel, selection_summary,
                         short_stats)

FULL = ("11 karakter  ·  10 harf  ·  0 rakam  ·  1 boşluk  ·  1 satır  ·  "
        "8 benzersiz  ·  en sık: 'l' ×3")


def _host(*widgets, width=600, height=None):
    """Bileşenleri tek bir (ekranda görünmeyen) pencereye yerleştirir ve gösterir."""
    host = QWidget()
    lay = QVBoxLayout(host)
    for w in widgets:
        lay.addWidget(w)
    host.resize(width, height or 300)
    _env.show_hidden(host, 60)
    return host


def _close(host):
    host.close()
    host.deleteLater()
    _env.pump(5)


def _text_stats(s):
    from gui.main_window import MainWindow
    return MainWindow._text_stats(s)


# ------------------------------------------------------------------ StatsLabel
class ShortStatsTest(unittest.TestCase):
    def test_shortens_main_window_stats_line(self):
        self.assertEqual(short_stats(FULL), "11 kr · 8 benzersiz")
        self.assertEqual(short_stats(_text_stats("Hello World")), "11 kr · 8 benzersiz")

    def test_empty_and_unknown_formats_stay(self):
        self.assertEqual(short_stats("boş"), "boş")
        self.assertEqual(short_stats(_text_stats("")), "boş")
        self.assertEqual(short_stats("—"), "—")
        self.assertEqual(short_stats(""), "")

    def test_selection_prefix_is_kept(self):
        self.assertEqual(short_stats("seçim: 12 kr  ·  " + FULL), "seçim: 12 kr · 11 kr · 8 benzersiz")


class StatsLabelTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        self.lab = StatsLabel()
        self.host = _host(self.lab, width=900)
        self.addCleanup(_close, self.host)

    def test_wide_shows_full_narrow_shows_short_tooltip_always_full(self):
        self.lab.set_stats(FULL)
        _env.pump(20)
        self.assertEqual(self.lab.shown_text(), FULL)
        self.assertEqual(self.lab.toolTip(), FULL)
        self.host.resize(140, 100)
        _env.pump(40)
        self.assertLess(self.lab.width(), self.lab.fontMetrics().horizontalAdvance(FULL))
        self.assertEqual(self.lab.shown_text(), "11 kr · 8 benzersiz")
        self.assertEqual(self.lab.toolTip(), FULL)
        self.host.resize(900, 100)
        _env.pump(40)
        self.assertEqual(self.lab.shown_text(), FULL)

    def test_very_narrow_drops_trailing_parts_of_short_form(self):
        self.lab.set_stats("seçim: 6 kr  ·  " + FULL)
        fm = self.lab.fontMetrics()
        self.host.resize(fm.horizontalAdvance("seçim: 6 kr · 11 kr") + 40, 100)
        _env.pump(40)
        self.assertEqual(self.lab.shown_text(), "seçim: 6 kr · 11 kr")
        self.host.resize(fm.horizontalAdvance("seçim: 6 kr") + 30, 100)
        _env.pump(40)
        self.assertEqual(self.lab.shown_text(), "seçim: 6 kr")
        self.assertEqual(self.lab.toolTip(), "seçim: 6 kr  ·  " + FULL)
        # Hiçbir biçim sığmazsa kırpık sayı yerine boş kalır; ipucu yine tam
        self.lab.setFixedWidth(fm.horizontalAdvance("seç"))
        _env.pump(40)
        self.assertEqual(self.lab.shown_text(), "")
        self.assertEqual(self.lab.toolTip(), "seçim: 6 kr  ·  " + FULL)
        self.assertEqual(self.lab.full_text(), "seçim: 6 kr  ·  " + FULL)

    def test_explicit_short_form_and_settext_compat(self):
        self.lab.set_stats("uzun bir satır " * 20, "kısa")
        self.host.resize(120, 100)
        _env.pump(40)
        self.assertEqual(self.lab.shown_text(), "kısa")
        self.assertEqual(self.lab.full_text(), "uzun bir satır " * 20)
        # Mevcut çağrı yerleri setText kullanır: kısa biçim kendiliğinden türetilir
        self.lab.setText(FULL)
        _env.pump(20)
        self.assertEqual(self.lab.shown_text(), "11 kr · 8 benzersiz")
        self.assertEqual(self.lab.toolTip(), FULL)

    def test_text_returns_full_line_even_when_short_form_is_shown(self):
        # Mevcut çağrı yerleri ve testler in_stats.text() == _text_stats(...) bekler
        full = _text_stats("Hello World")
        self.host.resize(140, 100)
        _env.pump(40)
        self.lab.setText(full)
        _env.pump(20)
        self.assertEqual(self.lab.shown_text(), "11 kr · 8 benzersiz")
        self.assertEqual(self.lab.text(), full)
        self.lab.setFixedWidth(self.lab.fontMetrics().horizontalAdvance("1"))
        _env.pump(40)
        self.assertEqual(self.lab.shown_text(), "")
        self.assertEqual(self.lab.text(), full)
        self.lab.set_stats("")
        self.assertEqual(self.lab.text(), "")

    def test_does_not_force_minimum_width_and_is_selectable(self):
        self.lab.set_stats(FULL)
        self.assertLessEqual(self.lab.minimumSizeHint().width(), 40)
        self.assertEqual(self.lab.sizePolicy().horizontalPolicy(), QSizePolicy.Ignored)
        self.assertTrue(self.lab.textInteractionFlags() & Qt.TextSelectableByMouse)

    def test_font_size_and_muted_color_follow_theme(self):
        self.assertEqual(self.lab.font().pixelSize(), theme.STATS_PX)
        self.assertIn(theme.css("muted"), self.lab.styleSheet())
        with mock.patch("gui.theme.is_dark", return_value=not theme.is_dark()):
            theme.notifier().changed.emit()
            self.assertIn(theme.css("muted"), self.lab.styleSheet())
        theme.notifier().changed.emit()
        self.assertIn(theme.css("muted"), self.lab.styleSheet())


# --------------------------------------------------------------- SectionHeader
class SectionHeaderTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()

    def _six(self, hdr):
        acts = [QAction(t, hdr) for t in ("BÜYÜK", "küçük", "Boşlukları sil", "Pano'ya",
                                          "Girdiyi temizle", "Kopyala")]
        hdr.add_actions(acts[:3])
        hdr.add_separator()
        for a in acts[3:]:
            hdr.add_action(a)
        return acts

    def test_title_set_and_get(self):
        hdr = SectionHeader("Girdi")
        self.assertEqual(hdr.title(), "Girdi")
        hdr.set_title("Çıktı")
        self.assertEqual(hdr.title(), "Çıktı")
        self.assertGreaterEqual(hdr.title_label.font().weight(), 600)   # yarı kalın
        hdr.deleteLater()

    def test_add_action_returns_tool_button_at_least_24px(self):
        hdr = SectionHeader("Çıktı")
        host = _host(hdr)
        self.addCleanup(_close, host)
        a = QAction("Kopyala", hdr)
        btn = hdr.add_action(a)
        self.assertIsInstance(btn, QToolButton)
        self.assertIs(btn.defaultAction(), a)
        _env.pump(30)
        self.assertGreaterEqual(btn.height(), 24)
        self.assertGreaterEqual(btn.minimumHeight(), 24)
        got = []
        a.triggered.connect(lambda: got.append(1))
        QTest.mouseClick(btn, Qt.LeftButton)
        self.assertEqual(got, [1])
        w = QLabel("x")
        hdr.add_widget(w)
        self.assertIs(w.parentWidget(), hdr.toolbar)

    def test_six_actions_overflow_at_150px_and_remain_reachable(self):
        hdr = SectionHeader("Girdi")
        host = QWidget()
        lay = QHBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(hdr)
        acts = self._six(hdr)
        hdr.stats.set_stats(FULL)
        host.resize(900, 40)
        _env.show_hidden(host, 60)
        self.addCleanup(_close, host)
        ext = hdr.toolbar.findChild(QToolButton, "qt_toolbar_ext_button")
        self.assertFalse(ext is not None and ext.isVisible(), "geniş şeritte taşma düğmesi olmamalı")
        host.resize(150, 40)
        _env.pump(60)
        self.assertLessEqual(hdr.width(), 150)
        ext = hdr.toolbar.findChild(QToolButton, "qt_toolbar_ext_button")
        self.assertIsNotNone(ext)
        self.assertTrue(ext.isVisible(), "sığmayan eylemler için » düğmesi görünmeli")
        shown = {a for a in acts if hdr.toolbar.widgetForAction(a) is not None
                 and hdr.toolbar.widgetForAction(a).isVisible()}
        self.assertLess(len(shown), len(acts))
        menu = ext.menu()
        self.assertIsNotNone(menu)
        in_menu = set(menu.actions())
        for a in acts:
            self.assertTrue(a in shown or a in in_menu, f"{a.text()} erişilebilir değil")

    def test_header_does_not_grow_window_minimum_width(self):
        hdr = SectionHeader("Çıktı")
        self._six(hdr)
        hdr.stats.set_stats(FULL * 3)
        host = _host(hdr, width=900)
        self.addCleanup(_close, host)
        self.assertLessEqual(hdr.minimumSizeHint().width(), 200)
        self.assertLessEqual(host.minimumSizeHint().width(), 220)
        self.assertNotEqual(hdr.sizePolicy().horizontalPolicy(), QSizePolicy.Fixed)
        self.assertNotEqual(hdr.sizePolicy().horizontalPolicy(), QSizePolicy.Minimum)

    def test_badge_show_hide_and_role_colors(self):
        hdr = SectionHeader("Çıktı")
        host = _host(hdr)
        self.addCleanup(_close, host)
        self.assertFalse(hdr.badge.isVisible())
        self.assertEqual(hdr.badge_text(), "")
        hdr.set_badge("güncel değil — Ctrl+Enter")
        _env.pump(20)
        self.assertTrue(hdr.badge.isVisible())
        self.assertEqual(hdr.badge_text(), "güncel değil — Ctrl+Enter")
        css = hdr.badge.styleSheet()
        self.assertIn(theme.css("warn"), css)
        self.assertIn(theme.css("warn_bg"), css)
        hdr.set_badge("hata", role="err")
        self.assertIn(theme.css("err"), hdr.badge.styleSheet())
        self.assertIn(theme.css("err_bg"), hdr.badge.styleSheet())
        hdr.set_badge("bilgi", role="link")
        self.assertIn(theme.css("info_bg"), hdr.badge.styleSheet())
        with mock.patch("gui.theme.is_dark", return_value=not theme.is_dark()):
            theme.notifier().changed.emit()
            self.assertIn(theme.css("info_bg"), hdr.badge.styleSheet())
        theme.notifier().changed.emit()
        hdr.set_badge(None)
        _env.pump(20)
        self.assertFalse(hdr.badge.isVisible())
        self.assertEqual(hdr.badge_text(), "")
        hdr.set_badge("x")
        hdr.set_badge("")
        self.assertTrue(hdr.badge.isHidden())

    def test_badge_shortens_in_narrow_header_without_growing_minimum(self):
        hdr = SectionHeader("Çıktı")
        self._six(hdr)
        host = QWidget()
        lay = QHBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(hdr)
        host.resize(900, 40)
        _env.show_hidden(host, 60)
        self.addCleanup(_close, host)
        before = hdr.minimumSizeHint().width()
        hdr.set_badge("güncel değil — Ctrl+Enter")
        _env.pump(40)
        self.assertEqual(hdr.badge.text(), "güncel değil — Ctrl+Enter")
        fm = hdr.badge.fontMetrics()
        self.assertLessEqual(hdr.minimumSizeHint().width(),
                             before + fm.horizontalAdvance("güncel değil") + 30)
        host.resize(hdr.minimumSizeHint().width(), 40)
        _env.pump(60)
        self.assertEqual(hdr.badge.text(), "güncel değil")
        self.assertEqual(hdr.badge.toolTip(), "güncel değil — Ctrl+Enter")
        self.assertEqual(hdr.badge_text(), "güncel değil — Ctrl+Enter")
        self.assertGreaterEqual(hdr.badge.width(), fm.horizontalAdvance("güncel değil"))

    def test_stats_is_stats_label_on_the_right(self):
        hdr = SectionHeader("Girdi")
        self.assertIsInstance(hdr.stats, StatsLabel)
        hdr.stats.set_stats("boş")
        host = _host(hdr, width=700)
        self.addCleanup(_close, host)
        self.assertGreater(hdr.stats.geometry().left(), hdr.toolbar.geometry().left())
        self.assertTrue(hdr.stats.alignment() & Qt.AlignRight)


# ------------------------------------------------------------------- ErrorBand
class ErrorBandTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        self.band = ErrorBand()
        self.out = QPlainTextEdit()
        self.host = _host(self.band, self.out, width=500, height=500)
        self.addCleanup(_close, self.host)

    def test_hidden_by_default_and_object_name(self):
        self.assertEqual(self.band.objectName(), "errorBand")
        self.assertFalse(self.band.isVisible())
        self.assertFalse(self.band.is_active())
        self.assertEqual(self.band.text(), "")

    def test_show_and_clear(self):
        self.band.show_error("⚠ Hata: geçersiz hex", "Yalnız 0-9 a-f kullanın")
        _env.pump(20)
        self.assertTrue(self.band.isVisible())
        self.assertTrue(self.band.is_active())
        self.assertIn("⚠ Hata: geçersiz hex", self.band.text())
        self.assertIn("Yalnız 0-9 a-f kullanın", self.band.text())
        self.band.clear()
        _env.pump(20)
        self.assertFalse(self.band.isVisible())
        self.assertFalse(self.band.is_active())
        self.assertEqual(self.band.text(), "")

    def test_message_is_shown_verbatim_without_hint(self):
        msg = "⚠ Hata: Non-hexadecimal digit found\n\n💡 İpucu: Hex yalnız 0-9 a-f içerir."
        self.band.show_error(msg)
        self.assertEqual(self.band.text(), msg)

    def test_long_message_not_clipped_grows_to_about_six_lines_then_scrolls(self):
        self.band.show_error("kısa")
        _env.pump(20)
        h1 = self.band.height()
        long = ("Hata ayrıntısı " + "0123456789abcdef" * 10 + " ") * 30
        long = long[:5000]
        self.assertEqual(len(long), 5000)
        self.band.show_error(long)
        _env.pump(40)
        view = self.band.view
        self.assertEqual(view.toPlainText(), long)                 # kırpılmadan
        self.assertEqual(self.band.text(), long)
        line = view.fontMetrics().lineSpacing()
        self.assertGreater(self.band.height(), h1)
        self.assertLessEqual(view.height(), 7 * line + 20)          # ~6 satırda durur
        self.assertGreaterEqual(view.height(), 5 * line)
        sb = view.verticalScrollBar()
        self.assertGreater(sb.maximum(), 0)                          # fazlası kaydırılır
        self.assertEqual(view.lineWrapMode(), QTextEdit.WidgetWidth)
        self.assertEqual(view.horizontalScrollBar().maximum(), 0)   # yatayda taşmaz
        sb.setValue(sb.maximum())
        cur = view.cursorForPosition(view.viewport().rect().bottomLeft())
        self.assertGreater(cur.position(), 4500)                   # sona kadar erişilir

    def test_text_is_selectable_and_wraps(self):
        self.band.show_error("seçilebilir hata")
        view = self.band.view
        self.assertTrue(view.isReadOnly())
        self.assertTrue(view.textInteractionFlags() & Qt.TextSelectableByMouse)
        self.assertTrue(view.textInteractionFlags() & Qt.TextSelectableByKeyboard)

    def test_theme_colors_and_contrast(self):
        self.band.show_error("x")
        for dark in (False, True):
            self.assertGreaterEqual(theme.contrast(theme.css("err", dark), theme.css("err_bg", dark)), 4.5)
        self.assertIn(theme.css("err_bg"), self.band.styleSheet())
        self.assertIn(theme.css("err"), self.band.view.styleSheet())
        _env.pump(20)
        self.assertEqual(self.band.view.palette().color(self.band.view.foregroundRole()).name(),
                         theme.css("err"))
        with mock.patch("gui.theme.is_dark", return_value=not theme.is_dark()):
            theme.notifier().changed.emit()
            self.assertIn(theme.css("err_bg"), self.band.styleSheet())
            self.assertIn(theme.css("err"), self.band.view.styleSheet())
        theme.notifier().changed.emit()

    def test_copy_button_copies_full_text(self):
        long = "uzun " * 2000
        self.band.show_error(long, "ipucu")
        self.assertEqual(self.band.copy_btn.text(), "Hatayı kopyala")

        class Clip:
            text = None

            def setText(self, t):
                Clip.text = t
        with mock.patch.object(section.QApplication, "clipboard", return_value=Clip()):
            QTest.mouseClick(self.band.copy_btn, Qt.LeftButton)
        self.assertEqual(Clip.text, self.band.text())
        self.assertTrue(Clip.text.startswith(long))


# --------------------------------------------------------------------- FindBar
class FindBarTest(unittest.TestCase):
    TEXT = "attack at dawn\nAttack AT dusk\nno match here\nATTACK"

    def _make(self, target):
        self.target = target
        self.bar = FindBar(target)
        self.host = _host(self.bar, target, width=600, height=400)
        self.addCleanup(_close, self.host)

    def setUp(self):
        _env.qapp()
        self._make(QPlainTextEdit())
        self.target.setPlainText(self.TEXT)

    def _search(self, s):
        self.bar.edit.setText(s)
        return self.bar.count()

    def _sel(self):
        return self.target.textCursor().selectedText()

    def test_hidden_by_default_open_close(self):
        self.assertFalse(self.bar.isVisible())
        self.bar.open()
        _env.pump(20)
        self.assertTrue(self.bar.isVisible())
        self.bar.close_bar()
        _env.pump(20)
        self.assertFalse(self.bar.isVisible())
        self.assertEqual(self.target.extraSelections(), [])
        self.assertEqual(self.bar.count(), 0)
        self.assertEqual(self.bar.current_index(), 0)

    def test_open_takes_selected_text_and_focuses(self):
        self.host.activateWindow()
        cur = self.target.textCursor()
        cur.setPosition(15)
        cur.setPosition(21, QTextCursor.KeepAnchor)
        self.target.setTextCursor(cur)
        self.assertEqual(self._sel(), "Attack")
        self.bar.open()
        _env.pump(30)
        self.assertEqual(self.bar.edit.text(), "Attack")
        self.assertEqual(self.bar.edit.selectedText(), "Attack")
        self.assertTrue(self.bar.edit.hasFocus() or not self.host.isActiveWindow())
        self.assertEqual(self.bar.count(), 3)
        self.assertEqual(self.bar.current_index(), 2)          # seçili eşleşmeden başlar

    def _select(self, start, end):
        cur = self.target.textCursor()
        cur.setPosition(start)
        cur.setPosition(end, QTextCursor.KeepAnchor)
        self.target.setTextCursor(cur)

    def test_reopen_with_same_selected_text_searches_again(self):
        self.target.setPlainText("abc xx abc yy abc")
        self._select(0, 3)
        self.bar.open()
        self.assertEqual((self.bar.count(), self.bar.current_index()), (3, 1))
        self.bar.close_bar()
        self.assertEqual(self.bar.count(), 0)
        self._select(7, 10)                                     # aynı metin, ikinci eşleşme
        self.bar.open()
        _env.pump(30)
        self.assertEqual(self.bar.count(), 3)
        self.assertEqual(self.bar.current_index(), 2)          # seçim çapası uygulanır
        self.assertEqual(self.bar.counter.text(), "2/3")
        self.assertEqual(len(self.target.extraSelections()), 3)
        # açıkken aynı metnin başka bir eşleşmesini seçip yeniden açmak da çapayı uygular
        self._select(14, 17)
        self.bar.open()
        self.assertEqual(self.bar.current_index(), 3)

    def test_close_releases_own_match_selection_but_keeps_user_selection(self):
        self.bar.open()
        self._search("at")
        self.bar.find_next()
        self.assertTrue(self.target.textCursor().hasSelection())
        end = self.target.textCursor().selectionEnd()
        self.bar.close_bar()
        cur = self.target.textCursor()
        self.assertFalse(cur.hasSelection(), "kapanınca aramanın seçtiği eşleşme seçili kalmamalı")
        self.assertEqual(cur.position(), end)                  # imleç eşleşmenin sonunda
        self.assertEqual(selection_summary(self.target), "")
        # Arama sürerken kullanıcı kendisi başka bir şey seçtiyse seçimine dokunulmaz
        self.bar.open()
        self._search("dawn")
        self._select(0, 6)
        self.bar.close_bar()
        self.assertEqual(self._sel(), "attack")
        self.assertEqual(selection_summary(self.target), "seçim: 6 kr")

    def test_modified_enter_reaches_window_shortcuts(self):
        from PySide6.QtGui import QShortcut, QKeySequence
        # Değiştiricisiz Enter / Shift+Enter / Esc kutuda kalır; Ctrl'li olanlar kalmaz
        self.bar.open()
        for key, mods, mine in ((Qt.Key_Return, Qt.NoModifier, True),
                                (Qt.Key_Enter, Qt.KeypadModifier, True),
                                (Qt.Key_Return, Qt.ShiftModifier, True),
                                (Qt.Key_Escape, Qt.NoModifier, True),
                                (Qt.Key_Return, Qt.ControlModifier, False),
                                (Qt.Key_Enter, Qt.ControlModifier | Qt.KeypadModifier, False),
                                (Qt.Key_Return, Qt.ControlModifier | Qt.ShiftModifier, False),
                                (Qt.Key_Escape, Qt.ShiftModifier, False)):
            with self.subTest(key=key, mods=mods):
                ev = QKeyEvent(QEvent.ShortcutOverride, key, mods)
                ev.ignore()
                _env.qapp().sendEvent(self.bar.edit, ev)
                self.assertEqual(ev.isAccepted(), mine)
        if _env.REAL:               # gerçek tuş: etkin pencere gerekir (offscreen düz show)
            return
        fired = []
        for k in ("Ctrl+Return", "Ctrl+Shift+Return"):
            sc = QShortcut(QKeySequence(k), self.host)
            sc.activated.connect(lambda k=k: fired.append(k))
        self.host.hide()
        self.host.setAttribute(Qt.WA_DontShowOnScreen, False)
        self.host.show()
        self.host.activateWindow()
        _env.pump(50)
        self.bar.open()
        self._search("attack")
        QTest.keyClick(self.bar.edit, Qt.Key_Return, Qt.ControlModifier)
        QTest.keyClick(self.bar.edit, Qt.Key_Return, Qt.ControlModifier | Qt.ShiftModifier)
        self.assertEqual(fired, ["Ctrl+Return", "Ctrl+Shift+Return"])
        self.assertEqual(self.bar.current_index(), 1)          # arama ilerlemedi
        QTest.keyClick(self.bar.edit, Qt.Key_Return)
        self.assertEqual(self.bar.current_index(), 2)

    def test_search_is_deferred_by_text_size(self):
        self.bar.open()
        self.bar.edit.setText("dawn")
        self.assertTrue(self.bar.search_pending())
        self.assertEqual(self.bar._timer.interval(), section.SEARCH_DELAY_MS)
        self.assertEqual(self.bar.count(), 1)
        self.target.setPlainText("attack at dawn " * (section.BIG_TEXT // 10))
        self.bar.edit.setText("daw")
        t0 = time.monotonic()
        self.assertEqual(self.bar._timer.interval(), section.SEARCH_DELAY_BIG_MS)
        _env.pump(30)
        if (time.monotonic() - t0) * 1000 < section.SEARCH_DELAY_BIG_MS - 50:
            self.assertTrue(self.bar.search_pending(), "büyük metinde arama hemen yapılmamalı")
        self.assertEqual(self.bar.count(), section.BIG_TEXT // 10)

    def test_counter_next_prev_and_wrap(self):
        self.bar.open()
        self.assertEqual(self._search("attack"), 3)
        self.assertEqual(self.bar.current_index(), 1)
        self.assertEqual(self.bar.counter.text(), "1/3")
        self.assertEqual(self._sel(), "attack")
        self.bar.find_next()
        self.assertEqual(self.bar.current_index(), 2)
        self.assertEqual(self._sel(), "Attack")
        self.bar.find_next()
        self.assertEqual((self.bar.current_index(), self._sel()), (3, "ATTACK"))
        self.assertEqual(self.bar.counter.text(), "3/3")
        self.bar.find_next()                                    # sarma: sondan başa
        self.assertEqual(self.bar.current_index(), 1)
        self.bar.find_prev()                                    # sarma: baştan sona
        self.assertEqual(self.bar.current_index(), 3)
        self.bar.find_prev()
        self.assertEqual(self.bar.current_index(), 2)

    def test_no_match_and_empty_needle(self):
        self.bar.open()
        self.assertEqual(self._search("zebra"), 0)
        self.assertEqual(self.bar.current_index(), 0)
        self.assertEqual(self.bar.counter.text(), "0/0")
        self.bar.find_next()                                    # eşleşme yokken sessizce bir şey yapmaz
        self.assertEqual(self.bar.current_index(), 0)
        self.assertEqual(self._search(""), 0)
        self.assertEqual(self.bar.counter.text(), "")
        self.assertEqual(self.target.extraSelections(), [])

    def test_all_matches_highlighted_active_distinct(self):
        self.bar.open()
        self._search("at")
        sels = self.target.extraSelections()
        self.assertEqual(len(sels), self.bar.count())
        self.assertEqual(self.bar.count(), 6)       # attack, at, Attack, AT, match, ATTACK
        bgs = [s.format.background().color().name() for s in sels]
        active = sels[self.bar.current_index() - 1]
        self.assertEqual(active.cursor.selectionStart(), self.target.textCursor().selectionStart())
        self.assertEqual(len(set(bgs)), 2)
        self.assertEqual(bgs.count(active.format.background().color().name()), 1)
        for s in sels:
            self.assertEqual(s.cursor.selectedText().lower(), "at")
        self.bar.find_next()
        sels = self.target.extraSelections()
        bgs2 = [s.format.background().color().name() for s in sels]
        self.assertNotEqual(bgs, bgs2)
        self.assertEqual(bgs2.index(sels[1].format.background().color().name()), 1)

    def test_highlight_colors_readable_in_both_themes(self):
        for dark in (False, True):
            mode = "dark" if dark else "light"
            all_bg, all_fg, act_bg, act_fg = section.find_colors(dark)
            self.assertGreaterEqual(theme.contrast(all_fg, all_bg), 4.5)
            self.assertGreaterEqual(theme.contrast(act_fg, act_bg), 4.5)
            self.assertNotEqual(all_bg.name(), act_bg.name())
            # vurgu zeminden ayırt edilebilir olmalı
            self.assertGreater(theme.contrast(all_bg, theme.BACKGROUNDS[mode][0]), 1.3)

    def test_counter_updates_when_target_text_changes(self):
        self.bar.open()
        self.assertEqual(self._search("dawn"), 1)
        self.target.appendPlainText("dawn DAWN")
        self.assertEqual(self.bar.count(), 3)
        self.assertEqual(self.bar.counter.text(), f"{self.bar.current_index()}/3")
        self.target.setPlainText("nothing")
        self.assertEqual(self.bar.count(), 0)
        self.assertEqual(self.bar.counter.text(), "0/0")
        self.assertEqual(self.target.extraSelections(), [])

    def test_turkish_dotted_dotless_i_folding(self):
        self.target.setPlainText("İSTANBUL istanbul ıstanbul Istanbul İstanbul")
        self.bar.open()
        self.assertEqual(self._search("istanbul"), 5)
        self.assertEqual(self._search("İSTANBUL"), 5)
        self.assertEqual(self._search("ıstanbul"), 5)
        self.target.setPlainText("Iğdır IĞDIR ığdır")
        self.assertEqual(self._search("ığdır"), 3)
        self.assertEqual(self._search("IĞDIR"), 3)

    def test_enter_shift_enter_and_escape_in_box(self):
        self.bar.open()
        self._search("attack")
        QTest.keyClick(self.bar.edit, Qt.Key_Return)
        self.assertEqual(self.bar.current_index(), 2)
        QTest.keyClick(self.bar.edit, Qt.Key_Enter)
        self.assertEqual(self.bar.current_index(), 3)
        QTest.keyClick(self.bar.edit, Qt.Key_Return, Qt.ShiftModifier)
        self.assertEqual(self.bar.current_index(), 2)
        QTest.keyClick(self.bar.edit, Qt.Key_Escape)
        _env.pump(20)
        self.assertFalse(self.bar.isVisible())

    def test_escape_wins_over_a_window_shortcut(self):
        from PySide6.QtGui import QShortcut, QKeySequence
        fired = []
        sc = QShortcut(QKeySequence(Qt.Key_Escape), self.host)
        sc.activated.connect(lambda: fired.append(1))
        self.host.activateWindow()
        _env.pump(30)
        self.bar.open()
        _env.pump(20)
        ev = QKeyEvent(QEvent.ShortcutOverride, Qt.Key_Escape, Qt.NoModifier)
        _env.qapp().sendEvent(self.bar.edit, ev)
        self.assertTrue(ev.isAccepted(), "Esc kutuda kalmalı (pencere kısayolu çalmamalı)")
        if not _env.REAL:           # gerçek tuş: etkin pencere gerekir (offscreen düz show)
            self.host.hide()
            self.host.setAttribute(Qt.WA_DontShowOnScreen, False)
            self.host.show()
            self.host.activateWindow()
            _env.pump(50)
            self.bar.open()
            QTest.keyClick(self.bar.edit, Qt.Key_Escape)
            _env.pump(20)
            self.assertFalse(self.bar.isVisible())
            self.assertEqual(fired, [])
            QTest.keyClick(self.target, Qt.Key_Escape)          # çubuk dışında pencere kısayolu çalışır
            self.assertEqual(fired, [1])

    def test_f3_shortcuts_only_while_open_and_widget_scoped(self):
        sc = self.bar.shortcuts()
        self.assertTrue(sc)
        for s in sc:
            self.assertEqual(s.context(), Qt.WidgetWithChildrenShortcut)
            self.assertFalse(s.isEnabled())
        self.assertEqual({s.key().toString() for s in sc}, {"F3", "Shift+F3"})
        self.assertEqual({s.parent() for s in sc}, {self.bar, self.target})
        self.bar.open()
        self._search("attack")
        for s in sc:
            self.assertTrue(s.isEnabled())
        nxt = [s for s in sc if s.key().toString() == "F3"]
        prv = [s for s in sc if s.key().toString() == "Shift+F3"]
        nxt[0].activated.emit()
        self.assertEqual(self.bar.current_index(), 2)
        prv[1].activated.emit()
        self.assertEqual(self.bar.current_index(), 1)
        self.bar.close_bar()
        for s in sc:
            self.assertFalse(s.isEnabled())

    @unittest.skipIf(_env.REAL, "etkin pencere gerekir; gerçek platformda ekranda pencere açılmaz")
    def test_f3_key_press_in_target_and_box(self):
        # offscreen'de WA_DontShowOnScreen'li pencere etkinleşmez; düz show() ekrana bir şey çizmez
        self.host.hide()
        self.host.setAttribute(Qt.WA_DontShowOnScreen, False)
        self.host.show()
        self.host.activateWindow()
        _env.pump(50)
        self.assertTrue(self.host.isActiveWindow())
        self.bar.open()
        self._search("attack")
        QTest.keyClick(self.bar.edit, Qt.Key_F3)
        self.assertEqual(self.bar.current_index(), 2)
        self.target.setFocus()
        _env.pump(20)
        QTest.keyClick(self.target, Qt.Key_F3)
        self.assertEqual(self.bar.current_index(), 3)
        QTest.keyClick(self.target, Qt.Key_F3, Qt.ShiftModifier)
        self.assertEqual(self.bar.current_index(), 2)
        self.bar.close_bar()
        QTest.keyClick(self.target, Qt.Key_F3)                 # kapalıyken F3 bir şey yapmaz
        self.assertEqual(self.bar.current_index(), 0)

    def test_buttons(self):
        self.bar.open()
        self._search("attack")
        QTest.mouseClick(self.bar.next_btn, Qt.LeftButton)
        self.assertEqual(self.bar.current_index(), 2)
        QTest.mouseClick(self.bar.prev_btn, Qt.LeftButton)
        self.assertEqual(self.bar.current_index(), 1)
        QTest.mouseClick(self.bar.close_btn, Qt.LeftButton)
        _env.pump(20)
        self.assertFalse(self.bar.isVisible())

    def test_large_text_typing_is_deferred_and_highlight_capped(self):
        big = ("attack at dawn " * 40000)[:500_000]
        self.target.setPlainText(big)
        self.bar.open()
        t0 = time.perf_counter()
        for ch in "at":
            self.bar.edit.insert(ch)            # yazım: arama ertelenir
        typing = time.perf_counter() - t0
        self.assertLess(typing, 0.1, "yazarken arayüz donmamalı")
        self.assertTrue(self.bar.search_pending())
        t0 = time.perf_counter()
        total = self.bar.count()                 # bekleyen aramayı hemen tamamlar
        took = time.perf_counter() - t0
        self.assertLess(took, 3.0)
        self.assertEqual(total, big.lower().count("at"))
        self.assertGreater(total, section.MAX_HIGHLIGHT)
        self.assertEqual(len(self.target.extraSelections()), section.MAX_HIGHLIGHT)
        self.assertEqual(self.bar.counter.text(), f"1/{section.MAX_HIGHLIGHT}+")
        self.assertIn(str(total), self.bar.counter.toolTip())
        # sınırın ötesindeki eşleşmelere de gidilebilir
        self.bar.find_prev()
        self.assertEqual(self.bar.current_index(), total)
        self.assertEqual(self._sel().lower(), "at")

    def test_navigation_beyond_highlight_limit(self):
        for text, needle, total in (("ab" * 3000, "ab", 3000), ("a" * 5001, "aa", 2500)):
            with self.subTest(needle=needle):
                self.target.setPlainText(text)
                self.target.moveCursor(QTextCursor.Start)
                self.bar.close_bar()
                self.bar.open()
                self.bar.edit.setText(needle)
                self.assertEqual(self.bar.count(), total)
                self.bar.find_prev()                                    # 1 → son
                self.assertEqual(self.bar.current_index(), total)
                self.assertEqual(self.target.textCursor().selectionStart(), 2 * (total - 1))
                self.bar.find_prev()
                self.assertEqual(self.bar.current_index(), total - 1)
                self.assertEqual(self.target.textCursor().selectionStart(), 2 * (total - 2))
                self.assertEqual(self._sel(), needle)
                self.bar.find_next()
                self.bar.find_next()                                    # sondan başa sarar
                self.assertEqual(self.bar.current_index(), 1)
                self.assertEqual(self.target.textCursor().selectionStart(), 0)
        # Seçimden açılış, vurgu sınırının ötesinde de doğru sırayı verir
        self.target.setPlainText("ab" * 3000)
        cur = self.target.textCursor()
        cur.setPosition(5000)
        cur.setPosition(5002, QTextCursor.KeepAnchor)
        self.target.setTextCursor(cur)
        self.bar.close_bar()
        self.bar.open()
        self.assertEqual(self.bar.current_index(), 2501)
        self.assertEqual(self.target.textCursor().selectionStart(), 5000)
        self.assertEqual(len(self.target.extraSelections()), section.MAX_HIGHLIGHT + 1)

    def test_opened_before_window_is_shown(self):
        out = QPlainTextEdit("attack at dawn")
        bar = FindBar(out)
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.addWidget(bar)
        lay.addWidget(out)
        bar.open()                                  # pencere henüz gösterilmedi
        bar.edit.setText("at")
        self.assertTrue(bar.is_open())
        _env.show_hidden(host, 60)
        self.addCleanup(_close, host)
        self.assertTrue(bar.isVisible())
        self.assertEqual(bar.count(), 2)
        self.assertEqual(len(out.extraSelections()), 2)
        self.assertEqual(bar.counter.text(), "1/2")
        bar.hide()                                  # doğrudan gizlemek de kapatır
        self.assertFalse(bar.is_open())
        self.assertEqual(out.extraSelections(), [])

    def test_pending_search_runs_by_itself(self):
        self.bar.open()
        self.bar.edit.setText("dawn")
        _env.pump(400)
        self.assertFalse(self.bar.search_pending())
        self.assertEqual(self.bar.count(), 1)


class FindBarRichOutputTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()
        self.out = RichOutput()
        self.bar = FindBar(self.out)
        self.host = _host(self.bar, self.out, width=600, height=400)
        self.addCleanup(_close, self.host)

    def test_works_with_qtextedit_richoutput(self):
        self.out.setPlainText("LEMON lemon 😀 Lemon\nyellowsubmarine lemon")
        self.bar.open()
        self.bar.edit.setText("lemon")
        self.assertEqual(self.bar.count(), 4)
        seen = []
        for _ in range(4):
            seen.append(self.out.textCursor().selectedText())
            self.bar.find_next()
        self.assertEqual(seen, ["LEMON", "lemon", "Lemon", "lemon"])   # emoji sonrası da hizalı
        sels = self.out.extraSelections()
        self.assertEqual([s.cursor.selectedText() for s in sels], ["LEMON", "lemon", "Lemon", "lemon"])

    def test_rich_render_counter_updates(self):
        self.out.setPlainText("abc")
        self.bar.open()
        self.bar.edit.setText("b")
        self.assertEqual(self.bar.count(), 1)
        self.out.setPlainText("b b b")
        self.assertEqual(self.bar.count(), 3)


class SelectionSummaryTest(unittest.TestCase):
    def setUp(self):
        _env.qapp()

    def test_selection_summary(self):
        for cls in (QPlainTextEdit, QTextEdit, RichOutput):
            ed = cls()
            ed.setPlainText("attack at dawn\n😀x")
            self.assertEqual(selection_summary(ed), "")
            cur = ed.textCursor()
            cur.setPosition(0)
            cur.setPosition(12, QTextCursor.KeepAnchor)
            ed.setTextCursor(cur)
            self.assertEqual(selection_summary(ed), "seçim: 12 kr")
            ed.selectAll()
            self.assertEqual(selection_summary(ed), "seçim: 17 kr")    # emoji tek karakter
            ed.deleteLater()
        _env.pump(5)


class VisualSmokeTest(unittest.TestCase):
    """Bileşenler birlikte bir pencerede kurulur; iki temada da çizilebilir."""

    def test_grab_in_light_and_dark(self):
        _env.qapp()
        host = QWidget()
        lay = QVBoxLayout(host)
        hdr = SectionHeader("Çıktı")
        for t in ("Girdiye taşı", "Pano'ya", "Kopyala", "Ara"):
            hdr.add_action(QAction(t, hdr))
        hdr.stats.set_stats(FULL)
        hdr.set_badge("güncel değil — Ctrl+Enter")
        band = ErrorBand()
        out = QPlainTextEdit()
        bar = FindBar(out)
        for w in (hdr, band, bar, out):
            lay.addWidget(w)
        host.resize(700, 400)
        _env.show_hidden(host, 60)
        self.addCleanup(_close, host)
        band.show_error("⚠ Hata: x")
        out.setPlainText("attack at dawn")
        bar.open()
        bar.edit.setText("at")
        bar.count()
        for dark in (False, True):
            with mock.patch("gui.theme.is_dark", return_value=dark):
                theme.notifier().changed.emit()
                _env.pump(20)
                self.assertFalse(host.grab().isNull())
                self.assertIn(theme.css("err_bg", dark), band.styleSheet())
        theme.notifier().changed.emit()


if __name__ == "__main__":
    unittest.main()
