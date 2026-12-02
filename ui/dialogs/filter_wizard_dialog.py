from datetime import datetime
from PyQt6 import QtWidgets, QtCore
from constants import INSURANCE_COMPANIES, POLICY_TYPES, PAYMENT_TYPES, normalize_payment_type
from ui.icons import get_icon
from ui.widgets import ResponsiveToolbar


class FilterWizardDialog(QtWidgets.QDialog):
    def __init__(self, parent=None, current_filters=None):
        super().__init__(parent)
        self.setWindowTitle("Gelişmiş Arama & Filtreleme Sihirbazı")
        self.setMinimumWidth(460)
        self.current_filters = current_filters or {}

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        form = QtWidgets.QFormLayout()
        form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        form.setSpacing(9)

        # 1. İşlem / Kayıt Türü
        self.type_combo = QtWidgets.QComboBox()
        self.type_combo.addItem("Tümü (Poliçeler ve Tahsilatlar)", "")
        self.type_combo.addItem("Yalnızca Poliçeler (Borç)", "expense")
        self.type_combo.addItem("Yalnızca Tahsilatlar (Ödeme)", "income")
        form.addRow("Kayıt Türü:", self.type_combo)

        db = getattr(parent, 'db', None)
        active_comps = db.get_active_companies() if db else INSURANCE_COMPANIES
        active_pts = db.get_active_policy_types() if db else POLICY_TYPES

        # 2. Sigorta Şirketi
        self.company_combo = QtWidgets.QComboBox()
        self.company_combo.addItem("Tümü (Şirket Farketmez)", "")
        for comp in active_comps:
            self.company_combo.addItem(comp, comp)
        form.addRow("Sigorta Şirketi:", self.company_combo)

        # 3. Poliçe Türü
        self.policy_type_combo = QtWidgets.QComboBox()
        self.policy_type_combo.addItem("Tümü (Poliçe Türü Farketmez)", "")
        for pt in active_pts:
            self.policy_type_combo.addItem(pt, pt)
        form.addRow("Poliçe Türü:", self.policy_type_combo)

        # 4. Ödeme Şekli
        self.payment_combo = QtWidgets.QComboBox()
        self.payment_combo.addItem("Tümü", "")
        for code, label in PAYMENT_TYPES:
            self.payment_combo.addItem(label, code)
        form.addRow("Ödeme Şekli:", self.payment_combo)

        # 5. Tarih Aralığı Ön Tanımları
        self.preset_combo = QtWidgets.QComboBox()
        self.preset_combo.addItem("Tüm Zamanlar", "all")
        self.preset_combo.addItem("Bugün", "today")
        self.preset_combo.addItem("Bu Hafta (Son 7 Gün)", "week")
        self.preset_combo.addItem("Bu Ay", "this_month")
        self.preset_combo.addItem("Son 30 Gün", "last_30_days")
        self.preset_combo.addItem("Bu Yıl", "this_year")
        self.preset_combo.addItem("Özel Tarih Aralığı", "custom")
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        form.addRow("Tarih Filtresi:", self.preset_combo)

        # Hızlı Tarih Çipleri
        chips_box = ResponsiveToolbar(h_spacing=6, v_spacing=4)
        presets_info = [
            ("Bugün", "today"), ("Bu Hafta", "week"), ("Bu Ay", "this_month"),
            ("Son 30G", "last_30_days"), ("Bu Yıl", "this_year"), ("Tümü", "all")
        ]
        self.chip_buttons = []
        for title, p_val in presets_info:
            c_btn = QtWidgets.QPushButton(title)
            c_btn.setObjectName("ghostLinkBtn")
            c_btn.setAutoDefault(False)
            c_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            c_btn.clicked.connect(lambda _, pv=p_val: self._select_preset_by_data(pv))
            chips_box.add_left(c_btn)
            self.chip_buttons.append((c_btn, p_val))
        form.addRow("", chips_box)

        # Özel Tarih Seçicileri
        date_box = QtWidgets.QHBoxLayout()
        self.start_date = QtWidgets.QDateEdit()
        self.start_date.setCalendarPopup(True)
        self.start_date.setDate(QtCore.QDate.currentDate().addMonths(-1))
        self.start_date.setDisplayFormat("dd.MM.yyyy")

        self.end_date = QtWidgets.QDateEdit()
        self.end_date.setCalendarPopup(True)
        self.end_date.setDate(QtCore.QDate.currentDate())
        self.end_date.setDisplayFormat("dd.MM.yyyy")

        date_box.addWidget(QtWidgets.QLabel("Başlangıç:"))
        date_box.addWidget(self.start_date)
        date_box.addWidget(QtWidgets.QLabel("Bitiş:"))
        date_box.addWidget(self.end_date)
        form.addRow("", date_box)

        layout.addLayout(form)

        # Butonlar
        btn_layout = QtWidgets.QHBoxLayout()
        clear_btn = QtWidgets.QPushButton("Filtreleri Sıfırla")
        clear_btn.setAutoDefault(False)
        clear_btn.clicked.connect(self._reset_fields)
        cancel_btn = QtWidgets.QPushButton("Vazgeç")
        cancel_btn.setAutoDefault(False)
        cancel_btn.clicked.connect(self.reject)
        apply_btn = QtWidgets.QPushButton(" Filtreleri Uygula")
        apply_btn.setIcon(get_icon("filter", color="#ffffff", size=14))
        apply_btn.setObjectName("primaryBtn")
        apply_btn.clicked.connect(self.accept)

        btn_layout.addWidget(clear_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(cancel_btn)
        btn_layout.addWidget(apply_btn)
        layout.addLayout(btn_layout)

        self._load_current_filters()

    def _select_preset_by_data(self, p_val):
        idx = self.preset_combo.findData(p_val)
        if idx >= 0:
            self.preset_combo.setCurrentIndex(idx)

    def _on_preset_changed(self):
        preset = self.preset_combo.currentData()
        self.start_date.setEnabled(preset != "all")
        self.end_date.setEnabled(preset != "all")

        today = QtCore.QDate.currentDate()
        if preset == "today":
            self.start_date.setDate(today)
            self.end_date.setDate(today)
        elif preset == "week":
            self.start_date.setDate(today.addDays(-7))
            self.end_date.setDate(today)
        elif preset == "this_month":
            self.start_date.setDate(QtCore.QDate(today.year(), today.month(), 1))
            self.end_date.setDate(today)
        elif preset == "last_30_days":
            self.start_date.setDate(today.addDays(-30))
            self.end_date.setDate(today)
        elif preset == "this_year":
            self.start_date.setDate(QtCore.QDate(today.year(), 1, 1))
            self.end_date.setDate(today)

    def _reset_fields(self):
        self.type_combo.setCurrentIndex(0)
        self.company_combo.setCurrentIndex(0)
        self.policy_type_combo.setCurrentIndex(0)
        self.payment_combo.setCurrentIndex(0)
        self.preset_combo.setCurrentIndex(0)
        self._on_preset_changed()

    def _load_current_filters(self):
        if not self.current_filters:
            self.preset_combo.setCurrentIndex(0)
            self._on_preset_changed()
            return
        if self.current_filters.get('type'):
            idx = self.type_combo.findData(self.current_filters['type'])
            if idx >= 0:
                self.type_combo.setCurrentIndex(idx)
        if self.current_filters.get('company'):
            idx = self.company_combo.findData(self.current_filters['company'])
            if idx >= 0:
                self.company_combo.setCurrentIndex(idx)
        if self.current_filters.get('policy_type'):
            idx = self.policy_type_combo.findData(self.current_filters['policy_type'])
            if idx >= 0:
                self.policy_type_combo.setCurrentIndex(idx)
        if self.current_filters.get('payment'):
            idx = self.payment_combo.findData(normalize_payment_type(self.current_filters['payment']))
            if idx >= 0:
                self.payment_combo.setCurrentIndex(idx)

        # Tarih filtrelerini eksiksiz geri yükle
        preset_saved = self.current_filters.get('preset')
        sd = self.current_filters.get('start_date')
        ed = self.current_filters.get('end_date')
        if sd or ed:
            p_idx = self.preset_combo.findData(preset_saved or "custom")
            self.preset_combo.blockSignals(True)
            self.preset_combo.setCurrentIndex(p_idx if p_idx >= 0 else self.preset_combo.findData("custom"))
            self.preset_combo.blockSignals(False)
            self.start_date.setEnabled(True)
            self.end_date.setEnabled(True)
            if sd:
                self.start_date.setDate(QtCore.QDate(sd.year, sd.month, sd.day))
            if ed:
                self.end_date.setDate(QtCore.QDate(ed.year, ed.month, ed.day))
        else:
            self.preset_combo.setCurrentIndex(0)
            self._on_preset_changed()

    def get_filters(self):
        filters = {}
        if self.type_combo.currentData():
            filters['type'] = self.type_combo.currentData()
        if self.company_combo.currentData():
            filters['company'] = self.company_combo.currentData()
        if self.policy_type_combo.currentData():
            filters['policy_type'] = self.policy_type_combo.currentData()
        if self.payment_combo.currentData():
            filters['payment'] = self.payment_combo.currentData()

        preset = self.preset_combo.currentData()
        if preset != "all":
            sd = self.start_date.date()
            ed = self.end_date.date()
            start_dt = datetime(sd.year(), sd.month(), sd.day())
            end_dt = datetime(ed.year(), ed.month(), ed.day())
            if start_dt > end_dt:
                start_dt, end_dt = end_dt, start_dt
            filters['preset'] = preset
            filters['start_date'] = start_dt
            filters['end_date'] = end_dt

        return filters
