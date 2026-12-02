import html as html_lib
import urllib.parse
import webbrowser
from PyQt6 import QtWidgets
from constants import DEFAULT_WHATSAPP_TEMPLATES
from utils.formatting import safe_format_template
from utils.whatsapp import clean_phone_for_whatsapp
from ui.icons import get_icon, get_pixmap
from ui.theme import get_tokens


class WhatsAppDialog(QtWidgets.QDialog):
    """WhatsApp mesaj gönderme ve Ayarlar'dan düzenlenebilir şablon seçme diyaloğu."""

    TEMPLATES = DEFAULT_WHATSAPP_TEMPLATES

    def __init__(self, parent=None, customer_name="", phone="", debt_str="", plate="", policy_type="", end_date="", has_debt=None):
        super().__init__(parent)
        self.setWindowTitle(f"WhatsApp İletişimi — {customer_name}")
        self.setMinimumWidth(520)
        self.setMinimumHeight(440)

        db = getattr(parent, 'db', None)
        is_dark = getattr(parent, 'is_dark_mode', False) if parent else False
        tokens = get_tokens(is_dark)

        self.templates = db.get_whatsapp_templates() if db else dict(DEFAULT_WHATSAPP_TEMPLATES)
        profile = db.get_agency_profile() if db else {"agency_name": "KCM Sigorta", "phone": ""}
        self.agency_name = profile.get("agency_name", "KCM Sigorta") or "KCM Sigorta"
        self.agency_phone = profile.get("phone", "")

        self.customer_name = customer_name
        self.phone = phone
        self.debt_str = debt_str or "₺ 0,00"
        self.plate = plate or "—"
        self.policy_type = policy_type or "Sigorta"
        self.end_date = end_date or "yakın bir tarih"

        if has_debt is None:
            has_debt = bool(debt_str and debt_str.strip() not in ("", "₺ 0,00", "0", "0,00"))

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        info_card = QtWidgets.QFrame()
        info_card.setObjectName("statCard")
        info_lay = QtWidgets.QHBoxLayout(info_card)
        info_lay.setContentsMargins(12, 9, 12, 9)

        u_icon = QtWidgets.QLabel()
        u_icon.setPixmap(get_pixmap("user", color=tokens["accent"], size=18))
        info_lay.addWidget(u_icon)

        c_lbl = QtWidgets.QLabel(f"<b>{html_lib.escape(self.customer_name)}</b>")
        c_lbl.setProperty("role", "sectionTitle")
        self.p_edit = QtWidgets.QLineEdit(self.phone)
        self.p_edit.setPlaceholderText("Telefon No (05...)")
        self.p_edit.setMaximumWidth(175)
        info_lay.addWidget(c_lbl)
        info_lay.addStretch()
        info_lay.addWidget(QtWidgets.QLabel("Telefon:"))
        info_lay.addWidget(self.p_edit)
        layout.addWidget(info_card)

        tmpl_lay = QtWidgets.QHBoxLayout()
        tmpl_lay.addWidget(QtWidgets.QLabel("Şablon Seç:"))
        self.tmpl_combo = QtWidgets.QComboBox()
        for k, (title, _) in self.templates.items():
            self.tmpl_combo.addItem(title, k)
        self.tmpl_combo.currentIndexChanged.connect(self._apply_template)
        tmpl_lay.addWidget(self.tmpl_combo, 1)
        layout.addLayout(tmpl_lay)

        layout.addWidget(QtWidgets.QLabel("Mesaj Metni (Düzenlenebilir):"))
        self.msg_edit = QtWidgets.QTextEdit()
        layout.addWidget(self.msg_edit, 1)

        btn_lay = QtWidgets.QHBoxLayout()
        cancel_btn = QtWidgets.QPushButton("Kapat")
        cancel_btn.clicked.connect(self.reject)

        self.send_btn = QtWidgets.QPushButton(" WhatsApp ile Gönder")
        self.send_btn.setIcon(get_icon("whatsapp", color="#ffffff", size=15))
        self.send_btn.setObjectName("whatsappBtn")
        self.send_btn.clicked.connect(self._open_whatsapp)

        btn_lay.addWidget(cancel_btn)
        btn_lay.addStretch()
        btn_lay.addWidget(self.send_btn)
        layout.addLayout(btn_lay)

        if not has_debt:
            idx = self.tmpl_combo.findData("bilgi_mesaji")
            if idx >= 0:
                self.tmpl_combo.setCurrentIndex(idx)
        self._apply_template()

    def _apply_template(self):
        key = self.tmpl_combo.currentData()
        if key in self.templates:
            _, tmpl_text = self.templates[key]
            text = safe_format_template(
                tmpl_text,
                ad_soyad=self.customer_name,
                bakiye=self.debt_str,
                plaka=self.plate,
                police_turu=self.policy_type,
                vade_tarihi=self.end_date,
                acente_adi=self.agency_name,
                acente_telefon=self.agency_phone,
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
