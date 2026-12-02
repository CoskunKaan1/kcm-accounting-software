import html as html_lib
import os
from datetime import datetime
from PyQt6 import QtWidgets, QtCore
from PyQt6.QtWidgets import QMessageBox, QFileDialog
from constants import INSURANCE_COMPANIES, POLICY_TYPES, SUPPORTED_CURRENCIES
from utils.policy_pdf_parser import parse_policy_pdf
from utils.formatting import format_currency
from ui.icons import get_icon, get_pixmap
from ui.theme import get_tokens


class ExternalPolicyDialog(QtWidgets.QDialog):
    def __init__(self, parent=None, policy=None, initial_pdf_data=None, initial_pdf_path: str = None):
        super().__init__(parent)
        self.setWindowTitle("Dış Poliçe Düzenle" if policy else "Yeni Dış Poliçe Ekle / PDF Yükle")
        self.policy = policy
        self.db = getattr(parent, 'db', None)
        self.selected_pdf_path = initial_pdf_path if (initial_pdf_path and os.path.isfile(initial_pdf_path)) else None
        self._suppress_rate_lookup = False
        self.setMinimumWidth(520)
        self.setMinimumHeight(480)
        self.resize(600, 690)

        is_dark = getattr(parent, 'is_dark_mode', False) if parent else False
        tokens = get_tokens(is_dark)

        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(14, 14, 14, 14)
        main_layout.setSpacing(10)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content_widget = QtWidgets.QWidget()
        content_layout = QtWidgets.QVBoxLayout(content_widget)
        content_layout.setContentsMargins(0, 0, 8, 0)
        content_layout.setSpacing(10)

        # PDF Tarama Kartı
        pdf_box = QtWidgets.QFrame()
        pdf_box.setObjectName("dropZoneCard")
        pdf_layout = QtWidgets.QVBoxLayout(pdf_box)
        pdf_layout.setContentsMargins(12, 10, 12, 10)
        pdf_layout.setSpacing(6)

        pdf_top_row = QtWidgets.QHBoxLayout()
        pdf_icon_lbl = QtWidgets.QLabel()
        pdf_icon_lbl.setPixmap(get_pixmap("file_text", color=tokens["accent"], size=22))

        pdf_text_layout = QtWidgets.QVBoxLayout()
        pdf_text_layout.setSpacing(2)
        pdf_title = QtWidgets.QLabel("Kesilmiş Poliçe PDF'inden Otomatik Aktar")
        pdf_title.setProperty("role", "sectionTitle")
        pdf_sub = QtWidgets.QLabel("Poliçe PDF dosyasını seçin; Müşteri, Şirket, Plaka, Vade ve Prim otomatik gelsin.")
        pdf_sub.setProperty("role", "kpiSub")
        pdf_sub.setWordWrap(True)
        pdf_text_layout.addWidget(pdf_title)
        pdf_text_layout.addWidget(pdf_sub)

        pdf_btn = QtWidgets.QPushButton(" PDF Seç")
        pdf_btn.setIcon(get_icon("upload", color="#ffffff", size=15))
        pdf_btn.setObjectName("primaryBtn")
        pdf_btn.setAutoDefault(False)
        pdf_btn.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
        pdf_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        pdf_btn.clicked.connect(self._scan_policy_pdf)

        pdf_top_row.addWidget(pdf_icon_lbl)
        pdf_top_row.addLayout(pdf_text_layout, 1)
        pdf_top_row.addWidget(pdf_btn)
        pdf_layout.addLayout(pdf_top_row)

        self.pdf_status_lbl = QtWidgets.QLabel("")
        self.pdf_status_lbl.setProperty("role", "infoBannerText")
        self.pdf_status_lbl.setVisible(False)
        pdf_layout.addWidget(self.pdf_status_lbl)

        content_layout.addWidget(pdf_box)

        layout = QtWidgets.QFormLayout()
        layout.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        layout.setSpacing(8)

        self.customer_name = QtWidgets.QLineEdit()
        self.customer_name.setPlaceholderText("Müşteri Adı Soyadı...")

        self.tc_no = QtWidgets.QLineEdit()
        self.tc_no.setPlaceholderText("11 Haneli TC Kimlik No veya VKN...")

        self.phone = QtWidgets.QLineEdit()
        self.phone.setPlaceholderText("Örn: 0532 123 45 67")

        self.plate_no = QtWidgets.QLineEdit()
        self.plate_no.setPlaceholderText("Örn: 34 ABC 123")

        self.ruhsat_no = QtWidgets.QLineEdit()
        self.ruhsat_no.setPlaceholderText("Örn: AA 123456")

        self.chassis_no = QtWidgets.QLineEdit()
        self.chassis_no.setPlaceholderText("17 Haneli Şasi No...")

        self.policy_type_combo = QtWidgets.QComboBox()
        active_pts = self.db.get_active_policy_types() if self.db else POLICY_TYPES
        for pt in active_pts:
            self.policy_type_combo.addItem(pt)

        self.company_combo = QtWidgets.QComboBox()
        self.company_combo.setEditable(True)
        active_comps = self.db.get_active_companies() if self.db else INSURANCE_COMPANIES
        for comp in active_comps:
            self.company_combo.addItem(comp)

        self.policy_no = QtWidgets.QLineEdit()
        self.policy_no.setPlaceholderText("Poliçe Numarası...")

        # Prim Tutarı + Para Birimi
        prem_row = QtWidgets.QHBoxLayout()
        prem_row.setSpacing(8)
        self.premium = QtWidgets.QDoubleSpinBox()
        self.premium.setMaximum(1e9)
        self.premium.setPrefix("₺ ")
        self.premium.setDecimals(2)
        self.premium.valueChanged.connect(self._update_tl_preview)

        self.currency_combo = QtWidgets.QComboBox()
        for code, label, _ in SUPPORTED_CURRENCIES:
            self.currency_combo.addItem(f"{code} — {label}", code)
        self.currency_combo.setMinimumWidth(165)
        self.currency_combo.currentIndexChanged.connect(self._on_currency_changed)
        prem_row.addWidget(self.premium, 1)
        prem_row.addWidget(self.currency_combo)

        self.rate_container = QtWidgets.QWidget()
        rate_box = QtWidgets.QVBoxLayout(self.rate_container)
        rate_box.setContentsMargins(0, 0, 0, 0)
        rate_box.setSpacing(4)
        rate_top = QtWidgets.QHBoxLayout()
        rate_top.setSpacing(6)

        self.rate_spin = QtWidgets.QDoubleSpinBox()
        self.rate_spin.setMinimum(0.0001)
        self.rate_spin.setMaximum(100000.0)
        self.rate_spin.setDecimals(4)
        self.rate_spin.setValue(1.0)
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

        self.issue_date = QtWidgets.QDateEdit()
        self.issue_date.setDate(QtCore.QDate.currentDate())
        self.issue_date.setCalendarPopup(True)
        self.issue_date.setDisplayFormat("dd.MM.yyyy")

        self.end_date = QtWidgets.QDateEdit()
        self.end_date.setDate(QtCore.QDate.currentDate().addYears(1))
        self.end_date.setCalendarPopup(True)
        self.end_date.setDisplayFormat("dd.MM.yyyy")

        self.notes = QtWidgets.QPlainTextEdit()
        self.notes.setPlaceholderText("Acente / Poliçe Notu (Marka, model, adres vb.)...")
        self.notes.setMaximumHeight(64)

        layout.addRow("Müşteri Adı Soyadı:", self.customer_name)
        layout.addRow("TC Kimlik / VKN:", self.tc_no)
        layout.addRow("Telefon:", self.phone)
        layout.addRow("Araç Plakası:", self.plate_no)
        layout.addRow("Ruhsat Seri No:", self.ruhsat_no)
        layout.addRow("Şasi No:", self.chassis_no)
        layout.addRow("Poliçe Türü:", self.policy_type_combo)
        layout.addRow("Sigorta Şirketi:", self.company_combo)
        layout.addRow("Poliçe No:", self.policy_no)
        layout.addRow("Prim Tutarı & Birim:", prem_row)
        self.rate_row_lbl = QtWidgets.QLabel("Döviz Kuru (Baz TL):")
        layout.addRow(self.rate_row_lbl, self.rate_container)
        layout.addRow("Tanzim Tarihi:", self.issue_date)
        layout.addRow("Vade Bitiş Tarihi:", self.end_date)
        layout.addRow("Notlar:", self.notes)

        content_layout.addLayout(layout)
        scroll.setWidget(content_widget)
        main_layout.addWidget(scroll, 1)

        btn_layout = QtWidgets.QHBoxLayout()
        save_btn = QtWidgets.QPushButton(" Kaydet")
        save_btn.setIcon(get_icon("check", color="#ffffff", size=15))
        save_btn.setObjectName("successBtn")
        save_btn.clicked.connect(self.accept)
        cancel_btn = QtWidgets.QPushButton("Vazgeç")
        cancel_btn.setAutoDefault(False)
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addStretch()
        btn_layout.addWidget(cancel_btn)
        btn_layout.addWidget(save_btn)
        main_layout.addLayout(btn_layout)

        if policy:
            self._fill_from_dict(policy, is_scan=False)
        elif initial_pdf_data:
            self._fill_from_dict(initial_pdf_data, is_scan=True)
        else:
            default_curr = self.db.get_setting("default_policy_currency", "TRY") if self.db else "TRY"
            c_idx = self.currency_combo.findData(default_curr)
            if c_idx >= 0:
                self.currency_combo.setCurrentIndex(c_idx)
            self._on_currency_changed()

    def _sync_currency_visibility(self):
        curr = self.currency_combo.currentData() or "TRY"
        sym_map = {c[0]: c[2] for c in SUPPORTED_CURRENCIES}
        self.premium.setPrefix(f"{sym_map.get(curr, '₺')} ")
        is_foreign = curr != "TRY"
        self.rate_row_lbl.setVisible(is_foreign)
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
        orig = self.premium.value()
        rate = 1.0 if curr == "TRY" else self.rate_spin.value()
        tl_total = round(orig * rate, 2)
        self.tl_preview_lbl.setText(f"Baz TL Karşılığı: {format_currency(tl_total, 'TRY')} (Kur: {rate:.4f})")

    @staticmethod
    def _mark_scanned(widget):
        widget.setProperty("scanned", True)
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _fill_from_dict(self, data, is_scan=False):
        self._suppress_rate_lookup = True
        try:
            if data.get('customer_name'):
                self.customer_name.setText(data['customer_name'])
                if is_scan:
                    self._mark_scanned(self.customer_name)
            if data.get('tc_no'):
                self.tc_no.setText(str(data['tc_no']))
                if is_scan:
                    self._mark_scanned(self.tc_no)
            if data.get('phone'):
                self.phone.setText(str(data['phone']))
                if is_scan:
                    self._mark_scanned(self.phone)
            if data.get('plate_no'):
                self.plate_no.setText(data['plate_no'])
                if is_scan:
                    self._mark_scanned(self.plate_no)
            if data.get('ruhsat_no'):
                self.ruhsat_no.setText(data['ruhsat_no'])
                if is_scan:
                    self._mark_scanned(self.ruhsat_no)
            if data.get('chassis_no'):
                self.chassis_no.setText(data['chassis_no'])
                if is_scan:
                    self._mark_scanned(self.chassis_no)
            if data.get('policy_type'):
                idx = self.policy_type_combo.findText(data['policy_type'])
                if idx >= 0:
                    self.policy_type_combo.setCurrentIndex(idx)
            if data.get('insurance_company'):
                idx = self.company_combo.findText(data['insurance_company'])
                if idx >= 0:
                    self.company_combo.setCurrentIndex(idx)
                else:
                    self.company_combo.setEditText(data['insurance_company'])
                if is_scan:
                    self._mark_scanned(self.company_combo)
            if data.get('policy_no'):
                self.policy_no.setText(data['policy_no'])
                if is_scan:
                    self._mark_scanned(self.policy_no)

            curr = (data.get('currency') or (self.db.get_setting("default_policy_currency", "TRY") if (is_scan and self.db) else "TRY")).upper()
            c_idx = self.currency_combo.findData(curr)
            if c_idx >= 0:
                self.currency_combo.setCurrentIndex(c_idx)

            if not is_scan and data.get('exchange_rate'):
                self.rate_spin.setValue(float(data['exchange_rate']))
            elif curr != "TRY" and self.db:
                self.rate_spin.setValue(self.db.get_effective_rate(curr))
            else:
                self.rate_spin.setValue(1.0)

            prem_val = data.get('original_amount') if (not is_scan and data.get('original_amount') is not None) else data.get('premium')
            if prem_val:
                self.premium.setValue(float(prem_val))
                if is_scan:
                    self._mark_scanned(self.premium)

            if data.get('issue_date'):
                try:
                    d = datetime.strptime(data['issue_date'][:10], "%Y-%m-%d")
                    self.issue_date.setDate(QtCore.QDate(d.year, d.month, d.day))
                except ValueError:
                    pass
            if data.get('end_date'):
                try:
                    d = datetime.strptime(data['end_date'][:10], "%Y-%m-%d")
                    self.end_date.setDate(QtCore.QDate(d.year, d.month, d.day))
                except ValueError:
                    pass
            if data.get('notes'):
                self.notes.setPlainText(str(data['notes']))
                if is_scan:
                    self._mark_scanned(self.notes)
        finally:
            self._suppress_rate_lookup = False
        self._sync_currency_visibility()

    def _scan_policy_pdf(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Kesilmiş Poliçe PDF'i Seç", "",
            "PDF Belgeleri (*.pdf);;Tüm Dosyalar (*)"
        )
        if not file_path:
            return

        parsed = parse_policy_pdf(file_path)
        if not parsed.get('success'):
            self.pdf_status_lbl.setText("PDF okunamadı.")
            self.pdf_status_lbl.setProperty("role", "infoBannerDanger")
            self.pdf_status_lbl.style().unpolish(self.pdf_status_lbl)
            self.pdf_status_lbl.style().polish(self.pdf_status_lbl)
            self.pdf_status_lbl.setVisible(True)
            QMessageBox.warning(self, "Hata", f"PDF okunamadı:\n{parsed.get('error', 'Bilinmeyen hata')}")
            return

        self.selected_pdf_path = file_path
        self._fill_from_dict(parsed, is_scan=True)

        filled = []
        if parsed.get('customer_name'):
            filled.append(f"<b>Müşteri:</b> {html_lib.escape(parsed['customer_name'])}")
        if parsed.get('plate_no'):
            filled.append(f"<b>Plaka:</b> {html_lib.escape(parsed['plate_no'])}")
        if parsed.get('insurance_company'):
            filled.append(f"<b>Şirket:</b> {html_lib.escape(parsed['insurance_company'])}")
        if parsed.get('policy_type'):
            filled.append(f"<b>Branş:</b> {html_lib.escape(parsed['policy_type'])}")
        if parsed.get('policy_no'):
            filled.append(f"<b>Poliçe No:</b> {html_lib.escape(parsed['policy_no'])}")
        if parsed.get('end_date'):
            filled.append(f"<b>Vade Bitiş:</b> {html_lib.escape(parsed['end_date'])}")
        if parsed.get('premium'):
            filled.append(f"<b>Prim:</b> {format_currency(parsed['premium'], parsed.get('currency', 'TRY'))}")

        self.pdf_status_lbl.setProperty("role", "infoBannerText")
        self.pdf_status_lbl.style().unpolish(self.pdf_status_lbl)
        self.pdf_status_lbl.style().polish(self.pdf_status_lbl)
        self.pdf_status_lbl.setVisible(True)

        if filled:
            self.pdf_status_lbl.setText(f"{len(filled)} alan PDF'ten başarıyla aktarıldı.")
            msg = QMessageBox(self)
            msg.setWindowTitle("Poliçe PDF'i Başarıyla Okundu")
            msg.setIcon(QMessageBox.Icon.Information)
            msg.setText("<h3>Poliçe Bilgileri Ayrıştırıldı</h3>")
            info_html = "<p>PDF dosyasından aşağıdaki bilgiler otomatik çekildi:</p><ul>"
            for item in filled:
                info_html += f"<li>{item}</li>"
            info_html += "</ul><p><small>Lütfen bilgileri kontrol edip eksik alan varsa tamamlayınız.</small></p>"
            msg.setInformativeText(info_html)
            msg.exec()
        else:
            self.pdf_status_lbl.setText("PDF okundu ancak standart alanlar tespit edilemedi.")

    def get_data(self):
        c_name = self.customer_name.text().strip()
        if not c_name:
            c_name = self.plate_no.text().strip() or "İsimsiz Dış Müşteri"

        id_date = self.issue_date.date()
        issue_date_str = f"{id_date.year():04d}-{id_date.month():02d}-{id_date.day():02d}"

        ed_date = self.end_date.date()
        end_date_str = f"{ed_date.year():04d}-{ed_date.month():02d}-{ed_date.day():02d}"

        curr = self.currency_combo.currentData() or "TRY"
        orig = round(self.premium.value(), 2)
        rate = 1.0 if curr == "TRY" else round(self.rate_spin.value(), 4)
        base_tl = round(orig * rate, 2)

        return {
            'customer_name': c_name,
            'tc_no': self.tc_no.text().strip(),
            'phone': self.phone.text().strip(),
            'plate_no': self.plate_no.text().strip().upper(),
            'ruhsat_no': self.ruhsat_no.text().strip().upper(),
            'chassis_no': self.chassis_no.text().strip().upper(),
            'policy_type': self.policy_type_combo.currentText(),
            'insurance_company': self.company_combo.currentText(),
            'policy_no': self.policy_no.text().strip(),
            'issue_date': issue_date_str,
            'end_date': end_date_str,
            'premium': base_tl,
            'currency': curr,
            'original_amount': orig,
            'exchange_rate': rate,
            'notes': self.notes.toPlainText().strip(),
            'source_pdf_path': self.selected_pdf_path,
        }
