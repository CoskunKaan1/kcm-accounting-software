import sqlite3
from datetime import datetime
from PyQt6 import QtWidgets, QtCore
from PyQt6.QtWidgets import QMessageBox

from utils.formatting import format_currency
from utils.pdf_exporter import export_html_to_pdf
from utils.pdf_templates import build_renewals_pdf_html
from ui.icons import get_icon
from ui.theme import get_mono_font
from ui.widgets import NumericTableWidgetItem, DateTableWidgetItem, SegmentedControl, EmptyStateWidget, ResponsiveToolbar, create_due_badge
from ui.dialogs import TransactionDialog, WhatsAppDialog


class RenewalsTabMixin:
    """Sekme 3: Vadesi Yaklaşanlar & Yenileme Takibi (Segmentli Vade Anahtarı & Boş Durum)."""

    def setup_renewals_tab(self):
        tab = QtWidgets.QWidget()
        self.tabs.addTab(tab, get_icon("clock", color=self.tokens["accent"], size=16), "Vadesi Yaklaşanlar")
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setContentsMargins(2, 4, 2, 2)
        layout.setSpacing(10)

        top_bar = ResponsiveToolbar(h_spacing=8, v_spacing=6)

        self.renewal_seg = SegmentedControl([
            ("15 Gün", 15),
            ("30 Gün", 30),
            ("60 Gün", 60),
            ("Gecikenler", -1),
        ])
        self.renewal_seg.set_current_data(30)
        self.renewal_seg.selection_changed.connect(lambda _: self.load_renewals())
        top_bar.add_left(self.renewal_seg)

        top_bar.add_left(QtWidgets.QLabel("Şirket:"))
        self.renewal_comp_combo = QtWidgets.QComboBox()
        self.renewal_comp_combo.setMaximumWidth(160)
        self.renewal_comp_combo.addItem("Tümü", "")
        for comp in self.db.get_active_companies():
            self.renewal_comp_combo.addItem(comp, comp)
        self.renewal_comp_combo.currentIndexChanged.connect(self.load_renewals)
        top_bar.add_left(self.renewal_comp_combo)

        top_bar.add_left(QtWidgets.QLabel("Tür:"))
        self.renewal_type_combo = QtWidgets.QComboBox()
        self.renewal_type_combo.setMaximumWidth(160)
        self.renewal_type_combo.addItem("Tümü", "")
        for pt in self.db.get_active_policy_types():
            self.renewal_type_combo.addItem(pt, pt)
        self.renewal_type_combo.currentIndexChanged.connect(self.load_renewals)
        top_bar.add_left(self.renewal_type_combo)

        pdf_renew_btn = QtWidgets.QPushButton(" PDF Listesi Al")
        pdf_renew_btn.setIcon(get_icon("file_text", color="#ffffff", size=14))
        pdf_renew_btn.setObjectName("primaryBtn")
        pdf_renew_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        pdf_renew_btn.clicked.connect(self.export_renewals_pdf)
        top_bar.add_right(pdf_renew_btn)

        self.refresh_renew_btn = QtWidgets.QPushButton(" Yenile")
        self.refresh_renew_btn.setIcon(get_icon("refresh", color=self.tokens["accent"], size=14))
        self.refresh_renew_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.refresh_renew_btn.clicked.connect(self.load_renewals)
        top_bar.add_right(self.refresh_renew_btn)

        layout.addWidget(top_bar)

        self.renewal_info_label = QtWidgets.QLabel("Yükleniyor...")
        self.renewal_info_label.setProperty("role", "infoBannerText")
        layout.addWidget(self.renewal_info_label)

        self.renewal_table = QtWidgets.QTableWidget(0, 9)
        self.renewal_table.setHorizontalHeaderLabels([
            "Müşteri", "Telefon", "Plaka", "Poliçe Türü", "Şirket",
            "Poliçe No", "Tutar", "Vade Bitiş", "Aksiyonlar"
        ])
        self.renewal_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.renewal_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.renewal_table.verticalHeader().setVisible(False)
        self.renewal_table.verticalHeader().setDefaultSectionSize(42)
        self.renewal_table.setAlternatingRowColors(True)

        self.renewal_table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.renewal_table.setColumnWidth(1, 110)
        self.renewal_table.setColumnWidth(2, 98)
        self.renewal_table.setColumnWidth(3, 115)
        self.renewal_table.setColumnWidth(4, 115)
        self.renewal_table.setColumnWidth(5, 108)
        self.renewal_table.setColumnWidth(6, 108)
        self.renewal_table.setColumnWidth(7, 125)
        self.renewal_table.setColumnWidth(8, 210)
        self.renewal_table.horizontalHeader().setStretchLastSection(False)
        self.renewal_table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.renewal_table.customContextMenuRequested.connect(self._show_renewal_context_menu)
        self.renewal_table.itemDoubleClicked.connect(self._on_renewal_double_clicked)
        self.renewal_table.itemSelectionChanged.connect(self._check_batch_selection)

        rn_t_state = self.settings.value("renewal_table_state_v3")
        if rn_t_state:
            self.renewal_table.horizontalHeader().restoreState(rn_t_state)
        rn_hdr = self.renewal_table.horizontalHeader()
        rn_hdr.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        rn_hdr.setSectionResizeMode(7, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        rn_hdr.setSectionResizeMode(8, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)

        self.renew_table_stack = QtWidgets.QStackedWidget()
        self.renew_table_stack.addWidget(self.renewal_table)
        self.renew_empty_state = EmptyStateWidget(
            "clock",
            "Bu Vade Aralığında Poliçe Bulunamadı",
            "Seçili vade aralığı veya şirket/branş filtresi için yenilenecek aktif poliçe kaydı yok.",
            tokens=self.tokens,
        )
        self.renew_table_stack.addWidget(self.renew_empty_state)
        layout.addWidget(self.renew_table_stack, 1)

    def load_renewals(self):
        val = self.renewal_seg.current_data()
        company = self.renewal_comp_combo.currentData() or None
        p_type = self.renewal_type_combo.currentData() or None

        if val == -1:
            records = self.db.get_upcoming_renewals(expired_only=True, company=company, policy_type=p_type)
            self.renewal_info_label.setText(f"Günü Dolmuş Aktif Poliçeler: {len(records)} adet")
            self.renewal_info_label.setProperty("role", "infoBannerDanger")
        else:
            records = self.db.get_upcoming_renewals(days=val, company=company, policy_type=p_type)
            self.renewal_info_label.setText(f"Önümüzdeki {val} Gün İçinde Bitecek Poliçeler: {len(records)} adet")
            self.renewal_info_label.setProperty("role", "infoBannerText")

        self.renewal_info_label.style().unpolish(self.renewal_info_label)
        self.renewal_info_label.style().polish(self.renewal_info_label)

        self.renewal_table.setSortingEnabled(False)
        self.renewal_table.setRowCount(0)
        for r in records:
            self._insert_renewal_row(r)
        self.renewal_table.setSortingEnabled(True)

        if hasattr(self, "renew_table_stack"):
            self.renew_table_stack.setCurrentIndex(0 if records else 1)

    def _insert_renewal_row(self, r):
        row = self.renewal_table.rowCount()
        self.renewal_table.insertRow(row)

        mono_bold = get_mono_font(9, bold=True)
        mono_reg = get_mono_font(9, bold=False)

        tx_id, cust_id, cust_name = r[0], r[1], r[2]
        phone = r[3] or ""
        plate = r[4] or "—"
        p_type = r[5] or "—"
        company = r[6] or "—"
        p_no = r[7] or "—"
        amt_raw = float(r[8]) if r[8] else 0.0
        end_date = r[9] or "—"
        ruhsat_no = r[11] if len(r) > 11 else ""

        c_item = QtWidgets.QTableWidgetItem(cust_name)
        c_item.setData(QtCore.Qt.ItemDataRole.UserRole, {
            'tx_id': tx_id, 'cust_id': cust_id, 'cust_name': cust_name,
            'phone': phone, 'plate': plate, 'p_type': p_type,
            'company': company, 'end_date': end_date, 'ruhsat_no': ruhsat_no,
        })
        self.renewal_table.setItem(row, 0, c_item)

        ph_item = QtWidgets.QTableWidgetItem(phone or "—")
        ph_item.setFont(mono_reg)
        self.renewal_table.setItem(row, 1, ph_item)

        p_item = QtWidgets.QTableWidgetItem(plate)
        p_item.setFont(mono_bold)
        p_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.renewal_table.setItem(row, 2, p_item)

        self.renewal_table.setItem(row, 3, QtWidgets.QTableWidgetItem(p_type))
        self.renewal_table.setItem(row, 4, QtWidgets.QTableWidgetItem(company))

        pol_item = QtWidgets.QTableWidgetItem(p_no)
        pol_item.setFont(mono_reg)
        self.renewal_table.setItem(row, 5, pol_item)

        amt_item = NumericTableWidgetItem(format_currency(amt_raw), raw_value=amt_raw)
        amt_item.setFont(mono_bold)
        amt_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
        self.renewal_table.setItem(row, 6, amt_item)

        ed_item = DateTableWidgetItem(end_date, raw_date=end_date if end_date != "—" else "")
        ed_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.renewal_table.setItem(row, 7, ed_item)
        if end_date and end_date != "—":
            badge, _ = create_due_badge(end_date, self.is_dark_mode)
            if badge:
                ed_item.setText("")
                self.renewal_table.setCellWidget(row, 7, badge)

        action_widget = QtWidgets.QWidget()
        action_widget.setObjectName("actionCell")
        a_lay = QtWidgets.QHBoxLayout(action_widget)
        a_lay.setContentsMargins(6, 2, 6, 2)
        a_lay.setSpacing(5)
        a_lay.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)

        fixed_sp = QtWidgets.QSizePolicy.Policy.Fixed
        wa_btn = QtWidgets.QPushButton(" WhatsApp")
        wa_btn.setIcon(get_icon("whatsapp", color=self.tokens["whatsapp"], size=13))
        wa_btn.setObjectName("tableWaBtn")
        wa_btn.setSizePolicy(fixed_sp, fixed_sp)
        wa_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        wa_btn.clicked.connect(
            lambda _, cn=cust_name, ph=phone, pl=plate, pt=p_type, ed=end_date:
            self._open_renewal_whatsapp(cn, ph, pl, pt, ed)
        )

        renew_btn = QtWidgets.QPushButton(" Yenile")
        renew_btn.setIcon(get_icon("refresh", color=self.tokens["accent"], size=13))
        renew_btn.setObjectName("tableRenewBtn")
        renew_btn.setSizePolicy(fixed_sp, fixed_sp)
        renew_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        renew_btn.clicked.connect(
            lambda _, cid=cust_id, pl=plate, pt=p_type, comp=company, rn=ruhsat_no, tid=tx_id:
            self.quick_renew_policy(cid, pl, pt, comp, rn, source_tx_id=tid)
        )

        a_lay.addWidget(wa_btn)
        a_lay.addWidget(renew_btn)
        self.renewal_table.setCellWidget(row, 8, action_widget)

    def _show_renewal_context_menu(self, pos):
        item = self.renewal_table.itemAt(pos)
        if not item:
            return
        row = item.row()
        self.renewal_table.selectRow(row)
        c_item = self.renewal_table.item(row, 0)
        if not c_item:
            return
        u_data = c_item.data(QtCore.Qt.ItemDataRole.UserRole)
        if not u_data:
            return

        menu = QtWidgets.QMenu(self)
        a_wa = menu.addAction(get_icon("whatsapp", color=self.tokens["whatsapp"], size=14), "WhatsApp Vade Hatırlatması")
        a_wa.triggered.connect(lambda: self._open_renewal_whatsapp(
            u_data.get('cust_name', ''), u_data.get('phone', ''), u_data.get('plate', ''),
            u_data.get('p_type', ''), u_data.get('end_date', '')
        ))
        a_renew = menu.addAction(get_icon("refresh", color=self.tokens["accent"], size=14), "Hızlı Yenile")
        a_renew.triggered.connect(lambda: self.quick_renew_policy(
            u_data.get('cust_id'), u_data.get('plate', ''), u_data.get('p_type', ''),
            u_data.get('company', ''), u_data.get('ruhsat_no', ''), source_tx_id=u_data.get('tx_id')
        ))
        a_edit = menu.addAction(get_icon("edit", color=self.tokens["accent"], size=14), "Bu Poliçeyi Düzenle")
        a_edit.triggered.connect(lambda: self._edit_transaction_by_id(u_data.get('tx_id')))
        menu.addSeparator()
        a_goto = menu.addAction(get_icon("user", color=self.tokens["accent"], size=14), "Müşteriyi Gör (Müşteriler Sekmesi)")
        a_goto.triggered.connect(lambda: self.select_customer_in_table(u_data.get('cust_id')))
        menu.exec(self.renewal_table.viewport().mapToGlobal(pos))

    def _on_renewal_double_clicked(self, item):
        if not item or item.column() == 8:
            return
        c_item = self.renewal_table.item(item.row(), 0)
        if c_item:
            u_data = c_item.data(QtCore.Qt.ItemDataRole.UserRole)
            if u_data and u_data.get('tx_id'):
                self._edit_transaction_by_id(u_data.get('tx_id'))

    def _open_renewal_whatsapp(self, cust_name, phone, plate, policy_type, end_date):
        dlg = WhatsAppDialog(
            self, customer_name=cust_name, phone=phone, plate=plate,
            policy_type=policy_type, end_date=end_date, has_debt=True
        )
        idx = dlg.tmpl_combo.findData("police_yenileme")
        if idx >= 0:
            dlg.tmpl_combo.setCurrentIndex(idx)
            dlg._apply_template()
        dlg.exec()

    def quick_renew_policy(self, customer_id, default_plate, default_pt, default_comp, default_ruhsat="", source_tx_id=None):
        plate_clean = "" if default_plate == "—" else default_plate
        dlg = TransactionDialog(self, customer_id=customer_id, default_plate=plate_clean, default_ruhsat=default_ruhsat)
        if default_pt and default_pt != "—":
            idx = dlg.policy_type_combo.findText(default_pt)
            if idx >= 0:
                dlg.policy_type_combo.setCurrentIndex(idx)
        if default_comp and default_comp != "—":
            idx = dlg.company_combo.findText(default_comp)
            if idx >= 0:
                dlg.company_combo.setCurrentIndex(idx)
        dlg.desc.setText(f"{default_pt} Yenileme Kaydı")

        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            try:
                self.db.add_transaction(customer_id, **data)
                if source_tx_id:
                    self.db.mark_policy_renewed(source_tx_id, True)
                self.reload_table()
                self._reload_current_view()
                self.load_renewals()
                self.load_report_data()
                self.load_dashboard_data()
                self.update_notification_badge()
                self.toast.show("Poliçe yenileme kaydı eklendi ve eski vade kapatıldı.", toast_type="success")
            except sqlite3.Error as exc:
                QMessageBox.warning(self, "Hata", f"Poliçe kaydedilirken hata oluştu:\n{exc}")

    def refresh_renewal_dynamic_combos(self):
        if hasattr(self, "renewal_comp_combo"):
            self.renewal_comp_combo.blockSignals(True)
            prev_c = self.renewal_comp_combo.currentData()
            self.renewal_comp_combo.clear()
            self.renewal_comp_combo.addItem("Tümü", "")
            for comp in self.db.get_active_companies():
                self.renewal_comp_combo.addItem(comp, comp)
            idx = self.renewal_comp_combo.findData(prev_c)
            if idx >= 0:
                self.renewal_comp_combo.setCurrentIndex(idx)
            self.renewal_comp_combo.blockSignals(False)

        if hasattr(self, "renewal_type_combo"):
            self.renewal_type_combo.blockSignals(True)
            prev_t = self.renewal_type_combo.currentData()
            self.renewal_type_combo.clear()
            self.renewal_type_combo.addItem("Tümü", "")
            for pt in self.db.get_active_policy_types():
                self.renewal_type_combo.addItem(pt, pt)
            idx = self.renewal_type_combo.findData(prev_t)
            if idx >= 0:
                self.renewal_type_combo.setCurrentIndex(idx)
            self.renewal_type_combo.blockSignals(False)

    def export_renewals_pdf(self):
        val = self.renewal_seg.current_data()
        company = self.renewal_comp_combo.currentData() or None
        p_type = self.renewal_type_combo.currentData() or None
        profile = self.db.get_agency_profile()
        ag_name = (profile.get("agency_name") or "KCM Sigorta").upper()

        if val == -1:
            records = self.db.get_upcoming_renewals(expired_only=True, company=company, policy_type=p_type)
            title = f"{ag_name} — VADESİ GEÇMİŞ POLİÇELER LİSTESİ"
        else:
            records = self.db.get_upcoming_renewals(days=val, company=company, policy_type=p_type)
            title = f"{ag_name} — {val} GÜNLÜK VADESİ YAKLAŞAN POLİÇELER LİSTESİ"

        html_content = build_renewals_pdf_html(title, records, agency_profile=profile)
        default_filename = f"yenileme_listesi_{datetime.now().strftime('%Y%m%d')}.pdf"
        export_html_to_pdf(self, html_content, default_filename)
