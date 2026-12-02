import io
import os
from datetime import datetime
from PyQt6 import QtWidgets, QtCore, QtGui
from PyQt6.QtWidgets import QHeaderView, QMessageBox

from constants import (
    BACKUP_DIR,
    DEFAULT_COMMISSION_RATES,
    DEFAULT_WHATSAPP_TEMPLATES,
    SUPPORTED_CURRENCIES,
    TCMB_RATE_TYPES,
)
from utils.formatting import hash_pin
from utils.logger import get_logger
from utils.crypto_sync import decode_master_key, generate_master_key
from utils.turso_client import TursoClient, normalize_turso_url
from utils.cloud_sync import (
    CloudCredentials,
    InMemoryCredentialStore,
    KeyringCredentialStore,
    build_pairing_payload_json,
    create_cloud_sync_worker,
    load_cloud_credentials,
    save_cloud_credentials,
)
from ui.icons import get_icon, get_pixmap
from ui.theme import get_mono_font, get_tokens
from ui.widgets import SectionCard, ResponsiveToolbar, fade_in_widget

logger = get_logger(__name__)


class _TursoTestWorker(QtCore.QThread):
    result_ready = QtCore.pyqtSignal(bool, str)

    def __init__(self, url: str, token: str, timeout: float = 8.0, parent=None):
        super().__init__(parent)
        self._url = url
        self._token = token
        self._timeout = timeout

    def run(self):
        try:
            client = TursoClient(self._url, self._token, timeout=self._timeout)
            ok, msg = client.test_connection()
        except Exception as exc:
            ok = False
            msg = str(exc)
        if self._token:
            msg = msg.replace(self._token, "***")
        self.result_ready.emit(ok, msg)


class CloudPairingQrDialog(QtWidgets.QDialog):
    """Mobil uygulama eşleştirmesi için salt-okunur QR kod penceresi."""

    def __init__(self, parent=None, payload_json: str = "", tokens: dict | None = None):
        super().__init__(parent)
        self.tokens = tokens or getattr(parent, "tokens", None) or get_tokens(False)

        self.setWindowTitle("Mobil Cihaz QR Eşleştirme")
        self.setMinimumWidth(420)
        self.setWindowFlags(self.windowFlags() & ~QtCore.Qt.WindowType.WindowContextHelpButtonHint)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)

        top_row = QtWidgets.QHBoxLayout()
        top_row.setSpacing(10)
        icon_lbl = QtWidgets.QLabel()
        icon_lbl.setPixmap(get_pixmap("smartphone", color=self.tokens["accent"], size=24))
        top_row.addWidget(icon_lbl)

        title_col = QtWidgets.QVBoxLayout()
        title_col.setSpacing(2)
        title_lbl = QtWidgets.QLabel("Mobil Uygulama QR Eşleştirme")
        title_lbl.setProperty("role", "sectionTitle")
        sub_lbl = QtWidgets.QLabel(
            "Mobil uygulamada 'QR ile Eşleştir' ekranını açıp aşağıdaki kodu kameraya okutun."
        )
        sub_lbl.setProperty("role", "kpiSub")
        sub_lbl.setWordWrap(True)
        title_col.addWidget(title_lbl)
        title_col.addWidget(sub_lbl)
        top_row.addLayout(title_col, 1)
        layout.addLayout(top_row)

        import qrcode

        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=5,
            border=4,
        )
        qr.add_data(payload_json)
        qr.make(fit=True)
        pil_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
        buf = io.BytesIO()
        pil_img.save(buf, format="PNG")

        pixmap = QtGui.QPixmap()
        pixmap.loadFromData(buf.getvalue(), "PNG")
        self.qr_pixmap = pixmap

        self.qr_label = QtWidgets.QLabel()
        self.qr_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.qr_label.setPixmap(self.qr_pixmap)
        layout.addWidget(self.qr_label)

        self.warning_label = QtWidgets.QLabel(
            "GÜVENLİK UYARISI: Bu QR kod yalnızca salt-okunur (Read-Only) erişim ve şifre çözme "
            "anahtarınızı içerir. Read-Write (yazma) anahtarı kesinlikle eklenmez. "
            "Ekran görüntüsü paylaşmayın."
        )
        self.warning_label.setProperty("role", "infoBannerDanger")
        self.warning_label.setWordWrap(True)
        layout.addWidget(self.warning_label)

        btn_row = QtWidgets.QHBoxLayout()
        btn_row.addStretch()
        self.close_btn = QtWidgets.QPushButton("Kapat")
        self.close_btn.clicked.connect(self.accept)
        btn_row.addWidget(self.close_btn)
        layout.addLayout(btn_row)


class SettingsTabMixin:
    """Sekme 6: Ayarlar (Sol Kategori Listesi + SectionCard Mimarisi, TCMB, Profil, Komisyon, Şablon, Yedek & PIN)."""

    SETTINGS_CATEGORIES = [
        ("Döviz & TCMB", "globe"),
        ("Acente & Hedefler", "sliders"),
        ("Komisyon & Listeler", "percent"),
        ("WhatsApp Şablonları", "whatsapp"),
        ("Yedek & Güvenlik", "lock"),
    ]

    def setup_settings_tab(self):
        tab = QtWidgets.QWidget()
        self.tabs.addTab(tab, get_icon("settings", color=self.tokens["accent"], size=16), "Ayarlar")
        root_lay = QtWidgets.QHBoxLayout(tab)
        root_lay.setContentsMargins(2, 4, 2, 2)
        root_lay.setSpacing(14)

        # Sol Kategori Menüsü (Sekme-içinde-sekme karmaşasını çözer)
        self.settings_nav_list = QtWidgets.QListWidget()
        self.settings_nav_list.setObjectName("settingsNavList")
        self.settings_nav_list.setFixedWidth(218)
        self.settings_nav_list.setSpacing(2)
        for title, icon_name in self.SETTINGS_CATEGORIES:
            ic_col = self.tokens["whatsapp"] if icon_name == "whatsapp" else self.tokens["accent"]
            item = QtWidgets.QListWidgetItem(get_icon(icon_name, color=ic_col, size=16), f"  {title}")
            self.settings_nav_list.addItem(item)

        self.settings_stack = QtWidgets.QStackedWidget()
        root_lay.addWidget(self.settings_nav_list)
        root_lay.addWidget(self.settings_stack, 1)

        self._build_currency_subtab()
        self._build_profile_target_subtab()
        self._build_commission_lists_subtab()
        self._build_whatsapp_templates_subtab()
        self._build_backup_security_subtab()

        self.settings_nav_list.currentRowChanged.connect(self.settings_stack.setCurrentIndex)
        self.settings_stack.currentChanged.connect(
            lambda idx: fade_in_widget(self.settings_stack.widget(idx), duration_ms=160)
        )
        self.settings_nav_list.setCurrentRow(0)
        self.load_settings_tab_data()

    def refresh_settings_icons(self):
        if not hasattr(self, "settings_nav_list"):
            return
        for row, (_, icon_name) in enumerate(self.SETTINGS_CATEGORIES):
            item = self.settings_nav_list.item(row)
            if item:
                ic_col = self.tokens["whatsapp"] if icon_name == "whatsapp" else self.tokens["accent"]
                item.setIcon(get_icon(icon_name, color=ic_col, size=16))
        if hasattr(self, "cloud_gen_key_btn"):
            self.cloud_gen_key_btn.setIcon(get_icon("key", color=self.tokens["accent"], size=14))
        if hasattr(self, "cloud_test_btn"):
            self.cloud_test_btn.setIcon(get_icon("cloud", color=self.tokens["accent"], size=14))
        if hasattr(self, "cloud_qr_btn"):
            self.cloud_qr_btn.setIcon(get_icon("qr_code", color=self.tokens["accent"], size=14))
        for _edit, toggle_btn in getattr(self, "_cloud_secret_toggles", []):
            icon_key = "eye_off" if toggle_btn.isChecked() else "eye"
            toggle_btn.setIcon(get_icon(icon_key, color=self.tokens["text_secondary"], size=14))

    # ── Kategori 0: Döviz & TCMB Kurları ──

    def _build_currency_subtab(self):
        page = QtWidgets.QWidget()
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        inner = QtWidgets.QWidget()
        inner.setObjectName("scrollContent")
        lay = QtWidgets.QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 6, 4)
        lay.setSpacing(12)

        pref_card = SectionCard(
            "Baz Kur & TCMB Entegrasyon Tercihleri",
            "Tüm kasa, müşteri bakiyeleri ve raporlar TL bazında tutulur; poliçelerde yabancı para birimi seçilebilir.",
        )
        pref_form = QtWidgets.QFormLayout()
        pref_form.setSpacing(8)
        pref_form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)

        base_lbl = QtWidgets.QLabel("TRY — Türk Lirası (₺)  [Sabit Muhasebe Baz Kuru]")
        base_lbl.setProperty("role", "infoBannerText")
        pref_form.addRow("Muhasebe Baz Kuru:", base_lbl)

        self.set_default_currency_combo = QtWidgets.QComboBox()
        for code, label, _ in SUPPORTED_CURRENCIES:
            self.set_default_currency_combo.addItem(f"{code} — {label}", code)
        pref_form.addRow("Varsayılan Poliçe Para Birimi:", self.set_default_currency_combo)

        self.set_rate_type_combo = QtWidgets.QComboBox()
        for code, label in TCMB_RATE_TYPES:
            self.set_rate_type_combo.addItem(label, code)
        pref_form.addRow("Poliçede Alınacak TCMB Kuru:", self.set_rate_type_combo)

        self.set_auto_tcmb_chk = QtWidgets.QCheckBox("Uygulama açılışında TCMB günlük kurlarını arka planda otomatik güncelle")
        pref_form.addRow("", self.set_auto_tcmb_chk)

        pref_btn_row = QtWidgets.QHBoxLayout()
        save_curr_pref_btn = QtWidgets.QPushButton(" Kur Tercihlerini Kaydet")
        save_curr_pref_btn.setIcon(get_icon("check", color="#ffffff", size=14))
        save_curr_pref_btn.setObjectName("successBtn")
        save_curr_pref_btn.clicked.connect(self._save_currency_preferences)

        self.btn_fetch_tcmb_now = QtWidgets.QPushButton(" TCMB'den Şimdi Güncelle")
        self.btn_fetch_tcmb_now.setIcon(get_icon("globe", color="#ffffff", size=14))
        self.btn_fetch_tcmb_now.setObjectName("primaryBtn")
        self.btn_fetch_tcmb_now.clicked.connect(lambda: self.fetch_tcmb_rates_async(manual=True))

        pref_btn_row.addWidget(save_curr_pref_btn)
        pref_btn_row.addWidget(self.btn_fetch_tcmb_now)
        pref_btn_row.addStretch()
        pref_form.addRow("", pref_btn_row)
        pref_card.addLayout(pref_form)
        lay.addWidget(pref_card)

        rates_card = SectionCard(
            "TCMB / Önbellek Döviz Kurları (1 Birim Döviz = ₺)",
            "İnternet kesintisi veya özel anlaşmalı kur durumlarında manuel kur tanımlayabilirsiniz.",
        )
        self.tcmb_status_lbl = QtWidgets.QLabel("Henüz TCMB kur verisi çekilmedi.")
        self.tcmb_status_lbl.setProperty("role", "mutedLabel")
        rates_card.addWidget(self.tcmb_status_lbl)

        self.tcmb_rates_table = QtWidgets.QTableWidget(0, 6)
        self.tcmb_rates_table.setHorizontalHeaderLabels([
            "Kod", "Döviz Adı", "Döviz Alış (₺)", "Döviz Satış (₺)", "Efektif Satış (₺)", "Bülten / Güncelleme"
        ])
        self.tcmb_rates_table.verticalHeader().setVisible(False)
        self.tcmb_rates_table.verticalHeader().setDefaultSectionSize(34)
        self.tcmb_rates_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tcmb_rates_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.tcmb_rates_table.setAlternatingRowColors(True)
        self.tcmb_rates_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tcmb_rates_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.tcmb_rates_table.setMinimumHeight(140)
        self.tcmb_rates_table.setMaximumHeight(185)
        rates_card.addWidget(self.tcmb_rates_table)

        man_row = QtWidgets.QHBoxLayout()
        man_row.setSpacing(8)
        man_row.addWidget(QtWidgets.QLabel("Manuel Kur Tanımla:"))
        self.man_curr_combo = QtWidgets.QComboBox()
        for code, _, _ in SUPPORTED_CURRENCIES:
            if code != "TRY":
                self.man_curr_combo.addItem(code, code)
        self.man_rate_spin = QtWidgets.QDoubleSpinBox()
        self.man_rate_spin.setMinimum(0.0001)
        self.man_rate_spin.setMaximum(100000.0)
        self.man_rate_spin.setDecimals(4)
        self.man_rate_spin.setValue(35.0)
        self.man_rate_spin.setPrefix("₺ ")

        man_save_btn = QtWidgets.QPushButton("Manuel Kuru Kaydet")
        man_save_btn.clicked.connect(self._save_manual_rate)
        man_row.addWidget(self.man_curr_combo)
        man_row.addWidget(self.man_rate_spin)
        man_row.addWidget(man_save_btn)
        man_row.addStretch()
        rates_card.addLayout(man_row)

        lay.addWidget(rates_card, 1)
        scroll.setWidget(inner)
        outer = QtWidgets.QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self.settings_stack.addWidget(page)

    # ── Kategori 1: Kurumsal Acente & Hedefler ──

    def _build_profile_target_subtab(self):
        page = QtWidgets.QWidget()
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        inner = QtWidgets.QWidget()
        inner.setObjectName("scrollContent")
        lay = QtWidgets.QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 6, 4)
        lay.setSpacing(12)

        prof_card = SectionCard(
            "Kurumsal Acente Bilgileri",
            "PDF antetleri, kenar çubuğu markası ve WhatsApp imzasında otomatik kullanılır.",
        )
        p_form = QtWidgets.QFormLayout()
        p_form.setSpacing(8)
        p_form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)

        self.set_agency_name = QtWidgets.QLineEdit()
        self.set_agency_levha = QtWidgets.QLineEdit()
        self.set_agency_tax_off = QtWidgets.QLineEdit()
        self.set_agency_tax_no = QtWidgets.QLineEdit()
        self.set_agency_phone = QtWidgets.QLineEdit()
        self.set_agency_address = QtWidgets.QLineEdit()
        self.set_agency_footer = QtWidgets.QLineEdit()

        p_form.addRow("Acente Ünvanı:", self.set_agency_name)
        p_form.addRow("SEGEM / Levha No:", self.set_agency_levha)
        p_form.addRow("Vergi Dairesi:", self.set_agency_tax_off)
        p_form.addRow("Vergi No:", self.set_agency_tax_no)
        p_form.addRow("Telefon:", self.set_agency_phone)
        p_form.addRow("Adres:", self.set_agency_address)
        p_form.addRow("PDF Alt Bilgi:", self.set_agency_footer)
        prof_card.addLayout(p_form)
        lay.addWidget(prof_card)

        goal_card = SectionCard(
            "Aylık Üretim Hedefi & Bildirim Eşikleri",
            "Genel Bakış hero kartı ve üst bildirim penceresi bu değerlere göre güncellenir.",
        )
        g_form = QtWidgets.QFormLayout()
        g_form.setSpacing(8)
        g_form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)

        self.set_monthly_target = QtWidgets.QDoubleSpinBox()
        self.set_monthly_target.setMaximum(1e10)
        self.set_monthly_target.setPrefix("₺ ")
        self.set_monthly_target.setDecimals(2)
        g_form.addRow("Aylık Prim Üretim Hedefi:", self.set_monthly_target)

        self.set_notif_days = QtWidgets.QComboBox()
        for d in (15, 30, 45, 60):
            self.set_notif_days.addItem(f"Son {d} Gün İçindeki Vadeler & Taksitler", str(d))
        g_form.addRow("Bildirim Penceresi:", self.set_notif_days)

        self.set_crit_days = QtWidgets.QComboBox()
        for d in (3, 5, 7, 10):
            self.set_crit_days.addItem(f"{d} Gün Kala Kritik Uyarı", str(d))
        g_form.addRow("Kritik Vade Eşiği:", self.set_crit_days)
        goal_card.addLayout(g_form)
        lay.addWidget(goal_card)

        save_row = QtWidgets.QHBoxLayout()
        save_btn = QtWidgets.QPushButton(" Profil ve Hedefleri Kaydet")
        save_btn.setIcon(get_icon("check", color="#ffffff", size=14))
        save_btn.setObjectName("successBtn")
        save_btn.clicked.connect(self._save_profile_and_targets)
        save_row.addWidget(save_btn)
        save_row.addStretch()
        lay.addLayout(save_row)
        lay.addStretch()

        scroll.setWidget(inner)
        outer = QtWidgets.QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self.settings_stack.addWidget(page)

    # ── Kategori 2: Komisyon Oranları & Dinamik Listeler ──

    def _build_commission_lists_subtab(self):
        page = QtWidgets.QWidget()
        lay = QtWidgets.QHBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        comm_card = SectionCard(
            "Branş Bazlı Komisyon Oranları (%)",
            "Yeni poliçelerde tahmini net komisyon kazancı bu yüzdeler üzerinden hesaplanır.",
        )
        self.comm_table = QtWidgets.QTableWidget(0, 2)
        self.comm_table.setHorizontalHeaderLabels(["Poliçe Branşı", "Komisyon (%)"])
        self.comm_table.verticalHeader().setVisible(False)
        self.comm_table.verticalHeader().setDefaultSectionSize(34)
        self.comm_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.comm_table.setColumnWidth(1, 115)
        comm_card.addWidget(self.comm_table, 1)

        c_btns = ResponsiveToolbar(h_spacing=8, v_spacing=6)
        save_comm_btn = QtWidgets.QPushButton(" Komisyonları Kaydet")
        save_comm_btn.setIcon(get_icon("percent", color="#ffffff", size=14))
        save_comm_btn.setObjectName("successBtn")
        save_comm_btn.clicked.connect(self._save_commissions)
        reset_comm_btn = QtWidgets.QPushButton("Varsayılana Dön")
        reset_comm_btn.clicked.connect(self._reset_commissions)
        c_btns.add_left(save_comm_btn)
        c_btns.add_left(reset_comm_btn)
        comm_card.addWidget(c_btns)
        lay.addWidget(comm_card, 1)

        lists_col = QtWidgets.QVBoxLayout()
        lists_col.setSpacing(12)

        comp_card = SectionCard("Sigorta Şirketleri Listesi")
        self.comp_list_widget = QtWidgets.QListWidget()
        comp_card.addWidget(self.comp_list_widget, 1)
        comp_add_row = QtWidgets.QHBoxLayout()
        self.new_comp_edit = QtWidgets.QLineEdit()
        self.new_comp_edit.setPlaceholderText("Yeni sigorta şirketi adı...")
        add_comp_btn = QtWidgets.QPushButton("Ekle")
        add_comp_btn.setObjectName("primaryBtn")
        add_comp_btn.clicked.connect(self._add_custom_company)
        del_comp_btn = QtWidgets.QPushButton("Sil")
        del_comp_btn.setObjectName("dangerBtn")
        del_comp_btn.clicked.connect(self._remove_custom_company)
        comp_add_row.addWidget(self.new_comp_edit, 1)
        comp_add_row.addWidget(add_comp_btn)
        comp_add_row.addWidget(del_comp_btn)
        comp_card.addLayout(comp_add_row)
        lists_col.addWidget(comp_card, 1)

        pt_card = SectionCard("Poliçe Türleri / Branşlar")
        self.pt_list_widget = QtWidgets.QListWidget()
        pt_card.addWidget(self.pt_list_widget, 1)
        pt_add_row = QtWidgets.QHBoxLayout()
        self.new_pt_edit = QtWidgets.QLineEdit()
        self.new_pt_edit.setPlaceholderText("Yeni poliçe branşı...")
        add_pt_btn = QtWidgets.QPushButton("Ekle")
        add_pt_btn.setObjectName("primaryBtn")
        add_pt_btn.clicked.connect(self._add_custom_policy_type)
        del_pt_btn = QtWidgets.QPushButton("Sil")
        del_pt_btn.setObjectName("dangerBtn")
        del_pt_btn.clicked.connect(self._remove_custom_policy_type)
        pt_add_row.addWidget(self.new_pt_edit, 1)
        pt_add_row.addWidget(add_pt_btn)
        pt_add_row.addWidget(del_pt_btn)
        pt_card.addLayout(pt_add_row)
        lists_col.addWidget(pt_card, 1)

        lay.addLayout(lists_col, 1)
        self.settings_stack.addWidget(page)

    # ── Kategori 3: WhatsApp Mesaj Şablonları ──

    def _build_whatsapp_templates_subtab(self):
        page = QtWidgets.QWidget()
        outer_lay = QtWidgets.QVBoxLayout(page)
        outer_lay.setContentsMargins(0, 0, 0, 0)

        tmpl_card = SectionCard(
            "WhatsApp Mesaj Şablon Editörü",
            "Müşteri hatırlatmalarında ve dış poliçe tekliflerinde kullanılan mesaj taslaklarını özelleştirin.",
        )

        top_row = QtWidgets.QHBoxLayout()
        top_row.addWidget(QtWidgets.QLabel("Düzenlenecek Şablon:"))
        self.set_wa_tmpl_combo = QtWidgets.QComboBox()
        self.set_wa_tmpl_combo.currentIndexChanged.connect(self._on_settings_wa_template_selected)
        top_row.addWidget(self.set_wa_tmpl_combo, 1)
        tmpl_card.addLayout(top_row)

        tags_row = ResponsiveToolbar(h_spacing=6, v_spacing=4)
        tags_row.add_left(QtWidgets.QLabel("Değişken Ekle:"))
        for tag in ("{ad_soyad}", "{bakiye}", "{plaka}", "{police_turu}", "{vade_tarihi}", "{acente_adi}"):
            t_btn = QtWidgets.QPushButton(tag)
            t_btn.setObjectName("ghostLinkBtn")
            t_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            t_btn.clicked.connect(lambda _, tg=tag: self.set_wa_body_edit.insertPlainText(tg))
            tags_row.add_left(t_btn)
        tmpl_card.addWidget(tags_row)

        self.set_wa_body_edit = QtWidgets.QPlainTextEdit()
        tmpl_card.addWidget(self.set_wa_body_edit, 1)

        btn_row = QtWidgets.QHBoxLayout()
        save_btn = QtWidgets.QPushButton(" Şablonu Kaydet")
        save_btn.setIcon(get_icon("check", color="#ffffff", size=14))
        save_btn.setObjectName("successBtn")
        save_btn.clicked.connect(self._save_wa_template)
        reset_btn = QtWidgets.QPushButton("Varsayılana Sıfırla")
        reset_btn.clicked.connect(self._reset_wa_template)
        btn_row.addWidget(save_btn)
        btn_row.addWidget(reset_btn)
        btn_row.addStretch()
        tmpl_card.addLayout(btn_row)

        outer_lay.addWidget(tmpl_card, 1)
        self.settings_stack.addWidget(page)

    # ── Kategori 4: Bulut Eşitleme, Yedekleme, Geri Yükleme & PIN Kilidi ──

    def _build_backup_security_subtab(self):
        page = QtWidgets.QWidget()
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        inner = QtWidgets.QWidget()
        inner.setObjectName("scrollContent")
        lay = QtWidgets.QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 6, 4)
        lay.setSpacing(12)

        cloud_card = SectionCard(
            "Bulut & Mobil Eşitleme",
            "Verileriniz cihazınızdan çıkmadan AES-256-GCM ile şifrelenir ve Turso bulut veritabanına tek yönlü eşitlenir.",
        )

        self.cloud_status_lbl = QtWidgets.QLabel("Durum: Henüz bulut eşitlemesi yapılmadı.")
        self.cloud_status_lbl.setObjectName("cloudStatusLabel")
        self.cloud_status_lbl.setProperty("role", "mutedLabel")
        self.cloud_status_lbl.setWordWrap(True)
        cloud_card.addWidget(self.cloud_status_lbl)

        self._cloud_secret_toggles = []

        def _make_secret_row(placeholder: str, object_name: str, toggle_tag: str):
            edit = QtWidgets.QLineEdit()
            edit.setObjectName(object_name)
            edit.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
            edit.setFont(get_mono_font(9, bold=False))
            edit.setMinimumWidth(120)
            edit.setPlaceholderText(placeholder)

            toggle_btn = QtWidgets.QPushButton("")
            toggle_btn.setObjectName("ghostLinkBtn")
            toggle_btn.setProperty("secretToggleFor", toggle_tag)
            toggle_btn.setFixedSize(34, 30)
            toggle_btn.setCheckable(True)
            toggle_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            toggle_btn.setIcon(get_icon("eye", color=self.tokens["text_secondary"], size=14))
            toggle_btn.setToolTip("Göster / Gizle")

            def _on_toggled(checked: bool, e=edit, b=toggle_btn):
                e.setEchoMode(
                    QtWidgets.QLineEdit.EchoMode.Normal
                    if checked
                    else QtWidgets.QLineEdit.EchoMode.Password
                )
                b.setIcon(
                    get_icon(
                        "eye_off" if checked else "eye",
                        color=self.tokens["text_secondary"],
                        size=14,
                    )
                )

            toggle_btn.toggled.connect(_on_toggled)
            self._cloud_secret_toggles.append((edit, toggle_btn))

            row_lay = QtWidgets.QHBoxLayout()
            row_lay.setContentsMargins(0, 0, 0, 0)
            row_lay.setSpacing(6)
            row_lay.addWidget(edit, 1)
            row_lay.addWidget(toggle_btn)
            return edit, toggle_btn, row_lay

        cloud_form = QtWidgets.QFormLayout()
        cloud_form.setSpacing(8)
        cloud_form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        cloud_form.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self.cloud_url_edit, self.cloud_url_toggle_btn, url_row = _make_secret_row(
            "libsql://veritabani-kullanici.turso.io",
            "cloudUrlEdit",
            "cloudUrlEdit",
        )
        self.cloud_rw_token_edit, self.cloud_rw_toggle_btn, rw_row = _make_secret_row(
            "Masaüstü yazma yetkili (Read-Write) Turso token...",
            "cloudRwTokenEdit",
            "cloudRwTokenEdit",
        )
        self.cloud_ro_token_edit, self.cloud_ro_toggle_btn, ro_row = _make_secret_row(
            "Mobil okuma yetkili (Read-Only) Turso token...",
            "cloudRoTokenEdit",
            "cloudRoTokenEdit",
        )
        self.cloud_master_key_edit, self.cloud_key_toggle_btn, key_row = _make_secret_row(
            "256-bit Base64URL şifreleme anahtarı...",
            "cloudMasterKeyEdit",
            "cloudMasterKeyEdit",
        )

        cloud_form.addRow("Turso DB URL:", url_row)
        cloud_form.addRow("Read-Write Token:", rw_row)
        cloud_form.addRow("Read-Only Token:", ro_row)
        cloud_form.addRow("Şifreleme Anahtarı:", key_row)
        cloud_card.addLayout(cloud_form)

        key_gen_bar = ResponsiveToolbar(h_spacing=8, v_spacing=6)
        self.cloud_gen_key_btn = QtWidgets.QPushButton(" Yeni Şifreleme Anahtarı Üret")
        self.cloud_gen_key_btn.setIcon(get_icon("key", color=self.tokens["accent"], size=14))
        self.cloud_gen_key_btn.setToolTip("Yeni 256-bit rastgele AES-256-GCM anahtarı üret")
        self.cloud_gen_key_btn.clicked.connect(self._generate_cloud_master_key)
        key_gen_bar.add_left(self.cloud_gen_key_btn)
        cloud_card.addWidget(key_gen_bar)

        self.cloud_auto_sync_chk = QtWidgets.QCheckBox("Uygulama kapanırken otomatik eşitle")
        cloud_card.addWidget(self.cloud_auto_sync_chk)

        cloud_btns = ResponsiveToolbar(h_spacing=8, v_spacing=6)
        self.cloud_save_btn = QtWidgets.QPushButton(" Kimlik Bilgilerini Kaydet")
        self.cloud_save_btn.setIcon(get_icon("check", color="#ffffff", size=14))
        self.cloud_save_btn.setObjectName("successBtn")
        self.cloud_save_btn.clicked.connect(self._save_cloud_settings)

        self.cloud_test_btn = QtWidgets.QPushButton(" Bağlantıyı Test Et")
        self.cloud_test_btn.setIcon(get_icon("cloud", color=self.tokens["accent"], size=14))
        self.cloud_test_btn.clicked.connect(self._test_cloud_connection)

        self.cloud_sync_now_btn = QtWidgets.QPushButton(" Şimdi Buluta Eşitle")
        self.cloud_sync_now_btn.setIcon(get_icon("cloud_upload", color="#ffffff", size=14))
        self.cloud_sync_now_btn.setObjectName("primaryBtn")
        self.cloud_sync_now_btn.clicked.connect(self._sync_cloud_now)

        self.cloud_qr_btn = QtWidgets.QPushButton(" Mobil Cihaz Eşleştir (QR Göster)")
        self.cloud_qr_btn.setIcon(get_icon("qr_code", color=self.tokens["accent"], size=14))
        self.cloud_qr_btn.clicked.connect(self._open_qr_pairing_dialog)

        cloud_btns.add_left(self.cloud_save_btn)
        cloud_btns.add_left(self.cloud_test_btn)
        cloud_btns.add_left(self.cloud_sync_now_btn)
        cloud_btns.add_left(self.cloud_qr_btn)
        cloud_card.addWidget(cloud_btns)
        lay.addWidget(cloud_card)

        bk_card = SectionCard(
            "Veritabanı Yedekleme & Geri Yükleme",
            "Geri yükleme işleminden önce mevcut veritabanının güvenlik kopyası otomatik alınır.",
        )

        self.set_auto_backup_chk = QtWidgets.QCheckBox("Uygulama kapanırken otomatik yedek al")
        bk_card.addWidget(self.set_auto_backup_chk)

        rot_bar = ResponsiveToolbar(h_spacing=8, v_spacing=6)
        rot_lbl = QtWidgets.QLabel("Saklanacak Maksimum Yedek Sayısı:")
        self.set_max_backups_spin = QtWidgets.QSpinBox()
        self.set_max_backups_spin.setMinimum(3)
        self.set_max_backups_spin.setMaximum(100)
        self.set_max_backups_spin.setValue(20)
        save_bk_pref = QtWidgets.QPushButton("Tercihi Kaydet")
        save_bk_pref.clicked.connect(self._save_backup_preferences)
        rot_bar.add_left(rot_lbl)
        rot_bar.add_left(self.set_max_backups_spin)
        rot_bar.add_left(save_bk_pref)
        bk_card.addWidget(rot_bar)

        self.backups_table = QtWidgets.QTableWidget(0, 3)
        self.backups_table.setHorizontalHeaderLabels(["Yedek Dosyası", "Tarih", "Boyut"])
        self.backups_table.verticalHeader().setVisible(False)
        self.backups_table.verticalHeader().setDefaultSectionSize(32)
        self.backups_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.backups_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.backups_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.backups_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.backups_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.backups_table.setMinimumHeight(165)
        self.backups_table.setMaximumHeight(220)
        bk_card.addWidget(self.backups_table)

        bk_btns = ResponsiveToolbar(h_spacing=8, v_spacing=6)
        new_bk_btn = QtWidgets.QPushButton(" Yeni Yedek Al")
        new_bk_btn.setIcon(get_icon("database", color="#ffffff", size=14))
        new_bk_btn.setObjectName("primaryBtn")
        new_bk_btn.clicked.connect(self._create_backup_and_refresh)

        restore_btn = QtWidgets.QPushButton(" Seçili Yedekten Geri Yükle")
        restore_btn.setIcon(get_icon("undo", color="#ffffff", size=14))
        restore_btn.setObjectName("dangerBtn")
        restore_btn.clicked.connect(self._restore_selected_backup)

        refresh_bk_btn = QtWidgets.QPushButton("Yenile")
        refresh_bk_btn.clicked.connect(self._load_backups_table)
        bk_btns.add_left(new_bk_btn)
        bk_btns.add_left(restore_btn)
        bk_btns.add_left(refresh_bk_btn)
        bk_card.addWidget(bk_btns)
        lay.addWidget(bk_card)

        pin_card = SectionCard(
            "KVKK Güvenlik — Açılış PIN Kilidi",
            "Müşteri TC/plaka verilerini yetkisiz erişimden korumak için PBKDF2-SHA256 korumalı açılış kilidi.",
        )
        self.pin_status_lbl = QtWidgets.QLabel("Durum: Devre Dışı")
        self.pin_status_lbl.setProperty("role", "infoBannerText")
        pin_card.addWidget(self.pin_status_lbl)

        p_form = QtWidgets.QFormLayout()
        self.set_pin_1 = QtWidgets.QLineEdit()
        self.set_pin_1.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.set_pin_1.setPlaceholderText("En az 4 karakter PIN...")
        self.set_pin_2 = QtWidgets.QLineEdit()
        self.set_pin_2.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.set_pin_2.setPlaceholderText("PIN'i tekrar girin...")
        p_form.addRow("Yeni PIN / Şifre:", self.set_pin_1)
        p_form.addRow("PIN Tekrar:", self.set_pin_2)
        pin_card.addLayout(p_form)

        pin_btns = ResponsiveToolbar(h_spacing=8, v_spacing=6)
        enable_pin_btn = QtWidgets.QPushButton(" PIN Kilidini Kaydet")
        enable_pin_btn.setIcon(get_icon("lock", color="#ffffff", size=14))
        enable_pin_btn.setObjectName("successBtn")
        enable_pin_btn.clicked.connect(self._save_pin_lock)

        disable_pin_btn = QtWidgets.QPushButton("Kilidi Kaldır")
        disable_pin_btn.clicked.connect(self._disable_pin_lock)
        pin_btns.add_left(enable_pin_btn)
        pin_btns.add_left(disable_pin_btn)
        pin_card.addWidget(pin_btns)

        lay.addWidget(pin_card)
        lay.addStretch()

        scroll.setWidget(inner)
        outer = QtWidgets.QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self.settings_stack.addWidget(page)

    # ── Veri Yükleme & Kaydetme Metotları ──

    def load_settings_tab_data(self):
        if not hasattr(self, "set_default_currency_combo"):
            return

        def_curr = self.db.get_setting("default_policy_currency", "TRY")
        idx = self.set_default_currency_combo.findData(def_curr)
        if idx >= 0:
            self.set_default_currency_combo.setCurrentIndex(idx)

        rt = self.db.get_setting("tcmb_rate_type", "forex_selling")
        r_idx = self.set_rate_type_combo.findData(rt)
        if r_idx >= 0:
            self.set_rate_type_combo.setCurrentIndex(r_idx)

        self.set_auto_tcmb_chk.setChecked(self.db.get_setting("auto_fetch_tcmb", "1") == "1")
        self._load_exchange_rates_table()

        prof = self.db.get_agency_profile()
        self.set_agency_name.setText(prof["agency_name"])
        self.set_agency_levha.setText(prof["levha_no"])
        self.set_agency_tax_off.setText(prof["tax_office"])
        self.set_agency_tax_no.setText(prof["tax_no"])
        self.set_agency_phone.setText(prof["phone"])
        self.set_agency_address.setText(prof["address"])
        self.set_agency_footer.setText(prof["pdf_footer"])

        try:
            self.set_monthly_target.setValue(float(self.db.get_setting("monthly_target", "0") or 0))
        except ValueError:
            self.set_monthly_target.setValue(0.0)

        n_days = self.db.get_setting("notification_days", "30")
        n_idx = self.set_notif_days.findData(n_days)
        if n_idx >= 0:
            self.set_notif_days.setCurrentIndex(n_idx)

        c_days = self.db.get_setting("critical_days", "7")
        c_idx = self.set_crit_days.findData(c_days)
        if c_idx >= 0:
            self.set_crit_days.setCurrentIndex(c_idx)

        self._load_commissions_table()
        self._load_dynamic_list_widgets()
        self._load_wa_templates_editor()

        self.set_auto_backup_chk.setChecked(self.db.get_setting("auto_backup_on_close", "0") == "1")
        try:
            self.set_max_backups_spin.setValue(int(self.db.get_setting("max_backups", "20") or 20))
        except ValueError:
            self.set_max_backups_spin.setValue(20)
        self._load_backups_table()

        pin_on = self.db.get_setting("pin_enabled", "0") == "1" and bool(self.db.get_setting("pin_hash", ""))
        self.pin_status_lbl.setText("Durum: Aktif (Açılışta PIN Soruluyor)" if pin_on else "Durum: Devre Dışı")
        self.pin_status_lbl.setProperty("role", "infoBannerText" if pin_on else "mutedLabel")
        self.pin_status_lbl.style().unpolish(self.pin_status_lbl)
        self.pin_status_lbl.style().polish(self.pin_status_lbl)

        self._load_cloud_settings()

    def _load_exchange_rates_table(self):
        rates = self.db.get_exchange_rates()
        self.tcmb_rates_table.setRowCount(0)
        mono = get_mono_font(9, bold=True)
        last_bulletin = ""
        last_upd = ""

        for code in ("USD", "EUR", "GBP"):
            entry = rates.get(code)
            if not entry:
                continue
            row = self.tcmb_rates_table.rowCount()
            self.tcmb_rates_table.insertRow(row)
            c_item = QtWidgets.QTableWidgetItem(entry["currency"])
            c_item.setFont(mono)
            c_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            self.tcmb_rates_table.setItem(row, 0, c_item)
            self.tcmb_rates_table.setItem(row, 1, QtWidgets.QTableWidgetItem(entry["name"]))

            for col, field in ((2, "forex_buying"), (3, "forex_selling"), (4, "banknote_selling")):
                val_item = QtWidgets.QTableWidgetItem(f"₺ {entry[field]:.4f}")
                val_item.setFont(mono)
                val_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
                self.tcmb_rates_table.setItem(row, col, val_item)

            last_bulletin = entry.get("bulletin_date") or last_bulletin
            last_upd = entry.get("updated_at") or last_upd
            self.tcmb_rates_table.setItem(row, 5, QtWidgets.QTableWidgetItem(f"{last_bulletin} ({last_upd})"))

        if rates:
            self.tcmb_status_lbl.setText(
                f"Son Kur Bülteni: {last_bulletin or '—'}   |   Son Güncelleme: {last_upd or '—'}"
            )
        else:
            self.tcmb_status_lbl.setText("Henüz TCMB kur verisi çekilmedi. 'TCMB'den Şimdi Güncelle' butonuna basın.")

    def _save_currency_preferences(self):
        self.db.set_setting("default_policy_currency", self.set_default_currency_combo.currentData())
        self.db.set_setting("tcmb_rate_type", self.set_rate_type_combo.currentData())
        self.db.set_setting("auto_fetch_tcmb", "1" if self.set_auto_tcmb_chk.isChecked() else "0")
        if hasattr(self, "_refresh_tcmb_ticker"):
            self._refresh_tcmb_ticker()
        self.toast.show("Döviz ve baz kur tercihleri kaydedildi.", toast_type="success")

    def _save_manual_rate(self):
        code = self.man_curr_combo.currentData()
        rate = self.man_rate_spin.value()
        self.db.set_manual_exchange_rate(code, rate)
        self._load_exchange_rates_table()
        if hasattr(self, "_refresh_tcmb_ticker"):
            self._refresh_tcmb_ticker()
        self.toast.show(f"{code} kuru manuel olarak ₺ {rate:.4f} kaydedildi.", toast_type="success")

    def _save_profile_and_targets(self):
        self.db.save_agency_profile({
            "agency_name": self.set_agency_name.text(),
            "levha_no": self.set_agency_levha.text(),
            "tax_office": self.set_agency_tax_off.text(),
            "tax_no": self.set_agency_tax_no.text(),
            "phone": self.set_agency_phone.text(),
            "address": self.set_agency_address.text(),
            "pdf_footer": self.set_agency_footer.text(),
        })
        self.db.set_setting("monthly_target", f"{self.set_monthly_target.value():.2f}")
        self.db.set_setting("notification_days", self.set_notif_days.currentData())
        self.db.set_setting("critical_days", self.set_crit_days.currentData())

        self.apply_agency_branding()
        self.load_dashboard_data()
        self.update_notification_badge()
        self.toast.show("Acente profili ve hedefler güncellendi.", toast_type="success")

    def _load_commissions_table(self):
        rates = self.db.get_commission_rates()
        pts = self.db.get_active_policy_types()
        self.comm_table.setRowCount(0)
        for pt in pts:
            row = self.comm_table.rowCount()
            self.comm_table.insertRow(row)
            self.comm_table.setItem(row, 0, QtWidgets.QTableWidgetItem(pt))
            spin = QtWidgets.QDoubleSpinBox()
            spin.setMinimum(0.0)
            spin.setMaximum(100.0)
            spin.setDecimals(2)
            spin.setSuffix(" %")
            spin.setValue(float(rates.get(pt, 12.0)))
            self.comm_table.setCellWidget(row, 1, spin)

    def _save_commissions(self):
        new_rates = {}
        for row in range(self.comm_table.rowCount()):
            pt = self.comm_table.item(row, 0).text()
            spin = self.comm_table.cellWidget(row, 1)
            new_rates[pt] = spin.value() if spin else 12.0
        self.db.save_commission_rates(new_rates)
        self.load_report_data()
        self.toast.show("Branş komisyon oranları kaydedildi.", toast_type="success")

    def _reset_commissions(self):
        self.db.save_commission_rates(dict(DEFAULT_COMMISSION_RATES))
        self._load_commissions_table()
        self.load_report_data()
        self.toast.show("Komisyon oranları varsayılanlara döndürüldü.", toast_type="info")

    def _load_dynamic_list_widgets(self):
        self.comp_list_widget.clear()
        for c in self.db.get_active_companies():
            self.comp_list_widget.addItem(c)
        self.pt_list_widget.clear()
        for pt in self.db.get_active_policy_types():
            self.pt_list_widget.addItem(pt)

    def _add_custom_company(self):
        name = self.new_comp_edit.text().strip()
        if not name:
            return
        comps = self.db.get_active_companies()
        if name not in comps:
            comps.append(name)
            self.db.save_active_companies(comps)
            self.new_comp_edit.clear()
            self._load_dynamic_list_widgets()
            self.refresh_dynamic_lists()
            self.toast.show(f"'{name}' sigorta şirketlerine eklendi.", toast_type="success")

    def _remove_custom_company(self):
        item = self.comp_list_widget.currentItem()
        if not item:
            return
        comps = [c for c in self.db.get_active_companies() if c != item.text()]
        if not comps:
            QMessageBox.warning(self, "Uyarı", "En az bir sigorta şirketi kalmalıdır.")
            return
        self.db.save_active_companies(comps)
        self._load_dynamic_list_widgets()
        self.refresh_dynamic_lists()

    def _add_custom_policy_type(self):
        name = self.new_pt_edit.text().strip()
        if not name:
            return
        pts = self.db.get_active_policy_types()
        if name not in pts:
            pts.append(name)
            self.db.save_active_policy_types(pts)
            self.new_pt_edit.clear()
            self._load_dynamic_list_widgets()
            self._load_commissions_table()
            self.refresh_dynamic_lists()
            self.toast.show(f"'{name}' poliçe türlerine eklendi.", toast_type="success")

    def _remove_custom_policy_type(self):
        item = self.pt_list_widget.currentItem()
        if not item:
            return
        pts = [p for p in self.db.get_active_policy_types() if p != item.text()]
        if not pts:
            QMessageBox.warning(self, "Uyarı", "En az bir poliçe türü kalmalıdır.")
            return
        self.db.save_active_policy_types(pts)
        self._load_dynamic_list_widgets()
        self._load_commissions_table()
        self.refresh_dynamic_lists()

    def _load_wa_templates_editor(self):
        self.set_wa_tmpl_combo.blockSignals(True)
        self.set_wa_tmpl_combo.clear()
        tmpls = self.db.get_whatsapp_templates()
        for k, (title, _) in tmpls.items():
            self.set_wa_tmpl_combo.addItem(title, k)
        self.set_wa_tmpl_combo.blockSignals(False)
        self._on_settings_wa_template_selected()

    def _on_settings_wa_template_selected(self):
        key = self.set_wa_tmpl_combo.currentData()
        tmpls = self.db.get_whatsapp_templates()
        if key in tmpls:
            self.set_wa_body_edit.setPlainText(tmpls[key][1])

    def _save_wa_template(self):
        key = self.set_wa_tmpl_combo.currentData()
        if not key:
            return
        tmpls = self.db.get_whatsapp_templates()
        title = tmpls.get(key, (key, ""))[0]
        tmpls[key] = (title, self.set_wa_body_edit.toPlainText().strip())
        self.db.save_whatsapp_templates(tmpls)
        self.toast.show(f"'{title}' WhatsApp şablonu kaydedildi.", toast_type="success")

    def _reset_wa_template(self):
        self.db.save_whatsapp_templates(dict(DEFAULT_WHATSAPP_TEMPLATES))
        self._load_wa_templates_editor()
        self.toast.show("WhatsApp şablonları varsayılana sıfırlandı.", toast_type="info")

    def _save_backup_preferences(self):
        self.db.set_setting("auto_backup_on_close", "1" if self.set_auto_backup_chk.isChecked() else "0")
        self.db.set_setting("max_backups", str(self.set_max_backups_spin.value()))
        self.toast.show("Otomatik yedekleme tercihleri kaydedildi.", toast_type="success")

    def _load_backups_table(self):
        self.backups_table.setRowCount(0)
        if not os.path.isdir(BACKUP_DIR):
            return
        entries = []
        for fn in os.listdir(BACKUP_DIR):
            if fn.lower().endswith(".db"):
                full_p = os.path.join(BACKUP_DIR, fn)
                if os.path.isfile(full_p):
                    entries.append((os.path.getmtime(full_p), fn, full_p, os.path.getsize(full_p)))
        entries.sort(key=lambda x: x[0], reverse=True)
        for mtime, fn, full_p, size_b in entries:
            row = self.backups_table.rowCount()
            self.backups_table.insertRow(row)
            f_item = QtWidgets.QTableWidgetItem(fn)
            f_item.setData(QtCore.Qt.ItemDataRole.UserRole, full_p)
            self.backups_table.setItem(row, 0, f_item)
            dt_str = datetime.fromtimestamp(mtime).strftime("%d.%m.%Y %H:%M")
            self.backups_table.setItem(row, 1, QtWidgets.QTableWidgetItem(dt_str))
            sz_item = QtWidgets.QTableWidgetItem(f"{size_b / 1024:.1f} KB")
            sz_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
            self.backups_table.setItem(row, 2, sz_item)

    def _create_backup_and_refresh(self):
        self.backup_database()
        self._load_backups_table()

    def _restore_selected_backup(self):
        sel = self.backups_table.selectedItems()
        if not sel:
            QMessageBox.information(self, "Yedek Seçilmedi", "Lütfen geri yüklenecek yedek dosyasını tablodan seçin.")
            return
        path = self.backups_table.item(sel[0].row(), 0).data(QtCore.Qt.ItemDataRole.UserRole)
        reply = QMessageBox.warning(
            self,
            "Yedekten Geri Yükleme Onayı",
            f"Seçili yedek geri yüklenecek:\n{os.path.basename(path)}\n\n"
            "Mevcut veritabanının güvenlik yedeği alındıktan sonra bu yedeğe dönülecektir. Devam edilsin mi?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            try:
                self.db.restore_from_backup(path)
                self.refresh_all_views()
                self.load_settings_tab_data()
                self.refresh_dynamic_lists()
                self.apply_agency_branding()
                self.toast.show("Veritabanı seçili yedekten başarıyla geri yüklendi.", toast_type="success")
            except Exception as exc:
                QMessageBox.critical(self, "Geri Yükleme Hatası", f"Yedek geri yüklenemedi:\n{exc}")

    def _save_pin_lock(self):
        p1 = self.set_pin_1.text().strip()
        p2 = self.set_pin_2.text().strip()
        if len(p1) < 4:
            QMessageBox.warning(self, "Geçersiz PIN", "PIN kodu en az 4 karakter olmalıdır.")
            return
        if p1 != p2:
            QMessageBox.warning(self, "Eşleşmiyor", "Girilen iki PIN kodu birbiriyle eşleşmiyor.")
            return
        self.db.set_setting("pin_hash", hash_pin(p1))
        self.db.set_setting("pin_enabled", "1")
        self.set_pin_1.clear()
        self.set_pin_2.clear()
        self.load_settings_tab_data()
        self.toast.show("Açılış PIN kilidi etkinleştirildi.", toast_type="success")

    def _disable_pin_lock(self):
        if QMessageBox.question(
            self, "PIN Kilidini Kaldır", "Uygulama açılış PIN korumasını kapatmak istiyor musunuz?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes:
            self.db.set_setting("pin_enabled", "0")
            self.db.set_setting("pin_hash", "")
            self.load_settings_tab_data()
            self.toast.show("Açılış PIN kilidi kaldırıldı.", toast_type="info")

    # ── Bulut & Mobil Eşitleme Metotları ──

    def _get_cloud_credential_store(self):
        store = getattr(self, "_credential_store", None)
        if store is not None:
            return store
        if getattr(getattr(self, "db", None), "db_path", None) == ":memory:":
            store = InMemoryCredentialStore()
            self._credential_store = store
            return store
        return KeyringCredentialStore()

    def set_cloud_credential_store(self, store):
        self._credential_store = store
        self._load_cloud_settings()

    def _set_cloud_status_label(self, text: str, role: str):
        if not hasattr(self, "cloud_status_lbl"):
            return
        self.cloud_status_lbl.setText(text)
        self.cloud_status_lbl.setProperty("role", role)
        self.cloud_status_lbl.style().unpolish(self.cloud_status_lbl)
        self.cloud_status_lbl.style().polish(self.cloud_status_lbl)

    def _load_cloud_settings(self):
        if not hasattr(self, "cloud_url_edit"):
            return
        creds = CloudCredentials()
        try:
            creds = load_cloud_credentials(self._get_cloud_credential_store())
        except Exception as exc:
            logger.warning("Bulut kimlik bilgileri yüklenemedi: %s", exc)

        self.cloud_url_edit.setText(creds.turso_url)
        self.cloud_rw_token_edit.setText(creds.rw_token)
        self.cloud_ro_token_edit.setText(creds.ro_token)
        self.cloud_master_key_edit.setText(creds.master_key)
        self.cloud_auto_sync_chk.setChecked(self.db.get_setting("auto_cloud_sync_on_close", "0") == "1")

        last_status = self.db.get_setting("last_cloud_sync_status", "")
        if last_status:
            role = "infoBannerDanger" if "Hata:" in last_status else "infoBannerText"
            self._set_cloud_status_label(last_status, role)
        else:
            self._set_cloud_status_label("Durum: Henüz bulut eşitlemesi yapılmadı.", "mutedLabel")

    def _generate_cloud_master_key(self):
        if self.cloud_master_key_edit.text().strip():
            reply = QMessageBox.question(
                self,
                "Şifreleme Anahtarını Değiştir",
                "Mevcut şifreleme anahtarı değiştirilirse önceki bulut yedekleri ve mobil cihaz "
                "eşleştirmeleri geçersiz kalır (yeniden eşleştirme ve eşitleme gerekir).\n\n"
                "Yeni anahtar üretilsin mi?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        self.cloud_master_key_edit.setText(generate_master_key())
        if hasattr(self, "toast"):
            self.toast.show("Yeni 256-bit şifreleme anahtarı üretildi. Kaydetmeyi unutmayın.", toast_type="info")

    def _save_cloud_settings(self) -> bool:
        turso_url = self.cloud_url_edit.text().strip()
        rw_token = self.cloud_rw_token_edit.text().strip()
        ro_token = self.cloud_ro_token_edit.text().strip()
        master_key = self.cloud_master_key_edit.text().strip()

        try:
            if turso_url:
                turso_url = normalize_turso_url(turso_url)
            if master_key:
                decode_master_key(master_key)
        except ValueError as exc:
            QMessageBox.warning(self, "Geçersiz Bulut Ayarı", str(exc))
            return False

        try:
            save_cloud_credentials(
                turso_url=turso_url,
                rw_token=rw_token,
                ro_token=ro_token,
                master_key=master_key,
                store=self._get_cloud_credential_store(),
            )
        except Exception as exc:
            QMessageBox.critical(self, "Kimlik Bilgisi Hatası", f"Kimlik bilgileri kaydedilemedi:\n{exc}")
            return False

        self.db.set_setting(
            "auto_cloud_sync_on_close",
            "1" if self.cloud_auto_sync_chk.isChecked() else "0",
        )
        if hasattr(self, "toast"):
            self.toast.show("Bulut kimlik bilgileri ve eşitleme tercihi kaydedildi.", toast_type="success")
        return True

    def _test_cloud_connection(self):
        turso_url = self.cloud_url_edit.text().strip()
        rw_token = self.cloud_rw_token_edit.text().strip()
        ro_token = self.cloud_ro_token_edit.text().strip()

        try:
            norm_url = normalize_turso_url(turso_url)
        except ValueError as exc:
            QMessageBox.warning(self, "Geçersiz Turso URL", str(exc))
            return

        token = rw_token or ro_token
        used_ro_only = not rw_token and bool(ro_token)
        if not token:
            QMessageBox.warning(
                self,
                "Token Eksik",
                "Bağlantıyı test etmek için Turso DB URL ve en az bir Token girin.",
            )
            return

        existing = getattr(self, "_turso_test_worker", None)
        if existing is not None and existing.isRunning():
            return

        self.cloud_test_btn.setEnabled(False)
        self._set_cloud_status_label("Durum: Turso bağlantısı test ediliyor...", "mutedLabel")

        worker = _TursoTestWorker(norm_url, token, timeout=8.0, parent=self)
        self._turso_test_worker = worker

        def _on_done(ok: bool, msg: str):
            if getattr(self, "_is_closing", False):
                return
            self.cloud_test_btn.setEnabled(True)
            display_msg = f"{msg} (Read-Only token ile)" if (ok and used_ro_only) else msg
            self._set_cloud_status_label(
                f"Durum: {display_msg}",
                "infoBannerText" if ok else "infoBannerDanger",
            )
            if hasattr(self, "toast"):
                self.toast.show(display_msg, toast_type="success" if ok else "warning")

        worker.result_ready.connect(_on_done)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(
            lambda: setattr(self, "_turso_test_worker", None)
            if not getattr(self, "_is_closing", False)
            else None
        )
        worker.start()

    def _sync_cloud_now(self):
        turso_url = self.cloud_url_edit.text().strip()
        rw_token = self.cloud_rw_token_edit.text().strip()
        ro_token = self.cloud_ro_token_edit.text().strip()
        master_key = self.cloud_master_key_edit.text().strip()

        try:
            norm_url = normalize_turso_url(turso_url)
            if not rw_token:
                raise ValueError("Bulut eşitlemesi için Read-Write Token gereklidir.")
            decode_master_key(master_key)
        except ValueError as exc:
            QMessageBox.warning(self, "Eksik veya Geçersiz Ayar", str(exc))
            return

        creds = CloudCredentials(
            turso_url=norm_url,
            rw_token=rw_token,
            ro_token=ro_token,
            master_key=master_key,
        )

        existing = getattr(self, "_cloud_sync_worker", None)
        if existing is not None and existing.isRunning():
            return

        self.cloud_sync_now_btn.setEnabled(False)
        self._set_cloud_status_label("Durum: Bulut eşitleme başlatılıyor...", "mutedLabel")

        worker = create_cloud_sync_worker(
            self.db,
            creds=creds,
            store=self._get_cloud_credential_store(),
            client=getattr(self, "_cloud_test_client", None),
            timeout=15.0,
            parent=self,
        )
        self._cloud_sync_worker = worker

        def _on_progress(msg: str):
            if getattr(self, "_is_closing", False):
                return
            self._set_cloud_status_label(f"Durum: {msg}", "mutedLabel")

        def _on_done(res: dict):
            if getattr(self, "_is_closing", False):
                return
            self.cloud_sync_now_btn.setEnabled(True)
            ts_str = datetime.now().strftime("%d.%m.%Y %H:%M")
            if res.get("success"):
                synced_at = res.get("synced_at") or ts_str
                status_txt = (
                    f"Son Eşitleme: {ts_str} — Başarılı "
                    f"({res.get('customer_count', 0)} müşteri, "
                    f"{res.get('pdf_uploaded', 0)} yeni / {res.get('pdf_skipped', 0)} güncel PDF)"
                )
                self.db.set_setting("last_cloud_sync_at", synced_at)
                self.db.set_setting("last_cloud_sync_status", status_txt)
                self._set_cloud_status_label(status_txt, "infoBannerText")
                if hasattr(self, "toast"):
                    self.toast.show("Bulut eşitlemesi tamamlandı.", toast_type="success")
            else:
                err_msg = res.get("error", "Bilinmeyen hata")
                status_txt = f"Son Eşitleme: {ts_str} — Hata: {err_msg}"
                self.db.set_setting("last_cloud_sync_status", status_txt)
                self._set_cloud_status_label(status_txt, "infoBannerDanger")
                if hasattr(self, "toast"):
                    self.toast.show(f"Bulut eşitleme hatası: {err_msg}", toast_type="warning")

        worker.progress_changed.connect(_on_progress)
        worker.result_ready.connect(_on_done)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(
            lambda: setattr(self, "_cloud_sync_worker", None)
            if not getattr(self, "_is_closing", False)
            else None
        )
        worker.start()

    def _build_pairing_qr_dialog(self) -> CloudPairingQrDialog | None:
        turso_url = self.cloud_url_edit.text().strip()
        rw_token = self.cloud_rw_token_edit.text().strip()
        ro_token = self.cloud_ro_token_edit.text().strip()
        master_key = self.cloud_master_key_edit.text().strip()

        if rw_token and ro_token and rw_token == ro_token:
            QMessageBox.warning(
                self,
                "Güvenlik Uyarısı",
                "Read-Only Token alanı Read-Write Token ile aynı olamaz.\n\n"
                "Mobil cihaz yalnızca salt-okunur (read-only) token ile eşleştirilmelidir. "
                "Lütfen Turso'dan ayrı bir '--read-only' token üretip girin.",
            )
            return None

        try:
            payload_json = build_pairing_payload_json(turso_url, ro_token, master_key)
        except ValueError as exc:
            QMessageBox.warning(
                self,
                "Eşleştirme Bilgileri Eksik",
                f"QR kod oluşturulamadı:\n{exc}",
            )
            return None

        return CloudPairingQrDialog(
            self,
            payload_json=payload_json,
            tokens=getattr(self, "tokens", None),
        )

    def _open_qr_pairing_dialog(self):
        dlg = self._build_pairing_qr_dialog()
        if dlg is not None:
            dlg.exec()
