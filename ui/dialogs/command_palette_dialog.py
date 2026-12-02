from PyQt6 import QtWidgets, QtCore, QtGui
from ui.icons import get_icon, get_pixmap
from ui.theme import get_tokens
from utils.formatting import tr_lower


class CommandPaletteDialog(QtWidgets.QDialog):
    """
    Ctrl + K ile açılan Evrensel Hızlı Arama ve Komut Başlatıcısı.
    Hem hızlı uygulama komutlarını (Yeni Müşteri, Yeni Poliçe, Sekme Geçişi, Tema, Yedek)
    hem de müşteri, plaka, poliçe ve dış poliçe kayıtlarını anında arar.
    """

    QUICK_COMMANDS = [
        ("action", "new_customer", "plus", "Komut: Yeni Müşteri Ekle (Ctrl+M)"),
        ("action", "new_transaction", "file_text", "Komut: Yeni Poliçe / Tahsilat Ekle (Ctrl+N)"),
        ("action", "fetch_tcmb", "globe", "Komut: TCMB Döviz Kurlarını Şimdi Güncelle"),
        ("action", "toggle_theme", "sun", "Komut: Karanlık / Aydınlık Tema Değiştir (Ctrl+T)"),
        ("action", "backup_db", "database", "Komut: Veritabanı Yedeği Al (Ctrl+B)"),
        ("tab", 0, "home", "Sekmeye Git: Genel Bakış (Dashboard)"),
        ("tab", 1, "users", "Sekmeye Git: Müşteriler"),
        ("tab", 2, "file_text", "Sekmeye Git: Poliçeler & İşlemler"),
        ("tab", 3, "clock", "Sekmeye Git: Vadesi Yaklaşanlar"),
        ("tab", 4, "folder", "Sekmeye Git: Dış Poliçeler"),
        ("tab", 5, "chart", "Sekmeye Git: Şirket & Üretim Raporu"),
        ("tab", 6, "settings", "Sekmeye Git: Ayarlar & TCMB Kurları"),
    ]

    def __init__(self, parent=None, db=None):
        super().__init__(parent)
        self.db = db
        self.selected_target = None
        self.is_dark = getattr(parent, 'is_dark_mode', False) if parent else False
        self.tokens = get_tokens(self.is_dark)

        self.setWindowFlags(QtCore.Qt.WindowType.FramelessWindowHint | QtCore.Qt.WindowType.Dialog)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(650, 450)

        t = self.tokens
        container = QtWidgets.QFrame(self)
        container.setObjectName("commandPaletteContainer")
        container.setStyleSheet(f"""
            QFrame#commandPaletteContainer {{
                background-color: {t['bg_surface']};
                border: 2px solid {t['accent']};
                border-radius: 12px;
            }}
        """)
        container.setGeometry(10, 10, 630, 430)

        shadow = QtWidgets.QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(24)
        shadow.setColor(QtGui.QColor(0, 0, 0, 130 if self.is_dark else 55))
        shadow.setOffset(0, 8)
        container.setGraphicsEffect(shadow)

        layout = QtWidgets.QVBoxLayout(container)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        # Üst Arama Kutusu
        top_layout = QtWidgets.QHBoxLayout()
        search_icon = QtWidgets.QLabel()
        search_icon.setPixmap(get_pixmap("search", color=t["accent"], size=18))
        top_layout.addWidget(search_icon)

        self.search_input = QtWidgets.QLineEdit()
        self.search_input.setPlaceholderText("İsim, Plaka, TC, Poliçe No veya '> komut' yazın...")
        self.search_input.setStyleSheet(f"""
            QLineEdit {{
                border: none;
                background: transparent;
                font-size: 11pt;
                font-weight: 600;
                color: {t['text_primary']};
                padding: 6px;
            }}
        """)
        self.search_input.textChanged.connect(self._perform_search)
        top_layout.addWidget(self.search_input, 1)

        esc_hint = QtWidgets.QLabel("ESC")
        esc_hint.setStyleSheet(
            f"font-size: 8pt; color: {t['text_secondary']}; font-weight: 700; "
            f"background: {t['bg_elevated']}; border: 1px solid {t['border']}; border-radius: 4px; padding: 3px 6px;"
        )
        top_layout.addWidget(esc_hint)

        self.close_btn = QtWidgets.QPushButton()
        self.close_btn.setIcon(get_icon("x", color=t["text_secondary"], size=14))
        self.close_btn.setToolTip("Kapat (Esc)")
        self.close_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.close_btn.setFixedSize(28, 28)
        self.close_btn.clicked.connect(self.reject)
        top_layout.addWidget(self.close_btn)
        layout.addLayout(top_layout)

        sep = QtWidgets.QFrame()
        sep.setFrameShape(QtWidgets.QFrame.Shape.HLine)
        sep.setStyleSheet(f"background-color: {t['border']}; border: none;")
        sep.setFixedHeight(1)
        layout.addWidget(sep)

        self.result_list = QtWidgets.QListWidget()
        self.result_list.setIconSize(QtCore.QSize(16, 16))
        self.result_list.setStyleSheet(f"""
            QListWidget {{
                border: none;
                background: transparent;
                color: {t['text_primary']};
                font-size: 9.5pt;
            }}
            QListWidget::item {{
                padding: 9px 10px;
                border-radius: 7px;
                margin-bottom: 2px;
                border: none;
            }}
            QListWidget::item:hover {{
                background-color: {t['bg_hover']};
            }}
            QListWidget::item:selected {{
                background-color: {t['accent']};
                color: #ffffff;
            }}
        """)
        self.result_list.itemActivated.connect(self._select_item)
        self.result_list.itemClicked.connect(self._select_item)
        layout.addWidget(self.result_list, 1)

        bottom_bar = QtWidgets.QHBoxLayout()
        tip_lbl = QtWidgets.QLabel("↑ / ↓ Gezin   •   ENTER Seç   •   '>' Hızlı Komutlar   •   ESC Kapat")
        tip_lbl.setProperty("role", "kpiSub")
        bottom_bar.addWidget(tip_lbl)
        bottom_bar.addStretch()
        self.count_lbl = QtWidgets.QLabel("")
        self.count_lbl.setProperty("role", "infoBannerText")
        bottom_bar.addWidget(self.count_lbl)
        layout.addLayout(bottom_bar)

        self._show_initial_items()
        QtCore.QTimer.singleShot(0, self.search_input.setFocus)

    def _add_list_entry(self, icon_name: str, label: str, target: dict):
        item = QtWidgets.QListWidgetItem(get_icon(icon_name, color=self.tokens["accent"], size=16), f"  {label}")
        item.setData(QtCore.Qt.ItemDataRole.UserRole, target)
        self.result_list.addItem(item)

    def _show_initial_items(self):
        self.result_list.clear()
        for t_kind, val, icon_name, label in self.QUICK_COMMANDS[:4]:
            self._add_list_entry(icon_name, label, {'type': t_kind, 'id': val})

        if self.db:
            customers = self.db.list_customers()[:6]
            for c in customers:
                name = f"{c[1]} {c[2]}"
                sub_info = [x for x in (c[8], c[4]) if x]
                sub_text = " | ".join(sub_info) if sub_info else "Müşteri Kaydı"
                self._add_list_entry("user", f"{name}   —   {sub_text}", {'type': 'customer', 'id': c[0], 'name': name})

        self.count_lbl.setText(f"{self.result_list.count()} Öğe")
        if self.result_list.count() > 0:
            self.result_list.setCurrentRow(0)

    def _perform_search(self, text):
        raw_query = text.strip()
        self.result_list.clear()

        if not raw_query:
            self._show_initial_items()
            return

        is_cmd_only = raw_query.startswith(">")
        q_norm = tr_lower(raw_query.lstrip(">").strip())

        # 1. Hızlı Komutlar & Sekmeler
        for t_kind, val, icon_name, label in self.QUICK_COMMANDS:
            if not q_norm or q_norm in tr_lower(label):
                self._add_list_entry(icon_name, label, {'type': t_kind, 'id': val})

        if not is_cmd_only and self.db and q_norm:
            query_clean = raw_query.strip()
            # 2. Müşterilerde Ara
            for c in self.db.list_customers(query_clean)[:10]:
                name = f"{c[1]} {c[2]}"
                extra = [x for x in (c[8], c[4], f"TC: {c[3]}" if c[3] else "") if x]
                extra_str = " | ".join(extra) if extra else "Müşteri"
                self._add_list_entry("user", f"{name}   —   {extra_str}", {'type': 'customer', 'id': c[0], 'name': name})

            # 3. Poliçelerde Ara
            for t in self.db.get_all_transactions({'search_text': query_clean})[:10]:
                pol_no = t[9] or "No Yok"
                comp = t[8] or "Şirket"
                p_type = t[7] or "Poliçe"
                c_name = t[6] or "Müşteri"
                plate = f" | {t[10]}" if t[10] else ""
                vade = f" | Vade: {t[11][:10]}" if t[11] else ""
                desc = f"[{p_type}] {comp} - No: {pol_no}   —   {c_name}{plate}{vade}"
                self._add_list_entry("file_text", desc, {'type': 'transaction', 'id': t[0], 'customer_name': c_name})

            # 4. Dış Poliçelerde Ara
            for ep in self.db.list_external_policies(search=query_clean)[:8]:
                c_name = ep[1]
                p_type = ep[8] or "Dış Poliçe"
                comp = ep[7] or "—"
                pol_no = ep[9] or "No Yok"
                plate = f" | {ep[4]}" if ep[4] else ""
                desc = f"[Dış Poliçe] {comp} {p_type} - No: {pol_no}   —   {c_name}{plate}"
                self._add_list_entry("folder", desc, {'type': 'external', 'id': ep[0], 'customer_name': c_name})

        self.count_lbl.setText(f"{self.result_list.count()} Sonuç")
        if self.result_list.count() > 0:
            self.result_list.setCurrentRow(0)

    def _select_item(self, item=None):
        if not item:
            item = self.result_list.currentItem()
        if item:
            self.selected_target = item.data(QtCore.Qt.ItemDataRole.UserRole)
            self.accept()

    def keyPressEvent(self, event: QtGui.QKeyEvent):
        key = event.key()
        if key == QtCore.Qt.Key.Key_Escape:
            self.reject()
        elif key == QtCore.Qt.Key.Key_Down:
            curr = self.result_list.currentRow()
            if curr < self.result_list.count() - 1:
                self.result_list.setCurrentRow(curr + 1)
        elif key == QtCore.Qt.Key.Key_Up:
            curr = self.result_list.currentRow()
            if curr > 0:
                self.result_list.setCurrentRow(curr - 1)
        elif key in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
            self._select_item()
        else:
            super().keyPressEvent(event)
