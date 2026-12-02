import os
import sqlite3
from PyQt6 import QtWidgets, QtGui, QtCore
from PyQt6.QtWidgets import QMessageBox, QFileDialog, QInputDialog

from utils.formatting import format_currency
from utils.policy_pdf_parser import parse_policy_pdf
from utils.whatsapp import clean_phone_for_whatsapp
from ui.icons import get_icon, get_pixmap
from ui.theme import get_mono_font
from ui.widgets import NumericTableWidgetItem, EmptyStateWidget, SegmentedControl, ResponsiveToolbar
from ui.dialogs import CustomerDialog, WhatsAppDialog, TransactionDialog


class CustomersTabMixin:
    """Sekme 1: Müşteriler Tablosu (6 Görünür Sütun), Master-Detail Detay Kartı ve Boş Durum."""

    def setup_customer_tab(self):
        tab = QtWidgets.QWidget()
        self.tabs.addTab(tab, get_icon("users", color=self.tokens["accent"], size=16), "Müşteriler")
        vbox = QtWidgets.QVBoxLayout(tab)
        vbox.setContentsMargins(2, 4, 2, 2)
        vbox.setSpacing(10)

        header = ResponsiveToolbar(h_spacing=7, v_spacing=6)

        add_btn = QtWidgets.QPushButton(" Yeni Müşteri")
        add_btn.setIcon(get_icon("plus", color="#ffffff", size=15))
        add_btn.setObjectName("primaryBtn")
        add_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        add_btn.clicked.connect(self.add_customer)
        header.add_left(add_btn)

        self.cust_edit_btn = QtWidgets.QPushButton(" Düzenle")
        self.cust_edit_btn.setIcon(get_icon("edit", color=self.tokens["accent"], size=14))
        self.cust_edit_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.cust_edit_btn.clicked.connect(self.edit_customer)
        header.add_left(self.cust_edit_btn)

        del_btn = QtWidgets.QPushButton(" Sil")
        del_btn.setIcon(get_icon("trash", color="#ffffff", size=14))
        del_btn.setObjectName("dangerBtn")
        del_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        del_btn.clicked.connect(self.delete_customer)
        header.add_left(del_btn)

        self.transaction_btn = QtWidgets.QPushButton(" Poliçe / Tahsilat Ekle")
        self.transaction_btn.setIcon(get_icon("file_text", color="#ffffff", size=14))
        self.transaction_btn.setObjectName("successBtn")
        self.transaction_btn.setEnabled(False)
        self.transaction_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.transaction_btn.clicked.connect(self.add_transaction)
        header.add_left(self.transaction_btn)

        pdf_smart_btn = QtWidgets.QPushButton(" PDF'ten Ekle")
        pdf_smart_btn.setIcon(get_icon("upload", color="#ffffff", size=14))
        pdf_smart_btn.setObjectName("primaryBtn")
        pdf_smart_btn.setToolTip("Poliçe PDF'i seçin; kayıtlı müşteriyle otomatik eşleştirilip kartına kaydedilsin")
        pdf_smart_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        pdf_smart_btn.clicked.connect(lambda: self.import_pdf_smart())
        header.add_left(pdf_smart_btn)

        self.wa_customer_btn = QtWidgets.QPushButton(" WhatsApp")
        self.wa_customer_btn.setIcon(get_icon("whatsapp", color="#ffffff", size=14))
        self.wa_customer_btn.setObjectName("whatsappBtn")
        self.wa_customer_btn.setEnabled(False)
        self.wa_customer_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.wa_customer_btn.clicked.connect(self.open_whatsapp_dialog)
        header.add_left(self.wa_customer_btn)

        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Ad Soyad, Plaka, Ruhsat, Telefon veya TC ara...")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(165)
        self.search.setMaximumWidth(285)
        self.search.textChanged.connect(self.reload_table)
        header.add_right(self.search)

        self.cust_refresh_btn = QtWidgets.QPushButton()
        self.cust_refresh_btn.setIcon(get_icon("refresh", color=self.tokens["accent"], size=15))
        self.cust_refresh_btn.setFixedWidth(34)
        self.cust_refresh_btn.setToolTip("Müşteri Listesini Yenile")
        self.cust_refresh_btn.clicked.connect(self.reload_table)
        header.add_right(self.cust_refresh_btn)

        vbox.addWidget(header)

        # Sütun sadeleştirmesi: 6 görünür + 1 gizli ID sütunu (Adres ve Notlar sağ Detay Kartında)
        self.table = QtWidgets.QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([
            "ID", "Müşteri Adı Soyadı", "Araç Plakası", "Telefon",
            "TC / Vergi No", "Ruhsat No", "Kalan Bakiye"
        ])
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.setAlternatingRowColors(True)
        self.table.setColumnHidden(0, True)
        self.table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(2, 115)
        self.table.setColumnWidth(3, 125)
        self.table.setColumnWidth(4, 120)
        self.table.setColumnWidth(5, 110)
        self.table.setColumnWidth(6, 150)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.itemSelectionChanged.connect(self.on_customer_table_selection)
        self.table.itemSelectionChanged.connect(self._check_batch_selection)

        self.table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_customer_context_menu)
        self.table.itemDoubleClicked.connect(self.edit_customer)

        self.cust_table_stack = QtWidgets.QStackedWidget()
        self.cust_table_stack.addWidget(self.table)
        self.cust_empty_state = EmptyStateWidget(
            "users",
            "Henüz Müşteri Kaydı Yok",
            "Yeni müşteri ekleyerek poliçe kesimi, cari bakiye ve vade takibine başlayabilirsiniz.",
            "Yeni Müşteri Ekle",
            self.add_customer,
            tokens=self.tokens,
        )
        self.cust_table_stack.addWidget(self.cust_empty_state)

        self.customer_splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        self.customer_splitter.setHandleWidth(8)
        self.customer_splitter.setChildrenCollapsible(False)

        table_box = QtWidgets.QWidget()
        table_box.setObjectName("transparentContainer")
        table_box.setMinimumWidth(440)
        t_lay = QtWidgets.QVBoxLayout(table_box)
        t_lay.setContentsMargins(0, 0, 0, 0)
        t_lay.addWidget(self.cust_table_stack)
        self.customer_splitter.addWidget(table_box)

        self.customer_detail_card = self._create_customer_detail_card()
        self.customer_splitter.addWidget(self.customer_detail_card)
        self.customer_splitter.setStretchFactor(0, 13)
        self.customer_splitter.setStretchFactor(1, 7)

        cust_t_state = self.settings.value("customer_table_state_v3")
        if cust_t_state:
            self.table.horizontalHeader().restoreState(cust_t_state)
        self.table.setColumnHidden(0, True)
        self.table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        cust_s_state = self.settings.value("customer_splitter_state_v2")
        if cust_s_state:
            self.customer_splitter.restoreState(cust_s_state)

        vbox.addWidget(self.customer_splitter, 1)

        if not hasattr(self, "statusbar") or self.statusbar is None:
            self.statusbar = QtWidgets.QStatusBar()
            self.setStatusBar(self.statusbar)
        if not hasattr(self, "total_label") or self.total_label is None:
            self.total_label = QtWidgets.QLabel()
            self.total_label.setFont(get_mono_font(9, bold=True))
            self.statusbar.addPermanentWidget(self.total_label)

    def _create_customer_detail_card(self):
        card = QtWidgets.QFrame()
        card.setObjectName("customerDetailCard")
        card.setMinimumWidth(355)

        card_layout = QtWidgets.QVBoxLayout(card)
        card_layout.setContentsMargins(12, 12, 12, 12)
        card_layout.setSpacing(10)

        self.customer_detail_stack = QtWidgets.QStackedWidget()
        card_layout.addWidget(self.customer_detail_stack)

        # Sayfa 0: Boş Durum
        empty_page = QtWidgets.QWidget()
        empty_page.setObjectName("cardBody")
        empty_lay = QtWidgets.QVBoxLayout(empty_page)
        empty_lay.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        empty_lay.setSpacing(12)

        self.cd_empty_icon = QtWidgets.QLabel()
        self.cd_empty_icon.setPixmap(get_pixmap("user", color=self.tokens["text_muted"], size=40))
        self.cd_empty_icon.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        empty_lay.addWidget(self.cd_empty_icon)

        empty_title = QtWidgets.QLabel("Müşteri Seçilmedi")
        empty_title.setProperty("role", "sectionTitle")
        empty_title.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        empty_lay.addWidget(empty_title)

        empty_sub = QtWidgets.QLabel(
            "Poliçe geçmişi, adres/notlar, iletişim bilgileri ve hızlı ekstre araçları için soldaki tablodan bir müşteri seçin."
        )
        empty_sub.setWordWrap(True)
        empty_sub.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        empty_sub.setProperty("role", "kpiSub")
        empty_lay.addWidget(empty_sub)

        self.customer_detail_stack.addWidget(empty_page)

        # Sayfa 1: Detay Paneli
        detail_page = QtWidgets.QWidget()
        detail_page.setObjectName("cardBody")
        detail_lay = QtWidgets.QVBoxLayout(detail_page)
        detail_lay.setContentsMargins(0, 0, 0, 0)
        detail_lay.setSpacing(9)

        self.cd_name_lbl = QtWidgets.QLabel("—")
        self.cd_name_lbl.setProperty("role", "detailName")
        self.cd_name_lbl.setWordWrap(True)
        detail_lay.addWidget(self.cd_name_lbl)

        badge_row = QtWidgets.QHBoxLayout()
        self.cd_debt_badge = QtWidgets.QLabel("₺ 0,00")
        self.cd_debt_badge.setProperty("badgeTone", "info")
        self.cd_debt_badge.setFont(get_mono_font(9, bold=True))
        badge_row.addWidget(self.cd_debt_badge)
        badge_row.addStretch()
        detail_lay.addLayout(badge_row)

        info_form = QtWidgets.QFormLayout()
        info_form.setSpacing(6)
        info_form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)

        def _make_lbl(text):
            lbl = QtWidgets.QLabel(text)
            lbl.setProperty("role", "mutedLabel")
            return lbl

        self.cd_tc_lbl = QtWidgets.QLabel("—")
        self.cd_tc_lbl.setProperty("role", "monoValue")
        self.cd_tc_lbl.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        info_form.addRow(_make_lbl("TC / Vergi:"), self.cd_tc_lbl)

        phone_row = QtWidgets.QHBoxLayout()
        phone_row.setSpacing(6)
        self.cd_phone_lbl = QtWidgets.QLabel("—")
        self.cd_phone_lbl.setProperty("role", "monoValue")
        self.cd_phone_lbl.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        phone_row.addWidget(self.cd_phone_lbl)

        self.cd_copy_phone_btn = QtWidgets.QToolButton()
        self.cd_copy_phone_btn.setIcon(get_icon("copy", color=self.tokens["accent"], size=14))
        self.cd_copy_phone_btn.setToolTip("Telefonu Kopyala")
        self.cd_copy_phone_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.cd_copy_phone_btn.clicked.connect(self._copy_customer_phone)
        phone_row.addWidget(self.cd_copy_phone_btn)

        self.cd_wa_quick_btn = QtWidgets.QToolButton()
        self.cd_wa_quick_btn.setIcon(get_icon("whatsapp", color=self.tokens["whatsapp"], size=14))
        self.cd_wa_quick_btn.setToolTip("WhatsApp Web'de Aç")
        self.cd_wa_quick_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.cd_wa_quick_btn.clicked.connect(self._open_customer_wa_quick)
        phone_row.addWidget(self.cd_wa_quick_btn)
        phone_row.addStretch()
        info_form.addRow(_make_lbl("Telefon:"), phone_row)

        self.cd_plate_lbl = QtWidgets.QLabel("—")
        self.cd_plate_lbl.setProperty("role", "plateTag")
        self.cd_plate_lbl.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        info_form.addRow(_make_lbl("Plaka:"), self.cd_plate_lbl)

        self.cd_ruhsat_lbl = QtWidgets.QLabel("—")
        self.cd_ruhsat_lbl.setProperty("role", "monoValue")
        self.cd_ruhsat_lbl.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        info_form.addRow(_make_lbl("Ruhsat Seri:"), self.cd_ruhsat_lbl)

        self.cd_address_lbl = QtWidgets.QLabel("—")
        self.cd_address_lbl.setWordWrap(True)
        info_form.addRow(_make_lbl("Adres:"), self.cd_address_lbl)

        self.cd_notes_lbl = QtWidgets.QLabel("—")
        self.cd_notes_lbl.setWordWrap(True)
        self.cd_notes_lbl.setProperty("role", "kpiSub")
        info_form.addRow(_make_lbl("Notlar:"), self.cd_notes_lbl)

        detail_lay.addLayout(info_form)

        # Hızlı Aksiyonlar
        btn_grid = QtWidgets.QGridLayout()
        btn_grid.setSpacing(6)
        btn_grid.setColumnStretch(0, 1)
        btn_grid.setColumnStretch(1, 1)

        btn_pol = QtWidgets.QPushButton(" Poliçe Ekle")
        btn_pol.setIcon(get_icon("plus", color="#ffffff", size=14))
        btn_pol.setObjectName("successBtn")
        btn_pol.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        btn_pol.clicked.connect(self.add_transaction)
        btn_grid.addWidget(btn_pol, 0, 0)

        btn_wa = QtWidgets.QPushButton(" WhatsApp")
        btn_wa.setIcon(get_icon("whatsapp", color="#ffffff", size=14))
        btn_wa.setObjectName("whatsappBtn")
        btn_wa.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        btn_wa.clicked.connect(self.open_whatsapp_dialog)
        btn_grid.addWidget(btn_wa, 0, 1)

        btn_add_pdf = QtWidgets.QPushButton(" PDF Yükle")
        btn_add_pdf.setIcon(get_icon("upload", color="#ffffff", size=14))
        btn_add_pdf.setObjectName("primaryBtn")
        btn_add_pdf.setToolTip("Müşteriye poliçe veya belge PDF'i ekle ve arşivle")
        btn_add_pdf.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        btn_add_pdf.clicked.connect(self.upload_pdf_for_selected_customer)
        btn_grid.addWidget(btn_add_pdf, 1, 0)

        btn_pdf = QtWidgets.QPushButton(" Ekstre PDF")
        btn_pdf.setIcon(get_icon("file_text", color=self.tokens["accent"], size=14))
        btn_pdf.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        btn_pdf.clicked.connect(self.export_to_pdf)
        btn_grid.addWidget(btn_pdf, 1, 1)

        detail_lay.addLayout(btn_grid)

        self.cd_bottom_seg = SegmentedControl([
            ("Poliçeler", "policies"),
            ("Hareketler", "txs"),
            ("PDF Arşivi (0)", "pdfs"),
        ])
        detail_lay.addWidget(self.cd_bottom_seg)

        self.cd_bottom_stack = QtWidgets.QStackedWidget()

        self.cd_policies_table = QtWidgets.QTableWidget(0, 3)
        self.cd_policies_table.setHorizontalHeaderLabels(["Araç / Poliçe", "Ödenen", "Kalan"])
        self.cd_policies_table.verticalHeader().setVisible(False)
        self.cd_policies_table.verticalHeader().setDefaultSectionSize(30)
        self.cd_policies_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.cd_policies_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.cd_policies_table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.cd_policies_table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.cd_policies_table.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.cd_policies_table.setMinimumHeight(125)
        self.cd_policies_table.setMaximumHeight(180)
        self.cd_policies_table.setToolTip("Tahsilat geçmişi için çift tıklayın; PDF menüsü için sağ tıklayın")
        self.cd_policies_table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.cd_policies_table.customContextMenuRequested.connect(self._show_cd_policy_context_menu)
        self.cd_policies_table.itemDoubleClicked.connect(self._on_cd_policy_double_clicked)
        self.cd_bottom_stack.addWidget(self.cd_policies_table)

        self.cd_recent_table = QtWidgets.QTableWidget(0, 3)
        self.cd_recent_table.setHorizontalHeaderLabels(["Tarih", "Tür", "Tutar"])
        self.cd_recent_table.verticalHeader().setVisible(False)
        self.cd_recent_table.verticalHeader().setDefaultSectionSize(30)
        self.cd_recent_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.cd_recent_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.cd_recent_table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.cd_recent_table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.cd_recent_table.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.cd_recent_table.setMinimumHeight(125)
        self.cd_recent_table.setMaximumHeight(180)
        self.cd_bottom_stack.addWidget(self.cd_recent_table)

        # Sayfa 2: Müşteriye Özel PDF Arşivi (Tek Tıkla Aç & Yönet)
        pdf_page = QtWidgets.QWidget()
        pdf_page.setObjectName("cardBody")
        pdf_lay = QtWidgets.QVBoxLayout(pdf_page)
        pdf_lay.setContentsMargins(0, 2, 0, 0)
        pdf_lay.setSpacing(6)

        pdf_toolbar = QtWidgets.QHBoxLayout()
        pdf_toolbar.setSpacing(6)
        self.cd_pdf_count_lbl = QtWidgets.QLabel("Kayıtlı belge yok")
        self.cd_pdf_count_lbl.setProperty("role", "kpiSub")
        pdf_toolbar.addWidget(self.cd_pdf_count_lbl, 1)

        self.cd_open_folder_btn = QtWidgets.QPushButton(" Klasör")
        self.cd_open_folder_btn.setIcon(get_icon("folder", color=self.tokens["accent"], size=13))
        self.cd_open_folder_btn.setToolTip("Müşterinin kişisel PDF arşiv klasörünü aç")
        self.cd_open_folder_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.cd_open_folder_btn.clicked.connect(self.open_selected_customer_archive_folder)
        pdf_toolbar.addWidget(self.cd_open_folder_btn)

        self.cd_add_pdf_btn = QtWidgets.QPushButton(" Ekle")
        self.cd_add_pdf_btn.setIcon(get_icon("plus", color="#ffffff", size=13))
        self.cd_add_pdf_btn.setObjectName("primaryBtn")
        self.cd_add_pdf_btn.setToolTip("Müşteri arşivine PDF belgesi ekle")
        self.cd_add_pdf_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.cd_add_pdf_btn.clicked.connect(self.upload_pdf_for_selected_customer)
        pdf_toolbar.addWidget(self.cd_add_pdf_btn)
        pdf_lay.addLayout(pdf_toolbar)

        self.cd_pdfs_table = QtWidgets.QTableWidget(0, 3)
        self.cd_pdfs_table.setHorizontalHeaderLabels(["Belge / Poliçe", "Tarih", "İşlem"])
        self.cd_pdfs_table.verticalHeader().setVisible(False)
        self.cd_pdfs_table.verticalHeader().setDefaultSectionSize(34)
        self.cd_pdfs_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.cd_pdfs_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.cd_pdfs_table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.cd_pdfs_table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.cd_pdfs_table.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.cd_pdfs_table.setMinimumHeight(125)
        self.cd_pdfs_table.setMaximumHeight(180)
        self.cd_pdfs_table.setToolTip("Açmak için çift tıklayın; yeniden adlandırma/silme için sağ tıklayın")
        self.cd_pdfs_table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.cd_pdfs_table.customContextMenuRequested.connect(self._show_cd_pdf_context_menu)
        self.cd_pdfs_table.itemDoubleClicked.connect(self._on_cd_pdf_double_clicked)
        pdf_lay.addWidget(self.cd_pdfs_table)

        self.cd_bottom_stack.addWidget(pdf_page)

        self.cd_bottom_seg.selection_changed.connect(
            lambda mode: self.cd_bottom_stack.setCurrentIndex({"policies": 0, "txs": 1, "pdfs": 2}.get(mode, 0))
        )
        detail_lay.addWidget(self.cd_bottom_stack)

        detail_scroll = QtWidgets.QScrollArea()
        detail_scroll.setObjectName("borderlessScroll")
        detail_scroll.setWidgetResizable(True)
        detail_scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        detail_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        detail_scroll.setWidget(detail_page)
        self.customer_detail_stack.addWidget(detail_scroll)
        self.customer_detail_stack.setCurrentIndex(0)
        return card

    def _on_cd_policy_double_clicked(self, item):
        if not item:
            return
        row_item = self.cd_policies_table.item(item.row(), 0)
        if row_item:
            pid = row_item.data(QtCore.Qt.ItemDataRole.UserRole)
            if pid and hasattr(self, "_open_installments_for_tx"):
                self._open_installments_for_tx(int(pid))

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
        notes = cust[6] or "—"
        debt = round(float(cust[7] or 0), 2)
        plate = cust[8] or "—"
        ruhsat = cust[9] or "—" if len(cust) > 9 else "—"

        self.cd_name_lbl.setText(name)
        self.cd_tc_lbl.setText(tc)
        self.cd_phone_lbl.setText(phone)
        self.cd_plate_lbl.setText(plate)
        self.cd_ruhsat_lbl.setText(ruhsat)
        self.cd_address_lbl.setText(address)
        self.cd_notes_lbl.setText(notes)

        if debt > 0:
            self.cd_debt_badge.setText(f"Borç: {format_currency(debt)}")
            tone = "danger"
        elif debt < 0:
            self.cd_debt_badge.setText(f"Avans: {format_currency(abs(debt))}")
            tone = "success"
        else:
            self.cd_debt_badge.setText("Bakiye: ₺ 0,00 (Kapalı)")
            tone = "info"

        self.cd_debt_badge.setProperty("badgeTone", tone)
        self.cd_debt_badge.style().unpolish(self.cd_debt_badge)
        self.cd_debt_badge.style().polish(self.cd_debt_badge)

        txs = self.db.get_transactions(cust_id)
        mono_font = get_mono_font(8, bold=True)

        # Sayfa 0: Poliçe & Araç Bazlı Ödeme Durumu
        tx_doc_map = self.db.get_transaction_document_map(cust_id)
        if hasattr(self, "cd_policies_table"):
            policies = self.db.get_customer_policies_with_payment_status(cust_id)
            self.cd_policies_table.setRowCount(0)
            for pol in policies:
                row = self.cd_policies_table.rowCount()
                self.cd_policies_table.insertRow(row)
                has_pdf = pol['id'] in tx_doc_map
                pol_title = f"[{pol['plate_no']}] {pol['policy_type']}" if pol['plate_no'] else pol['policy_type']
                if has_pdf:
                    pol_title = f"{pol_title} [PDF]"
                title_item = QtWidgets.QTableWidgetItem(pol_title)
                title_item.setData(QtCore.Qt.ItemDataRole.UserRole, pol['id'])
                pdf_tip = f"\nKayıtlı PDF: {tx_doc_map[pol['id']]['file_name']}" if has_pdf else "\nPDF eklemek için sağ tıklayın"
                title_item.setToolTip(
                    f"{pol['insurance_company'] or '—'} • No: {pol['policy_no'] or '—'}\n"
                    f"Toplam: {format_currency(pol['amount'])} • Tahsilat Sayısı: {pol['payment_count']}"
                    f"{pdf_tip}\nTahsilat geçmişini açmak için çift tıklayın"
                )
                self.cd_policies_table.setItem(row, 0, title_item)

                paid_item = QtWidgets.QTableWidgetItem(format_currency(pol['paid_amount']))
                paid_item.setFont(mono_font)
                paid_item.setForeground(QtGui.QColor(self.tokens["success"]))
                paid_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
                self.cd_policies_table.setItem(row, 1, paid_item)

                rem_val = pol['remaining_amount']
                rem_txt = format_currency(rem_val) if rem_val > 0.005 else "Ödendi"
                rem_item = QtWidgets.QTableWidgetItem(rem_txt)
                rem_item.setFont(mono_font)
                rem_item.setForeground(QtGui.QColor(self.tokens["danger"] if rem_val > 0.005 else self.tokens["success"]))
                rem_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
                self.cd_policies_table.setItem(row, 2, rem_item)

        self.cd_recent_table.setRowCount(0)
        for tx in txs[:5]:
            row = self.cd_recent_table.rowCount()
            self.cd_recent_table.insertRow(row)
            d_str = tx[5][:10] if tx[5] else ""
            is_inc = tx[3] == 'income'
            desc = tx[6] or tx[2] or ("Tahsilat" if is_inc else "Poliçe")
            amt = float(tx[1])

            d_item = QtWidgets.QTableWidgetItem(d_str)
            d_item.setFont(get_mono_font(8, bold=False))
            self.cd_recent_table.setItem(row, 0, d_item)
            self.cd_recent_table.setItem(row, 1, QtWidgets.QTableWidgetItem(desc))

            amt_item = QtWidgets.QTableWidgetItem(f"{'+ ' if is_inc else '- '}{format_currency(amt)}")
            amt_item.setForeground(QtGui.QColor(self.tokens["success"] if is_inc else self.tokens["danger"]))
            amt_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
            amt_item.setFont(mono_font)
            self.cd_recent_table.setItem(row, 2, amt_item)

        # Sayfa 2: Kişiye Özel PDF Arşivi
        docs = self.db.list_customer_documents(cust_id)
        if hasattr(self, "cd_bottom_seg"):
            self.cd_bottom_seg.set_item_label("pdfs", f"PDF Arşivi ({len(docs)})")
        if hasattr(self, "cd_pdf_count_lbl"):
            self.cd_pdf_count_lbl.setText(
                f"{len(docs)} kayıtlı belge" if docs else "Henüz arşivlenmiş PDF yok"
            )
        if hasattr(self, "cd_pdfs_table"):
            self.cd_pdfs_table.setRowCount(0)
            for doc in docs:
                row = self.cd_pdfs_table.rowCount()
                self.cd_pdfs_table.insertRow(row)
                title_item = QtWidgets.QTableWidgetItem(doc["title"])
                title_item.setData(QtCore.Qt.ItemDataRole.UserRole, doc["id"])
                size_kb = max(1, round(doc["file_size"] / 1024)) if doc["file_size"] else 0
                status_tip = "Arşivde hazır" if doc["exists"] else "Dosya diskte bulunamadı"
                title_item.setToolTip(
                    f"Dosya: {doc['file_name']}\nTür: {doc['doc_type']}\n"
                    f"Boyut: {size_kb} KB • {status_tip}\nAçmak için çift tıklayın"
                )
                self.cd_pdfs_table.setItem(row, 0, title_item)

                d_str = doc["created_at"][:10] if doc["created_at"] else ""
                date_item = QtWidgets.QTableWidgetItem(d_str)
                date_item.setFont(get_mono_font(8, bold=False))
                date_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                self.cd_pdfs_table.setItem(row, 1, date_item)

                act_w = QtWidgets.QWidget()
                act_w.setObjectName("actionCell")
                act_lay = QtWidgets.QHBoxLayout(act_w)
                act_lay.setContentsMargins(4, 2, 4, 2)
                act_lay.setSpacing(4)
                act_lay.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)

                open_btn = QtWidgets.QPushButton(" Aç")
                open_btn.setIcon(get_icon("external_link", color=self.tokens["accent"], size=12))
                open_btn.setObjectName("tableEditBtn")
                open_btn.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
                open_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
                open_btn.setToolTip(f"Aç: {doc['file_name']}")
                open_btn.clicked.connect(lambda _, did=doc["id"]: self._open_customer_doc_by_id(did))
                act_lay.addWidget(open_btn)

                del_btn = QtWidgets.QPushButton("")
                del_btn.setIcon(get_icon("trash", color=self.tokens["danger"], size=12))
                del_btn.setObjectName("tableDelBtn")
                del_btn.setProperty("iconOnly", True)
                del_btn.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
                del_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
                del_btn.setToolTip("Arşivden Sil")
                del_btn.clicked.connect(lambda _, did=doc["id"]: self._delete_customer_doc_by_id(did))
                act_lay.addWidget(del_btn)
                self.cd_pdfs_table.setCellWidget(row, 2, act_w)

        self.customer_detail_stack.setCurrentIndex(1)

    def _open_customer_doc_by_id(self, doc_id: int):
        doc = self.db.get_customer_document(doc_id)
        if not doc:
            return
        abs_p = doc.get("abs_path") or ""
        if abs_p and os.path.isfile(abs_p):
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(abs_p))
        else:
            QMessageBox.warning(
                self, "Dosya Bulunamadı",
                f"Arşivlenmiş PDF dosyası diskte bulunamadı:\n{doc.get('file_name', '')}"
            )

    def _reveal_customer_doc_by_id(self, doc_id: int):
        doc = self.db.get_customer_document(doc_id)
        if not doc:
            return
        folder = os.path.dirname(doc.get("abs_path") or "") or self.db.get_customer_archive_folder(doc["customer_id"], create=True)
        if os.path.isdir(folder):
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(folder))

    def _rename_customer_doc_by_id(self, doc_id: int):
        doc = self.db.get_customer_document(doc_id)
        if not doc:
            return
        new_title, ok = QInputDialog.getText(
            self, "Belge Başlığını Yeniden Adlandır", "Belge / Poliçe Başlığı:",
            text=doc.get("title") or ""
        )
        if ok and new_title.strip():
            self.db.update_customer_document_title(doc_id, new_title.strip())
            self._update_customer_detail_card(doc["customer_id"])
            self.toast.show("Belge başlığı güncellendi.", toast_type="success")

    def _delete_customer_doc_by_id(self, doc_id: int):
        doc = self.db.get_customer_document(doc_id)
        if not doc:
            return
        reply = QMessageBox.question(
            self, "Arşivden PDF Sil",
            f"'{doc.get('title', '')}' belgesi müşterinin PDF arşivinden kalıcı olarak silinsin mi?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            cid = doc["customer_id"]
            self.db.delete_customer_document(doc_id, delete_file=True)
            self._update_customer_detail_card(cid)
            if hasattr(self, "_reload_current_view"):
                self._reload_current_view()
            self.toast.show("PDF müşteri arşivinden silindi.", toast_type="warning")

    def _on_cd_pdf_double_clicked(self, item):
        if not item:
            return
        row_item = self.cd_pdfs_table.item(item.row(), 0)
        if row_item:
            did = row_item.data(QtCore.Qt.ItemDataRole.UserRole)
            if did:
                self._open_customer_doc_by_id(int(did))

    def _show_cd_pdf_context_menu(self, pos):
        item = self.cd_pdfs_table.itemAt(pos)
        if not item:
            return
        self.cd_pdfs_table.selectRow(item.row())
        row_item = self.cd_pdfs_table.item(item.row(), 0)
        if not row_item:
            return
        did = row_item.data(QtCore.Qt.ItemDataRole.UserRole)
        if not did:
            return
        did = int(did)
        menu = QtWidgets.QMenu(self)
        a_open = menu.addAction(get_icon("external_link", color=self.tokens["accent"], size=14), "PDF'i Aç")
        a_open.triggered.connect(lambda: self._open_customer_doc_by_id(did))
        a_dir = menu.addAction(get_icon("folder", color=self.tokens["accent"], size=14), "Klasörde Göster")
        a_dir.triggered.connect(lambda: self._reveal_customer_doc_by_id(did))
        a_ren = menu.addAction(get_icon("edit", color=self.tokens["accent"], size=14), "Başlığı Yeniden Adlandır")
        a_ren.triggered.connect(lambda: self._rename_customer_doc_by_id(did))
        menu.addSeparator()
        a_del = menu.addAction(get_icon("trash", color=self.tokens["danger"], size=14), "Arşivden Sil")
        a_del.triggered.connect(lambda: self._delete_customer_doc_by_id(did))
        menu.exec(self.cd_pdfs_table.viewport().mapToGlobal(pos))

    def _show_cd_policy_context_menu(self, pos):
        item = self.cd_policies_table.itemAt(pos)
        if not item:
            return
        self.cd_policies_table.selectRow(item.row())
        row_item = self.cd_policies_table.item(item.row(), 0)
        if not row_item:
            return
        pid = row_item.data(QtCore.Qt.ItemDataRole.UserRole)
        if not pid:
            return
        pid = int(pid)
        doc = self.db.get_document_for_transaction(pid)
        menu = QtWidgets.QMenu(self)
        if doc:
            a_open = menu.addAction(get_icon("external_link", color=self.tokens["accent"], size=14), "Kayıtlı Poliçe PDF'ini Aç")
            a_open.triggered.connect(lambda: self._open_customer_doc_by_id(doc["id"]))
        a_attach = menu.addAction(
            get_icon("paperclip", color=self.tokens["primary"], size=14),
            "Poliçe PDF'i Değiştir" if doc else "Poliçeye PDF Ekle",
        )
        a_attach.triggered.connect(lambda: self.attach_pdf_to_transaction(pid))
        if hasattr(self, "_open_installments_for_tx"):
            a_inst = menu.addAction(get_icon("wallet", color=self.tokens["success"], size=14), "Tahsilat Geçmişi & Taksitler")
            a_inst.triggered.connect(lambda: self._open_installments_for_tx(pid))
        menu.exec(self.cd_policies_table.viewport().mapToGlobal(pos))

    def attach_pdf_to_transaction(self, tx_id: int):
        row = self.db.conn.execute(
            "SELECT customer_id, transaction_type, policy_type, policy_no, plate_no FROM transactions WHERE id = ?",
            (int(tx_id),),
        ).fetchone()
        if not row:
            return
        cust_id, tx_type, p_type, p_no, plate_no = row
        file_path, _ = QFileDialog.getOpenFileName(
            self, "İşleme Bağlanacak PDF Belgesini Seç", "",
            "PDF Belgeleri (*.pdf);;Tüm Dosyalar (*)"
        )
        if not file_path:
            return
        doc_type = "Poliçe PDF" if tx_type == "expense" else "Tahsilat Makbuzu"
        self.db.add_customer_document(
            customer_id=cust_id,
            src_file_path=file_path,
            doc_type=doc_type,
            transaction_id=int(tx_id),
            plate_no=plate_no or "",
            policy_type=p_type or "",
            policy_no=p_no or "",
        )
        self._update_customer_detail_card(cust_id)
        if hasattr(self, "_reload_current_view"):
            self._reload_current_view()
        self.toast.show("PDF belge arşivine kaydedildi ve poliçeye bağlandı.", toast_type="success")

    def open_selected_customer_archive_folder(self, customer_id=None):
        cid = customer_id or self.get_selected_id() or self.current_customer_id
        if not cid:
            QMessageBox.information(self, "Müşteri Seçilmedi", "Lütfen bir müşteri seçin.")
            return
        folder = self.db.get_customer_archive_folder(cid, create=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(folder))

    def upload_pdf_for_selected_customer(self, customer_id=None):
        cid = customer_id or self.get_selected_id() or self.current_customer_id
        if not cid:
            QMessageBox.information(self, "Müşteri Seçilmedi", "Lütfen PDF eklenecek müşteriyi seçin.")
            return
        file_paths, _ = QFileDialog.getOpenFileNames(
            self, "Müşteriye Kaydedilecek PDF Dosyalarını Seç", "",
            "PDF Belgeleri (*.pdf);;Tüm Dosyalar (*)"
        )
        if not file_paths:
            return

        if len(file_paths) == 1:
            fp = file_paths[0]
            msg = QMessageBox(self)
            msg.setWindowTitle("PDF Nasıl Kaydedilsin?")
            msg.setIcon(QMessageBox.Icon.Question)
            msg.setText(f"<b>{os.path.basename(fp)}</b> seçildi.")
            msg.setInformativeText(
                "Bu PDF'i hem poliçe kaydı açarak carî hesaba işlemek mi, yoksa yalnızca müşterinin PDF arşivine kaydetmek mi istersiniz?"
            )
            btn_policy = msg.addButton("Poliçe Olarak İşle & Arşivle", QMessageBox.ButtonRole.AcceptRole)
            btn_archive = msg.addButton("Sadece PDF Arşivine Kaydet", QMessageBox.ButtonRole.ActionRole)
            msg.addButton("Vazgeç", QMessageBox.ButtonRole.RejectRole)
            msg.exec()
            clicked = msg.clickedButton()
            if clicked == btn_policy:
                cust = self.db.get_customer(cid)
                default_plate = cust[8] if (cust and len(cust) > 8) else ""
                default_ruhsat = cust[9] if (cust and len(cust) > 9) else ""
                dlg = TransactionDialog(
                    self, cid, default_plate=default_plate, default_ruhsat=default_ruhsat,
                    initial_pdf_path=fp, show_scan_popup=False,
                )
                if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                    data = dlg.get_data()
                    self.db.add_transaction(cid, **data)
                    self.reload_table()
                    self._reload_current_view()
                    self.load_renewals()
                    self.load_report_data()
                    self.load_dashboard_data()
                    self.update_notification_badge()
                    self.toast.show("Poliçe kesildi ve PDF müşteriye arşivlendi.", toast_type="success")
                return
            elif clicked != btn_archive:
                return

        saved = 0
        for fp in file_paths:
            if not os.path.isfile(fp):
                continue
            parsed = parse_policy_pdf(fp) if fp.lower().endswith(".pdf") else {}
            p_plate = parsed.get("plate_no", "") if parsed.get("success") else ""
            p_type = parsed.get("policy_type", "") if parsed.get("success") else ""
            p_no = parsed.get("policy_no", "") if parsed.get("success") else ""
            self.db.add_customer_document(
                customer_id=cid,
                src_file_path=fp,
                doc_type="Poliçe PDF" if (p_type or p_no) else "Müşteri Belgesi",
                plate_no=p_plate,
                policy_type=p_type,
                policy_no=p_no,
            )
            saved += 1

        if saved > 0:
            self._update_customer_detail_card(cid)
            if hasattr(self, "cd_bottom_seg"):
                self.cd_bottom_seg.set_current_data("pdfs", emit=True)
            self.toast.show(f"{saved} adet PDF müşterinin arşivine kaydedildi.", toast_type="success")

    def _copy_customer_phone(self):
        phone = self.cd_phone_lbl.text().strip()
        if phone and phone != "—":
            QtWidgets.QApplication.clipboard().setText(phone)
            self.statusbar.showMessage(f"Telefon kopyalandı: {phone}", 4000)
            self.toast.show(f"Telefon kopyalandı: {phone}", toast_type="success")
        else:
            self.toast.show("Kopyalanacak geçerli bir telefon bulunamadı.", toast_type="warning")

    def _open_customer_wa_quick(self):
        phone = self.cd_phone_lbl.text().strip()
        cleaned = clean_phone_for_whatsapp(phone)
        if cleaned:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(f"https://web.whatsapp.com/send?phone={cleaned}"))
            self.toast.show("WhatsApp Web açılıyor...", toast_type="info")
        else:
            self.toast.show("Geçerli bir telefon numarası bulunamadı.", toast_type="warning")

    def _show_customer_context_menu(self, pos):
        item = self.table.itemAt(pos)
        if not item:
            return
        self.table.selectRow(item.row())
        cust_id = self.get_selected_id()
        if not cust_id:
            return

        menu = QtWidgets.QMenu(self)
        a_edit = menu.addAction(get_icon("edit", color=self.tokens["accent"], size=14), "Müşteri Bilgilerini Düzenle")
        a_edit.triggered.connect(self.edit_customer)
        a_tx = menu.addAction(get_icon("plus", color=self.tokens["success"], size=14), "Poliçe / Tahsilat Ekle")
        a_tx.triggered.connect(self.add_transaction)
        a_add_pdf = menu.addAction(get_icon("upload", color=self.tokens["primary"], size=14), "Müşteriye PDF Ekle / Arşivle")
        a_add_pdf.triggered.connect(lambda: self.upload_pdf_for_selected_customer(cust_id))
        a_open_dir = menu.addAction(get_icon("folder", color=self.tokens["accent"], size=14), "PDF Arşiv Klasörünü Aç")
        a_open_dir.triggered.connect(lambda: self.open_selected_customer_archive_folder(cust_id))
        a_wa = menu.addAction(get_icon("whatsapp", color=self.tokens["whatsapp"], size=14), "WhatsApp Mesajı Gönder")
        a_wa.triggered.connect(self.open_whatsapp_dialog)
        a_pdf = menu.addAction(get_icon("file_text", color=self.tokens["accent"], size=14), "Müşteri Ekstresi (PDF)")
        a_pdf.triggered.connect(self.export_to_pdf)
        menu.addSeparator()
        a_del = menu.addAction(get_icon("trash", color=self.tokens["danger"], size=14), "Müşteriyi Sil")
        a_del.triggered.connect(self.delete_customer)
        menu.exec(self.table.viewport().mapToGlobal(pos))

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
            self.transaction_btn.setEnabled(False)
            self.wa_customer_btn.setEnabled(False)
            self._update_customer_detail_card(None)

    def reload_table(self):
        ft = self.search.text().strip()
        rows = self.db.list_customers(ft if ft else None)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)

        mono_bold = get_mono_font(9, bold=True)
        mono_reg = get_mono_font(9, bold=False)
        red_color = QtGui.QColor(self.tokens["danger"])
        green_color = QtGui.QColor(self.tokens["success"])
        muted_color = QtGui.QColor(self.tokens["text_muted"])

        for r in rows:
            row = self.table.rowCount()
            self.table.insertRow(row)
            full_name = f"{r[1] or ''} {r[2] or ''}".strip()
            mapping = [
                (0, str(r[0])),
                (1, full_name),
                (2, r[8] or "—"),
                (3, r[4] or "—"),
                (4, r[3] or "—"),
                (5, (r[9] or "—") if len(r) > 9 else "—"),
            ]
            for col, val in mapping:
                item = NumericTableWidgetItem(val, raw_value=r[0]) if col == 0 else QtWidgets.QTableWidgetItem(val)
                if col in (2, 5):
                    item.setFont(mono_bold)
                    item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                elif col in (3, 4):
                    item.setFont(mono_reg)
                self.table.setItem(row, col, item)

            debt_val = round(float(r[7]), 2) if r[7] else 0.0
            if debt_val > 0:
                display_debt = f"{format_currency(debt_val)} (Borç)"
                color = red_color
            elif debt_val < 0:
                display_debt = f"{format_currency(abs(debt_val))} (Avans)"
                color = green_color
            else:
                display_debt = "₺ 0,00"
                color = muted_color

            d_item = NumericTableWidgetItem(display_debt, raw_value=debt_val)
            d_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
            d_item.setFont(mono_bold)
            d_item.setForeground(color)
            self.table.setItem(row, 6, d_item)

        self.table.setSortingEnabled(True)

        if hasattr(self, "cust_table_stack"):
            if rows:
                self.cust_table_stack.setCurrentIndex(0)
            else:
                if ft:
                    self.cust_empty_state.set_message(
                        title="Eşleşen Müşteri Bulunamadı",
                        description=f"'{ft}' arama terimi için eşleşen müşteri bulunamadı.",
                        action_visible=False,
                    )
                else:
                    self.cust_empty_state.set_message(
                        title="Henüz Müşteri Kaydı Yok",
                        description="Yeni müşteri ekleyerek poliçe kesimi, cari bakiye ve vade takibine başlayabilirsiniz.",
                        action_visible=True,
                    )
                self.cust_table_stack.setCurrentIndex(1)

        summary = self.db.get_debt_summary()
        self.total_label.setText(
            f"Alacak: {format_currency(summary['receivable'])}   |   "
            f"Avans: {format_currency(summary['prepaid'])}   |   "
            f"Net Kasa: {format_currency(summary['net'])}"
        )
        self._update_customer_detail_card(self.get_selected_id())

    def get_selected_id(self):
        sel = self.table.selectedItems()
        if not sel:
            return None
        try:
            return int(self.table.item(sel[0].row(), 0).text())
        except (ValueError, AttributeError):
            return None

    def select_customer_in_table(self, cust_id):
        if not cust_id:
            return
        self.tabs.setCurrentIndex(1)
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item and item.text() == str(cust_id):
                self.table.selectRow(row)
                self.table.scrollToItem(item)
                break

    def add_customer(self):
        dlg = CustomerDialog(self)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            try:
                self.db.add_customer(**data)
                self.reload_table()
                self.refresh_customer_combo()
                self._reload_current_view()
                self.load_dashboard_data()
                self.toast.show("Yeni müşteri başarıyla kaydedildi.", toast_type="success")
            except sqlite3.IntegrityError:
                QMessageBox.warning(self, "Kayıt Mevcut", "Bu TC kimlik no veya telefon numarası başka bir müşteride kayıtlı.")
            except sqlite3.Error as exc:
                QMessageBox.warning(self, "Veritabanı Hatası", f"Müşteri eklenirken hata oluştu:\n{exc}")

    def edit_customer(self):
        cid = self.get_selected_id()
        if cid is None:
            QMessageBox.information(self, "Müşteri Seçilmedi", "Lütfen düzenlemek için tablodan bir müşteri seçin.")
            return
        r = self.db.get_customer(cid)
        if not r:
            return
        cust = {
            'first_name': r[1], 'last_name': r[2], 'tc_no': r[3],
            'phone': r[4], 'address': r[5], 'notes': r[6], 'debt': r[7],
            'plate_no': r[8] if len(r) > 8 else '',
            'ruhsat_no': r[9] if len(r) > 9 else '',
        }
        dlg = CustomerDialog(self, customer=cust)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            try:
                self.db.update_customer(cid, **data)
                self.reload_table()
                self.refresh_customer_combo()
                self._reload_current_view()
                self.load_dashboard_data()
                self.toast.show("Müşteri bilgileri güncellendi.", toast_type="success")
            except sqlite3.IntegrityError:
                QMessageBox.warning(self, "Kayıt Mevcut", "Bu TC kimlik no veya telefon numarası başka bir müşteride kayıtlı.")
            except sqlite3.Error as exc:
                QMessageBox.warning(self, "Veritabanı Hatası", f"Müşteri güncellenirken hata oluştu:\n{exc}")

    def delete_customer(self):
        cid = self.get_selected_id()
        if cid is None:
            QMessageBox.information(self, "Müşteri Seçilmedi", "Lütfen silmek için tablodan bir müşteri seçin.")
            return
        reply = QMessageBox.question(
            self, "Silme Onayı",
            "Seçili müşteriyi ve ilişkili tüm poliçe/işlem kayıtlarını silmek istiyor musunuz?\n\nBu işlem geri alınamaz.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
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
                self.update_notification_badge()
                self.toast.show("Müşteri kaydı silindi.", toast_type="warning")
            except sqlite3.Error as exc:
                QMessageBox.warning(self, "Hata", f"Müşteri silinirken hata oluştu:\n{exc}")

    def open_whatsapp_dialog(self, customer_id=None):
        cid = customer_id or self.current_customer_id or self.get_selected_id()
        if not cid:
            QMessageBox.information(self, "Müşteri Seçilmedi", "Lütfen listeden bir müşteri seçin.")
            return
        cust = self.db.get_customer(cid)
        if not cust:
            return
        c_name = f"{cust[1]} {cust[2]}"
        phone = cust[4] or ""
        debt = round(float(cust[7] or 0), 2)
        has_debt = debt > 0.005
        debt_str = format_currency(debt) if has_debt else "₺ 0,00"
        plate = cust[8] or ""

        dlg = WhatsAppDialog(
            self, customer_name=c_name, phone=phone, debt_str=debt_str, plate=plate, has_debt=has_debt
        )
        dlg.exec()
