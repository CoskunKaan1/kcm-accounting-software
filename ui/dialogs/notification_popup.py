import html as html_lib
from PyQt6 import QtWidgets, QtCore
from utils.formatting import format_currency
from ui.icons import get_pixmap
from ui.theme import get_tokens


class _ClickableNotifCard(QtWidgets.QFrame):
    clicked = QtCore.pyqtSignal(dict)

    def __init__(self, item: dict, parent=None):
        super().__init__(parent)
        self._item = item
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self.clicked.emit(self._item)
        super().mouseReleaseEvent(event)


class NotificationPopup(QtWidgets.QDialog):
    """Tıklanabilir kartlara sahip poliçe vade bildirim merkezi."""

    def __init__(self, parent=None, notifications=None, on_navigate=None):
        super().__init__(parent)
        self.setWindowTitle("Poliçe Vade Bildirimleri")
        self.resize(540, 560)
        self.setMinimumSize(460, 400)
        self.on_navigate = on_navigate
        self.notifications = notifications or []
        self.is_dark = getattr(parent, 'is_dark_mode', False) if parent else False
        self.tokens = get_tokens(self.is_dark)

        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(14, 14, 14, 14)
        main_layout.setSpacing(10)

        # 1. Başlık
        header_box = QtWidgets.QHBoxLayout()
        icon_lbl = QtWidgets.QLabel()
        icon_lbl.setPixmap(get_pixmap("bell", color=self.tokens["accent"], size=22))

        t_box = QtWidgets.QVBoxLayout()
        t_box.setSpacing(2)
        t_title = QtWidgets.QLabel("Poliçe Vade Bildirimleri")
        t_title.setProperty("role", "sectionTitle")

        t_sub = QtWidgets.QLabel("İlgili poliçeye doğrudan gitmek için bildirim kartına tıklayın")
        t_sub.setProperty("role", "kpiSub")
        t_box.addWidget(t_title)
        t_box.addWidget(t_sub)
        header_box.addWidget(icon_lbl)
        header_box.addLayout(t_box, 1)
        main_layout.addLayout(header_box)

        # 2. Özet Rozetleri
        overdue_count = sum(1 for n in self.notifications if n['is_overdue'])
        upcoming_count = len(self.notifications) - overdue_count

        badge_box = QtWidgets.QHBoxLayout()
        badge_box.setSpacing(8)

        b1 = QtWidgets.QLabel(f"{overdue_count} Günü Geçmiş")
        b1.setProperty("badgeTone", "danger")
        b2 = QtWidgets.QLabel(f"{upcoming_count} Yaklaşan Vade")
        b2.setProperty("badgeTone", "info")
        b_total = QtWidgets.QLabel(f"Toplam: {len(self.notifications)}")
        b_total.setProperty("role", "mutedLabel")

        badge_box.addWidget(b1)
        badge_box.addWidget(b2)
        badge_box.addStretch()
        badge_box.addWidget(b_total)
        main_layout.addLayout(badge_box)

        # 3. Kaydırılabilir Liste
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet(
            f"QScrollArea {{ border: 1px solid {self.tokens['border']}; border-radius: 8px; background: {self.tokens['bg_canvas']}; }}"
        )

        container = QtWidgets.QWidget()
        card_list_layout = QtWidgets.QVBoxLayout(container)
        card_list_layout.setContentsMargins(8, 8, 8, 8)
        card_list_layout.setSpacing(6)

        if not self.notifications:
            empty_card = QtWidgets.QFrame()
            empty_card.setObjectName("statCard")
            e_lay = QtWidgets.QVBoxLayout(empty_card)
            e_lay.setContentsMargins(20, 28, 20, 28)
            e_lay.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            ok_icon = QtWidgets.QLabel()
            ok_icon.setPixmap(get_pixmap("check", color=self.tokens["success"], size=28))
            ok_icon.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            e_lbl = QtWidgets.QLabel("Yakın zamanda süresi dolacak veya vadesi geçmiş poliçe bildirimi bulunmuyor.")
            e_lbl.setWordWrap(True)
            e_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            e_lbl.setProperty("role", "mutedLabel")
            e_lay.addWidget(ok_icon)
            e_lay.addWidget(e_lbl)
            card_list_layout.addWidget(empty_card)
        else:
            for item in self.notifications:
                card = self._create_card(item)
                card_list_layout.addWidget(card)

        card_list_layout.addStretch()
        scroll.setWidget(container)
        main_layout.addWidget(scroll, 1)

        # 4. Alt Buton
        bottom_bar = QtWidgets.QHBoxLayout()
        close_btn = QtWidgets.QPushButton("Kapat")
        close_btn.setMinimumWidth(84)
        close_btn.clicked.connect(self.accept)
        bottom_bar.addStretch()
        bottom_bar.addWidget(close_btn)
        main_layout.addLayout(bottom_bar)

    def _on_card_clicked(self, item: dict):
        if callable(self.on_navigate):
            self.accept()
            self.on_navigate(item)

    def _create_card(self, item: dict):
        card = _ClickableNotifCard(item, self)
        card.setObjectName("notifCard")
        card.clicked.connect(self._on_card_clicked)

        is_overdue = item['is_overdue']
        days = item['days_left']
        source = item['source']
        t = self.tokens

        if is_overdue:
            border_color = t["danger"]
            bg_color = t["danger_soft"]
            icon_name = "alert_triangle"
            icon_color = t["danger"]
            status_text = f"{abs(days)} GÜN GEÇTİ"
            badge_tone = "danger"
        elif days <= 7:
            border_color = t["accent_amber"]
            bg_color = t["accent_amber_soft"]
            icon_name = "clock"
            icon_color = t["accent_amber"]
            status_text = "BUGÜN BİTİYOR" if days == 0 else f"{days} GÜN KALDI"
            badge_tone = "warning"
        else:
            border_color = t["border"]
            bg_color = t["bg_surface"]
            icon_name = "calendar"
            icon_color = t["accent"]
            status_text = f"{days} GÜN KALDI"
            badge_tone = "info"

        card.setStyleSheet(f"""
            QFrame#notifCard {{
                background-color: {bg_color};
                border: 1px solid {border_color};
                border-radius: 7px;
            }}
            QFrame#notifCard:hover {{
                border: 1.5px solid {t['accent']};
            }}
        """)

        card_layout = QtWidgets.QHBoxLayout(card)
        card_layout.setContentsMargins(10, 8, 10, 8)
        card_layout.setSpacing(10)

        icon_lbl = QtWidgets.QLabel()
        icon_lbl.setPixmap(get_pixmap(icon_name, color=icon_color, size=18))
        card_layout.addWidget(icon_lbl)

        center_vbox = QtWidgets.QVBoxLayout()
        center_vbox.setSpacing(2)

        c_name_esc = html_lib.escape(str(item['customer_name']))
        plate_esc = html_lib.escape(str(item['plate_no'])) if item['plate_no'] else ""
        source_prefix = "[DIŞ] " if source == 'external' else ("[TAKSİT] " if source == 'installment' else "")
        plate_str = f" • {plate_esc}" if plate_esc else ""

        title_lbl = QtWidgets.QLabel(f"<b>{source_prefix}{c_name_esc}</b>{plate_str}")
        title_lbl.setStyleSheet(f"font-size: 9.5pt; color: {t['text_primary']};")
        center_vbox.addWidget(title_lbl)

        comp_str = html_lib.escape(str(item['insurance_company']))
        pt_str = html_lib.escape(str(item['policy_type']))
        end_d = html_lib.escape(str(item['end_date']))
        amt_str = f" • {format_currency(item['amount'])}" if item['amount'] > 0 else ""

        detail_lbl = QtWidgets.QLabel(f"{comp_str} — {pt_str}{amt_str} | Vade: <b>{end_d}</b>")
        detail_lbl.setStyleSheet(f"font-size: 8.5pt; color: {t['text_secondary']};")
        center_vbox.addWidget(detail_lbl)
        card_layout.addLayout(center_vbox, 1)

        status_tag = QtWidgets.QLabel(status_text)
        status_tag.setProperty("badgeTone", badge_tone)
        status_tag.setAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
        card_layout.addWidget(status_tag)

        return card
