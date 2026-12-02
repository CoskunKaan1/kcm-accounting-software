from datetime import datetime
import os
from PyQt6 import QtWidgets, QtGui, QtCore
from PyQt6.QtWidgets import QMessageBox, QFileDialog

from utils.formatting import format_currency
from utils.policy_pdf_parser import parse_policy_pdf
from ui.icons import get_icon
from ui.theme import get_mono_font
from ui.widgets import (
    NumericTableWidgetItem,
    DateTableWidgetItem,
    SegmentedControl,
    EmptyStateWidget,
    ResponsiveToolbar,
    create_due_badge,
)
from ui.dialogs import ExternalPolicyDialog, WhatsAppDialog


class ExternalPoliciesTabMixin:
    """Sekme 4: Dış Poliçeler (Segmentli Filtre, Birleşik Vade Sütunu ve Boş Durum)."""

    def setup_external_policies_tab(self):
        tab = QtWidgets.QWidget()
        self.tabs.addTab(tab, get_icon("folder", color=self.tokens["accent"], size=16), "Dış Poliçeler")
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setContentsMargins(2, 4, 2, 2)
        layout.setSpacing(10)

        top_row = ResponsiveToolbar(h_spacing=7, v_spacing=6)

        upload_pdf_btn = QtWidgets.QPushButton(" PDF Yükle")
        upload_pdf_btn.setIcon(get_icon("upload", color="#ffffff", size=14))
        upload_pdf_btn.setObjectName("primaryBtn")
        upload_pdf_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        upload_pdf_btn.clicked.connect(self.upload_external_policy_pdf)
        top_row.add_left(upload_pdf_btn)

        manual_add_btn = QtWidgets.QPushButton(" Manuel Ekle")
        manual_add_btn.setIcon(get_icon("plus", color="#ffffff", size=14))
        manual_add_btn.setObjectName("successBtn")
        manual_add_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        manual_add_btn.clicked.connect(self.add_external_policy_manual)
        top_row.add_left(manual_add_btn)

        self.ext_days_seg = SegmentedControl([
            ("Tümü", None),
            ("15G", 15),
            ("30G", 30),
            ("60G", 60),
            ("Geciken", -1),
        ])
        self.ext_days_seg.selection_changed.connect(lambda _: self.load_external_policies())
        top_row.add_left(self.ext_days_seg)

        top_row.add_left(QtWidgets.QLabel("Şirket:"))
        self.ext_comp_combo = QtWidgets.QComboBox()
        self.ext_comp_combo.setMaximumWidth(150)
        self.ext_comp_combo.addItem("Tümü", "")
        for comp in self.db.get_active_companies():
            self.ext_comp_combo.addItem(comp, comp)
        self.ext_comp_combo.currentIndexChanged.connect(self.load_external_policies)
        top_row.add_left(self.ext_comp_combo)

        top_row.add_left(QtWidgets.QLabel("Tür:"))
        self.ext_type_combo = QtWidgets.QComboBox()
        self.ext_type_combo.setMaximumWidth(150)
        self.ext_type_combo.addItem("Tümü", "")
        for pt in self.db.get_active_policy_types():
            self.ext_type_combo.addItem(pt, pt)
        self.ext_type_combo.currentIndexChanged.connect(self.load_external_policies)
        top_row.add_left(self.ext_type_combo)

        self.ext_search = QtWidgets.QLineEdit()
        self.ext_search.setPlaceholderText("Müşteri, Plaka, Poliçe No ara...")
        self.ext_search.setClearButtonEnabled(True)
        self.ext_search.setMinimumWidth(155)
        self.ext_search.setMaximumWidth(230)
        self.ext_search.textChanged.connect(self.load_external_policies)
        top_row.add_right(self.ext_search)

        self.ext_refresh_btn = QtWidgets.QPushButton()
        self.ext_refresh_btn.setIcon(get_icon("refresh", color=self.tokens["accent"], size=15))
        self.ext_refresh_btn.setFixedWidth(34)
        self.ext_refresh_btn.setToolTip("Dış Poliçeleri Yenile")
        self.ext_refresh_btn.clicked.connect(self.load_external_policies)
        top_row.add_right(self.ext_refresh_btn)

        layout.addWidget(top_row)

        self.ext_info_label = QtWidgets.QLabel("Dış poliçeler yükleniyor...")
        self.ext_info_label.setProperty("role", "infoBannerText")
        layout.addWidget(self.ext_info_label)

        # Birleştirilmiş Vade & Kalan Süre sütunu ile 10 sütun
        self.ext_table = QtWidgets.QTableWidget(0, 10)
        self.ext_table.setHorizontalHeaderLabels([
            "ID", "Müşteri", "Telefon", "Plaka", "Poliçe Türü", "Şirket",
            "Poliçe No", "Prim Tutarı", "Vade & Kalan Süre", "Aksiyonlar"
        ])
        self.ext_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.ext_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.ext_table.verticalHeader().setVisible(False)
        self.ext_table.verticalHeader().setDefaultSectionSize(42)
        self.ext_table.setAlternatingRowColors(True)
        self.ext_table.setColumnHidden(0, True)

        self.ext_table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.ext_table.setColumnWidth(2, 98)
        self.ext_table.setColumnWidth(3, 88)
        self.ext_table.setColumnWidth(4, 110)
        self.ext_table.setColumnWidth(5, 105)
        self.ext_table.setColumnWidth(6, 108)
        self.ext_table.setColumnWidth(7, 102)
        self.ext_table.setColumnWidth(8, 138)
        self.ext_table.setColumnWidth(9, 215)
        self.ext_table.horizontalHeader().setStretchLastSection(False)
        self.ext_table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.ext_table.customContextMenuRequested.connect(self._show_external_context_menu)
        self.ext_table.itemDoubleClicked.connect(self._on_ext_double_clicked)
        self.ext_table.itemSelectionChanged.connect(self._check_batch_selection)

        ext_t_state = self.settings.value("ext_table_state_v3")
        if ext_t_state:
            self.ext_table.horizontalHeader().restoreState(ext_t_state)
        self.ext_table.setColumnHidden(0, True)
        ext_hdr = self.ext_table.horizontalHeader()
        ext_hdr.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        ext_hdr.setSectionResizeMode(8, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        ext_hdr.setSectionResizeMode(9, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)

        self.ext_table_stack = QtWidgets.QStackedWidget()
        self.ext_table_stack.addWidget(self.ext_table)
        self.ext_empty_state = EmptyStateWidget(
            "upload",
            "Henüz Dış Poliçe Kaydı Yok",
            "Rakip acenteden kesilmiş poliçe PDF'lerini pencereye sürükleyin veya dosya seçerek otomatik ayrıştırın.",
            "Poliçe PDF Yükle",
            self.upload_external_policy_pdf,
            tokens=self.tokens,
        )
        self.ext_table_stack.addWidget(self.ext_empty_state)
        layout.addWidget(self.ext_table_stack, 1)

    def load_external_policies(self):
        if not hasattr(self, 'ext_table'):
            return
        val = self.ext_days_seg.current_data() if hasattr(self, 'ext_days_seg') else None
        comp = self.ext_comp_combo.currentData() if hasattr(self, 'ext_comp_combo') else None
        pt = self.ext_type_combo.currentData() if hasattr(self, 'ext_type_combo') else None
        search = self.ext_search.text().strip() if hasattr(self, 'ext_search') else None

        expired_only = (val == -1)
        days = val if (val is not None and val > 0) else None

        records = self.db.list_external_policies(days=days, company=comp, policy_type=pt, search=search, expired_only=expired_only)
        self.ext_table.setSortingEnabled(False)
        self.ext_table.setRowCount(0)

        for r in records:
            self._insert_external_policy_row(r)
        self.ext_table.setSortingEnabled(True)

        if val == -1:
            self.ext_info_label.setText(f"Vadesi Geçmiş Dış Poliçeler: {len(records)} adet")
            self.ext_info_label.setProperty("role", "infoBannerDanger")
        elif days:
            self.ext_info_label.setText(f"Önümüzdeki {days} Gün İçinde Bitecek Dış Poliçeler: {len(records)} adet")
            self.ext_info_label.setProperty("role", "infoBannerText")
        else:
            self.ext_info_label.setText(f"Toplam {len(records)} adet dış poliçe kayıtlı.")
            self.ext_info_label.setProperty("role", "infoBannerText")

        self.ext_info_label.style().unpolish(self.ext_info_label)
        self.ext_info_label.style().polish(self.ext_info_label)

        if hasattr(self, "ext_table_stack"):
            self.ext_table_stack.setCurrentIndex(0 if records else 1)

        self.update_notification_badge()

    def _insert_external_policy_row(self, r):
        row = self.ext_table.rowCount()
        self.ext_table.insertRow(row)

        mono_bold = get_mono_font(9, bold=True)
        mono_reg = get_mono_font(9, bold=False)

        ep_id = r[0]
        c_name = r[1]
        phone = r[3] or ""
        plate = r[4] or "—"
        company = r[7] or "—"
        p_type = r[8] or "—"
        p_no = r[9] or "—"
        end_date = r[11][:10] if r[11] else "—"
        prem_raw = float(r[12]) if r[12] else 0.0
        currency = r[16] if len(r) > 16 else "TRY"
        orig_amt = float(r[17]) if len(r) > 17 and r[17] is not None else prem_raw
        ex_rate = float(r[18]) if len(r) > 18 and r[18] is not None else 1.0

        id_item = NumericTableWidgetItem(str(ep_id), raw_value=ep_id)
        id_item.setData(QtCore.Qt.ItemDataRole.UserRole, {
            'ep_id': ep_id, 'cust_name': c_name, 'phone': phone,
            'plate': plate, 'p_type': p_type, 'end_date': end_date,
        })
        self.ext_table.setItem(row, 0, id_item)
        self.ext_table.setItem(row, 1, QtWidgets.QTableWidgetItem(c_name))

        ph_item = QtWidgets.QTableWidgetItem(phone or "—")
        ph_item.setFont(mono_reg)
        self.ext_table.setItem(row, 2, ph_item)

        p_item = QtWidgets.QTableWidgetItem(plate)
        p_item.setFont(mono_bold)
        p_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.ext_table.setItem(row, 3, p_item)

        p_type_label = f"{p_type} [{format_currency(orig_amt, currency)}]" if (currency and currency != "TRY") else p_type
        self.ext_table.setItem(row, 4, QtWidgets.QTableWidgetItem(p_type_label))
        self.ext_table.setItem(row, 5, QtWidgets.QTableWidgetItem(company))

        pol_item = QtWidgets.QTableWidgetItem(p_no)
        pol_item.setFont(mono_reg)
        self.ext_table.setItem(row, 6, pol_item)

        prem_item = NumericTableWidgetItem(format_currency(prem_raw), raw_value=prem_raw)
        if currency and currency != "TRY":
            prem_item.setToolTip(f"Orijinal Prim: {format_currency(orig_amt, currency)} • Kur: {ex_rate:.4f}")
        prem_item.setFont(mono_bold)
        prem_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
        self.ext_table.setItem(row, 7, prem_item)

        # Birleşik Vade Bitiş & Kalan Süre hücresi (Sütun 8)
        badge, diff_days = create_due_badge(r[11] or "", self.is_dark_mode)
        d_item = NumericTableWidgetItem("" if badge else end_date, raw_value=diff_days)
        d_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.ext_table.setItem(row, 8, d_item)
        if badge:
            badge.setToolTip(f"Vade Bitiş Tarihi: {end_date}")
            self.ext_table.setCellWidget(row, 8, badge)

        action_widget = QtWidgets.QWidget()
        action_widget.setObjectName("actionCell")
        a_lay = QtWidgets.QHBoxLayout(action_widget)
        a_lay.setContentsMargins(6, 2, 6, 2)
        a_lay.setSpacing(4)
        a_lay.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)

        fixed_sp = QtWidgets.QSizePolicy.Policy.Fixed
        wa_btn = QtWidgets.QPushButton(" Teklif")
        wa_btn.setIcon(get_icon("whatsapp", color=self.tokens["whatsapp"], size=13))
        wa_btn.setObjectName("tableWaBtn")
        wa_btn.setSizePolicy(fixed_sp, fixed_sp)
        wa_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        wa_btn.clicked.connect(
            lambda _, cn=c_name, ph=phone, pl=plate, pt=p_type, ed=end_date:
            self._open_external_whatsapp(cn, ph, pl, pt, ed)
        )

        edit_btn = QtWidgets.QPushButton(" Düzenle")
        edit_btn.setIcon(get_icon("edit", color=self.tokens["accent"], size=13))
        edit_btn.setObjectName("tableEditBtn")
        edit_btn.setSizePolicy(fixed_sp, fixed_sp)
        edit_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        p_data = {
            'id': ep_id, 'customer_name': c_name, 'tc_no': r[2], 'phone': r[3],
            'plate_no': r[4], 'ruhsat_no': r[5], 'chassis_no': r[6],
            'insurance_company': r[7], 'policy_type': r[8], 'policy_no': r[9],
            'issue_date': r[10], 'end_date': r[11], 'premium': r[12], 'notes': r[13],
            'currency': currency, 'original_amount': orig_amt, 'exchange_rate': ex_rate,
        }
        edit_btn.clicked.connect(lambda _, d=p_data: self.edit_external_policy(d))

        del_btn = QtWidgets.QPushButton(" Sil")
        del_btn.setIcon(get_icon("trash", color=self.tokens["danger"], size=13))
        del_btn.setObjectName("tableDelBtn")
        del_btn.setSizePolicy(fixed_sp, fixed_sp)
        del_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        del_btn.clicked.connect(lambda _, eid=ep_id: self.delete_external_policy_by_id(eid))

        a_lay.addWidget(wa_btn)
        a_lay.addWidget(edit_btn)
        a_lay.addWidget(del_btn)
        self.ext_table.setCellWidget(row, 9, action_widget)

    def highlight_external_in_table(self, ep_id):
        self.tabs.setCurrentIndex(4)
        self.load_external_policies()
        for row in range(self.ext_table.rowCount()):
            item = self.ext_table.item(row, 0)
            if item and item.text() == str(ep_id):
                self.ext_table.selectRow(row)
                self.ext_table.scrollToItem(item)
                break

    def _show_external_context_menu(self, pos):
        item = self.ext_table.itemAt(pos)
        if not item:
            return
        row = item.row()
        self.ext_table.selectRow(row)
        ep_id_item = self.ext_table.item(row, 0)
        if not ep_id_item:
            return
        ep_id = int(ep_id_item.text())

        menu = QtWidgets.QMenu(self)
        ext_row = self.db.get_external_policy(ep_id)
        ext_pdf_rel = ext_row[19] if (ext_row and len(ext_row) > 19) else None
        if ext_pdf_rel:
            a_open_pdf = menu.addAction(get_icon("external_link", color=self.tokens["accent"], size=14), "Kayıtlı PDF'i Aç")
            a_open_pdf.triggered.connect(lambda: self._open_external_pdf(ext_pdf_rel))
        a_transfer = menu.addAction(get_icon("user", color=self.tokens["success"], size=14), "Müşteri Kartına Aktar")
        a_transfer.triggered.connect(lambda: self.convert_external_to_customer(ep_id))
        a_edit = menu.addAction(get_icon("edit", color=self.tokens["accent"], size=14), "Dış Poliçeyi Düzenle")
        a_edit.triggered.connect(lambda: self._edit_external_by_id(ep_id))
        a_wa = menu.addAction(get_icon("whatsapp", color=self.tokens["whatsapp"], size=14), "WhatsApp Teklif Mesajı")
        a_wa.triggered.connect(lambda: self._open_external_whatsapp_for_row(row))
        menu.addSeparator()
        a_del = menu.addAction(get_icon("trash", color=self.tokens["danger"], size=14), "Dış Poliçeyi Sil")
        a_del.triggered.connect(lambda: self.delete_external_policy_by_id(ep_id))
        menu.exec(self.ext_table.viewport().mapToGlobal(pos))

    def _on_ext_double_clicked(self, item):
        if not item or item.column() == 9:
            return
        ep_id_item = self.ext_table.item(item.row(), 0)
        if ep_id_item:
            self._edit_external_by_id(int(ep_id_item.text()))

    def refresh_ext_dynamic_combos(self):
        if hasattr(self, "ext_comp_combo"):
            self.ext_comp_combo.blockSignals(True)
            prev_c = self.ext_comp_combo.currentData()
            self.ext_comp_combo.clear()
            self.ext_comp_combo.addItem("Tümü", "")
            for comp in self.db.get_active_companies():
                self.ext_comp_combo.addItem(comp, comp)
            idx = self.ext_comp_combo.findData(prev_c)
            if idx >= 0:
                self.ext_comp_combo.setCurrentIndex(idx)
            self.ext_comp_combo.blockSignals(False)

        if hasattr(self, "ext_type_combo"):
            self.ext_type_combo.blockSignals(True)
            prev_t = self.ext_type_combo.currentData()
            self.ext_type_combo.clear()
            self.ext_type_combo.addItem("Tümü", "")
            for pt in self.db.get_active_policy_types():
                self.ext_type_combo.addItem(pt, pt)
            idx = self.ext_type_combo.findData(prev_t)
            if idx >= 0:
                self.ext_type_combo.setCurrentIndex(idx)
            self.ext_type_combo.blockSignals(False)

    def _edit_external_by_id(self, ep_id):
        r = self.db.get_external_policy(ep_id)
        if not r:
            return
        p_data = {
            'id': r[0], 'customer_name': r[1], 'tc_no': r[2], 'phone': r[3],
            'plate_no': r[4], 'ruhsat_no': r[5], 'chassis_no': r[6],
            'insurance_company': r[7], 'policy_type': r[8], 'policy_no': r[9],
            'issue_date': r[10], 'end_date': r[11], 'premium': r[12], 'notes': r[13],
            'currency': r[16] if len(r) > 16 else 'TRY',
            'original_amount': r[17] if len(r) > 17 else r[12],
            'exchange_rate': r[18] if len(r) > 18 else 1.0,
        }
        self.edit_external_policy(p_data)

    def _open_external_whatsapp_for_row(self, row):
        ep_id_item = self.ext_table.item(row, 0)
        if not ep_id_item:
            return
        r = self.db.get_external_policy(int(ep_id_item.text()))
        if r:
            self._open_external_whatsapp(r[1], r[3] or "", r[4] or "—", r[8] or "—", r[11][:10] if r[11] else "—")

    def _open_external_pdf(self, rel_path: str):
        abs_p = self.db.resolve_document_path(rel_path)
        if abs_p and os.path.isfile(abs_p):
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(abs_p))
        else:
            QMessageBox.warning(self, "Dosya Bulunamadı", "Dış poliçeye ait arşivlenmiş PDF diskte bulunamadı.")

    def upload_external_policy_pdf(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Kesilmiş Poliçe PDF'i Seç", "", "PDF Belgeleri (*.pdf);;Tüm Dosyalar (*)"
        )
        if not file_path:
            return
        parsed = parse_policy_pdf(file_path)
        if not parsed.get('success'):
            QMessageBox.warning(self, "Hata", f"PDF okunamadı:\n{parsed.get('error', 'Bilinmeyen hata')}")
            return

        matches = self.db.find_matching_customers_for_pdf(parsed)
        if matches and matches[0]['score'] >= 45:
            top = matches[0]
            msg = QMessageBox(self)
            msg.setWindowTitle("Kayıtlı Müşteri Eşleşti")
            msg.setIcon(QMessageBox.Icon.Question)
            msg.setText(f"Bu PDF mevcut müşteriniz <b>{top['full_name']}</b> ile eşleşti ({', '.join(top['reasons'])}).")
            msg.setInformativeText("Dış Poliçe yerine doğrudan müşterinin kartına ve PDF arşivine kaydetmek ister misiniz?")
            btn_cust = msg.addButton("Müşteri Kartına Ekle", QMessageBox.ButtonRole.AcceptRole)
            btn_ext = msg.addButton("Dış Poliçe Olarak Kaydet", QMessageBox.ButtonRole.ActionRole)
            msg.addButton("Vazgeç", QMessageBox.ButtonRole.RejectRole)
            msg.exec()
            if msg.clickedButton() == btn_cust:
                self.import_pdf_smart(file_path, pre_parsed=parsed, pre_matches=matches)
                return
            elif msg.clickedButton() != btn_ext:
                return

        dlg = ExternalPolicyDialog(self, initial_pdf_data=parsed, initial_pdf_path=file_path)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            self.db.add_external_policy(**data)
            self.load_external_policies()
            self.load_dashboard_data()
            self.update_notification_badge()
            self.toast.show("Dış poliçe ve PDF arşivi kaydedildi.", toast_type="success")

    def convert_external_to_customer(self, ep_id: int):
        """Dış poliçeyi (varsa arşivlenmiş PDF'i ile birlikte) mevcut veya yeni bir müşterinin kartına aktarır."""
        r = self.db.get_external_policy(ep_id)
        if not r:
            return
        parsed_like = {
            'success': True,
            'customer_name': r[1] or '',
            'tc_no': r[2] or '',
            'phone': r[3] or '',
            'plate_no': r[4] or '',
            'ruhsat_no': r[5] or '',
            'insurance_company': r[7] or '',
            'policy_type': r[8] or 'Trafik Sigortası',
            'policy_no': r[9] or '',
            'issue_date': r[10] or '',
            'end_date': r[11] or '',
            'premium': float(r[12] or 0),
            'currency': r[16] if len(r) > 16 else 'TRY',
        }
        pdf_rel = r[19] if len(r) > 19 else None
        pdf_abs = self.db.resolve_document_path(pdf_rel) if pdf_rel else ""
        has_pdf = bool(pdf_abs and os.path.isfile(pdf_abs))

        matches = self.db.find_matching_customers_for_pdf(parsed_like)
        target_cid = matches[0]['id'] if matches else None
        matched_info = (
            f"Otomatik Eşleşti: {matches[0]['full_name']} ({', '.join(matches[0]['reasons'])})"
            if matches else
            f"Dış poliçeden aktarılıyor ({r[1]}). Mevcut müşteri seçin veya 'Yeni Müşteri' oluşturun."
        )

        from ui.dialogs import TransactionDialog
        dlg = TransactionDialog(
            self,
            customer_id=target_cid,
            default_plate=r[4] or "",
            default_ruhsat=r[5] or "",
            initial_pdf_path=pdf_abs if has_pdf else None,
            show_scan_popup=False,
            allow_customer_selection=True,
            matched_info=matched_info,
            parsed_pdf_data=parsed_like,
        )
        # Dış poliçe alanlarını forma yansıt (PDF olmasa bile tam dolsun)
        if r[8]:
            idx = dlg.policy_type_combo.findText(r[8])
            if idx >= 0:
                dlg.policy_type_combo.setCurrentIndex(idx)
        if r[7]:
            idx = dlg.company_combo.findText(r[7])
            if idx >= 0:
                dlg.company_combo.setCurrentIndex(idx)
        if r[9]:
            dlg.policy_no.setText(r[9])
        if r[4]:
            dlg.plate_no.setText(r[4])
        if r[5]:
            dlg.ruhsat_no.setText(r[5])
        if float(r[17] if len(r) > 17 and r[17] is not None else (r[12] or 0)) > 0:
            curr = r[16] if len(r) > 16 else 'TRY'
            c_idx = dlg.currency_combo.findData(curr)
            if c_idx >= 0:
                dlg.currency_combo.setCurrentIndex(c_idx)
            dlg.amount.setValue(float(r[17] if len(r) > 17 and r[17] is not None else r[12]))
        if r[11]:
            try:
                ed = datetime.strptime(r[11][:10], "%Y-%m-%d")
                dlg.end_date.setDate(QtCore.QDate(ed.year, ed.month, ed.day))
            except ValueError:
                pass
        if r[13] and not dlg.desc.text().strip():
            dlg.desc.setText(r[13][:160])

        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted and dlg.customer_id:
            chosen_cid = dlg.customer_id
            if getattr(dlg, "archive_only_mode", False) and has_pdf:
                self.db.add_customer_document(
                    chosen_cid, pdf_abs, plate_no=r[4] or "", policy_type=r[8] or "", policy_no=r[9] or ""
                )
            else:
                tx_data = dlg.get_data()
                self.db.add_transaction(chosen_cid, **tx_data)
            self.db.delete_external_policy(ep_id)
            self.load_external_policies()
            self.reload_table()
            self.refresh_customer_combo()
            self.select_customer_in_table(chosen_cid)
            self.load_transactions_data(chosen_cid, self.current_filters)
            self.load_renewals()
            self.load_report_data()
            self.load_dashboard_data()
            self.update_notification_badge()
            self.toast.show("Kayıt ve PDF dosyası müşteri kartına aktarıldı.", toast_type="success")

    def add_external_policy_manual(self):
        dlg = ExternalPolicyDialog(self)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            self.db.add_external_policy(**data)
            self.load_external_policies()
            self.load_dashboard_data()
            self.update_notification_badge()
            self.toast.show("Dış poliçe başarıyla kaydedildi.", toast_type="success")

    def edit_external_policy(self, p_data):
        dlg = ExternalPolicyDialog(self, policy=p_data)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            self.db.update_external_policy(ep_id=p_data['id'], **data)
            self.load_external_policies()
            self.load_dashboard_data()
            self.update_notification_badge()
            self.toast.show("Dış poliçe güncellendi.", toast_type="success")

    def delete_external_policy_by_id(self, ep_id):
        if QMessageBox.question(
            self, "Dış Poliçeyi Sil", "Bu dış poliçe kaydını silmek istediğinize emin misiniz?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes:
            self.db.delete_external_policy(ep_id)
            self.load_external_policies()
            self.load_dashboard_data()
            self.update_notification_badge()
            self.toast.show("Dış poliçe silindi.", toast_type="warning")

    def _open_external_whatsapp(self, cust_name, phone, plate, policy_type, end_date):
        dlg = WhatsAppDialog(
            self, customer_name=cust_name, phone=phone, plate=plate,
            policy_type=policy_type, end_date=end_date, has_debt=True
        )
        idx = dlg.tmpl_combo.findData("dis_police_teklif")
        if idx >= 0:
            dlg.tmpl_combo.setCurrentIndex(idx)
            dlg._apply_template()
        dlg.exec()
