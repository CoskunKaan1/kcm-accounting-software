import sqlite3
from datetime import datetime
from PyQt6 import QtWidgets, QtGui, QtCore
from PyQt6.QtWidgets import QMessageBox, QInputDialog

from constants import PAYMENT_TYPE_LABELS
from utils.formatting import format_currency
from utils.pdf_exporter import export_html_to_pdf
from utils.pdf_templates import build_customer_statement_html, build_global_transactions_html
from ui.icons import get_icon
from ui.theme import get_mono_font, get_sans_font
from ui.widgets import (
    NumericTableWidgetItem,
    DateTableWidgetItem,
    EmptyStateWidget,
    ResponsiveToolbar,
    create_badge_widget,
    create_due_badge,
)
from ui.dialogs import TransactionDialog, WhatsAppDialog, FilterWizardDialog, InstallmentsDialog


class TransactionsTabMixin:
    """Sekme 2: Poliçeler & Tahsilat İşlemleri (Tekil Aranabilir Seçici, Görünür Taksit & Boş Durum)."""

    def setup_transactions_tab(self):
        tab = QtWidgets.QWidget()
        self.tabs.addTab(tab, get_icon("file_text", color=self.tokens["accent"], size=16), "Poliçeler & İşlemler")
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setContentsMargins(2, 4, 2, 2)
        layout.setSpacing(10)

        top_row = ResponsiveToolbar(h_spacing=8, v_spacing=6)

        cust_filter_lbl = QtWidgets.QLabel("Müşteri Filtresi:")
        top_row.add_left(cust_filter_lbl)
        self.customer_combo = QtWidgets.QComboBox()
        self.customer_combo.setMinimumWidth(210)
        self.customer_combo.setMaximumWidth(320)
        self.customer_combo.setEditable(True)
        self.customer_combo.setInsertPolicy(QtWidgets.QComboBox.InsertPolicy.NoInsert)
        if self.customer_combo.lineEdit():
            self.customer_combo.lineEdit().setPlaceholderText("Müşteri veya plaka seçin / yazarak arayın...")
            self.customer_combo.lineEdit().setClearButtonEnabled(True)

        completer = QtWidgets.QCompleter(self.customer_combo.model(), self.customer_combo)
        completer.setCaseSensitivity(QtCore.Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(QtCore.Qt.MatchFlag.MatchContains)
        completer.setCompletionMode(QtWidgets.QCompleter.CompletionMode.PopupCompletion)
        completer.activated[str].connect(self._on_completer_selected)
        self.customer_combo.setCompleter(completer)
        self.customer_combo.currentIndexChanged.connect(self._on_customer_combo_changed)
        top_row.add_left(self.customer_combo)

        self.tx_reset_cust_btn = QtWidgets.QPushButton("Tümü")
        self.tx_reset_cust_btn.setToolTip("Tüm müşterilerin poliçelerini göster")
        self.tx_reset_cust_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.tx_reset_cust_btn.clicked.connect(lambda: self.select_customer_in_combo(None))
        top_row.add_left(self.tx_reset_cust_btn)

        self.filter_wizard_btn = QtWidgets.QPushButton(" Filtrele")
        self.filter_wizard_btn.setIcon(get_icon("filter", color=self.tokens["accent"], size=14))
        self.filter_wizard_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.filter_wizard_btn.clicked.connect(self.open_filter_wizard)
        top_row.add_left(self.filter_wizard_btn)

        self.filter_active_label = QtWidgets.QLabel("")
        self.filter_active_label.setProperty("role", "infoBannerText")
        self.filter_active_label.setVisible(False)
        top_row.add_left(self.filter_active_label)

        self.filter_clear_btn = QtWidgets.QPushButton()
        self.filter_clear_btn.setIcon(get_icon("x", color=self.tokens["danger"], size=13))
        self.filter_clear_btn.setFixedWidth(28)
        self.filter_clear_btn.setToolTip("Aktif Filtreleri Temizle")
        self.filter_clear_btn.setVisible(False)
        self.filter_clear_btn.clicked.connect(self.clear_filters)
        top_row.add_left(self.filter_clear_btn)

        pdf_btn = QtWidgets.QPushButton(" PDF Döküm")
        pdf_btn.setIcon(get_icon("file_text", color="#ffffff", size=14))
        pdf_btn.setObjectName("primaryBtn")
        pdf_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        pdf_btn.clicked.connect(lambda: self.export_to_pdf())
        top_row.add_right(pdf_btn)

        add_tx_btn = QtWidgets.QPushButton(" Yeni Poliçe / Tahsilat")
        add_tx_btn.setIcon(get_icon("plus", color="#ffffff", size=14))
        add_tx_btn.setObjectName("successBtn")
        add_tx_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        add_tx_btn.clicked.connect(self.add_transaction)
        top_row.add_right(add_tx_btn)

        layout.addWidget(top_row)

        stats_layout = QtWidgets.QHBoxLayout()
        stats_layout.setSpacing(10)

        self.card_total_paid = self._create_stat_card("TOPLAM TAHSİLAT", "₺ 0,00", "success")
        self.card_total_debt = self._create_stat_card("TOPLAM POLİÇE / BORÇ", "₺ 0,00", "danger")
        self.card_net_balance = self._create_stat_card("KALAN NET BAKİYE", "₺ 0,00", "accent")

        stats_layout.addWidget(self.card_total_paid)
        stats_layout.addWidget(self.card_total_debt)
        stats_layout.addWidget(self.card_net_balance)
        layout.addLayout(stats_layout)

        self.transaction_table = QtWidgets.QTableWidget(0, 10)
        self.transaction_table.setHorizontalHeaderLabels([
            "ID", "Tarih", "Müşteri / İşlem Türü", "Sigorta Şirketi",
            "Plaka", "Poliçe No", "Tutar", "Tahsilat Durumu", "Vade Bitiş", "İşlemler"
        ])
        self.transaction_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.transaction_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.transaction_table.verticalHeader().setVisible(False)
        self.transaction_table.verticalHeader().setDefaultSectionSize(42)
        self.transaction_table.setAlternatingRowColors(True)
        self.transaction_table.setColumnHidden(0, True)

        self.transaction_table.setColumnWidth(1, 88)
        self.transaction_table.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.transaction_table.setColumnWidth(3, 112)
        self.transaction_table.setColumnWidth(4, 94)
        self.transaction_table.setColumnWidth(5, 106)
        self.transaction_table.setColumnWidth(6, 114)
        self.transaction_table.setColumnWidth(7, 148)
        self.transaction_table.setColumnWidth(8, 114)
        self.transaction_table.setColumnWidth(9, 285)
        self.transaction_table.horizontalHeader().setStretchLastSection(False)
        self.transaction_table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.transaction_table.customContextMenuRequested.connect(self._show_transaction_context_menu)
        self.transaction_table.itemDoubleClicked.connect(self._on_transaction_double_clicked)
        self.transaction_table.itemSelectionChanged.connect(self._check_batch_selection)

        tx_t_state = self.settings.value("transaction_table_state_v3")
        if tx_t_state:
            self.transaction_table.horizontalHeader().restoreState(tx_t_state)
        self.transaction_table.setColumnHidden(0, True)
        tx_hdr = self.transaction_table.horizontalHeader()
        tx_hdr.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        tx_hdr.setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.Stretch)
        tx_hdr.setSectionResizeMode(7, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        tx_hdr.setSectionResizeMode(8, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        tx_hdr.setSectionResizeMode(9, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)

        self.tx_table_stack = QtWidgets.QStackedWidget()
        self.tx_table_stack.addWidget(self.transaction_table)
        self.tx_empty_state = EmptyStateWidget(
            "file_text",
            "Kayıtlı Poliçe veya Tahsilat Bulunamadı",
            "Yeni bir poliçe kesimi ya da müşteri tahsilatı ekleyerek hesap hareketlerini takip edebilirsiniz.",
            "Yeni Poliçe / Tahsilat",
            self.add_transaction,
            tokens=self.tokens,
        )
        self.tx_table_stack.addWidget(self.tx_empty_state)
        layout.addWidget(self.tx_table_stack, 1)

    def _create_stat_card(self, title: str, default_val: str, tone: str):
        card = QtWidgets.QFrame()
        card.setObjectName("statCard")
        card_lay = QtWidgets.QVBoxLayout(card)
        card_lay.setContentsMargins(14, 9, 14, 9)
        card_lay.setSpacing(2)
        t_lbl = QtWidgets.QLabel(title)
        t_lbl.setProperty("role", "kpiTitle")
        v_lbl = QtWidgets.QLabel(default_val)
        v_lbl.setProperty("role", "kpiValue")
        v_lbl.setProperty("tone", tone)
        card_lay.addWidget(t_lbl)
        card_lay.addWidget(v_lbl)
        card.value_label = v_lbl
        card.title_label = t_lbl
        return card

    def _apply_tx_stats_to_cards(self, stats: dict):
        paid = stats['total_paid']
        debt = stats['total_debt']
        net = round(debt - paid, 2)

        self.card_total_paid.value_label.setText(format_currency(paid))
        self.card_total_debt.value_label.setText(format_currency(debt))
        self.card_net_balance.value_label.setText(format_currency(net))
        net_tone = "danger" if net > 0.005 else ("success" if net < -0.005 else "accent")
        self.card_net_balance.value_label.setProperty("tone", net_tone)
        self.card_net_balance.value_label.style().unpolish(self.card_net_balance.value_label)
        self.card_net_balance.value_label.style().polish(self.card_net_balance.value_label)

    def _sync_tx_empty_state(self, count: int):
        if not hasattr(self, "tx_table_stack"):
            return
        if count > 0:
            self.tx_table_stack.setCurrentIndex(0)
            return
        if self.current_filters:
            self.tx_empty_state.set_message(
                title="Filtreyle Eşleşen İşlem Yok",
                description="Seçtiğiniz tarih, şirket veya ödeme filtresine uyan poliçe ya da tahsilat bulunamadı.",
                action_visible=True,
            )
        else:
            self.tx_empty_state.set_message(
                title="Kayıtlı Poliçe veya Tahsilat Bulunamadı",
                description="Yeni bir poliçe kesimi ya da müşteri tahsilatı ekleyerek hesap hareketlerini takip edebilirsiniz.",
                action_visible=True,
            )
        self.tx_table_stack.setCurrentIndex(1)

    def load_transactions_data(self, customer_id, filters=None):
        if not customer_id:
            self.transaction_table.setRowCount(0)
            self._sync_tx_empty_state(0)
            return
        self.current_customer_id = customer_id
        customer = self.db.get_customer(customer_id)
        if not customer:
            return

        transactions = self.db.get_transactions(customer_id, filters)
        self._tx_doc_map = self.db.get_transaction_document_map(customer_id)
        self.transaction_table.setSortingEnabled(False)
        self.transaction_table.setRowCount(0)
        for tx in transactions:
            self._insert_transaction_row(tx, is_global=False, customer_info=customer)
        self.transaction_table.setSortingEnabled(True)
        self._sync_tx_empty_state(len(transactions))

        stats = self.db.get_transaction_stats(customer_id, filters=filters)
        self._apply_tx_stats_to_cards(stats)

    def load_all_transactions(self, filters=None):
        self.current_customer_id = None
        transactions = self.db.get_all_transactions(filters)
        self._tx_doc_map = self.db.get_transaction_document_map(None)
        self.transaction_table.setSortingEnabled(False)
        self.transaction_table.setRowCount(0)
        for tx in transactions:
            self._insert_transaction_row(tx, is_global=True)
        self.transaction_table.setSortingEnabled(True)
        self._sync_tx_empty_state(len(transactions))

        stats = self.db.get_transaction_stats(None, filters=filters)
        self._apply_tx_stats_to_cards(stats)

    def _insert_transaction_row(self, t, is_global=False, customer_info=None):
        row = self.transaction_table.rowCount()
        self.transaction_table.insertRow(row)

        mono_bold = get_mono_font(9, bold=True)
        mono_reg = get_mono_font(9, bold=False)

        tx_id = t[0]
        amount = float(t[1])
        desc = t[2] or ""
        tx_type = t[3]
        payment_type = t[4]
        date_str = t[5][:10] if t[5] else ""

        if is_global:
            cust_name = t[6]
            policy_type = t[7] or ""
            company = t[8] or ""
            policy_no = t[9] or ""
            plate_no = t[10] or ""
            end_date = t[11] or ""
            phone = t[12] if len(t) > 12 else ""
            ruhsat_no = t[13] if len(t) > 13 else ""
            cust_id = t[14] if len(t) > 14 else None
            currency = t[15] if len(t) > 15 else "TRY"
            orig_amt = float(t[16]) if len(t) > 16 and t[16] is not None else amount
            ex_rate = float(t[17]) if len(t) > 17 and t[17] is not None else 1.0
            inst_count = int(t[18]) if len(t) > 18 and t[18] is not None else 1
            parent_tx_id = t[21] if len(t) > 21 else None
            collected_amt = float(t[22]) if len(t) > 22 and t[22] is not None else 0.0
            linked_pol_lbl = (t[23] or "") if len(t) > 23 else ""
        else:
            cust_name = f"{customer_info[1]} {customer_info[2]}" if customer_info else ""
            policy_type = t[6] or ""
            company = t[7] or ""
            policy_no = t[8] or ""
            plate_no = t[9] or ""
            end_date = t[10] or ""
            phone = customer_info[4] if customer_info else ""
            ruhsat_no = t[11] if len(t) > 11 else ""
            cust_id = customer_info[0] if customer_info else self.current_customer_id
            currency = t[12] if len(t) > 12 else "TRY"
            orig_amt = float(t[13]) if len(t) > 13 and t[13] is not None else amount
            ex_rate = float(t[14]) if len(t) > 14 and t[14] is not None else 1.0
            inst_count = int(t[15]) if len(t) > 15 and t[15] is not None else 1
            parent_tx_id = t[18] if len(t) > 18 else None
            collected_amt = float(t[19]) if len(t) > 19 and t[19] is not None else 0.0
            linked_pol_lbl = (t[20] or "") if len(t) > 20 else ""

        is_income = tx_type == 'income'

        id_item = NumericTableWidgetItem(str(tx_id), raw_value=tx_id)
        id_item.setData(QtCore.Qt.ItemDataRole.UserRole, {
            'tx_id': tx_id, 'cust_id': cust_id, 'cust_name': cust_name,
            'phone': phone, 'plate': plate_no, 'p_type': policy_type,
            'end_date': end_date, 'tx_type': tx_type, 'parent_tx_id': parent_tx_id,
        })
        self.transaction_table.setItem(row, 0, id_item)

        d_item = DateTableWidgetItem(date_str, raw_date=date_str)
        d_item.setFont(mono_reg)
        d_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.transaction_table.setItem(row, 1, d_item)

        label_suffix = policy_type or desc or ("Tahsilat" if is_income else "Poliçe")
        if is_income and desc and policy_type and desc != policy_type:
            label_suffix = f"{desc}"
        if currency and currency != "TRY":
            label_suffix += f" [{format_currency(orig_amt, currency)} @ {ex_rate:.4f}]"
        if inst_count > 1:
            label_suffix += f" ({inst_count} Taksit)"
        main_type_text = f"{cust_name} • {label_suffix}" if is_global else label_suffix
        t_item = QtWidgets.QTableWidgetItem(main_type_text)
        t_item.setFont(get_sans_font(9, bold=True))
        self.transaction_table.setItem(row, 2, t_item)

        self.transaction_table.setItem(row, 3, QtWidgets.QTableWidgetItem(company or "—"))

        p_item = QtWidgets.QTableWidgetItem(plate_no or "—")
        p_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        p_item.setFont(mono_bold)
        self.transaction_table.setItem(row, 4, p_item)

        pol_item = QtWidgets.QTableWidgetItem(policy_no or "—")
        pol_item.setFont(mono_reg)
        self.transaction_table.setItem(row, 5, pol_item)

        color = QtGui.QColor(self.tokens["success"] if is_income else self.tokens["danger"])
        sign = "+ " if is_income else "- "
        amt_signed = amount if is_income else -amount
        amt_item = NumericTableWidgetItem(f"{sign}{format_currency(amount)}", raw_value=amt_signed)
        amt_item.setForeground(color)
        amt_item.setFont(mono_bold)
        amt_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
        self.transaction_table.setItem(row, 6, amt_item)

        # Sütun 7: Tahsilat Durumu (Poliçe için Kalan/Ödendi, Tahsilat için Bağlı Poliçe/Araç)
        if not is_income:
            rem_amt = round(max(0.0, amount - collected_amt), 2)
            st_item = NumericTableWidgetItem("", raw_value=rem_amt)
            st_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            self.transaction_table.setItem(row, 7, st_item)
            if rem_amt <= 0.005 and amount > 0:
                st_badge = create_badge_widget("Ödendi", "success", "check", self.is_dark_mode)
            elif collected_amt > 0.005:
                st_badge = create_badge_widget(f"Kalan: {format_currency(rem_amt)}", "warning", "wallet", self.is_dark_mode)
            else:
                st_badge = create_badge_widget("Ödenmedi", "danger", "alert_circle", self.is_dark_mode)
            st_badge.setToolTip(
                f"Poliçe Tutarı: {format_currency(amount)}\n"
                f"Alınan Tahsilat: {format_currency(collected_amt)}\n"
                f"Kalan Borç: {format_currency(rem_amt)}"
            )
            self.transaction_table.setCellWidget(row, 7, st_badge)
        else:
            st_item = NumericTableWidgetItem("" if parent_tx_id else "Genel Cari", raw_value=-1.0)
            st_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            if not parent_tx_id:
                st_item.setForeground(QtGui.QColor(self.tokens["text_muted"]))
            self.transaction_table.setItem(row, 7, st_item)
            if parent_tx_id:
                raw_lbl = linked_pol_lbl or f"Poliçe #{parent_tx_id}"
                lbl_txt = (raw_lbl[:18] + "…") if len(raw_lbl) > 19 else raw_lbl
                st_badge = create_badge_widget(lbl_txt, "info", "car", self.is_dark_mode)
                st_badge.setToolTip(f"Mahsup Edilen Poliçe: {raw_lbl}")
                self.transaction_table.setCellWidget(row, 7, st_badge)

        # Sütun 8: Vade Bitiş
        ed_item = DateTableWidgetItem(end_date or "—", raw_date=end_date or "")
        ed_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.transaction_table.setItem(row, 8, ed_item)
        if end_date and len(end_date.strip()) >= 8:
            badge, _ = create_due_badge(end_date, self.is_dark_mode)
            if badge:
                ed_item.setText("")
                self.transaction_table.setCellWidget(row, 8, badge)

        action_widget = QtWidgets.QWidget()
        action_widget.setObjectName("actionCell")
        a_lay = QtWidgets.QHBoxLayout(action_widget)
        a_lay.setContentsMargins(6, 2, 6, 2)
        a_lay.setSpacing(4)
        a_lay.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)

        fixed_sp = QtWidgets.QSizePolicy.Policy.Fixed
        if not is_income:
            inst_lbl = f" Tahsilat ({inst_count}T)" if inst_count > 1 else " Tahsilat"
            inst_ic = "layers" if inst_count > 1 else "wallet"
            inst_btn = QtWidgets.QPushButton(inst_lbl)
            inst_btn.setIcon(get_icon(inst_ic, color=self.tokens["accent"], size=12))
            inst_btn.setObjectName("tableRenewBtn")
            inst_btn.setSizePolicy(fixed_sp, fixed_sp)
            inst_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            inst_btn.setToolTip("Poliçe Tahsilat Geçmişi, Ödeme Ekleme & Taksit Planı")
            inst_btn.clicked.connect(lambda _, tid=tx_id: self._open_installments_for_tx(tid))
            a_lay.addWidget(inst_btn)

        tx_doc = getattr(self, "_tx_doc_map", {}).get(tx_id)
        if tx_doc:
            pdf_open_btn = QtWidgets.QPushButton(" PDF")
            pdf_open_btn.setIcon(get_icon("file_text", color=self.tokens["accent"], size=12))
            pdf_open_btn.setObjectName("tableEditBtn")
            pdf_open_btn.setSizePolicy(fixed_sp, fixed_sp)
            pdf_open_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            pdf_open_btn.setToolTip(f"Kayıtlı PDF'i Aç: {tx_doc['file_name']}")
            pdf_open_btn.clicked.connect(lambda _, did=tx_doc['id']: self._open_customer_doc_by_id(did))
            a_lay.addWidget(pdf_open_btn)

        edit_btn = QtWidgets.QPushButton(" Düzenle")
        edit_btn.setIcon(get_icon("edit", color=self.tokens["accent"], size=13))
        edit_btn.setObjectName("tableEditBtn")
        edit_btn.setSizePolicy(fixed_sp, fixed_sp)
        edit_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        tx_data = {
            'id': tx_id, 'customer_id': cust_id, 'amount': amount, 'description': desc,
            'transaction_type': tx_type, 'payment_type': payment_type,
            'date': t[5], 'policy_type': policy_type,
            'insurance_company': company, 'policy_no': policy_no,
            'plate_no': plate_no, 'end_date': end_date, 'ruhsat_no': ruhsat_no,
            'currency': currency, 'original_amount': orig_amt, 'exchange_rate': ex_rate,
            'installment_count': inst_count, 'parent_transaction_id': parent_tx_id,
        }
        edit_btn.clicked.connect(lambda _, d=tx_data: self.edit_transaction_dialog(d))

        del_btn = QtWidgets.QPushButton(" Sil")
        del_btn.setIcon(get_icon("trash", color=self.tokens["danger"], size=13))
        del_btn.setObjectName("tableDelBtn")
        del_btn.setSizePolicy(fixed_sp, fixed_sp)
        del_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        del_btn.clicked.connect(lambda _, tid=tx_id: self.delete_transaction_by_id(tid))

        a_lay.addWidget(edit_btn)
        a_lay.addWidget(del_btn)
        self.transaction_table.setCellWidget(row, 9, action_widget)

    def refresh_customer_combo(self):
        self.customer_combo.blockSignals(True)
        prev_cid = self.current_customer_id
        self.customer_combo.clear()
        self.customer_combo.addItem("Tüm Poliçeler (Genel Liste)", None)
        for c in self.db.list_customers():
            plate_info = f" • [{c[8]}]" if c[8] else ""
            self.customer_combo.addItem(f"{c[1]} {c[2]}{plate_info}", c[0])
        if prev_cid:
            idx = self.customer_combo.findData(prev_cid)
            if idx >= 0:
                self.customer_combo.setCurrentIndex(idx)
            else:
                self.customer_combo.setCurrentIndex(0)
        else:
            self.customer_combo.setCurrentIndex(0)
        self.customer_combo.blockSignals(False)

    def _on_completer_selected(self, text: str):
        idx = self.customer_combo.findText(text, QtCore.Qt.MatchFlag.MatchExactly)
        if idx >= 0:
            self.customer_combo.setCurrentIndex(idx)

    def _on_customer_combo_changed(self):
        idx = self.customer_combo.currentIndex()
        if idx < 0 or self.customer_combo.itemText(idx) != self.customer_combo.currentText():
            return
        cid = self.customer_combo.currentData()
        if cid:
            self.current_customer_id = cid
            self.load_transactions_data(cid, self.current_filters)
        else:
            self.current_customer_id = None
            self.load_all_transactions(self.current_filters)

    def select_customer_in_combo(self, customer_id):
        idx = self.customer_combo.findData(customer_id)
        if idx >= 0:
            self.customer_combo.setCurrentIndex(idx)
        elif customer_id is None:
            self.customer_combo.setCurrentIndex(0)

    def open_filter_wizard(self):
        dlg = FilterWizardDialog(self, current_filters=self.current_filters)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            self.current_filters = dlg.get_filters()
            self._update_filter_badge()
            self._reload_current_view()

    def clear_filters(self):
        self.current_filters = {}
        self._update_filter_badge()
        self._reload_current_view()

    def _update_filter_badge(self):
        if self.current_filters:
            self.filter_wizard_btn.setObjectName("filterActiveBtn")
            self.filter_wizard_btn.style().unpolish(self.filter_wizard_btn)
            self.filter_wizard_btn.style().polish(self.filter_wizard_btn)
            parts = []
            if self.current_filters.get('type'):
                parts.append("Tahsilatlar" if self.current_filters['type'] == 'income' else "Poliçeler")
            if self.current_filters.get('company'):
                parts.append(self.current_filters['company'])
            if self.current_filters.get('policy_type'):
                parts.append(self.current_filters['policy_type'])
            if self.current_filters.get('payment'):
                parts.append(PAYMENT_TYPE_LABELS.get(self.current_filters['payment'], self.current_filters['payment']))
            if self.current_filters.get('start_date') and self.current_filters.get('end_date'):
                sd = self.current_filters['start_date'].strftime("%d.%m.%Y")
                ed = self.current_filters['end_date'].strftime("%d.%m.%Y")
                parts.append(f"{sd}–{ed}")
            self.filter_active_label.setText(f"Filtre: {', '.join(parts)}")
            self.filter_active_label.setVisible(True)
            self.filter_clear_btn.setVisible(True)
        else:
            self.filter_wizard_btn.setObjectName("")
            self.filter_wizard_btn.style().unpolish(self.filter_wizard_btn)
            self.filter_wizard_btn.style().polish(self.filter_wizard_btn)
            self.filter_active_label.setVisible(False)
            self.filter_clear_btn.setVisible(False)

    def _reload_current_view(self):
        if self.current_customer_id:
            self.load_transactions_data(self.current_customer_id, self.current_filters)
        else:
            self.load_all_transactions(self.current_filters)

    def highlight_transaction_in_table(self, tx_id):
        self.tabs.setCurrentIndex(2)
        self.customer_combo.setCurrentIndex(0)
        self.load_all_transactions()
        for row in range(self.transaction_table.rowCount()):
            item = self.transaction_table.item(row, 0)
            if item and item.text() == str(tx_id):
                self.transaction_table.selectRow(row)
                self.transaction_table.scrollToItem(item)
                break

    def _show_transaction_context_menu(self, pos):
        item = self.transaction_table.itemAt(pos)
        if not item:
            return
        row = item.row()
        self.transaction_table.selectRow(row)
        tx_id_item = self.transaction_table.item(row, 0)
        if not tx_id_item:
            return
        tx_id = int(tx_id_item.text())
        u_data = tx_id_item.data(QtCore.Qt.ItemDataRole.UserRole) or {}
        is_policy_row = u_data.get('tx_type') == 'expense'

        menu = QtWidgets.QMenu(self)
        if is_policy_row and u_data.get('cust_id'):
            a_collect = menu.addAction(
                get_icon("wallet", color=self.tokens["success"], size=14),
                "Bu Poliçe İçin Tahsilat Al",
            )
            a_collect.triggered.connect(lambda: self._quick_collect_for_policy(tx_id, u_data['cust_id']))
        a_inst = menu.addAction(
            get_icon("layers", color=self.tokens["accent"], size=14),
            "Poliçe Tahsilat Geçmişi & Taksitler",
        )
        a_inst.triggered.connect(lambda: self._open_installments_for_tx(tx_id))
        tx_doc = self.db.get_document_for_transaction(tx_id)
        if tx_doc:
            a_doc_open = menu.addAction(get_icon("external_link", color=self.tokens["accent"], size=14), "Kayıtlı PDF'i Aç")
            a_doc_open.triggered.connect(lambda: self._open_customer_doc_by_id(tx_doc["id"]))
            a_doc_dir = menu.addAction(get_icon("folder", color=self.tokens["accent"], size=14), "PDF'i Klasörde Göster")
            a_doc_dir.triggered.connect(lambda: self._reveal_customer_doc_by_id(tx_doc["id"]))
        a_doc_add = menu.addAction(
            get_icon("paperclip", color=self.tokens["primary"], size=14),
            "Kayıtlı PDF'i Değiştir" if tx_doc else "Bu İşleme PDF Ekle",
        )
        a_doc_add.triggered.connect(lambda: self.attach_pdf_to_transaction(tx_id))
        a_edit = menu.addAction(get_icon("edit", color=self.tokens["accent"], size=14), "Poliçeyi / İşlemi Düzenle")
        a_edit.triggered.connect(lambda: self._edit_transaction_by_id(tx_id))
        a_wa = menu.addAction(get_icon("whatsapp", color=self.tokens["whatsapp"], size=14), "WhatsApp Mesajı Gönder")
        a_wa.triggered.connect(lambda: self._send_whatsapp_for_tx(tx_id))
        a_pdf = menu.addAction(get_icon("file_text", color=self.tokens["accent"], size=14), "PDF Döküm / Ekstre")
        a_pdf.triggered.connect(lambda: self.export_to_pdf())
        menu.addSeparator()
        a_del = menu.addAction(get_icon("trash", color=self.tokens["danger"], size=14), "İşlemi Sil")
        a_del.triggered.connect(lambda: self.delete_transaction_by_id(tx_id))
        menu.exec(self.transaction_table.viewport().mapToGlobal(pos))

    def _quick_collect_for_policy(self, policy_tx_id: int, cust_id: int):
        if not cust_id:
            return
        dlg = TransactionDialog(
            self,
            customer_id=cust_id,
            initial_mode="income",
            preselected_policy_id=policy_tx_id,
        )
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            try:
                self.db.add_transaction(cust_id, **data)
                self.reload_table()
                self._reload_current_view()
                self.load_dashboard_data()
                self.update_notification_badge()
                self.toast.show("Tahsilat seçili poliçeye işlendi.", toast_type="success")
            except sqlite3.Error as exc:
                QMessageBox.warning(self, "Veritabanı Hatası", f"Tahsilat işlenirken hata oluştu:\n{exc}")

    def _open_installments_for_tx(self, tx_id: int):
        dlg = InstallmentsDialog(self, db=self.db, transaction_id=tx_id, title_info=f"Poliçe İşlemi #{tx_id}")
        dlg.exec()
        if dlg.changed:
            self.reload_table()
            self._reload_current_view()
            self.load_dashboard_data()
            self.update_notification_badge()

    def _on_transaction_double_clicked(self, item):
        if not item or item.column() == 9:
            return
        tx_id_item = self.transaction_table.item(item.row(), 0)
        if tx_id_item:
            self._edit_transaction_by_id(int(tx_id_item.text()))

    def _edit_transaction_by_id(self, tx_id):
        cur = self.db.conn.cursor()
        cur.execute(
            "SELECT id, customer_id, amount, description, transaction_type, payment_type, date, "
            "policy_type, insurance_company, policy_no, plate_no, end_date, ruhsat_no, "
            "COALESCE(currency, 'TRY'), COALESCE(original_amount, amount), "
            "COALESCE(exchange_rate, 1.0), COALESCE(installment_count, 1), parent_transaction_id "
            "FROM transactions WHERE id = ?", (tx_id,)
        )
        row = cur.fetchone()
        if not row:
            return
        tx_data = {
            'id': row[0], 'customer_id': row[1], 'amount': float(row[2]),
            'description': row[3] or "", 'transaction_type': row[4],
            'payment_type': row[5], 'date': row[6], 'policy_type': row[7] or "",
            'insurance_company': row[8] or "", 'policy_no': row[9] or "",
            'plate_no': row[10] or "", 'end_date': row[11] or "", 'ruhsat_no': row[12] or "",
            'currency': row[13], 'original_amount': float(row[14]),
            'exchange_rate': float(row[15]), 'installment_count': int(row[16]),
            'parent_transaction_id': row[17],
        }
        self.edit_transaction_dialog(tx_data)

    def _send_whatsapp_for_tx(self, tx_id):
        cur = self.db.conn.cursor()
        cur.execute(
            "SELECT t.customer_id, t.plate_no, t.policy_type, t.end_date, "
            "c.first_name, c.last_name, c.phone, c.debt "
            "FROM transactions t JOIN customers c ON t.customer_id = c.id WHERE t.id = ?", (tx_id,)
        )
        r = cur.fetchone()
        if not r:
            return
        c_name = f"{r[4]} {r[5]}"
        debt_val = float(r[7] or 0)
        dlg = WhatsAppDialog(
            self, customer_name=c_name, phone=r[6] or "",
            debt_str=format_currency(debt_val) if debt_val > 0 else "₺ 0,00",
            plate=r[1] or "", policy_type=r[2] or "", end_date=r[3] or "",
            has_debt=debt_val > 0.005,
        )
        dlg.exec()

    def _resolve_target_customer_id(self):
        """Aktif sekmedeki veya combo'daki müşteriyi bulur; yoksa kullanıcıya seçtirir."""
        cid = self.current_customer_id or self.get_selected_id()
        if cid:
            return cid

        customers = self.db.list_customers()
        if not customers:
            QMessageBox.information(self, "Müşteri Bulunamadı", "Önce en az bir müşteri kaydı oluşturmalısınız.")
            return None

        items = [f"{c[1]} {c[2]}" + (f" [{c[8]}]" if c[8] else "") for c in customers]
        choice, ok = QInputDialog.getItem(
            self, "Müşteri Seçin", "Poliçe / tahsilat eklenecek müşteriyi seçin:", items, 0, False
        )
        if ok and choice in items:
            return customers[items.index(choice)][0]
        return None

    def add_transaction(self):
        selected_id = self._resolve_target_customer_id()
        if not selected_id:
            return
        cust = self.db.get_customer(selected_id)
        default_plate = cust[8] if (cust and len(cust) > 8) else ""
        default_ruhsat = cust[9] if (cust and len(cust) > 9) else ""

        dlg = TransactionDialog(self, selected_id, default_plate=default_plate, default_ruhsat=default_ruhsat)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            try:
                self.db.add_transaction(selected_id, **data)
                self.reload_table()
                self.current_customer_id = selected_id
                self.load_transactions_data(selected_id, self.current_filters)
                self.customer_combo.blockSignals(True)
                self.select_customer_in_combo(selected_id)
                self.customer_combo.blockSignals(False)
                self.load_renewals()
                self.load_report_data()
                self.load_dashboard_data()
                self.update_notification_badge()
                self.tabs.setCurrentIndex(2)
                self.toast.show("Poliçe / işlem kaydı başarıyla eklendi.", toast_type="success")
            except sqlite3.Error as exc:
                QMessageBox.warning(self, "Veritabanı Hatası", f"İşlem eklenirken hata oluştu:\n{exc}")

    def edit_transaction_dialog(self, tx_dict):
        target_cid = tx_dict.get('customer_id') or self.current_customer_id
        dlg = TransactionDialog(self, target_cid, transaction=tx_dict)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            try:
                self.db.update_transaction(tx_dict['id'], **data)
                self.reload_table()
                self._reload_current_view()
                self.load_renewals()
                self.load_report_data()
                self.load_dashboard_data()
                self.update_notification_badge()
                self.toast.show("İşlem kaydı güncellendi.", toast_type="success")
            except sqlite3.Error as exc:
                QMessageBox.warning(self, "Veritabanı Hatası", f"Poliçe güncellenirken hata oluştu:\n{exc}")

    def delete_transaction_by_id(self, tx_id):
        reply = QMessageBox.question(
            self, "Silme Onayı", "Bu poliçe / işlem kaydını silmek istediğinize emin misiniz?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            try:
                cur = self.db.conn.cursor()
                cur.execute("""
                    SELECT id, customer_id, amount, description, transaction_type, payment_type, date,
                           policy_type, insurance_company, policy_no, plate_no, end_date, ruhsat_no,
                           COALESCE(is_adjustment, 0), COALESCE(is_renewed, 0),
                           COALESCE(currency, 'TRY'), COALESCE(original_amount, amount),
                           COALESCE(exchange_rate, 1.0), COALESCE(installment_count, 1),
                           parent_transaction_id
                    FROM transactions WHERE id = ?
                """, (tx_id,))
                snapshot = cur.fetchone()

                self.db.delete_transaction(tx_id)
                self.reload_table()
                self._reload_current_view()
                self.load_renewals()
                self.load_report_data()
                self.load_dashboard_data()
                self.update_notification_badge()

                if snapshot:
                    def undo_single():
                        self.db.add_transaction(
                            customer_id=snapshot[1], amount=snapshot[2], description=snapshot[3],
                            transaction_type=snapshot[4], payment_type=snapshot[5], date=snapshot[6],
                            policy_type=snapshot[7], insurance_company=snapshot[8], policy_no=snapshot[9],
                            plate_no=snapshot[10], end_date=snapshot[11], ruhsat_no=snapshot[12],
                            is_adjustment=snapshot[13], is_renewed=snapshot[14],
                            currency=snapshot[15], original_amount=snapshot[16],
                            exchange_rate=snapshot[17], installment_count=snapshot[18],
                            parent_transaction_id=snapshot[19],
                        )
                        self.reload_table()
                        self._reload_current_view()
                        self.load_renewals()
                        self.load_report_data()
                        self.load_dashboard_data()
                        self.update_notification_badge()
                        self.toast.show("İşlem başarıyla geri yüklendi.", toast_type="success")

                    self.toast.show(
                        "Poliçe / işlem silindi.",
                        toast_type="warning",
                        duration_ms=7000,
                        undo_callback=undo_single,
                    )
            except sqlite3.Error as exc:
                QMessageBox.warning(self, "Hata", f"Silme sırasında hata oluştu:\n{exc}")

    def export_to_pdf(self, selected_tx_ids=None):
        """Poliçeler / Müşteri hareketlerini filtrelerle uyumlu toplamlarla PDF'e aktarır."""
        target_cid = self.current_customer_id
        if target_cid:
            customer = self.db.get_customer(target_cid)
            if not customer:
                QMessageBox.warning(self, "Hata", "Müşteri bilgileri alınamadı.")
                return

            transactions = self.db.get_transactions(target_cid, self.current_filters)
            if selected_tx_ids:
                transactions = [t for t in transactions if t[0] in selected_tx_ids]
                total_paid = sum(float(t[1]) for t in transactions if t[3] == 'income')
                total_debt = sum(float(t[1]) for t in transactions if t[3] == 'expense')
            else:
                stats = self.db.get_transaction_stats(target_cid, filters=self.current_filters)
                total_paid = stats['total_paid']
                total_debt = stats['total_debt']

            c_name = f"{customer[1]} {customer[2]}"
            profile = self.db.get_agency_profile()
            html_content = build_customer_statement_html(
                c_name, transactions, total_paid, total_debt,
                is_selected_subset=bool(selected_tx_ids), agency_profile=profile
            )
            clean_name = "".join(c for c in c_name if c.isalnum() or c in (' ', '_', '-')).strip()
            suffix = "_secili" if selected_tx_ids else ""
            default_filename = f"hareket_dokumu_{clean_name}{suffix}_{datetime.now().strftime('%Y%m%d')}.pdf"
            export_html_to_pdf(self, html_content, default_filename)
        else:
            transactions = self.db.get_all_transactions(self.current_filters)
            if selected_tx_ids:
                transactions = [t for t in transactions if t[0] in selected_tx_ids]
                total_paid = sum(float(t[1]) for t in transactions if t[3] == 'income')
                total_debt = sum(float(t[1]) for t in transactions if t[3] == 'expense')
            else:
                stats = self.db.get_transaction_stats(None, filters=self.current_filters)
                total_paid = stats['total_paid']
                total_debt = stats['total_debt']

            profile = self.db.get_agency_profile()
            html_content = build_global_transactions_html(
                transactions, total_paid, total_debt,
                is_selected_subset=bool(selected_tx_ids), agency_profile=profile
            )
            suffix = "_secili" if selected_tx_ids else ""
            default_filename = f"genel_hareket_dokumu{suffix}_{datetime.now().strftime('%Y%m%d')}.pdf"
            export_html_to_pdf(self, html_content, default_filename)
