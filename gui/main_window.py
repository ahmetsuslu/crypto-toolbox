"""Ana pencere: araç ağacı + girdi/parametre/çıktı panelleri."""
from __future__ import annotations

import html
import json
import math
import re
import unicodedata
from collections import Counter

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTreeWidget,
    QTreeWidgetItem, QPlainTextEdit, QLineEdit, QPushButton, QLabel,
    QScrollArea, QGroupBox, QCheckBox, QApplication, QDockWidget,
    QListWidget, QHeaderView, QComboBox, QMenu, QCompleter,
)
from PySide6.QtWidgets import QMessageBox
from PySide6.QtCore import Qt, QSettings, QTimer, QUrl, QStringListModel, QByteArray
from PySide6.QtGui import QFont, QDesktopServices, QAction, QTextCursor

from core.appdirs import settings_ini
from core.ops import build_registry
from core.version import APP_VERSION
from .param_panel import ParamPanel
from .pinboard import PinboardPanel
from .spiral_view import SpiralView
from .updater import UpdateChecker, RELEASES_URL, REPO_URL
from .rich_output import RichOutput
from .brute import BruteForceDialog
from .flow import FlowDialog


# ★ GSMG — favori araçların İLK varsayılan listesi. Kullanıcı ağaçta sağ-tıkla
# ekleyip çıkarabilir; seçimi QSettings'te "favorites" altında kalıcıdır.
GSMG_TOOLS = [
    "★ Otomatik analiz (Magic)",
    "OpenSSL AES (enc -pass)", "AES",
    "Beaufort", "Vigenère", "Bifid", "Hill", "Playfair", "ADFGVX",
    "Straddling checkerboard",
    "Spiral kodlama", "Taban / hex çevirici", "Süzme / ayrıştırma (her N'inci)",
    "★ Harf→rakam→büyük tamsayı→bayt (tek adım)", "Harf ↔ rakam eşlemesi",
    "İki sembollü ikili (a/b → metin)", "Büyük tamsayı ↔ bayt",
    "SHA-256", "MD5", "Hash (tüm algoritmalar)", "HMAC",
    "Base64", "Base58 (Bitcoin)", "Base16 / Hex", "A1Z26",
    "XOR (anahtarlı)",
    "Index of Coincidence", "Frekans analizi", "İngilizce skoru (χ²)",
]


def _fold(s: str) -> str:
    """Arama için katlama: büyük/küçük harf, Türkçe İ/I/ı ve aksanlar yok sayılır
    ('İkili' = 'ikili' = 'IKILI', 'Vigenère' = 'vigenere', 'Kırp' = 'kirp')."""
    s = s.replace("İ", "i").replace("I", "i").replace("ı", "i").lower()
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"Kripto Araç Kutusu — Crypto Toolbox v{APP_VERSION}")
        self.resize(1180, 760)
        self.registry = build_registry()
        self.current_op = None
        self.current_step = None   # düzenlenen reçete adımı (dict) ya da None
        self.recipe = []           # kök düğümler: [{op, values, input, result, error, children, parent}]
        self.recipe_src = ""       # reçetenin başlangıç girdisi (girdi kutusundan ayrı)
        self.favorites = self._load_favorites()   # ★ GSMG favori araçları (kullanıcı düzenler)
        self._item_for = {}        # id(node) -> QTreeWidgetItem
        self._node_by_id = {}      # id(node) -> node dict (UserRole'de id saklanır)
        self._manual_check = False
        self._update_label = None
        self._pinboard_msg = ""       # durum çubuğunda en son gösterilen pano uyarısı
        self._restore_params = None   # açılışta son araca yüklenecek kayıtlı parametreler
        self._restoring = False       # açılıştaki geri yükleme sürüyor (kayıtlı çıktı silinmesin)
        # Girdi YAZIMI sırasında reçeteyi her tuşta değil, yazım durunca bir kez çalıştır
        self._recipe_timer = QTimer(self)
        self._recipe_timer.setSingleShot(True)
        self._recipe_timer.setInterval(200)
        self._recipe_timer.timeout.connect(self._run_recipe_deferred)
        # Girdi/çıktı istatistikleri de her değişimde değil, değişim durunca bir kez sayılır
        # (çıktı parça parça yazılırken her parçada tüm metni saymak render'ı O(n²) yapar)
        self._in_stats_timer = QTimer(self)
        self._out_stats_timer = QTimer(self)
        for t in (self._in_stats_timer, self._out_stats_timer):
            t.setSingleShot(True)
            t.setInterval(150)
        self._in_stats_timer.timeout.connect(
            lambda: self.in_stats.setText(self._text_stats(self.input.toPlainText())))
        self._out_stats_timer.timeout.connect(
            lambda: self.out_stats.setText(self._text_stats(self.output.toPlainText())))
        self._build_ui()
        self._build_menu()
        self._populate_tree()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)

        # Sol: üstte araç ağacı (+ butonlu), altta reçete listesi
        tree_w = QWidget()
        lv = QVBoxLayout(tree_w)
        lv.setContentsMargins(6, 6, 6, 2)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Araç ara…")
        self.search.textChanged.connect(self._filter_tree)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(2)
        self.tree.setHeaderHidden(True)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.Fixed)
        self.tree.setColumnWidth(1, 26)
        self.tree.currentItemChanged.connect(self._on_select)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tool_menu)
        lv.addWidget(self.search)
        lv.addWidget(self.tree)
        self.count_lbl = QLabel()
        self.count_lbl.setStyleSheet("color:#888;")
        lv.addWidget(self.count_lbl)

        recipe_box = QGroupBox("🧪 Reçete / işlem ağacı")
        rlv = QVBoxLayout(recipe_box)
        rlv.setContentsMargins(6, 4, 6, 6)
        rlv.setSpacing(4)

        # --- araç seç + ekle satırı ---
        addrow = QHBoxLayout()
        addrow.setSpacing(4)
        self.recipe_pick = QComboBox()
        self.recipe_pick.setEditable(True)
        self.recipe_pick.setInsertPolicy(QComboBox.NoInsert)
        self.recipe_pick.addItems([o.name for o in self.registry.all()])
        self.recipe_pick.setCurrentIndex(-1)
        self.recipe_pick.lineEdit().setPlaceholderText("araç ara / seç…")
        # Öneri listesi _fold ile (Türkçe harf/aksan duyarsız) burada süzülür;
        # QCompleter'ın yerleşik eşleştirmesi 'ingilizce' → 'İngilizce' katlamasını yapamaz.
        self._pick_model = QStringListModel([o.name for o in self.registry.all()], self)
        comp = QCompleter(self._pick_model, self)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        comp.setCompletionMode(QCompleter.UnfilteredPopupCompletion)
        self.recipe_pick.setCompleter(comp)
        self.recipe_pick.lineEdit().textEdited.connect(self._filter_pick)
        self.add_root_btn = QPushButton("+ Kök")
        self.add_root_btn.setToolTip("Seçili aracı yeni bir KÖK adım olarak ekler.")
        self.add_root_btn.clicked.connect(lambda: self._add_picked(as_child=False))
        self.add_child_btn = QPushButton("⤷ Alt dal")
        self.add_child_btn.setToolTip("Seçili aracı, ağaçta seçili düğümün ÇOCUĞU olarak ekler "
                                      "(dallanma). Önce ağaçtan bir düğüm seçin.")
        self.add_child_btn.clicked.connect(lambda: self._add_picked(as_child=True))
        addrow.addWidget(self.recipe_pick, 1)
        addrow.addWidget(self.add_root_btn)
        addrow.addWidget(self.add_child_btn)
        rlv.addLayout(addrow)

        # --- ağaç ---
        self.recipe_tree = QTreeWidget()
        self.recipe_tree.setHeaderHidden(True)
        self.recipe_tree.setMinimumHeight(140)
        self.recipe_tree.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.recipe_tree.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.recipe_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.recipe_tree.customContextMenuRequested.connect(self._recipe_menu)
        self.recipe_tree.setToolTip(
            "Düğüme tıkla → girdi/param/çıktı ortada yüklenir; çocuk düğümün girdisi "
            "ebeveyninin çıktısıdır.\nDallandırmak için düğümü seç, üstten araç seçip "
            "'⤷ Alt dal' de (aynı düğüme 2+ çocuk = dal).\nSağ tık: ekle/taşı/sil.")
        self.recipe_tree.currentItemChanged.connect(self._load_node)
        rlv.addWidget(self.recipe_tree, 1)

        # --- taşı / sil satırı ---
        rrow = QHBoxLayout()
        rrow.setSpacing(4)
        self.step_up = QPushButton("↑")
        self.step_up.setToolTip("Düğümü kardeşleri arasında yukarı taşı")
        self.step_up.setMaximumWidth(34)
        self.step_up.clicked.connect(lambda: self._move_node(-1))
        self.step_down = QPushButton("↓")
        self.step_down.setToolTip("Düğümü kardeşleri arasında aşağı taşı")
        self.step_down.setMaximumWidth(34)
        self.step_down.clicked.connect(lambda: self._move_node(1))
        self.step_del = QPushButton("✕ Sil")
        self.step_del.setToolTip("Seçili düğümü (ve altındaki dalı) sil")
        self.step_del.clicked.connect(self._step_remove)
        self.recipe_run = QPushButton("▶ Çalıştır")
        self.recipe_run.clicked.connect(self._run_recipe)
        self.recipe_clear = QPushButton("Temizle")
        self.recipe_clear.clicked.connect(self._recipe_clear)
        rrow.addWidget(self.step_up); rrow.addWidget(self.step_down)
        rrow.addWidget(self.step_del); rrow.addStretch()
        rrow.addWidget(self.recipe_run); rrow.addWidget(self.recipe_clear)
        rlv.addLayout(rrow)

        left = QSplitter(Qt.Vertical)
        left.setObjectName("leftSplit")
        left.addWidget(tree_w)
        left.addWidget(recipe_box)
        left.setStretchFactor(0, 3)
        left.setStretchFactor(1, 2)
        self.left_split = left

        # Orta: girdi / parametreler / çıktı
        center = QWidget()
        cv = QVBoxLayout(center)
        cv.setContentsMargins(6, 6, 6, 6)

        # Genel anahtar çubuğu
        gk_row = QHBoxLayout()
        self.use_global_key = QCheckBox("Genel anahtar")
        self.use_global_key.setToolTip("İşaretliyse, anahtar isteyen araçların 'Anahtar' alanı "
                                       "otomatik bu değerle doldurulur.")
        self.global_key = QLineEdit()
        self.global_key.setPlaceholderText("Tüm anahtarlı araçlarda kullanılacak anahtar / parola")
        self.use_global_key.toggled.connect(self._apply_global_key)
        self.global_key.textChanged.connect(self._apply_global_key)
        gk_row.addWidget(self.use_global_key)
        gk_row.addWidget(self.global_key, 1)

        self.op_title = QLabel("Araç seçilmedi")
        f = self.op_title.font(); f.setBold(True); f.setPointSize(f.pointSize() + 2)
        self.op_title.setFont(f)
        self.op_desc = QLabel("")
        self.op_desc.setWordWrap(True)
        self.op_desc.setStyleSheet("color:#666;")

        in_box = QGroupBox("Girdi")
        inl = QVBoxLayout(in_box)
        in_tools = QHBoxLayout()
        self.to_upper_btn = QPushButton("BÜYÜK harf")
        self.to_lower_btn = QPushButton("küçük harf")
        self.strip_ws_btn = QPushButton("Boşlukları sil")
        self.to_upper_btn.setToolTip("Girdiyi büyük harfe çevirir")
        self.to_lower_btn.setToolTip("Girdiyi küçük harfe çevirir")
        self.strip_ws_btn.setToolTip("Girdideki tüm boşluk/satır sonlarını siler")
        self.to_upper_btn.clicked.connect(lambda: self._set_source_text(self.input.toPlainText().upper()))
        self.to_lower_btn.clicked.connect(lambda: self._set_source_text(self.input.toPlainText().lower()))
        self.strip_ws_btn.clicked.connect(
            lambda: self._set_source_text(re.sub(r"\s+", "", self.input.toPlainText())))
        self.pin_in_btn = QPushButton("📌 Panoya")
        self.pin_in_btn.setToolTip("Seçili (yoksa tüm) girdiyi sağdaki panoya ekler")
        self.pin_in_btn.clicked.connect(lambda: self._pin_from(self.input))
        for b in (self.to_upper_btn, self.to_lower_btn, self.strip_ws_btn, self.pin_in_btn):
            b.setMaximumWidth(120)
            in_tools.addWidget(b)
        in_tools.addStretch()
        self.input = QPlainTextEdit()
        self.input.setFont(mono)
        self.in_stats = QLabel("boş")
        self.in_stats.setStyleSheet("color:#888; font-size:11px;")
        self.in_stats.setTextInteractionFlags(Qt.TextSelectableByMouse)
        inl.addLayout(in_tools)
        inl.addWidget(self.input)
        inl.addWidget(self.in_stats)

        param_box = QGroupBox("Parametreler")
        pbl = QVBoxLayout(param_box)
        reset_row = QHBoxLayout()
        reset_row.addStretch()
        self.reset_btn = QPushButton("↺ Varsayılana sıfırla")
        self.reset_btn.setToolTip("Tüm parametreleri bu aracın varsayılan değerlerine döndürür")
        self.reset_btn.setMaximumWidth(180)
        self.reset_btn.clicked.connect(self._reset_params)
        reset_row.addWidget(self.reset_btn)
        pbl.addLayout(reset_row)
        self.params = ParamPanel()
        self.params.changed.connect(self._after_param_edit)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.params)
        scroll.setMinimumHeight(120)
        pbl.addWidget(scroll)

        btn_row = QHBoxLayout()
        self.run_btn = QPushButton("▶ Çalıştır")
        self.run_btn.clicked.connect(self.run_op)
        self.run_btn.setShortcut("Ctrl+Return")
        self.live_chk = QCheckBox("Canlı (otomatik çalıştır)")
        self.brute_btn = QPushButton("🔨 Tam Brute-Force")
        self.brute_btn.setToolTip("Girdiyi tüm algoritmalardan maksimum zincir derinliğiyle, "
                                  "panodaki her nesneyi anahtar olarak kullanarak geçirir; "
                                  "sonucu ayrı pencerede gösterir.")
        self.brute_btn.clicked.connect(self._run_brute)
        self.spiral_btn = QPushButton("🌀 Spiral görünüm")
        self.spiral_btn.setToolTip("Spiral kodlamayı ızgara olarak göster: satır-satır yerleşim + "
                                   "spiral okuma yolu (renk sırası) + iki okunuş")
        self.spiral_btn.clicked.connect(self._open_spiral_view)
        self.spiral_btn.setVisible(False)
        self.swap_btn = QPushButton("⇅ Çıktıyı girdiye taşı")
        self.swap_btn.clicked.connect(self._swap)
        self.pin_out_btn = QPushButton("📌 Çıktıyı panoya")
        self.pin_out_btn.setToolTip("Seçili (yoksa tüm) çıktıyı sağdaki panoya ekler")
        self.pin_out_btn.clicked.connect(lambda: self._pin_from(self.output))
        self.copy_btn = QPushButton("⧉ Çıktıyı kopyala")
        self.copy_btn.clicked.connect(self._copy)
        self.clear_btn = QPushButton("Temizle")
        self.clear_btn.clicked.connect(self._clear_io)
        # Girdi kutusuna yazan düğmeler: çocuk düğümde (salt-okunur girdi) devre dışı kalır
        self._input_writers = (self.to_upper_btn, self.to_lower_btn, self.strip_ws_btn,
                               self.swap_btn, self.clear_btn)
        btn_row.addWidget(self.run_btn)
        btn_row.addWidget(self.live_chk)
        btn_row.addWidget(self.brute_btn)
        btn_row.addStretch()
        btn_row.addWidget(self.spiral_btn)
        btn_row.addWidget(self.swap_btn)
        btn_row.addWidget(self.pin_out_btn)
        btn_row.addWidget(self.copy_btn)
        btn_row.addWidget(self.clear_btn)

        out_box = QGroupBox("Çıktı")
        outl = QVBoxLayout(out_box)
        self.output = RichOutput()
        self.output.flow_requested.connect(self._open_flow)
        self.out_stats = QLabel("boş")
        self.out_stats.setStyleSheet("color:#888; font-size:11px;")
        self.out_stats.setTextInteractionFlags(Qt.TextSelectableByMouse)
        outl.addWidget(self.output)
        outl.addWidget(self.out_stats)

        cv.addLayout(gk_row)
        cv.addWidget(self.op_title)
        cv.addWidget(self.op_desc)
        self.io_split = QSplitter(Qt.Vertical)
        self.io_split.setObjectName("ioSplit")
        self.io_split.addWidget(in_box)
        self.io_split.addWidget(param_box)
        self.io_split.addWidget(out_box)
        self.io_split.setStretchFactor(0, 2)
        self.io_split.setStretchFactor(1, 1)
        self.io_split.setStretchFactor(2, 3)
        cv.addWidget(self.io_split, 1)
        cv.addLayout(btn_row)

        self.main_split = QSplitter(Qt.Horizontal)
        self.main_split.setObjectName("mainSplit")
        self.main_split.addWidget(left)
        self.main_split.addWidget(center)
        self.main_split.setStretchFactor(0, 1)
        self.main_split.setStretchFactor(1, 4)
        self.main_split.setSizes([280, 900])
        self.setCentralWidget(self.main_split)

        # Sağ taraftaki kalıcı Pano
        self.pinboard = PinboardPanel()
        self.pinboard.send_to_input.connect(self._pin_to_input)
        self.pinboard.send_to_global_key.connect(self._set_global_key_from_pin)
        self.pinboard.storage_problem.connect(self._on_pinboard_problem)
        self.dock = QDockWidget("📌 Pano", self)
        self.dock.setObjectName("pinboardDock")
        self.dock.setWidget(self.pinboard)
        self.dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable)
        self.dock.setMinimumWidth(240)
        self.addDockWidget(Qt.RightDockWidgetArea, self.dock)

        # Girdi değişimi (tek araç ya da reçete kaynağı)
        self.input.textChanged.connect(self._on_input_changed)
        # Girdi/çıktı istatistikleri (karakter/harf/rakam/boşluk/satır + en sık karakter)
        self.input.textChanged.connect(self._in_stats_timer.start)
        self.output.textChanged.connect(self._out_stats_timer.start)
        self.statusBar().showMessage("Hazır")
        self._restore_window_state()
        # Normal çıkışta da kaydet (closeEvent tetiklenmese bile)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._save_state)

        # Güncelleme denetimi
        self.update_checker = UpdateChecker(self)
        self.update_checker.update_available.connect(self._on_update_available)
        self.update_checker.up_to_date.connect(self._on_up_to_date)
        self.update_checker.failed.connect(self._on_update_failed)
        QTimer.singleShot(1500, lambda: self._check_updates(manual=False))

    def _build_menu(self):
        bar = self.menuBar()
        helpm = bar.addMenu("Yardım")
        act_upd = QAction("Güncellemeleri denetle", self)
        act_upd.triggered.connect(lambda: self._check_updates(manual=True))
        act_repo = QAction("GitHub deposu", self)
        act_repo.triggered.connect(lambda: QDesktopServices.openUrl(QUrl(REPO_URL)))
        act_about = QAction("Hakkında", self)
        act_about.triggered.connect(self._about)
        helpm.addAction(act_upd)
        helpm.addAction(act_repo)
        helpm.addSeparator()
        helpm.addAction(act_about)

    # ------------------------------------------------------------- güncelleme
    def _check_updates(self, manual=False):
        self._manual_check = manual
        if manual:
            self.statusBar().showMessage("Güncellemeler denetleniyor…")
        self.update_checker.start()

    def _update_status(self, text, ms):
        """Güncelleme denetiminin sonucunu durum çubuğuna yazar. Kendiliğinden (açılıştaki)
        denetimin sonucu, ekranda hâlâ duran pano uyarısını ezmez: uyarı veri kaybıyla ilgilidir,
        denetim sonucu ise istenmeden gelen bir bilgidir (yeni sürüm bağlantısı yine eklenir)."""
        if (not self._manual_check and self._pinboard_msg
                and self.statusBar().currentMessage() == self._pinboard_msg):
            return
        self.statusBar().showMessage(text, ms)

    def _on_update_available(self, latest, url):
        # Uzak yanıt güvenilmez: sürüm biçiminde değilse (ör. vekil sunucunun HTML sayfası)
        # "yeni sürüm" sayılmaz; biçim uysa bile etikete (zengin metin) kaçışlanarak konur.
        latest = str(latest).strip()
        if len(latest) > 40 or not re.fullmatch(r"v?\d+(\.\d+){0,3}([-+.][0-9A-Za-z.+-]*)?", latest):
            self._on_update_failed("Sunucudan geçersiz sürüm yanıtı geldi")
            return
        latest = latest.lstrip("v")
        if self._update_label is None:
            self._update_label = QLabel()
            self._update_label.setOpenExternalLinks(True)
            self.statusBar().addPermanentWidget(self._update_label)
        self._update_label.setText(
            f'<a href="{html.escape(str(url), quote=True)}" style="color:#d9534f;">'
            f'🔔 Yeni sürüm v{html.escape(latest)} — indir</a>')
        self._update_status(f"Yeni sürüm mevcut: v{latest}", 6000)
        if self._manual_check:
            QMessageBox.information(self, "Güncelleme",
                                    f"Yeni sürüm mevcut: v{latest}\n"
                                    f"Mevcut sürüm: v{APP_VERSION}\n\nİndirmek için: {url}")
        self._manual_check = False

    def _on_up_to_date(self, cur):
        if self._update_label is not None:
            # Önceki denetimden kalan "yeni sürüm" bağlantısı artık geçerli değil
            self.statusBar().removeWidget(self._update_label)
            self._update_label.deleteLater()
            self._update_label = None
        self._update_status(f"✔ En güncel sürüm (v{cur})", 4000)
        if self._manual_check:
            QMessageBox.information(self, "Güncelleme",
                                    f"En güncel sürümü kullanıyorsunuz (v{cur}).")
        self._manual_check = False

    def _on_update_failed(self, err):
        self._update_status("Güncelleme denetimi başarısız (bağlantı yok?)", 4000)
        if self._manual_check:
            QMessageBox.warning(self, "Güncelleme",
                                f"Güncelleme denetimi başarısız:\n{err}")
        self._manual_check = False

    def _about(self):
        QMessageBox.about(self, "Hakkında",
                          f"<b>Kripto Araç Kutusu</b> v{APP_VERSION}<br><br>"
                          f"PySide6 tabanlı kripto/çözme araç kutusu.<br>"
                          f'<a href="{REPO_URL}">{REPO_URL}</a>')

    # ------------------------------------------------- girdi/çıktı istatistikleri
    @staticmethod
    def _text_stats(s: str) -> str:
        """Metin için tek satırlık özet: karakter/harf/rakam/boşluk/satır + en sık karakter."""
        if not s:
            return "boş"
        n = len(s)
        letters = sum(c.isalpha() for c in s)
        digits = sum(c.isdigit() for c in s)
        spaces = sum(c.isspace() for c in s)
        lines = s.count("\n") + 1
        # en sık görünür karakter (boşluk hariç, büyük/küçük harf duyarsız)
        cnt = Counter(c.lower() for c in s if not c.isspace())
        top = ""
        if cnt:
            ch, k = cnt.most_common(1)[0]
            top = f"  ·  en sık: '{ch}' ×{k}"
        uniq = len(set(s))
        return (f"{n} karakter  ·  {letters} harf  ·  {digits} rakam  ·  "
                f"{spaces} boşluk  ·  {lines} satır  ·  {uniq} benzersiz{top}")

    # ------------------------------------------------- pencere durumu kalıcılığı
    @staticmethod
    def _settings():
        ini = settings_ini()        # CRYPTO_TOOLBOX_HOME ayarlıysa INI dosyası (taşınabilir/test)
        if ini is not None:
            return QSettings(str(ini), QSettings.IniFormat)
        return QSettings("CryptoToolbox", "CryptoToolbox")

    @staticmethod
    def _restore_bytes(restore, value):
        """Kayıtlı geometri/bölme durumunu uygular. Bozuk kayıt (QByteArray olmayan değer)
        yok sayılır: tek bir bozuk anahtar açılışı ya da kalan geri yüklemeyi durdurmaz."""
        if isinstance(value, QByteArray):
            try:
                restore(value)
            except Exception:
                pass

    @staticmethod
    def _text_value(st, key):
        """Metin ayarını okur; okunamayan (bozuk) kayıt boş sayılır, açılışı durdurmaz."""
        try:
            v = st.value(key, "", type=str)
        except Exception:
            return ""
        return v if isinstance(v, str) else ""

    def _restore_window_state(self):
        st = self._settings()
        self._restore_bytes(self.restoreGeometry, st.value("geometry"))   # boyut/konum + maximize
        self._restore_bytes(self.restoreState, st.value("windowState"))   # dock (Pano) konumu/boyutu
        # UI toggle'ları
        self.live_chk.setChecked(st.value("live", False, type=bool))
        self.use_global_key.setChecked(st.value("useGlobalKey", False, type=bool))
        self.global_key.setText(self._text_value(st, "globalKey"))
        # Girdi/çıktı metni
        self.input.setPlainText(self._text_value(st, "inputText"))
        self.output.setPlainText(self._text_value(st, "outputText"))
        # Bölme oranları + son araç: pencere gösterilip son boyutuna ulaşınca uygula
        QTimer.singleShot(0, self._startup_deferred)

    def _startup_deferred(self):
        """Açılışın ertelenmiş bölümü: oturumu geri yükler, SONRA pano dosyasının yükleme
        uyarısını (varsa) bir kez durum çubuğunda gösterir. Uyarı, pano kurulurken — sinyal
        bağlanmadan önce — yayıldığı için buradan gösterilir; geri yüklemeden sonra gelir ki
        onun durum iletileri ('Reçete çalıştı', '✔ araç …') uyarıyı ezmesin."""
        try:
            self._restore_deferred()
        finally:
            self._on_pinboard_problem(getattr(self.pinboard, "_load_warn", ""))

    def _on_pinboard_problem(self, msg):
        """Pano dosyası okunamadı / kaydedilemedi. Uyarı pano panelinde kalıcı olarak durur;
        gözden kaçmasın diye durum çubuğunda da süreli olarak gösterilir."""
        if msg:
            self._pinboard_msg = f"⚠ {msg}"
            self.statusBar().showMessage(self._pinboard_msg, 8000)

    def _restore_deferred(self):
        st = self._settings()
        self._restore_bytes(self.main_split.restoreState, st.value("mainSplit"))  # sol/orta oranı
        self._restore_bytes(self.io_split.restoreState, st.value("ioSplit"))      # girdi/param/çıktı
        self._restore_bytes(self.left_split.restoreState, st.value("leftSplit"))  # ağaç/reçete
        self._restore_recipe(run=False)        # reçete ağacını geri yükle
        last = self._text_value(st, "lastTool")
        # Düğüm modunda kapatıldıysa aynı düğüm yeniden seçilir (aynı adlı ARAÇ değil; yoksa
        # araç varsayılan parametrelerle açılıp reçete sonucundan farklı bir çıktı gösterirdi).
        try:
            node = self._node_at(json.loads(self._text_value(st, "lastNode") or "null"))
        except Exception:
            node = None
        if node is not None and node["op"].name == last and id(node) in self._item_for:
            self.recipe_tree.setCurrentItem(self._item_for[id(node)])   # → _load_node → çalıştır
            return
        if self.recipe:
            self._run_recipe()                 # ara/nihai sonuçları taze olarak hesapla
        if last:
            # Son aracın parametreleri de geri yüklenir (_on_select içinde, çalıştırmadan
            # önce); yoksa kayıtlı çıktı varsayılan anahtarla hesaplanan sonuçla ezilirdi.
            try:
                saved = json.loads(self._text_value(st, "lastToolParams") or "null")
            except Exception:
                saved = None
            self._restore_params = saved if isinstance(saved, dict) else None
            self._restoring = True
            try:
                self._select_tool_by_name(last)    # çıktı taze olarak yeniden hesaplanır
            finally:
                self._restore_params = None
                self._restoring = False

    # --- reçete ağacı serileştirme (kalıcılık) ---
    def _serialize_recipe(self):
        def ser(node):
            return {"op": node["op"].name,
                    "values": node["values"],
                    "children": [ser(c) for c in node["children"]]}
        return [ser(r) for r in self.recipe]

    def _deserialize_recipe(self, data):
        def des(d, parent):
            if not isinstance(d, dict):     # bozuk kayıt: düğüm değil
                return None
            name = d.get("op", "")
            op = self.registry.get(name) if isinstance(name, str) else None
            if op is None:          # araç artık yoksa bu düğümü (ve dalını) atla
                return None
            # Kayıtlı değerleri güncel parametre varsayılanlarıyla birleştir; türü uymayan
            # (bozuk ya da sürümler arası değişmiş) değer yerine varsayılan kalır. Kayıtta hiç
            # bulunmayan (kayıttan sonra eklenmiş) parametre için aracın bildirdiği eski
            # davranış değeri geçerlidir (_saved_values).
            merged = self._default_values(op)
            merged.update(self._saved_values(op, d.get("values")))
            node = {"op": op, "values": merged, "input": "", "result": None,
                    "error": False, "children": [], "parent": parent}
            children = d.get("children")
            for cd in (children if isinstance(children, list) else []):
                cn = des(cd, node)
                if cn is not None:
                    node["children"].append(cn)
            return node
        roots = []
        for d in (data if isinstance(data, list) else []):
            n = des(d, None)
            if n is not None:
                roots.append(n)
        return roots

    def _restore_recipe(self, run=True):
        st = self._settings()
        self.recipe_src = self._text_value(st, "recipeSrc")
        recj = self._text_value(st, "recipe")
        if not recj:
            return
        try:
            self.recipe = self._deserialize_recipe(json.loads(recj))
        except Exception:
            self.recipe = []
            return
        if self.recipe:
            self._rebuild_recipe_tree()
            if run:
                self._run_recipe()  # ara/nihai sonuçları taze olarak hesapla

    # --- seçili düğümün ağaçtaki konumu (kalıcılık) ---
    def _node_path(self, node):
        """Düğümün kökten itibaren indeks yolu (ör. [0, 2]); ağaçta değilse None."""
        path = []
        while isinstance(node, dict):
            parent = node["parent"]
            siblings = parent["children"] if parent else self.recipe
            i = next((k for k, n in enumerate(siblings) if n is node), None)
            if i is None:
                return None
            path.append(i)
            node = parent
        return path[::-1] or None

    def _node_at(self, path):
        """_node_path'in tersi; yol geçersizse None."""
        if not isinstance(path, list) or not path:
            return None
        nodes, node = self.recipe, None
        for i in path:
            if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < len(nodes):
                return None
            node = nodes[i]
            nodes = node["children"]
        return node

    def _select_tool_by_name(self, name, prefer_favorites=True):
        for i in range(self.tree.topLevelItemCount()):
            parent = self.tree.topLevelItem(i)
            if not prefer_favorites and parent.data(0, Qt.UserRole + 1):
                continue                       # favori grubundaki kopyayı atla
            for j in range(parent.childCount()):
                child = parent.child(j)
                if child.data(0, Qt.UserRole) == name:
                    self.tree.setCurrentItem(child)
                    return

    def _save_state(self):
        st = self._settings()
        st.setValue("geometry", self.saveGeometry())
        st.setValue("windowState", self.saveState())
        st.setValue("mainSplit", self.main_split.saveState())
        st.setValue("ioSplit", self.io_split.saveState())
        st.setValue("leftSplit", self.left_split.saveState())
        st.setValue("live", self.live_chk.isChecked())
        st.setValue("useGlobalKey", self.use_global_key.isChecked())
        st.setValue("globalKey", self.global_key.text())
        st.setValue("lastTool", self.current_op.name if self.current_op else "")
        # Tek-araç modundaki parametreler (düğüm modunda değerler reçeteyle kaydedilir)
        toolp = ""
        if self.current_op is not None and self.current_step is None:
            try:
                toolp = json.dumps(self.params.values(), ensure_ascii=False)
            except Exception:
                toolp = ""
        st.setValue("lastToolParams", toolp)
        # Düğüm modunda: seçili düğümün ağaçtaki yolu (açılışta aynı düğüm yeniden seçilir)
        path = self._node_path(self.current_step)
        st.setValue("lastNode", json.dumps(path) if path else "")
        # Girdi/çıktı metni (çok büyükse kaydetme — registry şişmesin)
        itext = self.input.toPlainText()
        otext = self.output.toPlainText()
        st.setValue("inputText", itext if len(itext) <= 500_000 else "")
        st.setValue("outputText", otext if len(otext) <= 500_000 else "")
        # Reçete ağacı (op adları + parametreler; sonuç/parent kaydedilmez, yeniden hesaplanır)
        # Reçete kaynağı girdiyle aynı sınıra tabidir (yoksa sınır fiilen işlemez).
        st.setValue("recipeSrc", self.recipe_src if len(self.recipe_src) <= 500_000 else "")
        try:
            recj = json.dumps(self._serialize_recipe(), ensure_ascii=False)
        except Exception:
            recj = ""
        st.setValue("recipe", recj if len(recj) <= 1_000_000 else "")
        st.sync()

    def closeEvent(self, e):
        self._save_state()
        self._shutdown_brute()      # çalışan arama pencereyle birlikte yok edilmesin
        super().closeEvent(e)

    def _shutdown_brute(self):
        """Açık Tam Brute-Force penceresi varsa çalışan aramasını güvenle durdurur."""
        dlg = getattr(self, "_brute_dlg", None)
        if dlg is None:
            return
        try:
            stop = getattr(dlg, "shutdown", None)
            if callable(stop):
                stop()
        except Exception:
            pass                    # pencere zaten silinmiş olabilir (WA_DeleteOnClose)

    def _reset_params(self):
        if not self.current_op:
            return
        self.params.build(self.current_op)
        gkey = self._global_key_value()
        if gkey is not None:
            self.params.set_key(gkey)
        self.statusBar().showMessage("Parametreler varsayılana döndürüldü")
        self._after_param_edit()

    def _open_flow(self, steps, input_text):
        self._flow_dlg = FlowDialog(steps, input_text, self)
        self._flow_dlg.setAttribute(Qt.WA_DeleteOnClose, True)   # kapatılanlar birikmesin
        self._flow_dlg.show()

    def _set_global_key_from_pin(self, text):
        # İki ayrı sinyal (onay kutusu + metin) yerine anahtarı tek seferde uygula
        self.use_global_key.blockSignals(True)
        self.global_key.blockSignals(True)
        self.use_global_key.setChecked(True)
        self.global_key.setText(text)
        self.global_key.blockSignals(False)
        self.use_global_key.blockSignals(False)
        self._apply_global_key()
        self.statusBar().showMessage("Genel anahtar panodan ayarlandı")

    def _run_brute(self):
        text = self.input.toPlainText().strip()
        if not text:
            self.statusBar().showMessage("Önce girdi kutusuna şifreli metni girin")
            return
        keys = [""] + self.pinboard.all_texts()
        if self.use_global_key.isChecked() and self.global_key.text().strip():
            keys.append(self.global_key.text())
        seen, ukeys = set(), []
        for k in keys:
            if k not in seen:
                seen.add(k)
                ukeys.append(k)
        # Önceki brute-force penceresi varsa aramasını durdur ve kapat (üst üste birikmesin)
        if getattr(self, "_brute_dlg", None) is not None:
            self._shutdown_brute()
            try:
                self._brute_dlg.close()
            except Exception:
                pass
        op = self.registry.get("★ Otomatik analiz (Magic)")
        dlg = BruteForceDialog(op, text, ukeys, 4, self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        self._brute_dlg = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        # Pencere aramayı kendiliğinden başlatmaz (önce algoritma aileleri seçilir).
        # Listedeki boş anahtar "anahtarsız deneme"dir; aday olarak sayılmaz.
        n_keys = len([k for k in ukeys if k.strip()])
        self.statusBar().showMessage(f"Tam brute-force penceresi açıldı · {n_keys} anahtar "
                                     f"adayı · 4 safha — aramayı ▶ Başlat ile başlatın")

    def _pin_from(self, widget):
        """Seçili (yoksa tüm) metni panoya ekler."""
        sel = widget.textCursor().selectedText().replace("\u2029", "\n")
        text = sel if sel.strip() else widget.toPlainText()
        if text.strip():
            # Önce ileti, sonra ekleme: kayıt başarısız olursa panonun uyarısı bu iletinin
            # yerini alır (ters sırada "Panoya eklendi" uyarıyı ezerdi).
            self.statusBar().showMessage("Panoya eklendi")
            self.pinboard.add_item(text)

    # ------------------------------------------------- GSMG favorileri
    def _load_favorites(self):
        st = self._settings()
        raw = st.value("favorites", None)
        if raw is None:
            return list(GSMG_TOOLS)          # ilk çalıştırma: varsayılan GSMG listesi
        try:
            fav = json.loads(raw)
            if isinstance(fav, list):
                return [str(x) for x in fav]
        except Exception:
            pass
        return list(GSMG_TOOLS)

    def _save_favorites(self):
        self._settings().setValue("favorites", json.dumps(self.favorites, ensure_ascii=False))

    def _set_favorite(self, name, add):
        if add and name not in self.favorites:
            self.favorites.append(name)
        elif not add and name in self.favorites:
            self.favorites.remove(name)
        else:
            return
        self._save_favorites()
        # Ağaç yeniden kurulurken seçim sinyali (_on_select) tetiklenmemeli; yoksa parametre
        # paneli varsayılana döner, araç yeniden çalışır ve reçete-düğüm modundan çıkılır.
        tops = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        collapsed = {self._group_key(t) for t in tops if not t.isExpanded()}
        cur = self.tree.currentItem()       # düğüm modunda None'dır → seçim geri yüklenmez
        cur_name = cur.data(0, Qt.UserRole) if cur is not None else None
        cur_fav = bool(cur_name and cur.parent() is not None
                       and cur.parent().data(0, Qt.UserRole + 1))
        scroll = self.tree.verticalScrollBar().value()
        self.tree.blockSignals(True)
        try:
            self._populate_tree()           # arama filtresini de yeniden uygular
            for i in range(self.tree.topLevelItemCount()):
                top = self.tree.topLevelItem(i)
                if self._group_key(top) in collapsed:
                    top.setExpanded(False)
            if cur_name:
                self._select_tool_by_name(cur_name, prefer_favorites=cur_fav)
        finally:
            self.tree.blockSignals(False)
        self.tree.verticalScrollBar().setValue(scroll)
        self.statusBar().showMessage(
            ("★ GSMG favorilerine eklendi: " if add else "☆ GSMG favorilerinden çıkarıldı: ") + name)

    def _tool_menu(self, pos):
        it = self.tree.itemAt(pos)
        if it is None:
            return
        name = it.data(0, Qt.UserRole)
        if not name:          # kategori / grup başlığı
            return
        menu = QMenu(self)
        if name in self.favorites:
            menu.addAction("☆ GSMG favorilerinden çıkar", lambda: self._set_favorite(name, False))
        else:
            menu.addAction("★ GSMG favorilerine ekle", lambda: self._set_favorite(name, True))
        menu.addSeparator()
        menu.addAction("+ Reçeteye kök adım ekle", lambda: self._add_to_recipe(name, as_child=False))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _populate_tree(self):
        self.tree.clear()
        total = 0
        # ★ GSMG — favori araçların kısayol grubu (sağ-tıkla ekle/çıkar; asıl kategoriler değişmez)
        present = {o.name for o in self.registry.all()}
        gsmg = [n for n in self.favorites if n in present]
        if gsmg:
            g = QTreeWidgetItem([f"★ GSMG favorileri ({len(gsmg)})"])
            g.setData(0, Qt.UserRole + 1, True)      # favori grubu işareti (kategori değil)
            f = g.font(0); f.setBold(True); g.setFont(0, f)
            g.setToolTip(0, "GSMG favori araçları. Araca sağ-tıkla ekle/çıkar. "
                            "Tam Brute-Force: alttaki 🔨 butonu.")
            self.tree.addTopLevelItem(g)
            for n in gsmg:
                ch = QTreeWidgetItem([n])
                ch.setData(0, Qt.UserRole, n)
                g.addChild(ch)
                self.tree.setItemWidget(ch, 1, self._make_plus(n))
            g.setExpanded(True)
        for cat in self.registry.categories():
            parent = QTreeWidgetItem([cat])
            parent.setExpanded(True)
            f = parent.font(0); f.setBold(True); parent.setFont(0, f)
            self.tree.addTopLevelItem(parent)
            for op in self.registry.by_category(cat):
                child = QTreeWidgetItem([op.name])
                child.setData(0, Qt.UserRole, op.name)
                parent.addChild(child)
                self.tree.setItemWidget(child, 1, self._make_plus(op.name))
                total += 1
        self.tree.expandAll()
        self.count_lbl.setText(f"{total} araç · {len(self.registry.categories())} kategori")
        self._filter_tree(self.search.text())    # yeniden kurulunca arama filtresi düşmesin

    @staticmethod
    def _group_key(top):
        """Üst düzey ağaç öğesinin kalıcı anahtarı (favori grubunun başlığı sayaç içerir)."""
        return "★" if top.data(0, Qt.UserRole + 1) else top.text(0)

    # ------------------------------------------------------------- olaylar
    def _filter_tree(self, text):
        text = _fold(text).strip()
        for i in range(self.tree.topLevelItemCount()):
            parent = self.tree.topLevelItem(i)
            # Kategori adı eşleşirse o kategorinin tüm araçları görünür (favori grubu hariç)
            cat_hit = (not parent.data(0, Qt.UserRole + 1)
                       and self._category_hit(text, parent.text(0)))
            any_vis = False
            for j in range(parent.childCount()):
                child = parent.child(j)
                vis = cat_hit or text in _fold(child.text(0))
                child.setHidden(not vis)
                any_vis = any_vis or vis
            parent.setHidden(not any_vis and bool(text))

    @staticmethod
    def _category_hit(query, category):
        """Katlanmış sorgu kategori adıyla eşleşiyor mu? Yalnız en az 3 karakterlik ve
        kategori adındaki bir kelimenin BAŞINA denk gelen sorgu eşleşir ('ozet', 'mod',
        'hash'); kelime ortası ya da 1-2 harflik eşleşme ('as' → 'Klasik') tüm kategoriyi
        açıp araç adı aramasını gürültüye boğardı."""
        if len(query) < 3:
            return False
        return re.search(r"(?<![0-9a-z])" + re.escape(query), _fold(category)) is not None

    def _filter_pick(self, text):
        """Reçete araç seçicisinin öneri listesini yazılan metne göre (katlayarak) süzer."""
        q = _fold(text).strip()
        names = [o.name for o in self.registry.all()]
        self._pick_model.setStringList([n for n in names if q in _fold(n)] if q else names)

    def _resolve_tool_name(self, text):
        """Yazılan metni araç adına çözer: tam ad; yoksa katlanmış eşitlik; yoksa katlanmış
        'içerir' eşleşmesi TEK ise o araç. Bulunamazsa/belirsizse None."""
        if self.registry.get(text) is not None:
            return text
        q = _fold(text).strip()
        if not q:
            return None
        names = [o.name for o in self.registry.all()]
        exact = [n for n in names if _fold(n) == q]
        if exact:
            return exact[0]
        part = [n for n in names if q in _fold(n)]
        return part[0] if len(part) == 1 else None

    def _compatible_values(self, op, values):
        """Kayıtlı değerleri aracın güncel parametre türlerine göre doğrular/dönüştürür ve
        yalnız kullanılabilir olanları döndürür (kalanlar için çağıran varsayılanı kullanır).
        Sayılar form alanının aralığına kırpılır; böylece panelde görünen değer ile düğümde
        saklanan (çalıştırılan) değer baştan aynıdır. Listede olmayan seçenek METNİ korunur:
        eski sürümün seçenek adı olabilir ve araç onu hâlâ kabul edebilir (panel de gösterir)."""
        out = {}
        if not isinstance(values, dict):
            return out
        for prm in op.params():
            if prm.name not in values:
                continue
            v = values[prm.name]
            if prm.ptype == "bool":
                if isinstance(v, bool):
                    out[prm.name] = v
            elif prm.ptype in ("int", "float"):
                if isinstance(v, bool) or not isinstance(v, (int, float, str)):
                    continue
                try:
                    num = int(v) if prm.ptype == "int" else float(v)
                except (ValueError, OverflowError):
                    continue            # 'abc', NaN, sonsuz → varsayılan
                if not math.isfinite(num):
                    continue
                lo, hi = ParamPanel.num_range(prm)
                out[prm.name] = max(lo, min(hi, num))
            elif prm.ptype == "choice":
                if isinstance(v, str) and v:
                    out[prm.name] = v
            elif isinstance(v, str):
                out[prm.name] = v
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                out[prm.name] = str(v)
        return out

    def _saved_values(self, op, saved):
        """Bir kayıttan (reçete düğümü / son araç parametreleri) geri yüklenecek değerler.
        Kayıtta BULUNAN parametreler kayıtlı değerini alır (_compatible_values). Kayıtta hiç
        bulunmayan — yani kayıttan sonra eklenmiş — parametre için aracın isteğe bağlı
        `legacy_defaults` eşlemesindeki eski davranış değeri kullanılır; böylece eski kayıt,
        params() varsayılanı eski davranıştan farklı olsa da (ör. 'strict_pad') eski çıktısını
        verir. Bildirim ortak sınıf niteliğidir: yalnız okunur, yerinde değiştirilmez; değerleri
        kayıtlı değerlerle aynı doğrulamadan geçer. Yeni düğüm / yeni araç seçimi bu yoldan
        geçmez (params() varsayılanı geçerlidir)."""
        saved = saved if isinstance(saved, dict) else {}
        try:
            legacy = {k: v for k, v in getattr(op, "legacy_defaults", {}).items()
                      if k not in saved}
        except Exception:
            legacy = {}                 # bildirim eşleme değil: yok say, kayıt yine yüklensin
        out = self._compatible_values(op, legacy)
        out.update(self._compatible_values(op, saved))
        return out

    def _on_select(self, cur, _prev):
        if cur is None:
            return
        name = cur.data(0, Qt.UserRole)
        if not name:
            return
        # Araç seçimi reçete-düğüm düzenleme modundan çıkar
        self.current_step = None
        self.recipe_tree.blockSignals(True)
        self.recipe_tree.setCurrentItem(None)
        self.recipe_tree.blockSignals(False)
        # girdi kutusunu tek-araç moduna döndür (reçete kaynağı, düzenlenebilir)
        self._set_input_silent(self.recipe_src)
        self.current_op = self.registry.get(name)
        self.op_title.setText(self.current_op.name)
        self.op_desc.setText(self.current_op.description or "")
        self.params.build(self.current_op)
        gkey = self._global_key_value()
        if gkey is not None:
            self.params.set_key(gkey)
        if self._restore_params:               # yalnız açılışta: son oturumun parametreleri
            self.params.set_values(self._saved_values(self.current_op, self._restore_params))
        self._update_spiral_btn()
        self._auto_run()

    # --------------------------------------------------------------- reçete
    def _make_plus(self, name):
        b = QPushButton("+")
        b.setFixedSize(20, 18)
        b.setToolTip("Reçeteye ekle (seçili düğüme çocuk; yoksa kök)")
        b.clicked.connect(lambda: self._add_to_recipe(name))
        return b

    def _default_values(self, op):
        d = {}
        for prm in op.params():
            if prm.ptype == "bool":
                d[prm.name] = bool(prm.default)
            elif prm.ptype in ("int", "float"):
                d[prm.name] = prm.default or 0
            elif prm.ptype == "choice":
                # Form alanıyla aynı kural: varsayılan listede yoksa ilk seçenek
                choices = prm.choices or []
                d[prm.name] = prm.default if prm.default in choices else (choices[0] if choices else "")
            else:
                d[prm.name] = prm.default if prm.default is not None else ""
        return d

    def _new_node(self, op, parent):
        values = self._default_values(op)
        gkey = self._global_key_value()
        if gkey is not None:                    # genel anahtar yeni düğüme de gider
            kname = ParamPanel.key_field(op)
            if kname is not None:
                values[kname] = gkey
        return {"op": op, "values": values, "input": "", "result": None,
                "error": False, "children": [], "parent": parent}

    def _add_to_recipe(self, name, as_child=True):
        """Araç ekler. as_child=True ve bir düğüm seçiliyse ona ÇOCUK (dal) olarak,
        aksi halde yeni KÖK adım olarak. Reçete her eklemeden sonra çalıştırılır."""
        op = self.registry.get(self._resolve_tool_name(name) or "")
        if op is None:
            self.statusBar().showMessage(f"Araç bulunamadı (ya da birden çok araç eşleşiyor): {name}")
            return
        parent = self.current_step if (as_child and isinstance(self.current_step, dict)) else None
        node = self._new_node(op, parent)
        if parent is None:
            self.recipe.append(node)
        else:
            parent["children"].append(node)
        # Seçim → _load_node → _run_recipe: ağaç burada (eşzamanlı, bir kez) çalışır.
        self._rebuild_recipe_tree(select=node)
        self.statusBar().showMessage(
            f"Eklendi: {op.name}" + ("" if parent is None else f" (→ {parent['op'].name} dalı)"))

    def _add_picked(self, as_child):
        name = self.recipe_pick.currentText().strip()
        if not name:
            self.statusBar().showMessage("Önce üstteki kutudan bir araç seçin")
            return
        if as_child and not isinstance(self.current_step, dict):
            self.statusBar().showMessage("Alt dal için önce ağaçtan bir düğüm seçin")
            return
        self._add_to_recipe(name, as_child=as_child)

    def _node_label(self, node):
        res = node.get("result")
        prev = ""
        if res:
            r = res.replace("\n", "⏎")
            prev = "  → " + (r[:30] + "…" if len(r) > 30 else r)
        return f"{node['op'].name}{prev}"

    def _rebuild_recipe_tree(self, select=None):
        self.recipe_tree.blockSignals(True)
        self.recipe_tree.clear()
        self._item_for = {}
        self._node_by_id = {}

        def add(node, parent_item):
            it = QTreeWidgetItem([self._node_label(node)])
            # DİKKAT: node dict'i parent<->children döngüsel referanslı; doğrudan
            # saklamak PySide6'da sonsuz QVariant dönüşümüne (stack overflow) yol açar.
            # Bu yüzden yalnız id(node) saklanır, çözüm _node_by_id ile yapılır.
            it.setData(0, Qt.UserRole, id(node))
            self._node_by_id[id(node)] = node
            if parent_item is None:
                self.recipe_tree.addTopLevelItem(it)
            else:
                parent_item.addChild(it)
            it.setExpanded(True)
            self._item_for[id(node)] = it
            for ch in node["children"]:
                add(ch, it)

        for root in self.recipe:
            add(root, None)
        self.recipe_tree.blockSignals(False)
        if select is not None and id(select) in self._item_for:
            self.recipe_tree.setCurrentItem(self._item_for[id(select)])

    def _update_tree_labels(self):
        for node_id, it in getattr(self, "_item_for", {}).items():
            node = self._node_by_id.get(it.data(0, Qt.UserRole))
            if isinstance(node, dict):
                it.setText(0, self._node_label(node))

    def _load_node(self, item, _prev=None):
        if item is None:
            return
        node = self._node_by_id.get(item.data(0, Qt.UserRole))
        if not isinstance(node, dict):
            return
        self.tree.blockSignals(True)
        self.tree.setCurrentItem(None)
        self.tree.blockSignals(False)
        self.current_step = node
        self.current_op = node["op"]
        self.op_title.setText(f"Düğüm: {node['op'].name}")
        self.op_desc.setText(node["op"].description or "")
        self.params.build(node["op"])
        self.params.set_values(node["values"])
        self._update_spiral_btn()
        # Ağacı baştan çalıştır: ebeveyn sonuçları taze olsun, çocuk girdisi dolsun.
        self._run_recipe()

    def _sync_node_view(self):
        node = self.current_step
        if not isinstance(node, dict):
            return
        parent = node["parent"]
        if parent is None:
            src = self.recipe_src
        elif parent.get("error"):
            src = ""                # ebeveynin hata metni girdi gibi gösterilmez
        else:
            src = parent.get("result") or ""
        self._set_input_silent(src, read_only=parent is not None)
        self.output.setPlainText(node.get("result") or "")

    def _set_input_silent(self, text, read_only=False):
        """Girdi kutusunu sinyal yaymadan (aracı/reçeteyi tetiklemeden) ayarlar. Sinyal
        bloke olduğu için istatistik satırı elle tazelenir; girdiye yazan düğmeler yalnız
        girdi düzenlenebilirken etkindir (çocuk düğümde girdi, ebeveynin çıktısıdır)."""
        self.input.blockSignals(True)
        self.input.setReadOnly(read_only)
        if self.input.toPlainText() != text:
            self.input.setPlainText(text)
        self.input.blockSignals(False)
        for b in self._input_writers:
            b.setEnabled(not read_only)
        self._in_stats_timer.start()

    def _set_source_text(self, text):
        """Girdi kutusuna programatik yazan tüm yollar (BÜYÜK/küçük harf, boşluk sil, çıktıyı
        girdiye taşı, temizle, Pano → Girdi) buradan geçer. Çocuk düğümde girdi kutusu
        ebeveyn sonucunun salt-okunur aynasıdır: yazılan metin hiçbir yerde kullanılmayacağı
        için işlem reddedilir. Metin, geri-al yığını korunarak değiştirilir (Ctrl+Z).
        Yazıldıysa True döner."""
        if self.input.isReadOnly():
            self.statusBar().showMessage(
                "Bu düğümün girdisi ebeveyninin çıktısıdır (salt-okunur) — girdiyi "
                "değiştirmek için kök düğümü ya da soldan bir aracı seçin")
            return False
        cur = QTextCursor(self.input.document())
        cur.beginEditBlock()
        cur.select(QTextCursor.Document)
        cur.insertText(text)
        cur.endEditBlock()
        return True

    def _pin_to_input(self, text):
        if self._set_source_text(text):
            self.statusBar().showMessage("Pano maddesi girdiye aktarıldı (Ctrl+Z geri alır)")

    def _clear_io(self, *_):
        if self._set_source_text(""):
            self.output.clear()

    def _on_input_changed(self):
        # Girdi kutusu yalnız KÖK bağlamında reçete kaynağıdır (çocuk düğümde salt-okunur).
        # Reçete her tuşta değil, yazım durunca bir kez çalışır (_recipe_timer).
        if self.current_step is None:
            self.recipe_src = self.input.toPlainText()
            self._maybe_live()
            # Tek-araç modu: reçete yalnız Canlı açıkken tazelenir; çıktı kutusu araca aittir.
            # Hiçbir araç seçili değilse girdi yalnız reçeteyi besler → her zaman tazelenir.
            if self.recipe and (self.live_chk.isChecked() or self.current_op is None):
                self._recipe_timer.start()
            elif self.recipe:
                self._invalidate_recipe()   # çalışmayacak: etiketler bayat sonucu taşımasın
        elif isinstance(self.current_step, dict) and self.current_step["parent"] is None:
            self.recipe_src = self.input.toPlainText()
            self._recipe_timer.start()

    @staticmethod
    def _clear_node(node):
        """Düğümün ve TÜM alt dalının sonucunu/girdisini siler (bayat değer kalmasın)."""
        node["input"] = ""
        node["result"] = None
        node["error"] = False
        for ch in node["children"]:
            MainWindow._clear_node(ch)

    def _invalidate_recipe(self):
        """Reçete kaynağı değişti ama reçete yeniden çalıştırılmayacak (tek-araç modu, Canlı
        kapalı): düğümlerde ÖNCEKİ girdiden kalan sonuçlar silinir; böylece ağaç etiketleri
        bayat '→ sonuç' önizlemesi göstermez. Düğüme tıklamak ya da reçeteyi çalıştırmak
        sonuçları yeniden hesaplar."""
        for root in self.recipe:
            self._clear_node(root)
        self._update_tree_labels()

    def _run_recipe_deferred(self):
        """Girdi yazımı durunca reçeteyi bir kez çalıştırır (zamanlayıcı hedefi)."""
        if self.recipe:
            self._run_recipe(update_output=self._output_is_recipe())

    def _after_param_edit(self):
        if isinstance(self.current_step, dict):
            self.current_step["values"] = self.params.values()
            self._run_recipe()
        else:
            self._auto_run()

    def _move_node(self, delta):
        """Seçili düğümü kardeşleri arasında yukarı (-1) / aşağı (+1) taşır."""
        node = self.current_step
        if not isinstance(node, dict):
            self.statusBar().showMessage("Taşımak için ağaçtan bir düğüm seçin")
            return
        siblings = node["parent"]["children"] if node["parent"] else self.recipe
        # Kimlikle (is) bul: düğüm dict'leri döngüsel; == özdeş kardeşte yanlış düğümü bulur,
        # özdeş dallarda RecursionError atar.
        i = next(k for k, n in enumerate(siblings) if n is node)
        j = i + delta
        if 0 <= j < len(siblings):
            siblings[i], siblings[j] = siblings[j], siblings[i]
            self._rebuild_recipe_tree(select=node)   # seçim → _load_node → _run_recipe

    def _recipe_menu(self, pos):
        it = self.recipe_tree.itemAt(pos)
        menu = QMenu(self)
        name = self.recipe_pick.currentText().strip()
        if it is not None:
            node = self._node_by_id.get(it.data(0, Qt.UserRole))
            self.recipe_tree.setCurrentItem(it)  # bağlamı seçili düğüme getir
            if name:
                menu.addAction(f"⤷ '{name}' alt dal ekle",
                               lambda: self._add_to_recipe(name, as_child=True))
            menu.addSeparator()
            menu.addAction("↑ Yukarı taşı", lambda: self._move_node(-1))
            menu.addAction("↓ Aşağı taşı", lambda: self._move_node(1))
            menu.addAction("✕ Sil (dalıyla)", self._step_remove)
        if name:
            menu.addSeparator()
            menu.addAction(f"+ '{name}' kök adım ekle",
                           lambda: self._add_to_recipe(name, as_child=False))
        if not menu.isEmpty():
            menu.exec(self.recipe_tree.viewport().mapToGlobal(pos))

    def _exit_node_mode(self):
        """Düğüm düzenleme modundan çık: girdi kutusunu düzenlenebilir reçete-kaynağına
        döndür. (Bir çocuk düğüm seçiliyken silme/temizleme sonrası girdinin salt-okunur
        kilitli kalmasını önler.)"""
        was_node = isinstance(self.current_step, dict)
        self.current_step = None
        self._set_input_silent(self.recipe_src)
        if was_node:
            # Orta panel artık var olmayan/seçili olmayan düğümü göstermesin: başlık 'Düğüm: X'
            # ve parametreleri kalırsa, parametre değişimi o aracı tek-araç gibi çalıştırırdı.
            self.current_op = None
            self.op_title.setText("Araç seçilmedi")
            self.op_desc.setText("")
            self.params.reset()
            self._update_spiral_btn()

    def _output_is_recipe(self):
        """Çıktı kutusu reçeteye mi ait? (düğüm seçili ya da hiçbir araç seçili değil)"""
        return isinstance(self.current_step, dict) or self.current_op is None

    def _step_remove(self):
        node = self.current_step
        if not isinstance(node, dict):
            self.statusBar().showMessage("Silmek için ağaçtan bir düğüm seçin")
            return
        parent = node["parent"]
        siblings = parent["children"] if parent else self.recipe
        siblings[:] = [n for n in siblings if n is not node]    # kimlikle (is), == ile değil
        self._exit_node_mode()
        self._rebuild_recipe_tree()
        if self.recipe:
            self._run_recipe()
        else:
            self.output.clear()
            self.statusBar().showMessage("Reçete boşaldı")

    def _recipe_clear(self):
        # Çıktı yalnız reçeteye aitse silinir; tek-araç modunda seçili aracın sonucudur.
        had_recipe_output = bool(self.recipe) and self._output_is_recipe()
        self.recipe = []
        self._exit_node_mode()
        self._rebuild_recipe_tree()
        if had_recipe_output:
            self.output.clear()
        self.statusBar().showMessage("Reçete temizlendi")

    def _run_recipe(self, *_, update_output=True, rich_node=None):
        """Tüm ağacı baştan çalıştırır. update_output=False (yalnız anahtar sözcükle): düğüm
        sonuçları ve ağaç etiketleri tazelenir ama tek-araç modunda çıktı kutusu ile durum
        çubuğu seçili araca ait kalır. rich_node verilirse o düğümün zengin (rich) sonucu
        aynı hesaptan üretilip döndürülür (üretilemediyse None)."""
        self._recipe_timer.stop()       # bekleyen gecikmeli çalıştırma artık gereksiz
        if not self.recipe:
            if update_output:
                self.statusBar().showMessage("Reçete boş — üstten araç seçip '+ Kök' ile ekleyin")
            return None
        rich_state = [None]

        def run_node(node, src):
            node["input"] = src
            try:
                op = node["op"]
                fmt = getattr(op, "_format", None) if node is rich_node else None
                if callable(fmt) and callable(getattr(op, "rich", None)):
                    # Ağır analiz bir kez yapılır: düz metin, zengin sonuçtan biçimlenir
                    # (bu araçlarda run() = _format(rich()) — ör. Otomatik analiz)
                    st = op.rich(src, node["values"])
                    node["result"] = fmt(st)
                    rich_state[0] = st
                else:
                    node["result"] = op.run(src, node["values"])
                node["error"] = False
            except Exception as e:
                node["result"] = f"[HATA] {type(e).__name__}: {e}"
                node["error"] = True
            for ch in node["children"]:
                if node["error"]:
                    self._clear_node(ch)    # hatalı düğümün tüm alt dalı: bayat sonuç kalmasın
                else:
                    run_node(ch, node["result"])

        def first_error(nodes):
            for n in nodes:
                if n.get("error"):
                    return n
                hit = first_error(n["children"])
                if hit is not None:
                    return hit
            return None

        for root in self.recipe:
            run_node(root, self.recipe_src)
        self._update_tree_labels()
        if isinstance(self.current_step, dict):
            self._sync_node_view()
        elif update_output:
            # İlk-çocuk zincirinin yaprağı; zincirde hata varsa hata metni gösterilir
            n = self.recipe[0]
            while n["children"] and not n.get("error"):
                n = n["children"][0]
            self.output.setPlainText(n.get("result") or "")
        else:
            return rich_state[0]
        failed = first_error(self.recipe)
        if failed is not None:
            self.statusBar().showMessage(f"Reçete hata verdi: {failed['op'].name}")
        else:
            self.statusBar().showMessage("Reçete çalıştı")
        return rich_state[0]

    def _global_key_value(self):
        """Alanlara yazılacak genel anahtar; kutu işaretsizse ya da metin BOŞSA None.
        Boş metin hiçbir alana yazılmaz: yoksa kutuyu (anahtar yazmadan) işaretlemek tüm
        araç/düğüm anahtarlarını geri alınamaz biçimde '' ile ezerdi."""
        if not self.use_global_key.isChecked():
            return None
        return self.global_key.text() or None

    def _apply_global_key(self):
        """Genel anahtar kutusu/metni değişince: kutu işaretliyse (ve anahtar boş değilse)
        anahtarı açık araca ve anahtar/parola alanı olan TÜM reçete düğümlerine yazar;
        işaretsizse ya da metin boşsa hiçbir alana dokunmaz (ve hiçbir şeyi yeniden
        çalıştırmaz)."""
        key = self._global_key_value()
        if key is None:
            return
        changed = []                    # anahtarı değişen düğümler

        def walk(nodes):
            for n in nodes:
                kname = ParamPanel.key_field(n["op"])
                if kname is not None and n["values"].get(kname) != key:
                    n["values"][kname] = key
                    changed.append(n)
                walk(n["children"])

        walk(self.recipe)
        before = self.params.values()
        if self.params.has_key():
            self.params.set_key(key)
        panel_changed = self.params.values() != before
        if isinstance(self.current_step, dict):
            if changed or panel_changed:
                self._after_param_edit()
        else:
            if panel_changed:
                self._auto_run()
            if changed:
                self._run_recipe(update_output=self._output_is_recipe())

    def _maybe_live(self):
        # Girdi metni değişimi: yalnız Canlı modda yeniden çalış (araç seçili değilken girdi
        # reçeteyi besliyorsa "önce bir araç seçin" uyarısı gereksizdir)
        if self.live_chk.isChecked() and not (self.current_op is None and self.recipe):
            self.run_op()

    def _auto_run(self):
        # Araç seçimi / parametre değişimi: girdi varsa her zaman yeniden çalış
        if not self.current_op:
            return
        if self.input.toPlainText():
            self.run_op()
        elif not self._restoring:
            # Girdi boş: önceki aracın/parametrenin sonucu yeni başlık altında kalmasın
            self.output.clear()
            self.statusBar().showMessage("Girdi boş")

    def run_op(self):
        if not self.current_op:
            self.statusBar().showMessage("Önce bir araç seçin")
            return
        if isinstance(self.current_step, dict):
            # Düğüm modunda tek doğruluk kaynağı reçetedir: çıktı, düğümün gerçek sonucudur.
            node = self.current_step
            st = self._run_recipe(rich_node=node)
            rich = getattr(node["op"], "rich", None)
            if rich is not None and node.get("result") is not None and not node.get("error"):
                try:                    # Otomatik analiz düğümü: tıklanabilir zengin görünüm
                    if st is None:      # araç tek hesapla üretemiyor → ayrıca hesapla
                        st = rich(node["input"], node["values"])
                    self.output.set_magic(st)
                except Exception:
                    pass
            return
        # Genel anahtar alanlara set_key ile yazılır; hesap HER ZAMAN ekrandaki değerle yapılır.
        vals = self.params.values()
        try:
            if hasattr(self.current_op, "rich"):
                st = self.current_op.rich(self.input.toPlainText(), vals)
                self.output.set_magic(st)
                n = len(st.get("ranked", [])) + len(st.get("brute", []))
                self.statusBar().showMessage(f"✔ {self.current_op.name} · {n} aday")
            else:
                result = self.current_op.run(self.input.toPlainText(), vals)
                self.output.setPlainText(result)
                self.statusBar().showMessage(f"✔ {self.current_op.name} · {len(result)} karakter")
        except Exception as e:
            self.output.setPlainText(self._friendly_error(e))
            self.statusBar().showMessage(f"✖ {type(e).__name__}: {e}")

    #: Hata iletisi → ipucu: (desen, ipucu). Desen iletinin küçük harfli biçiminde aranır, İLK
    #: eşleşen geçerlidir (en özgül ifade önce). Desenler belirli ifadeler / sözcük sınırlıdır:
    #: kısa alt-dizge araması yanlış ipucu üretir ('rsa' ⊂ 'varsayılan', 'pad' ⊂ 'Incorrect
    #: padding'). Araçların kendi içinde açıklayıcı Türkçe iletilerine ('Dolgu geçersiz …',
    #: 'Geçersiz hex karakteri …') ipucu eklenmez; ipucu yalnız iletinin söylemediğini söyler.
    _ERROR_HINTS = (
        (r"non-hexadecimal|non-base|odd-length",
         "Girdi/anahtar formatı seçimiyle (Hex/Base64/UTF-8) uyuşmuyor olabilir."),
        (r"invalid base64|\bbinascii\b|\bincorrect padding\b",
         "Base64 girdisi bozuk ya da eksik dolgulu (= işareti)."),
        (r"\bkey length\b|\bkey must be \d+ bytes\b|\bnot a valid tdes key\b|\bkey cannot be\b",
         "Anahtar uzunluğu yanlış. AES: 16/24/32 bayt, DES: 8, 3DES: 16/24, Blowfish: 4–56, "
         "CAST5: 5–16, RC4: 1–256, ChaCha20: 32, Salsa20: 16/32 bayt. Anahtar formatı "
         "(UTF-8/Hex/Base64) seçimi bayt sayısını değiştirir."),
        (r"\bdegenerates to single des\b",
         "3DES anahtarının 8 baytlık parçaları birbirinin aynısı olamaz (K1 ≠ K2, K2 ≠ K3)."),
        (r"\b(?:iv|nonce) (?:must|cannot) be\b|\bincorrect (?:iv|nonce) length\b",
         "IV/Nonce uzunluğu yanlış. AES IV = 16 bayt; DES / 3DES / Blowfish / CAST5 = 8; "
         "ChaCha20 nonce = 8/12; Salsa20 = 8 bayt."),
        (r"\bmust be padded to \d+ byte boundary\b|\bmust be aligned to block boundary\b",
         "Veri blok boyunun katı değil: 'Dolgu (PKCS7)' kutusunu işaretleyin ya da veriyi blok "
         "boyunun (AES: 16, diğerleri: 8 bayt) katına tamamlayın."),
        (r"\bpadding is incorrect\b|\bis not padded\b",
         "Dolgu/çözme hatası: anahtar, IV veya mod yanlış olabilir."),
        (r"tersi yok",
         "Bu anahtar bu şifre için geçersiz (26 ile aralarında asal değil)."),
        (r"boş olamaz",
         "Zorunlu bir alan boş. Örnek değerleri (placeholder) referans alın."),
        (r"\brsa\b|\bpem\b",
         "Geçerli bir PEM anahtar yapıştırın (-----BEGIN ... KEY----- ... -----END-----)."),
    )

    @staticmethod
    def _friendly_error(e: Exception) -> str:
        msg = str(e) or type(e).__name__
        low = msg.lower()
        hint = next((h for pat, h in MainWindow._ERROR_HINTS if re.search(pat, low)), "")
        out = f"⚠ Hata: {msg}"
        if hint:
            out += f"\n\n💡 İpucu: {hint}"
        return out

    def _update_spiral_btn(self):
        is_spiral = bool(self.current_op and self.current_op.name == "Spiral kodlama")
        self.spiral_btn.setVisible(is_spiral)

    def _open_spiral_view(self):
        if not (self.current_op and self.current_op.name == "Spiral kodlama"):
            return
        text = self.input.toPlainText()
        if not text:
            self.statusBar().showMessage("Spiral görünüm için önce girdi yazın")
            return
        self._spiral_dlg = SpiralView(text, self.params.values(), self)
        self._spiral_dlg.setAttribute(Qt.WA_DeleteOnClose, True)   # kapatılanlar birikmesin
        self._spiral_dlg.show()

    def _swap(self):
        self._set_source_text(self.output.toPlainText())

    def _copy(self):
        QApplication.clipboard().setText(self.output.toPlainText())
        self.statusBar().showMessage("Çıktı panoya kopyalandı")
