from datetime import datetime
from PyQt6 import QtWidgets, QtCore
from constants import normalize_payment_type
from ui.icons import get_pixmap
from ui.theme import get_tokens


class NumericTableWidgetItem(QtWidgets.QTableWidgetItem):
    def __init__(self, text: str, raw_value: float = 0.0):
        super().__init__(text)
        try:
            self.raw_value = float(raw_value)
        except (ValueError, TypeError):
            self.raw_value = 0.0

    def __lt__(self, other):
        if isinstance(other, NumericTableWidgetItem):
            return self.raw_value < other.raw_value
        return super().__lt__(other)


class DateTableWidgetItem(QtWidgets.QTableWidgetItem):
    def __init__(self, text: str, raw_date: str = ""):
        super().__init__(text)
        self.raw_date = raw_date or ""

    def __lt__(self, other):
        if isinstance(other, DateTableWidgetItem):
            if not self.raw_date:
                return False
            if not other.raw_date:
                return True
            return self.raw_date < other.raw_date
        return super().__lt__(other)


def create_badge_widget(text: str, tone: str = "info", icon_name: str = None, is_dark: bool = False) -> QtWidgets.QWidget:
    tokens = get_tokens(is_dark)
    color_map = {
        "danger": tokens["danger"],
        "warning": tokens["accent_amber"],
        "info": tokens["accent"],
        "success": tokens["success"],
    }
    fg = color_map.get(tone, tokens["accent"])

    container = QtWidgets.QWidget()
    container.setObjectName("actionCell")
    container.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
    lay = QtWidgets.QHBoxLayout(container)
    lay.setContentsMargins(4, 1, 4, 1)
    lay.setSpacing(4)
    lay.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)

    pill = QtWidgets.QLabel(text)
    pill.setProperty("badgeTone", tone)
    pill.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
    if icon_name:
        ic = QtWidgets.QLabel()
        ic.setFixedSize(13, 13)
        ic.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        ic.setPixmap(get_pixmap(icon_name, color=fg, size=12))
        lay.addWidget(ic)
    lay.addWidget(pill)
    return container


def create_due_badge(end_date_str: str, is_dark: bool = False):
    if not end_date_str or len(end_date_str.strip()) < 8:
        return None, 999999
    try:
        ed = datetime.strptime(end_date_str[:10], "%Y-%m-%d").date()
        today = datetime.now().date()
        diff = (ed - today).days
        if diff < 0:
            return create_badge_widget(f"Geçti ({abs(diff)}g)", "danger", "alert_triangle", is_dark), diff
        if diff == 0:
            return create_badge_widget("Bugün Son", "warning", "clock", is_dark), diff
        if diff <= 7:
            return create_badge_widget(f"Kritik ({diff}g)", "warning", "clock", is_dark), diff
        if diff <= 30:
            return create_badge_widget(f"{diff} gün", "info", "calendar", is_dark), diff
        return create_badge_widget(f"{diff} gün", "success", "check", is_dark), diff
    except ValueError:
        return None, 999999


def create_payment_badge(payment_type: str, is_dark: bool = False):
    norm = normalize_payment_type(payment_type)
    if norm == "cash":
        return create_badge_widget("Nakit", "success", "wallet", is_dark)
    if norm == "card":
        return create_badge_widget("Kart", "info", "credit_card", is_dark)
    if norm == "transfer":
        return create_badge_widget("Havale", "warning", "external_link", is_dark)
    return None
