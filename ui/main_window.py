import os
import html as html_lib
import shutil
import csv
import sqlite3
from datetime import datetime, timedelta
from PyQt6 import QtWidgets, QtGui, QtCore
from PyQt6.QtWidgets import QMessageBox, QFileDialog, QHeaderView, QMenu

import matplotlib
matplotlib.use('QtAgg')
from matplotlib.figure import Figure
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg

from constants import DB_NAME, BACKUP_DIR, INSURANCE_COMPANIES, POLICY_TYPES
from database.db import Database
from utils.formatting import format_currency
from utils.pdf_exporter import export_html_to_pdf
from utils.policy_pdf_parser import parse_policy_pdf
from utils.whatsapp import clean_phone_for_whatsapp
from ui.styles import DARK_QSS, LIGHT_QSS
from ui.icons import get_icon, get_pixmap
from ui.widgets import ToastNotificationManager
from ui.dialogs import (
    CustomerDialog,
    TransactionDialog,
    WhatsAppDialog,
    FilterWizardDialog,
    ExternalPolicyDialog,
    NotificationPopup,
    CommandPaletteDialog
)


class NumericTableWidgetItem(QtWidgets.QTableWidgetItem):
    def __init__(self, text, raw_value=0.0):
        super().__init__(text)
        try:
            self.raw_value = float(raw_value)
        except (ValueError, TypeError):
            self.raw_value = 0.0

    def __lt__(self, other):
        if isinstance(other, NumericTableWidgetItem):
            return self.raw_value < other.raw_value
        return super().__lt__(other)


class DateTableWidgetItem(QtWidgets.QTableWidgetItem):
    def __init__(self, text, raw_date=""):
        super().__init__(text)
        self.raw_date = raw_date or ""

    def __lt__(self, other):
        if isinstance(other, DateTableWidgetItem):
            if not self.raw_date:
                return False
            if not other.raw_date:
                return True
            return self.raw_date < other.raw_date
        return super().__lt__(other)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, db=None):
        super().__init__()
        self.setWindowTitle("KCM Sigorta & Acente Takip Yazılımı")
        self.resize(1340, 840)
        self.setMinimumSize(1080, 680)
        self.db = db if db is not None else Database(DB_NAME)
        self.settings = QtCore.QSettings("KCM", "Muhasebe")
        self.setAcceptDrops(True)
        self.current_customer_id = None
        self.current_filters = {}
        self.is_dark_mode = False
        self.deleted_tx_cache = {}

        self.apply_theme()
        self.toast = ToastNotificationManager(self)
        self.setup_ui()
        self._setup_shortcuts()
        self.reload_table()
        self.refresh_customer_combo()
        self.load_all_transactions()
        self.load_renewals()
        self.load_external_policies()
        self.load_report_data()
        self.load_dashboard_data()
        self.update_notification_badge()

    def apply_theme(self):
        app = QtWidgets.QApplication.instance()
        if app:
            app.setStyleSheet(DARK_QSS if self.is_dark_mode else LIGHT_QSS)

    def toggle_theme(self):
        self.is_dark_mode = not self.is_dark_mode
        self.apply_theme()
        self.theme_btn.setText(" Aydınlık Mod" if self.is_dark_mode else " Karanlık Mod")
        self.theme_btn.setIcon(get_icon("sun" if self.is_dark_mode else "moon", color="#d29922"))
        if hasattr(self, 'quick_search_btn'):
            self.quick_search_btn.setIcon(get_icon("search", color="#58a6ff" if self.is_dark_mode else "#0969da"))
        if hasattr(self, 'notif_btn'):
            self.notif_btn.setIcon(get_icon("bell", color="#58a6ff" if self.is_dark_mode else "#0969da"))
        if hasattr(self, 'backup_btn'):
            self.backup_btn.setIcon(get_icon("download", color="#58a6ff" if self.is_dark_mode else "#0969da"))
        if hasattr(self, 'exp_menu_btn'):
            self.exp_menu_btn.setIcon(get_icon("upload", color="#58a6ff" if self.is_dark_mode else "#0969da"))
        if hasattr(self, 'logo_label'):
            self.logo_label.setStyleSheet(f"font-size: 13pt; font-weight: 800; color: {'#58a6ff' if self.is_dark_mode else '#0969da'}; letter-spacing: 0.5px;")
        if hasattr(self, 'filter_active_label'):
            self.filter_active_label.setStyleSheet(f"color: {'#58a6ff' if self.is_dark_mode else '#0969da'}; font-weight: bold; font-size: 9pt;")
        # Update card title colors
        for card in (getattr(self, 'card_total_paid', None), getattr(self, 'card_total_debt', None),
                     getattr(self, 'card_net_balance', None), getattr(self, 'card_report_count', None),
                     getattr(self, 'card_report_premium', None), getattr(self, 'kpi_debt', None),
                     getattr(self, 'kpi_monthly_premium', None), getattr(self, 'kpi_upcoming', None),
                     getattr(self, 'kpi_overdue', None)):
            if card and hasattr(card, 'title_label'):
                card.title_label.setStyleSheet(f"color: {'#8b949e' if self.is_dark_mode else '#57606a'}; font-size: 8.5pt; font-weight: 600;")
        self.reload_table()
        self._reload_current_view()
        self.load_renewals()
        self.load_external_policies()
        self.load_report_data()
        self.load_dashboard_data()
        self.update_notification_badge()

    def _setup_shortcuts(self):
        """Global klavye kısayollarını tanımlar."""
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+K"), self, self.open_command_palette)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+N"), self, self.add_customer)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+T"), self, self.add_transaction)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+F"), self, self.focus_current_search)
        QtGui.QShortcut(QtGui.QKeySequence("F5"), self, self.refresh_all_views)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+P"), self, self.export_to_pdf)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+B"), self, self.backup_database)

    def dragEnterEvent(self, event: QtGui.QDragEnterEvent):
        """Pencereye sürüklenen dosyayı kabul eder."""
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.toLocalFile().lower().endswith('.pdf'):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QtGui.QDropEvent):
        """Bırakılan PDF dosyasını otomatik ayrıştırır."""
        for url in event.mimeData().urls():
            file_path = url.toLocalFile()
            if file_path.lower().endswith('.pdf'):
                self._handle_dropped_pdf(file_path)
                break

    def _handle_dropped_pdf(self, file_path):
        try:
            parsed = parse_policy_pdf(file_path)
        except Exception as e:
            QMessageBox.warning(self, "PDF Hatası", f"PDF dosyası işlenirken beklenmeyen bir hata oluştu:\n{str(e)}")
            return
        if not parsed.get('success'):
            QMessageBox.warning(self, "Hata", f"PDF okunamadı:\n{parsed.get('error', 'Bilinmeyen hata')}")
            return
        dlg = ExternalPolicyDialog(self, initial_pdf_data=parsed)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            self.db.add_external_policy(
                customer_name=data['customer_name'],
                tc_no=data['tc_no'],
                phone=data['phone'],
                plate_no=data['plate_no'],
                ruhsat_no=data['ruhsat_no'],
                chassis_no=data['chassis_no'],
                insurance_company=data['insurance_company'],
                policy_type=data['policy_type'],
                policy_no=data['policy_no'],
                issue_date=data['issue_date'],
                end_date=data['end_date'],
                premium=data['premium'],
                notes=data['notes']
            )
            self.load_external_policies()
            self.update_notification_badge()
            self.load_dashboard_data()
            self.tabs.setCurrentIndex(4)  # Dış Poliçeler Sekmesi
            QMessageBox.information(self, "Kaydedildi", "Sürüklenen poliçe başarıyla kaydedildi!")

    def open_command_palette(self):
        """Ctrl + K evrensel komut paletini açar."""
        dlg = CommandPaletteDialog(self, db=self.db)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted and dlg.selected_target:
            target = dlg.selected_target
            t_type = target.get('type')
            t_id = target.get('id')
            if t_type == 'customer':
                self.tabs.setCurrentIndex(1)  # Müşteriler
                self.select_customer_in_table(t_id)
            elif t_type == 'transaction':
                self.tabs.setCurrentIndex(2)  # Poliçeler
                self.highlight_transaction_in_table(t_id)
            elif t_type == 'external':
                self.tabs.setCurrentIndex(4)  # Dış Poliçeler
                self.highlight_external_in_table(t_id)

    def select_customer_in_table(self, cust_id):
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item and item.text() == str(cust_id):
                self.table.selectRow(row)
                self.table.scrollToItem(item)
                break

    def highlight_transaction_in_table(self, tx_id):
        self.customer_combo.setCurrentIndex(0)
        self.load_all_transactions()
        for row in range(self.transaction_table.rowCount()):
            item = self.transaction_table.item(row, 0)
            if item and item.text() == str(tx_id):
                self.transaction_table.selectRow(row)
                self.transaction_table.scrollToItem(item)
                break

    def highlight_external_in_table(self, ep_id):
        self.load_external_policies()
        for row in range(self.ext_table.rowCount()):
            item = self.ext_table.item(row, 0)
            if item and item.text() == str(ep_id):
                self.ext_table.selectRow(row)
                self.ext_table.scrollToItem(item)
                break

    def focus_current_search(self):
        idx = self.tabs.currentIndex()
        if idx == 1:  # Müşteriler
            self.search.setFocus()
            self.search.selectAll()
        elif idx == 2:  # Poliçeler
            self.customer_search.setFocus()
            self.customer_search.selectAll()
        elif idx == 4:  # Dış Poliçeler
            if hasattr(self, 'ext_search'):
                self.ext_search.setFocus()
                self.ext_search.selectAll()
        else:
            self.open_command_palette()

    def refresh_all_views(self):
        self.reload_table()
        self.refresh_customer_combo()
        if self.current_customer_id:
            self.load_transactions_data(self.current_customer_id, self.current_filters)
        else:
            self.load_all_transactions(self.current_filters)
        self.load_renewals()
        self.load_external_policies()
        self.load_report_data()
        self.load_dashboard_data()
        self.update_notification_badge()
        if hasattr(self, 'statusbar'):
            self.statusbar.showMessage("✅ Veriler ve tablolar yenilendi (F5)", 3000)

    def closeEvent(self, event):
        """Kolon genişliklerini kaydeder."""
        try:
            self.settings.setValue("customer_table_state", self.table.horizontalHeader().saveState())
            self.settings.setValue("transaction_table_state", self.transaction_table.horizontalHeader().saveState())
            self.settings.setValue("renewal_table_state", self.renewal_table.horizontalHeader().saveState())
            self.settings.setValue("ext_table_state", self.ext_table.horizontalHeader().saveState())
            if hasattr(self, 'customer_splitter'):
                self.settings.setValue("customer_splitter_state", self.customer_splitter.saveState())
        except Exception:
            pass
        self.db.close()
        super().closeEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'toast'):
            self.toast._reposition()
        if hasattr(self, '_reposition_batch_bar'):
            self._reposition_batch_bar()

    def _create_badge_widget(self, text, bg_color, text_color):
        container = QtWidgets.QWidget()
        container.setObjectName("actionCell")
        container.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        lay = QtWidgets.QHBoxLayout(container)
        lay.setContentsMargins(2, 1, 2, 1)
        lay.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        lbl = QtWidgets.QLabel(text)
        lbl.setStyleSheet(f"""
            background-color: {bg_color};
            color: {text_color};
            font-size: 8pt;
            font-weight: 700;
            border-radius: 8px;
            padding: 2px 6px;
        """)
        lay.addWidget(lbl)
        return container

    def _get_due_badge(self, end_date_str):
        if not end_date_str or len(end_date_str.strip()) < 8:
            return None
        try:
            ed = datetime.strptime(end_date_str[:10], "%Y-%m-%d").date()
            today = datetime.now().date()
            diff = (ed - today).days
            if diff < 0:
                bg = "rgba(248, 81, 73, 0.18)" if self.is_dark_mode else "#ffebe9"
                fg = "#ff7b72" if self.is_dark_mode else "#cf222e"
                return self._create_badge_widget(f"🚨 Geçti ({abs(diff)}g)", bg, fg)
            elif diff <= 7:
                bg = "rgba(210, 153, 34, 0.2)" if self.is_dark_mode else "#fff8c5"
                fg = "#d29922" if self.is_dark_mode else "#9a6700"
                return self._create_badge_widget(f"⚠️ Kritik ({diff}g)", bg, fg)
            elif diff <= 30:
                bg = "rgba(56, 139, 253, 0.18)" if self.is_dark_mode else "#ddf4ff"
                fg = "#58a6ff" if self.is_dark_mode else "#0969da"
                return self._create_badge_widget(f"📅 {diff} gün", bg, fg)
            else:
                bg = "rgba(46, 160, 67, 0.18)" if self.is_dark_mode else "#dafbe1"
                fg = "#3fb950" if self.is_dark_mode else "#1a7f37"
                return self._create_badge_widget(f"✅ {diff} gün", bg, fg)
        except Exception:
            return None

    def _get_payment_badge(self, payment_type):
        if payment_type == 'cash':
            bg = "rgba(46, 160, 67, 0.18)" if self.is_dark_mode else "#dafbe1"
            fg = "#3fb950" if self.is_dark_mode else "#1a7f37"
            return self._create_badge_widget("💵 Nakit", bg, fg)
        elif payment_type == 'credit_card':
            bg = "rgba(56, 139, 253, 0.18)" if self.is_dark_mode else "#ddf4ff"
            fg = "#58a6ff" if self.is_dark_mode else "#0969da"
            return self._create_badge_widget("💳 Kart", bg, fg)
        elif payment_type == 'bank_transfer':
            bg = "rgba(137, 87, 229, 0.18)" if self.is_dark_mode else "#fbefff"
            fg = "#bc8cff" if self.is_dark_mode else "#8250df"
            return self._create_badge_widget("🏦 Havale", bg, fg)
        return None

    def setup_ui(self):
        main_widget = QtWidgets.QWidget()
        self.setCentralWidget(main_widget)
        main_layout = QtWidgets.QVBoxLayout(main_widget)
        main_layout.setContentsMargins(14, 14, 14, 14)
        main_layout.setSpacing(10)

        # Üst Araç Çubuğu (Toolbar)
        top_bar = QtWidgets.QHBoxLayout()
        top_bar.setSpacing(10)
        top_bar.setContentsMargins(0, 0, 0, 4)

        self.logo_label = QtWidgets.QLabel("🛡️  KCM SİGORTA ACENTESİ")
        self.logo_label.setStyleSheet("font-size: 13pt; font-weight: 800; color: #0969da; letter-spacing: 0.5px;")
        top_bar.addWidget(self.logo_label)

        self.quick_search_btn = QtWidgets.QPushButton(" Hızlı Bul (Ctrl+K)")
        self.quick_search_btn.setIcon(get_icon("search", color="#58a6ff" if self.is_dark_mode else "#0969da"))
        self.quick_search_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.quick_search_btn.setToolTip("Spotlight: İsim, Plaka, TC, Poliçe No ara")
        self.quick_search_btn.clicked.connect(self.open_command_palette)
        top_bar.addWidget(self.quick_search_btn)

        top_bar.addStretch()

        self.notif_btn = QtWidgets.QPushButton(" Bildirimler")
        self.notif_btn.setIcon(get_icon("bell", color="#58a6ff" if self.is_dark_mode else "#0969da"))
        self.notif_btn.setObjectName("notifBtn")
        self.notif_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.notif_btn.clicked.connect(self.open_notifications)
        top_bar.addWidget(self.notif_btn)

        self.theme_btn = QtWidgets.QPushButton(" Aydınlık Mod" if self.is_dark_mode else " Karanlık Mod")
        self.theme_btn.setIcon(get_icon("sun" if self.is_dark_mode else "moon", color="#d29922"))
        self.theme_btn.setObjectName("themeToggleBtn")
        self.theme_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.theme_btn.clicked.connect(self.toggle_theme)
        top_bar.addWidget(self.theme_btn)

        self.backup_btn = QtWidgets.QPushButton(" Yedek Al")
        self.backup_btn.setIcon(get_icon("download", color="#58a6ff" if self.is_dark_mode else "#0969da"))
        self.backup_btn.setToolTip("Veritabanı Yedeği Al (Ctrl+B)")
        self.backup_btn.clicked.connect(self.backup_database)
        top_bar.addWidget(self.backup_btn)

        self.exp_menu_btn = QtWidgets.QPushButton(" Dışa Aktar ▼")
        self.exp_menu_btn.setIcon(get_icon("upload", color="#58a6ff" if self.is_dark_mode else "#0969da"))
        menu = QtWidgets.QMenu(self)
        a1 = menu.addAction("Müşterileri Excel/CSV Olarak Kaydet")
        a1.triggered.connect(self.export_customers_csv)
        a2 = menu.addAction("Poliçeleri Excel/CSV Olarak Kaydet")
        a2.triggered.connect(self.export_transactions_csv)
        a3 = menu.addAction("Müşteri Listesini CSV'den İçe Aktar")
        a3.triggered.connect(self.import_customers_csv)
        self.exp_menu_btn.setMenu(menu)
        top_bar.addWidget(self.exp_menu_btn)

        main_layout.addLayout(top_bar)

        # 6 Ana Sekme (Dashboard dahil)
        self.tabs = QtWidgets.QTabWidget()
        self.setup_dashboard_tab()
        self.setup_customer_tab()
        self.setup_transactions_tab()
        self.setup_renewals_tab()
        self.setup_external_policies_tab()
        self.setup_report_tab()
        self.tabs.currentChanged.connect(lambda _: self._check_batch_selection())
        main_layout.addWidget(self.tabs)

        self._setup_batch_action_bar()

    # ── 0. Genel Bakış (Dashboard) Sekmesi ──

    def setup_dashboard_tab(self):
        tab = QtWidgets.QWidget()
        self.tabs.addTab(tab, "🏠  Genel Bakış")
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)

        content = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(content)
        layout.setContentsMargins(8, 10, 8, 10)
        layout.setSpacing(10)

        # 1. KPI Kartları Satırı (4 Adet)
        kpi_layout = QtWidgets.QHBoxLayout()
        kpi_layout.setSpacing(10)

        rec_color = "#f85149" if self.is_dark_mode else "#cf222e"
        ciro_color = "#3fb950" if self.is_dark_mode else "#1a7f37"
        up_color = "#58a6ff" if self.is_dark_mode else "#0969da"
        crit_color = "#d29922" if self.is_dark_mode else "#9a6700"

        self.kpi_debt = self._create_kpi_card("💰 Bekleyen Toplam Alacak", "₺ 0,00", rec_color, "Müşteri borçları toplamı")
        self.kpi_monthly_premium = self._create_kpi_card("💵 Bu Ayki Prim Üretimi", "₺ 0,00", ciro_color, "Bu ay kesilen poliçeler")
        self.kpi_upcoming = self._create_kpi_card("⏰ Yaklaşan Vadeler (30 Gün)", "0 Adet", up_color, "Yenilenmesi gerekenler")
        self.kpi_overdue = self._create_kpi_card("🚨 Günü Geçmiş Poliçeler", "0 Adet", crit_color, "Acil takip gerektirenler")

        kpi_layout.addWidget(self.kpi_debt)
        kpi_layout.addWidget(self.kpi_monthly_premium)
        kpi_layout.addWidget(self.kpi_upcoming)
        kpi_layout.addWidget(self.kpi_overdue)
        layout.addLayout(kpi_layout)

        # 2. Hızlı Aksiyon & Sürükle-Bırak Bilgi Çubuğu
        action_bar = QtWidgets.QFrame()
        action_bar.setObjectName("statCard")
        a_bar_lay = QtWidgets.QHBoxLayout(action_bar)
        a_bar_lay.setContentsMargins(12, 8, 12, 8)
        a_bar_lay.setSpacing(10)

        drop_hint = QtWidgets.QLabel("📄 <b>PDF Sürükle-Bırak:</b> Herhangi bir poliçe PDF'ini bu pencereye bırakarak anında sisteme aktarabilirsiniz.")
        drop_hint.setStyleSheet(f"font-size: 8.5pt; color: {'#58a6ff' if self.is_dark_mode else '#0969da'};")
        a_bar_lay.addWidget(drop_hint)
        a_bar_lay.addStretch()

        btn_new_cust = QtWidgets.QPushButton(" Yeni Müşteri")
        btn_new_cust.setIcon(get_icon("user", color="#ffffff"))
        btn_new_cust.setObjectName("primaryBtn")
        btn_new_cust.clicked.connect(self.add_customer)
        a_bar_lay.addWidget(btn_new_cust)

        btn_new_pol = QtWidgets.QPushButton(" Yeni Poliçe")
        btn_new_pol.setIcon(get_icon("plus", color="#ffffff"))
        btn_new_pol.setObjectName("successBtn")
        btn_new_pol.clicked.connect(self.add_transaction)
        a_bar_lay.addWidget(btn_new_pol)

        btn_scan_pdf = QtWidgets.QPushButton(" Poliçe PDF Yükle")
        btn_scan_pdf.setIcon(get_icon("folder", color="#ffffff" if self.is_dark_mode else "#1f2328"))
        btn_scan_pdf.clicked.connect(self.upload_external_policy_pdf)
        a_bar_lay.addWidget(btn_scan_pdf)

        layout.addWidget(action_bar)

        # 3. Matplotlib Grafikleri (Şirket Pasta + Aylık Çubuk)
        charts_box = QtWidgets.QHBoxLayout()
        charts_box.setSpacing(10)

        c1_frame = QtWidgets.QFrame()
        c1_frame.setObjectName("statCard")
        c1_lay = QtWidgets.QVBoxLayout(c1_frame)
        c1_lay.setContentsMargins(10, 8, 10, 8)
        c1_title = QtWidgets.QLabel("<b>🏢 Şirket Üretim Dağılımı (Bu Ay)</b>")
        c1_title.setStyleSheet(f"font-size: 9pt; color: {'#58a6ff' if self.is_dark_mode else '#0969da'};")
        c1_lay.addWidget(c1_title)

        self.chart_fig_company = Figure(figsize=(4, 2.5), dpi=90)
        self.chart_canvas_company = FigureCanvasQTAgg(self.chart_fig_company)
        self.chart_canvas_company.setMinimumHeight(190)
        c1_lay.addWidget(self.chart_canvas_company)
        charts_box.addWidget(c1_frame, 1)

        c2_frame = QtWidgets.QFrame()
        c2_frame.setObjectName("statCard")
        c2_lay = QtWidgets.QVBoxLayout(c2_frame)
        c2_lay.setContentsMargins(10, 8, 10, 8)
        c2_title = QtWidgets.QLabel("<b>📈 Son 6 Ayın Prim Üretim Trendi</b>")
        c2_title.setStyleSheet(f"font-size: 9pt; color: {'#58a6ff' if self.is_dark_mode else '#0969da'};")
        c2_lay.addWidget(c2_title)

        self.chart_fig_monthly = Figure(figsize=(4, 2.5), dpi=90)
        self.chart_canvas_monthly = FigureCanvasQTAgg(self.chart_fig_monthly)
        self.chart_canvas_monthly.setMinimumHeight(190)
        c2_lay.addWidget(self.chart_canvas_monthly)
        charts_box.addWidget(c2_frame, 1)

        layout.addLayout(charts_box)

        # 4. Hızlı Mini Tablolar (Acil Vadeler & Son Hareketler)
        mini_tables_box = QtWidgets.QHBoxLayout()
        mini_tables_box.setSpacing(10)

        t1_frame = QtWidgets.QFrame()
        t1_frame.setObjectName("statCard")
        t1_lay = QtWidgets.QVBoxLayout(t1_frame)
        t1_lay.setContentsMargins(10, 8, 10, 8)
        t1_h = QtWidgets.QHBoxLayout()
        t1_title = QtWidgets.QLabel("<b>🚨 En Acil 5 Vade Bildirimi</b>")
        t1_title.setStyleSheet(f"font-size: 9pt; color: {'#ff7b72' if self.is_dark_mode else '#cf222e'};")
        t1_h.addWidget(t1_title)
        t1_h.addStretch()
        t1_btn = QtWidgets.QPushButton("Tümünü Gör →")
        t1_btn.setStyleSheet("font-size: 8pt; padding: 2px 8px;")
        t1_btn.clicked.connect(lambda: self.tabs.setCurrentIndex(3))
        t1_h.addWidget(t1_btn)
        t1_lay.addLayout(t1_h)

        self.dash_renewals_table = QtWidgets.QTableWidget(0, 5)
        self.dash_renewals_table.setHorizontalHeaderLabels(["Müşteri", "Poliçe / Şirket", "Plaka", "Kalan Gün", "İşlem"])
        self.dash_renewals_table.verticalHeader().setVisible(False)
        self.dash_renewals_table.verticalHeader().setDefaultSectionSize(36)
        self.dash_renewals_table.setAlternatingRowColors(True)
        self.dash_renewals_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.dash_renewals_table.setColumnWidth(1, 130)
        self.dash_renewals_table.setColumnWidth(2, 90)
        self.dash_renewals_table.setColumnWidth(3, 125)
        self.dash_renewals_table.setColumnWidth(4, 105)
        self.dash_renewals_table.setMinimumHeight(190)
        self.dash_renewals_table.setMaximumHeight(230)
        t1_lay.addWidget(self.dash_renewals_table)
        mini_tables_box.addWidget(t1_frame, 1)

        t2_frame = QtWidgets.QFrame()
        t2_frame.setObjectName("statCard")
        t2_lay = QtWidgets.QVBoxLayout(t2_frame)
        t2_lay.setContentsMargins(10, 8, 10, 8)
        t2_h = QtWidgets.QHBoxLayout()
        t2_title = QtWidgets.QLabel("<b>⚡ Son Eklenen 5 İşlem / Poliçe</b>")
        t2_title.setStyleSheet(f"font-size: 9pt; color: {'#58a6ff' if self.is_dark_mode else '#0969da'};")
        t2_h.addWidget(t2_title)
        t2_h.addStretch()
        t2_btn = QtWidgets.QPushButton("Tümünü Gör →")
        t2_btn.setStyleSheet("font-size: 8pt; padding: 2px 8px;")
        t2_btn.clicked.connect(lambda: self.tabs.setCurrentIndex(2))
        t2_h.addWidget(t2_btn)
        t2_lay.addLayout(t2_h)

        self.dash_recent_table = QtWidgets.QTableWidget(0, 4)
        self.dash_recent_table.setHorizontalHeaderLabels(["Tarih", "Müşteri", "Açıklama / Şirket", "Tutar"])
        self.dash_recent_table.verticalHeader().setVisible(False)
        self.dash_recent_table.verticalHeader().setDefaultSectionSize(36)
        self.dash_recent_table.setAlternatingRowColors(True)
        self.dash_recent_table.setColumnWidth(0, 80)
        self.dash_recent_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.dash_recent_table.setColumnWidth(2, 130)
        self.dash_recent_table.setColumnWidth(3, 95)
        self.dash_recent_table.setMinimumHeight(190)
        self.dash_recent_table.setMaximumHeight(230)
        t2_lay.addWidget(self.dash_recent_table)
        mini_tables_box.addWidget(t2_frame, 1)

        layout.addLayout(mini_tables_box)

        scroll.setWidget(content)
        tab_lay = QtWidgets.QVBoxLayout(tab)
        tab_lay.setContentsMargins(0, 0, 0, 0)
        tab_lay.addWidget(scroll)

    def _create_kpi_card(self, title, val, val_color, subtitle=""):
        card = QtWidgets.QFrame()
        card.setObjectName("kpiCard")
        lay = QtWidgets.QVBoxLayout(card)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(2)

        t_lbl = QtWidgets.QLabel(title)
        t_lbl.setStyleSheet(f"font-size: 8.5pt; font-weight: 600; color: {'#8b949e' if self.is_dark_mode else '#57606a'};")
        lay.addWidget(t_lbl)

        v_lbl = QtWidgets.QLabel(val)
        v_lbl.setStyleSheet(f"font-size: 14pt; font-weight: 800; color: {val_color};")
        lay.addWidget(v_lbl)

        if subtitle:
            s_lbl = QtWidgets.QLabel(subtitle)
            s_lbl.setStyleSheet(f"font-size: 7.5pt; color: {'#6e7681' if self.is_dark_mode else '#8c959f'};")
            lay.addWidget(s_lbl)

        card.value_label = v_lbl
        card.title_label = t_lbl
        return card

    def load_dashboard_data(self):
        """Dashboard KPI'larını, grafiklerini ve mini tablolarını günceller."""
        if not hasattr(self, 'kpi_debt'):
            return

        # 1. KPI Hesaplamaları
        debt_summary = self.db.get_debt_summary()
        total_rec = debt_summary.get('receivable', 0)
        self.kpi_debt.value_label.setText(format_currency(total_rec))

        cur_year = datetime.now().year
        cur_month = datetime.now().month
        report = self.db.get_company_production_report(cur_year, cur_month)
        total_prem = sum(r[2] for r in report['companies'])
        self.kpi_monthly_premium.value_label.setText(format_currency(total_prem))

        notifs = self.db.get_all_notifications(max_days=30)
        overdue_cnt = sum(1 for n in notifs if n['is_overdue'])
        upcoming_cnt = len(notifs) - overdue_cnt
        self.kpi_upcoming.value_label.setText(f"{upcoming_cnt} Adet")
        self.kpi_overdue.value_label.setText(f"{overdue_cnt} Adet")

        # 2. Matplotlib Grafikleri
        self._draw_dashboard_charts(report)

        # 3. Mini Tablolar
        self._load_dashboard_mini_tables(notifs)

    def _draw_dashboard_charts(self, report=None):
        if not hasattr(self, 'chart_canvas_company') or not hasattr(self, 'chart_canvas_monthly'):
            return

        is_dark = self.is_dark_mode
        bg_color = '#161b22' if is_dark else '#ffffff'
        text_color = '#e6edf3' if is_dark else '#24292f'

        # Şirket Dağılımı Donut/Pasta Grafiği
        self.chart_fig_company.clear()
        ax1 = self.chart_fig_company.add_subplot(111)
        self.chart_fig_company.patch.set_facecolor(bg_color)
        ax1.set_facecolor(bg_color)

        companies = [c for c in (report['companies'] if report else []) if c[2] > 0][:5]
        if companies:
            values = [c[2] for c in companies]
            total_prem = sum(values)
            colors = ['#1f6feb', '#238636', '#8957e5', '#d29922', '#da3633']
            wedges, texts, autotexts = ax1.pie(
                values,
                autopct=lambda p: f"%{p:.0f}" if p >= 7 else "",
                pctdistance=0.72,
                startangle=140,
                colors=colors[:len(values)],
                wedgeprops=dict(width=0.42, edgecolor=bg_color, linewidth=1.5)
            )
            for at in autotexts:
                at.set_color('#ffffff')
                at.set_fontsize(7.5)
                at.set_weight('bold')

            # Donut ortasına toplam tutar bilgisi
            muted_color = '#8b949e' if is_dark else '#57606a'
            ax1.text(0, 0.12, "Toplam", horizontalalignment='center',
                     verticalalignment='center', color=muted_color, fontsize=7, fontweight='600')
            ax1.text(0, -0.12, format_currency(total_prem), horizontalalignment='center',
                     verticalalignment='center', color=text_color, fontsize=8, fontweight='bold')

            # Sağ tarafa düzenli ve okunaklı lejant
            legend_labels = [
                f"{c[0][:12]}: %{c[2]/total_prem*100:.0f}"
                for c in companies
            ]
            ax1.legend(
                wedges, legend_labels,
                loc="center left",
                bbox_to_anchor=(0.96, 0.5),
                frameon=False,
                fontsize=7.5,
                labelcolor=text_color
            )
            self.chart_fig_company.subplots_adjust(left=0.03, right=0.60, top=0.92, bottom=0.08)
        else:
            ax1.text(0.5, 0.5, 'Henüz Bu Ay Üretim Verisi Yok', horizontalalignment='center',
                     verticalalignment='center', color=text_color, fontsize=8.5)
            self.chart_fig_company.subplots_adjust(left=0.05, right=0.95, top=0.95, bottom=0.05)

        ax1.axis('equal')
        self.chart_canvas_company.draw()

        # Aylık Üretim Çubuk Grafiği
        self.chart_fig_monthly.clear()
        ax2 = self.chart_fig_monthly.add_subplot(111)
        self.chart_fig_monthly.patch.set_facecolor(bg_color)
        ax2.set_facecolor(bg_color)

        now = datetime.now()
        month_labels = []
        month_values = []
        month_names = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]

        for i in range(5, -1, -1):
            m_date = now - timedelta(days=i * 30)
            rep_m = self.db.get_company_production_report(m_date.year, m_date.month)
            m_val = sum(c[2] for c in rep_m['companies'])
            month_labels.append(month_names[m_date.month - 1])
            month_values.append(m_val)

        bar_color = '#1f6feb' if is_dark else '#0969da'
        ax2.bar(month_labels, month_values, color=bar_color, width=0.52)
        ax2.tick_params(axis='x', colors=text_color, labelsize=7.5)
        ax2.tick_params(axis='y', colors=text_color, labelsize=7)
        for spine in ax2.spines.values():
            spine.set_color('#30363d' if is_dark else '#d0d7de')
        ax2.yaxis.grid(True, linestyle='--', alpha=0.3, color='#8b949e')

        try:
            self.chart_fig_monthly.subplots_adjust(left=0.18, right=0.95, top=0.92, bottom=0.18)
        except Exception:
            pass
        self.chart_canvas_monthly.draw()

    def _load_dashboard_mini_tables(self, notifs=None):
        # 1. Acil Vadeler
        self.dash_renewals_table.setRowCount(0)
        items = notifs[:5] if notifs else []
        for n in items:
            r = self.dash_renewals_table.rowCount()
            self.dash_renewals_table.insertRow(r)
            self.dash_renewals_table.setItem(r, 0, QtWidgets.QTableWidgetItem(n['customer_name']))
            self.dash_renewals_table.setItem(r, 1, QtWidgets.QTableWidgetItem(f"{n['policy_type']} - {n['insurance_company']}"))
            self.dash_renewals_table.setItem(r, 2, QtWidgets.QTableWidgetItem(n['plate_no'] or "—"))
            
            badge = self._get_due_badge(n['end_date'])
            if badge:
                self.dash_renewals_table.setCellWidget(r, 3, badge)
            else:
                self.dash_renewals_table.setItem(r, 3, QtWidgets.QTableWidgetItem(n['end_date']))

            wa_cell = QtWidgets.QWidget()
            wa_cell.setObjectName("actionCell")
            wa_cell.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
            w_lay = QtWidgets.QHBoxLayout(wa_cell)
            w_lay.setContentsMargins(2, 2, 2, 2)
            w_btn = QtWidgets.QPushButton(" WhatsApp")
            w_btn.setIcon(get_icon("whatsapp", color="#ffffff", size=14))
            w_btn.setObjectName("tableWaBtn")
            w_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            w_btn.clicked.connect(lambda _, cn=n['customer_name'], ph=n['phone'], pl=n['plate_no'], pt=n['policy_type'], ed=n['end_date']:
                                  self._open_renewal_whatsapp(cn, ph, pl, pt, ed))
            w_lay.addWidget(w_btn)
            self.dash_renewals_table.setCellWidget(r, 4, wa_cell)

        # 2. Son Hareketler
        self.dash_recent_table.setRowCount(0)
        recent_txs = self.db.get_all_transactions()[:5]
        for t in recent_txs:
            r = self.dash_recent_table.rowCount()
            self.dash_recent_table.insertRow(r)
            d_str = t[5][:10] if t[5] else ""
            c_name = t[6] or "Müşteri"
            desc_str = f"{t[8] or ''} {t[7] or t[2]}".strip()
            amt_val = float(t[1])
            is_inc = t[3] == 'income'

            self.dash_recent_table.setItem(r, 0, QtWidgets.QTableWidgetItem(d_str))
            self.dash_recent_table.setItem(r, 1, QtWidgets.QTableWidgetItem(c_name))
            self.dash_recent_table.setItem(r, 2, QtWidgets.QTableWidgetItem(desc_str or ("Tahsilat" if is_inc else "Poliçe")))

            amt_item = QtWidgets.QTableWidgetItem(f"{'+ ' if is_inc else '- '}{format_currency(amt_val)}")
            amt_color = QtGui.QColor("#3fb950" if self.is_dark_mode else "#1a7f37") if is_inc else QtGui.QColor("#f85149" if self.is_dark_mode else "#cf222e")
            amt_item.setForeground(amt_color)
            amt_item.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.Bold))
            amt_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
            self.dash_recent_table.setItem(r, 3, amt_item)

    # ── 1. Müşteriler Sekmesi ──

    def setup_customer_tab(self):
        tab = QtWidgets.QWidget()
        self.tabs.addTab(tab, "👥  Müşteriler")
        vbox = QtWidgets.QVBoxLayout(tab)
        vbox.setContentsMargins(8, 12, 8, 8)
        vbox.setSpacing(10)

        header = QtWidgets.QHBoxLayout()
        header.setSpacing(8)

        add_btn = QtWidgets.QPushButton("＋ Yeni Müşteri")
        add_btn.setObjectName("primaryBtn")
        add_btn.clicked.connect(self.add_customer)
        header.addWidget(add_btn)

        edit_btn = QtWidgets.QPushButton("✏ Düzenle")
        edit_btn.setObjectName("primaryBtn")
        edit_btn.clicked.connect(self.edit_customer)
        header.addWidget(edit_btn)

        del_btn = QtWidgets.QPushButton("🗑 Sil")
        del_btn.setObjectName("dangerBtn")
        del_btn.clicked.connect(self.delete_customer)
        header.addWidget(del_btn)

        self.transaction_btn = QtWidgets.QPushButton("📋 Poliçe Ekle")
        self.transaction_btn.setObjectName("successBtn")
        self.transaction_btn.setEnabled(False)
        self.transaction_btn.clicked.connect(self.add_transaction)
        header.addWidget(self.transaction_btn)

        self.wa_customer_btn = QtWidgets.QPushButton("💬 WhatsApp")
        self.wa_customer_btn.setObjectName("whatsappBtn")
        self.wa_customer_btn.setEnabled(False)
        self.wa_customer_btn.clicked.connect(self.open_whatsapp_dialog)
        header.addWidget(self.wa_customer_btn)

        header.addStretch()

        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("🔍 İsim, Plaka, Ruhsat No, Telefon veya TC...")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(260)
        self.search.textChanged.connect(self.reload_table)
        header.addWidget(self.search)

        refresh_btn = QtWidgets.QPushButton("⟳")
        refresh_btn.setFixedWidth(32)
        refresh_btn.setToolTip("Yenile")
        refresh_btn.clicked.connect(self.reload_table)
        header.addWidget(refresh_btn)

        vbox.addLayout(header)

        self.table = QtWidgets.QTableWidget(0, 10)
        self.table.setHorizontalHeaderLabels(
            ["ID", "Adı", "Soyadı", "Araç Plakası", "Ruhsat No", "Telefon", "TC Kimlik No", "Adres", "Notlar", "Kalan Bakiye"])
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setAlternatingRowColors(True)
        self.table.setColumnHidden(0, True)
        self.table.setColumnWidth(1, 105)
        self.table.setColumnWidth(2, 105)
        self.table.setColumnWidth(3, 105)
        self.table.setColumnWidth(4, 100)
        self.table.setColumnWidth(5, 115)
        self.table.setColumnWidth(6, 115)
        self.table.setColumnWidth(7, 140)
        self.table.setColumnWidth(8, 140)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self.on_customer_table_selection)

        # Tablo Çift Tık & Sağ Tık
        self.table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_customer_context_menu)
        self.table.itemDoubleClicked.connect(self.edit_customer)

        # Master-Detail Splitter
        self.customer_splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        self.customer_splitter.setHandleWidth(10)
        self.customer_splitter.setChildrenCollapsible(False)

        table_box = QtWidgets.QWidget()
        t_lay = QtWidgets.QVBoxLayout(table_box)
        t_lay.setContentsMargins(0, 0, 0, 0)
        t_lay.addWidget(self.table)
        self.customer_splitter.addWidget(table_box)

        self.customer_detail_card = self._create_customer_detail_card()
        self.customer_splitter.addWidget(self.customer_detail_card)
        self.customer_splitter.setStretchFactor(0, 7)
        self.customer_splitter.setStretchFactor(1, 3)

        # Kayıtlı splitter ve header durumlarını geri yükle
        cust_t_state = self.settings.value("customer_table_state")
        if cust_t_state:
            try: self.table.horizontalHeader().restoreState(cust_t_state)
            except Exception: pass
        cust_s_state = self.settings.value("customer_splitter_state")
        if cust_s_state:
            try: self.customer_splitter.restoreState(cust_s_state)
            except Exception: pass
        self.customer_splitter.setHandleWidth(10)

        vbox.addWidget(self.customer_splitter)

        self.statusbar = QtWidgets.QStatusBar()
        self.setStatusBar(self.statusbar)
        self.total_label = QtWidgets.QLabel()
        self.total_label.setStyleSheet("font-size: 9.5pt; font-weight: bold; padding: 2px 6px;")
        self.statusbar.addPermanentWidget(self.total_label)

    # ── Müşteri Detay Paneli (Master-Detail) ──

    def _create_customer_detail_card(self):
        card = QtWidgets.QFrame()
        card.setObjectName("customerDetailCard")
        card.setMinimumWidth(320)

        card_layout = QtWidgets.QVBoxLayout(card)
        card_layout.setContentsMargins(14, 14, 14, 14)
        card_layout.setSpacing(10)

        self.customer_detail_stack = QtWidgets.QStackedWidget()
        card_layout.addWidget(self.customer_detail_stack)

        # Sayfa 0: Boş Durum (Placeholder)
        empty_page = QtWidgets.QWidget()
        empty_lay = QtWidgets.QVBoxLayout(empty_page)
        empty_lay.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        empty_lay.setSpacing(12)

        icon_lbl = QtWidgets.QLabel("👤")
        icon_lbl.setStyleSheet("font-size: 38pt;")
        icon_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        empty_lay.addWidget(icon_lbl)

        empty_title = QtWidgets.QLabel("Müşteri Seçilmedi")
        empty_title.setStyleSheet("font-size: 11pt; font-weight: bold; color: #8b949e;")
        empty_title.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        empty_lay.addWidget(empty_title)

        empty_sub = QtWidgets.QLabel("Poliçe geçmişi, iletişim ve hızlı işlem araçlarını görüntülemek için tablodan bir müşteri seçin.")
        empty_sub.setWordWrap(True)
        empty_sub.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        empty_sub.setStyleSheet("font-size: 8.5pt; color: #6e7681; line-height: 1.4;")
        empty_lay.addWidget(empty_sub)

        self.customer_detail_stack.addWidget(empty_page)

        # Sayfa 1: Detay Paneli
        detail_page = QtWidgets.QWidget()
        detail_lay = QtWidgets.QVBoxLayout(detail_page)
        detail_lay.setContentsMargins(0, 0, 0, 0)
        detail_lay.setSpacing(8)

        # Başlık ve Bakiye Rozeti
        self.cd_name_lbl = QtWidgets.QLabel("—")
        self.cd_name_lbl.setStyleSheet("font-size: 12.5pt; font-weight: 800;")
        self.cd_name_lbl.setWordWrap(True)
        detail_lay.addWidget(self.cd_name_lbl)

        badge_row = QtWidgets.QHBoxLayout()
        badge_row.setSpacing(6)

        self.cd_debt_badge = QtWidgets.QLabel("₺ 0,00")
        self.cd_debt_badge.setStyleSheet("""
            padding: 4px 8px;
            border-radius: 6px;
            font-weight: 700;
            font-size: 9.5pt;
        """)
        badge_row.addWidget(self.cd_debt_badge)
        badge_row.addStretch()
        detail_lay.addLayout(badge_row)

        # Detay Formu
        info_form = QtWidgets.QFormLayout()
        info_form.setSpacing(6)
        info_form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)

        lbl_style = "color: #8b949e; font-size: 8.5pt; font-weight: 600;"
        val_style = "font-size: 8.5pt; font-weight: 500;"

        self.cd_tc_lbl = QtWidgets.QLabel("—")
        self.cd_tc_lbl.setStyleSheet(val_style)
        self.cd_tc_lbl.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        l_tc = QtWidgets.QLabel("TC / Vergi:")
        l_tc.setStyleSheet(lbl_style)
        info_form.addRow(l_tc, self.cd_tc_lbl)

        phone_row = QtWidgets.QHBoxLayout()
        phone_row.setSpacing(6)
        self.cd_phone_lbl = QtWidgets.QLabel("—")
        self.cd_phone_lbl.setStyleSheet(val_style)
        self.cd_phone_lbl.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        phone_row.addWidget(self.cd_phone_lbl)

        self.cd_copy_phone_btn = QtWidgets.QToolButton()
        self.cd_copy_phone_btn.setIcon(get_icon("phone", color="#58a6ff" if self.is_dark_mode else "#0969da", size=14))
        self.cd_copy_phone_btn.setToolTip("Telefonu Kopyala")
        self.cd_copy_phone_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.cd_copy_phone_btn.setStyleSheet("border: none; padding: 2px;")
        self.cd_copy_phone_btn.clicked.connect(self._copy_customer_phone)
        phone_row.addWidget(self.cd_copy_phone_btn)

        self.cd_wa_quick_btn = QtWidgets.QToolButton()
        self.cd_wa_quick_btn.setIcon(get_icon("whatsapp", color="#238636" if self.is_dark_mode else "#1a7f37", size=14))
        self.cd_wa_quick_btn.setToolTip("WhatsApp Web'de Aç")
        self.cd_wa_quick_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.cd_wa_quick_btn.setStyleSheet("border: none; padding: 2px;")
        self.cd_wa_quick_btn.clicked.connect(self._open_customer_wa_quick)
        phone_row.addWidget(self.cd_wa_quick_btn)
        phone_row.addStretch()

        l_ph = QtWidgets.QLabel("Telefon:")
        l_ph.setStyleSheet(lbl_style)
        info_form.addRow(l_ph, phone_row)

        self.cd_plate_lbl = QtWidgets.QLabel("—")
        self.cd_plate_lbl.setStyleSheet("font-size: 9pt; font-weight: 700; color: #58a6ff;")
        self.cd_plate_lbl.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        l_pl = QtWidgets.QLabel("Plaka:")
        l_pl.setStyleSheet(lbl_style)
        info_form.addRow(l_pl, self.cd_plate_lbl)

        self.cd_ruhsat_lbl = QtWidgets.QLabel("—")
        self.cd_ruhsat_lbl.setStyleSheet(val_style)
        self.cd_ruhsat_lbl.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        l_rh = QtWidgets.QLabel("Ruhsat Seri:")
        l_rh.setStyleSheet(lbl_style)
        info_form.addRow(l_rh, self.cd_ruhsat_lbl)

        self.cd_address_lbl = QtWidgets.QLabel("—")
        self.cd_address_lbl.setStyleSheet(val_style)
        self.cd_address_lbl.setWordWrap(True)
        l_ad = QtWidgets.QLabel("Adres:")
        l_ad.setStyleSheet(lbl_style)
        info_form.addRow(l_ad, self.cd_address_lbl)

        detail_lay.addLayout(info_form)

        # Hızlı Aksiyonlar
        btn_grid = QtWidgets.QGridLayout()
        btn_grid.setSpacing(6)

        btn_pol = QtWidgets.QPushButton(" Poliçe Ekle")
        btn_pol.setIcon(get_icon("plus", color="#ffffff"))
        btn_pol.setObjectName("successBtn")
        btn_pol.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        btn_pol.clicked.connect(self.add_transaction)
        btn_grid.addWidget(btn_pol, 0, 0)

        btn_wa = QtWidgets.QPushButton(" WhatsApp")
        btn_wa.setIcon(get_icon("message_circle", color="#ffffff"))
        btn_wa.setObjectName("whatsappBtn")
        btn_wa.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        btn_wa.clicked.connect(self.open_whatsapp_dialog)
        btn_grid.addWidget(btn_wa, 0, 1)

        btn_pdf = QtWidgets.QPushButton(" PDF Ekstre")
        btn_pdf.setIcon(get_icon("file_text", color="#ffffff"))
        btn_pdf.setObjectName("primaryBtn")
        btn_pdf.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        btn_pdf.clicked.connect(self.export_to_pdf)
        btn_grid.addWidget(btn_pdf, 1, 0, 1, 2)

        detail_lay.addLayout(btn_grid)

        # Son İşlemler Tablosu
        hist_title = QtWidgets.QLabel("🕒 Son İşlemler & Poliçeler")
        hist_title.setStyleSheet("font-size: 9pt; font-weight: 700; margin-top: 6px; color: #8b949e;")
        detail_lay.addWidget(hist_title)

        self.cd_recent_table = QtWidgets.QTableWidget(0, 3)
        self.cd_recent_table.setHorizontalHeaderLabels(["Tarih", "Tür", "Tutar"])
        self.cd_recent_table.verticalHeader().setVisible(False)
        self.cd_recent_table.verticalHeader().setDefaultSectionSize(26)
        self.cd_recent_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.cd_recent_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.cd_recent_table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.cd_recent_table.setColumnWidth(0, 75)
        self.cd_recent_table.setColumnWidth(2, 80)
        self.cd_recent_table.setMaximumHeight(150)
        detail_lay.addWidget(self.cd_recent_table)

        self.customer_detail_stack.addWidget(detail_page)
        self.customer_detail_stack.setCurrentIndex(0)
        return card

    def _update_customer_detail_card(self, cust_id):
        if not hasattr(self, 'customer_detail_stack'):
            return
        if not cust_id:
            self.customer_detail_stack.setCurrentIndex(0)
            return
        cust = self.db.get_customer(cust_id)
        if not cust:
            self.customer_detail_stack.setCurrentIndex(0)
            return

        name = f"{cust[1]} {cust[2]}".strip()
        tc = cust[3] or "—"
        phone = cust[4] or "—"
        address = cust[5] or "—"
        debt = float(cust[7] or 0)
        plate = cust[8] or "—"
        ruhsat = cust[9] or "—" if len(cust) > 9 else "—"

        self.cd_name_lbl.setText(name)
        self.cd_tc_lbl.setText(tc)
        self.cd_phone_lbl.setText(phone)
        self.cd_plate_lbl.setText(plate)
        self.cd_ruhsat_lbl.setText(ruhsat)
        self.cd_address_lbl.setText(address)

        if debt > 0:
            self.cd_debt_badge.setText(f"Borç: {format_currency(debt)}")
            self.cd_debt_badge.setStyleSheet("""
                background-color: rgba(248, 81, 73, 0.15);
                color: #ff7b72;
                border: 1px solid rgba(248, 81, 73, 0.35);
                padding: 4px 8px;
                border-radius: 6px;
                font-weight: 700;
                font-size: 9.5pt;
            """ if self.is_dark_mode else """
                background-color: #ffebe9;
                color: #cf222e;
                border: 1px solid #ff8182;
                padding: 4px 8px;
                border-radius: 6px;
                font-weight: 700;
                font-size: 9.5pt;
            """)
        elif debt < 0:
            self.cd_debt_badge.setText(f"Alacak: {format_currency(abs(debt))}")
            self.cd_debt_badge.setStyleSheet("""
                background-color: rgba(46, 160, 67, 0.15);
                color: #3fb950;
                border: 1px solid rgba(46, 160, 67, 0.35);
                padding: 4px 8px;
                border-radius: 6px;
                font-weight: 700;
                font-size: 9.5pt;
            """ if self.is_dark_mode else """
                background-color: #dafbe1;
                color: #1a7f37;
                border: 1px solid #4ac26b;
                padding: 4px 8px;
                border-radius: 6px;
                font-weight: 700;
                font-size: 9.5pt;
            """)
        else:
            self.cd_debt_badge.setText("Bakiye: ₺ 0,00 (Kapalı)")
            self.cd_debt_badge.setStyleSheet("""
                background-color: rgba(56, 139, 253, 0.15);
                color: #58a6ff;
                border: 1px solid rgba(56, 139, 253, 0.35);
                padding: 4px 8px;
                border-radius: 6px;
                font-weight: 700;
                font-size: 9.5pt;
            """ if self.is_dark_mode else """
                background-color: #ddf4ff;
                color: #0969da;
                border: 1px solid #54aeff;
                padding: 4px 8px;
                border-radius: 6px;
                font-weight: 700;
                font-size: 9.5pt;
            """)

        # Müşterinin son işlemlerini al
        txs = self.db.get_transactions(cust_id)

        # Son 5 işlemi doldur
        self.cd_recent_table.setRowCount(0)
        for t in txs[:5]:
            row = self.cd_recent_table.rowCount()
            self.cd_recent_table.insertRow(row)
            d_str = t[5][:10] if t[5] else ""
            t_type = t[3]
            is_inc = t_type == 'income'
            desc = t[6] or ("Tahsilat" if is_inc else "Poliçe")
            amt = float(t[1])

            self.cd_recent_table.setItem(row, 0, QtWidgets.QTableWidgetItem(d_str))
            self.cd_recent_table.setItem(row, 1, QtWidgets.QTableWidgetItem(desc))

            amt_item = QtWidgets.QTableWidgetItem(f"{'+ ' if is_inc else '- '}{format_currency(amt)}")
            amt_item.setForeground(QtGui.QColor("#3fb950" if self.is_dark_mode else "#1a7f37") if is_inc else QtGui.QColor("#f85149" if self.is_dark_mode else "#cf222e"))
            amt_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
            amt_item.setFont(QtGui.QFont("Segoe UI", 8, QtGui.QFont.Weight.Bold))
            self.cd_recent_table.setItem(row, 2, amt_item)

        self.customer_detail_stack.setCurrentIndex(1)

    def _copy_customer_phone(self):
        phone = self.cd_phone_lbl.text().strip()
        if phone and phone != "—":
            clipboard = QtWidgets.QApplication.clipboard()
            clipboard.setText(phone)
            if hasattr(self, 'statusbar'):
                self.statusbar.showMessage(f"📋 Telefon kopyalandı: {phone}", 4000)
            if hasattr(self, 'toast'):
                self.toast.show(f"Telefon kopyalandı: {phone}", toast_type="success", duration_ms=4500)
        else:
            if hasattr(self, 'statusbar'):
                self.statusbar.showMessage("⚠️ Kopyalanacak geçerli bir telefon numarası bulunamadı.", 3000)
            if hasattr(self, 'toast'):
                self.toast.show("Kopyalanacak geçerli bir telefon bulunamadı.", toast_type="warning", duration_ms=4000)

    def _open_customer_wa_quick(self):
        phone = self.cd_phone_lbl.text().strip()
        cleaned = clean_phone_for_whatsapp(phone)
        if cleaned:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(f"https://web.whatsapp.com/send?phone={cleaned}"))
            if hasattr(self, 'toast'):
                self.toast.show("WhatsApp Web açılıyor...", type_="info")
        else:
            if hasattr(self, 'toast'):
                self.toast.show("Geçerli bir telefon numarası bulunamadı.", type_="warning")

    # ── Tablo Sağ Tık (Context Menu) & Çift Tıklama Eylemleri ──

    def _show_customer_context_menu(self, pos):
        item = self.table.itemAt(pos)
        if not item:
            return
        row = item.row()
        self.table.selectRow(row)
        cust_id = self.get_selected_id()
        if not cust_id:
            return

        menu = QtWidgets.QMenu(self)
        a_edit = menu.addAction("✏️ Müşteri Bilgilerini Düzenle")
        a_edit.triggered.connect(self.edit_customer)
        a_tx = menu.addAction("📋 Poliçe / Tahsilat Ekle")
        a_tx.triggered.connect(self.add_transaction)
        a_wa = menu.addAction("💬 WhatsApp Mesajı Gönder")
        a_wa.triggered.connect(self.open_whatsapp_dialog)
        a_pdf = menu.addAction("📄 Müşteri Ekstresi (PDF)")
        a_pdf.triggered.connect(self.export_to_pdf)
        menu.addSeparator()
        a_del = menu.addAction("🗑️ Müşteriyi Sil")
        a_del.triggered.connect(self.delete_customer)
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _show_transaction_context_menu(self, pos):
        item = self.transaction_table.itemAt(pos)
        if not item:
            return
        row = item.row()
        self.transaction_table.selectRow(row)
        tx_id_item = self.transaction_table.item(row, 0)
        if not tx_id_item:
            return
        tx_id = int(tx_id_item.text())

        menu = QtWidgets.QMenu(self)
        a_edit = menu.addAction("✏️ Poliçeyi / İşlemi Düzenle")
        a_edit.triggered.connect(lambda: self._edit_transaction_by_id(tx_id))
        a_wa = menu.addAction("💬 WhatsApp Mesajı Gönder")
        a_wa.triggered.connect(lambda: self._send_whatsapp_for_tx(tx_id))
        a_pdf = menu.addAction("📄 PDF Döküm / Ekstre")
        a_pdf.triggered.connect(self.export_to_pdf)
        menu.addSeparator()
        a_del = menu.addAction("🗑️ İşlemi Sil")
        a_del.triggered.connect(lambda: self.delete_transaction_by_id(tx_id))
        menu.exec(self.transaction_table.viewport().mapToGlobal(pos))

    def _on_transaction_double_clicked(self, item):
        if not item or item.column() == 8:
            return
        row = item.row()
        tx_id_item = self.transaction_table.item(row, 0)
        if tx_id_item:
            self._edit_transaction_by_id(int(tx_id_item.text()))

    def _edit_transaction_by_id(self, tx_id):
        cur = self.db.conn.cursor()
        cur.execute(
            "SELECT id, customer_id, amount, description, transaction_type, payment_type, date, "
            "policy_type, insurance_company, policy_no, plate_no, end_date, ruhsat_no "
            "FROM transactions WHERE id = ?", (tx_id,)
        )
        row = cur.fetchone()
        if not row:
            return
        tx_data = {
            'id': row[0],
            'customer_id': row[1],
            'amount': float(row[2]),
            'description': row[3] or "",
            'transaction_type': row[4],
            'payment_type': row[5],
            'date': row[6],
            'policy_type': row[7] or "",
            'insurance_company': row[8] or "",
            'policy_no': row[9] or "",
            'plate_no': row[10] or "",
            'end_date': row[11] or "",
            'ruhsat_no': row[12] or ""
        }
        self.edit_transaction_dialog(tx_data)

    def _send_whatsapp_for_tx(self, tx_id):
        cur = self.db.conn.cursor()
        cur.execute(
            "SELECT t.customer_id, t.plate_no, t.policy_type, t.end_date, "
            "c.first_name, c.last_name, c.phone, c.debt "
            "FROM transactions t JOIN customers c ON t.customer_id = c.id WHERE t.id = ?", (tx_id,)
        )
        r = cur.fetchone()
        if not r:
            return
        c_name = f"{r[4]} {r[5]}"
        dlg = WhatsAppDialog(self, customer_name=c_name, phone=r[6] or "", debt_str=format_currency(r[7] or 0),
                             plate=r[1] or "", policy_type=r[2] or "", end_date=r[3] or "")
        dlg.exec()

    def _show_renewal_context_menu(self, pos):
        item = self.renewal_table.itemAt(pos)
        if not item:
            return
        row = item.row()
        self.renewal_table.selectRow(row)
        c_item = self.renewal_table.item(row, 0)
        if not c_item:
            return
        u_data = c_item.data(QtCore.Qt.ItemDataRole.UserRole)
        if not u_data:
            return

        menu = QtWidgets.QMenu(self)
        a_wa = menu.addAction("💬 WhatsApp Vade Hatırlatması")
        a_wa.triggered.connect(lambda: self._open_renewal_whatsapp(
            u_data.get('cust_name', ''), u_data.get('phone', ''), u_data.get('plate', ''),
            u_data.get('p_type', ''), u_data.get('end_date', '')
        ))
        a_renew = menu.addAction("🔄 Hızlı Yenile")
        a_renew.triggered.connect(lambda: self.quick_renew_policy(
            u_data.get('cust_id'), u_data.get('plate', ''), u_data.get('p_type', ''),
            u_data.get('company', ''), u_data.get('ruhsat_no', '')
        ))
        a_edit = menu.addAction("✏️ Bu Poliçeyi Düzenle")
        a_edit.triggered.connect(lambda: self._edit_transaction_by_id(u_data.get('tx_id')))
        menu.addSeparator()
        a_goto = menu.addAction("👤 Müşteriyi Gör (Müşteriler Sekmesi)")
        a_goto.triggered.connect(lambda: self.select_customer_in_table(u_data.get('cust_id')))
        menu.exec(self.renewal_table.viewport().mapToGlobal(pos))

    def _on_renewal_double_clicked(self, item):
        if not item or item.column() == 8:
            return
        row = item.row()
        c_item = self.renewal_table.item(row, 0)
        if c_item:
            u_data = c_item.data(QtCore.Qt.ItemDataRole.UserRole)
            if u_data and u_data.get('tx_id'):
                self._edit_transaction_by_id(u_data.get('tx_id'))

    def _show_external_context_menu(self, pos):
        item = self.ext_table.itemAt(pos)
        if not item:
            return
        row = item.row()
        self.ext_table.selectRow(row)
        ep_id_item = self.ext_table.item(row, 0)
        if not ep_id_item:
            return
        ep_id = int(ep_id_item.text())

        menu = QtWidgets.QMenu(self)
        a_edit = menu.addAction("✏️ Dış Poliçeyi Düzenle")
        a_edit.triggered.connect(lambda: self._edit_external_by_id(ep_id))
        a_wa = menu.addAction("💬 WhatsApp Teklif Mesajı")
        a_wa.triggered.connect(lambda: self._open_external_whatsapp_for_row(row))
        menu.addSeparator()
        a_del = menu.addAction("🗑️ Dış Poliçeyi Sil")
        a_del.triggered.connect(lambda: self.delete_external_policy_by_id(ep_id))
        menu.exec(self.ext_table.viewport().mapToGlobal(pos))

    def _on_ext_double_clicked(self, item):
        if not item or item.column() == 10:
            return
        row = item.row()
        ep_id_item = self.ext_table.item(row, 0)
        if ep_id_item:
            self._edit_external_by_id(int(ep_id_item.text()))

    def _edit_external_by_id(self, ep_id):
        r = self.db.get_external_policy(ep_id)
        if not r:
            return
        p_data = {
            'id': r[0], 'customer_name': r[1], 'tc_no': r[2], 'phone': r[3],
            'plate_no': r[4], 'ruhsat_no': r[5], 'chassis_no': r[6],
            'insurance_company': r[7], 'policy_type': r[8], 'policy_no': r[9],
            'issue_date': r[10], 'end_date': r[11], 'premium': r[12], 'notes': r[13]
        }
        self.edit_external_policy(p_data)

    def _open_external_whatsapp_for_row(self, row):
        ep_id_item = self.ext_table.item(row, 0)
        if not ep_id_item:
            return
        ep_id = int(ep_id_item.text())
        r = self.db.get_external_policy(ep_id)
        if r:
            self._open_external_whatsapp(r[1], r[3] or "", r[4] or "—", r[8] or "—", r[11][:10] if r[11] else "—")

    # ── 2. İşlemler & Poliçeler Sekmesi ──

    def setup_transactions_tab(self):
        tab = QtWidgets.QWidget()
        self.tabs.addTab(tab, "📊  Poliçeler & İşlemler")
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setContentsMargins(8, 12, 8, 8)
        layout.setSpacing(10)

        # Üst Seçim & Filtre Çubuğu
        top_row = QtWidgets.QHBoxLayout()
        top_row.setSpacing(8)

        top_row.addWidget(QtWidgets.QLabel("Müşteri Seç:"))
        self.customer_combo = QtWidgets.QComboBox()
        self.customer_combo.setMinimumWidth(210)
        self.customer_combo.currentIndexChanged.connect(self._on_customer_combo_changed)
        top_row.addWidget(self.customer_combo)

        self.customer_search = QtWidgets.QLineEdit()
        self.customer_search.setPlaceholderText("Hızlı Müşteri/Plaka Ara...")
        self.customer_search.setFixedWidth(160)
        self.customer_search.textChanged.connect(self.search_customers_live)
        top_row.addWidget(self.customer_search)

        self.filter_wizard_btn = QtWidgets.QPushButton("⚙ Filtrele")
        self.filter_wizard_btn.clicked.connect(self.open_filter_wizard)
        top_row.addWidget(self.filter_wizard_btn)

        self.filter_active_label = QtWidgets.QLabel("")
        self.filter_active_label.setStyleSheet("color: #58a6ff; font-weight: bold; font-size: 9pt;")
        self.filter_active_label.setVisible(False)
        top_row.addWidget(self.filter_active_label)

        self.filter_clear_btn = QtWidgets.QPushButton("✕")
        self.filter_clear_btn.setFixedWidth(26)
        self.filter_clear_btn.setToolTip("Filtreyi Temizle")
        self.filter_clear_btn.setVisible(False)
        self.filter_clear_btn.clicked.connect(self.clear_filters)
        top_row.addWidget(self.filter_clear_btn)

        top_row.addStretch()

        pdf_btn = QtWidgets.QPushButton("📄 PDF Döküm")
        pdf_btn.setObjectName("primaryBtn")
        pdf_btn.clicked.connect(self.export_to_pdf)
        top_row.addWidget(pdf_btn)

        add_tx_btn = QtWidgets.QPushButton("＋ Yeni Poliçe / Tahsilat")
        add_tx_btn.setObjectName("successBtn")
        add_tx_btn.clicked.connect(self.add_transaction)
        top_row.addWidget(add_tx_btn)

        layout.addLayout(top_row)

        self.search_results = QtWidgets.QListWidget()
        self.search_results.setMaximumHeight(90)
        self.search_results.setVisible(False)
        self.search_results.itemClicked.connect(self.select_customer_from_list)
        layout.addWidget(self.search_results)

        # İstatistik Kartları
        stats_layout = QtWidgets.QHBoxLayout()
        stats_layout.setSpacing(10)

        paid_color = "#3fb950" if self.is_dark_mode else "#1a7f37"
        debt_color = "#f85149" if self.is_dark_mode else "#cf222e"
        net_color = "#58a6ff" if self.is_dark_mode else "#0969da"

        self.card_total_paid = self._create_stat_card("Toplam Tahsilat", "₺ 0,00", paid_color)
        self.card_total_debt = self._create_stat_card("Toplam Poliçe Tutarı", "₺ 0,00", debt_color)
        self.card_net_balance = self._create_stat_card("Kalan Bakiye", "₺ 0,00", net_color)

        stats_layout.addWidget(self.card_total_paid)
        stats_layout.addWidget(self.card_total_debt)
        stats_layout.addWidget(self.card_net_balance)
        layout.addLayout(stats_layout)

        # Poliçe Tablosu (Genişletilmiş Kolonlar)
        self.transaction_table = QtWidgets.QTableWidget(0, 9)
        self.transaction_table.setHorizontalHeaderLabels([
            "ID", "Tarih", "Müşteri / İşlem Türü", "Sigorta Şirketi",
            "Plaka", "Poliçe No", "Tutar", "Vade Bitiş", "İşlemler"
        ])
        self.transaction_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.transaction_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.transaction_table.verticalHeader().setVisible(False)
        self.transaction_table.verticalHeader().setDefaultSectionSize(44)
        self.transaction_table.setAlternatingRowColors(True)
        self.transaction_table.setColumnHidden(0, True)

        self.transaction_table.setColumnWidth(1, 90)
        self.transaction_table.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.transaction_table.setColumnWidth(3, 120)
        self.transaction_table.setColumnWidth(4, 95)
        self.transaction_table.setColumnWidth(5, 110)
        self.transaction_table.setColumnWidth(6, 110)
        self.transaction_table.setColumnWidth(7, 120)
        self.transaction_table.setColumnWidth(8, 185)
        self.transaction_table.horizontalHeader().setStretchLastSection(False)
        self.transaction_table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.transaction_table.customContextMenuRequested.connect(self._show_transaction_context_menu)
        self.transaction_table.itemDoubleClicked.connect(self._on_transaction_double_clicked)
        self.transaction_table.itemSelectionChanged.connect(self._check_batch_selection)
        tx_t_state = self.settings.value("transaction_table_state")
        if tx_t_state:
            try: self.transaction_table.horizontalHeader().restoreState(tx_t_state)
            except Exception: pass
        layout.addWidget(self.transaction_table)

    def _create_stat_card(self, title, default_val, color):
        card = QtWidgets.QFrame()
        card.setObjectName("statCard")
        card_lay = QtWidgets.QVBoxLayout(card)
        card_lay.setContentsMargins(12, 8, 12, 8)
        card_lay.setSpacing(2)
        t_lbl = QtWidgets.QLabel(title)
        t_lbl.setObjectName("statTitle")
        t_color = "#8b949e" if self.is_dark_mode else "#57606a"
        t_lbl.setStyleSheet(f"color: {t_color}; font-size: 8.5pt; font-weight: 600;")
        v_lbl = QtWidgets.QLabel(default_val)
        v_lbl.setObjectName("statValue")
        v_lbl.setStyleSheet(f"font-size: 13pt; font-weight: 800; color: {color};")
        card_lay.addWidget(t_lbl)
        card_lay.addWidget(v_lbl)
        card.value_label = v_lbl
        card.title_label = t_lbl
        return card

    # ── 3. Vadesi Yaklaşanlar (Yenileme Takibi) ──

    def setup_renewals_tab(self):
        tab = QtWidgets.QWidget()
        self.tabs.addTab(tab, "⏰  Vadesi Yaklaşanlar")
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setContentsMargins(8, 12, 8, 8)
        layout.setSpacing(10)

        # Filtre Çubuğu
        top_bar = QtWidgets.QHBoxLayout()
        top_bar.setSpacing(8)
        top_bar.addWidget(QtWidgets.QLabel("Vade Aralığı:"))

        self.renewal_days_combo = QtWidgets.QComboBox()
        self.renewal_days_combo.addItem("Önümüzdeki 15 Gün", 15)
        self.renewal_days_combo.addItem("Önümüzdeki 30 Gün (Bu Ay)", 30)
        self.renewal_days_combo.addItem("Önümüzdeki 60 Gün (2 Ay)", 60)
        self.renewal_days_combo.addItem("Vadesi Geçmiş Poliçeler (Günü Dolmuş)", -1)
        self.renewal_days_combo.setCurrentIndex(1)
        self.renewal_days_combo.currentIndexChanged.connect(self.load_renewals)
        top_bar.addWidget(self.renewal_days_combo)

        top_bar.addWidget(QtWidgets.QLabel("Şirket:"))
        self.renewal_comp_combo = QtWidgets.QComboBox()
        self.renewal_comp_combo.addItem("Tümü", "")
        for comp in INSURANCE_COMPANIES:
            self.renewal_comp_combo.addItem(comp, comp)
        self.renewal_comp_combo.currentIndexChanged.connect(self.load_renewals)
        top_bar.addWidget(self.renewal_comp_combo)

        top_bar.addWidget(QtWidgets.QLabel("Tür:"))
        self.renewal_type_combo = QtWidgets.QComboBox()
        self.renewal_type_combo.addItem("Tümü", "")
        for pt in POLICY_TYPES:
            self.renewal_type_combo.addItem(pt, pt)
        self.renewal_type_combo.currentIndexChanged.connect(self.load_renewals)
        top_bar.addWidget(self.renewal_type_combo)

        top_bar.addStretch()

        pdf_renew_btn = QtWidgets.QPushButton("📄 PDF Listesi Al")
        pdf_renew_btn.setObjectName("primaryBtn")
        pdf_renew_btn.clicked.connect(self.export_renewals_pdf)
        top_bar.addWidget(pdf_renew_btn)

        refresh_renew_btn = QtWidgets.QPushButton("⟳ Yenile")
        refresh_renew_btn.clicked.connect(self.load_renewals)
        top_bar.addWidget(refresh_renew_btn)

        layout.addLayout(top_bar)

        self.renewal_info_label = QtWidgets.QLabel("Yükleniyor...")
        self.renewal_info_label.setStyleSheet(f"font-weight: 600; color: {'#58a6ff' if self.is_dark_mode else '#0969da'}; font-size: 9.5pt;")
        layout.addWidget(self.renewal_info_label)

        self.renewal_table = QtWidgets.QTableWidget(0, 9)
        self.renewal_table.setHorizontalHeaderLabels([
            "Müşteri", "Telefon", "Plaka", "Poliçe Türü", "Şirket",
            "Poliçe No", "Tutar", "Vade Bitiş", "Aksiyonlar"
        ])
        self.renewal_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.renewal_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.renewal_table.verticalHeader().setVisible(False)
        self.renewal_table.verticalHeader().setDefaultSectionSize(44)
        self.renewal_table.setAlternatingRowColors(True)

        self.renewal_table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.renewal_table.setColumnWidth(1, 105)
        self.renewal_table.setColumnWidth(2, 90)
        self.renewal_table.setColumnWidth(3, 110)
        self.renewal_table.setColumnWidth(4, 110)
        self.renewal_table.setColumnWidth(5, 100)
        self.renewal_table.setColumnWidth(6, 100)
        self.renewal_table.setColumnWidth(7, 120)
        self.renewal_table.setColumnWidth(8, 215)
        self.renewal_table.horizontalHeader().setStretchLastSection(False)
        self.renewal_table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.renewal_table.customContextMenuRequested.connect(self._show_renewal_context_menu)
        self.renewal_table.itemDoubleClicked.connect(self._on_renewal_double_clicked)
        self.renewal_table.itemSelectionChanged.connect(self._check_batch_selection)
        rn_t_state = self.settings.value("renewal_table_state")
        if rn_t_state:
            try: self.renewal_table.horizontalHeader().restoreState(rn_t_state)
            except Exception: pass
        layout.addWidget(self.renewal_table)

    # ── 4. Dış Poliçeler Sekmesi (PDF & Takip) ──

    def setup_external_policies_tab(self):
        tab = QtWidgets.QWidget()
        self.tabs.addTab(tab, "📂  Dış Poliçeler")
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setContentsMargins(8, 12, 8, 8)
        layout.setSpacing(10)

        # Üst Araç & Filtre Çubuğu
        top_row = QtWidgets.QHBoxLayout()
        top_row.setSpacing(8)

        upload_pdf_btn = QtWidgets.QPushButton("📄 PDF Yükle")
        upload_pdf_btn.setObjectName("primaryBtn")
        upload_pdf_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        upload_pdf_btn.clicked.connect(self.upload_external_policy_pdf)
        top_row.addWidget(upload_pdf_btn)

        manual_add_btn = QtWidgets.QPushButton("＋ Manuel Ekle")
        manual_add_btn.setObjectName("successBtn")
        manual_add_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        manual_add_btn.clicked.connect(self.add_external_policy_manual)
        top_row.addWidget(manual_add_btn)

        top_row.addSpacing(6)
        top_row.addWidget(QtWidgets.QLabel("Vade:"))

        self.ext_days_combo = QtWidgets.QComboBox()
        self.ext_days_combo.addItem("Tümü", None)
        self.ext_days_combo.addItem("15 Gün", 15)
        self.ext_days_combo.addItem("30 Gün", 30)
        self.ext_days_combo.addItem("60 Gün", 60)
        self.ext_days_combo.addItem("Günü Geçmiş", -1)
        self.ext_days_combo.currentIndexChanged.connect(self.load_external_policies)
        top_row.addWidget(self.ext_days_combo)

        top_row.addWidget(QtWidgets.QLabel("Şirket:"))
        self.ext_comp_combo = QtWidgets.QComboBox()
        self.ext_comp_combo.addItem("Tümü", "")
        for comp in INSURANCE_COMPANIES:
            self.ext_comp_combo.addItem(comp, comp)
        self.ext_comp_combo.currentIndexChanged.connect(self.load_external_policies)
        top_row.addWidget(self.ext_comp_combo)

        top_row.addWidget(QtWidgets.QLabel("Tür:"))
        self.ext_type_combo = QtWidgets.QComboBox()
        self.ext_type_combo.addItem("Tümü", "")
        for pt in POLICY_TYPES:
            self.ext_type_combo.addItem(pt, pt)
        self.ext_type_combo.currentIndexChanged.connect(self.load_external_policies)
        top_row.addWidget(self.ext_type_combo)

        top_row.addStretch()

        self.ext_search = QtWidgets.QLineEdit()
        self.ext_search.setPlaceholderText("🔍 Ara...")
        self.ext_search.setClearButtonEnabled(True)
        self.ext_search.setFixedWidth(160)
        self.ext_search.textChanged.connect(self.load_external_policies)
        top_row.addWidget(self.ext_search)

        ext_refresh_btn = QtWidgets.QPushButton("⟳")
        ext_refresh_btn.setFixedWidth(32)
        ext_refresh_btn.setToolTip("Yenile")
        ext_refresh_btn.clicked.connect(self.load_external_policies)
        top_row.addWidget(ext_refresh_btn)

        layout.addLayout(top_row)

        self.ext_info_label = QtWidgets.QLabel("Dış poliçeler yükleniyor...")
        self.ext_info_label.setStyleSheet(f"font-weight: 600; color: {'#58a6ff' if self.is_dark_mode else '#0969da'}; font-size: 9.5pt;")
        layout.addWidget(self.ext_info_label)

        # Dış Poliçeler Tablosu
        self.ext_table = QtWidgets.QTableWidget(0, 11)
        self.ext_table.setHorizontalHeaderLabels([
            "ID", "Müşteri", "Telefon", "Plaka", "Poliçe Türü", "Şirket",
            "Poliçe No", "Prim Tutarı", "Vade Bitiş", "Kalan Süre", "Aksiyonlar"
        ])
        self.ext_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.ext_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.ext_table.verticalHeader().setVisible(False)
        self.ext_table.verticalHeader().setDefaultSectionSize(44)
        self.ext_table.setAlternatingRowColors(True)
        self.ext_table.setColumnHidden(0, True)

        self.ext_table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.ext_table.setColumnWidth(2, 95)
        self.ext_table.setColumnWidth(3, 85)
        self.ext_table.setColumnWidth(4, 115)
        self.ext_table.setColumnWidth(5, 105)
        self.ext_table.setColumnWidth(6, 120)
        self.ext_table.setColumnWidth(7, 95)
        self.ext_table.setColumnWidth(8, 95)
        self.ext_table.setColumnWidth(9, 125)
        self.ext_table.setColumnWidth(10, 230)
        self.ext_table.horizontalHeader().setStretchLastSection(False)
        self.ext_table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.ext_table.customContextMenuRequested.connect(self._show_external_context_menu)
        self.ext_table.itemDoubleClicked.connect(self._on_ext_double_clicked)
        self.ext_table.itemSelectionChanged.connect(self._check_batch_selection)
        ext_t_state = self.settings.value("ext_table_state")
        if ext_t_state:
            try: self.ext_table.horizontalHeader().restoreState(ext_t_state)
            except Exception: pass
        layout.addWidget(self.ext_table)

    # ── 5. Şirket & Üretim Raporu ──

    def setup_report_tab(self):
        tab = QtWidgets.QWidget()
        self.tabs.addTab(tab, "📈  Şirket & Üretim Raporu")
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setContentsMargins(8, 12, 8, 8)
        layout.setSpacing(12)

        # Filtre Başlığı
        top_bar = QtWidgets.QHBoxLayout()
        top_bar.addWidget(QtWidgets.QLabel("Rapor Dönemi:"))

        self.report_year_combo = QtWidgets.QComboBox()
        cur_year = datetime.now().year
        for y in range(cur_year, cur_year - 5, -1):
            self.report_year_combo.addItem(str(y), y)
        self.report_year_combo.currentIndexChanged.connect(self.load_report_data)
        top_bar.addWidget(self.report_year_combo)

        self.report_month_combo = QtWidgets.QComboBox()
        self.report_month_combo.addItem("Tüm Yıl (Toplam)", 0)
        months = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
        for i, m in enumerate(months, 1):
            self.report_month_combo.addItem(m, i)
        self.report_month_combo.setCurrentIndex(datetime.now().month)
        self.report_month_combo.currentIndexChanged.connect(self.load_report_data)
        top_bar.addWidget(self.report_month_combo)

        top_bar.addStretch()

        pdf_report_btn = QtWidgets.QPushButton("📄 Raporu PDF Olarak Al")
        pdf_report_btn.setObjectName("primaryBtn")
        pdf_report_btn.clicked.connect(self.export_report_pdf)
        top_bar.addWidget(pdf_report_btn)

        layout.addLayout(top_bar)

        # Rapor Özet Kartları
        sum_layout = QtWidgets.QHBoxLayout()
        cnt_color = "#58a6ff" if self.is_dark_mode else "#0969da"
        prem_color = "#3fb950" if self.is_dark_mode else "#1a7f37"
        self.card_report_count = self._create_stat_card("Toplam Kesilen Poliçe", "0 Adet", cnt_color)
        self.card_report_premium = self._create_stat_card("Toplam Prim Üretimi (Ciro)", "₺ 0,00", prem_color)
        sum_layout.addWidget(self.card_report_count)
        sum_layout.addWidget(self.card_report_premium)
        layout.addLayout(sum_layout)

        # Tablolar
        tables_layout = QtWidgets.QHBoxLayout()
        tables_layout.setSpacing(12)

        # Sol: Şirket Bazlı Dağılım
        comp_box = QtWidgets.QGroupBox("🏢 Şirket Bazında Poliçe Dağılımı")
        comp_vbox = QtWidgets.QVBoxLayout(comp_box)
        self.comp_report_table = QtWidgets.QTableWidget(0, 3)
        self.comp_report_table.setHorizontalHeaderLabels(["Sigorta Şirketi", "Poliçe Adedi", "Toplam Prim (₺)"])
        self.comp_report_table.verticalHeader().setVisible(False)
        self.comp_report_table.setAlternatingRowColors(True)
        self.comp_report_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.comp_report_table.setColumnWidth(1, 100)
        self.comp_report_table.setColumnWidth(2, 130)
        comp_vbox.addWidget(self.comp_report_table)
        tables_layout.addWidget(comp_box, 1)

        # Sağ: Poliçe Türü Dağılımı
        type_box = QtWidgets.QGroupBox("📋 Branş / Ürün Bazında Dağılım")
        type_vbox = QtWidgets.QVBoxLayout(type_box)
        self.type_report_table = QtWidgets.QTableWidget(0, 3)
        self.type_report_table.setHorizontalHeaderLabels(["Poliçe Türü", "Poliçe Adedi", "Toplam Prim (₺)"])
        self.type_report_table.verticalHeader().setVisible(False)
        self.type_report_table.setAlternatingRowColors(True)
        self.type_report_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.type_report_table.setColumnWidth(1, 100)
        self.type_report_table.setColumnWidth(2, 130)
        type_vbox.addWidget(self.type_report_table)
        tables_layout.addWidget(type_box, 1)

        layout.addLayout(tables_layout)

    # ── Müşteri Tablosu & Seçim Eylemleri ──

    def on_customer_table_selection(self):
        selected_id = self.get_selected_id()
        if selected_id:
            self.current_customer_id = selected_id
            self.transaction_btn.setEnabled(True)
            self.wa_customer_btn.setEnabled(True)
            self.load_transactions_data(selected_id, self.current_filters)
            self.customer_combo.blockSignals(True)
            self.select_customer_in_combo(selected_id)
            self.customer_combo.blockSignals(False)
            self._update_customer_detail_card(selected_id)
        else:
            self.current_customer_id = None
            self.transaction_btn.setEnabled(False)
            self.wa_customer_btn.setEnabled(False)
            self._update_customer_detail_card(None)

    def reload_table(self):
        ft = self.search.text().strip()
        rows = self.db.list_customers(ft if ft else None)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        red_color = QtGui.QColor("#f85149" if self.is_dark_mode else "#cf222e")
        green_color = QtGui.QColor("#3fb950" if self.is_dark_mode else "#1a7f37")

        for r in rows:
            row = self.table.rowCount()
            self.table.insertRow(row)
            # r: (id, first_name, last_name, tc_no, phone, address, notes, debt, plate_no, ruhsat_no)
            mapping = [
                (0, str(r[0])),
                (1, r[1] or ""),
                (2, r[2] or ""),
                (3, r[8] or "—"),
                (4, (r[9] or "—") if len(r) > 9 else "—"),
                (5, r[4] or "—"),
                (6, r[3] or "—"),
                (7, r[5] or "—"),
                (8, r[6] or "—"),
            ]
            for col, val in mapping:
                if col == 0:
                    item = NumericTableWidgetItem(val, raw_value=r[0])
                else:
                    item = QtWidgets.QTableWidgetItem(val)
                if col in (3, 4):
                    item.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.Bold))
                    item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, col, item)

            debt_val = float(r[7]) if r[7] else 0
            if debt_val > 0:
                display_debt = f"{format_currency(debt_val)} (Borç)"
                color = red_color
            elif debt_val < 0:
                display_debt = f"{format_currency(abs(debt_val))} (Avans)"
                color = green_color
            else:
                display_debt = "₺ 0,00"
                color = QtGui.QColor("#8b949e")

            d_item = NumericTableWidgetItem(display_debt, raw_value=debt_val)
            d_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
            d_item.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.Bold))
            d_item.setForeground(color)
            self.table.setItem(row, 9, d_item)

        self.table.setSortingEnabled(True)
        summary = self.db.get_debt_summary()
        self.total_label.setText(
            f"Toplam Müşteri Borcu: {format_currency(summary['receivable'])}   |   "
            f"Toplam Müşteri Avansı: {format_currency(summary['prepaid'])}   |   "
            f"Net Kasa Alacağı: {format_currency(summary['net'])}"
        )
        self._update_customer_detail_card(self.get_selected_id())

    # ── Poliçe & İşlem Tablosu Doldurma ──

    def load_transactions_data(self, customer_id, filters=None):
        if not customer_id:
            self.transaction_table.setRowCount(0)
            return
        self.current_customer_id = customer_id
        customer = self.db.get_customer(customer_id)
        if not customer:
            return

        transactions = self.db.get_transactions(customer_id, filters)
        self.transaction_table.setSortingEnabled(False)
        self.transaction_table.setRowCount(0)

        for t in transactions:
            self._insert_transaction_row(t, is_global=False, customer_info=customer)
        self.transaction_table.setSortingEnabled(True)

        stats = self.db.get_transaction_stats(customer_id)
        paid = stats['total_paid']
        debt = stats['total_debt']
        net = debt - paid
        paid_color = "#3fb950" if self.is_dark_mode else "#1a7f37"
        debt_color = "#f85149" if self.is_dark_mode else "#cf222e"
        gray_color = "#8b949e" if self.is_dark_mode else "#57606a"

        self.card_total_paid.value_label.setText(format_currency(paid))
        self.card_total_paid.value_label.setStyleSheet(f"font-size: 13pt; font-weight: 800; color: {paid_color};")
        self.card_total_debt.value_label.setText(format_currency(debt))
        self.card_total_debt.value_label.setStyleSheet(f"font-size: 13pt; font-weight: 800; color: {debt_color};")
        self.card_net_balance.value_label.setText(format_currency(net))
        self.card_net_balance.value_label.setStyleSheet(
            f"font-size: 13pt; font-weight: 800; color: {debt_color if net > 0 else (paid_color if net < 0 else gray_color)};"
        )

    def load_all_transactions(self, filters=None):
        self.current_customer_id = None
        transactions = self.db.get_all_transactions(filters)
        self.transaction_table.setSortingEnabled(False)
        self.transaction_table.setRowCount(0)

        for t in transactions:
            self._insert_transaction_row(t, is_global=True)
        self.transaction_table.setSortingEnabled(True)

        stats = self.db.get_transaction_stats()
        paid = stats['total_paid']
        debt = stats['total_debt']
        net = debt - paid

        paid_color = "#3fb950" if self.is_dark_mode else "#1a7f37"
        debt_color = "#f85149" if self.is_dark_mode else "#cf222e"
        gray_color = "#8b949e" if self.is_dark_mode else "#57606a"

        self.card_total_paid.value_label.setText(format_currency(paid))
        self.card_total_paid.value_label.setStyleSheet(f"font-size: 13pt; font-weight: 800; color: {paid_color};")
        self.card_total_debt.value_label.setText(format_currency(debt))
        self.card_total_debt.value_label.setStyleSheet(f"font-size: 13pt; font-weight: 800; color: {debt_color};")
        self.card_net_balance.value_label.setText(format_currency(net))
        self.card_net_balance.value_label.setStyleSheet(
            f"font-size: 13pt; font-weight: 800; color: {debt_color if net > 0 else (paid_color if net < 0 else gray_color)};"
        )

    def _insert_transaction_row(self, t, is_global=False, customer_info=None):
        row = self.transaction_table.rowCount()
        self.transaction_table.insertRow(row)

        tx_id = t[0]
        amount = float(t[1])
        desc = t[2] or ""
        tx_type = t[3]
        payment_type = t[4]
        date_str = t[5][:10] if t[5] else ""

        if is_global:
            cust_name = t[6]
            policy_type = t[7] or ""
            company = t[8] or ""
            policy_no = t[9] or ""
            plate_no = t[10] or ""
            end_date = t[11] or ""
            phone = t[12] if len(t) > 12 else ""
            ruhsat_no = t[13] if len(t) > 13 else ""
        else:
            cust_name = f"{customer_info[1]} {customer_info[2]}" if customer_info else ""
            policy_type = t[6] or ""
            company = t[7] or ""
            policy_no = t[8] or ""
            plate_no = t[9] or ""
            end_date = t[10] or ""
            phone = customer_info[4] if customer_info else ""
            ruhsat_no = t[11] if len(t) > 11 else ""

        is_income = tx_type == 'income'

        # ID
        self.transaction_table.setItem(row, 0, NumericTableWidgetItem(str(tx_id), raw_value=tx_id))

        # Tarih
        d_item = DateTableWidgetItem(date_str, raw_date=date_str)
        d_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.transaction_table.setItem(row, 1, d_item)

        # Müşteri / İşlem Türü
        main_type_text = f"{cust_name} • {policy_type}" if (is_global and policy_type) else (cust_name if is_global else (policy_type or ("Tahsilat" if is_income else "Poliçe")))
        t_item = QtWidgets.QTableWidgetItem(main_type_text)
        t_item.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.Bold))
        self.transaction_table.setItem(row, 2, t_item)

        # Şirket
        self.transaction_table.setItem(row, 3, QtWidgets.QTableWidgetItem(company or "—"))

        # Plaka
        p_item = QtWidgets.QTableWidgetItem(plate_no or "—")
        p_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        p_item.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.Bold))
        self.transaction_table.setItem(row, 4, p_item)

        # Poliçe No
        self.transaction_table.setItem(row, 5, QtWidgets.QTableWidgetItem(policy_no or "—"))

        # Tutar (Renkli)
        color = QtGui.QColor("#3fb950" if self.is_dark_mode else "#1a7f37") if is_income else QtGui.QColor("#f85149" if self.is_dark_mode else "#cf222e")
        sign = "+ " if is_income else "- "
        amt_signed = amount if is_income else -amount
        amt_item = NumericTableWidgetItem(f"{sign}{format_currency(amount)}", raw_value=amt_signed)
        amt_item.setForeground(color)
        amt_item.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.Bold))
        amt_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
        self.transaction_table.setItem(row, 6, amt_item)

        # Vade Bitiş
        ed_item = DateTableWidgetItem(end_date or "—", raw_date=end_date or "")
        ed_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.transaction_table.setItem(row, 7, ed_item)
        if end_date and len(end_date.strip()) >= 8:
            badge = self._get_due_badge(end_date)
            if badge:
                self.transaction_table.setCellWidget(row, 7, badge)

        # Eylemler (Düzenle, Sil)
        action_widget = QtWidgets.QWidget()
        action_widget.setObjectName("actionCell")
        action_widget.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        a_lay = QtWidgets.QHBoxLayout(action_widget)
        a_lay.setContentsMargins(4, 2, 4, 2)
        a_lay.setSpacing(6)
        a_lay.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)

        edit_btn = QtWidgets.QPushButton(" Düzenle")
        edit_btn.setIcon(get_icon("edit", color="#ffffff", size=13))
        edit_btn.setObjectName("tableEditBtn")
        edit_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        tx_data = {
            'id': tx_id, 'amount': amount, 'description': desc,
            'transaction_type': tx_type, 'payment_type': payment_type,
            'date': t[5], 'policy_type': policy_type,
            'insurance_company': company, 'policy_no': policy_no,
            'plate_no': plate_no, 'end_date': end_date, 'ruhsat_no': ruhsat_no
        }
        edit_btn.clicked.connect(lambda _, d=tx_data: self.edit_transaction_dialog(d))

        del_btn = QtWidgets.QPushButton(" Sil")
        del_btn.setIcon(get_icon("trash", color="#ffffff", size=13))
        del_btn.setObjectName("tableDelBtn")
        del_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        del_btn.clicked.connect(lambda _, tid=tx_id: self.delete_transaction_by_id(tid))

        a_lay.addWidget(edit_btn)
        a_lay.addWidget(del_btn)
        self.transaction_table.setCellWidget(row, 8, action_widget)

    # ── 3. Vadesi Yaklaşanlar Yükleme ──

    def load_renewals(self):
        val = self.renewal_days_combo.currentData()
        company = self.renewal_comp_combo.currentData() or None
        p_type = self.renewal_type_combo.currentData() or None

        if val == -1:
            records = self.db.get_upcoming_renewals(expired_only=True, company=company, policy_type=p_type)
            self.renewal_info_label.setText(f"⚠️ Günü Dolmuş Poliçeler: {len(records)} adet")
            self.renewal_info_label.setStyleSheet(f"font-weight: bold; color: {'#f85149' if self.is_dark_mode else '#cf222e'}; font-size: 9.5pt;")
        else:
            records = self.db.get_upcoming_renewals(days=val, company=company, policy_type=p_type)
            self.renewal_info_label.setText(f"📅 Önümüzdeki {val} Gün İçinde Bitecek Poliçeler: {len(records)} adet")
            self.renewal_info_label.setStyleSheet(f"font-weight: bold; color: {'#58a6ff' if self.is_dark_mode else '#0969da'}; font-size: 9.5pt;")

        self.renewal_table.setSortingEnabled(False)
        self.renewal_table.setRowCount(0)
        for r in records:
            self._insert_renewal_row(r)
        self.renewal_table.setSortingEnabled(True)

    def _insert_renewal_row(self, r):
        row = self.renewal_table.rowCount()
        self.renewal_table.insertRow(row)

        tx_id = r[0]
        cust_id = r[1]
        cust_name = r[2]
        phone = r[3] or ""
        plate = r[4] or "—"
        p_type = r[5] or "—"
        company = r[6] or "—"
        p_no = r[7] or "—"
        amt = format_currency(r[8])
        end_date = r[9] or "—"
        ruhsat_no = r[11] if len(r) > 11 else ""

        c_item = QtWidgets.QTableWidgetItem(cust_name)
        c_item.setData(QtCore.Qt.ItemDataRole.UserRole, {
            'tx_id': tx_id, 'cust_id': cust_id, 'cust_name': cust_name,
            'phone': phone, 'plate': plate, 'p_type': p_type,
            'company': company, 'end_date': end_date, 'ruhsat_no': ruhsat_no
        })
        self.renewal_table.setItem(row, 0, c_item)
        self.renewal_table.setItem(row, 1, QtWidgets.QTableWidgetItem(phone or "—"))

        p_item = QtWidgets.QTableWidgetItem(plate)
        p_item.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.Bold))
        p_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.renewal_table.setItem(row, 2, p_item)

        self.renewal_table.setItem(row, 3, QtWidgets.QTableWidgetItem(p_type))
        self.renewal_table.setItem(row, 4, QtWidgets.QTableWidgetItem(company))
        self.renewal_table.setItem(row, 5, QtWidgets.QTableWidgetItem(p_no))

        amt_raw = float(r[8]) if r[8] else 0.0
        amt_item = NumericTableWidgetItem(amt, raw_value=amt_raw)
        amt_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
        self.renewal_table.setItem(row, 6, amt_item)

        ed_item = DateTableWidgetItem(end_date, raw_date=end_date if end_date != "—" else "")
        ed_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        ed_item.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.Bold))
        self.renewal_table.setItem(row, 7, ed_item)
        if end_date and end_date != "—":
            badge = self._get_due_badge(end_date)
            if badge:
                self.renewal_table.setCellWidget(row, 7, badge)

        # Aksiyonlar (WhatsApp & Hızlı Yenile)
        action_widget = QtWidgets.QWidget()
        action_widget.setObjectName("actionCell")
        action_widget.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        a_lay = QtWidgets.QHBoxLayout(action_widget)
        a_lay.setContentsMargins(4, 2, 4, 2)
        a_lay.setSpacing(6)
        a_lay.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)

        wa_btn = QtWidgets.QPushButton(" WhatsApp")
        wa_btn.setIcon(get_icon("whatsapp", color="#ffffff", size=14))
        wa_btn.setObjectName("tableWaBtn")
        wa_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        wa_btn.clicked.connect(lambda _, cn=cust_name, ph=phone, pl=plate, pt=p_type, ed=end_date:
                               self._open_renewal_whatsapp(cn, ph, pl, pt, ed))

        renew_btn = QtWidgets.QPushButton(" Yenile")
        renew_btn.setIcon(get_icon("refresh", color="#ffffff", size=14))
        renew_btn.setObjectName("tableRenewBtn")
        renew_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        renew_btn.clicked.connect(lambda _, cid=cust_id, pl=plate, pt=p_type, comp=company, rn=ruhsat_no:
                                  self.quick_renew_policy(cid, pl, pt, comp, rn))

        a_lay.addWidget(wa_btn)
        a_lay.addWidget(renew_btn)
        self.renewal_table.setCellWidget(row, 8, action_widget)

    def _open_renewal_whatsapp(self, cust_name, phone, plate, policy_type, end_date):
        dlg = WhatsAppDialog(self, customer_name=cust_name, phone=phone, plate=plate,
                             policy_type=policy_type, end_date=end_date)
        dlg.tmpl_combo.setCurrentIndex(1)  # Poliçe Yenileme şablonu
        dlg._apply_template()
        dlg.exec()

    def quick_renew_policy(self, customer_id, default_plate, default_pt, default_comp, default_ruhsat=""):
        dlg = TransactionDialog(self, customer_id=customer_id, default_plate=default_plate, default_ruhsat=default_ruhsat)
        if default_pt:
            idx = dlg.policy_type_combo.findText(default_pt)
            if idx >= 0: dlg.policy_type_combo.setCurrentIndex(idx)
        if default_comp:
            idx = dlg.company_combo.findText(default_comp)
            if idx >= 0: dlg.company_combo.setCurrentIndex(idx)
        dlg.desc.setText(f"{default_pt} Yenileme Kaydı")

        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            try:
                self.db.add_transaction(customer_id, **data)
                self.reload_table()
                self.load_renewals()
                self.load_report_data()
                self.update_notification_badge()
                QMessageBox.information(self, "Yenileme Tamamlandı", "Poliçe yenileme kaydı başarıyla eklendi.")
            except sqlite3.Error:
                QMessageBox.warning(self, "Hata", "Poliçe kaydedilirken hata oluştu.")

    # ── 4. Dış Poliçeler (External Policies) Yükleme & Eylemler ──

    def load_external_policies(self):
        if not hasattr(self, 'ext_table'):
            return
        val = self.ext_days_combo.currentData() if hasattr(self, 'ext_days_combo') else None
        comp = self.ext_comp_combo.currentData() if hasattr(self, 'ext_comp_combo') else None
        pt = self.ext_type_combo.currentData() if hasattr(self, 'ext_type_combo') else None
        search = self.ext_search.text().strip() if hasattr(self, 'ext_search') else None

        expired_only = (val == -1)
        days = val if (val is not None and val > 0) else None

        records = self.db.list_external_policies(days=days, company=comp, policy_type=pt, search=search, expired_only=expired_only)
        self.ext_table.setSortingEnabled(False)
        self.ext_table.setRowCount(0)
        today = datetime.now().date()

        for r in records:
            self._insert_external_policy_row(r, today)
        self.ext_table.setSortingEnabled(True)

        if val == -1:
            self.ext_info_label.setText(f"⚠️ Vadesi Geçmiş Dış Poliçeler: {len(records)} adet")
            self.ext_info_label.setStyleSheet(f"font-weight: bold; color: {'#f85149' if self.is_dark_mode else '#cf222e'}; font-size: 9.5pt;")
        elif days:
            self.ext_info_label.setText(f"📅 Önümüzdeki {days} Gün İçinde Bitecek Dış Poliçeler: {len(records)} adet")
            self.ext_info_label.setStyleSheet(f"font-weight: bold; color: {'#58a6ff' if self.is_dark_mode else '#0969da'}; font-size: 9.5pt;")
        else:
            self.ext_info_label.setText(f"📂 Toplam {len(records)} adet dış poliçe kayıtlı.")
            self.ext_info_label.setStyleSheet(f"font-weight: 600; color: {'#58a6ff' if self.is_dark_mode else '#0969da'}; font-size: 9.5pt;")

        self.update_notification_badge()

    def _insert_external_policy_row(self, r, today):
        row = self.ext_table.rowCount()
        self.ext_table.insertRow(row)

        ep_id = r[0]
        c_name = r[1]
        phone = r[3] or ""
        plate = r[4] or "—"
        company = r[7] or "—"
        p_type = r[8] or "—"
        p_no = r[9] or "—"
        end_date = r[11][:10] if r[11] else "—"
        premium = format_currency(r[12] or 0)

        # Kalan Gün Hesabı
        days_str = "—"
        days_color = QtGui.QColor("#e6edf3" if self.is_dark_mode else "#1f2328")
        if r[11]:
            try:
                ed = datetime.strptime(r[11][:10], "%Y-%m-%d").date()
                diff = (ed - today).days
                if diff < 0:
                    days_str = f"🚨 {abs(diff)} gün geçti"
                    days_color = QtGui.QColor("#ff7b72" if self.is_dark_mode else "#cf222e")
                elif diff == 0:
                    days_str = "⚠️ Bugün bitiyor"
                    days_color = QtGui.QColor("#f0883e" if self.is_dark_mode else "#e36209")
                else:
                    days_str = f"📅 {diff} gün"
                    days_color = QtGui.QColor("#58a6ff" if self.is_dark_mode else "#0969da") if diff <= 30 else QtGui.QColor("#e6edf3" if self.is_dark_mode else "#1f2328")
            except Exception:
                pass

        self.ext_table.setItem(row, 0, NumericTableWidgetItem(str(ep_id), raw_value=ep_id))
        self.ext_table.setItem(row, 1, QtWidgets.QTableWidgetItem(c_name))
        self.ext_table.setItem(row, 2, QtWidgets.QTableWidgetItem(phone or "—"))

        p_item = QtWidgets.QTableWidgetItem(plate)
        p_item.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.Bold))
        p_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.ext_table.setItem(row, 3, p_item)

        self.ext_table.setItem(row, 4, QtWidgets.QTableWidgetItem(p_type))
        self.ext_table.setItem(row, 5, QtWidgets.QTableWidgetItem(company))
        self.ext_table.setItem(row, 6, QtWidgets.QTableWidgetItem(p_no))

        prem_raw = float(r[12]) if r[12] else 0.0
        prem_item = NumericTableWidgetItem(premium, raw_value=prem_raw)
        prem_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
        self.ext_table.setItem(row, 7, prem_item)

        ed_item = DateTableWidgetItem(end_date, raw_date=end_date if end_date != "—" else "")
        ed_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        ed_item.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.Bold))
        self.ext_table.setItem(row, 8, ed_item)

        d_item = QtWidgets.QTableWidgetItem(days_str)
        d_item.setForeground(days_color)
        d_item.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.Bold))
        d_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.ext_table.setItem(row, 9, d_item)
        if r[11]:
            badge = self._get_due_badge(r[11])
            if badge:
                self.ext_table.setCellWidget(row, 9, badge)

        # Aksiyonlar (WhatsApp Teklif, Düzenle, Sil)
        action_widget = QtWidgets.QWidget()
        action_widget.setObjectName("actionCell")
        action_widget.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        a_lay = QtWidgets.QHBoxLayout(action_widget)
        a_lay.setContentsMargins(2, 2, 2, 2)
        a_lay.setSpacing(4)
        a_lay.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)

        wa_btn = QtWidgets.QPushButton(" Teklif")
        wa_btn.setIcon(get_icon("whatsapp", color="#ffffff", size=13))
        wa_btn.setObjectName("tableWaBtn")
        wa_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        wa_btn.clicked.connect(lambda _, cn=c_name, ph=phone, pl=plate, pt=p_type, ed=end_date:
                               self._open_external_whatsapp(cn, ph, pl, pt, ed))

        edit_btn = QtWidgets.QPushButton(" Düzenle")
        edit_btn.setIcon(get_icon("edit", color="#ffffff", size=13))
        edit_btn.setObjectName("tableEditBtn")
        edit_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        p_data = {
            'id': ep_id, 'customer_name': c_name, 'tc_no': r[2], 'phone': r[3],
            'plate_no': r[4], 'ruhsat_no': r[5], 'chassis_no': r[6],
            'insurance_company': r[7], 'policy_type': r[8], 'policy_no': r[9],
            'issue_date': r[10], 'end_date': r[11], 'premium': r[12], 'notes': r[13]
        }
        edit_btn.clicked.connect(lambda _, d=p_data: self.edit_external_policy(d))

        del_btn = QtWidgets.QPushButton(" Sil")
        del_btn.setIcon(get_icon("trash", color="#ffffff", size=13))
        del_btn.setObjectName("tableDelBtn")
        del_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        del_btn.clicked.connect(lambda _, eid=ep_id: self.delete_external_policy_by_id(eid))

        a_lay.addWidget(wa_btn)
        a_lay.addWidget(edit_btn)
        a_lay.addWidget(del_btn)
        self.ext_table.setCellWidget(row, 10, action_widget)

    def upload_external_policy_pdf(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Kesilmiş Poliçe PDF'i Seç", "",
            "PDF Belgeleri (*.pdf);;Tüm Dosyalar (*)"
        )
        if not file_path:
            return

        parsed = parse_policy_pdf(file_path)
        if not parsed.get('success'):
            QMessageBox.warning(self, "Hata", f"PDF okunamadı:\n{parsed.get('error', 'Bilinmeyen hata')}")
            return

        dlg = ExternalPolicyDialog(self, initial_pdf_data=parsed)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            self.db.add_external_policy(
                customer_name=data['customer_name'],
                tc_no=data['tc_no'],
                phone=data['phone'],
                plate_no=data['plate_no'],
                ruhsat_no=data['ruhsat_no'],
                chassis_no=data['chassis_no'],
                insurance_company=data['insurance_company'],
                policy_type=data['policy_type'],
                policy_no=data['policy_no'],
                issue_date=data['issue_date'],
                end_date=data['end_date'],
                premium=data['premium'],
                notes=data['notes']
            )
            self.load_external_policies()
            self.update_notification_badge()
            QMessageBox.information(self, "Kaydedildi", "Dış poliçe başarıyla kaydedildi ve vade bildirim listesine eklendi!")

    def add_external_policy_manual(self):
        dlg = ExternalPolicyDialog(self)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            self.db.add_external_policy(
                customer_name=data['customer_name'],
                tc_no=data['tc_no'],
                phone=data['phone'],
                plate_no=data['plate_no'],
                ruhsat_no=data['ruhsat_no'],
                chassis_no=data['chassis_no'],
                insurance_company=data['insurance_company'],
                policy_type=data['policy_type'],
                policy_no=data['policy_no'],
                issue_date=data['issue_date'],
                end_date=data['end_date'],
                premium=data['premium'],
                notes=data['notes']
            )
            self.load_external_policies()
            self.update_notification_badge()

    def edit_external_policy(self, p_data):
        dlg = ExternalPolicyDialog(self, policy=p_data)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            self.db.update_external_policy(
                ep_id=p_data['id'],
                customer_name=data['customer_name'],
                tc_no=data['tc_no'],
                phone=data['phone'],
                plate_no=data['plate_no'],
                ruhsat_no=data['ruhsat_no'],
                chassis_no=data['chassis_no'],
                insurance_company=data['insurance_company'],
                policy_type=data['policy_type'],
                policy_no=data['policy_no'],
                issue_date=data['issue_date'],
                end_date=data['end_date'],
                premium=data['premium'],
                notes=data['notes']
            )
            self.load_external_policies()
            self.update_notification_badge()

    def delete_external_policy_by_id(self, ep_id):
        if QMessageBox.question(
            self, "Dış Poliçeyi Sil", "Bu dış poliçe kaydını silmek istediğinize emin misiniz?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        ) == QMessageBox.StandardButton.Yes:
            self.db.delete_external_policy(ep_id)
            self.load_external_policies()
            self.update_notification_badge()

    def _open_external_whatsapp(self, cust_name, phone, plate, policy_type, end_date):
        dlg = WhatsAppDialog(self, customer_name=cust_name, phone=phone, plate=plate,
                             policy_type=policy_type, end_date=end_date)
        idx = dlg.tmpl_combo.findData("dis_police_teklif")
        if idx >= 0:
            dlg.tmpl_combo.setCurrentIndex(idx)
            dlg._apply_template()
        dlg.exec()

    # ── Bildirim Merkezi ──

    def open_notifications(self):
        notifs = self.db.get_all_notifications(max_days=30)
        dlg = NotificationPopup(self, notifications=notifs)
        dlg.exec()
        self.update_notification_badge()

    def update_notification_badge(self):
        if not hasattr(self, 'notif_btn'):
            return
        notifs = self.db.get_all_notifications(max_days=30)
        count = len(notifs)
        if count > 0:
            overdue = sum(1 for n in notifs if n['is_overdue'])
            if self.is_dark_mode:
                if overdue > 0:
                    self.notif_btn.setText(f"Bildirimler ({count}) 🚨")
                    self.notif_btn.setStyleSheet("background-color: rgba(248, 81, 73, 0.2); color: #ff7b72; border: 1.5px solid #f85149; font-weight: bold; border-radius: 14px; padding: 5px 14px;")
                else:
                    self.notif_btn.setText(f"Bildirimler ({count})")
                    self.notif_btn.setStyleSheet("background-color: rgba(56, 139, 253, 0.2); color: #58a6ff; border: 1.5px solid #388bfd; font-weight: bold; border-radius: 14px; padding: 5px 14px;")
            else:
                if overdue > 0:
                    self.notif_btn.setText(f"Bildirimler ({count}) 🚨")
                    self.notif_btn.setStyleSheet("background-color: #ffebe9; color: #cf222e; border: 1.5px solid #cf222e; font-weight: bold; border-radius: 14px; padding: 5px 14px;")
                else:
                    self.notif_btn.setText(f"Bildirimler ({count})")
                    self.notif_btn.setStyleSheet("background-color: #ddf4ff; color: #0969da; border: 1.5px solid #0969da; font-weight: bold; border-radius: 14px; padding: 5px 14px;")
        else:
            self.notif_btn.setText("Bildirimler (0)")
            self.notif_btn.setStyleSheet("")

    # ── 4. Rapor Verilerini Yükleme ──

    def load_report_data(self):
        year = self.report_year_combo.currentData()
        month = self.report_month_combo.currentData()
        month_val = month if month > 0 else None

        data = self.db.get_company_production_report(year, month_val)

        total_policies = sum(r[1] for r in data['companies'])
        total_premium = sum(r[2] for r in data['companies'])

        cnt_color = '#58a6ff' if self.is_dark_mode else '#0969da'
        prem_color = '#3fb950' if self.is_dark_mode else '#1a7f37'
        self.card_report_count.value_label.setText(f"{total_policies} Adet")
        self.card_report_count.value_label.setStyleSheet(f"font-size: 13pt; font-weight: 800; color: {cnt_color};")
        self.card_report_premium.value_label.setText(format_currency(total_premium))
        self.card_report_premium.value_label.setStyleSheet(f"font-size: 13pt; font-weight: 800; color: {prem_color};")

        # Şirket Tablosu
        self.comp_report_table.setSortingEnabled(False)
        self.comp_report_table.setRowCount(0)
        for r in data['companies']:
            row = self.comp_report_table.rowCount()
            self.comp_report_table.insertRow(row)
            self.comp_report_table.setItem(row, 0, QtWidgets.QTableWidgetItem(str(r[0])))

            cnt_item = NumericTableWidgetItem(f"{r[1]} Adet", raw_value=r[1])
            cnt_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            self.comp_report_table.setItem(row, 1, cnt_item)

            prem_item = NumericTableWidgetItem(format_currency(r[2]), raw_value=r[2])
            prem_item.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.Bold))
            prem_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
            self.comp_report_table.setItem(row, 2, prem_item)
        self.comp_report_table.setSortingEnabled(True)

        # Branş Tablosu
        self.type_report_table.setSortingEnabled(False)
        self.type_report_table.setRowCount(0)
        for r in data['types']:
            row = self.type_report_table.rowCount()
            self.type_report_table.insertRow(row)
            self.type_report_table.setItem(row, 0, QtWidgets.QTableWidgetItem(str(r[0])))

            cnt_item = NumericTableWidgetItem(f"{r[1]} Adet", raw_value=r[1])
            cnt_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            self.type_report_table.setItem(row, 1, cnt_item)

            prem_item = NumericTableWidgetItem(format_currency(r[2]), raw_value=r[2])
            prem_item.setFont(QtGui.QFont("Segoe UI", 9, QtGui.QFont.Weight.Bold))
            prem_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
            self.type_report_table.setItem(row, 2, prem_item)
        self.type_report_table.setSortingEnabled(True)

    # ── Müşteri Combo & WhatsApp & Yedekleme ──

    def refresh_customer_combo(self):
        self.customer_combo.blockSignals(True)
        self.customer_combo.clear()
        self.customer_combo.addItem("📋 Tüm Poliçeler (Genel Liste)", None)
        customers = self.db.list_customers()
        for c in customers:
            plate_info = f" • [{c[8]}]" if c[8] else ""
            self.customer_combo.addItem(f"{c[1]} {c[2]}{plate_info}", c[0])
        self.customer_combo.blockSignals(False)

    def _on_customer_combo_changed(self):
        cid = self.customer_combo.currentData()
        if cid:
            self.current_customer_id = cid
            self.load_transactions_data(cid, self.current_filters)
        else:
            self.current_customer_id = None
            self.load_all_transactions(self.current_filters)

    def select_customer_in_combo(self, customer_id):
        idx = self.customer_combo.findData(customer_id)
        if idx >= 0:
            self.customer_combo.setCurrentIndex(idx)

    def open_whatsapp_dialog(self):
        cid = self.get_selected_id()
        if not cid:
            QMessageBox.information(self, "Müşteri Seçilmedi", "Lütfen listeden bir müşteri seçin.")
            return
        cust = self.db.get_customer(cid)
        if not cust:
            return
        c_name = f"{cust[1]} {cust[2]}"
        phone = cust[4] or ""
        debt = float(cust[7]) if cust[7] else 0
        debt_str = format_currency(abs(debt))
        plate = cust[8] or ""

        dlg = WhatsAppDialog(self, customer_name=c_name, phone=phone, debt_str=debt_str, plate=plate)
        dlg.exec()

    def backup_database(self):
        os.makedirs(BACKUP_DIR, exist_ok=True)
        now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_file = os.path.join(BACKUP_DIR, f"yedek_sigorta_{now_str}.db")
        try:
            backup_conn = sqlite3.connect(backup_file)
            self.db.conn.backup(backup_conn)
            backup_conn.close()
            QMessageBox.information(self, "Yedekleme Başarılı", f"Veritabanı güvenle yedeklendi:\n{backup_file}")
        except Exception as e:
            QMessageBox.warning(self, "Hata", f"Yedekleme başarısız: {str(e)}")

    def export_customers_csv(self):
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Müşterileri Excel/CSV Olarak Kaydet", "musteri_listesi.csv", "CSV Dosyaları (*.csv)")
        if not file_path:
            return
        if not file_path.endswith('.csv'):
            file_path += '.csv'
        try:
            customers = self.db.list_customers()
            with open(file_path, mode='w', newline='', encoding='utf-8-sig') as f:
                writer = csv.writer(f, delimiter=';')
                writer.writerow(["ID", "Ad", "Soyad", "TC No", "Telefon", "Adres", "Notlar", "Bakiye", "Plaka", "Ruhsat No"])
                for c in customers:
                    writer.writerow(c)
            QMessageBox.information(self, "Kaydedildi", f"Müşteri listesi Excel/CSV formatında kaydedildi:\n{file_path}")
        except Exception as e:
            QMessageBox.warning(self, "Hata", f"Dışa aktarma hatası: {str(e)}")

    def export_transactions_csv(self):
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Poliçeleri Excel/CSV Olarak Kaydet", "police_listesi.csv", "CSV Dosyaları (*.csv)")
        if not file_path:
            return
        if not file_path.endswith('.csv'):
            file_path += '.csv'
        try:
            transactions = self.db.get_all_transactions()
            with open(file_path, mode='w', newline='', encoding='utf-8-sig') as f:
                writer = csv.writer(f, delimiter=';')
                writer.writerow(["ID", "Tutar", "Açıklama", "Tür", "Ödeme Şekli", "Tarih", "Müşteri", "Poliçe Türü", "Şirket", "Poliçe No", "Plaka", "Vade Bitiş", "Telefon", "Ruhsat No"])
                for t in transactions:
                    writer.writerow(t)
            QMessageBox.information(self, "Kaydedildi", f"Poliçe listesi Excel/CSV formatında kaydedildi:\n{file_path}")
        except Exception as e:
            QMessageBox.warning(self, "Hata", f"Dışa aktarma hatası: {str(e)}")

    def import_customers_csv(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Müşteri CSV Dosyası Seç", "", "CSV Dosyaları (*.csv);;Metin Dosyaları (*.txt)")
        if not file_path:
            return
        try:
            added = 0
            with open(file_path, mode='r', encoding='utf-8-sig') as f:
                sample = f.read(2048)
                delimiter = ';' if ';' in sample else ','
                f.seek(0)
                reader = csv.reader(f, delimiter=delimiter)
                header = next(reader, None)
                for row in reader:
                    if len(row) >= 2:
                        first_name = row[0].strip() if len(row) > 0 else ""
                        last_name = row[1].strip() if len(row) > 1 else ""
                        phone = row[2].strip() if len(row) > 2 else ""
                        plate = row[3].strip() if len(row) > 3 else ""
                        ruhsat = row[4].strip() if len(row) > 4 else ""
                        if first_name or last_name:
                            try:
                                self.db.add_customer(first_name, last_name, "", phone, "", "", 0, plate, ruhsat)
                                added += 1
                            except sqlite3.IntegrityError:
                                pass
            self.reload_table()
            self.refresh_customer_combo()
            QMessageBox.information(self, "İçe Aktarma Tamamlandı", f"{added} adet yeni müşteri başarıyla eklendi.")
        except Exception as e:
            QMessageBox.warning(self, "Hata", f"İçe aktarma hatası: {str(e)}")

    # ── Müşteri CRUD ──

    def add_customer(self):
        dlg = CustomerDialog(self)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            if not data or not data['first_name'] or not data['last_name']:
                QMessageBox.warning(self, "Eksik Bilgi", "Lütfen müşterinin adını ve soyadını yazın.")
                return
            try:
                self.db.add_customer(**data)
                self.reload_table()
                self.refresh_customer_combo()
                self.load_dashboard_data()
            except sqlite3.IntegrityError:
                QMessageBox.warning(self, "Kayıt Var", "Bu TC kimlik no veya telefon numarası zaten kayıtlı.")
            except sqlite3.Error:
                QMessageBox.warning(self, "Hata", "Müşteri eklenirken hata oluştu.")

    def edit_customer(self):
        cid = self.get_selected_id()
        if cid is None:
            QMessageBox.information(self, "Müşteri Seçilmedi", "Lütfen bir müşteri seçin.")
            return
        r = self.db.get_customer(cid)
        if not r:
            return
        cust = {
            'first_name': r[1], 'last_name': r[2], 'tc_no': r[3],
            'phone': r[4], 'address': r[5], 'notes': r[6], 'debt': r[7],
            'plate_no': r[8] if len(r) > 8 else '',
            'ruhsat_no': r[9] if len(r) > 9 else ''
        }
        dlg = CustomerDialog(self, customer=cust)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            if not data: return
            try:
                self.db.update_customer(cid, **data)
                self.reload_table()
                self.refresh_customer_combo()
                self.load_dashboard_data()
            except sqlite3.IntegrityError:
                QMessageBox.warning(self, "Hata", "Bu TC kimlik no veya telefon numarası başka bir müşteride kayıtlı.")
            except sqlite3.Error:
                QMessageBox.warning(self, "Hata", "Müşteri güncellenirken hata oluştu.")

    def delete_customer(self):
        cid = self.get_selected_id()
        if cid is None:
            QMessageBox.information(self, "Müşteri Seçilmedi", "Lütfen bir müşteri seçin.")
            return
        reply = QMessageBox.question(
            self, "Silme Onayı", "Müşteriyi ve tüm poliçe/işlem kayıtlarını silmek istiyor musunuz?\n\nBu işlem geri alınamaz.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            try:
                self.db.delete_customer(cid)
                self.current_customer_id = None
                self.reload_table()
                self.refresh_customer_combo()
                self.load_all_transactions(self.current_filters)
                self.load_renewals()
                self.load_report_data()
                self.load_dashboard_data()
            except sqlite3.Error:
                QMessageBox.warning(self, "Hata", "Müşteri silinirken hata oluştu.")

    # ── İşlem & Poliçe CRUD (UI) ──

    def add_transaction(self):
        selected_id = self.get_selected_id()
        if not selected_id:
            QMessageBox.warning(self, "Müşteri Seçilmedi", "Lütfen tablodan bir müşteri seçin.")
            return
        cust = self.db.get_customer(selected_id)
        default_plate = cust[8] if (cust and len(cust) > 8) else ""
        default_ruhsat = cust[9] if (cust and len(cust) > 9) else ""

        dlg = TransactionDialog(self, selected_id, default_plate=default_plate, default_ruhsat=default_ruhsat)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            try:
                self.db.add_transaction(selected_id, **data)
                self.reload_table()
                self.current_customer_id = selected_id
                self.load_transactions_data(selected_id, self.current_filters)
                self.customer_combo.blockSignals(True)
                self.select_customer_in_combo(selected_id)
                self.customer_combo.blockSignals(False)
                self.load_renewals()
                self.load_report_data()
                self.load_dashboard_data()
                self.tabs.setCurrentIndex(2)
            except sqlite3.Error:
                QMessageBox.warning(self, "Hata", "İşlem eklenirken hata oluştu.")

    def edit_transaction_dialog(self, tx_dict):
        dlg = TransactionDialog(self, self.current_customer_id, transaction=tx_dict)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            try:
                self.db.update_transaction(tx_dict['id'], **data)
                self.reload_table()
                if self.current_customer_id:
                    self.load_transactions_data(self.current_customer_id, self.current_filters)
                else:
                    self.load_all_transactions(self.current_filters)
                self.load_renewals()
                self.load_report_data()
                self.load_dashboard_data()
            except sqlite3.Error:
                QMessageBox.warning(self, "Hata", "Poliçe güncellenirken hata oluştu.")

    def delete_transaction_by_id(self, tx_id):
        reply = QMessageBox.question(
            self, "Silme Onayı", "Bu poliçe / işlem kaydını silmek istediğinize emin misiniz?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            try:
                cur = self.db.conn.cursor()
                cur.execute("""
                    SELECT id, customer_id, amount, description, transaction_type, payment_type, date,
                           policy_type, insurance_company, policy_no, plate_no, end_date, ruhsat_no
                    FROM transactions WHERE id = ?
                """, (tx_id,))
                snapshot = cur.fetchone()

                self.db.delete_transaction(tx_id)
                self.reload_table()
                if self.current_customer_id:
                    self.load_transactions_data(self.current_customer_id, self.current_filters)
                else:
                    self.load_all_transactions(self.current_filters)
                self.load_renewals()
                self.load_report_data()
                self.load_dashboard_data()

                if snapshot and hasattr(self, 'toast'):
                    def undo_single():
                        self.db.add_transaction(
                            customer_id=snapshot[1], amount=snapshot[2], description=snapshot[3],
                            transaction_type=snapshot[4], payment_type=snapshot[5], date=snapshot[6],
                            policy_type=snapshot[7], insurance_company=snapshot[8], policy_no=snapshot[9],
                            plate_no=snapshot[10], end_date=snapshot[11], ruhsat_no=snapshot[12]
                        )
                        self.reload_table()
                        if self.current_customer_id:
                            self.load_transactions_data(self.current_customer_id, self.current_filters)
                        else:
                            self.load_all_transactions(self.current_filters)
                        self.load_renewals()
                        self.load_report_data()
                        self.load_dashboard_data()
                        self.toast.show("İşlem başarıyla geri yüklendi! ✅", type_="success")

                    self.toast.show(
                        "Poliçe/İşlem silindi.",
                        type_="warning",
                        duration_ms=7000,
                        undo_callback=undo_single
                    )
            except sqlite3.Error:
                QMessageBox.warning(self, "Hata", "Silme sırasında hata oluştu.")

    # ── Toplu İşlem Çubuğu (Floating Batch Action Bar) ──

    def _setup_batch_action_bar(self):
        self.batch_bar = QtWidgets.QFrame(self)
        self.batch_bar.setObjectName("batchActionBar")
        self.batch_bar.setFixedHeight(50)
        self.batch_bar.setVisible(False)

        eff = QtWidgets.QGraphicsDropShadowEffect(self.batch_bar)
        eff.setBlurRadius(16)
        eff.setColor(QtGui.QColor(0, 0, 0, 90))
        eff.setOffset(0, 4)
        self.batch_bar.setGraphicsEffect(eff)

        lay = QtWidgets.QHBoxLayout(self.batch_bar)
        lay.setContentsMargins(16, 6, 16, 6)
        lay.setSpacing(8)

        self.batch_count_lbl = QtWidgets.QLabel("0 öğe seçildi")
        self.batch_count_lbl.setStyleSheet(f"font-weight: 700; font-size: 9pt; color: {'#58a6ff' if self.is_dark_mode else '#0969da'};")
        lay.addWidget(self.batch_count_lbl)

        lay.addStretch()

        self.batch_btn_del = QtWidgets.QPushButton(" Sil")
        self.batch_btn_del.setIcon(get_icon("trash", color="#ffffff"))
        self.batch_btn_del.setObjectName("dangerBtn")
        self.batch_btn_del.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.batch_btn_del.clicked.connect(self._batch_delete)
        lay.addWidget(self.batch_btn_del)

        self.batch_btn_pdf = QtWidgets.QPushButton(" PDF Ekstre")
        self.batch_btn_pdf.setIcon(get_icon("file_text", color="#ffffff"))
        self.batch_btn_pdf.setObjectName("primaryBtn")
        self.batch_btn_pdf.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.batch_btn_pdf.clicked.connect(self._batch_export_pdf)
        lay.addWidget(self.batch_btn_pdf)

        self.batch_btn_wa = QtWidgets.QPushButton(" WhatsApp")
        self.batch_btn_wa.setIcon(get_icon("message_circle", color="#ffffff"))
        self.batch_btn_wa.setObjectName("whatsappBtn")
        self.batch_btn_wa.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.batch_btn_wa.clicked.connect(self._batch_whatsapp)
        lay.addWidget(self.batch_btn_wa)

        self.batch_btn_cancel = QtWidgets.QPushButton(" Vazgeç")
        self.batch_btn_cancel.setIcon(get_icon("x", color="#ffffff" if self.is_dark_mode else "#24292f"))
        self.batch_btn_cancel.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.batch_btn_cancel.clicked.connect(self._clear_batch_selection)
        lay.addWidget(self.batch_btn_cancel)

    def _reposition_batch_bar(self):
        if not hasattr(self, 'batch_bar') or not self.batch_bar.isVisible():
            return
        self.batch_bar.adjustSize()
        hint_w = self.batch_bar.sizeHint().width()
        bar_w = max(hint_w + 24, 620 if self.tabs.currentIndex() == 2 else 380)
        bar_w = min(bar_w, max(self.width() - 40, 300))
        bar_h = 50
        x = (self.width() - bar_w) // 2
        y = self.height() - bar_h - 24
        self.batch_bar.setGeometry(x, y, bar_w, bar_h)
        self.batch_bar.raise_()

    def _clear_batch_selection(self):
        cur_tab = self.tabs.currentIndex()
        if cur_tab == 1 and hasattr(self, 'table'):
            self.table.clearSelection()
        elif cur_tab == 2 and hasattr(self, 'transaction_table'):
            self.transaction_table.clearSelection()
        elif cur_tab == 3 and hasattr(self, 'renewal_table'):
            self.renewal_table.clearSelection()
        elif cur_tab == 4 and hasattr(self, 'ext_table'):
            self.ext_table.clearSelection()
        if hasattr(self, 'batch_bar'):
            self.batch_bar.setVisible(False)

    def _check_batch_selection(self):
        if not hasattr(self, 'batch_bar'):
            return
        cur_tab = self.tabs.currentIndex()
        selected_count = 0

        # Tab 1: Müşteriler
        if cur_tab == 1 and hasattr(self, 'table'):
            rows = set(item.row() for item in self.table.selectedItems())
            selected_count = len(rows)
            self.batch_btn_del.setVisible(True)
            self.batch_btn_pdf.setVisible(False)
            self.batch_btn_wa.setVisible(False)
            self.batch_count_lbl.setText(f"👥 {selected_count} müşteri seçildi")

        # Tab 2: Poliçeler & İşlemler
        elif cur_tab == 2 and hasattr(self, 'transaction_table'):
            rows = set(item.row() for item in self.transaction_table.selectedItems())
            selected_count = len(rows)
            self.batch_btn_del.setVisible(True)
            self.batch_btn_pdf.setVisible(True)
            self.batch_btn_wa.setVisible(True)
            self.batch_count_lbl.setText(f"📋 {selected_count} işlem seçildi")

        # Tab 3: Yenilemeler
        elif cur_tab == 3 and hasattr(self, 'renewal_table'):
            rows = set(item.row() for item in self.renewal_table.selectedItems())
            selected_count = len(rows)
            self.batch_btn_del.setVisible(False)
            self.batch_btn_pdf.setVisible(False)
            self.batch_btn_wa.setVisible(True)
            self.batch_count_lbl.setText(f"⏰ {selected_count} poliçe seçildi")

        # Tab 4: Dış Poliçeler
        elif cur_tab == 4 and hasattr(self, 'ext_table'):
            rows = set(item.row() for item in self.ext_table.selectedItems())
            selected_count = len(rows)
            self.batch_btn_del.setVisible(True)
            self.batch_btn_pdf.setVisible(False)
            self.batch_btn_wa.setVisible(False)
            self.batch_count_lbl.setText(f"📂 {selected_count} dış poliçe seçildi")

        else:
            selected_count = 0

        if selected_count >= 2:
            self.batch_bar.setVisible(True)
            self._reposition_batch_bar()
        else:
            self.batch_bar.setVisible(False)

    def _batch_delete(self):
        cur_tab = self.tabs.currentIndex()
        if cur_tab == 1 and hasattr(self, 'table'):
            rows = sorted(set(item.row() for item in self.table.selectedItems()))
            cust_ids = []
            for r in rows:
                item = self.table.item(r, 0)
                if item:
                    try:
                        cust_ids.append(int(item.text()))
                    except ValueError:
                        pass
            if not cust_ids:
                return
            reply = QMessageBox.question(
                self, "Toplu Silme Onayı",
                f"Seçilen {len(cust_ids)} müşteriyi ve ilişkili tüm poliçelerini silmek istediğinize emin misiniz?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.Yes:
                for cid in cust_ids:
                    self.db.delete_customer(cid)
                self.reload_table()
                self.refresh_customer_combo()
                self.load_all_transactions()
                self.load_renewals()
                self.load_dashboard_data()
                self._clear_batch_selection()
                if hasattr(self, 'toast'):
                    self.toast.show(f"{len(cust_ids)} müşteri başarıyla silindi.", type_="warning")

        elif cur_tab == 2 and hasattr(self, 'transaction_table'):
            rows = sorted(set(item.row() for item in self.transaction_table.selectedItems()))
            tx_ids = []
            for r in rows:
                item = self.transaction_table.item(r, 0)
                if item:
                    try:
                        tx_ids.append(int(item.text()))
                    except ValueError:
                        pass
            if not tx_ids:
                return
            reply = QMessageBox.question(
                self, "Toplu Silme Onayı",
                f"Seçilen {len(tx_ids)} adet poliçe / işlemi silmek istediğinize emin misiniz?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.Yes:
                cur = self.db.conn.cursor()
                deleted_snapshots = []
                for tid in tx_ids:
                    cur.execute("""
                        SELECT id, customer_id, amount, description, transaction_type, payment_type, date,
                               policy_type, insurance_company, policy_no, plate_no, end_date, ruhsat_no
                        FROM transactions WHERE id = ?
                    """, (tid,))
                    snap = cur.fetchone()
                    if snap:
                        deleted_snapshots.append(snap)
                    self.db.delete_transaction(tid)

                self.reload_table()
                if self.current_customer_id:
                    self.load_transactions_data(self.current_customer_id, self.current_filters)
                else:
                    self.load_all_transactions(self.current_filters)
                self.load_renewals()
                self.load_report_data()
                self.load_dashboard_data()
                self._clear_batch_selection()

                if deleted_snapshots and hasattr(self, 'toast'):
                    def undo_batch():
                        for s in deleted_snapshots:
                            self.db.add_transaction(
                                customer_id=s[1], amount=s[2], description=s[3],
                                transaction_type=s[4], payment_type=s[5], date=s[6],
                                policy_type=s[7], insurance_company=s[8], policy_no=s[9],
                                plate_no=s[10], end_date=s[11], ruhsat_no=s[12]
                            )
                        self.reload_table()
                        if self.current_customer_id:
                            self.load_transactions_data(self.current_customer_id, self.current_filters)
                        else:
                            self.load_all_transactions(self.current_filters)
                        self.load_renewals()
                        self.load_report_data()
                        self.load_dashboard_data()
                        self.toast.show(f"{len(deleted_snapshots)} işlem geri yüklendi! ✅", type_="success")

                    self.toast.show(
                        f"{len(tx_ids)} işlem silindi.",
                        type_="warning",
                        duration_ms=8000,
                        undo_callback=undo_batch
                    )

        elif cur_tab == 4 and hasattr(self, 'ext_table'):
            rows = sorted(set(item.row() for item in self.ext_table.selectedItems()))
            ep_ids = []
            for r in rows:
                item = self.ext_table.item(r, 0)
                if item:
                    try:
                        ep_ids.append(int(item.text()))
                    except ValueError:
                        pass
            if not ep_ids:
                return
            reply = QMessageBox.question(
                self, "Toplu Silme Onayı",
                f"Seçilen {len(ep_ids)} dış poliçeyi silmek istediğinize emin misiniz?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.Yes:
                for eid in ep_ids:
                    self.db.delete_external_policy(eid)
                self.load_external_policies()
                self.load_dashboard_data()
                self._clear_batch_selection()
                if hasattr(self, 'toast'):
                    self.toast.show(f"{len(ep_ids)} dış poliçe silindi.", type_="warning")

    def _batch_export_pdf(self):
        cur_tab = self.tabs.currentIndex()
        if cur_tab == 2 and hasattr(self, 'transaction_table'):
            rows = sorted(set(item.row() for item in self.transaction_table.selectedItems()))
            tx_ids = []
            for r in rows:
                item = self.transaction_table.item(r, 0)
                if item:
                    try:
                        tx_ids.append(int(item.text()))
                    except ValueError:
                        pass
            if tx_ids:
                self.export_to_pdf(selected_tx_ids=tx_ids)
            else:
                self.export_to_pdf()
        elif cur_tab == 1:
            self.export_customers_csv()

    def _batch_whatsapp(self):
        cur_tab = self.tabs.currentIndex()
        if cur_tab == 3 and hasattr(self, 'renewal_table'):
            rows = sorted(set(item.row() for item in self.renewal_table.selectedItems()))
            if rows:
                item = self.renewal_table.item(rows[0], 0)
                if item:
                    data = item.data(QtCore.Qt.ItemDataRole.UserRole)
                    if data:
                        self._open_renewal_whatsapp(
                            data['cust_name'], data['phone'], data['plate'],
                            data['p_type'], data['end_date']
                        )
        elif cur_tab == 2 and hasattr(self, 'transaction_table'):
            self.open_whatsapp_dialog()

    # ── Yardımcı UI Metotları ──

    def get_selected_id(self):
        sel = self.table.selectedItems()
        if not sel: return None
        try:
            return int(self.table.item(sel[0].row(), 0).text())
        except Exception:
            return None

    def search_customers_live(self, text):
        search_text = text.strip()
        if not search_text:
            self.search_results.clear()
            self.search_results.setVisible(False)
            return
        self.search_results.clear()
        customers = self.db.list_customers(search_text)
        for customer in customers:
            plate_info = f" • [{customer[8]}]" if customer[8] else ""
            item = QtWidgets.QListWidgetItem(f"👤 {customer[1]} {customer[2]}{plate_info}")
            item.setData(QtCore.Qt.ItemDataRole.UserRole, customer[0])
            self.search_results.addItem(item)
        self.search_results.setVisible(bool(customers))

    def select_customer_from_list(self, item):
        customer_id = item.data(QtCore.Qt.ItemDataRole.UserRole)
        if customer_id:
            self.current_customer_id = customer_id
            self.customer_search.clear()
            self.search_results.clear()
            self.search_results.setVisible(False)
            self.load_transactions_data(customer_id, self.current_filters)
            self.customer_combo.blockSignals(True)
            self.select_customer_in_combo(customer_id)
            self.customer_combo.blockSignals(False)

    def open_filter_wizard(self):
        dlg = FilterWizardDialog(self, current_filters=self.current_filters)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            self.current_filters = dlg.get_filters()
            self._update_filter_badge()
            self._reload_current_view()

    def clear_filters(self):
        self.current_filters = {}
        self._update_filter_badge()
        self._reload_current_view()

    def _update_filter_badge(self):
        if self.current_filters:
            self.filter_wizard_btn.setObjectName("filterActiveBtn")
            self.filter_wizard_btn.setStyle(self.filter_wizard_btn.style())
            parts = []
            if self.current_filters.get('type'):
                parts.append("Ödemeler" if self.current_filters['type'] == 'income' else "Poliçeler")
            if self.current_filters.get('company'):
                parts.append(self.current_filters['company'])
            if self.current_filters.get('policy_type'):
                parts.append(self.current_filters['policy_type'])
            self.filter_active_label.setText(f"Filtre: {', '.join(parts)}")
            self.filter_active_label.setVisible(True)
            self.filter_clear_btn.setVisible(True)
        else:
            self.filter_wizard_btn.setObjectName("")
            self.filter_wizard_btn.setStyle(self.filter_wizard_btn.style())
            self.filter_active_label.setVisible(False)
            self.filter_clear_btn.setVisible(False)

    def _reload_current_view(self):
        if self.current_customer_id:
            self.load_transactions_data(self.current_customer_id, self.current_filters)
        else:
            self.load_all_transactions(self.current_filters)

    # ── PDF Döküm Fonksiyonları ──

    def export_to_pdf(self, selected_tx_ids=None):
        """Poliçeler sekmesindeki verileri PDF olarak aktarır (Müşteri özelinde veya Genel Liste)."""
        pay_type_map = {
            'cash': 'Nakit',
            'card': 'Kredi Kartı',
            'transfer': 'Havale / EFT'
        }

        if self.current_customer_id:
            customer = self.db.get_customer(self.current_customer_id)
            if not customer:
                QMessageBox.warning(self, "Hata", "Müşteri bilgileri alınamadı!")
                return

            transactions = self.db.get_transactions(self.current_customer_id, self.current_filters)
            if selected_tx_ids:
                transactions = [t for t in transactions if t[0] in selected_tx_ids]

            if selected_tx_ids:
                total_paid = sum(float(t[1]) for t in transactions if len(t) > 3 and t[3] == 'income')
                total_debt = sum(float(t[1]) for t in transactions if len(t) > 3 and t[3] == 'expense')
            else:
                stats = self.db.get_transaction_stats(self.current_customer_id)
                total_paid = stats['total_paid']
                total_debt = stats['total_debt']
            net_balance = total_debt - total_paid

            c_name = f"{customer[1]} {customer[2]}"
            c_name_esc = html_lib.escape(c_name)

            rows_html = ""
            for t in transactions:
                is_inc = len(t) > 3 and t[3] == 'income'
                t_date = html_lib.escape(str(t[5])) if (len(t) > 5 and t[5]) else "—"
                t_type = "Ödeme" if is_inc else "Borç"
                t_amt = f"{float(t[1]):.2f} ₺" if len(t) > 1 else "0.00 ₺"
                t_desc = html_lib.escape(str(t[2] or ""))
                t_pay_val = pay_type_map.get(t[4], t[4] or "Nakit") if len(t) > 4 else "Nakit"
                t_pay = html_lib.escape(str(t_pay_val))

                rows_html += f"""
                <tr>
                    <td>{t_date}</td>
                    <td>{t_type}</td>
                    <td>{t_amt}</td>
                    <td>{t_desc}</td>
                    <td>{t_pay}</td>
                </tr>"""

            if net_balance > 0:
                net_val_html = f"<span style='color:#cf222e;'>₺ {net_balance:.2f} (Borç)</span>"
            elif net_balance < 0:
                net_val_html = f"<span style='color:#28a745;'>₺ {abs(net_balance):.2f} (Alacak)</span>"
            else:
                net_val_html = "<span style='color:#28a745;'>₺ 0.00 (Alacak)</span>"

            title_txt = f"{c_name_esc} - Seçili Hareket Dökümü" if selected_tx_ids else f"{c_name_esc} - Hareket Dökümü"

            html_content = f"""
            <html>
            <head>
            <meta charset="utf-8">
            <style>
                body {{
                    font-family: 'Segoe UI', Arial, Helvetica, sans-serif;
                    margin: 35px 45px;
                    color: #000;
                    background-color: #ffffff;
                }}
                h1 {{
                    font-size: 20pt;
                    font-weight: bold;
                    color: #000;
                    margin-top: 10px;
                    margin-bottom: 25px;
                }}
                .main-tbl {{
                    width: 100%;
                    border: 1px solid #7a7a7a;
                    border-collapse: separate;
                    border-spacing: 3px;
                    background-color: #ffffff;
                    margin-bottom: 0px;
                }}
                .main-tbl th {{
                    border: 1px solid #7a7a7a;
                    background-color: #ffffff;
                    color: #000000;
                    font-weight: bold;
                    font-size: 10pt;
                    padding: 7px 10px;
                    text-align: center;
                }}
                .main-tbl td {{
                    border: 1px solid #7a7a7a;
                    background-color: #ffffff;
                    color: #000000;
                    font-size: 9.5pt;
                    padding: 6px 10px;
                    text-align: left;
                }}
                .summary-wrap {{
                    width: 100%;
                    margin-top: 0px;
                }}
                .summary-tbl {{
                    width: 290px;
                    float: right;
                    border: 1px solid #7a7a7a;
                    border-collapse: separate;
                    border-spacing: 3px;
                    background-color: #ffffff;
                    margin-top: 0px;
                }}
                .summary-tbl td {{
                    border: 1px solid #7a7a7a;
                    background-color: #ffffff;
                    padding: 6px 10px;
                    font-size: 9.5pt;
                }}
                .summary-tbl td.lbl {{
                    font-weight: bold;
                    color: #000000;
                    width: 50%;
                    text-align: left;
                }}
                .summary-tbl td.val {{
                    text-align: right;
                    color: #000000;
                }}
            </style>
            </head>
            <body>
                <h1>{title_txt}</h1>

                <table class="main-tbl">
                    <thead>
                        <tr>
                            <th style="width: 25%;">Tarih</th>
                            <th style="width: 13%;">Tür</th>
                            <th style="width: 14%;">Tutar</th>
                            <th style="width: 32%;">Açıklama</th>
                            <th style="width: 16%;">Ödeme Türü</th>
                        </tr>
                    </thead>
                    <tbody>
                        {rows_html if rows_html else '<tr><td colspan="5" style="text-align:center; padding:15px;">Kayıt bulunamadı.</td></tr>'}
                    </tbody>
                </table>

                <div class="summary-wrap">
                    <table class="summary-tbl">
                        <tr>
                            <td class="lbl">Toplam Ödeme:</td>
                            <td class="val">₺ {total_paid:.2f}</td>
                        </tr>
                        <tr>
                            <td class="lbl">Toplam Borç:</td>
                            <td class="val">₺ {total_debt:.2f}</td>
                        </tr>
                        <tr>
                            <td class="lbl">Net Bakiye:</td>
                            <td class="val">{net_val_html}</td>
                        </tr>
                    </table>
                </div>
            </body>
            </html>
            """
            clean_name = "".join(c for c in c_name if c.isalnum() or c in (' ', '_', '-')).strip()
            suffix = "_secili" if selected_tx_ids else ""
            default_filename = f"hareket_dokumu_{clean_name}{suffix}_{datetime.now().strftime('%Y%m%d')}.pdf"
            export_html_to_pdf(self, html_content, default_filename)

        else:
            transactions = self.db.get_all_transactions(self.current_filters)
            if selected_tx_ids:
                transactions = [t for t in transactions if t[0] in selected_tx_ids]

            if selected_tx_ids:
                total_paid = sum(float(t[1]) for t in transactions if len(t) > 3 and t[3] == 'income')
                total_debt = sum(float(t[1]) for t in transactions if len(t) > 3 and t[3] == 'expense')
            else:
                stats = self.db.get_transaction_stats()
                total_paid = stats['total_paid']
                total_debt = stats['total_debt']
            net_balance = total_debt - total_paid

            rows_html = ""
            for t in transactions:
                is_inc = len(t) > 3 and t[3] == 'income'
                t_date = html_lib.escape(str(t[5])) if (len(t) > 5 and t[5]) else "—"
                t_cust = html_lib.escape(str(t[6])) if len(t) > 6 else "—"
                t_type = "Ödeme" if is_inc else "Borç"
                t_amt = f"{float(t[1]):.2f} ₺" if len(t) > 1 else "0.00 ₺"
                t_desc = html_lib.escape(str(t[2] or ""))
                t_pay_val = pay_type_map.get(t[4], t[4] or "Nakit") if len(t) > 4 else "Nakit"
                t_pay = html_lib.escape(str(t_pay_val))

                rows_html += f"""
                <tr>
                    <td>{t_date}</td>
                    <td><strong>{t_cust}</strong></td>
                    <td>{t_type}</td>
                    <td>{t_amt}</td>
                    <td>{t_desc}</td>
                    <td>{t_pay}</td>
                </tr>"""

            if net_balance > 0:
                net_val_html = f"<span style='color:#cf222e;'>₺ {net_balance:.2f} (Borç)</span>"
            elif net_balance < 0:
                net_val_html = f"<span style='color:#28a745;'>₺ {abs(net_balance):.2f} (Alacak)</span>"
            else:
                net_val_html = "<span style='color:#28a745;'>₺ 0.00 (Alacak)</span>"

            title_txt = "Seçili İşlemler - Hareket Dökümü" if selected_tx_ids else "Genel - Hareket Dökümü"

            html_content = f"""
            <html>
            <head>
            <meta charset="utf-8">
            <style>
                body {{
                    font-family: 'Segoe UI', Arial, Helvetica, sans-serif;
                    margin: 35px 45px;
                    color: #000;
                    background-color: #ffffff;
                }}
                h1 {{
                    font-size: 20pt;
                    font-weight: bold;
                    color: #000;
                    margin-top: 10px;
                    margin-bottom: 25px;
                }}
                .main-tbl {{
                    width: 100%;
                    border: 1px solid #7a7a7a;
                    border-collapse: separate;
                    border-spacing: 3px;
                    background-color: #ffffff;
                    margin-bottom: 0px;
                }}
                .main-tbl th {{
                    border: 1px solid #7a7a7a;
                    background-color: #ffffff;
                    color: #000000;
                    font-weight: bold;
                    font-size: 10pt;
                    padding: 7px 10px;
                    text-align: center;
                }}
                .main-tbl td {{
                    border: 1px solid #7a7a7a;
                    background-color: #ffffff;
                    color: #000000;
                    font-size: 9.5pt;
                    padding: 6px 10px;
                    text-align: left;
                }}
                .summary-wrap {{
                    width: 100%;
                    margin-top: 0px;
                }}
                .summary-tbl {{
                    width: 290px;
                    float: right;
                    border: 1px solid #7a7a7a;
                    border-collapse: separate;
                    border-spacing: 3px;
                    background-color: #ffffff;
                    margin-top: 0px;
                }}
                .summary-tbl td {{
                    border: 1px solid #7a7a7a;
                    background-color: #ffffff;
                    padding: 6px 10px;
                    font-size: 9.5pt;
                }}
                .summary-tbl td.lbl {{
                    font-weight: bold;
                    color: #000000;
                    width: 50%;
                    text-align: left;
                }}
                .summary-tbl td.val {{
                    text-align: right;
                    color: #000000;
                }}
            </style>
            </head>
            <body>
                <h1>{title_txt}</h1>

                <table class="main-tbl">
                    <thead>
                        <tr>
                            <th style="width: 22%;">Tarih</th>
                            <th style="width: 20%;">Müşteri</th>
                            <th style="width: 12%;">Tür</th>
                            <th style="width: 14%;">Tutar</th>
                            <th style="width: 18%;">Açıklama</th>
                            <th style="width: 14%;">Ödeme Türü</th>
                        </tr>
                    </thead>
                    <tbody>
                        {rows_html if rows_html else '<tr><td colspan="6" style="text-align:center; padding:15px;">Kayıt bulunamadı.</td></tr>'}
                    </tbody>
                </table>

                <div class="summary-wrap">
                    <table class="summary-tbl">
                        <tr>
                            <td class="lbl">Toplam Ödeme:</td>
                            <td class="val">₺ {total_paid:.2f}</td>
                        </tr>
                        <tr>
                            <td class="lbl">Toplam Borç:</td>
                            <td class="val">₺ {total_debt:.2f}</td>
                        </tr>
                        <tr>
                            <td class="lbl">Net Bakiye:</td>
                            <td class="val">{net_val_html}</td>
                        </tr>
                    </table>
                </div>
            </body>
            </html>
            """
            suffix = "_secili" if selected_tx_ids else ""
            default_filename = f"genel_hareket_dokumu{suffix}_{datetime.now().strftime('%Y%m%d')}.pdf"
            export_html_to_pdf(self, html_content, default_filename)

    def export_renewals_pdf(self):
        """Vadesi yaklaşan poliçeler listesini PDF olarak kaydeder."""
        val = self.renewal_days_combo.currentData()
        company = self.renewal_comp_combo.currentData() or None
        p_type = self.renewal_type_combo.currentData() or None

        if val == -1:
            records = self.db.get_upcoming_renewals(expired_only=True, company=company, policy_type=p_type)
            title = "KCM SİGORTA — VADESİ GEÇMİŞ POLİÇELER LİSTESİ"
        else:
            records = self.db.get_upcoming_renewals(days=val, company=company, policy_type=p_type)
            title = f"KCM SİGORTA — {val} GÜNLÜK VADESİ YAKLAŞAN POLİÇELER LİSTESİ"

        rows_html = ""
        total_premium = 0
        for r in records:
            amt_num = float(r[8]) if r[8] else 0
            total_premium += amt_num
            c_name = html_lib.escape(str(r[2]))
            phone = html_lib.escape(str(r[3])) if r[3] else '—'
            plate = html_lib.escape(str(r[4])) if r[4] else '—'
            p_type = html_lib.escape(str(r[5])) if r[5] else '—'
            company = html_lib.escape(str(r[6])) if r[6] else '—'
            p_no = html_lib.escape(str(r[7])) if r[7] else '—'
            end_date = html_lib.escape(str(r[9])) if r[9] else '—'

            rows_html += f"""
            <tr>
                <td><strong>{c_name}</strong></td>
                <td>{phone}</td>
                <td style="text-align:center; font-weight:bold;">{plate}</td>
                <td>{p_type}</td>
                <td>{company}</td>
                <td>{p_no}</td>
                <td style="text-align:right; font-weight:bold;">{format_currency(amt_num)}</td>
                <td style="text-align:center; color:#cf222e; font-weight:bold;">{end_date}</td>
            </tr>"""

        html_content = f"""
        <html>
        <head>
        <meta charset="utf-8">
        <style>
            body {{ font-family: 'Segoe UI', Arial, sans-serif; margin: 15px; color: #222; }}
            h1 {{ color: #0969da; font-size: 16pt; margin-bottom: 2px; }}
            .sub {{ color: #666; font-size: 9pt; margin-bottom: 14px; border-bottom: 1px solid #ddd; padding-bottom: 6px; }}
            .main-tbl {{ width: 100%; border-collapse: collapse; font-size: 8.5pt; margin-top: 8px; }}
            .main-tbl th {{ background: #f0f3f8; color: #333; padding: 6px; border: 1px solid #ccc; font-weight: bold; }}
            .main-tbl td {{ padding: 5px 6px; border: 1px solid #ddd; }}
            .summary-box {{ margin-top: 15px; font-size: 10pt; font-weight: bold; text-align: right; color: #0969da; }}
        </style>
        </head>
        <body>
            <h1>{title}</h1>
            <div class="sub">Rapor Tarihi: {datetime.now().strftime("%d.%m.%Y  %H:%M")} | Toplam Poliçe: {len(records)} Adet</div>

            <table class="main-tbl">
                <thead>
                    <tr>
                        <th>Müşteri</th>
                        <th>Telefon</th>
                        <th>Plaka</th>
                        <th>Poliçe Türü</th>
                        <th>Sigorta Şirketi</th>
                        <th>Poliçe No</th>
                        <th>Tutar</th>
                        <th>Vade Bitiş</th>
                    </tr>
                </thead>
                <tbody>
                    {rows_html if rows_html else '<tr><td colspan="8" style="text-align:center; padding:15px;">Kayıt bulunamadı.</td></tr>'}
                </tbody>
            </table>

            <div class="summary-box">
                Toplam Yenilenecek Prim Tutarı: {format_currency(total_premium)}
            </div>
        </body>
        </html>
        """
        default_filename = f"yenileme_listesi_{datetime.now().strftime('%Y%m%d')}.pdf"
        export_html_to_pdf(self, html_content, default_filename)

    def export_report_pdf(self):
        """Şirket ve Branş Üretim Raporunu PDF olarak kaydeder."""
        year = self.report_year_combo.currentData()
        month = self.report_month_combo.currentData()
        month_val = month if month > 0 else None
        month_text = self.report_month_combo.currentText()

        data = self.db.get_company_production_report(year, month_val)
        total_policies = sum(r[1] for r in data['companies'])
        total_premium = sum(r[2] for r in data['companies'])

        comp_rows = ""
        for r in data['companies']:
            comp_name = html_lib.escape(str(r[0]))
            comp_rows += f"""
            <tr>
                <td><strong>{comp_name}</strong></td>
                <td style="text-align:center;">{r[1]} Adet</td>
                <td style="text-align:right; font-weight:bold;">{format_currency(r[2])}</td>
            </tr>"""

        type_rows = ""
        for r in data['types']:
            type_name = html_lib.escape(str(r[0]))
            type_rows += f"""
            <tr>
                <td><strong>{type_name}</strong></td>
                <td style="text-align:center;">{r[1]} Adet</td>
                <td style="text-align:right; font-weight:bold;">{format_currency(r[2])}</td>
            </tr>"""

        html_content = f"""
        <html>
        <head>
        <meta charset="utf-8">
        <style>
            body {{ font-family: 'Segoe UI', Arial, sans-serif; margin: 15px; color: #222; }}
            h1 {{ color: #0969da; font-size: 16pt; margin-bottom: 2px; }}
            .sub {{ color: #666; font-size: 9pt; margin-bottom: 14px; border-bottom: 1px solid #ddd; padding-bottom: 6px; }}
            .tbl-box {{ width: 48%; float: left; margin-right: 2%; }}
            .main-tbl {{ width: 100%; border-collapse: collapse; font-size: 9pt; margin-top: 8px; }}
            .main-tbl th {{ background: #f0f3f8; color: #333; padding: 6px; border: 1px solid #ccc; font-weight: bold; }}
            .main-tbl td {{ padding: 5px 6px; border: 1px solid #ddd; }}
            .stat-banner {{ background: #f6f8fa; border: 1.5px solid #0969da; border-radius: 6px; padding: 10px 15px; margin-bottom: 15px; }}
            .stat-banner td {{ font-size: 10.5pt; font-weight: bold; border: none; }}
        </style>
        </head>
        <body>
            <h1>KCM SİGORTA — ACENTE ÜRETİM & KAZANÇ RAPORU</h1>
            <div class="sub">Dönem: {year} - {month_text} | Rapor Tarihi: {datetime.now().strftime("%d.%m.%Y  %H:%M")}</div>

            <table style="width:100%; margin-bottom:15px;" class="stat-banner">
                <tr>
                    <td style="color:#0969da;">Toplam Kesilen Poliçe: {total_policies} Adet</td>
                    <td style="text-align:right; color:#1a7f37;">Toplam Üretim (Ciro): {format_currency(total_premium)}</td>
                </tr>
            </table>

            <table style="width:100%; border:none;">
                <tr>
                    <td style="width:50%; vertical-align:top; border:none; padding-right:10px;">
                        <h3 style="color:#333; margin-bottom:5px;">🏢 Şirket Bazında Dağılım</h3>
                        <table class="main-tbl">
                            <thead>
                                <tr>
                                    <th>Sigorta Şirketi</th>
                                    <th>Adet</th>
                                    <th>Toplam Prim</th>
                                </tr>
                            </thead>
                            <tbody>
                                {comp_rows if comp_rows else '<tr><td colspan="3" style="text-align:center;">Kayıt yok.</td></tr>'}
                            </tbody>
                        </table>
                    </td>
                    <td style="width:50%; vertical-align:top; border:none; padding-left:10px;">
                        <h3 style="color:#333; margin-bottom:5px;">📋 Branş / Ürün Dağılımı</h3>
                        <table class="main-tbl">
                            <thead>
                                <tr>
                                    <th>Poliçe Türü</th>
                                    <th>Adet</th>
                                    <th>Toplam Prim</th>
                                </tr>
                            </thead>
                            <tbody>
                                {type_rows if type_rows else '<tr><td colspan="3" style="text-align:center;">Kayıt yok.</td></tr>'}
                            </tbody>
                        </table>
                    </td>
                </tr>
            </table>
        </body>
        </html>
        """
        default_filename = f"uretim_raporu_{year}_{month}_{datetime.now().strftime('%Y%m%d')}.pdf"
        export_html_to_pdf(self, html_content, default_filename)
