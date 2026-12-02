import os
import sqlite3
from datetime import datetime
from PyQt6 import QtWidgets, QtGui, QtCore
from PyQt6.QtWidgets import QMessageBox, QFileDialog

from constants import DB_NAME, BACKUP_DIR
from database.db import Database
from utils.currency_service import create_tcmb_worker
from utils.policy_pdf_parser import parse_policy_pdf
from utils.csv_io import write_customers_csv, write_transactions_csv, import_customers_from_csv
from utils.logger import get_logger
from ui.styles import DARK_QSS, LIGHT_QSS
from ui.theme import get_tokens
from ui.icons import get_icon
from ui.widgets import (
    ToastNotificationManager,
    SidebarNav,
    fade_in_widget,
    slide_up_widget,
    NumericTableWidgetItem,
    DateTableWidgetItem,
)
from ui.dialogs import ExternalPolicyDialog, NotificationPopup, CommandPaletteDialog
from ui.tabs import (
    DashboardTabMixin,
    CustomersTabMixin,
    TransactionsTabMixin,
    RenewalsTabMixin,
    ExternalPoliciesTabMixin,
    ReportsTabMixin,
    SettingsTabMixin,
)

logger = get_logger(__name__)

__all__ = ["MainWindow", "NumericTableWidgetItem", "DateTableWidgetItem"]

PAGE_META = {
    0: ("Genel Bakış", "Aylık prim üretimi, bekleyen alacaklar ve acil vade özeti"),
    1: ("Müşteriler", "Müşteri portföyü, cari bakiyeler ve hızlı iletişim kartı"),
    2: ("Poliçeler & İşlemler", "Poliçe kesimleri, taksit planları, tahsilatlar ve PDF ekstreler"),
    3: ("Vadesi Yaklaşanlar", "Yenileme takibi, kritik vadeler ve hızlı yenileme işlemleri"),
    4: ("Dış Poliçeler", "Rakip acente poliçeleri, PDF ayrıştırma ve teklif fırsatları"),
    5: ("Üretim Raporu", "Şirket ve branş bazlı prim üretimi ile net komisyon analizi"),
    6: ("Ayarlar", "TCMB kurları, kurumsal acente profili, komisyonlar ve güvenlik"),
}


class MainWindow(
    QtWidgets.QMainWindow,
    DashboardTabMixin,
    CustomersTabMixin,
    TransactionsTabMixin,
    RenewalsTabMixin,
    ExternalPoliciesTabMixin,
    ReportsTabMixin,
    SettingsTabMixin,
):
    def __init__(self, db=None, credential_store=None):
        super().__init__()
        self.setWindowTitle("KCM Sigorta — Swiss Ledger Acente Yönetim Sistemi")
        self.resize(1380, 860)
        self.setMinimumSize(1080, 680)
        self.db = db if db is not None else Database(DB_NAME)
        self.settings = QtCore.QSettings("KCM", "Muhasebe")
        self.setAcceptDrops(True)

        self.current_customer_id = None
        self.current_filters = {}
        self._credential_store = credential_store
        self._tcmb_worker = None
        self._cloud_sync_worker = None
        self._turso_test_worker = None
        self._is_closing = False
        self._close_handled = False
        self._cloud_sync_close_timeout = 4.0
        self.is_dark_mode = bool(self.settings.value("dark_mode", False, type=bool))
        self.tokens = get_tokens(self.is_dark_mode)

        self.apply_theme()
        self.toast = ToastNotificationManager(self)
        self.setup_ui()
        self._setup_shortcuts()
        self.apply_agency_branding()

        self.reload_table()
        self.refresh_customer_combo()
        self.load_all_transactions()
        self.load_renewals()
        self.load_external_policies()
        self.load_report_data()
        self.load_dashboard_data()
        self.update_notification_badge()
        self._refresh_tcmb_ticker()

        # Gerçek masaüstü oturumunda ayara bağlı olarak açılışta arka planda TCMB kurlarını çek
        if (
            self.db.db_path != ":memory:"
            and not os.environ.get("QT_QPA_PLATFORM")
            and self.db.get_setting("auto_fetch_tcmb", "1") == "1"
        ):
            QtCore.QTimer.singleShot(350, lambda: self.fetch_tcmb_rates_async(manual=False))

    # ── Kurumsal Kimlik, Dinamik Listeler & TCMB Arka Plan Servisi ──

    def apply_agency_branding(self):
        prof = self.db.get_agency_profile()
        ag_name = (prof.get("agency_name") or "KCM Sigorta").strip()
        self.setWindowTitle(f"{ag_name} — Swiss Ledger Acente & Poliçe Yönetimi")
        if hasattr(self, "sidebar_nav"):
            self.sidebar_nav.set_agency_name(ag_name)

    def refresh_dynamic_lists(self):
        if hasattr(self, "refresh_renewal_dynamic_combos"):
            self.refresh_renewal_dynamic_combos()
        if hasattr(self, "refresh_ext_dynamic_combos"):
            self.refresh_ext_dynamic_combos()

    def _refresh_tcmb_ticker(self):
        if not hasattr(self, "tcmb_chips"):
            return
        rates = self.db.get_exchange_rates()
        rt = self.db.get_setting("tcmb_rate_type", "forex_selling")
        for code, chip in self.tcmb_chips.items():
            entry = rates.get(code)
            if entry:
                val = float(entry.get(rt) or entry.get("forex_selling") or entry.get("forex_buying") or 0)
                if val > 0:
                    chip.setText(f"{code} {val:.2f} ₺")
                    b_date = entry.get("bulletin_date") or "Önbellek"
                    chip.setToolTip(
                        f"{code} ({entry.get('name', code)})\n"
                        f"Alış: ₺ {entry.get('forex_buying', 0):.4f} • Satış: ₺ {entry.get('forex_selling', 0):.4f}\n"
                        f"Bülten: {b_date} • Döviz ayarlarını açmak için tıklayın"
                    )
                    continue
            chip.setText(f"{code} —")
            chip.setToolTip(f"{code} kuru henüz çekilmedi — TCMB ayarlarını açmak için tıklayın")

    def _open_currency_settings(self):
        self.tabs.setCurrentIndex(6)
        if hasattr(self, "settings_nav_list"):
            self.settings_nav_list.setCurrentRow(0)

    def fetch_tcmb_rates_async(self, manual: bool = False):
        if self._tcmb_worker is not None and self._tcmb_worker.isRunning():
            return
        if hasattr(self, "btn_fetch_tcmb_now"):
            self.btn_fetch_tcmb_now.setEnabled(False)
        worker = create_tcmb_worker(self)
        self._tcmb_worker = worker

        def _on_done(res: dict):
            if getattr(self, "_is_closing", False):
                return
            if hasattr(self, "btn_fetch_tcmb_now"):
                self.btn_fetch_tcmb_now.setEnabled(True)
            if res.get("success"):
                self.db.save_exchange_rates(res.get("rates", []), res.get("bulletin_date", ""))
                if hasattr(self, "_load_exchange_rates_table"):
                    self._load_exchange_rates_table()
                self._refresh_tcmb_ticker()
                b_date = res.get("bulletin_date") or "Güncel"
                self.statusbar.showMessage(f"TCMB döviz kurları güncellendi ({b_date})", 4000)
                if manual:
                    self.toast.show(f"TCMB kurları güncellendi (Bülten: {b_date}).", toast_type="success")
            else:
                err = res.get("error", "Bilinmeyen bağlantı hatası")
                self.statusbar.showMessage("TCMB kur verisi alınamadı (önbellek kullanılıyor)", 4000)
                if manual:
                    self.toast.show(f"TCMB bağlantısı kurulamadı: {err}", toast_type="warning")

        worker.result_ready.connect(_on_done)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(
            lambda: setattr(self, "_tcmb_worker", None) if not getattr(self, "_is_closing", False) else None
        )
        worker.start()

    # ── Tema Yönetimi ──

    def apply_theme(self):
        self.tokens = get_tokens(self.is_dark_mode)
        app = QtWidgets.QApplication.instance()
        if app:
            app.setStyleSheet(DARK_QSS if self.is_dark_mode else LIGHT_QSS)

    def toggle_theme(self):
        self.is_dark_mode = not self.is_dark_mode
        self.settings.setValue("dark_mode", self.is_dark_mode)
        self.apply_theme()
        self._refresh_theme_icons()

        self.reload_table()
        self._reload_current_view()
        self.load_renewals()
        self.load_external_policies()
        self.load_report_data()
        self.load_dashboard_data()
        self.update_notification_badge()

    def _refresh_theme_icons(self):
        t = self.tokens
        if hasattr(self, "sidebar_nav"):
            self.sidebar_nav.refresh_theme(t, self.is_dark_mode)
        self.quick_search_btn.setIcon(get_icon("search", color=t["accent"], size=15))
        self.notif_btn.setIcon(get_icon("bell", color=t["accent"], size=15))
        self.tools_menu_btn.setIcon(get_icon("more_horizontal", color=t["accent"], size=15))

        if hasattr(self, "refresh_settings_icons"):
            self.refresh_settings_icons()
        if hasattr(self, "refresh_dashboard_theme"):
            self.refresh_dashboard_theme()

        for attr in ("cust_empty_state", "tx_empty_state", "renew_empty_state", "ext_empty_state", "rep_empty_state"):
            es = getattr(self, attr, None)
            if es:
                es.refresh_theme(t)

        if hasattr(self, "cust_edit_btn"):
            self.cust_edit_btn.setIcon(get_icon("edit", color=t["accent"], size=14))
        if hasattr(self, "cust_refresh_btn"):
            self.cust_refresh_btn.setIcon(get_icon("refresh", color=t["accent"], size=15))
        if hasattr(self, "cd_empty_icon"):
            from ui.icons import get_pixmap
            self.cd_empty_icon.setPixmap(get_pixmap("user", color=t["text_muted"], size=40))
        if hasattr(self, "cd_copy_phone_btn"):
            self.cd_copy_phone_btn.setIcon(get_icon("copy", color=t["accent"], size=14))
        if hasattr(self, "cd_wa_quick_btn"):
            self.cd_wa_quick_btn.setIcon(get_icon("whatsapp", color=t["whatsapp"], size=14))
        if hasattr(self, "cd_open_folder_btn"):
            self.cd_open_folder_btn.setIcon(get_icon("folder", color=t["accent"], size=13))
        if hasattr(self, "filter_wizard_btn"):
            self.filter_wizard_btn.setIcon(get_icon("filter", color=t["accent"], size=14))
        if hasattr(self, "filter_clear_btn"):
            self.filter_clear_btn.setIcon(get_icon("x", color=t["danger"], size=13))
        if hasattr(self, "refresh_renew_btn"):
            self.refresh_renew_btn.setIcon(get_icon("refresh", color=t["accent"], size=14))
        if hasattr(self, "ext_refresh_btn"):
            self.ext_refresh_btn.setIcon(get_icon("refresh", color=t["accent"], size=15))
        if hasattr(self, "batch_btn_cancel"):
            self.batch_btn_cancel.setIcon(get_icon("x", color=t["text_secondary"], size=14))

    # ── Swiss Ledger Ana Kabuk & Üst Komut Şeridi ──

    def setup_ui(self):
        main_widget = QtWidgets.QWidget()
        self.setCentralWidget(main_widget)
        shell_layout = QtWidgets.QHBoxLayout(main_widget)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)

        collapsed = bool(self.settings.value("sidebar_collapsed", False, type=bool))
        self.sidebar_nav = SidebarNav(self.tokens, is_dark=self.is_dark_mode, collapsed=collapsed, parent=self)
        self.sidebar_nav.theme_toggle_requested.connect(self.toggle_theme)
        self.sidebar_nav.collapse_changed.connect(lambda c: self.settings.setValue("sidebar_collapsed", bool(c)))
        shell_layout.addWidget(self.sidebar_nav)

        right_area = QtWidgets.QWidget()
        right_lay = QtWidgets.QVBoxLayout(right_area)
        right_lay.setContentsMargins(16, 12, 16, 10)
        right_lay.setSpacing(10)

        # İnce Üst Komut & Canlı TCMB Kur Şeridi
        cmd_frame = QtWidgets.QFrame()
        cmd_frame.setObjectName("topCommandBar")
        top_bar = QtWidgets.QHBoxLayout(cmd_frame)
        top_bar.setContentsMargins(14, 8, 14, 8)
        top_bar.setSpacing(10)

        title_stack = QtWidgets.QVBoxLayout()
        title_stack.setSpacing(1)
        self.page_title_lbl = QtWidgets.QLabel(PAGE_META[0][0])
        self.page_title_lbl.setProperty("role", "pageTitle")
        self.page_sub_lbl = QtWidgets.QLabel(PAGE_META[0][1])
        self.page_sub_lbl.setProperty("role", "kpiSub")
        title_stack.addWidget(self.page_title_lbl)
        title_stack.addWidget(self.page_sub_lbl)
        top_bar.addLayout(title_stack)

        top_bar.addStretch()

        # Canlı TCMB Döviz Rozetleri
        self.tcmb_chips = {}
        ticker_row = QtWidgets.QHBoxLayout()
        ticker_row.setSpacing(5)
        for code in ("USD", "EUR", "GBP"):
            chip = QtWidgets.QPushButton(f"{code} —")
            chip.setObjectName("tcmbTickerChip")
            chip.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(self._open_currency_settings)
            ticker_row.addWidget(chip)
            self.tcmb_chips[code] = chip
        top_bar.addLayout(ticker_row)

        self.quick_search_btn = QtWidgets.QPushButton(" Ara && Komut Çalıştır  (Ctrl+K)")
        self.quick_search_btn.setIcon(get_icon("search", color=self.tokens["accent"], size=15))
        self.quick_search_btn.setObjectName("searchCommandBarBtn")
        self.quick_search_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.quick_search_btn.setToolTip("Evrensel Arama ve Komut Paleti (Ctrl+K)")
        self.quick_search_btn.clicked.connect(self.open_command_palette)
        top_bar.addWidget(self.quick_search_btn)

        self.notif_btn = QtWidgets.QPushButton(" Bildirimler")
        self.notif_btn.setIcon(get_icon("bell", color=self.tokens["accent"], size=15))
        self.notif_btn.setObjectName("notifBtn")
        self.notif_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.notif_btn.clicked.connect(self.open_notifications)
        top_bar.addWidget(self.notif_btn)

        self.tools_menu_btn = QtWidgets.QPushButton(" Araçlar")
        self.tools_menu_btn.setIcon(get_icon("more_horizontal", color=self.tokens["accent"], size=15))
        self.tools_menu_btn.setObjectName("pillBtn")
        self.tools_menu_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        tools_menu = QtWidgets.QMenu(self)
        a_bk = tools_menu.addAction(get_icon("database", color=self.tokens["accent"], size=14), "Veritabanı Yedeği Al (Ctrl+B)")
        a_bk.triggered.connect(self.backup_database)
        tools_menu.addSeparator()
        a1 = tools_menu.addAction(get_icon("users", color=self.tokens["accent"], size=14), "Müşterileri CSV Olarak Kaydet")
        a1.triggered.connect(self.export_customers_csv)
        a2 = tools_menu.addAction(get_icon("file_text", color=self.tokens["accent"], size=14), "Poliçeleri CSV Olarak Kaydet")
        a2.triggered.connect(self.export_transactions_csv)
        a3 = tools_menu.addAction(get_icon("upload", color=self.tokens["success"], size=14), "Müşteri Listesini CSV'den İçe Aktar")
        a3.triggered.connect(self.import_customers_csv)
        tools_menu.addSeparator()
        a_ref = tools_menu.addAction(get_icon("refresh", color=self.tokens["accent"], size=14), "Tüm Görünümleri Yenile (F5)")
        a_ref.triggered.connect(self.refresh_all_views)
        self.tools_menu_btn.setMenu(tools_menu)
        top_bar.addWidget(self.tools_menu_btn)

        right_lay.addWidget(cmd_frame)

        self.statusbar = QtWidgets.QStatusBar()
        self.setStatusBar(self.statusbar)
        self.total_label = QtWidgets.QLabel()
        from ui.theme import get_mono_font
        self.total_label.setFont(get_mono_font(9, bold=True))
        self.statusbar.addPermanentWidget(self.total_label)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setObjectName("workspaceTabs")
        self.tabs.tabBar().setVisible(False)
        self.setup_dashboard_tab()
        self.setup_customer_tab()
        self.setup_transactions_tab()
        self.setup_renewals_tab()
        self.setup_external_policies_tab()
        self.setup_report_tab()
        self.setup_settings_tab()

        self.sidebar_nav.page_selected.connect(self.tabs.setCurrentIndex)
        self.tabs.currentChanged.connect(self._on_workspace_tab_changed)
        right_lay.addWidget(self.tabs, 1)

        shell_layout.addWidget(right_area, 1)
        self._setup_batch_action_bar()

    def _on_workspace_tab_changed(self, idx: int):
        if hasattr(self, "sidebar_nav") and self.sidebar_nav.active_index != idx:
            self.sidebar_nav.set_active_index(idx)
        title, sub = PAGE_META.get(idx, ("KCM Sigorta", ""))
        if hasattr(self, "page_title_lbl"):
            self.page_title_lbl.setText(title)
        if hasattr(self, "page_sub_lbl"):
            self.page_sub_lbl.setText(sub)
        page = self.tabs.widget(idx)
        fade_in_widget(page, duration_ms=170)
        self._check_batch_selection()

    # ── Kısayollar ──

    def _setup_shortcuts(self):
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+K"), self, self.open_command_palette)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+N"), self, self.add_transaction)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+M"), self, self.add_customer)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+F"), self, self.focus_or_open_filter)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+T"), self, self.toggle_theme)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+P"), self, self.export_current_tab_pdf)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+B"), self, self.backup_database)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+\\"), self, self.sidebar_nav.toggle_collapsed)
        QtGui.QShortcut(QtGui.QKeySequence("F5"), self, self.refresh_all_views)
        QtGui.QShortcut(QtGui.QKeySequence("Esc"), self, self._clear_batch_selection)

    def focus_or_open_filter(self):
        idx = self.tabs.currentIndex()
        if idx == 1:
            self.search.setFocus()
            self.search.selectAll()
        elif idx == 2:
            self.open_filter_wizard()
        elif idx == 4:
            self.ext_search.setFocus()
            self.ext_search.selectAll()
        else:
            self.open_command_palette()

    def export_current_tab_pdf(self):
        idx = self.tabs.currentIndex()
        if idx == 3:
            self.export_renewals_pdf()
        elif idx == 5:
            self.export_report_pdf()
        else:
            self.export_to_pdf()

    # ── PDF Sürükle-Bırak ──

    def dragEnterEvent(self, event: QtGui.QDragEnterEvent):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.toLocalFile().lower().endswith('.pdf'):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QtGui.QDropEvent):
        for url in event.mimeData().urls():
            file_path = url.toLocalFile()
            if file_path.lower().endswith('.pdf'):
                self._handle_dropped_pdf(file_path)
                break

    def _handle_dropped_pdf(self, file_path):
        active_tab = self.tabs.currentIndex() if hasattr(self, "tabs") else -1
        # Dış Poliçeler sekmesi aktifse önce mevcut müşteri eşleşmesi var mı kontrol et;
        # eşleşme yoksa doğrudan Dış Poliçe akışına git.
        if active_tab == 4:
            parsed = parse_policy_pdf(file_path)
            matches = self.db.find_matching_customers_for_pdf(parsed) if parsed.get('success') else []
            if matches:
                self.import_pdf_smart(file_path, pre_parsed=parsed, pre_matches=matches)
                return
            self._open_external_pdf_dialog(file_path, parsed=parsed)
            return

        self.import_pdf_smart(file_path)

    def _open_external_pdf_dialog(self, file_path: str, parsed: dict = None):
        if parsed is None:
            try:
                parsed = parse_policy_pdf(file_path)
            except Exception as exc:
                logger.exception("PDF işlenirken hata: %s", exc)
                QMessageBox.warning(self, "PDF Hatası", f"PDF dosyası işlenirken beklenmeyen bir hata oluştu:\n{exc}")
                return
        if not parsed.get('success'):
            QMessageBox.warning(self, "Hata", f"PDF okunamadı:\n{parsed.get('error', 'Bilinmeyen hata')}")
            return
        dlg = ExternalPolicyDialog(self, initial_pdf_data=parsed, initial_pdf_path=file_path)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            self.db.add_external_policy(**data)
            self.load_external_policies()
            self.load_dashboard_data()
            self.update_notification_badge()
            self.tabs.setCurrentIndex(4)
            self.toast.show("Dış poliçe ve PDF arşivi kaydedildi.", toast_type="success")

    def import_pdf_smart(self, file_path: str = None, pre_parsed: dict = None, pre_matches: list = None):
        """
        PDF'i okur, veritabanındaki mevcut müşterilerle otomatik eşleştirir ve
        kullanıcının onayına sunarak doğrudan o müşterinin kartına + PDF arşivine kaydeder.
        """
        if not file_path:
            file_path, _ = QFileDialog.getOpenFileName(
                self, "Poliçe / Belge PDF'i Seç", "",
                "PDF Belgeleri (*.pdf);;Tüm Dosyalar (*)"
            )
            if not file_path:
                return

        if not os.path.isfile(file_path):
            QMessageBox.warning(self, "Dosya Bulunamadı", f"PDF dosyası bulunamadı:\n{file_path}")
            return

        parsed = pre_parsed
        if parsed is None:
            try:
                parsed = parse_policy_pdf(file_path)
            except Exception as exc:
                logger.exception("PDF işlenirken hata: %s", exc)
                parsed = {'success': False, 'error': str(exc)}

        matches = pre_matches if pre_matches is not None else (
            self.db.find_matching_customers_for_pdf(parsed) if parsed.get('success') else []
        )

        active_tab = self.tabs.currentIndex() if hasattr(self, "tabs") else -1
        target_cid = None
        matched_info = ""

        if matches and matches[0]['score'] >= 45:
            top = matches[0]
            target_cid = top['id']
            reasons_txt = ", ".join(top['reasons'])
            if len(matches) > 1 and matches[1]['score'] >= 45:
                matched_info = (
                    f"Otomatik Eşleşti: {top['full_name']} ({reasons_txt}) "
                    f"• {len(matches)} aday bulundu, gerekirse yukarıdan değiştirebilirsiniz."
                )
            else:
                matched_info = f"Otomatik Eşleşti: {top['full_name']} ({reasons_txt})"
        elif active_tab in (1, 2):
            sel_cid = self.get_selected_id() or self.current_customer_id
            if sel_cid:
                cust_row = self.db.get_customer(sel_cid)
                if cust_row:
                    target_cid = int(sel_cid)
                    matched_info = f"Seçili Müşteri Kartı: {cust_row[1]} {cust_row[2]} (yukarıdan değiştirebilirsiniz)"

        if target_cid is None and not matched_info:
            if parsed.get('customer_name') or parsed.get('plate_no'):
                hint = " / ".join(x for x in (parsed.get('customer_name'), parsed.get('plate_no')) if x)
                matched_info = (
                    f"PDF'te ({hint}) bulundu ancak kayıtlı müşterilerle tam eşleşmedi. "
                    "Listeden müşteri seçebilir veya 'Yeni Müşteri' ile oluşturabilirsiniz."
                )
            else:
                matched_info = "PDF'in ekleneceği müşteriyi seçin veya 'Yeni Müşteri' oluşturun."

        from ui.dialogs import TransactionDialog
        cust = self.db.get_customer(target_cid) if target_cid else None
        default_plate = cust[8] if (cust and len(cust) > 8 and cust[8]) else ""
        default_ruhsat = cust[9] if (cust and len(cust) > 9 and cust[9]) else ""

        dlg = TransactionDialog(
            self,
            customer_id=target_cid,
            default_plate=default_plate,
            default_ruhsat=default_ruhsat,
            initial_pdf_path=file_path,
            show_scan_popup=False,
            allow_customer_selection=True,
            matched_info=matched_info,
            parsed_pdf_data=parsed,
        )
        res = dlg.exec()

        if getattr(dlg, "routed_to_external", False):
            self._open_external_pdf_dialog(file_path, parsed=parsed)
            return

        if res != QtWidgets.QDialog.DialogCode.Accepted:
            if getattr(dlg, "newly_created_customer", False):
                self.reload_table()
                self.refresh_customer_combo()
            return

        chosen_cid = dlg.customer_id
        if not chosen_cid:
            return

        if getattr(dlg, "archive_only_mode", False):
            p_data = dlg.last_parsed_pdf or parsed or {}
            src_fp = dlg.selected_pdf_path or file_path
            self.db.add_customer_document(
                customer_id=chosen_cid,
                src_file_path=src_fp,
                doc_type="Poliçe PDF" if (p_data.get('policy_type') or p_data.get('policy_no')) else "Müşteri Belgesi",
                plate_no=p_data.get('plate_no') or "",
                policy_type=p_data.get('policy_type') or "",
                policy_no=p_data.get('policy_no') or "",
            )
            self.reload_table()
            self.refresh_customer_combo()
            self.select_customer_in_table(chosen_cid)
            if hasattr(self, "cd_bottom_seg"):
                self.cd_bottom_seg.set_current_data("pdfs", emit=True)
            self.toast.show("PDF doğrudan müşterinin kişisel arşivine kaydedildi.", toast_type="success")
            return

        data = dlg.get_data()
        self.db.add_transaction(chosen_cid, **data)
        self.current_customer_id = chosen_cid
        self.reload_table()
        self.refresh_customer_combo()
        self.select_customer_in_table(chosen_cid)
        self.load_transactions_data(chosen_cid, self.current_filters)
        self.load_renewals()
        self.load_report_data()
        self.load_dashboard_data()
        self.update_notification_badge()
        if hasattr(self, "cd_bottom_seg"):
            self.cd_bottom_seg.set_current_data("pdfs", emit=True)
        self.toast.show("Poliçe ve PDF dosyası müşteri kartına kaydedildi.", toast_type="success")

    # ── Komut Paleti & Bildirim Navigasyonu ──

    def open_command_palette(self):
        dlg = CommandPaletteDialog(self, db=self.db)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted and dlg.selected_target:
            target = dlg.selected_target
            t_type = target.get('type')
            t_id = target.get('id')
            if t_type == 'customer':
                self.select_customer_in_table(t_id)
            elif t_type == 'transaction':
                self.highlight_transaction_in_table(t_id)
            elif t_type == 'external':
                self.highlight_external_in_table(t_id)
            elif t_type == 'tab':
                self.tabs.setCurrentIndex(int(t_id))
            elif t_type == 'action':
                if t_id == 'new_customer':
                    self.add_customer()
                elif t_id == 'new_transaction':
                    self.add_transaction()
                elif t_id == 'fetch_tcmb':
                    self.fetch_tcmb_rates_async(manual=True)
                elif t_id == 'toggle_theme':
                    self.toggle_theme()
                elif t_id == 'backup_db':
                    self.backup_database()

    def open_notifications(self):
        notifs = self.db.get_all_notifications()
        dlg = NotificationPopup(self, notifications=notifs, on_navigate=self._navigate_from_notification)
        dlg.exec()
        self.update_notification_badge()

    def _navigate_from_notification(self, notif: dict):
        src = notif.get('source')
        if src == 'external':
            self.highlight_external_in_table(notif.get('id'))
        elif src == 'installment':
            tx_id = notif.get('id')
            self.highlight_transaction_in_table(tx_id)
            self._open_installments_for_tx(tx_id)
        else:
            self.highlight_transaction_in_table(notif.get('id'))

    def update_notification_badge(self):
        if not hasattr(self, 'notif_btn'):
            return
        notifs = self.db.get_all_notifications()
        count = len(notifs)
        overdue = sum(1 for n in notifs if n['is_overdue'])
        if count > 0:
            self.notif_btn.setText(f" Bildirimler ({count})")
            self.notif_btn.setProperty("alertState", "overdue" if overdue > 0 else "upcoming")
            ic_color = self.tokens["danger"] if overdue > 0 else self.tokens["accent"]
            self.notif_btn.setIcon(get_icon("bell", color=ic_color, size=15))
        else:
            self.notif_btn.setText(" Bildirimler (0)")
            self.notif_btn.setProperty("alertState", "")
            self.notif_btn.setIcon(get_icon("bell", color=self.tokens["accent"], size=15))
        self.notif_btn.style().unpolish(self.notif_btn)
        self.notif_btn.style().polish(self.notif_btn)

        if hasattr(self, "sidebar_nav"):
            self.sidebar_nav.set_badge_count(3, count, urgent=(overdue > 0))

    # ── Yedekleme & CSV İçe/Dışa Aktarım ──

    def _perform_db_backup(self, silent: bool = False):
        os.makedirs(BACKUP_DIR, exist_ok=True)
        now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_file = os.path.join(BACKUP_DIR, f"yedek_sigorta_{now_str}.db")
        backup_conn = sqlite3.connect(backup_file)
        try:
            self.db.conn.backup(backup_conn)
        finally:
            backup_conn.close()
        try:
            max_keep = int(self.db.get_setting("max_backups", "20") or 20)
        except ValueError:
            max_keep = 20
        Database.rotate_backups(BACKUP_DIR, max_keep=max_keep)
        if not silent and hasattr(self, "_load_backups_table"):
            self._load_backups_table()
        return backup_file

    def backup_database(self):
        try:
            backup_file = self._perform_db_backup(silent=False)
            self.toast.show(f"Yedek alındı: {os.path.basename(backup_file)}", toast_type="success")
            QMessageBox.information(self, "Yedekleme Başarılı", f"Veritabanı güvenle yedeklendi:\n{backup_file}")
        except Exception as exc:
            logger.exception("Yedekleme hatası: %s", exc)
            QMessageBox.warning(self, "Hata", f"Yedekleme başarısız:\n{exc}")

    def export_customers_csv(self):
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Müşterileri CSV Olarak Kaydet", "musteri_listesi.csv", "CSV Dosyaları (*.csv)"
        )
        if not file_path:
            return
        if not file_path.lower().endswith('.csv'):
            file_path += '.csv'
        try:
            write_customers_csv(file_path, self.db.list_customers())
            self.toast.show("Müşteri listesi CSV olarak dışa aktarıldı.", toast_type="success")
        except Exception as exc:
            logger.exception("Müşteri CSV dışa aktarma hatası: %s", exc)
            QMessageBox.warning(self, "Hata", f"Dışa aktarma hatası:\n{exc}")

    def export_transactions_csv(self):
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Poliçeleri CSV Olarak Kaydet", "police_listesi.csv", "CSV Dosyaları (*.csv)"
        )
        if not file_path:
            return
        if not file_path.lower().endswith('.csv'):
            file_path += '.csv'
        try:
            write_transactions_csv(file_path, self.db.get_all_transactions())
            self.toast.show("Poliçe listesi CSV olarak dışa aktarıldı.", toast_type="success")
        except Exception as exc:
            logger.exception("Poliçe CSV dışa aktarma hatası: %s", exc)
            QMessageBox.warning(self, "Hata", f"Dışa aktarma hatası:\n{exc}")

    def import_customers_csv(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Müşteri CSV Dosyası Seç", "", "CSV Dosyaları (*.csv);;Metin Dosyaları (*.txt)"
        )
        if not file_path:
            return
        try:
            added, skipped = import_customers_from_csv(file_path, self.db)
            self.reload_table()
            self.refresh_customer_combo()
            self.load_dashboard_data()
            skip_note = f" ({skipped} mükerrer/boş satır atlandı)" if skipped else ""
            QMessageBox.information(
                self, "İçe Aktarma Tamamlandı", f"{added} adet yeni müşteri başarıyla eklendi{skip_note}."
            )
        except Exception as exc:
            logger.exception("CSV içe aktarma hatası: %s", exc)
            QMessageBox.warning(self, "Hata", f"İçe aktarma hatası:\n{exc}")

    # ── Toplu İşlem Çubuğu (Floating Batch Action Bar) ──

    def _setup_batch_action_bar(self):
        self.batch_bar = QtWidgets.QFrame(self)
        self.batch_bar.setObjectName("batchActionBar")
        self.batch_bar.setFixedHeight(52)
        self.batch_bar.setVisible(False)

        eff = QtWidgets.QGraphicsDropShadowEffect(self.batch_bar)
        eff.setBlurRadius(18)
        eff.setColor(QtGui.QColor(0, 0, 0, 85))
        eff.setOffset(0, 4)
        self.batch_bar.setGraphicsEffect(eff)

        lay = QtWidgets.QHBoxLayout(self.batch_bar)
        lay.setContentsMargins(16, 6, 16, 6)
        lay.setSpacing(8)

        self.batch_count_lbl = QtWidgets.QLabel("0 öğe seçildi")
        self.batch_count_lbl.setProperty("role", "infoBannerText")
        lay.addWidget(self.batch_count_lbl)
        lay.addStretch()

        self.batch_btn_del = QtWidgets.QPushButton(" Toplu Sil")
        self.batch_btn_del.setIcon(get_icon("trash", color="#ffffff", size=14))
        self.batch_btn_del.setObjectName("dangerBtn")
        self.batch_btn_del.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.batch_btn_del.clicked.connect(self._batch_delete)
        lay.addWidget(self.batch_btn_del)

        self.batch_btn_pdf = QtWidgets.QPushButton(" Seçilileri PDF Al")
        self.batch_btn_pdf.setIcon(get_icon("file_text", color="#ffffff", size=14))
        self.batch_btn_pdf.setObjectName("primaryBtn")
        self.batch_btn_pdf.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.batch_btn_pdf.clicked.connect(self._batch_export_pdf)
        lay.addWidget(self.batch_btn_pdf)

        self.batch_btn_wa = QtWidgets.QPushButton(" Sıralı WhatsApp")
        self.batch_btn_wa.setIcon(get_icon("whatsapp", color="#ffffff", size=14))
        self.batch_btn_wa.setObjectName("whatsappBtn")
        self.batch_btn_wa.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.batch_btn_wa.clicked.connect(self._batch_whatsapp)
        lay.addWidget(self.batch_btn_wa)

        self.batch_btn_cancel = QtWidgets.QPushButton(" Seçimi Kaldır")
        self.batch_btn_cancel.setIcon(get_icon("x", color=self.tokens["text_secondary"], size=14))
        self.batch_btn_cancel.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.batch_btn_cancel.clicked.connect(self._clear_batch_selection)
        lay.addWidget(self.batch_btn_cancel)

    def _reposition_batch_bar(self):
        if not hasattr(self, 'batch_bar') or not self.batch_bar.isVisible():
            return
        self.batch_bar.adjustSize()
        hint_w = self.batch_bar.sizeHint().width()
        bar_w = min(max(hint_w + 28, 420), max(self.width() - 40, 320))
        bar_h = 52
        x = (self.width() - bar_w) // 2
        y = self.height() - bar_h - 28
        self.batch_bar.setGeometry(x, y, bar_w, bar_h)
        self.batch_bar.raise_()

    def _clear_batch_selection(self):
        for tbl_name in ("table", "transaction_table", "renewal_table", "ext_table"):
            tbl = getattr(self, tbl_name, None)
            if tbl and tbl.selectedItems():
                tbl.clearSelection()
        if hasattr(self, 'batch_bar'):
            self.batch_bar.setVisible(False)

    def _check_batch_selection(self):
        if not hasattr(self, 'batch_bar'):
            return
        cur_tab = self.tabs.currentIndex()
        selected_count = 0

        if cur_tab == 1 and hasattr(self, 'table'):
            rows = {item.row() for item in self.table.selectedItems()}
            selected_count = len(rows)
            self.batch_btn_del.setVisible(True)
            self.batch_btn_pdf.setVisible(False)
            self.batch_btn_wa.setVisible(False)
            self.batch_count_lbl.setText(f"{selected_count} müşteri seçildi")
        elif cur_tab == 2 and hasattr(self, 'transaction_table'):
            rows = {item.row() for item in self.transaction_table.selectedItems()}
            selected_count = len(rows)
            self.batch_btn_del.setVisible(True)
            self.batch_btn_pdf.setVisible(True)
            self.batch_btn_wa.setVisible(True)
            self.batch_count_lbl.setText(f"{selected_count} işlem seçildi")
        elif cur_tab == 3 and hasattr(self, 'renewal_table'):
            rows = {item.row() for item in self.renewal_table.selectedItems()}
            selected_count = len(rows)
            self.batch_btn_del.setVisible(False)
            self.batch_btn_pdf.setVisible(False)
            self.batch_btn_wa.setVisible(True)
            self.batch_count_lbl.setText(f"{selected_count} yenileme seçildi")
        elif cur_tab == 4 and hasattr(self, 'ext_table'):
            rows = {item.row() for item in self.ext_table.selectedItems()}
            selected_count = len(rows)
            self.batch_btn_del.setVisible(True)
            self.batch_btn_pdf.setVisible(False)
            self.batch_btn_wa.setVisible(True)
            self.batch_count_lbl.setText(f"{selected_count} dış poliçe seçildi")

        was_visible = self.batch_bar.isVisible()
        if selected_count >= 2:
            self.batch_bar.setVisible(True)
            self._reposition_batch_bar()
            if not was_visible:
                slide_up_widget(self.batch_bar, self.batch_bar.pos())
        else:
            self.batch_bar.setVisible(False)

    def _batch_delete(self):
        cur_tab = self.tabs.currentIndex()
        if cur_tab == 1:
            rows = sorted({item.row() for item in self.table.selectedItems()})
            cust_ids = [int(self.table.item(r, 0).text()) for r in rows if self.table.item(r, 0)]
            if not cust_ids:
                return
            if QMessageBox.question(
                self, "Toplu Silme Onayı",
                f"Seçilen {len(cust_ids)} müşteriyi ve ilişkili tüm poliçelerini silmek istediğinize emin misiniz?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            ) == QMessageBox.StandardButton.Yes:
                for cid in cust_ids:
                    self.db.delete_customer(cid)
                self.reload_table()
                self.refresh_customer_combo()
                self.load_all_transactions(self.current_filters)
                self.load_renewals()
                self.load_report_data()
                self.load_dashboard_data()
                self.update_notification_badge()
                self._clear_batch_selection()
                self.toast.show(f"{len(cust_ids)} müşteri kaydı silindi.", toast_type="warning")

        elif cur_tab == 2:
            rows = sorted({item.row() for item in self.transaction_table.selectedItems()})
            tx_ids = [int(self.transaction_table.item(r, 0).text()) for r in rows if self.transaction_table.item(r, 0)]
            if not tx_ids:
                return
            if QMessageBox.question(
                self, "Toplu Silme Onayı",
                f"Seçilen {len(tx_ids)} adet poliçe / işlemi silmek istediğinize emin misiniz?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            ) == QMessageBox.StandardButton.Yes:
                cur = self.db.conn.cursor()
                deleted_snapshots = []
                for tid in tx_ids:
                    cur.execute("""
                        SELECT id, customer_id, amount, description, transaction_type, payment_type, date,
                               policy_type, insurance_company, policy_no, plate_no, end_date, ruhsat_no,
                               COALESCE(is_adjustment, 0), COALESCE(is_renewed, 0),
                               COALESCE(currency, 'TRY'), COALESCE(original_amount, amount),
                               COALESCE(exchange_rate, 1.0), COALESCE(installment_count, 1),
                               parent_transaction_id
                        FROM transactions WHERE id = ?
                    """, (tid,))
                    snap = cur.fetchone()
                    if snap:
                        deleted_snapshots.append(snap)
                    self.db.delete_transaction(tid)

                self.reload_table()
                self._reload_current_view()
                self.load_renewals()
                self.load_report_data()
                self.load_dashboard_data()
                self.update_notification_badge()
                self._clear_batch_selection()

                if deleted_snapshots:
                    def undo_batch():
                        for s in deleted_snapshots:
                            self.db.add_transaction(
                                customer_id=s[1], amount=s[2], description=s[3],
                                transaction_type=s[4], payment_type=s[5], date=s[6],
                                policy_type=s[7], insurance_company=s[8], policy_no=s[9],
                                plate_no=s[10], end_date=s[11], ruhsat_no=s[12],
                                is_adjustment=s[13], is_renewed=s[14],
                                currency=s[15], original_amount=s[16],
                                exchange_rate=s[17], installment_count=s[18],
                                parent_transaction_id=s[19],
                            )
                        self.reload_table()
                        self._reload_current_view()
                        self.load_renewals()
                        self.load_report_data()
                        self.load_dashboard_data()
                        self.update_notification_badge()
                        self.toast.show(f"{len(deleted_snapshots)} işlem geri yüklendi.", toast_type="success")

                    self.toast.show(
                        f"{len(tx_ids)} işlem silindi.",
                        toast_type="warning",
                        duration_ms=8000,
                        undo_callback=undo_batch,
                    )

        elif cur_tab == 4:
            rows = sorted({item.row() for item in self.ext_table.selectedItems()})
            ep_ids = [int(self.ext_table.item(r, 0).text()) for r in rows if self.ext_table.item(r, 0)]
            if not ep_ids:
                return
            if QMessageBox.question(
                self, "Toplu Silme Onayı",
                f"Seçilen {len(ep_ids)} dış poliçeyi silmek istediğinize emin misiniz?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            ) == QMessageBox.StandardButton.Yes:
                for eid in ep_ids:
                    self.db.delete_external_policy(eid)
                self.load_external_policies()
                self.load_dashboard_data()
                self.update_notification_badge()
                self._clear_batch_selection()
                self.toast.show(f"{len(ep_ids)} dış poliçe silindi.", toast_type="warning")

    def _batch_export_pdf(self):
        if self.tabs.currentIndex() == 2:
            rows = sorted({item.row() for item in self.transaction_table.selectedItems()})
            tx_ids = [int(self.transaction_table.item(r, 0).text()) for r in rows if self.transaction_table.item(r, 0)]
            self.export_to_pdf(selected_tx_ids=tx_ids if tx_ids else None)

    def _batch_whatsapp(self):
        """Seçilen tüm satırlar için sırayla (1..N) doğru müşteri verileriyle WhatsApp penceresi açar."""
        cur_tab = self.tabs.currentIndex()
        if cur_tab == 3:
            rows = sorted({item.row() for item in self.renewal_table.selectedItems()})
            for r in rows:
                item = self.renewal_table.item(r, 0)
                data = item.data(QtCore.Qt.ItemDataRole.UserRole) if item else None
                if data:
                    self._open_renewal_whatsapp(
                        data['cust_name'], data['phone'], data['plate'], data['p_type'], data['end_date']
                    )
        elif cur_tab == 2:
            rows = sorted({item.row() for item in self.transaction_table.selectedItems()})
            seen_tx = set()
            for r in rows:
                item = self.transaction_table.item(r, 0)
                if item:
                    tid = int(item.text())
                    if tid not in seen_tx:
                        seen_tx.add(tid)
                        self._send_whatsapp_for_tx(tid)
        elif cur_tab == 4:
            rows = sorted({item.row() for item in self.ext_table.selectedItems()})
            for r in rows:
                self._open_external_whatsapp_for_row(r)

    # ── Pencere Olayları ──

    def refresh_all_views(self):
        self.reload_table()
        self.refresh_customer_combo()
        self._reload_current_view()
        self.load_renewals()
        self.load_external_policies()
        self.load_report_data()
        self.load_dashboard_data()
        self.update_notification_badge()
        self._refresh_tcmb_ticker()
        self.statusbar.showMessage("Tüm veriler ve tablolar yenilendi (F5)", 3000)

    def _stop_worker_on_close(self, attr_name: str, wait_ms: int = 5000):
        worker = getattr(self, attr_name, None)
        if worker is None:
            return
        try:
            if worker.isRunning():
                finished_ok = worker.wait(wait_ms)
                if not finished_ok:
                    worker.setParent(None)
                    worker.finished.connect(worker.deleteLater)
        except RuntimeError:
            pass
        setattr(self, attr_name, None)

    def _perform_close_cloud_sync(self):
        from utils.cloud_sync import load_cloud_credentials, sync_to_cloud

        try:
            store = self._get_cloud_credential_store()
            creds = load_cloud_credentials(store)
        except Exception as exc:
            logger.warning("Kapanışta bulut kimlik bilgileri okunamadı: %s", exc)
            return

        if not creds.is_sync_configured():
            return

        timeout = float(getattr(self, "_cloud_sync_close_timeout", 4.0))
        res = sync_to_cloud(
            self.db,
            creds=creds,
            store=store,
            client=getattr(self, "_cloud_test_client", None),
            timeout=timeout,
        )
        if res.get("success"):
            ts_display = datetime.now().strftime("%d.%m.%Y %H:%M")
            synced_at = res.get("synced_at") or ts_display
            status_txt = (
                f"Son Eşitleme: {ts_display} — Başarılı "
                f"({res.get('customer_count', 0)} müşteri, "
                f"{res.get('pdf_uploaded', 0)} yeni / {res.get('pdf_skipped', 0)} güncel PDF)"
            )
            self.db.set_setting("last_cloud_sync_at", synced_at)
            self.db.set_setting("last_cloud_sync_status", status_txt)
        else:
            logger.warning(
                "Kapanış otomatik bulut eşitlemesi başarısız: %s",
                res.get("error", "Bilinmeyen hata"),
            )

    def closeEvent(self, event):
        self._is_closing = True
        if self._close_handled:
            super().closeEvent(event)
            return
        self._close_handled = True
        try:
            self._stop_worker_on_close("_tcmb_worker", wait_ms=1000)
            self._stop_worker_on_close("_turso_test_worker", wait_ms=2000)
            self._stop_worker_on_close("_cloud_sync_worker", wait_ms=5000)

            self.settings.setValue("dark_mode", self.is_dark_mode)
            self.settings.setValue("sidebar_collapsed", self.sidebar_nav.collapsed)
            self.settings.setValue("customer_table_state_v3", self.table.horizontalHeader().saveState())
            self.settings.setValue("transaction_table_state_v3", self.transaction_table.horizontalHeader().saveState())
            self.settings.setValue("renewal_table_state_v3", self.renewal_table.horizontalHeader().saveState())
            self.settings.setValue("ext_table_state_v3", self.ext_table.horizontalHeader().saveState())
            self.settings.setValue("customer_splitter_state_v2", self.customer_splitter.saveState())

            if self.db.db_path != ":memory:" and self.db.get_setting("auto_backup_on_close", "0") == "1":
                self._perform_db_backup(silent=True)

            if self.db.db_path != ":memory:" and self.db.get_setting("auto_cloud_sync_on_close", "0") == "1":
                self._perform_close_cloud_sync()
        except Exception as exc:
            logger.warning("Pencere kapanış işlemi kısmen başarısız: %s", exc)
        finally:
            self.db.close()
        super().closeEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'toast'):
            self.toast._reposition()
        if hasattr(self, '_reposition_batch_bar'):
            self._reposition_batch_bar()
