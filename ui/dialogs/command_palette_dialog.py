from PyQt6 import QtWidgets, QtCore, QtGui


class CommandPaletteDialog(QtWidgets.QDialog):
    """
    Ctrl + K ile açılan Spotlight / Evrensel Hızlı Arama ve Komut Paleti.
    Müşterileri, plakaları, poliçeleri ve dış poliçeleri anında arar.
    """
    def __init__(self, parent=None, db=None):
        super().__init__(parent)
        self.db = db
        self.selected_target = None  # {'type': 'customer'|'transaction'|'external', 'id': ...}
        self.is_dark = getattr(parent, 'is_dark_mode', False) if parent else False

        self.setWindowFlags(QtCore.Qt.WindowType.FramelessWindowHint | QtCore.Qt.WindowType.Dialog)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(640)
        self.setFixedHeight(440)

        # Ana Arkaplan Kutusu
        container = QtWidgets.QFrame(self)
        container.setObjectName("commandPaletteContainer")
        bg_color = "#161b22" if self.is_dark else "#ffffff"
        border_color = "#388bfd" if self.is_dark else "#0969da"
        text_color = "#e6edf3" if self.is_dark else "#24292f"
        shadow_color = "rgba(0, 0, 0, 0.4)" if self.is_dark else "rgba(0, 0, 0, 0.15)"

        container.setStyleSheet(f"""
            QFrame#commandPaletteContainer {{
                background-color: {bg_color};
                border: 2px solid {border_color};
                border-radius: 12px;
            }}
        """)
        container.setGeometry(10, 10, 620, 420)

        # Drop Shadow Efekti
        shadow = QtWidgets.QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(24)
        shadow.setColor(QtGui.QColor(0, 0, 0, 140))
        shadow.setOffset(0, 8)
        container.setGraphicsEffect(shadow)

        layout = QtWidgets.QVBoxLayout(container)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        # Üst Arama Kutusu
        top_layout = QtWidgets.QHBoxLayout()
        search_icon = QtWidgets.QLabel("🔍")
        search_icon.setStyleSheet("font-size: 14pt; padding-left: 4px;")
        top_layout.addWidget(search_icon)

        self.search_input = QtWidgets.QLineEdit()
        self.search_input.setPlaceholderText("İsim, Plaka, Ruhsat No, Telefon, TC veya Poliçe No ara...")
        self.search_input.setStyleSheet(f"""
            QLineEdit {{
                border: none;
                background: transparent;
                font-size: 11pt;
                font-weight: 500;
                color: {text_color};
                padding: 6px;
            }}
        """)
        self.search_input.textChanged.connect(self._perform_search)
        top_layout.addWidget(self.search_input, 1)

        esc_hint = QtWidgets.QLabel("ESC")
        esc_hint.setStyleSheet(f"font-size: 8pt; color: {'#8b949e' if self.is_dark else '#57606a'}; font-weight: bold; background: {'#21262d' if self.is_dark else '#f6f8fa'}; border: 1px solid {'#30363d' if self.is_dark else '#d0d7de'}; border-radius: 4px; padding: 3px 6px;")
        top_layout.addWidget(esc_hint)

        self.close_btn = QtWidgets.QPushButton("✕")
        self.close_btn.setToolTip("Kapat (Esc)")
        self.close_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.close_btn.setFixedSize(28, 28)
        self.close_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {'#21262d' if self.is_dark else '#f6f8fa'};
                color: {'#8b949e' if self.is_dark else '#57606a'};
                border: 1px solid {'#30363d' if self.is_dark else '#d0d7de'};
                border-radius: 6px;
                font-size: 11pt;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {'#da3633' if self.is_dark else '#cf222e'};
                color: #ffffff;
                border-color: {'#f85149' if self.is_dark else '#cf222e'};
            }}
        """)
        self.close_btn.clicked.connect(self.reject)
        top_layout.addWidget(self.close_btn)
        layout.addLayout(top_layout)

        # Ayırıcı Çizgi
        sep = QtWidgets.QFrame()
        sep.setFrameShape(QtWidgets.QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {'#30363d' if self.is_dark else '#d0d7de'}; background-color: {'#30363d' if self.is_dark else '#d0d7de'};")
        sep.setFixedHeight(1)
        layout.addWidget(sep)

        # Sonuçlar Listesi
        self.result_list = QtWidgets.QListWidget()
        self.result_list.setStyleSheet(f"""
            QListWidget {{
                border: none;
                background: transparent;
                color: {text_color};
                font-size: 9.5pt;
            }}
            QListWidget::item {{
                padding: 10px 12px;
                border-radius: 8px;
                margin-bottom: 3px;
            }}
            QListWidget::item:hover {{
                background-color: {'rgba(56, 139, 253, 0.15)' if self.is_dark else 'rgba(9, 105, 218, 0.08)'};
            }}
            QListWidget::item:selected {{
                background-color: {'#1f6feb' if self.is_dark else '#0969da'};
                color: #ffffff;
            }}
        """)
        self.result_list.itemActivated.connect(self._select_item)
        self.result_list.itemClicked.connect(self._select_item)
        layout.addWidget(self.result_list, 1)

        # Alt Bilgi / İpucu Çubuğu
        bottom_bar = QtWidgets.QHBoxLayout()
        tip_lbl = QtWidgets.QLabel("💡 <b>↑ / ↓</b> Gezin | <b>ENTER</b> Seç ve Git | <b>ESC</b> Vazgeç")
        tip_lbl.setStyleSheet(f"font-size: 8pt; color: {'#8b949e' if self.is_dark else '#57606a'};")
        bottom_bar.addWidget(tip_lbl)
        bottom_bar.addStretch()
        self.count_lbl = QtWidgets.QLabel("")
        self.count_lbl.setStyleSheet(f"font-size: 8pt; font-weight: bold; color: {'#58a6ff' if self.is_dark else '#0969da'};")
        bottom_bar.addWidget(self.count_lbl)
        layout.addLayout(bottom_bar)

        self._show_initial_items()

    def _show_initial_items(self):
        """Arama kutusu boşken son müşterileri gösterir."""
        if not self.db:
            return
        self.result_list.clear()
        customers = self.db.list_customers()[:8]
        for c in customers:
            # c: id, first_name, last_name, tc_no, phone, address, notes, debt, plate_no, ruhsat_no
            name = f"{c[1]} {c[2]}"
            plate = c[8] or ""
            phone = c[4] or ""
            sub_info = []
            if plate: sub_info.append(f"🚗 {plate}")
            if phone: sub_info.append(f"📞 {phone}")
            sub_text = " | ".join(sub_info) if sub_info else "Müşteri Kaydı"

            item = QtWidgets.QListWidgetItem(f"👤  {name}   —   {sub_text}")
            item.setData(QtCore.Qt.ItemDataRole.UserRole, {
                'type': 'customer',
                'id': c[0],
                'name': name
            })
            self.result_list.addItem(item)
        
        self.count_lbl.setText(f"{len(customers)} Müşteri")
        if self.result_list.count() > 0:
            self.result_list.setCurrentRow(0)

    def _perform_search(self, text):
        query = text.strip()
        self.result_list.clear()
        if not self.db:
            return

        if not query:
            self._show_initial_items()
            return

        matches = []

        # 1. Müşterilerde Ara
        custs = self.db.list_customers(query)
        for c in custs[:10]:
            name = f"{c[1]} {c[2]}"
            plate = c[8] or ""
            phone = c[4] or ""
            extra = []
            if plate: extra.append(f"🚗 {plate}")
            if phone: extra.append(f"📞 {phone}")
            if c[3]: extra.append(f"TC: {c[3]}")
            extra_str = " | ".join(extra) if extra else "Müşteri"
            matches.append((
                f"👤  {name}   —   {extra_str}",
                {'type': 'customer', 'id': c[0], 'name': name}
            ))

        # 2. Poliçelerde Ara
        txs = self.db.get_all_transactions({'search_text': query})
        for t in txs[:10]:
            # t: id, amount, desc, tx_type, pay_type, date, customer_name, policy_type, company, pol_no, plate, end_date, phone, ruhsat
            pol_no = t[9] or "No Yok"
            comp = t[8] or "Şirket"
            p_type = t[7] or "Poliçe"
            c_name = t[6] or "Müşteri"
            plate = t[10] or ""
            vade = t[11][:10] if t[11] else ""
            desc = f"📄  [{p_type}] {comp} - No: {pol_no}   —   👤 {c_name} {(' | 🚗 ' + plate) if plate else ''} {(' | ⏰ Vade: ' + vade) if vade else ''}"
            matches.append((
                desc,
                {'type': 'transaction', 'id': t[0], 'customer_name': c_name}
            ))

        # 3. Dış Poliçelerde Ara
        try:
            ext_list = self.db.list_external_policies(search=query)
            for ep in ext_list[:8]:
                # ep: id, customer_name, tc, phone, plate, ruhsat, chassis, company, policy_type, pol_no, issue, end_date, premium, notes, created_at
                c_name = ep[1]
                p_type = ep[8] or "Dış Poliçe"
                comp = ep[7] or "—"
                pol_no = ep[9] or "No Yok"
                plate = ep[4] or ""
                desc = f"📁  [Dış Poliçe] {comp} {p_type} - No: {pol_no}   —   👤 {c_name} {(' | 🚗 ' + plate) if plate else ''}"
                matches.append((
                    desc,
                    {'type': 'external', 'id': ep[0], 'customer_name': c_name}
                ))
        except Exception:
            pass

        for text_label, data_obj in matches:
            item = QtWidgets.QListWidgetItem(text_label)
            item.setData(QtCore.Qt.ItemDataRole.UserRole, data_obj)
            self.result_list.addItem(item)

        self.count_lbl.setText(f"{len(matches)} Sonuç")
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
