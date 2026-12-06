"""Ana pencere: araç ağacı + girdi/parametre/çıktı panelleri."""
from __future__ import annotations

import json
import re
from collections import Counter

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTreeWidget,
    QTreeWidgetItem, QPlainTextEdit, QLineEdit, QPushButton, QLabel,
    QScrollArea, QGroupBox, QCheckBox, QApplication, QDockWidget,
    QListWidget, QHeaderView, QComboBox, QMenu, QCompleter,
)
from PySide6.QtWidgets import QMessageBox
from PySide6.QtCore import Qt, QSettings, QTimer, QUrl
from PySide6.QtGui import QFont, QDesktopServices, QAction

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


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"Kripto Araç Kutusu — Crypto Toolbox v{APP_VERSION}")
        self.resize(1180, 760)
        self.registry = build_registry()
        self.current_op = None
        self.current_step = None   # düzenlenen reçete adımı (dict) ya da None
        self.recipe = []           # kök düğümler: [{op, values, input, result, children, parent}]
        self.recipe_src = ""       # reçetenin başlangıç girdisi (girdi kutusundan ayrı)
        self.favorites = self._load_favorites()   # ★ GSMG favori araçları (kullanıcı düzenler)
        self._item_for = {}        # id(node) -> QTreeWidgetItem
        self._node_by_id = {}      # id(node) -> node dict (UserRole'de id saklanır)
        self._manual_check = False
        self._update_label = None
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
        comp = QCompleter([o.name for o in self.registry.all()], self)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        comp.setFilterMode(Qt.MatchContains)
        self.recipe_pick.setCompleter(comp)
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
        self.to_upper_btn.clicked.connect(lambda: self.input.setPlainText(self.input.toPlainText().upper()))
        self.to_lower_btn.clicked.connect(lambda: self.input.setPlainText(self.input.toPlainText().lower()))
        self.strip_ws_btn.clicked.connect(
            lambda: self.input.setPlainText(re.sub(r"\s+", "", self.input.toPlainText())))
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
        self.clear_btn.clicked.connect(lambda: (self.input.clear(), self.output.clear()))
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
        self.pinboard.send_to_input.connect(self.input.setPlainText)
        self.pinboard.send_to_global_key.connect(self._set_global_key_from_pin)
        self.dock = QDockWidget("📌 Pano", self)
        self.dock.setObjectName("pinboardDock")
        self.dock.setWidget(self.pinboard)
        self.dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable)
        self.dock.setMinimumWidth(240)
        self.addDockWidget(Qt.RightDockWidgetArea, self.dock)

        # Girdi değişimi (tek araç ya da reçete kaynağı)
        self.input.textChanged.connect(self._on_input_changed)
        # Girdi/çıktı istatistikleri (karakter/harf/rakam/boşluk/satır + en sık karakter)
        self.input.textChanged.connect(
            lambda: self.in_stats.setText(self._text_stats(self.input.toPlainText())))
        self.output.textChanged.connect(
            lambda: self.out_stats.setText(self._text_stats(self.output.toPlainText())))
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

    def _on_update_available(self, latest, url):
        if self._update_label is None:
            self._update_label = QLabel()
            self._update_label.setOpenExternalLinks(True)
            self.statusBar().addPermanentWidget(self._update_label)
        self._update_label.setText(
            f'<a href="{url}" style="color:#d9534f;">🔔 Yeni sürüm v{latest} — indir</a>')
        self.statusBar().showMessage(f"Yeni sürüm mevcut: v{latest}", 6000)
        if self._manual_check:
            QMessageBox.information(self, "Güncelleme",
                                    f"Yeni sürüm mevcut: v{latest}\n"
                                    f"Mevcut sürüm: v{APP_VERSION}\n\nİndirmek için: {url}")
        self._manual_check = False

    def _on_up_to_date(self, cur):
        self.statusBar().showMessage(f"✔ En güncel sürüm (v{cur})", 4000)
        if self._manual_check:
            QMessageBox.information(self, "Güncelleme",
                                    f"En güncel sürümü kullanıyorsunuz (v{cur}).")
        self._manual_check = False

    def _on_update_failed(self, err):
        self.statusBar().showMessage("Güncelleme denetimi başarısız (bağlantı yok?)", 4000)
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
            disp = {"\t": "tab"}.get(ch, ch)
            top = f"  ·  en sık: '{disp}' ×{k}"
        uniq = len(set(s))
        return (f"{n} karakter  ·  {letters} harf  ·  {digits} rakam  ·  "
                f"{spaces} boşluk  ·  {lines} satır  ·  {uniq} benzersiz{top}")

    # ------------------------------------------------- pencere durumu kalıcılığı
    @staticmethod
    def _settings():
        return QSettings("CryptoToolbox", "CryptoToolbox")

    def _restore_window_state(self):
        st = self._settings()
        geo = st.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)          # boyut/konum + maximize/fullscreen
        state = st.value("windowState")
        if state is not None:
            self.restoreState(state)           # dock (Pano) konumu/boyutu
        # UI toggle'ları
        self.live_chk.setChecked(st.value("live", False, type=bool))
        self.use_global_key.setChecked(st.value("useGlobalKey", False, type=bool))
        self.global_key.setText(st.value("globalKey", "", type=str))
        # Girdi/çıktı metni
        self.input.setPlainText(st.value("inputText", "", type=str))
        self.output.setPlainText(st.value("outputText", "", type=str))
        # Bölme oranları + son araç: pencere gösterilip son boyutuna ulaşınca uygula
        QTimer.singleShot(0, self._restore_deferred)

    def _restore_deferred(self):
        st = self._settings()
        ms = st.value("mainSplit")
        if ms is not None:
            self.main_split.restoreState(ms)   # sol/orta bölme oranı
        ios = st.value("ioSplit")
        if ios is not None:
            self.io_split.restoreState(ios)    # girdi/parametre/çıktı bölme oranları
        ls = st.value("leftSplit")
        if ls is not None:
            self.left_split.restoreState(ls)   # ağaç/reçete bölme oranı
        self._restore_recipe()                 # reçete ağacını geri yükle + çalıştır
        last = st.value("lastTool", "", type=str)
        if last:
            self._select_tool_by_name(last)    # çıktı taze olarak yeniden hesaplanır

    # --- reçete ağacı serileştirme (kalıcılık) ---
    def _serialize_recipe(self):
        def ser(node):
            return {"op": node["op"].name,
                    "values": node["values"],
                    "children": [ser(c) for c in node["children"]]}
        return [ser(r) for r in self.recipe]

    def _deserialize_recipe(self, data):
        def des(d, parent):
            op = self.registry.get(d.get("op", ""))
            if op is None:          # araç artık yoksa bu düğümü (ve dalını) atla
                return None
            # Kayıtlı değerleri güncel parametre varsayılanlarıyla birleştir
            merged = self._default_values(op)
            for k, v in (d.get("values") or {}).items():
                if k in merged:
                    merged[k] = v
            node = {"op": op, "values": merged, "input": "",
                    "result": None, "children": [], "parent": parent}
            for cd in d.get("children", []):
                cn = des(cd, node)
                if cn is not None:
                    node["children"].append(cn)
            return node
        roots = []
        for d in (data or []):
            n = des(d, None)
            if n is not None:
                roots.append(n)
        return roots

    def _restore_recipe(self):
        st = self._settings()
        self.recipe_src = st.value("recipeSrc", "", type=str)
        recj = st.value("recipe", "", type=str)
        if not recj:
            return
        try:
            self.recipe = self._deserialize_recipe(json.loads(recj))
        except Exception:
            self.recipe = []
            return
        if self.recipe:
            self._rebuild_recipe_tree()
            self._run_recipe()      # ara/nihai sonuçları taze olarak hesapla

    def _select_tool_by_name(self, name):
        for i in range(self.tree.topLevelItemCount()):
            parent = self.tree.topLevelItem(i)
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
        # Girdi/çıktı metni (çok büyükse kaydetme — registry şişmesin)
        itext = self.input.toPlainText()
        otext = self.output.toPlainText()
        st.setValue("inputText", itext if len(itext) <= 500_000 else "")
        st.setValue("outputText", otext if len(otext) <= 500_000 else "")
        # Reçete ağacı (op adları + parametreler; sonuç/parent kaydedilmez, yeniden hesaplanır)
        st.setValue("recipeSrc", self.recipe_src)
        try:
            recj = json.dumps(self._serialize_recipe(), ensure_ascii=False)
        except Exception:
            recj = ""
        st.setValue("recipe", recj if len(recj) <= 1_000_000 else "")
        st.sync()

    def closeEvent(self, e):
        self._save_state()
        super().closeEvent(e)

    def _reset_params(self):
        if not self.current_op:
            return
        self.params.build(self.current_op)
        if self.use_global_key.isChecked():
            self.params.set_key(self.global_key.text())
        self.statusBar().showMessage("Parametreler varsayılana döndürüldü")
        self._after_param_edit()

    def _open_flow(self, steps, input_text):
        self._flow_dlg = FlowDialog(steps, input_text, self)
        self._flow_dlg.show()

    def _set_global_key_from_pin(self, text):
        self.use_global_key.setChecked(True)
        self.global_key.setText(text)   # _apply_global_key tetiklenir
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
        # Önceki brute-force penceresi varsa kapat (üst üste birikmesin)
        if getattr(self, "_brute_dlg", None) is not None:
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
        self.statusBar().showMessage(f"Tam brute-force başladı · {len(ukeys)} temel anahtar · 4 safha")

    def _pin_from(self, widget):
        """Seçili (yoksa tüm) metni panoya ekler."""
        sel = widget.textCursor().selectedText().replace(" ", "\n")
        text = sel if sel.strip() else widget.toPlainText()
        if text.strip():
            self.pinboard.add_item(text)
            self.statusBar().showMessage("Panoya eklendi")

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
        cur = self.current_op.name if self.current_op else None
        self._populate_tree()
        if cur:
            self._select_tool_by_name(cur)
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

    # ------------------------------------------------------------- olaylar
    def _filter_tree(self, text):
        text = text.lower().strip()
        for i in range(self.tree.topLevelItemCount()):
            parent = self.tree.topLevelItem(i)
            any_vis = False
            for j in range(parent.childCount()):
                child = parent.child(j)
                vis = text in child.text(0).lower()
                child.setHidden(not vis)
                any_vis = any_vis or vis
            parent.setHidden(not any_vis and bool(text))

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
        self.input.blockSignals(True)
        self.input.setReadOnly(False)
        if self.input.toPlainText() != self.recipe_src:
            self.input.setPlainText(self.recipe_src)
        self.input.blockSignals(False)
        self.current_op = self.registry.get(name)
        self.op_title.setText(self.current_op.name)
        self.op_desc.setText(self.current_op.description or "")
        self.params.build(self.current_op)
        if self.use_global_key.isChecked():
            self.params.set_key(self.global_key.text())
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
                d[prm.name] = prm.default or (prm.choices[0] if prm.choices else "")
            else:
                d[prm.name] = prm.default if prm.default is not None else ""
        return d

    def _new_node(self, op, parent):
        return {"op": op, "values": self._default_values(op), "input": "",
                "result": None, "children": [], "parent": parent}

    def _add_to_recipe(self, name, as_child=True):
        """Araç ekler. as_child=True ve bir düğüm seçiliyse ona ÇOCUK (dal) olarak,
        aksi halde yeni KÖK adım olarak. Reçete her eklemeden sonra çalıştırılır."""
        op = self.registry.get(name)
        if op is None:
            self.statusBar().showMessage(f"Araç bulunamadı: {name}")
            return
        parent = self.current_step if (as_child and isinstance(self.current_step, dict)) else None
        node = self._new_node(op, parent)
        if parent is None:
            self.recipe.append(node)
        else:
            parent["children"].append(node)
        self._rebuild_recipe_tree(select=node)
        self._run_recipe()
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
        src = self.recipe_src if parent is None else (parent.get("result") or "")
        self.input.blockSignals(True)
        self.input.setReadOnly(parent is not None)
        if self.input.toPlainText() != src:
            self.input.setPlainText(src)
        self.input.blockSignals(False)
        self.output.setPlainText(node.get("result") or "")

    def _on_input_changed(self):
        # Girdi kutusu yalnız KÖK bağlamında reçete kaynağıdır (çocuk düğümde salt-okunur).
        if self.current_step is None:
            self.recipe_src = self.input.toPlainText()
            self._maybe_live()
            if self.recipe:
                self._run_recipe()
        elif isinstance(self.current_step, dict) and self.current_step["parent"] is None:
            self.recipe_src = self.input.toPlainText()
            self._run_recipe()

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
        i = siblings.index(node)
        j = i + delta
        if 0 <= j < len(siblings):
            siblings[i], siblings[j] = siblings[j], siblings[i]
            self._rebuild_recipe_tree(select=node)
            self._run_recipe()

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
        self.current_step = None
        self.input.blockSignals(True)
        self.input.setReadOnly(False)
        if self.input.toPlainText() != self.recipe_src:
            self.input.setPlainText(self.recipe_src)
        self.input.blockSignals(False)

    def _step_remove(self):
        node = self.current_step
        if not isinstance(node, dict):
            self.statusBar().showMessage("Silmek için ağaçtan bir düğüm seçin")
            return
        parent = node["parent"]
        (parent["children"] if parent else self.recipe).remove(node)
        self._exit_node_mode()
        self._rebuild_recipe_tree()
        if self.recipe:
            self._run_recipe()
        else:
            self.output.clear()
            self.statusBar().showMessage("Reçete boşaldı")

    def _recipe_clear(self):
        self.recipe = []
        self._exit_node_mode()
        self._rebuild_recipe_tree()
        self.output.clear()
        self.statusBar().showMessage("Reçete temizlendi")

    def _maybe_recipe_live(self):
        if self.recipe:
            self._run_recipe()

    def _run_recipe(self):
        if not self.recipe:
            self.statusBar().showMessage("Reçete boş — üstten araç seçip '+ Kök' ile ekleyin")
            return

        def run_node(node, src):
            node["input"] = src
            try:
                node["result"] = node["op"].run(src, node["values"])
                err = False
            except Exception as e:
                node["result"] = f"[HATA] {type(e).__name__}: {e}"
                err = True
            for ch in node["children"]:
                if err:
                    ch["result"] = None
                else:
                    run_node(ch, node["result"])

        for root in self.recipe:
            run_node(root, self.recipe_src)
        self._update_tree_labels()
        if isinstance(self.current_step, dict):
            self._sync_node_view()
        else:
            n = self.recipe[0]
            while n["children"]:
                n = n["children"][0]
            self.output.setPlainText(n.get("result") or "")
        self.statusBar().showMessage("Reçete çalıştı")

    def _apply_global_key(self):
        # Genel anahtar onay kutusu değiştiğinde: anahtar isteyen araca anahtarı bas
        if self.use_global_key.isChecked() and self.params.has_key():
            self.params.set_key(self.global_key.text())
        self._after_param_edit()

    def _maybe_live(self):
        # Girdi metni değişimi: yalnız Canlı modda yeniden çalış
        if self.live_chk.isChecked():
            self.run_op()

    def _auto_run(self):
        # Araç seçimi / parametre değişimi: girdi varsa her zaman yeniden çalış
        if self.current_op and self.input.toPlainText().strip():
            self.run_op()

    def run_op(self):
        if not self.current_op:
            self.statusBar().showMessage("Önce bir araç seçin")
            return
        vals = self.params.values()
        if self.use_global_key.isChecked() and "key" in vals:
            vals["key"] = self.global_key.text()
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

    @staticmethod
    def _friendly_error(e: Exception) -> str:
        msg = str(e) or type(e).__name__
        low = msg.lower()
        hint = ""
        if "non-hexadecimal" in low or "non-base" in low or "odd-length" in low:
            hint = "Girdi/anahtar formatı seçimiyle (Hex/Base64/UTF-8) uyuşmuyor olabilir."
        elif "incorrect aes key length" in low or "key length" in low or "key cannot be" in low:
            hint = "Anahtar uzunluğu yanlış. AES: 16/24/32 bayt, DES: 8, 3DES: 16/24 bayt."
        elif "iv must be" in low or "nonce" in low or "incorrect iv" in low:
            hint = "IV/Nonce uzunluğu bloğa uymuyor (AES IV = 16 bayt, DES = 8 bayt)."
        elif "padding is incorrect" in low or "pad" in low:
            hint = "Dolgu/çözme hatası: anahtar, IV veya mod yanlış olabilir."
        elif "invalid base64" in low or "binascii" in low or "incorrect padding" in low:
            hint = "Base64 girdisi bozuk ya da eksik dolgulu (= işareti)."
        elif "tersi yok" in low:
            hint = "Bu anahtar bu şifre için geçersiz (26 ile aralarında asal değil)."
        elif "boş olamaz" in low or "bulunamadı" in low:
            hint = "Zorunlu bir alan boş. Örnek değerleri (placeholder) referans alın."
        elif "rsa" in low or "pem" in low or "import" in low:
            hint = "Geçerli bir PEM anahtar yapıştırın (-----BEGIN ... KEY----- ... -----END-----)."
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
        self._spiral_dlg.show()

    def _swap(self):
        self.input.setPlainText(self.output.toPlainText())

    def _copy(self):
        QApplication.clipboard().setText(self.output.toPlainText())
        self.statusBar().showMessage("Çıktı panoya kopyalandı")
