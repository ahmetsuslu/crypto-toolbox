"""Ana pencere: araç ağacı + girdi/parametre/çıktı panelleri."""
from __future__ import annotations

import re

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTreeWidget,
    QTreeWidgetItem, QPlainTextEdit, QLineEdit, QPushButton, QLabel,
    QScrollArea, QGroupBox, QCheckBox, QApplication, QDockWidget,
)
from PySide6.QtWidgets import QMessageBox
from PySide6.QtCore import Qt, QSettings, QTimer, QUrl
from PySide6.QtGui import QFont, QDesktopServices, QAction

from core.ops import build_registry
from core.version import APP_VERSION
from .param_panel import ParamPanel
from .pinboard import PinboardPanel
from .updater import UpdateChecker, RELEASES_URL, REPO_URL
from .rich_output import RichOutput
from .brute import BruteForceDialog
from .flow import FlowDialog
from .recipe import RecipeDialog


# ★ GSMG — puzzle'a özel araçlar (ağaçta kısayol grubu; asıl kategorileri değişmez)
GSMG_TOOLS = [
    "★ Otomatik analiz (Magic)",
    "OpenSSL AES (enc -pass)", "AES",
    "Beaufort", "Vigenère", "Bifid", "Hill", "Playfair", "ADFGVX",
    "Straddling checkerboard",
    "Spiral kodlama", "Taban / hex çevirici",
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
        self._manual_check = False
        self._update_label = None
        self._build_ui()
        self._build_menu()
        self._populate_tree()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)

        # Sol: arama + ağaç
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(6, 6, 6, 6)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Araç ara…")
        self.search.textChanged.connect(self._filter_tree)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.currentItemChanged.connect(self._on_select)
        lv.addWidget(self.search)
        lv.addWidget(self.tree)
        self.count_lbl = QLabel()
        self.count_lbl.setStyleSheet("color:#888;")
        lv.addWidget(self.count_lbl)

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
        inl.addLayout(in_tools)
        inl.addWidget(self.input)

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
        self.params.changed.connect(self._auto_run)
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
        self.recipe_btn = QPushButton("🧪 Reçete")
        self.recipe_btn.setToolTip("İşlem ağacı: araçları sırayla zincirle (girdi→adım→adım→çıktı)")
        self.recipe_btn.clicked.connect(self._open_recipe)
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
        btn_row.addWidget(self.recipe_btn)
        btn_row.addStretch()
        btn_row.addWidget(self.swap_btn)
        btn_row.addWidget(self.pin_out_btn)
        btn_row.addWidget(self.copy_btn)
        btn_row.addWidget(self.clear_btn)

        out_box = QGroupBox("Çıktı")
        outl = QVBoxLayout(out_box)
        self.output = RichOutput()
        self.output.flow_requested.connect(self._open_flow)
        outl.addWidget(self.output)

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

        # Girdi değişince de canlı mod tetiklensin
        self.input.textChanged.connect(self._maybe_live)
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
        last = st.value("lastTool", "", type=str)
        if last:
            self._select_tool_by_name(last)    # çıktı taze olarak yeniden hesaplanır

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
        st.setValue("live", self.live_chk.isChecked())
        st.setValue("useGlobalKey", self.use_global_key.isChecked())
        st.setValue("globalKey", self.global_key.text())
        st.setValue("lastTool", self.current_op.name if self.current_op else "")
        # Girdi/çıktı metni (çok büyükse kaydetme — registry şişmesin)
        itext = self.input.toPlainText()
        otext = self.output.toPlainText()
        st.setValue("inputText", itext if len(itext) <= 500_000 else "")
        st.setValue("outputText", otext if len(otext) <= 500_000 else "")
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
        self._auto_run()

    def _open_flow(self, steps, input_text):
        self._flow_dlg = FlowDialog(steps, input_text, self)
        self._flow_dlg.show()

    def _set_global_key_from_pin(self, text):
        self.use_global_key.setChecked(True)
        self.global_key.setText(text)   # _apply_global_key tetiklenir
        self.statusBar().showMessage("Genel anahtar panodan ayarlandı")

    def _open_recipe(self):
        self._recipe_dlg = RecipeDialog(self.registry, self.input.toPlainText(), self)
        self._recipe_dlg.send_to_pin.connect(self.pinboard.add_item)
        self._recipe_dlg.show()
        self._recipe_dlg.raise_()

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

    def _populate_tree(self):
        self.tree.clear()
        total = 0
        # ★ GSMG — ilgili araçların kısayolu (asıl kategorilerinden taşınmaz)
        present = {o.name for o in self.registry.all()}
        gsmg = [n for n in GSMG_TOOLS if n in present]
        if gsmg:
            g = QTreeWidgetItem(["★ GSMG"])
            f = g.font(0); f.setBold(True); g.setFont(0, f)
            g.setToolTip(0, "GSMG puzzle için derlenmiş araçlar. Tam Brute-Force: alttaki 🔨 butonu.")
            for n in gsmg:
                ch = QTreeWidgetItem([n])
                ch.setData(0, Qt.UserRole, n)
                g.addChild(ch)
            self.tree.addTopLevelItem(g)
            g.setExpanded(True)
        for cat in self.registry.categories():
            parent = QTreeWidgetItem([cat])
            parent.setExpanded(True)
            f = parent.font(0); f.setBold(True); parent.setFont(0, f)
            for op in self.registry.by_category(cat):
                child = QTreeWidgetItem([op.name])
                child.setData(0, Qt.UserRole, op.name)
                parent.addChild(child)
                total += 1
            self.tree.addTopLevelItem(parent)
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
        self.current_op = self.registry.get(name)
        self.op_title.setText(self.current_op.name)
        self.op_desc.setText(self.current_op.description or "")
        self.params.build(self.current_op)
        if self.use_global_key.isChecked():
            self.params.set_key(self.global_key.text())
        self._auto_run()

    def _apply_global_key(self):
        if self.use_global_key.isChecked() and self.params.has_key():
            self.params.set_key(self.global_key.text())
        self._auto_run()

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

    def _swap(self):
        self.input.setPlainText(self.output.toPlainText())

    def _copy(self):
        QApplication.clipboard().setText(self.output.toPlainText())
        self.statusBar().showMessage("Çıktı panoya kopyalandı")
