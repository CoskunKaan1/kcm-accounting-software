from datetime import datetime
from PyQt6 import QtWidgets, QtCore
from PyQt6.QtWidgets import QMessageBox, QFileDialog
from constants import INSURANCE_COMPANIES, POLICY_TYPES
from utils.policy_pdf_parser import parse_policy_pdf


class ExternalPolicyDialog(QtWidgets.QDialog):
    def __init__(self, parent=None, policy=None, initial_pdf_data=None):
        super().__init__(parent)
        self.setWindowTitle("Dış Poliçe Düzenle" if policy else "Yeni Dış Poliçe Ekle / PDF Yükle")
        self.policy = policy
        self.setMinimumWidth(500)
        self.setMinimumHeight(450)
        self.resize(580, 640)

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

        is_dark = getattr(parent, 'is_dark_mode', False) if parent else False

        # 📄 PDF Tarama Kartı
        pdf_box = QtWidgets.QFrame()
        pdf_box.setObjectName("statCard")
        pdf_bg = "rgba(56, 139, 253, 0.12)" if is_dark else "rgba(9, 105, 218, 0.06)"
        pdf_border = "#388bfd" if is_dark else "#0969da"
        pdf_box.setStyleSheet(
            f"QFrame#statCard {{ background-color: {pdf_bg}; "
            f"border: 1.5px dashed {pdf_border}; border-radius: 8px; padding: 6px; }}"
        )
        pdf_layout = QtWidgets.QVBoxLayout(pdf_box)
        pdf_layout.setContentsMargins(12, 10, 12, 10)
        pdf_layout.setSpacing(6)

        pdf_top_row = QtWidgets.QHBoxLayout()
        pdf_icon_lbl = QtWidgets.QLabel("📄")
        pdf_icon_lbl.setStyleSheet("font-size: 18pt;")

        pdf_text_layout = QtWidgets.QVBoxLayout()
        pdf_text_layout.setSpacing(2)
        pdf_title = QtWidgets.QLabel("<b>Kesilmiş Poliçe PDF'inden Otomatik Aktar</b>")
        pdf_title.setStyleSheet(f"font-size: 10pt; color: {'#58a6ff' if is_dark else '#0969da'};")
        pdf_sub = QtWidgets.QLabel("Poliçe PDF dosyasını seçin; Müşteri, Şirket, Plaka, Vade ve Prim otomatik gelsin.")
        pdf_sub.setStyleSheet(f"font-size: 8.5pt; color: {'#8b949e' if is_dark else '#57606a'};")
        pdf_sub.setWordWrap(True)
        pdf_text_layout.addWidget(pdf_title)
        pdf_text_layout.addWidget(pdf_sub)

        pdf_btn = QtWidgets.QPushButton("📄 PDF Seç")
        pdf_btn.setObjectName("primaryBtn")
        pdf_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        pdf_btn.clicked.connect(self._scan_policy_pdf)

        pdf_top_row.addWidget(pdf_icon_lbl)
        pdf_top_row.addLayout(pdf_text_layout, 1)
        pdf_top_row.addWidget(pdf_btn)
        pdf_layout.addLayout(pdf_top_row)

        self.pdf_status_lbl = QtWidgets.QLabel("")
        self.pdf_status_lbl.setStyleSheet("font-size: 8.5pt; font-weight: bold; color: #1a7f37; padding-left: 4px;")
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
        for pt in POLICY_TYPES:
            self.policy_type_combo.addItem(pt)

        self.company_combo = QtWidgets.QComboBox()
        self.company_combo.setEditable(True)
        for comp in INSURANCE_COMPANIES:
            self.company_combo.addItem(comp)

        self.policy_no = QtWidgets.QLineEdit()
        self.policy_no.setPlaceholderText("Poliçe Numarası...")

        self.premium = QtWidgets.QDoubleSpinBox()
        self.premium.setMaximum(1e9)
        self.premium.setPrefix("₺ ")
        self.premium.setDecimals(2)

        self.issue_date = QtWidgets.QDateEdit()
        self.issue_date.setDate(QtCore.QDate.currentDate())
        self.issue_date.setCalendarPopup(True)
        self.issue_date.setDisplayFormat("dd.MM.yyyy")

        self.end_date = QtWidgets.QDateEdit()
        self.end_date.setDate(QtCore.QDate.currentDate().addYears(1))
        self.end_date.setCalendarPopup(True)
        self.end_date.setDisplayFormat("dd.MM.yyyy")

        self.notes = QtWidgets.QLineEdit()
        self.notes.setPlaceholderText("Acente / Poliçe Notu...")

        layout.addRow("Müşteri Adı Soyadı:", self.customer_name)
        layout.addRow("TC Kimlik / VKN:", self.tc_no)
        layout.addRow("Telefon:", self.phone)
        layout.addRow("Araç Plakası:", self.plate_no)
        layout.addRow("Ruhsat Seri No:", self.ruhsat_no)
        layout.addRow("Şasi No:", self.chassis_no)
        layout.addRow("Poliçe Türü:", self.policy_type_combo)
        layout.addRow("Sigorta Şirketi:", self.company_combo)
        layout.addRow("Poliçe No:", self.policy_no)
        layout.addRow("Prim Tutarı:", self.premium)
        layout.addRow("Tanzim Tarihi:", self.issue_date)
        layout.addRow("Vade Bitiş Tarihi:", self.end_date)
        content_layout.addLayout(layout)
        scroll.setWidget(content_widget)
        main_layout.addWidget(scroll, 1)

        btn_layout = QtWidgets.QHBoxLayout()
        save_btn = QtWidgets.QPushButton("Kaydet")
        save_btn.setObjectName("successBtn")
        save_btn.clicked.connect(self.accept)
        cancel_btn = QtWidgets.QPushButton("Vazgeç")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addStretch()
        btn_layout.addWidget(cancel_btn)
        btn_layout.addWidget(save_btn)
        main_layout.addLayout(btn_layout)

        if policy:
            # Düzenleme modu
            self._fill_from_dict(policy)
        elif initial_pdf_data:
            self._fill_from_dict(initial_pdf_data, is_scan=True)

    def _fill_from_dict(self, data, is_scan=False):
        highlight_style = "border: 1.5px solid #2ea043; background-color: rgba(46, 160, 67, 0.08);"
        if data.get('customer_name'):
            self.customer_name.setText(data['customer_name'])
            if is_scan: self.customer_name.setStyleSheet(highlight_style)
        if data.get('tc_no'):
            self.tc_no.setText(str(data['tc_no']))
            if is_scan: self.tc_no.setStyleSheet(highlight_style)
        if data.get('phone'):
            self.phone.setText(str(data['phone']))
            if is_scan: self.phone.setStyleSheet(highlight_style)
        if data.get('plate_no'):
            self.plate_no.setText(data['plate_no'])
            if is_scan: self.plate_no.setStyleSheet(highlight_style)
        if data.get('ruhsat_no'):
            self.ruhsat_no.setText(data['ruhsat_no'])
            if is_scan: self.ruhsat_no.setStyleSheet(highlight_style)
        if data.get('chassis_no'):
            self.chassis_no.setText(data['chassis_no'])
            if is_scan: self.chassis_no.setStyleSheet(highlight_style)
        if data.get('policy_type'):
            idx = self.policy_type_combo.findText(data['policy_type'])
            if idx >= 0: self.policy_type_combo.setCurrentIndex(idx)
        if data.get('insurance_company'):
            idx = self.company_combo.findText(data['insurance_company'])
            if idx >= 0:
                self.company_combo.setCurrentIndex(idx)
            else:
                self.company_combo.setEditText(data['insurance_company'])
            if is_scan: self.company_combo.setStyleSheet(highlight_style)
        if data.get('policy_no'):
            self.policy_no.setText(data['policy_no'])
            if is_scan: self.policy_no.setStyleSheet(highlight_style)
        if data.get('premium'):
            self.premium.setValue(float(data['premium']))
            if is_scan: self.premium.setStyleSheet(highlight_style)
        if data.get('issue_date'):
            try:
                d = datetime.strptime(data['issue_date'][:10], "%Y-%m-%d")
                self.issue_date.setDate(QtCore.QDate(d.year, d.month, d.day))
            except Exception:
                pass
        if data.get('end_date'):
            try:
                d = datetime.strptime(data['end_date'][:10], "%Y-%m-%d")
                self.end_date.setDate(QtCore.QDate(d.year, d.month, d.day))
            except Exception:
                pass
        if data.get('notes'):
            self.notes.setText(data['notes'])

    def _scan_policy_pdf(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Kesilmiş Poliçe PDF'i Seç", "",
            "PDF Belgeleri (*.pdf);;Tüm Dosyalar (*)"
        )
        if not file_path:
            return

        parsed = parse_policy_pdf(file_path)
        if not parsed.get('success'):
            self.pdf_status_lbl.setText("❌ PDF okunamadı.")
            self.pdf_status_lbl.setStyleSheet("color: #cf222e; font-size: 8.5pt; font-weight: bold;")
            self.pdf_status_lbl.setVisible(True)
            QMessageBox.warning(self, "Hata", f"PDF okunamadı:\n{parsed.get('error', 'Bilinmeyen hata')}")
            return

        self._fill_from_dict(parsed, is_scan=True)

        filled = []
        if parsed.get('customer_name'): filled.append(f"<b>Müşteri:</b> {parsed['customer_name']}")
        if parsed.get('plate_no'): filled.append(f"<b>Plaka:</b> {parsed['plate_no']}")
        if parsed.get('insurance_company'): filled.append(f"<b>Şirket:</b> {parsed['insurance_company']}")
        if parsed.get('policy_type'): filled.append(f"<b>Branş:</b> {parsed['policy_type']}")
        if parsed.get('policy_no'): filled.append(f"<b>Poliçe No:</b> {parsed['policy_no']}")
        if parsed.get('end_date'): filled.append(f"<b>Vade Bitiş:</b> {parsed['end_date']}")
        if parsed.get('premium'): filled.append(f"<b>Prim:</b> ₺ {parsed['premium']:.2f}")

        if filled:
            self.pdf_status_lbl.setText(f"✅ {len(filled)} alan PDF'ten başarıyla aktarıldı.")
            self.pdf_status_lbl.setStyleSheet("color: #1a7f37; font-size: 8.5pt; font-weight: bold;")
            self.pdf_status_lbl.setVisible(True)

            msg = QMessageBox(self)
            msg.setWindowTitle("📄 Poliçe PDF'i Başarıyla Okundu")
            msg.setIcon(QMessageBox.Icon.Information)
            msg.setText("<h3>✅ Poliçe Bilgileri Ayrıştırıldı</h3>")
            info_html = "<p>PDF dosyasından aşağıdaki bilgiler otomatik çekildi:</p><ul>"
            for item in filled:
                info_html += f"<li>{item}</li>"
            info_html += "</ul><p><small style='color:#57606a;'>Lütfen bilgileri kontrol edip eksik alan varsa tamamlayınız.</small></p>"
            msg.setInformativeText(info_html)
            msg.exec()
        else:
            self.pdf_status_lbl.setText("⚠️ PDF okundu ancak standart alanlar tespit edilemedi.")
            self.pdf_status_lbl.setStyleSheet("color: #d97706; font-size: 8.5pt; font-weight: bold;")
            self.pdf_status_lbl.setVisible(True)

    def get_data(self):
        c_name = self.customer_name.text().strip()
        if not c_name:
            c_name = self.plate_no.text().strip() or "İsimsiz Dış Müşteri"

        id_date = self.issue_date.date()
        issue_date_str = f"{id_date.year():04d}-{id_date.month():02d}-{id_date.day():02d}"

        ed_date = self.end_date.date()
        end_date_str = f"{ed_date.year():04d}-{ed_date.month():02d}-{ed_date.day():02d}"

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
            'premium': self.premium.value(),
            'notes': self.notes.text().strip()
        }
