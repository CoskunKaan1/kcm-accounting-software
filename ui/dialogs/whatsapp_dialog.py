import urllib.parse
import webbrowser
from PyQt6 import QtWidgets, QtCore
from utils.whatsapp import clean_phone_for_whatsapp


class WhatsAppDialog(QtWidgets.QDialog):
    """WhatsApp mesaj gönderme ve şablon seçme diyaloğu."""

    TEMPLATES = {
        "odeme_hatirlatma": (
            "Ödeme Hatırlatma",
            "Sayın {ad_soyad},\n\nKCM Sigorta nezdindeki poliçenize ait {bakiye} tutarındaki vadesi gelen ödemenizi hatırlatmak isteriz.\n\nBilgi ve destek için bizimle iletişime geçebilirsiniz.\nİyi günler dileriz.\n\nKCM Sigorta"
        ),
        "police_yenileme": (
            "Poliçe Yenileme / Vade Bildirimi",
            "Sayın {ad_soyad},\n\n{plaka} plakalı aracınıza ait {police_turu} poliçenizin bitiş tarihi ({vade_tarihi}) yaklaşmaktadır. Aracınızın güvencesiz kalmaması ve en uygun teklifler için lütfen bizimle iletişime geçiniz.\n\nKCM Sigorta"
        ),
        "dis_police_teklif": (
            "Dış Poliçe Yenileme / Özel Teklif",
            "Sayın {ad_soyad},\n\n{plaka} plakalı aracınıza ait {police_turu} poliçenizin bitiş tarihi ({vade_tarihi}) yaklaşmaktadır.\n\nKCM Sigorta olarak aracınız için en avantajlı fiyat ve en geniş teminatlı yenileme teklifinizi hazırladık.\n\nDetaylı bilgi ve teklifimizi iletmemiz için bize bu numaradan ulaşabilirsiniz.\n\nİyi günler dileriz.\nKCM Sigorta"
        ),
        "bilgi_mesaji": (
            "Genel Bilgilendirme",
            "Sayın {ad_soyad},\n\nKCM Sigorta olarak poliçe ve işlemlerinizle ilgili her zaman yanınızdayız. Sorularınız için bu numaradan bize ulaşabilirsiniz.\n\nİyi günler dileriz.\nKCM Sigorta"
        )
    }

    def __init__(self, parent=None, customer_name="", phone="", debt_str="", plate="", policy_type="", end_date=""):
        super().__init__(parent)
        self.setWindowTitle(f"WhatsApp İletişimi — {customer_name}")
        self.setMinimumWidth(520)
        self.setMinimumHeight(440)

        self.customer_name = customer_name
        self.phone = phone
        self.debt_str = debt_str
        self.plate = plate or "—"
        self.policy_type = policy_type or "Sigorta"
        self.end_date = end_date or "yakın bir tarih"

        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(12)

        # Müşteri ve Telefon Bilgi Kartı
        info_card = QtWidgets.QFrame()
        info_card.setObjectName("statCard")
        info_lay = QtWidgets.QHBoxLayout(info_card)
        info_lay.setContentsMargins(10, 8, 10, 8)
        c_lbl = QtWidgets.QLabel(f"👤 <b>{self.customer_name}</b>")
        c_lbl.setStyleSheet("font-size: 10pt;")
        self.p_edit = QtWidgets.QLineEdit(self.phone)
        self.p_edit.setPlaceholderText("Telefon No (905...)")
        self.p_edit.setMaximumWidth(160)
        info_lay.addWidget(c_lbl)
        info_lay.addStretch()
        info_lay.addWidget(QtWidgets.QLabel("Tel:"))
        info_lay.addWidget(self.p_edit)
        layout.addWidget(info_card)

        # Şablon Seçici
        tmpl_lay = QtWidgets.QHBoxLayout()
        tmpl_lay.addWidget(QtWidgets.QLabel("📋 Şablon Seç:"))
        self.tmpl_combo = QtWidgets.QComboBox()
        for k, (title, _) in self.TEMPLATES.items():
            self.tmpl_combo.addItem(title, k)
        self.tmpl_combo.currentIndexChanged.connect(self._apply_template)
        tmpl_lay.addWidget(self.tmpl_combo, 1)
        layout.addLayout(tmpl_lay)

        # Mesaj Metin Alanı
        layout.addWidget(QtWidgets.QLabel("Mesaj Metni (Düzenlenebilir):"))
        self.msg_edit = QtWidgets.QTextEdit()
        self.msg_edit.setFont(self.font())
        layout.addWidget(self.msg_edit, 1)

        # Butonlar
        btn_lay = QtWidgets.QHBoxLayout()
        cancel_btn = QtWidgets.QPushButton("Kapat")
        cancel_btn.clicked.connect(self.reject)

        self.send_btn = QtWidgets.QPushButton("💬 WhatsApp ile Gönder")
        self.send_btn.setObjectName("whatsappBtn")
        self.send_btn.clicked.connect(self._open_whatsapp)

        btn_lay.addWidget(cancel_btn)
        btn_lay.addStretch()
        btn_lay.addWidget(self.send_btn)
        layout.addLayout(btn_lay)

        self._apply_template()

    def _apply_template(self):
        key = self.tmpl_combo.currentData()
        if key in self.TEMPLATES:
            _, tmpl_text = self.TEMPLATES[key]
            text = tmpl_text.format(
                ad_soyad=self.customer_name,
                bakiye=self.debt_str,
                plaka=self.plate,
                police_turu=self.policy_type,
                vade_tarihi=self.end_date
            )
            self.msg_edit.setPlainText(text)

    def _open_whatsapp(self):
        raw_phone = self.p_edit.text().strip()
        clean_phone = clean_phone_for_whatsapp(raw_phone)
        if not clean_phone:
            QtWidgets.QMessageBox.warning(self, "Geçersiz Telefon", "Lütfen geçerli bir telefon numarası girin.")
            return

        msg = self.msg_edit.toPlainText().strip()
        if not msg:
            QtWidgets.QMessageBox.warning(self, "Boş Mesaj", "Gönderilecek mesaj metni boş olamaz.")
            return

        encoded_msg = urllib.parse.quote(msg)
        wa_url = f"https://web.whatsapp.com/send?phone={clean_phone}&text={encoded_msg}"
        webbrowser.open(wa_url)
        self.accept()
