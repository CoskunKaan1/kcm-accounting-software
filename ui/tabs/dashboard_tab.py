from datetime import datetime
from PyQt6 import QtWidgets, QtGui, QtCore
from PyQt6.QtWidgets import QHeaderView

from utils.formatting import format_currency, last_n_calendar_months
from ui.icons import get_icon, get_pixmap
from ui.theme import get_tokens, get_mono_font
from ui.widgets import (
    SectionCard,
    EmptyStateWidget,
    ResponsiveToolbar,
    InteractiveDonutChart,
    InteractiveBarChart,
    animate_progress_bar,
    create_due_badge,
)


class DashboardTabMixin:
    """Sekme 0: Genel Bakış (Asimetrik Hero Kartı, Etkileşimli QPainter Grafikler ve Acil Aksiyonlar)."""

    def setup_dashboard_tab(self):
        tab = QtWidgets.QWidget()
        self.tabs.addTab(tab, get_icon("home", color=self.tokens["accent"], size=16), "Genel Bakış")
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)

        content = QtWidgets.QWidget()
        content.setObjectName("scrollContent")
        layout = QtWidgets.QVBoxLayout(content)
        layout.setContentsMargins(2, 4, 6, 8)
        layout.setSpacing(12)

        # 1. Asimetrik Editoryal Üst Satır: Sol Hero Üretim & Hedef Kartı + Sağ 3 Metrik Grid
        top_grid = QtWidgets.QHBoxLayout()
        top_grid.setSpacing(12)

        # Sol Hero Kartı (Bu Ayki Prim Üretimi + Hedef + Hızlı Aksiyonlar)
        hero_card = QtWidgets.QFrame()
        hero_card.setObjectName("heroCard")
        h_lay = QtWidgets.QVBoxLayout(hero_card)
        h_lay.setContentsMargins(18, 16, 18, 14)
        h_lay.setSpacing(8)

        h_head = QtWidgets.QHBoxLayout()
        h_lbl = QtWidgets.QLabel("BU AYKİ PRİM ÜRETİMİ")
        h_lbl.setProperty("role", "kpiTitle")
        self.dash_hero_icon = QtWidgets.QLabel()
        self.dash_hero_icon.setPixmap(get_pixmap("trending_up", color=self.tokens["accent"], size=18))
        h_head.addWidget(h_lbl)
        h_head.addStretch()
        h_head.addWidget(self.dash_hero_icon)
        h_lay.addLayout(h_head)

        self.hero_premium_lbl = QtWidgets.QLabel("₺ 0,00")
        self.hero_premium_lbl.setProperty("role", "heroValue")
        h_lay.addWidget(self.hero_premium_lbl)

        # Geriye dönük öznitelik uyumluluğu
        self.kpi_monthly_premium = hero_card
        self.kpi_monthly_premium.value_label = self.hero_premium_lbl

        self.target_progress = QtWidgets.QProgressBar()
        self.target_progress.setObjectName("targetProgressBar")
        self.target_progress.setRange(0, 100)
        self.target_progress.setValue(0)
        h_lay.addWidget(self.target_progress)

        self.target_status_lbl = QtWidgets.QLabel("Hedef tanımlanmadı (Ayarlar → Acente & Hedefler)")
        self.target_status_lbl.setProperty("role", "kpiSub")
        h_lay.addWidget(self.target_status_lbl)

        h_lay.addStretch()

        hero_btns = ResponsiveToolbar(h_spacing=8, v_spacing=6)

        btn_new_pol = QtWidgets.QPushButton(" Yeni Poliçe")
        btn_new_pol.setIcon(get_icon("plus", color="#ffffff", size=14))
        btn_new_pol.setObjectName("successBtn")
        btn_new_pol.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        btn_new_pol.clicked.connect(self.add_transaction)
        hero_btns.add_left(btn_new_pol)

        btn_new_cust = QtWidgets.QPushButton(" Yeni Müşteri")
        btn_new_cust.setIcon(get_icon("user", color="#ffffff", size=14))
        btn_new_cust.setObjectName("primaryBtn")
        btn_new_cust.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        btn_new_cust.clicked.connect(self.add_customer)
        hero_btns.add_left(btn_new_cust)

        self.dash_scan_pdf_btn = QtWidgets.QPushButton(" PDF Yükle")
        self.dash_scan_pdf_btn.setIcon(get_icon("upload", color=self.tokens["accent"], size=14))
        self.dash_scan_pdf_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.dash_scan_pdf_btn.clicked.connect(self.upload_external_policy_pdf)
        hero_btns.add_left(self.dash_scan_pdf_btn)
        h_lay.addWidget(hero_btns)

        top_grid.addWidget(hero_card, 5)

        # Sağ Asimetrik KPI Grubu (Üstte Geniş Alacak + Altta 2 Kompakt Vade Kartı)
        kpi_right_grid = QtWidgets.QGridLayout()
        kpi_right_grid.setSpacing(10)

        self.kpi_debt = self._create_kpi_card(
            "BEKLEYEN TOPLAM ALACAK", "₺ 0,00", "danger", "Müşterilerden tahsil edilecek net borç toplamı", "wallet",
            on_click=lambda: self.tabs.setCurrentIndex(1),
        )
        self.kpi_upcoming = self._create_kpi_card(
            "YAKLAŞAN VADELER", "0 Adet", "accent", "Yenileme & taksit hatırlatması", "calendar",
            on_click=lambda: self.tabs.setCurrentIndex(3),
        )
        self.kpi_overdue = self._create_kpi_card(
            "GÜNÜ GEÇMİŞ POLİÇELER", "0 Adet", "warning", "Acil takip & tahsilat bekleyenler", "alert_triangle",
            on_click=lambda: self.tabs.setCurrentIndex(3),
        )

        kpi_right_grid.addWidget(self.kpi_debt, 0, 0, 1, 2)
        kpi_right_grid.addWidget(self.kpi_upcoming, 1, 0)
        kpi_right_grid.addWidget(self.kpi_overdue, 1, 1)
        top_grid.addLayout(kpi_right_grid, 7)

        layout.addLayout(top_grid)

        # 2. Yerel QPainter Etkileşimli Grafikler
        charts_box = QtWidgets.QHBoxLayout()
        charts_box.setSpacing(12)

        c1_card = SectionCard("Şirket Üretim Dağılımı", "Bu ay kesilen gerçek poliçelerin şirket payı (üzerine gelin)")
        self.chart_company = InteractiveDonutChart()
        c1_card.addWidget(self.chart_company, 1)
        charts_box.addWidget(c1_card, 1)

        c2_card = SectionCard("Son 6 Ay Prim Üretim Trendi", "Takvim ayı bazında acente üretim performansı")
        self.chart_monthly = InteractiveBarChart()
        c2_card.addWidget(self.chart_monthly, 1)
        charts_box.addWidget(c2_card, 1)

        layout.addLayout(charts_box)

        # 3. Hızlı Mini Tablolar (Acil Vadeler & Son Hareketler + Boş Durum Kartları)
        mini_tables_box = QtWidgets.QHBoxLayout()
        mini_tables_box.setSpacing(12)

        t1_card = SectionCard("En Acil 5 Vade Bildirimi")
        t1_btn = QtWidgets.QPushButton("Tümünü Gör →")
        t1_btn.setObjectName("ghostLinkBtn")
        t1_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        t1_btn.clicked.connect(lambda: self.tabs.setCurrentIndex(3))
        t1_card.header_right_layout.addWidget(t1_btn)

        self.dash_renewals_stack = QtWidgets.QStackedWidget()
        self.dash_renewals_table = QtWidgets.QTableWidget(0, 5)
        self.dash_renewals_table.setHorizontalHeaderLabels(["Müşteri", "Poliçe / Şirket", "Plaka", "Kalan Süre", "İletişim"])
        self.dash_renewals_table.verticalHeader().setVisible(False)
        self.dash_renewals_table.verticalHeader().setDefaultSectionSize(38)
        self.dash_renewals_table.setAlternatingRowColors(True)
        self.dash_renewals_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.dash_renewals_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.dash_renewals_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.dash_renewals_table.setColumnWidth(1, 130)
        self.dash_renewals_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.dash_renewals_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.dash_renewals_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.dash_renewals_table.setMinimumHeight(185)
        self.dash_renewals_table.setMaximumHeight(230)

        self.dash_renewals_empty = EmptyStateWidget(
            "clock", "Acil Vade Bildirimi Yok",
            "Bildirim pencereniz dahilinde gecikmiş veya yaklaşan poliçe/taksit vadesi bulunmuyor.",
            tokens=self.tokens,
        )
        self.dash_renewals_stack.addWidget(self.dash_renewals_table)
        self.dash_renewals_stack.addWidget(self.dash_renewals_empty)
        t1_card.addWidget(self.dash_renewals_stack, 1)
        mini_tables_box.addWidget(t1_card, 1)

        t2_card = SectionCard("Son Eklenen 5 İşlem / Poliçe")
        t2_btn = QtWidgets.QPushButton("Tümünü Gör →")
        t2_btn.setObjectName("ghostLinkBtn")
        t2_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        t2_btn.clicked.connect(lambda: self.tabs.setCurrentIndex(2))
        t2_card.header_right_layout.addWidget(t2_btn)

        self.dash_recent_stack = QtWidgets.QStackedWidget()
        self.dash_recent_table = QtWidgets.QTableWidget(0, 4)
        self.dash_recent_table.setHorizontalHeaderLabels(["Tarih", "Müşteri", "Açıklama / Şirket", "Tutar"])
        self.dash_recent_table.verticalHeader().setVisible(False)
        self.dash_recent_table.verticalHeader().setDefaultSectionSize(36)
        self.dash_recent_table.setAlternatingRowColors(True)
        self.dash_recent_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.dash_recent_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.dash_recent_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.dash_recent_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.dash_recent_table.setColumnWidth(2, 130)
        self.dash_recent_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.dash_recent_table.setMinimumHeight(185)
        self.dash_recent_table.setMaximumHeight(230)

        self.dash_recent_empty = EmptyStateWidget(
            "inbox", "Henüz İşlem Kaydı Yok",
            "İlk poliçenizi veya tahsilatınızı ekleyerek kasa hareketlerini burada takip edebilirsiniz.",
            "Yeni Poliçe Ekle", self.add_transaction, tokens=self.tokens,
        )
        self.dash_recent_stack.addWidget(self.dash_recent_table)
        self.dash_recent_stack.addWidget(self.dash_recent_empty)
        t2_card.addWidget(self.dash_recent_stack, 1)
        mini_tables_box.addWidget(t2_card, 1)

        layout.addLayout(mini_tables_box)

        # 4. İnce PDF Sürükle-Bırak Bilgi Şeridi
        action_bar = QtWidgets.QFrame()
        action_bar.setObjectName("dropZoneCard")
        a_bar_lay = QtWidgets.QHBoxLayout(action_bar)
        a_bar_lay.setContentsMargins(12, 8, 12, 8)
        a_bar_lay.setSpacing(8)
        self.dash_drop_icon = QtWidgets.QLabel()
        self.dash_drop_icon.setPixmap(get_pixmap("upload", color=self.tokens["accent"], size=16))
        a_bar_lay.addWidget(self.dash_drop_icon)
        drop_hint = QtWidgets.QLabel(
            "<b>Hızlı İpucu:</b> Kesilmiş herhangi bir poliçe PDF dosyasını doğrudan uygulama penceresinin üzerine sürükleyip bırakabilirsiniz."
        )
        drop_hint.setProperty("role", "infoBannerText")
        a_bar_lay.addWidget(drop_hint, 1)
        layout.addWidget(action_bar)

        scroll.setWidget(content)
        tab_lay = QtWidgets.QVBoxLayout(tab)
        tab_lay.setContentsMargins(0, 0, 0, 0)
        tab_lay.addWidget(scroll)

    def _create_kpi_card(self, title: str, val: str, tone: str, subtitle: str = "", icon_name: str = "chart", on_click=None):
        card = QtWidgets.QFrame()
        card.setObjectName("kpiCard")
        card.setProperty("tone", tone)
        if on_click:
            card.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            card.mousePressEvent = lambda ev: on_click()
        lay = QtWidgets.QVBoxLayout(card)
        lay.setContentsMargins(14, 11, 14, 11)
        lay.setSpacing(4)

        top_row = QtWidgets.QHBoxLayout()
        t_lbl = QtWidgets.QLabel(title)
        t_lbl.setProperty("role", "kpiTitle")
        top_row.addWidget(t_lbl)
        top_row.addStretch()

        ic_lbl = QtWidgets.QLabel()
        ic_lbl._icon_name = icon_name
        ic_lbl._tone = tone
        top_row.addWidget(ic_lbl)
        lay.addLayout(top_row)

        v_lbl = QtWidgets.QLabel(val)
        v_lbl.setProperty("role", "kpiValue")
        v_lbl.setProperty("tone", tone)
        lay.addWidget(v_lbl)

        if subtitle:
            s_lbl = QtWidgets.QLabel(subtitle)
            s_lbl.setProperty("role", "kpiSub")
            lay.addWidget(s_lbl)

        card.value_label = v_lbl
        card.title_label = t_lbl
        card.icon_label = ic_lbl
        self._refresh_kpi_card_icon(card)
        return card

    def _refresh_kpi_card_icon(self, card):
        if not hasattr(card, "icon_label"):
            return
        t = self.tokens
        tone_map = {
            "danger": t["danger"],
            "success": t["success"],
            "warning": t["accent_amber"],
            "accent": t["accent"],
        }
        col = tone_map.get(card.icon_label._tone, t["accent"])
        card.icon_label.setPixmap(get_pixmap(card.icon_label._icon_name, color=col, size=16))

    def refresh_dashboard_theme(self):
        t = self.tokens
        for card_attr in ("kpi_debt", "kpi_upcoming", "kpi_overdue"):
            card = getattr(self, card_attr, None)
            if card:
                self._refresh_kpi_card_icon(card)
        if hasattr(self, "dash_hero_icon"):
            self.dash_hero_icon.setPixmap(get_pixmap("trending_up", color=t["accent"], size=18))
        if hasattr(self, "dash_drop_icon"):
            self.dash_drop_icon.setPixmap(get_pixmap("upload", color=t["accent"], size=16))
        if hasattr(self, "dash_scan_pdf_btn"):
            self.dash_scan_pdf_btn.setIcon(get_icon("upload", color=t["accent"], size=14))
        if hasattr(self, "dash_renewals_empty"):
            self.dash_renewals_empty.refresh_theme(t)
        if hasattr(self, "dash_recent_empty"):
            self.dash_recent_empty.refresh_theme(t)

    @staticmethod
    def _last_six_calendar_months(ref_date: datetime = None) -> list[tuple[int, int]]:
        return last_n_calendar_months(6, ref_date)

    def load_dashboard_data(self):
        if not hasattr(self, 'kpi_debt'):
            return

        debt_summary = self.db.get_debt_summary()
        total_rec = debt_summary.get('receivable', 0)
        self.kpi_debt.value_label.setText(format_currency(total_rec))

        now = datetime.now()
        report = self.db.get_company_production_report(now.year, now.month)
        total_prem = sum(r[2] for r in report['companies'])
        self.hero_premium_lbl.setText(format_currency(total_prem))

        notifs = self.db.get_all_notifications()
        overdue_cnt = sum(1 for n in notifs if n['is_overdue'])
        upcoming_cnt = len(notifs) - overdue_cnt
        self.kpi_upcoming.value_label.setText(f"{upcoming_cnt} Adet")
        self.kpi_overdue.value_label.setText(f"{overdue_cnt} Adet")

        if hasattr(self, "target_progress"):
            try:
                monthly_target = float(self.db.get_setting("monthly_target", "0") or 0)
            except ValueError:
                monthly_target = 0.0
            if monthly_target > 0:
                pct = min(100, int(round((total_prem / monthly_target) * 100)))
                rem = max(0.0, monthly_target - total_prem)
                animate_progress_bar(self.target_progress, pct)
                rem_txt = "Hedefe ulaşıldı!" if rem <= 0 else f"Kalan: {format_currency(rem)}"
                self.target_status_lbl.setText(
                    f"Hedef: {format_currency(monthly_target)}  •  %{pct} tamamlandı  ({rem_txt})"
                )
            else:
                animate_progress_bar(self.target_progress, 0)
                self.target_status_lbl.setText("Hedef tanımlanmadı — Ayarlar → Acente & Hedefler bölümünden belirleyin")

        self._draw_dashboard_charts(report)
        self._load_dashboard_mini_tables(notifs)

    def _draw_dashboard_charts(self, report=None):
        if not hasattr(self, 'chart_company') or not hasattr(self, 'chart_monthly'):
            return

        t = get_tokens(self.is_dark_mode)
        companies = [c for c in (report['companies'] if report else []) if c[2] > 0][:5]
        donut_segments = [{"label": str(c[0]), "value": float(c[2]), "count": int(c[1])} for c in companies]
        self.chart_company.set_data(donut_segments, t)

        month_names = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]
        month_labels = []
        month_values = []

        for y, m in self._last_six_calendar_months():
            rep_m = self.db.get_company_production_report(y, m)
            m_val = sum(c[2] for c in rep_m['companies'])
            month_labels.append(f"{month_names[m - 1]} '{str(y)[2:]}")
            month_values.append(m_val)

        self.chart_monthly.set_data(month_labels, month_values, t)

    def _load_dashboard_mini_tables(self, notifs=None):
        mono_font = get_mono_font(8, bold=True)
        t_tok = self.tokens

        # 1. Acil Vadeler
        self.dash_renewals_table.setRowCount(0)
        items = notifs[:5] if notifs else []
        for n in items:
            r = self.dash_renewals_table.rowCount()
            self.dash_renewals_table.insertRow(r)
            self.dash_renewals_table.setItem(r, 0, QtWidgets.QTableWidgetItem(n['customer_name']))
            self.dash_renewals_table.setItem(r, 1, QtWidgets.QTableWidgetItem(f"{n['policy_type']} • {n['insurance_company']}"))

            pl_item = QtWidgets.QTableWidgetItem(n['plate_no'] or "—")
            pl_item.setFont(mono_font)
            pl_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            self.dash_renewals_table.setItem(r, 2, pl_item)

            badge, _ = create_due_badge(n['end_date'], self.is_dark_mode)
            if badge:
                self.dash_renewals_table.setCellWidget(r, 3, badge)
            else:
                self.dash_renewals_table.setItem(r, 3, QtWidgets.QTableWidgetItem(n['end_date']))

            wa_cell = QtWidgets.QWidget()
            wa_cell.setObjectName("actionCell")
            w_lay = QtWidgets.QHBoxLayout(wa_cell)
            w_lay.setContentsMargins(4, 2, 4, 2)
            w_lay.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            w_btn = QtWidgets.QPushButton(" WhatsApp")
            w_btn.setIcon(get_icon("whatsapp", color=t_tok["whatsapp"], size=13))
            w_btn.setObjectName("tableWaBtn")
            w_btn.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
            w_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            w_btn.clicked.connect(
                lambda _, cn=n['customer_name'], ph=n['phone'], pl=n['plate_no'], pt=n['policy_type'], ed=n['end_date']:
                self._open_renewal_whatsapp(cn, ph, pl, pt, ed)
            )
            w_lay.addWidget(w_btn)
            self.dash_renewals_table.setCellWidget(r, 4, wa_cell)

        self.dash_renewals_stack.setCurrentIndex(0 if items else 1)

        # 2. Son Hareketler
        self.dash_recent_table.setRowCount(0)
        recent_txs = self.db.get_all_transactions()[:5]
        for tx in recent_txs:
            r = self.dash_recent_table.rowCount()
            self.dash_recent_table.insertRow(r)
            d_str = tx[5][:10] if tx[5] else ""
            c_name = tx[6] or "Müşteri"
            desc_str = f"{tx[8] or ''} {tx[7] or tx[2]}".strip()
            amt_val = float(tx[1])
            is_inc = tx[3] == 'income'

            d_item = QtWidgets.QTableWidgetItem(d_str)
            d_item.setFont(get_mono_font(8, bold=False))
            self.dash_recent_table.setItem(r, 0, d_item)
            self.dash_recent_table.setItem(r, 1, QtWidgets.QTableWidgetItem(c_name))
            self.dash_recent_table.setItem(r, 2, QtWidgets.QTableWidgetItem(desc_str or ("Tahsilat" if is_inc else "Poliçe")))

            amt_item = QtWidgets.QTableWidgetItem(f"{'+ ' if is_inc else '- '}{format_currency(amt_val)}")
            amt_color = QtGui.QColor(t_tok["success"] if is_inc else t_tok["danger"])
            amt_item.setForeground(amt_color)
            amt_item.setFont(mono_font)
            amt_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
            self.dash_recent_table.setItem(r, 3, amt_item)

        self.dash_recent_stack.setCurrentIndex(0 if recent_txs else 1)
