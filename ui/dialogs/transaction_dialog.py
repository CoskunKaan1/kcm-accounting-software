import html as html_lib
import os
from datetime import datetime
from PyQt6 import QtWidgets, QtGui, QtCore
from PyQt6.QtWidgets import QMessageBox, QFileDialog
from constants import (
    INSURANCE_COMPANIES,
    POLICY_TYPES,
    PAYMENT_TYPES,
    SUPPORTED_CURRENCIES,
    normalize_payment_type,
)
from utils.formatting import format_currency
from utils.policy_pdf_parser import parse_policy_pdf
from utils.qr_scanner import read_qr_from_image, parse_ruhsat_qr
from ui.icons import get_icon, get_pixmap
from ui.theme import get_tokens
from ui.widgets import SectionCard, SegmentedControl, ResponsiveToolbar, is_animation_enabled, fade_in_widget


class TransactionDialog(QtWidgets.QDialog):
    def __init__(
        self,
        parent=None,
        customer_id=None,
        transaction=None,
        default_plate="",
        default_ruhsat="",
        initial_mode: str = None,
        preselected_policy_id: int = None,
        initial_pdf_path: str = None,
        show_scan_popup: bool = False,
        allow_customer_selection: bool = False,
        matched_info: str = "",
        parsed_pdf_data: dict = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Poliçe / İşlem Düzenle" if transaction else "Yeni Poliçe / İşlem Ekle")
        self.setAcceptDrops(True)
        self.customer_id = customer_id if customer_id is not None else (transaction.get('customer_id') if transaction else None)
        self.transaction = transaction
        self.db = getattr(parent, 'db', None)
        self.selected_pdf_path = None
        self.existing_doc = None
        self.allow_customer_selection = bool(allow_customer_selection or (self.customer_id is None and transaction is None))
        self.last_parsed_pdf = dict(parsed_pdf_data) if parsed_pdf_data else {}
        self.archive_only_mode = False
        self.routed_to_external = False
        self.newly_created_customer = False
        self._suppress_rate_lookup = False
        self._suppress_auto_fill = False
        self._policy_map = {}
        self._height_anim = None
        self.setMinimumWidth(680)
        self.setMinimumHeight(420)
        self.resize(760, 680 if self.allow_customer_selection else 640)

        is_dark = getattr(parent, 'is_dark_mode', False) if parent else False
        tokens = get_tokens(is_dark)

        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(16, 14, 16, 14)
        main_layout.setSpacing(12)

        # Üst Segmentli Mod Anahtarı ([ Poliçe Kesimi (Borç) | Tahsilat / Ödeme Al ])
        self.mode_segment = SegmentedControl([
            ("Poliçe Kesimi (Borç Yaz)", "expense"),
            ("Tahsilat / Ödeme Al", "income"),
        ])
        self.mode_segment.selection_changed.connect(self._on_segment_changed)
        main_layout.addWidget(self.mode_segment)

        # Geriye dönük uyumluluk için gizli type_combo senkronu
        self.type_combo = QtWidgets.QComboBox()
        self.type_combo.addItem("Poliçe Kesimi (Müşteriye Borç Yaz)", "expense")
        self.type_combo.addItem("Tahsilat / Ödeme Alma (Alacak)", "income")
        self.type_combo.setVisible(False)
        self.type_combo.currentIndexChanged.connect(self._on_type_combo_changed)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content_widget = QtWidgets.QWidget()
        content_widget.setObjectName("scrollContent")
        content_layout = QtWidgets.QVBoxLayout(content_widget)
        content_layout.setContentsMargins(0, 0, 6, 0)
        content_layout.setSpacing(10)

        # Müşteri Seçim Kartı (PDF sürüklendiğinde veya müşteri seçilmeden açıldığında görünür)
        self.customer_select_card = SectionCard(
            "Hedef Müşteri Kartı",
            "Poliçenin ve arşivlenecek PDF'in kaydedileceği kayıtlı müşteriyi seçin veya yeni müşteri oluşturun.",
        )
        cust_sel_row = QtWidgets.QHBoxLayout()
        cust_sel_row.setSpacing(8)
        self.customer_selector_combo = QtWidgets.QComboBox()
        self.customer_selector_combo.setEditable(True)
        self.customer_selector_combo.setInsertPolicy(QtWidgets.QComboBox.InsertPolicy.NoInsert)
        if self.customer_selector_combo.lineEdit():
            self.customer_selector_combo.lineEdit().setPlaceholderText("Müşteri adı veya plaka yazarak arayın...")
            self.customer_selector_combo.lineEdit().setClearButtonEnabled(True)
        cs_comp = QtWidgets.QCompleter(self.customer_selector_combo.model(), self.customer_selector_combo)
        cs_comp.setCaseSensitivity(QtCore.Qt.CaseSensitivity.CaseInsensitive)
        cs_comp.setFilterMode(QtCore.Qt.MatchFlag.MatchContains)
        cs_comp.setCompletionMode(QtWidgets.QCompleter.CompletionMode.PopupCompletion)
        cs_comp.activated[str].connect(self._on_cust_completer_activated)
        self.customer_selector_combo.setCompleter(cs_comp)
        self.customer_selector_combo.currentIndexChanged.connect(self._on_customer_selector_changed)
        cust_sel_row.addWidget(self.customer_selector_combo, 1)

        self.new_customer_inline_btn = QtWidgets.QPushButton(" Yeni Müşteri")
        self.new_customer_inline_btn.setIcon(get_icon("plus", color="#ffffff", size=14))
        self.new_customer_inline_btn.setObjectName("primaryBtn")
        self.new_customer_inline_btn.setAutoDefault(False)
        self.new_customer_inline_btn.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
        self.new_customer_inline_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.new_customer_inline_btn.clicked.connect(self._create_inline_customer_from_pdf)
        cust_sel_row.addWidget(self.new_customer_inline_btn)
        self.customer_select_card.addLayout(cust_sel_row)

        self.customer_match_lbl = QtWidgets.QLabel(matched_info or "")
        self.customer_match_lbl.setProperty("role", "infoBannerText")
        self.customer_match_lbl.setWordWrap(True)
        self.customer_match_lbl.setVisible(bool(matched_info))
        self.customer_select_card.addWidget(self.customer_match_lbl)

        self.customer_select_card.setVisible(self.allow_customer_selection)
        content_layout.addWidget(self.customer_select_card)
        self._populate_customer_selector(preselect_id=self.customer_id)

        # Poliçe PDF Ekleme & Arşivleme Kartı (Sürükle-bırak ve otomatik doldurma)
        self.pdf_box = QtWidgets.QFrame()
        self.pdf_box.setObjectName("dropZoneCard")
        pdf_layout = QtWidgets.QVBoxLayout(self.pdf_box)
        pdf_layout.setContentsMargins(12, 10, 12, 10)
        pdf_layout.setSpacing(6)

        pdf_top_row = QtWidgets.QHBoxLayout()
        pdf_icon_lbl = QtWidgets.QLabel()
        pdf_icon_lbl.setPixmap(get_pixmap("paperclip", color=tokens["accent"], size=22))

        pdf_text_layout = QtWidgets.QVBoxLayout()
        pdf_text_layout.setSpacing(2)
        self.pdf_box_title = QtWidgets.QLabel("Poliçe PDF'inden Otomatik Doldur & Müşteriye Arşivle")
        self.pdf_box_title.setProperty("role", "sectionTitle")
        self.pdf_box_sub = QtWidgets.QLabel(
            "PDF dosyasını seçin veya pencereye sürükleyin; form otomatik dolar ve PDF müşterinin kişisel arşivine kopyalanır."
        )
        self.pdf_box_sub.setProperty("role", "kpiSub")
        self.pdf_box_sub.setWordWrap(True)
        pdf_text_layout.addWidget(self.pdf_box_title)
        pdf_text_layout.addWidget(self.pdf_box_sub)

        self.pdf_open_btn = QtWidgets.QPushButton(" Aç")
        self.pdf_open_btn.setIcon(get_icon("external_link", color=tokens["accent"], size=14))
        self.pdf_open_btn.setAutoDefault(False)
        self.pdf_open_btn.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
        self.pdf_open_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.pdf_open_btn.setVisible(False)
        self.pdf_open_btn.clicked.connect(self._open_attached_pdf)

        self.pdf_clear_btn = QtWidgets.QPushButton(" Kaldır")
        self.pdf_clear_btn.setIcon(get_icon("x", color=tokens["danger"], size=13))
        self.pdf_clear_btn.setAutoDefault(False)
        self.pdf_clear_btn.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
        self.pdf_clear_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.pdf_clear_btn.setVisible(False)
        self.pdf_clear_btn.clicked.connect(self._clear_attached_pdf)

        self.pdf_select_btn = QtWidgets.QPushButton(" PDF Seç")
        self.pdf_select_btn.setIcon(get_icon("upload", color="#ffffff", size=15))
        self.pdf_select_btn.setObjectName("primaryBtn")
        self.pdf_select_btn.setAutoDefault(False)
        self.pdf_select_btn.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
        self.pdf_select_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.pdf_select_btn.clicked.connect(self._select_policy_pdf)

        pdf_top_row.addWidget(pdf_icon_lbl)
        pdf_top_row.addLayout(pdf_text_layout, 1)
        pdf_top_row.addWidget(self.pdf_open_btn)
        pdf_top_row.addWidget(self.pdf_clear_btn)
        pdf_top_row.addWidget(self.pdf_select_btn)
        pdf_layout.addLayout(pdf_top_row)

        self.pdf_status_lbl = QtWidgets.QLabel("")
        self.pdf_status_lbl.setProperty("role", "infoBannerText")
        self.pdf_status_lbl.setVisible(False)
        pdf_layout.addWidget(self.pdf_status_lbl)
        content_layout.addWidget(self.pdf_box)

        # Ruhsat QR Kartı (Yalnız Poliçe Kesimi modunda görünür)
        self.qr_box = QtWidgets.QFrame()
        self.qr_box.setObjectName("dropZoneCard")
        qr_layout = QtWidgets.QVBoxLayout(self.qr_box)
        qr_layout.setContentsMargins(12, 10, 12, 10)
        qr_layout.setSpacing(6)

        qr_top_row = QtWidgets.QHBoxLayout()
        qr_icon_lbl = QtWidgets.QLabel()
        qr_icon_lbl.setPixmap(get_pixmap("camera", color=tokens["accent"], size=22))

        qr_text_layout = QtWidgets.QVBoxLayout()
        qr_text_layout.setSpacing(2)
        qr_title = QtWidgets.QLabel("Ruhsat QR Kod / Görseli ile Otomatik Doldur")
        qr_title.setProperty("role", "sectionTitle")
        qr_sub = QtWidgets.QLabel("Ruhsat görselinden Araç Plakası, Ruhsat No ve Şasi No alanlarını tek tıkla doldurun.")
        qr_sub.setProperty("role", "kpiSub")
        qr_sub.setWordWrap(True)
        qr_text_layout.addWidget(qr_title)
        qr_text_layout.addWidget(qr_sub)

        qr_btn = QtWidgets.QPushButton(" Ruhsat Seç")
        qr_btn.setIcon(get_icon("camera", color="#ffffff", size=15))
        qr_btn.setObjectName("primaryBtn")
        qr_btn.setAutoDefault(False)
        qr_btn.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
        qr_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        qr_btn.clicked.connect(self._scan_ruhsat_qr)

        qr_top_row.addWidget(qr_icon_lbl)
        qr_top_row.addLayout(qr_text_layout, 1)
        qr_top_row.addWidget(qr_btn)
        qr_layout.addLayout(qr_top_row)

        self.qr_status_lbl = QtWidgets.QLabel("")
        self.qr_status_lbl.setProperty("role", "infoBannerText")
        self.qr_status_lbl.setVisible(False)
        qr_layout.addWidget(self.qr_status_lbl)
        content_layout.addWidget(self.qr_box)

        # Hedef Araç / Poliçe Kartı (Yalnız Tahsilat / Ödeme Al modunda görünür)
        self.target_policy_card = SectionCard(
            "Tahsilatın İşleneceği Poliçe / Araç",
            "Müşterinin birden fazla aracı veya poliçesi varsa ödemenin düşüleceği poliçeyi seçin.",
        )
        self.linked_policy_combo = QtWidgets.QComboBox()
        self.linked_policy_combo.currentIndexChanged.connect(self._on_linked_policy_changed)
        self.target_policy_card.addWidget(self.linked_policy_combo)

        self.linked_policy_info_widget = QtWidgets.QWidget()
        self.linked_policy_info_widget.setObjectName("cardBody")
        lp_info_lay = QtWidgets.QHBoxLayout(self.linked_policy_info_widget)
        lp_info_lay.setContentsMargins(0, 2, 0, 0)
        lp_info_lay.setSpacing(8)
        self.linked_policy_summary_lbl = QtWidgets.QLabel("")
        self.linked_policy_summary_lbl.setProperty("role", "infoBannerText")
        self.linked_policy_summary_lbl.setWordWrap(True)
        lp_info_lay.addWidget(self.linked_policy_summary_lbl, 1)

        self.fill_remaining_btn = QtWidgets.QPushButton(" Kalan Borcu Doldur")
        self.fill_remaining_btn.setIcon(get_icon("wallet", color=tokens["accent"], size=13))
        self.fill_remaining_btn.setAutoDefault(False)
        self.fill_remaining_btn.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
        self.fill_remaining_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.fill_remaining_btn.clicked.connect(self._fill_remaining_policy_debt)
        lp_info_lay.addWidget(self.fill_remaining_btn)

        self.target_policy_card.addWidget(self.linked_policy_info_widget)
        content_layout.addWidget(self.target_policy_card)

        # Kart 1: Tutar, Döviz & Ödeme Bilgileri (2 Sütunlu Kompakt Yerleşim)
        amount_card = SectionCard("Tutar, Döviz & Ödeme Bilgileri")
        c1_grid = QtWidgets.QGridLayout()
        c1_grid.setHorizontalSpacing(16)
        c1_grid.setVerticalSpacing(8)
        c1_grid.setColumnStretch(0, 3)
        c1_grid.setColumnStretch(1, 2)

        def _field_box(label_text: str, widget_or_lay):
            box = QtWidgets.QVBoxLayout()
            box.setSpacing(4)
            lbl = QtWidgets.QLabel(label_text)
            lbl.setProperty("role", "mutedLabel")
            box.addWidget(lbl)
            if isinstance(widget_or_lay, QtWidgets.QLayout):
                box.addLayout(widget_or_lay)
            else:
                box.addWidget(widget_or_lay)
            return box

        amt_row = QtWidgets.QHBoxLayout()
        amt_row.setSpacing(6)
        self.amount = QtWidgets.QDoubleSpinBox()
        self.amount.setMinimum(0.0)
        self.amount.setMaximum(1e9)
        self.amount.setPrefix("₺ ")
        self.amount.setDecimals(2)
        self.amount.valueChanged.connect(self._update_tl_preview)

        self.currency_combo = QtWidgets.QComboBox()
        for code, label, _ in SUPPORTED_CURRENCIES:
            self.currency_combo.addItem(f"{code} — {label}", code)
        self.currency_combo.setMinimumWidth(145)
        self.currency_combo.currentIndexChanged.connect(self._on_currency_changed)
        amt_row.addWidget(self.amount, 1)
        amt_row.addWidget(self.currency_combo)
        c1_grid.addLayout(_field_box("Tutar & Para Birimi *", amt_row), 0, 0)

        self.payment_combo = QtWidgets.QComboBox()
        for code, label in PAYMENT_TYPES:
            self.payment_combo.addItem(label, code)
        c1_grid.addLayout(_field_box("Ödeme Şekli", self.payment_combo), 0, 1)

        # Kur & Baz TL Önizleme Satırı (TRY dışında görünür)
        self.rate_container = QtWidgets.QWidget()
        self.rate_container.setObjectName("cardBody")
        rate_box = QtWidgets.QVBoxLayout(self.rate_container)
        rate_box.setContentsMargins(0, 0, 0, 0)
        rate_box.setSpacing(4)

        self.rate_row_lbl = QtWidgets.QLabel("Döviz Kuru & Baz TL Karşılığı:")
        self.rate_row_lbl.setProperty("role", "mutedLabel")
        rate_box.addWidget(self.rate_row_lbl)

        rate_top = QtWidgets.QHBoxLayout()
        rate_top.setSpacing(6)
        self.rate_spin = QtWidgets.QDoubleSpinBox()
        self.rate_spin.setMinimum(0.0001)
        self.rate_spin.setMaximum(100000.0)
        self.rate_spin.setDecimals(4)
        self.rate_spin.setValue(1.0)
        self.rate_spin.setPrefix("1 = ₺ ")
        self.rate_spin.valueChanged.connect(self._update_tl_preview)

        self.rate_refresh_btn = QtWidgets.QPushButton(" TCMB Kuru Al")
        self.rate_refresh_btn.setIcon(get_icon("refresh", color=tokens["accent"], size=13))
        self.rate_refresh_btn.setAutoDefault(False)
        self.rate_refresh_btn.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
        self.rate_refresh_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.rate_refresh_btn.clicked.connect(self._apply_db_rate)

        rate_top.addWidget(self.rate_spin, 1)
        rate_top.addWidget(self.rate_refresh_btn)
        rate_box.addLayout(rate_top)

        self.tl_preview_lbl = QtWidgets.QLabel("Baz TL Karşılığı: ₺ 0,00")
        self.tl_preview_lbl.setProperty("role", "infoBannerText")
        rate_box.addWidget(self.tl_preview_lbl)
        c1_grid.addWidget(self.rate_container, 1, 0, 1, 2)

        self.date = QtWidgets.QDateEdit()
        self.date.setDate(QtCore.QDate.currentDate())
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("dd.MM.yyyy")

        self.desc = QtWidgets.QLineEdit()
        self.desc.setPlaceholderText("İşlem açıklaması veya ödeme notu...")

        c1_grid.addLayout(_field_box("İşlem Tarihi", self.date), 2, 1)
        c1_grid.addLayout(_field_box("Açıklama / Not", self.desc), 2, 0)

        amount_card.addLayout(c1_grid)
        content_layout.addWidget(amount_card)

        # Kart 2: Poliçe, Şirket & Araç Detayları (Yalnız Poliçe Kesimi modunda görünür)
        self.policy_card = SectionCard("Poliçe, Şirket & Araç Detayları")
        c2_grid = QtWidgets.QGridLayout()
        c2_grid.setHorizontalSpacing(16)
        c2_grid.setVerticalSpacing(8)
        c2_grid.setColumnStretch(0, 1)
        c2_grid.setColumnStretch(1, 1)

        self.policy_type_combo = QtWidgets.QComboBox()
        active_pts = self.db.get_active_policy_types() if self.db else POLICY_TYPES
        for pt in active_pts:
            self.policy_type_combo.addItem(pt)

        self.company_combo = QtWidgets.QComboBox()
        active_comps = self.db.get_active_companies() if self.db else INSURANCE_COMPANIES
        for comp in active_comps:
            self.company_combo.addItem(comp)

        self.policy_no = QtWidgets.QLineEdit()
        self.policy_no.setPlaceholderText("Poliçe No (örn: 12345678/0)")

        self.installment_spin = QtWidgets.QSpinBox()
        self.installment_spin.setMinimum(1)
        self.installment_spin.setMaximum(24)
        self.installment_spin.setValue(1)
        self.installment_spin.setSuffix(" Taksit (1 = Peşin)")

        self.plate_no = QtWidgets.QLineEdit()
        self.plate_no.setPlaceholderText("Araç Plakası (örn: 34 ABC 123)")
        if default_plate:
            self.plate_no.setText(default_plate)

        self.ruhsat_no = QtWidgets.QLineEdit()
        self.ruhsat_no.setPlaceholderText("Ruhsat Belge No (örn: AA 123456)")
        if default_ruhsat:
            self.ruhsat_no.setText(default_ruhsat)

        self.end_date = QtWidgets.QDateEdit()
        self.end_date.setDate(QtCore.QDate.currentDate().addYears(1))
        self.end_date.setCalendarPopup(True)
        self.end_date.setDisplayFormat("dd.MM.yyyy")

        c2_grid.addLayout(_field_box("Poliçe Türü", self.policy_type_combo), 0, 0)
        c2_grid.addLayout(_field_box("Araç Plakası", self.plate_no), 0, 1)
        c2_grid.addLayout(_field_box("Sigorta Şirketi", self.company_combo), 1, 0)
        c2_grid.addLayout(_field_box("Ruhsat Seri No", self.ruhsat_no), 1, 1)
        c2_grid.addLayout(_field_box("Poliçe Numarası", self.policy_no), 2, 0)
        c2_grid.addLayout(_field_box("Vade Bitiş Tarihi", self.end_date), 2, 1)
        c2_grid.addLayout(_field_box("Taksit Planı", self.installment_spin), 3, 0, 1, 2)

        self.policy_card.addLayout(c2_grid)
        content_layout.addWidget(self.policy_card)
        content_layout.addStretch()

        scroll.setWidget(content_widget)
        main_layout.addWidget(scroll, 1)

        btn_layout = ResponsiveToolbar(h_spacing=8, v_spacing=6)
        self.route_external_btn = QtWidgets.QPushButton(" Dış Poliçe Olarak Kaydet")
        self.route_external_btn.setIcon(get_icon("arrow_right", color=tokens["accent"], size=14))
        self.route_external_btn.setToolTip("Bu PDF bizim acentemizin kesmediği bir rakip poliçesiyse Dış Poliçeler listesine ekle")
        self.route_external_btn.setAutoDefault(False)
        self.route_external_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.route_external_btn.clicked.connect(self._on_route_to_external)
        self.route_external_btn.setVisible(self.allow_customer_selection)
        btn_layout.add_left(self.route_external_btn)

        self.archive_only_btn = QtWidgets.QPushButton(" Sadece PDF Arşivle")
        self.archive_only_btn.setIcon(get_icon("folder", color=tokens["accent"], size=14))
        self.archive_only_btn.setToolTip("Cari borç/poliçe oluşturmadan PDF'i yalnızca seçili müşterinin kartındaki PDF Arşivine kaydet")
        self.archive_only_btn.setAutoDefault(False)
        self.archive_only_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.archive_only_btn.clicked.connect(self._on_archive_only)
        self.archive_only_btn.setVisible(self.allow_customer_selection and bool(initial_pdf_path))
        btn_layout.add_right(self.archive_only_btn)

        cancel_btn = QtWidgets.QPushButton("Vazgeç")
        cancel_btn.setAutoDefault(False)
        cancel_btn.clicked.connect(self.reject)
        btn_layout.add_right(cancel_btn)

        save_btn = QtWidgets.QPushButton(" Kaydet")
        save_btn.setIcon(get_icon("check", color="#ffffff", size=15))
        save_btn.setObjectName("successBtn")
        save_btn.setDefault(True)
        save_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._on_save)
        btn_layout.add_right(save_btn)
        main_layout.addWidget(btn_layout)

        if transaction:
            self._load_existing_transaction(transaction)
        else:
            default_curr = self.db.get_setting("default_policy_currency", "TRY") if self.db else "TRY"
            c_idx = self.currency_combo.findData(default_curr)
            if c_idx >= 0:
                self.currency_combo.setCurrentIndex(c_idx)
            self._on_currency_changed()
            self._suppress_auto_fill = True
            self._populate_linked_policies(selected_policy_id=preselected_policy_id)
            self._suppress_auto_fill = False
            if initial_mode in ("expense", "income"):
                t_idx = self.type_combo.findData(initial_mode)
                if t_idx >= 0:
                    self.type_combo.blockSignals(True)
                    self.type_combo.setCurrentIndex(t_idx)
                    self.type_combo.blockSignals(False)
                self.mode_segment.set_current_data(initial_mode, emit=False)
            if preselected_policy_id is not None and (initial_mode == "income"):
                p = self._policy_map.get(preselected_policy_id)
                if p and p["remaining_amount"] > 0 and self.amount.value() == 0.0:
                    try_idx = self.currency_combo.findData("TRY")
                    if try_idx >= 0:
                        self.currency_combo.setCurrentIndex(try_idx)
                    self.amount.setValue(p["remaining_amount"])

        self._on_type_changed()
        if initial_pdf_path and os.path.isfile(initial_pdf_path):
            self._attach_policy_pdf(initial_pdf_path, show_popup=show_scan_popup)

    def _populate_linked_policies(self, selected_policy_id=None):
        self.linked_policy_combo.blockSignals(True)
        self.linked_policy_combo.clear()
        self._policy_map.clear()
        self.linked_policy_combo.addItem("Genel Cari Tahsilat (Belirli Bir Poliçeye Bağlama)", None)

        if self.db and self.customer_id:
            excl_id = (
                self.transaction.get('id')
                if (self.transaction and self.transaction.get('transaction_type') == 'income')
                else None
            )
            policies = self.db.get_customer_policies_with_payment_status(
                self.customer_id, exclude_income_tx_id=excl_id
            )
            for p in policies:
                plate = f"[{p['plate_no']}] " if p.get("plate_no") else ""
                comp = f" • {p['insurance_company']}" if p.get("insurance_company") else ""
                pno = f" (No: {p['policy_no']})" if p.get("policy_no") else ""
                if p['remaining_amount'] > 0.005:
                    status_txt = f"Kalan: {format_currency(p['remaining_amount'])}"
                else:
                    status_txt = "ÖDENDİ"
                lbl = f"{plate}{p['policy_type']}{comp}{pno} — {status_txt}"
                self._policy_map[p['id']] = p
                self.linked_policy_combo.addItem(lbl, p['id'])

        if selected_policy_id is not None:
            idx = self.linked_policy_combo.findData(selected_policy_id)
            if idx >= 0:
                self.linked_policy_combo.setCurrentIndex(idx)
        self.linked_policy_combo.blockSignals(False)
        self._update_linked_policy_banner()

    def _update_linked_policy_banner(self):
        pid = self.linked_policy_combo.currentData()
        p = self._policy_map.get(pid) if pid is not None else None
        if not p:
            self.linked_policy_info_widget.setVisible(False)
            return
        self.linked_policy_info_widget.setVisible(True)
        self.linked_policy_summary_lbl.setText(
            f"Poliçe: {format_currency(p['amount'])}  •  "
            f"Ödenen: {format_currency(p['paid_amount'])}  •  "
            f"Kalan: {format_currency(p['remaining_amount'])}"
        )
        self.fill_remaining_btn.setEnabled(p['remaining_amount'] > 0.005)

    def _fill_remaining_policy_debt(self):
        pid = self.linked_policy_combo.currentData()
        p = self._policy_map.get(pid) if pid is not None else None
        if p and p['remaining_amount'] > 0:
            try_idx = self.currency_combo.findData("TRY")
            if try_idx >= 0:
                self.currency_combo.setCurrentIndex(try_idx)
            self.amount.setValue(p['remaining_amount'])

    def _on_linked_policy_changed(self):
        self._update_linked_policy_banner()
        if self.transaction is None and not self._suppress_auto_fill:
            pid = self.linked_policy_combo.currentData()
            p = self._policy_map.get(pid) if pid is not None else None
            if p and p['remaining_amount'] > 0 and self.amount.value() == 0.0:
                if (self.currency_combo.currentData() or "TRY") == "TRY":
                    self.amount.setValue(p['remaining_amount'])

    def _load_existing_transaction(self, transaction: dict):
        self._suppress_rate_lookup = True
        self._suppress_auto_fill = True
        try:
            curr = (transaction.get('currency') or 'TRY').upper()
            rate = float(transaction.get('exchange_rate') or 1.0)
            orig_amt = transaction.get('original_amount')
            if orig_amt is None:
                orig_amt = abs(float(transaction['amount'])) / (rate if rate > 0 else 1.0)

            c_idx = self.currency_combo.findData(curr)
            if c_idx >= 0:
                self.currency_combo.setCurrentIndex(c_idx)
            self.rate_spin.setValue(rate if curr != "TRY" else 1.0)
            self.amount.setValue(abs(float(orig_amt)))
            self.desc.setText(transaction.get('description', '') or '')

            t_type = transaction.get('transaction_type', 'expense')
            idx = self.type_combo.findData(t_type)
            if idx >= 0:
                self.type_combo.blockSignals(True)
                self.type_combo.setCurrentIndex(idx)
                self.type_combo.blockSignals(False)
            self.mode_segment.set_current_data(t_type, emit=False)

            pidx = self.payment_combo.findData(normalize_payment_type(transaction.get('payment_type', 'cash')))
            if pidx >= 0:
                self.payment_combo.setCurrentIndex(pidx)
            self.installment_spin.setValue(max(1, int(transaction.get('installment_count') or 1)))

            if transaction.get('policy_type'):
                pt_idx = self.policy_type_combo.findText(transaction['policy_type'])
                if pt_idx >= 0:
                    self.policy_type_combo.setCurrentIndex(pt_idx)
                else:
                    self.policy_type_combo.addItem(transaction['policy_type'])
                    self.policy_type_combo.setCurrentText(transaction['policy_type'])

            if transaction.get('insurance_company'):
                comp_idx = self.company_combo.findText(transaction['insurance_company'])
                if comp_idx >= 0:
                    self.company_combo.setCurrentIndex(comp_idx)
                else:
                    self.company_combo.addItem(transaction['insurance_company'])
                    self.company_combo.setCurrentText(transaction['insurance_company'])

            if transaction.get('policy_no'):
                self.policy_no.setText(transaction['policy_no'])
            if transaction.get('plate_no'):
                self.plate_no.setText(transaction['plate_no'])
            if transaction.get('ruhsat_no'):
                self.ruhsat_no.setText(transaction['ruhsat_no'])

            if transaction.get('date'):
                try:
                    d = datetime.strptime(transaction['date'][:10], "%Y-%m-%d")
                    self.date.setDate(QtCore.QDate(d.year, d.month, d.day))
                except ValueError:
                    pass

            if transaction.get('end_date'):
                try:
                    d = datetime.strptime(transaction['end_date'][:10], "%Y-%m-%d")
                    self.end_date.setDate(QtCore.QDate(d.year, d.month, d.day))
                except ValueError:
                    pass
            self._populate_linked_policies(selected_policy_id=transaction.get('parent_transaction_id'))
            if self.db and transaction.get('id'):
                self.existing_doc = self.db.get_document_for_transaction(transaction.get('id'))
                if self.existing_doc:
                    fname = self.existing_doc.get('file_name') or self.existing_doc.get('title') or "belge.pdf"
                    self.pdf_status_lbl.setText(f"Kayıtlı PDF Arşivi: {fname}")
                    self.pdf_status_lbl.setProperty("role", "infoBannerText")
                    self.pdf_status_lbl.style().unpolish(self.pdf_status_lbl)
                    self.pdf_status_lbl.style().polish(self.pdf_status_lbl)
                    self.pdf_status_lbl.setVisible(True)
                    self.pdf_open_btn.setVisible(bool(self.existing_doc.get('exists')))
        finally:
            self._suppress_rate_lookup = False
            self._suppress_auto_fill = False
        self._sync_currency_visibility()

    def _on_segment_changed(self, mode_val):
        idx = self.type_combo.findData(mode_val)
        if idx >= 0:
            self.type_combo.blockSignals(True)
            self.type_combo.setCurrentIndex(idx)
            self.type_combo.blockSignals(False)
        self._on_type_changed()

    def _on_type_combo_changed(self):
        self.mode_segment.set_current_data(self.type_combo.currentData(), emit=False)
        self._on_type_changed()

    def _sync_currency_visibility(self):
        curr = self.currency_combo.currentData() or "TRY"
        sym_map = {c[0]: c[2] for c in SUPPORTED_CURRENCIES}
        self.amount.setPrefix(f"{sym_map.get(curr, '₺')} ")
        is_foreign = curr != "TRY"
        self.rate_container.setVisible(is_foreign)
        self.rate_spin.setPrefix(f"1 {curr} = ₺ ")
        self._update_tl_preview()

    def _on_currency_changed(self):
        if not self._suppress_rate_lookup:
            self._apply_db_rate()
        self._sync_currency_visibility()

    def _apply_db_rate(self):
        curr = self.currency_combo.currentData() or "TRY"
        if curr == "TRY":
            self.rate_spin.setValue(1.0)
        elif self.db:
            self.rate_spin.setValue(self.db.get_effective_rate(curr))
        self._update_tl_preview()

    def _update_tl_preview(self):
        curr = self.currency_combo.currentData() or "TRY"
        orig = self.amount.value()
        rate = 1.0 if curr == "TRY" else self.rate_spin.value()
        tl_total = round(orig * rate, 2)
        self.tl_preview_lbl.setText(f"Baz TL Karşılığı: {format_currency(tl_total, 'TRY')} (Kur: {rate:.4f})")

    @staticmethod
    def _mark_scanned(widget):
        widget.setProperty("scanned", True)
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _populate_customer_selector(self, preselect_id=None):
        if not hasattr(self, "customer_selector_combo"):
            return
        self.customer_selector_combo.blockSignals(True)
        self.customer_selector_combo.clear()
        self.customer_selector_combo.addItem("— Müşteri Seçin —", None)
        if self.db:
            for c in self.db.list_customers():
                plate_txt = f" • [{c[8]}]" if len(c) > 8 and c[8] else ""
                self.customer_selector_combo.addItem(f"{c[1]} {c[2]}{plate_txt}", int(c[0]))
        if preselect_id is not None:
            idx = self.customer_selector_combo.findData(int(preselect_id))
            if idx >= 0:
                self.customer_selector_combo.setCurrentIndex(idx)
        self.customer_selector_combo.blockSignals(False)

    def _on_cust_completer_activated(self, text: str):
        idx = self.customer_selector_combo.findText(text, QtCore.Qt.MatchFlag.MatchExactly)
        if idx >= 0:
            self.customer_selector_combo.setCurrentIndex(idx)

    def _on_customer_selector_changed(self):
        idx = self.customer_selector_combo.currentIndex()
        if idx < 0:
            return
        if self.customer_selector_combo.itemText(idx) != self.customer_selector_combo.currentText():
            return
        cid = self.customer_selector_combo.currentData()
        self.customer_id = int(cid) if cid is not None else None
        if self.db and self.customer_id:
            cust = self.db.get_customer(self.customer_id)
            if cust:
                if not self.plate_no.text().strip() and len(cust) > 8 and cust[8]:
                    self.plate_no.setText(cust[8])
                if not self.ruhsat_no.text().strip() and len(cust) > 9 and cust[9]:
                    self.ruhsat_no.setText(cust[9])
        self._suppress_auto_fill = True
        self._populate_linked_policies()
        self._suppress_auto_fill = False

    def _create_inline_customer_from_pdf(self):
        if not self.db:
            return
        from ui.dialogs import CustomerDialog
        p = self.last_parsed_pdf or {}
        raw_name = (p.get("customer_name") or "").strip()
        fn, ln = "", ""
        if raw_name and '*' not in raw_name:
            parts = raw_name.split()
            if len(parts) >= 2:
                fn, ln = " ".join(parts[:-1]), parts[-1]
            elif len(parts) == 1:
                fn = parts[0]
        raw_tc = (p.get("tc_no") or "").strip()
        raw_phone = (p.get("phone") or "").strip()
        raw_plate = (p.get("plate_no") or self.plate_no.text() or "").strip()
        raw_ruhsat = (p.get("ruhsat_no") or self.ruhsat_no.text() or "").strip()
        prefill = {
            "first_name": fn,
            "last_name": ln,
            "tc_no": "" if '*' in raw_tc else raw_tc,
            "phone": "" if '*' in raw_phone else raw_phone,
            "plate_no": "" if '*' in raw_plate else raw_plate,
            "ruhsat_no": "" if '*' in raw_ruhsat else raw_ruhsat,
        }
        dlg = CustomerDialog(self, customer=prefill)
        dlg.setWindowTitle("PDF Bilgileriyle Yeni Müşteri Oluştur")
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            c_data = dlg.get_data()
            try:
                new_cid = self.db.add_customer(**c_data)
            except Exception as exc:
                QMessageBox.warning(self, "Kayıt Hatası", f"Müşteri oluşturulamadı:\n{exc}")
                return
            self.newly_created_customer = True
            self.customer_id = int(new_cid)
            self._populate_customer_selector(preselect_id=new_cid)
            self.customer_match_lbl.setText(f"Yeni müşteri oluşturuldu ve seçildi: {c_data['first_name']} {c_data['last_name']}")
            self.customer_match_lbl.setVisible(True)
            self._populate_linked_policies()

    def _on_route_to_external(self):
        self.routed_to_external = True
        self.reject()

    def _on_archive_only(self):
        if self.allow_customer_selection and not self.customer_id:
            QMessageBox.warning(self, "Müşteri Seçilmedi", "Lütfen PDF'in ekleneceği müşteriyi seçin veya '+ Yeni Müşteri' ile oluşturun.")
            self.customer_selector_combo.setFocus()
            return
        if not self.selected_pdf_path:
            QMessageBox.warning(self, "PDF Seçilmedi", "Önce arşivlenecek bir PDF dosyası seçin.")
            return
        self.archive_only_mode = True
        self.accept()

    def _on_save(self):
        if self.customer_select_card.isVisible() and not self.customer_id:
            QMessageBox.warning(self, "Müşteri Seçilmedi", "Lütfen işlemin kaydedileceği müşteriyi seçin veya 'Yeni Müşteri' oluşturun.")
            self.customer_selector_combo.setFocus()
            return
        if self.amount.value() <= 0:
            QMessageBox.warning(self, "Geçersiz Tutar", "Lütfen 0'dan büyük bir poliçe veya tahsilat tutarı girin.")
            self.amount.setFocus()
            return
        self.accept()

    def _on_type_changed(self):
        is_policy = self.type_combo.currentData() == 'expense'
        self.qr_box.setVisible(is_policy)
        self.policy_card.setVisible(is_policy)
        self.target_policy_card.setVisible(not is_policy)
        self.policy_type_combo.setEnabled(is_policy)
        self.company_combo.setEnabled(is_policy)
        self.policy_no.setEnabled(is_policy)
        self.end_date.setEnabled(is_policy)
        self.installment_spin.setEnabled(is_policy)
        if hasattr(self, "pdf_box_title"):
            if is_policy:
                self.pdf_box_title.setText("Poliçe PDF'inden Otomatik Doldur & Müşteriye Arşivle")
                self.pdf_box_sub.setText(
                    "PDF seçin veya sürükleyin; alanlar otomatik doldurulur ve PDF müşterinin kişisel arşivine kopyalanır."
                )
                self.pdf_select_btn.setText(" Poliçe PDF Seç")
            else:
                self.pdf_box_title.setText("Tahsilat Makbuzu / Dekont PDF Ekle")
                self.pdf_box_sub.setText(
                    "Makbuz veya dekont PDF'ini müşterinin kişisel arşivine ve bu tahsilata bağlayabilirsiniz."
                )
                self.pdf_select_btn.setText(" Makbuz PDF Seç")

        if is_policy:
            fade_in_widget(self.policy_card, duration_ms=165)
        else:
            fade_in_widget(self.target_policy_card, duration_ms=165)

        if is_animation_enabled(self):
            target_h = 640 if is_policy else 510
            if self._height_anim is not None:
                try:
                    if self._height_anim.state() == QtCore.QAbstractAnimation.State.Running:
                        self._height_anim.stop()
                except RuntimeError:
                    pass
            anim = QtCore.QVariantAnimation(self)
            anim.setDuration(190)
            anim.setStartValue(int(self.height()))
            anim.setEndValue(int(target_h))
            anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
            anim.valueChanged.connect(lambda v: self.resize(self.width(), int(v)))
            self._height_anim = anim
            anim.start()

    def dragEnterEvent(self, event: QtGui.QDragEnterEvent):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.toLocalFile().lower().endswith('.pdf'):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QtGui.QDropEvent):
        for url in event.mimeData().urls():
            fp = url.toLocalFile()
            if fp.lower().endswith('.pdf') and os.path.isfile(fp):
                self._attach_policy_pdf(fp, show_popup=False)
                break

    def _select_policy_pdf(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Poliçe / Makbuz PDF'i Seç", "",
            "PDF Belgeleri (*.pdf);;Tüm Dosyalar (*)"
        )
        if file_path:
            self._attach_policy_pdf(file_path, show_popup=True)

    def _attach_policy_pdf(self, file_path: str, show_popup: bool = True):
        if not file_path or not os.path.isfile(file_path):
            return
        self.selected_pdf_path = file_path
        fname = os.path.basename(file_path)
        self.pdf_open_btn.setVisible(True)
        self.pdf_clear_btn.setVisible(True)

        parsed = parse_policy_pdf(file_path)
        if parsed.get('success'):
            self.last_parsed_pdf = parsed
        if hasattr(self, "archive_only_btn") and self.allow_customer_selection:
            self.archive_only_btn.setVisible(True)
        if self.allow_customer_selection and self.customer_id is None and self.db and parsed.get('success'):
            matches = self.db.find_matching_customers_for_pdf(parsed)
            if matches:
                top = matches[0]
                self.customer_id = top['id']
                self._populate_customer_selector(preselect_id=top['id'])
                self.customer_match_lbl.setText(
                    f"Otomatik Eşleşti: {top['full_name']} ({', '.join(top['reasons'])})"
                )
                self.customer_match_lbl.setVisible(True)
        filled_labels = []
        is_policy = self.type_combo.currentData() == 'expense'

        if parsed.get('success'):
            self._suppress_rate_lookup = True
            try:
                if is_policy:
                    if parsed.get('policy_type'):
                        pt_idx = self.policy_type_combo.findText(parsed['policy_type'])
                        if pt_idx >= 0:
                            self.policy_type_combo.setCurrentIndex(pt_idx)
                        else:
                            self.policy_type_combo.addItem(parsed['policy_type'])
                            self.policy_type_combo.setCurrentText(parsed['policy_type'])
                        filled_labels.append(f"<b>Branş:</b> {html_lib.escape(parsed['policy_type'])}")

                    if parsed.get('insurance_company'):
                        c_idx = self.company_combo.findText(parsed['insurance_company'])
                        if c_idx >= 0:
                            self.company_combo.setCurrentIndex(c_idx)
                        else:
                            self.company_combo.addItem(parsed['insurance_company'])
                            self.company_combo.setCurrentText(parsed['insurance_company'])
                        self._mark_scanned(self.company_combo)
                        filled_labels.append(f"<b>Şirket:</b> {html_lib.escape(parsed['insurance_company'])}")

                    if parsed.get('policy_no'):
                        self.policy_no.setText(parsed['policy_no'])
                        self._mark_scanned(self.policy_no)
                        filled_labels.append(f"<b>Poliçe No:</b> {html_lib.escape(parsed['policy_no'])}")

                    if parsed.get('plate_no'):
                        self.plate_no.setText(parsed['plate_no'])
                        self._mark_scanned(self.plate_no)
                        filled_labels.append(f"<b>Plaka:</b> {html_lib.escape(parsed['plate_no'])}")

                    if parsed.get('ruhsat_no'):
                        self.ruhsat_no.setText(parsed['ruhsat_no'])
                        self._mark_scanned(self.ruhsat_no)
                        filled_labels.append(f"<b>Ruhsat No:</b> {html_lib.escape(parsed['ruhsat_no'])}")

                    if parsed.get('end_date'):
                        try:
                            d = datetime.strptime(parsed['end_date'][:10], "%Y-%m-%d")
                            self.end_date.setDate(QtCore.QDate(d.year, d.month, d.day))
                            filled_labels.append(f"<b>Vade Bitiş:</b> {html_lib.escape(parsed['end_date'])}")
                        except ValueError:
                            pass

                    if not self.desc.text().strip():
                        desc_note = parsed.get('vehicle_info') or parsed.get('notes') or ""
                        if desc_note:
                            self.desc.setText(desc_note[:160])

                if parsed.get('issue_date'):
                    try:
                        d = datetime.strptime(parsed['issue_date'][:10], "%Y-%m-%d")
                        self.date.setDate(QtCore.QDate(d.year, d.month, d.day))
                    except ValueError:
                        pass

                curr = (parsed.get('currency') or 'TRY').upper()
                cur_idx = self.currency_combo.findData(curr)
                if cur_idx >= 0:
                    self.currency_combo.setCurrentIndex(cur_idx)
                if curr != "TRY" and self.db:
                    self.rate_spin.setValue(self.db.get_effective_rate(curr))
                else:
                    self.rate_spin.setValue(1.0)

                if parsed.get('premium') and (is_policy or self.amount.value() == 0.0):
                    self.amount.setValue(float(parsed['premium']))
                    self._mark_scanned(self.amount)
                    filled_labels.append(f"<b>Tutar:</b> {format_currency(parsed['premium'], curr)}")
            finally:
                self._suppress_rate_lookup = False
            self._sync_currency_visibility()

        self.pdf_status_lbl.setProperty("role", "infoBannerText")
        self.pdf_status_lbl.style().unpolish(self.pdf_status_lbl)
        self.pdf_status_lbl.style().polish(self.pdf_status_lbl)
        self.pdf_status_lbl.setVisible(True)

        if filled_labels:
            self.pdf_status_lbl.setText(f"PDF eklendi ({fname}) • {len(filled_labels)} alan dolduruldu, kaydedince müşteriye arşivlenir.")
            if show_popup:
                msg = QMessageBox(self)
                msg.setWindowTitle("Poliçe PDF'i Okundu & Eklendi")
                msg.setIcon(QMessageBox.Icon.Information)
                msg.setText("<h3>Poliçe Bilgileri Forma Aktarıldı</h3>")
                info_html = "<p>PDF dosyasından aşağıdaki alanlar dolduruldu. Kaydettiğinizde PDF müşterinin arşivine kopyalanacaktır:</p><ul>"
                for item in filled_labels:
                    info_html += f"<li>{item}</li>"
                info_html += "</ul>"
                msg.setInformativeText(info_html)
                msg.exec()
        else:
            self.pdf_status_lbl.setText(f"PDF arşiv için seçildi: {fname} (kaydettiğinizde müşteriye bağlanır).")

    def _open_attached_pdf(self):
        target = self.selected_pdf_path or (self.existing_doc.get('abs_path') if self.existing_doc else "")
        if target and os.path.isfile(target):
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(target))
        else:
            QMessageBox.warning(self, "Dosya Bulunamadı", "Açılacak PDF dosyası diskte bulunamadı.")

    def _clear_attached_pdf(self):
        self.selected_pdf_path = None
        self.pdf_clear_btn.setVisible(False)
        if self.existing_doc:
            fname = self.existing_doc.get('file_name') or "belge.pdf"
            self.pdf_status_lbl.setText(f"Kayıtlı PDF Arşivi: {fname}")
            self.pdf_open_btn.setVisible(bool(self.existing_doc.get('exists')))
        else:
            self.pdf_status_lbl.setVisible(False)
            self.pdf_open_btn.setVisible(False)

    def _scan_ruhsat_qr(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Ruhsat Fotoğrafı veya QR Kod Seç", "",
            "Resim Dosyaları (*.png *.jpg *.jpeg *.bmp *.webp *.jfif);;Tüm Dosyalar (*)"
        )
        if not file_path:
            return

        qr_text, err = read_qr_from_image(file_path)
        if not qr_text:
            self.qr_status_lbl.setText("Görselde QR kod tespit edilemedi.")
            self.qr_status_lbl.setProperty("role", "infoBannerDanger")
            self.qr_status_lbl.style().unpolish(self.qr_status_lbl)
            self.qr_status_lbl.style().polish(self.qr_status_lbl)
            self.qr_status_lbl.setVisible(True)
            QMessageBox.warning(
                self, "QR Kod Okunamadı",
                f"{err or 'Görselde QR kod tespit edilemedi.'}\n\n"
                "İpucu: Fotoğrafın net, düz ve iyi aydınlatılmış olduğundan emin olun."
            )
            return

        parsed = parse_ruhsat_qr(qr_text)
        filled_labels = []

        if parsed.get('plate_no'):
            self.plate_no.setText(parsed['plate_no'])
            self._mark_scanned(self.plate_no)
            filled_labels.append(f"<b>Araç Plakası:</b> {html_lib.escape(parsed['plate_no'])}")
        if parsed.get('ruhsat_no'):
            self.ruhsat_no.setText(parsed['ruhsat_no'])
            self._mark_scanned(self.ruhsat_no)
            filled_labels.append(f"<b>Ruhsat No:</b> {html_lib.escape(parsed['ruhsat_no'])}")
        if parsed.get('chassis_no'):
            cur_desc = self.desc.text().strip()
            chassis_str = f"Şasi No: {parsed['chassis_no']}"
            if chassis_str not in cur_desc:
                self.desc.setText(f"{cur_desc} {chassis_str}".strip())
                self._mark_scanned(self.desc)
            filled_labels.append(f"<b>{html_lib.escape(chassis_str)}</b>")

        self.qr_status_lbl.setProperty("role", "infoBannerText")
        self.qr_status_lbl.style().unpolish(self.qr_status_lbl)
        self.qr_status_lbl.style().polish(self.qr_status_lbl)
        self.qr_status_lbl.setVisible(True)

        if filled_labels:
            self.qr_status_lbl.setText(f"{len(filled_labels)} adet bilgi başarıyla aktarıldı.")
            msg = QtWidgets.QMessageBox(self)
            msg.setWindowTitle("Ruhsat Bilgileri Aktarıldı")
            msg.setIcon(QtWidgets.QMessageBox.Icon.Information)
            msg.setText("<h3>Ruhsat Başarıyla Okundu</h3>")
            info_html = "<p>Aşağıdaki bilgiler otomatik olarak forma dolduruldu:</p><ul>"
            for item in filled_labels:
                info_html += f"<li>{item}</li>"
            info_html += "</ul>"
            msg.setInformativeText(info_html)
            msg.setDetailedText(f"Okunan Ham QR Kod Metni:\n{qr_text}")
            msg.exec()
        else:
            self.qr_status_lbl.setText("QR okundu ancak araç/ruhsat bilgisi bulunamadı.")
            msg = QtWidgets.QMessageBox(self)
            msg.setWindowTitle("QR Kod Okundu")
            msg.setIcon(QtWidgets.QMessageBox.Icon.Warning)
            msg.setText("<h3>QR Kod Okundu</h3>")
            msg.setInformativeText("Standart ruhsat alanları ayrıştırılamadı. Ham metni ayrıntılardan inceleyebilirsiniz.")
            msg.setDetailedText(f"Okunan Ham Metin:\n{qr_text}")
            msg.exec()

    def get_data(self):
        is_policy = self.type_combo.currentData() == 'expense'
        d = self.date.date()
        date_str = f"{d.year():04d}-{d.month():02d}-{d.day():02d} {datetime.now().strftime('%H:%M:%S')}"
        ed = self.end_date.date()
        end_date_str = f"{ed.year():04d}-{ed.month():02d}-{ed.day():02d}" if is_policy else None

        curr = self.currency_combo.currentData() or "TRY"
        orig = round(self.amount.value(), 2)
        rate = 1.0 if curr == "TRY" else round(self.rate_spin.value(), 4)
        base_tl = round(orig * rate, 2)

        return {
            'amount': base_tl,
            'currency': curr,
            'original_amount': orig,
            'exchange_rate': rate,
            'installment_count': self.installment_spin.value() if is_policy else 1,
            'description': self.desc.text().strip(),
            'transaction_type': self.type_combo.currentData(),
            'payment_type': self.payment_combo.currentData(),
            'date': date_str,
            'policy_type': self.policy_type_combo.currentText() if is_policy else None,
            'insurance_company': self.company_combo.currentText() if is_policy else None,
            'policy_no': self.policy_no.text().strip() if is_policy else None,
            'plate_no': self.plate_no.text().strip().upper() if self.plate_no.text().strip() else None,
            'ruhsat_no': self.ruhsat_no.text().strip().upper() if self.ruhsat_no.text().strip() else None,
            'end_date': end_date_str,
            'parent_transaction_id': None if is_policy else self.linked_policy_combo.currentData(),
            'source_pdf_path': self.selected_pdf_path,
        }
