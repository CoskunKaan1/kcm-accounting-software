from PyQt6 import QtWidgets, QtGui, QtCore
from utils.formatting import format_currency
from ui.icons import get_pixmap


class NotificationPopup(QtWidgets.QDialog):
    """Sadeleştirilmiş, modern bildirim merkezi penceresi."""
    def __init__(self, parent=None, notifications=None, on_navigate=None):
        super().__init__(parent)
        self.setWindowTitle("Poliçe Vade Bildirimleri")
        self.resize(520, 560)
        self.setMinimumSize(440, 400)
        self.on_navigate = on_navigate
        self.notifications = notifications or []
        self.is_dark = getattr(parent, 'is_dark_mode', False) if parent else False

        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(14, 14, 14, 14)
        main_layout.setSpacing(10)

        # 1. Başlık
        header_box = QtWidgets.QHBoxLayout()
        title_color = "#58a6ff" if self.is_dark else "#0969da"
        icon_lbl = QtWidgets.QLabel()
        icon_lbl.setPixmap(get_pixmap("bell", color=title_color, size=24))
        
        t_box = QtWidgets.QVBoxLayout()
        t_title = QtWidgets.QLabel("<b>Poliçe Vade Bildirimleri</b>")
        t_title.setStyleSheet(f"font-size: 11.5pt; color: {title_color};")
        
        sub_color = "#8b949e" if self.is_dark else "#57606a"
        t_sub = QtWidgets.QLabel("Günü yaklaşan veya vadesi geçmiş tüm poliçeler")
        t_sub.setStyleSheet(f"font-size: 8.5pt; color: {sub_color};")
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

        if self.is_dark:
            b1_style = "background-color: rgba(248, 81, 73, 0.15); color: #ff7b72; border: 1px solid #f85149; border-radius: 10px; padding: 3px 8px; font-weight: bold; font-size: 8.5pt;"
            b2_style = "background-color: rgba(56, 139, 253, 0.15); color: #58a6ff; border: 1px solid #388bfd; border-radius: 10px; padding: 3px 8px; font-weight: bold; font-size: 8.5pt;"
        else:
            b1_style = "background-color: #ffebe9; color: #cf222e; border: 1px solid #ff8182; border-radius: 10px; padding: 3px 8px; font-weight: bold; font-size: 8.5pt;"
            b2_style = "background-color: #ddf4ff; color: #0969da; border: 1px solid #54aeff; border-radius: 10px; padding: 3px 8px; font-weight: bold; font-size: 8.5pt;"

        b1 = QtWidgets.QLabel(f"🚨 {overdue_count} Günü Geçmiş")
        b1.setStyleSheet(b1_style)
        b2 = QtWidgets.QLabel(f"📅 {upcoming_count} Yaklaşan Vade")
        b2.setStyleSheet(b2_style)
        b_total = QtWidgets.QLabel(f"Toplam: {len(self.notifications)}")
        b_total.setStyleSheet(f"color: {sub_color}; font-size: 8.5pt; font-weight: 600;")

        badge_box.addWidget(b1)
        badge_box.addWidget(b2)
        badge_box.addStretch()
        badge_box.addWidget(b_total)
        main_layout.addLayout(badge_box)

        # 3. Kaydırılabilir Sade Liste
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll_border = "#30363d" if self.is_dark else "#d0d7de"
        scroll_bg = "#0d1117" if self.is_dark else "#ffffff"
        scroll.setStyleSheet(f"QScrollArea {{ border: 1px solid {scroll_border}; border-radius: 6px; background: {scroll_bg}; }}")

        container = QtWidgets.QWidget()
        card_list_layout = QtWidgets.QVBoxLayout(container)
        card_list_layout.setContentsMargins(6, 6, 6, 6)
        card_list_layout.setSpacing(6)

        if not self.notifications:
            empty_card = QtWidgets.QFrame()
            empty_bg = "#161b22" if self.is_dark else "#f6f8fa"
            empty_card.setStyleSheet(f"background-color: {empty_bg}; border-radius: 6px; padding: 25px;")
            e_lay = QtWidgets.QVBoxLayout(empty_card)
            e_lbl = QtWidgets.QLabel("🎉 <b>Harika!</b><br>Yakın zamanda süresi dolacak veya vadesi geçmiş poliçe bildirimi bulunmuyor.")
            e_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            e_lbl.setStyleSheet("font-size: 9.5pt; color: #3fb950;" if self.is_dark else "font-size: 9.5pt; color: #1a7f37;")
            e_lay.addWidget(e_lbl)
            card_list_layout.addWidget(empty_card)
        else:
            for item in self.notifications:
                card = self._create_simple_card(item)
                card_list_layout.addWidget(card)

        card_list_layout.addStretch()
        scroll.setWidget(container)
        main_layout.addWidget(scroll, 1)

        # 4. Alt Buton
        bottom_bar = QtWidgets.QHBoxLayout()
        close_btn = QtWidgets.QPushButton("Kapat")
        close_btn.setMinimumWidth(80)
        close_btn.clicked.connect(self.accept)
        bottom_bar.addStretch()
        bottom_bar.addWidget(close_btn)
        main_layout.addLayout(bottom_bar)

    def _create_simple_card(self, item):
        card = QtWidgets.QFrame()
        card.setObjectName("notifCard")

        is_overdue = item['is_overdue']
        days = item['days_left']
        source = item['source']  # 'internal' or 'external'

        if self.is_dark:
            border_color = "#f85149" if is_overdue else ("#d29922" if days <= 7 else "#30363d")
            bg_color = "rgba(248, 81, 73, 0.08)" if is_overdue else ("rgba(210, 153, 34, 0.08)" if days <= 7 else "#161b22")
            text_color = "#e6edf3"
            sub_color = "#8b949e"
        else:
            border_color = "#cf222e" if is_overdue else ("#e36209" if days <= 7 else "#d0d7de")
            bg_color = "#fff8f7" if is_overdue else ("#fffbf0" if days <= 7 else "#ffffff")
            text_color = "#1f2328"
            sub_color = "#57606a"

        card.setStyleSheet(f"""
            QFrame#notifCard {{
                background-color: {bg_color};
                border: 1px solid {border_color};
                border-radius: 6px;
                padding: 4px;
            }}
            QFrame#notifCard:hover {{
                border-color: {'#58a6ff' if self.is_dark else '#0969da'};
            }}
        """)

        card_layout = QtWidgets.QHBoxLayout(card)
        card_layout.setContentsMargins(8, 6, 8, 6)
        card_layout.setSpacing(8)

        # Sol İkon
        icon_str = "🚨" if is_overdue else ("⚠️" if days <= 7 else "📅")
        icon_lbl = QtWidgets.QLabel(icon_str)
        icon_lbl.setStyleSheet("font-size: 16pt;")
        card_layout.addWidget(icon_lbl)

        # Orta Metin Bloğu
        center_vbox = QtWidgets.QVBoxLayout()
        center_vbox.setSpacing(1)

        source_badge_html = "<span style='background-color:#8957e5; color:#fff; padding:1px 5px; border-radius:3px; font-size:7pt; font-weight:bold;'>DIŞ</span> " if source == 'external' else ""
        plate_str = f" • [{item['plate_no']}]" if item['plate_no'] else ""

        title_lbl = QtWidgets.QLabel(
            f"{source_badge_html}<b>{item['customer_name']}</b>{plate_str}"
        )
        title_lbl.setStyleSheet(f"font-size: 9.5pt; color: {text_color};")
        center_vbox.addWidget(title_lbl)

        comp_str = item['insurance_company']
        pt_str = item['policy_type']
        end_d = item['end_date']
        amt_str = f" • {format_currency(item['amount'])}" if item['amount'] > 0 else ""

        detail_lbl = QtWidgets.QLabel(f"{comp_str} — {pt_str}{amt_str} | Vade: <b>{end_d}</b>")
        detail_lbl.setStyleSheet(f"font-size: 8.5pt; color: {sub_color};")
        center_vbox.addWidget(detail_lbl)
        card_layout.addLayout(center_vbox, 1)

        # Sağ Durum Rozeti (Sade & Okunaklı)
        if is_overdue:
            status_text = f"🚨 {abs(days)} GÜN GEÇTİ"
            status_style = f"color: {'#ff7b72' if self.is_dark else '#cf222e'}; font-size: 8.5pt; font-weight: bold;"
        elif days == 0:
            status_text = "⚠️ BUGÜN BİTİYOR"
            status_style = f"color: {'#f0883e' if self.is_dark else '#e36209'}; font-size: 8.5pt; font-weight: bold;"
        else:
            status_text = f"📅 {days} GÜN KALDI"
            status_style = f"color: {'#58a6ff' if self.is_dark else '#0969da'}; font-size: 8.5pt; font-weight: bold;"

        status_tag = QtWidgets.QLabel(status_text)
        status_tag.setStyleSheet(status_style)
        status_tag.setAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
        card_layout.addWidget(status_tag)

        return card
