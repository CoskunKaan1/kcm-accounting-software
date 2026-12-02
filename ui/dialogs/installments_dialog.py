from datetime import datetime
from PyQt6 import QtWidgets, QtGui, QtCore
from PyQt6.QtWidgets import QHeaderView, QMessageBox

from constants import PAYMENT_TYPES, PAYMENT_TYPE_LABELS
from utils.formatting import format_currency
from ui.icons import get_icon, get_pixmap
from ui.theme import get_tokens, get_mono_font
from ui.widgets import SectionCard, EmptyStateWidget, animate_progress_bar


class InstallmentsDialog(QtWidgets.QDialog):
    """Poliçe bazlı tahsilat geçmişi, ödeme ekleme/silme ve taksit planı yönetim penceresi."""

    def __init__(self, parent=None, db=None, transaction_id: int = None, title_info: str = ""):
        super().__init__(parent)
        self.db = db
        self.transaction_id = transaction_id
        self.title_info = title_info
        self.is_dark = getattr(parent, 'is_dark_mode', False) if parent else False
        self.is_dark_mode = self.is_dark
        self.tokens = get_tokens(self.is_dark)
        self.changed = False
        self._policy_detail = None

        self.setWindowTitle("Poliçe Tahsilat Geçmişi & Ödeme Planı")
        self.resize(780, 590)
        self.setMinimumSize(640, 440)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)

        # Üst Başlık & Hızlı Tahsilat Ekle Butonu
        header = QtWidgets.QHBoxLayout()
        header.setSpacing(10)
        ic = QtWidgets.QLabel()
        ic.setPixmap(get_pixmap("layers", color=self.tokens["accent"], size=24))
        header.addWidget(ic)

        t_box = QtWidgets.QVBoxLayout()
        t_box.setSpacing(2)
        t_lbl = QtWidgets.QLabel("Poliçe Tahsilat Geçmişi & Ödeme Planı")
        t_lbl.setProperty("role", "sectionTitle")
        self.sub_lbl = QtWidgets.QLabel(title_info or f"İşlem #{transaction_id}")
        self.sub_lbl.setProperty("role", "kpiSub")
        self.sub_lbl.setWordWrap(True)
        t_box.addWidget(t_lbl)
        t_box.addWidget(self.sub_lbl)
        header.addLayout(t_box, 1)

        self.add_payment_btn = QtWidgets.QPushButton(" Tahsilat Ekle")
        self.add_payment_btn.setIcon(get_icon("plus", color="#ffffff", size=14))
        self.add_payment_btn.setObjectName("successBtn")
        self.add_payment_btn.setAutoDefault(False)
        self.add_payment_btn.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
        self.add_payment_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.add_payment_btn.clicked.connect(self._open_add_collection_dialog)
        header.addWidget(self.add_payment_btn)
        layout.addLayout(header)

        # Özet KPI Kartları + Ödeme Yüzdesi Çubuğu
        kpi_row = QtWidgets.QHBoxLayout()
        kpi_row.setSpacing(10)
        self.card_policy_total = self._make_kpi("POLİÇE TUTARI", "₺ 0,00", "accent")
        self.card_policy_paid = self._make_kpi("ALINAN TAHSİLAT", "₺ 0,00", "success")
        self.card_policy_remaining = self._make_kpi("KALAN POLİÇE BORCU", "₺ 0,00", "danger")
        kpi_row.addWidget(self.card_policy_total)
        kpi_row.addWidget(self.card_policy_paid)
        kpi_row.addWidget(self.card_policy_remaining)
        layout.addLayout(kpi_row)

        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setObjectName("targetProgressBar")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)

        # Kart 1: Alınan Tahsilatlar Geçmişi
        payments_card = SectionCard(
            "Alınan Tahsilatlar Geçmişi",
            "Bu poliçeye ne zaman, hangi yöntemle ve ne kadar ödeme alındığının kronolojik kaydı",
        )
        self.payments_stack = QtWidgets.QStackedWidget()
        self.payments_table = QtWidgets.QTableWidget(0, 5)
        self.payments_table.setHorizontalHeaderLabels(["Tarih & Saat", "Ödeme Şekli", "Açıklama / Not", "Tutar (₺)", "İşlem"])
        self.payments_table.verticalHeader().setVisible(False)
        self.payments_table.verticalHeader().setDefaultSectionSize(38)
        self.payments_table.setAlternatingRowColors(True)
        self.payments_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.payments_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.payments_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.payments_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.payments_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.payments_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.payments_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)

        self.payments_empty = EmptyStateWidget(
            "wallet",
            "Henüz Tahsilat Kaydı Yok",
            "Bu poliçe için henüz işlenmiş bir ödeme bulunmuyor. 'Tahsilat Ekle' butonunu veya aşağıdaki taksit planını kullanabilirsiniz.",
            tokens=self.tokens,
        )
        self.payments_stack.addWidget(self.payments_table)
        self.payments_stack.addWidget(self.payments_empty)
        payments_card.addWidget(self.payments_stack, 1)
        layout.addWidget(payments_card, 1)

        # Kart 2: Taksit Planı (Yalnız çoklu taksitli poliçelerde görünür)
        self.installments_card = SectionCard("Taksit Planı", "Vadeli taksitleri tek tıkla seçili ödeme yöntemiyle tahsil edin")
        self.installments_card.header_right_layout.addWidget(QtWidgets.QLabel("Ödeme Yöntemi:"))
        self.inst_payment_combo = QtWidgets.QComboBox()
        for code, lbl in PAYMENT_TYPES:
            self.inst_payment_combo.addItem(lbl, code)
        self.installments_card.header_right_layout.addWidget(self.inst_payment_combo)

        self.table = QtWidgets.QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Taksit", "Vade Tarihi", "Tutar (₺)", "Durum", "İşlem"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setMaximumHeight(185)
        self.installments_card.addWidget(self.table, 1)
        layout.addWidget(self.installments_card)

        self.summary_lbl = QtWidgets.QLabel("")
        self.summary_lbl.setProperty("role", "infoBannerText")
        layout.addWidget(self.summary_lbl)

        btn_row = QtWidgets.QHBoxLayout()
        close_btn = QtWidgets.QPushButton("Kapat")
        close_btn.clicked.connect(self.accept)
        btn_row.addStretch()
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

        self._load_rows()

    def _make_kpi(self, title: str, val: str, tone: str):
        card = QtWidgets.QFrame()
        card.setObjectName("statCard")
        lay = QtWidgets.QVBoxLayout(card)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(2)
        t_lbl = QtWidgets.QLabel(title)
        t_lbl.setProperty("role", "kpiTitle")
        v_lbl = QtWidgets.QLabel(val)
        v_lbl.setProperty("role", "kpiValue")
        v_lbl.setProperty("tone", tone)
        lay.addWidget(t_lbl)
        lay.addWidget(v_lbl)
        card.value_label = v_lbl
        return card

    @staticmethod
    def _format_dt_display(raw_dt: str) -> str:
        if not raw_dt:
            return "—"
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(raw_dt[:len(fmt) + 2], fmt)
                return dt.strftime("%d.%m.%Y %H:%M") if fmt.endswith("S") else dt.strftime("%d.%m.%Y")
            except ValueError:
                continue
        return raw_dt[:16]

    def _load_rows(self):
        self.payments_table.setRowCount(0)
        self.table.setRowCount(0)
        if not self.db or self.transaction_id is None:
            return

        detail = self.db.get_policy_detail_with_collections(self.transaction_id)
        self._policy_detail = detail
        mono = get_mono_font(9, bold=True)
        mono_reg = get_mono_font(8, bold=False)

        if detail:
            plate = f"[{detail['plate_no']}] " if detail.get("plate_no") else ""
            comp = f" • {detail['insurance_company']}" if detail.get("insurance_company") else ""
            pno = f" • No: {detail['policy_no']}" if detail.get("policy_no") else ""
            self.sub_lbl.setText(f"{detail['customer_name']} — {plate}{detail['policy_type']}{comp}{pno}")

            total_amt = detail["amount"]
            paid_amt = detail["paid_amount"]
            rem_amt = detail["remaining_amount"]
            self.card_policy_total.value_label.setText(format_currency(total_amt))
            self.card_policy_paid.value_label.setText(format_currency(paid_amt))
            self.card_policy_remaining.value_label.setText(format_currency(rem_amt))

            rem_tone = "danger" if rem_amt > 0.005 else "success"
            self.card_policy_remaining.value_label.setProperty("tone", rem_tone)
            self.card_policy_remaining.value_label.style().unpolish(self.card_policy_remaining.value_label)
            self.card_policy_remaining.value_label.style().polish(self.card_policy_remaining.value_label)

            pct = min(100, int(round((paid_amt / total_amt) * 100))) if total_amt > 0 else 0
            animate_progress_bar(self.progress_bar, pct)

            collections = detail["collections"]
            for col in collections:
                r = self.payments_table.rowCount()
                self.payments_table.insertRow(r)

                d_item = QtWidgets.QTableWidgetItem(self._format_dt_display(col["date"]))
                d_item.setFont(mono_reg)
                d_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                self.payments_table.setItem(r, 0, d_item)

                p_lbl = PAYMENT_TYPE_LABELS.get(col["payment_type"], col["payment_type"])
                p_item = QtWidgets.QTableWidgetItem(p_lbl)
                p_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                self.payments_table.setItem(r, 1, p_item)

                desc = col["description"] or "Poliçe Tahsilatı"
                self.payments_table.setItem(r, 2, QtWidgets.QTableWidgetItem(desc))

                amt_item = QtWidgets.QTableWidgetItem(f"+ {format_currency(col['amount'])}")
                amt_item.setFont(mono)
                amt_item.setForeground(QtGui.QColor(self.tokens["success"]))
                amt_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
                if col["currency"] and col["currency"] != "TRY":
                    amt_item.setToolTip(
                        f"Orijinal: {format_currency(col['original_amount'], col['currency'])} @ {col['exchange_rate']:.4f}"
                    )
                self.payments_table.setItem(r, 3, amt_item)

                del_cell = QtWidgets.QWidget()
                del_cell.setObjectName("actionCell")
                d_lay = QtWidgets.QHBoxLayout(del_cell)
                d_lay.setContentsMargins(6, 2, 6, 2)
                d_lay.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                del_btn = QtWidgets.QPushButton(" Sil")
                del_btn.setIcon(get_icon("trash", color=self.tokens["danger"], size=12))
                del_btn.setObjectName("tableDelBtn")
                del_btn.setAutoDefault(False)
                del_btn.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
                del_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
                del_btn.clicked.connect(lambda _, pid=col["id"]: self._delete_collection_tx(pid))
                d_lay.addWidget(del_btn)
                self.payments_table.setCellWidget(r, 4, del_cell)

            self.payments_stack.setCurrentIndex(0 if collections else 1)
            self.add_payment_btn.setEnabled(True)
        else:
            self.add_payment_btn.setEnabled(False)
            self.payments_stack.setCurrentIndex(1)

        # Taksit Planı Tablosu
        inst_rows = self.db.get_installments(transaction_id=self.transaction_id)
        self.installments_card.setVisible(bool(inst_rows))
        if not inst_rows:
            if detail:
                self.summary_lbl.setText(
                    f"Toplam Tahsilat Adedi: {len(detail['collections'])}   |   "
                    f"Tahsil Edilen: {format_currency(detail['paid_amount'])}   |   "
                    f"Kalan Borç: {format_currency(detail['remaining_amount'])}"
                )
            else:
                self.summary_lbl.setText("Poliçe detayı bulunamadı.")
            return

        inst_paid = 0.0
        inst_pending = 0.0
        for r in inst_rows:
            inst_id, _, inst_no, due_date, amount, is_paid, paid_date = r
            row = self.table.rowCount()
            self.table.insertRow(row)

            no_item = QtWidgets.QTableWidgetItem(f"{inst_no}. Taksit")
            no_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 0, no_item)

            d_item = QtWidgets.QTableWidgetItem(due_date)
            d_item.setFont(get_mono_font(9, bold=False))
            d_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 1, d_item)

            amt_item = QtWidgets.QTableWidgetItem(format_currency(amount))
            amt_item.setFont(mono)
            amt_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 2, amt_item)

            if is_paid:
                inst_paid += float(amount)
                status_text = f"Ödendi ({(paid_date or '')[:10]})"
                status_item = QtWidgets.QTableWidgetItem(status_text)
                status_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, 3, status_item)
                self.table.setItem(row, 4, QtWidgets.QTableWidgetItem("Tamamlandı"))
            else:
                inst_pending += float(amount)
                status_item = QtWidgets.QTableWidgetItem("Bekliyor")
                status_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, 3, status_item)

                cell = QtWidgets.QWidget()
                cell.setObjectName("actionCell")
                c_lay = QtWidgets.QHBoxLayout(cell)
                c_lay.setContentsMargins(6, 2, 6, 2)
                c_lay.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                pay_btn = QtWidgets.QPushButton(" Tahsil Et")
                pay_btn.setIcon(get_icon("check", color="#ffffff", size=12))
                pay_btn.setObjectName("tableSuccessBtn")
                pay_btn.setAutoDefault(False)
                pay_btn.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
                pay_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
                pay_btn.clicked.connect(lambda _, iid=inst_id, no=inst_no, amt=amount: self._collect_installment(iid, no, amt))
                c_lay.addWidget(pay_btn)
                self.table.setCellWidget(row, 4, cell)

        self.summary_lbl.setText(
            f"Tahsil Edilen Taksitler: {format_currency(inst_paid)}   |   "
            f"Kalan Taksit Toplamı: {format_currency(inst_pending)}"
        )

    def _open_add_collection_dialog(self):
        if not self._policy_detail:
            return
        from ui.dialogs.transaction_dialog import TransactionDialog
        cust_id = self._policy_detail["customer_id"]
        dlg = TransactionDialog(
            self,
            customer_id=cust_id,
            initial_mode="income",
            preselected_policy_id=self.transaction_id,
        )
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            self.db.add_transaction(cust_id, **data)
            self.changed = True
            self._load_rows()

    def _delete_collection_tx(self, pay_tx_id: int):
        reply = QMessageBox.question(
            self,
            "Tahsilat Kaydını Sil",
            "Bu tahsilat kaydını silmek istiyor musunuz?\n\n"
            "Eğer bu ödeme bir taksite bağlıysa ilgili taksit tekrar 'Bekliyor' durumuna döner ve müşteri bakiyesi güncellenir.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            if self.db.delete_transaction(pay_tx_id):
                self.changed = True
                self._load_rows()

    def _collect_installment(self, inst_id: int, inst_no: int, amount: float):
        pay_code = self.inst_payment_combo.currentData() or "cash"
        pay_label = self.inst_payment_combo.currentText() or "Nakit"
        reply = QMessageBox.question(
            self,
            "Taksit Tahsilatı",
            f"{inst_no}. taksit olan {format_currency(amount)} tutarını '{pay_label}' ile tahsil edildi olarak işaretleyip "
            "bu poliçeye bağlı tahsilat kaydı oluşturmak istiyor musunuz?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            if self.db.mark_installment_paid(inst_id, create_income_tx=True, payment_type=pay_code):
                self.changed = True
                self._load_rows()
