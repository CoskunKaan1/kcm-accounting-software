from datetime import datetime
from PyQt6 import QtWidgets, QtCore
from PyQt6.QtWidgets import QMessageBox, QFileDialog
from constants import INSURANCE_COMPANIES, POLICY_TYPES
from utils.qr_scanner import read_qr_from_image, parse_ruhsat_qr


class TransactionDialog(QtWidgets.QDialog):
    def __init__(self, parent=None, customer_id=None, transaction=None, default_plate="", default_ruhsat=""):
        super().__init__(parent)
        self.setWindowTitle("Poliçe / İşlem Düzenle" if transaction else "Yeni Poliçe / İşlem Ekle")
        self.customer_id = customer_id
        self.transaction = transaction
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

        # 📷 Ruhsat QR Butonu
        qr_box = QtWidgets.QFrame()
        qr_box.setObjectName("statCard")
        qr_bg = "rgba(56, 139, 253, 0.12)" if is_dark else "rgba(9, 105, 218, 0.06)"
        qr_border = "#388bfd" if is_dark else "#0969da"
        qr_box.setStyleSheet(
            f"QFrame#statCard {{ background-color: {qr_bg}; "
            f"border: 1.5px dashed {qr_border}; border-radius: 8px; padding: 6px; }}"
        )
        qr_layout = QtWidgets.QVBoxLayout(qr_box)
        qr_layout.setContentsMargins(12, 10, 12, 10)
        qr_layout.setSpacing(6)

        qr_top_row = QtWidgets.QHBoxLayout()
        qr_icon_lbl = QtWidgets.QLabel("📷")
        qr_icon_lbl.setStyleSheet("font-size: 18pt;")

        qr_text_layout = QtWidgets.QVBoxLayout()
        qr_text_layout.setSpacing(2)
        qr_title = QtWidgets.QLabel("<b>Ruhsat QR Kod / Görseli ile Otomatik Doldur</b>")
        qr_title.setStyleSheet(f"font-size: 10pt; color: {'#58a6ff' if is_dark else '#0969da'};")
        qr_sub = QtWidgets.QLabel("Ruhsat görselinden <b>Araç Plakası, Ruhsat No ve Şasi No</b> otomatik gelsin.")
        qr_sub.setStyleSheet(f"font-size: 8.5pt; color: {'#8b949e' if is_dark else '#57606a'};")
        qr_sub.setWordWrap(True)
        qr_text_layout.addWidget(qr_title)
        qr_text_layout.addWidget(qr_sub)

        qr_btn = QtWidgets.QPushButton("📷 Ruhsat Seç")
        qr_btn.setObjectName("primaryBtn")
        qr_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        qr_btn.clicked.connect(self._scan_ruhsat_qr)

        qr_top_row.addWidget(qr_icon_lbl)
        qr_top_row.addLayout(qr_text_layout, 1)
        qr_top_row.addWidget(qr_btn)
        qr_layout.addLayout(qr_top_row)

        self.qr_status_lbl = QtWidgets.QLabel("")
        self.qr_status_lbl.setStyleSheet("font-size: 8.5pt; font-weight: bold; color: #1a7f37; padding-left: 4px;")
        self.qr_status_lbl.setVisible(False)
        qr_layout.addWidget(self.qr_status_lbl)

        content_layout.addWidget(qr_box)

        layout = QtWidgets.QFormLayout()
        layout.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        layout.setSpacing(8)

        self.type_combo = QtWidgets.QComboBox()
        self.type_combo.addItem("📋 Poliçe Kesimi (Müşteriye Borç Yaz)", "expense")
        self.type_combo.addItem("💰 Tahsilat / Ödeme Alma (Alacak)", "income")
        self.type_combo.currentIndexChanged.connect(self._on_type_changed)

        self.amount = QtWidgets.QDoubleSpinBox()
        self.amount.setMaximum(1e9)
        self.amount.setPrefix("₺ ")
        self.amount.setDecimals(2)

        self.policy_type_combo = QtWidgets.QComboBox()
        for pt in POLICY_TYPES:
            self.policy_type_combo.addItem(pt)

        self.company_combo = QtWidgets.QComboBox()
        for comp in INSURANCE_COMPANIES:
            self.company_combo.addItem(comp)

        self.policy_no = QtWidgets.QLineEdit()
        self.policy_no.setPlaceholderText("Poliçe No (örn: 12345678/0)")

        self.plate_no = QtWidgets.QLineEdit()
        self.plate_no.setPlaceholderText("Araç Plakası (örn: 34 ABC 123)")
        if default_plate:
            self.plate_no.setText(default_plate)

        self.ruhsat_no = QtWidgets.QLineEdit()
        self.ruhsat_no.setPlaceholderText("Ruhsat Belge No (örn: AA 123456)")
        if default_ruhsat:
            self.ruhsat_no.setText(default_ruhsat)

        self.payment_combo = QtWidgets.QComboBox()
        self.payment_combo.addItem("Nakit", "cash")
        self.payment_combo.addItem("Kredi Kartı", "card")
        self.payment_combo.addItem("Havale / EFT", "transfer")

        self.date = QtWidgets.QDateEdit()
        self.date.setDate(QtCore.QDate.currentDate())
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("dd.MM.yyyy")

        self.end_date = QtWidgets.QDateEdit()
        self.end_date.setDate(QtCore.QDate.currentDate().addYears(1))
        self.end_date.setCalendarPopup(True)
        self.end_date.setDisplayFormat("dd.MM.yyyy")

        self.desc = QtWidgets.QLineEdit()
        self.desc.setPlaceholderText("İşlem Açıklaması / Notu...")

        layout.addRow("İşlem Türü:", self.type_combo)
        layout.addRow("Tutar:", self.amount)
        self.policy_type_row = layout.rowCount()
        layout.addRow("Poliçe Türü:", self.policy_type_combo)
        layout.addRow("Sigorta Şirketi:", self.company_combo)
        layout.addRow("Poliçe Numarası:", self.policy_no)
        layout.addRow("Araç Plakası:", self.plate_no)
        layout.addRow("Ruhsat Seri No:", self.ruhsat_no)
        layout.addRow("Ödeme Şekli:", self.payment_combo)
        layout.addRow("İşlem Tarihi:", self.date)
        self.end_date_row = layout.rowCount()
        layout.addRow("Vade Bitiş Tarihi:", self.end_date)
        layout.addRow("Açıklama:", self.desc)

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

        if transaction:
            self.amount.setValue(abs(transaction['amount']))
            self.desc.setText(transaction.get('description', '') or '')
            idx = self.type_combo.findData(transaction.get('transaction_type', 'expense'))
            if idx >= 0: self.type_combo.setCurrentIndex(idx)
            pidx = self.payment_combo.findData(transaction.get('payment_type', 'cash'))
            if pidx >= 0: self.payment_combo.setCurrentIndex(pidx)

            if transaction.get('policy_type'):
                c_idx = self.policy_type_combo.findText(transaction['policy_type'])
                if c_idx >= 0: self.policy_type_combo.setCurrentIndex(c_idx)
            if transaction.get('insurance_company'):
                c_idx = self.company_combo.findText(transaction['insurance_company'])
                if c_idx >= 0: self.company_combo.setCurrentIndex(c_idx)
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
                except Exception:
                    pass

            if transaction.get('end_date'):
                try:
                    d = datetime.strptime(transaction['end_date'][:10], "%Y-%m-%d")
                    self.end_date.setDate(QtCore.QDate(d.year, d.month, d.day))
                except Exception:
                    pass

        self._on_type_changed()

    def _on_type_changed(self):
        is_policy = self.type_combo.currentData() == 'expense'
        self.policy_type_combo.setEnabled(is_policy)
        self.company_combo.setEnabled(is_policy)
        self.policy_no.setEnabled(is_policy)
        self.end_date.setEnabled(is_policy)

    def _scan_ruhsat_qr(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Ruhsat Fotoğrafı veya QR Kod Seç", "",
            "Resim Dosyaları (*.png *.jpg *.jpeg *.bmp *.webp *.jfif);;Tüm Dosyalar (*)"
        )
        if not file_path:
            return

        qr_text, err = read_qr_from_image(file_path)
        if not qr_text:
            self.qr_status_lbl.setText("❌ Görselde QR kod tespit edilemedi.")
            self.qr_status_lbl.setStyleSheet("color: #cf222e; font-size: 8.5pt; font-weight: bold;")
            self.qr_status_lbl.setVisible(True)
            QMessageBox.warning(
                self, "QR Kod Okunamadı",
                f"{err or 'Görselde QR kod tespit edilemedi.'}\n\n"
                "💡 İpucu: Fotoğrafın net, düz ve iyi aydınlatılmış olduğundan emin olun."
            )
            return

        parsed = parse_ruhsat_qr(qr_text)
        filled_labels = []
        highlight_style = "border: 1.5px solid #2ea043; background-color: rgba(46, 160, 67, 0.08);"

        if parsed.get('plate_no'):
            self.plate_no.setText(parsed['plate_no'])
            self.plate_no.setStyleSheet(highlight_style)
            filled_labels.append(f"<b>Araç Plakası:</b> {parsed['plate_no']}")
        if parsed.get('ruhsat_no'):
            self.ruhsat_no.setText(parsed['ruhsat_no'])
            self.ruhsat_no.setStyleSheet(highlight_style)
            filled_labels.append(f"<b>Ruhsat No:</b> {parsed['ruhsat_no']}")
        if parsed.get('chassis_no'):
            cur_desc = self.desc.text().strip()
            chassis_str = f"Şasi No: {parsed['chassis_no']}"
            if chassis_str not in cur_desc:
                self.desc.setText(f"{cur_desc} {chassis_str}".strip())
                self.desc.setStyleSheet(highlight_style)
            filled_labels.append(f"<b>{chassis_str}</b>")

        if filled_labels:
            self.qr_status_lbl.setText(f"✅ {len(filled_labels)} adet bilgi başarıyla aktarıldı.")
            self.qr_status_lbl.setStyleSheet("color: #1a7f37; font-size: 8.5pt; font-weight: bold;")
            self.qr_status_lbl.setVisible(True)

            msg = QtWidgets.QMessageBox(self)
            msg.setWindowTitle("📷 Ruhsat Bilgileri Aktarıldı")
            msg.setIcon(QtWidgets.QMessageBox.Icon.Information)
            msg.setText("<h3>✅ Ruhsat Başarıyla Okundu</h3>")

            info_html = "<p>Aşağıdaki bilgiler otomatik olarak forma dolduruldu:</p><ul>"
            for item in filled_labels:
                info_html += f"<li>{item}</li>"
            info_html += "</ul>"

            msg.setInformativeText(info_html)
            msg.setDetailedText(f"Okunan Ham QR Kod Metni:\n{qr_text}")
            msg.exec()
        else:
            self.qr_status_lbl.setText("⚠️ QR okundu ancak araç/ruhsat bilgisi bulunamadı.")
            self.qr_status_lbl.setStyleSheet("color: #d97706; font-size: 8.5pt; font-weight: bold;")
            self.qr_status_lbl.setVisible(True)

            msg = QtWidgets.QMessageBox(self)
            msg.setWindowTitle("QR Kod Okundu")
            msg.setIcon(QtWidgets.QMessageBox.Icon.Warning)
            msg.setText("<h3>QR Kod Okundu</h3>")
            msg.setInformativeText(
                "QR kod çözümlendi fakat standart ruhsat formatında alanlar (Plaka, Ruhsat No) otomatik ayrıştırılamadı.\n\n"
                "Ham metni 'Ayrıntıları Göster' butonuna basarak inceleyebilirsiniz."
            )
            msg.setDetailedText(f"Okunan Ham Metin:\n{qr_text}")
            msg.exec()

    def get_data(self):
        is_policy = self.type_combo.currentData() == 'expense'
        d = self.date.date()
        date_str = f"{d.year():04d}-{d.month():02d}-{d.day():02d} {datetime.now().strftime('%H:%M:%S')}"
        ed = self.end_date.date()
        end_date_str = f"{ed.year():04d}-{ed.month():02d}-{ed.day():02d}" if is_policy else None

        return {
            'amount': self.amount.value(),
            'description': self.desc.text().strip(),
            'transaction_type': self.type_combo.currentData(),
            'payment_type': self.payment_combo.currentData(),
            'date': date_str,
            'policy_type': self.policy_type_combo.currentText() if is_policy else None,
            'insurance_company': self.company_combo.currentText() if is_policy else None,
            'policy_no': self.policy_no.text().strip() if is_policy else None,
            'plate_no': self.plate_no.text().strip().upper() if self.plate_no.text().strip() else None,
            'ruhsat_no': self.ruhsat_no.text().strip().upper() if self.ruhsat_no.text().strip() else None,
            'end_date': end_date_str
        }
