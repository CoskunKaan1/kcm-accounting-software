from datetime import datetime
from PyQt6 import QtWidgets, QtCore
from PyQt6.QtWidgets import QHeaderView

from utils.formatting import format_currency
from utils.pdf_exporter import export_html_to_pdf
from utils.pdf_templates import build_production_report_html
from ui.icons import get_icon
from ui.theme import get_mono_font
from ui.widgets import NumericTableWidgetItem, SectionCard, EmptyStateWidget


class ReportsTabMixin:
    """Sekme 5: Şirket & Branş Üretim + Net Komisyon Raporları (SectionCard & Pay Barları)."""

    def setup_report_tab(self):
        tab = QtWidgets.QWidget()
        self.tabs.addTab(tab, get_icon("chart", color=self.tokens["accent"], size=16), "Üretim Raporu")
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setContentsMargins(2, 4, 2, 2)
        layout.setSpacing(12)

        top_bar = QtWidgets.QHBoxLayout()
        top_bar.addWidget(QtWidgets.QLabel("Rapor Dönemi:"))

        self.report_year_combo = QtWidgets.QComboBox()
        cur_year = datetime.now().year
        for y in range(cur_year, cur_year - 5, -1):
            self.report_year_combo.addItem(str(y), y)
        self.report_year_combo.currentIndexChanged.connect(self.load_report_data)
        top_bar.addWidget(self.report_year_combo)

        self.report_month_combo = QtWidgets.QComboBox()
        self.report_month_combo.addItem("Tüm Yıl (Toplam)", 0)
        months = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
        for i, m in enumerate(months, 1):
            self.report_month_combo.addItem(m, i)
        self.report_month_combo.setCurrentIndex(datetime.now().month)
        self.report_month_combo.currentIndexChanged.connect(self.load_report_data)
        top_bar.addWidget(self.report_month_combo)

        top_bar.addStretch()

        pdf_report_btn = QtWidgets.QPushButton(" Raporu PDF Olarak Al")
        pdf_report_btn.setIcon(get_icon("file_text", color="#ffffff", size=14))
        pdf_report_btn.setObjectName("primaryBtn")
        pdf_report_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        pdf_report_btn.clicked.connect(self.export_report_pdf)
        top_bar.addWidget(pdf_report_btn)

        layout.addLayout(top_bar)

        sum_layout = QtWidgets.QHBoxLayout()
        sum_layout.setSpacing(12)
        self.card_report_count = self._create_stat_card("TOPLAM KESİLEN POLİÇE", "0 Adet", "accent")
        self.card_report_premium = self._create_stat_card("TOPLAM PRİM ÜRETİMİ (CİRO)", "₺ 0,00", "success")
        self.card_report_commission = self._create_stat_card("TAHMİNİ NET KOMİSYON KAZANCI", "₺ 0,00", "warning")
        sum_layout.addWidget(self.card_report_count)
        sum_layout.addWidget(self.card_report_premium)
        sum_layout.addWidget(self.card_report_commission)
        layout.addLayout(sum_layout)

        # İki SectionCard + Pay (%) çubuklu tablolar + Boş dönem ekranı
        self.rep_content_stack = QtWidgets.QStackedWidget()

        tables_wrap = QtWidgets.QWidget()
        tables_wrap.setObjectName("transparentContainer")
        tables_layout = QtWidgets.QHBoxLayout(tables_wrap)
        tables_layout.setContentsMargins(0, 0, 0, 0)
        tables_layout.setSpacing(12)

        comp_card = SectionCard("Şirket Bazında Üretim & Komisyon", "Sigorta şirketlerinin dönem içindeki prim ve komisyon payları")
        self.comp_report_table = QtWidgets.QTableWidget(0, 5)
        self.comp_report_table.setHorizontalHeaderLabels(["Sigorta Şirketi", "Adet", "Toplam Prim (₺)", "Net Komisyon (₺)", "Pay (%)"])
        self.comp_report_table.verticalHeader().setVisible(False)
        self.comp_report_table.verticalHeader().setDefaultSectionSize(36)
        self.comp_report_table.setAlternatingRowColors(True)
        self.comp_report_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.comp_report_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.comp_report_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.comp_report_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.comp_report_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.comp_report_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.comp_report_table.setColumnWidth(4, 125)
        comp_card.addWidget(self.comp_report_table, 1)
        tables_layout.addWidget(comp_card, 1)

        type_card = SectionCard("Branş / Ürün Bazında Dağılım", "Branşlara göre üretim hacmi ve komisyon getirisi")
        self.type_report_table = QtWidgets.QTableWidget(0, 5)
        self.type_report_table.setHorizontalHeaderLabels(["Poliçe Türü", "Adet", "Toplam Prim (₺)", "Net Komisyon (₺)", "Pay (%)"])
        self.type_report_table.verticalHeader().setVisible(False)
        self.type_report_table.verticalHeader().setDefaultSectionSize(36)
        self.type_report_table.setAlternatingRowColors(True)
        self.type_report_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.type_report_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.type_report_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.type_report_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.type_report_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.type_report_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.type_report_table.setColumnWidth(4, 125)
        type_card.addWidget(self.type_report_table, 1)
        tables_layout.addWidget(type_card, 1)

        self.rep_content_stack.addWidget(tables_wrap)
        self.rep_empty_state = EmptyStateWidget(
            "chart",
            "Seçili Dönemde Üretim Kaydı Bulunamadı",
            "Bu ay veya yıl için kesilmiş poliçe kaydı bulunmuyor. Üstten farklı bir dönem seçebilir ya da yeni poliçe ekleyebilirsiniz.",
            tokens=self.tokens,
        )
        self.rep_content_stack.addWidget(self.rep_empty_state)
        layout.addWidget(self.rep_content_stack, 1)

    def _fill_report_table(self, tbl: QtWidgets.QTableWidget, rows: list):
        mono_bold = get_mono_font(9, bold=True)
        mono_reg = get_mono_font(9, bold=False)
        total_prem = sum(float(r[2]) for r in rows) or 1.0

        tbl.setSortingEnabled(False)
        tbl.setRowCount(0)
        for r in rows:
            row = tbl.rowCount()
            tbl.insertRow(row)
            tbl.setItem(row, 0, QtWidgets.QTableWidgetItem(str(r[0])))

            cnt_item = NumericTableWidgetItem(f"{r[1]} Adet", raw_value=r[1])
            cnt_item.setFont(mono_reg)
            cnt_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            tbl.setItem(row, 1, cnt_item)

            prem_item = NumericTableWidgetItem(format_currency(r[2]), raw_value=r[2])
            prem_item.setFont(mono_bold)
            prem_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
            tbl.setItem(row, 2, prem_item)

            comm_val = float(r[3]) if len(r) > 3 else 0.0
            comm_item = NumericTableWidgetItem(format_currency(comm_val), raw_value=comm_val)
            comm_item.setFont(mono_bold)
            comm_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
            tbl.setItem(row, 3, comm_item)

            pct = max(0.0, min(100.0, (float(r[2]) / total_prem) * 100.0))
            share_item = NumericTableWidgetItem("", raw_value=pct)
            tbl.setItem(row, 4, share_item)

            share_cell = QtWidgets.QWidget()
            share_cell.setObjectName("actionCell")
            s_lay = QtWidgets.QHBoxLayout(share_cell)
            s_lay.setContentsMargins(6, 4, 6, 4)
            s_lay.setSpacing(6)
            bar = QtWidgets.QProgressBar()
            bar.setObjectName("shareBar")
            bar.setRange(0, 100)
            bar.setValue(int(round(pct)))
            bar.setTextVisible(False)
            pct_lbl = QtWidgets.QLabel(f"%{pct:.0f}")
            pct_lbl.setProperty("role", "monoValue")
            pct_lbl.setMinimumWidth(34)
            pct_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
            s_lay.addWidget(bar, 1)
            s_lay.addWidget(pct_lbl)
            tbl.setCellWidget(row, 4, share_cell)

        tbl.setSortingEnabled(True)

    def load_report_data(self):
        year = self.report_year_combo.currentData()
        month = self.report_month_combo.currentData()
        month_val = month if month > 0 else None

        data = self.db.get_company_production_report(year, month_val)
        total_policies = sum(r[1] for r in data['companies'])
        total_premium = sum(r[2] for r in data['companies'])
        total_comm = sum((r[3] if len(r) > 3 else 0.0) for r in data['companies'])

        self.card_report_count.value_label.setText(f"{total_policies} Adet")
        self.card_report_premium.value_label.setText(format_currency(total_premium))
        self.card_report_commission.value_label.setText(format_currency(total_comm))

        self._fill_report_table(self.comp_report_table, data['companies'])
        self._fill_report_table(self.type_report_table, data['types'])

        if hasattr(self, "rep_content_stack"):
            self.rep_content_stack.setCurrentIndex(0 if total_policies > 0 else 1)

    def export_report_pdf(self):
        year = self.report_year_combo.currentData()
        month = self.report_month_combo.currentData()
        month_val = month if month > 0 else None
        month_text = self.report_month_combo.currentText()

        data = self.db.get_company_production_report(year, month_val)
        profile = self.db.get_agency_profile()
        html_content = build_production_report_html(year, month_text, data, agency_profile=profile)
        default_filename = f"uretim_raporu_{year}_{month}_{datetime.now().strftime('%Y%m%d')}.pdf"
        export_html_to_pdf(self, html_content, default_filename)
