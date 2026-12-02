import html as html_lib
from PyQt6 import QtWidgets, QtCore
from PyQt6.QtWidgets import QMessageBox, QFileDialog
from utils.qr_scanner import read_qr_from_image, parse_ruhsat_qr
from utils.formatting import validate_tc_or_vkn
from ui.icons import get_icon, get_pixmap
from ui.theme import get_tokens


class CustomerDialog(QtWidgets.QDialog):
    def __init__(self, parent=None, customer=None):
        super().__init__(parent)
        self.setWindowTitle("Müşteri Düzenle" if customer else "Yeni Müşteri Ekle")
        self.setMinimumWidth(520)
        self.setMinimumHeight(460)
        self.resize(560, 610)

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
        content_layout.setContentsMargins(0, 0, 6, 0)
        content_layout.setSpacing(12)

        # Ruhsat QR Kod ile Otomatik Doldurma Kartı
        qr_box = QtWidgets.QFrame()
        qr_box.setObjectName("dropZoneCard")
        qr_layout = QtWidgets.QVBoxLayout(qr_box)
        qr_layout.setContentsMargins(12, 10, 12, 10)
        qr_layout.setSpacing(6)

        qr_top_row = QtWidgets.QHBoxLayout()
        qr_icon_lbl = QtWidgets.QLabel()
        qr_icon_lbl.setPixmap(get_pixmap("camera", color=tokens["accent"], size=22))

        qr_text_layout = QtWidgets.QVBoxLayout()
        qr_text_layout.setSpacing(2)
        qr_title = QtWidgets.QLabel("Ruhsat QR Kod / Görseli ile Otomatik Doldur")
        qr_title.setProperty("role", "sectionTitle")
        qr_sub = QtWidgets.QLabel("Ruhsat görselini seçin; Ad, Soyad, TC, Plaka ve Ruhsat No otomatik gelsin.")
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

        content_layout.addWidget(qr_box)

        layout = QtWidgets.QFormLayout()
        layout.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        layout.setSpacing(9)

        self.first = QtWidgets.QLineEdit()
        self.first.setPlaceholderText("Müşteri Adı...")
        self.last = QtWidgets.QLineEdit()
        self.last.setPlaceholderText("Müşteri Soyadı...")
        self.tc_no = QtWidgets.QLineEdit()
        self.tc_no.setPlaceholderText("11 Haneli TCKN veya 10 Haneli VKN...")
        self.phone = QtWidgets.QLineEdit()
        self.phone.setPlaceholderText("Örn: 0532 123 45 67")
        self.plate_no = QtWidgets.QLineEdit()
        self.plate_no.setPlaceholderText("Örn: 34 ABC 123")
        self.ruhsat_no = QtWidgets.QLineEdit()
        self.ruhsat_no.setPlaceholderText("Örn: AA 123456")
        self.address = QtWidgets.QTextEdit()
        self.address.setPlaceholderText("Adres...")
        self.address.setMaximumHeight(54)
        self.notes = QtWidgets.QTextEdit()
        self.notes.setPlaceholderText("Notlar...")
        self.notes.setMaximumHeight(54)

        self.debt = QtWidgets.QDoubleSpinBox()
        self.debt.setMinimum(-1e9)  # Avans (negatif bakiye) değerlerinin 0'a kırpılmasını önler
        self.debt.setMaximum(1e9)
        self.debt.setPrefix("₺ ")
        self.debt.setDecimals(2)

        layout.addRow("Adı *:", self.first)
        layout.addRow("Soyadı *:", self.last)
        layout.addRow("TC Kimlik / VKN:", self.tc_no)
        layout.addRow("Telefon:", self.phone)
        layout.addRow("Araç Plakası:", self.plate_no)
        layout.addRow("Ruhsat Seri/Sıra No:", self.ruhsat_no)
        layout.addRow("Adres:", self.address)
        layout.addRow("Notlar:", self.notes)
        debt_label = "Güncel Bakiye (+Borç / -Avans):" if customer else "Açılış Bakiyesi (+Borç / -Avans):"
        layout.addRow(debt_label, self.debt)

        content_layout.addLayout(layout)
        content_layout.addStretch()
        scroll.setWidget(content_widget)
        main_layout.addWidget(scroll, 1)

        btn_layout = QtWidgets.QHBoxLayout()
        save_btn = QtWidgets.QPushButton(" Kaydet")
        save_btn.setIcon(get_icon("check", color="#ffffff", size=15))
        save_btn.setObjectName("successBtn")
        save_btn.clicked.connect(self._on_save)
        cancel_btn = QtWidgets.QPushButton("Vazgeç")
        cancel_btn.setAutoDefault(False)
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
            self.debt.setValue(float(customer.get('debt', 0) or 0))

    @staticmethod
    def _mark_scanned(widget):
        widget.setProperty("scanned", True)
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _on_save(self):
        if not self.first.text().strip() or not self.last.text().strip():
            QMessageBox.warning(self, "Eksik Bilgi", "Lütfen müşterinin adını ve soyadını girin.")
            return
        ok, err_msg = validate_tc_or_vkn(self.tc_no.text())
        if not ok:
            reply = QMessageBox.question(
                self,
                "TC / Vergi No Kontrolü",
                f"{err_msg}\n\nYine de bu şekilde kaydetmek istiyor musunuz?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        self.accept()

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

        if parsed.get('first_name'):
            self.first.setText(parsed['first_name'])
            self._mark_scanned(self.first)
            filled_labels.append(f"<b>Adı:</b> {html_lib.escape(parsed['first_name'])}")
        if parsed.get('last_name'):
            self.last.setText(parsed['last_name'])
            self._mark_scanned(self.last)
            filled_labels.append(f"<b>Soyadı:</b> {html_lib.escape(parsed['last_name'])}")
        if parsed.get('tc_no'):
            self.tc_no.setText(parsed['tc_no'])
            self._mark_scanned(self.tc_no)
            filled_labels.append(f"<b>TC Kimlik No:</b> {html_lib.escape(parsed['tc_no'])}")
        if parsed.get('plate_no'):
            self.plate_no.setText(parsed['plate_no'])
            self._mark_scanned(self.plate_no)
            filled_labels.append(f"<b>Araç Plakası:</b> {html_lib.escape(parsed['plate_no'])}")
        if parsed.get('ruhsat_no'):
            self.ruhsat_no.setText(parsed['ruhsat_no'])
            self._mark_scanned(self.ruhsat_no)
            filled_labels.append(f"<b>Ruhsat No:</b> {html_lib.escape(parsed['ruhsat_no'])}")
        if parsed.get('chassis_no'):
            current_notes = self.notes.toPlainText().strip()
            chassis_str = f"Şasi No: {parsed['chassis_no']}"
            if chassis_str not in current_notes:
                self.notes.setPlainText((current_notes + "\n" + chassis_str).strip())
                self._mark_scanned(self.notes)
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
            self.qr_status_lbl.setText("QR okundu ancak standart ruhsat alanı bulunamadı.")
            msg = QtWidgets.QMessageBox(self)
            msg.setWindowTitle("QR Kod Okundu")
            msg.setIcon(QtWidgets.QMessageBox.Icon.Warning)
            msg.setText("<h3>QR Kod Okundu</h3>")
            msg.setInformativeText("Standart ruhsat alanları otomatik ayrıştırılamadı. Ham metni ayrıntılardan inceleyebilirsiniz.")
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
            'debt': self.debt.value(),
        }
