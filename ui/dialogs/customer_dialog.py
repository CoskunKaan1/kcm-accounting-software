from PyQt6 import QtWidgets, QtGui, QtCore
from PyQt6.QtWidgets import QMessageBox, QFileDialog
from utils.qr_scanner import read_qr_from_image, parse_ruhsat_qr


class CustomerDialog(QtWidgets.QDialog):
    def __init__(self, parent=None, customer=None):
        super().__init__(parent)
        self.setWindowTitle("Müşteri Düzenle" if customer else "Yeni Müşteri Ekle")
        self.setMinimumWidth(540)

        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setSpacing(10)

        is_dark = getattr(parent, 'is_dark_mode', False) if parent else False

        # 📷 Ruhsat QR Kod ile Otomatik Doldurma Kartı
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
        qr_sub = QtWidgets.QLabel("Ruhsat görselini seçin; <b>Ad, Soyad, TC, Plaka ve Ruhsat No</b> otomatik gelsin.")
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

        main_layout.addWidget(qr_box)

        layout = QtWidgets.QFormLayout()
        layout.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        layout.setSpacing(8)

        self.first = QtWidgets.QLineEdit()
        self.first.setPlaceholderText("Müşteri Adı...")
        self.last = QtWidgets.QLineEdit()
        self.last.setPlaceholderText("Müşteri Soyadı...")
        self.tc_no = QtWidgets.QLineEdit()
        self.tc_no.setPlaceholderText("11 Haneli TC Kimlik No...")
        self.phone = QtWidgets.QLineEdit()
        self.phone.setPlaceholderText("Örn: 0532 123 45 67")
        self.plate_no = QtWidgets.QLineEdit()
        self.plate_no.setPlaceholderText("Örn: 34 ABC 123")
        self.ruhsat_no = QtWidgets.QLineEdit()
        self.ruhsat_no.setPlaceholderText("Örn: AA 123456")
        self.address = QtWidgets.QTextEdit()
        self.address.setPlaceholderText("Adres...")
        self.address.setMaximumHeight(45)
        self.notes = QtWidgets.QTextEdit()
        self.notes.setPlaceholderText("Notlar...")
        self.notes.setMaximumHeight(45)
        self.debt = QtWidgets.QDoubleSpinBox()
        self.debt.setMaximum(1e9)
        self.debt.setPrefix("₺ ")
        self.debt.setDecimals(2)

        layout.addRow("Adı:", self.first)
        layout.addRow("Soyadı:", self.last)
        layout.addRow("TC Kimlik No:", self.tc_no)
        layout.addRow("Telefon:", self.phone)
        layout.addRow("Araç Plakası:", self.plate_no)
        layout.addRow("Ruhsat Seri/Sıra No:", self.ruhsat_no)
        layout.addRow("Adres:", self.address)
        layout.addRow("Notlar:", self.notes)
        layout.addRow("Açılış Borcu:", self.debt)
        main_layout.addLayout(layout)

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

        if customer:
            self.first.setText(customer.get('first_name', ''))
            self.last.setText(customer.get('last_name', ''))
            if customer.get('tc_no'):
                self.tc_no.setText(str(customer.get('tc_no')))
            self.phone.setText(customer.get('phone', '') or '')
            self.plate_no.setText(customer.get('plate_no', '') or '')
            self.ruhsat_no.setText(customer.get('ruhsat_no', '') or '')
            self.address.setPlainText(customer.get('address', '') or '')
            self.notes.setPlainText(customer.get('notes', '') or '')
            self.debt.setValue(customer.get('debt', 0))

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

        if parsed.get('first_name'):
            self.first.setText(parsed['first_name'])
            self.first.setStyleSheet(highlight_style)
            filled_labels.append(f"<b>Adı:</b> {parsed['first_name']}")
        if parsed.get('last_name'):
            self.last.setText(parsed['last_name'])
            self.last.setStyleSheet(highlight_style)
            filled_labels.append(f"<b>Soyadı:</b> {parsed['last_name']}")
        if parsed.get('tc_no'):
            self.tc_no.setText(parsed['tc_no'])
            self.tc_no.setStyleSheet(highlight_style)
            filled_labels.append(f"<b>TC Kimlik No:</b> {parsed['tc_no']}")
        if parsed.get('plate_no'):
            self.plate_no.setText(parsed['plate_no'])
            self.plate_no.setStyleSheet(highlight_style)
            filled_labels.append(f"<b>Araç Plakası:</b> {parsed['plate_no']}")
        if parsed.get('ruhsat_no'):
            self.ruhsat_no.setText(parsed['ruhsat_no'])
            self.ruhsat_no.setStyleSheet(highlight_style)
            filled_labels.append(f"<b>Ruhsat No:</b> {parsed['ruhsat_no']}")
        if parsed.get('chassis_no'):
            current_notes = self.notes.toPlainText().strip()
            chassis_str = f"Şasi No: {parsed['chassis_no']}"
            if chassis_str not in current_notes:
                self.notes.setPlainText((current_notes + "\n" + chassis_str).strip())
                self.notes.setStyleSheet(highlight_style)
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

            missing = []
            if not parsed.get('first_name'): missing.append("İsim")
            if not parsed.get('last_name'): missing.append("Soyisim")
            if not parsed.get('tc_no'): missing.append("TC Kimlik No")
            if missing:
                info_html += f"<p style='color:#57606a;'><small>ℹ️ <i>{', '.join(missing)}</i> QR içeriğinde bulunamadıysa lütfen el ile doldurunuz.</small></p>"

            msg.setInformativeText(info_html)
            msg.setDetailedText(f"Okunan Ham QR Kod Metni:\n{qr_text}")
            msg.exec()
        else:
            self.qr_status_lbl.setText("⚠️ QR okundu ancak standart ruhsat alanı bulunamadı.")
            self.qr_status_lbl.setStyleSheet("color: #d97706; font-size: 8.5pt; font-weight: bold;")
            self.qr_status_lbl.setVisible(True)

            msg = QtWidgets.QMessageBox(self)
            msg.setWindowTitle("QR Kod Okundu")
            msg.setIcon(QtWidgets.QMessageBox.Icon.Warning)
            msg.setText("<h3>QR Kod Okundu</h3>")
            msg.setInformativeText(
                "QR kod çözümlendi fakat standart ruhsat formatında alanlar (Plaka, İsim, Ruhsat No) otomatik ayrıştırılamadı.\n\n"
                "Ham metni 'Ayrıntıları Göster' butonuna basarak inceleyebilirsiniz."
            )
            msg.setDetailedText(f"Okunan Ham Metin:\n{qr_text}")
            msg.exec()

    def get_data(self):
        return {
            'first_name': self.first.text().strip(),
            'last_name': self.last.text().strip(),
            'tc_no': self.tc_no.text().strip(),
            'phone': self.phone.text().strip(),
            'plate_no': self.plate_no.text().strip().upper(),
            'ruhsat_no': self.ruhsat_no.text().strip().upper(),
            'address': self.address.toPlainText().strip(),
            'notes': self.notes.toPlainText().strip(),
            'debt': self.debt.value()
        }
