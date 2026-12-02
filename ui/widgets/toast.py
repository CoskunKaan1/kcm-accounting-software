"""
ui/widgets/toast.py - Merkezi Token QSS Tabanlı Toast Bildirim & Geri Al (Undo) Sistemi
Pencerenin sağ alt kenarından yumuşakça kayarak gelen, üst üste binmeden istiflenen
ve 4-5 saniye sonra otomatik kapanan bildirim kartları (sıfır satır içi CSS).
"""

import os
from PyQt6 import QtWidgets, QtCore, QtGui
from ui.icons import get_icon
from ui.theme import get_tokens
from utils.logger import get_logger

logger = get_logger(__name__)


class ToastWidget(QtWidgets.QFrame):
    closed = QtCore.pyqtSignal(object)

    def __init__(self, parent, message: str, toast_type: str = "info", duration_ms: int = 4500,
                 undo_callback=None, undo_text: str = "Geri Al"):
        super().__init__(parent)
        self.parent_widget = parent
        self.toast_type = toast_type
        self.message = message
        self.duration_ms = duration_ms
        self.undo_callback = undo_callback
        self.is_dark = getattr(parent, 'is_dark_mode', False) if parent else False
        self.is_closing = False
        self._closed_emitted = False
        self.anim = None

        tokens = get_tokens(self.is_dark)
        self.setObjectName("toastFrame")
        self.setProperty("toastTone", toast_type)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground, True)

        if toast_type == "success":
            accent = tokens["success"]
            icon_name = "check"
        elif toast_type == "warning":
            accent = tokens["accent_amber"]
            icon_name = "clock"
        elif toast_type == "error":
            accent = tokens["danger"]
            icon_name = "alert_triangle"
        else:
            accent = tokens["accent"]
            icon_name = "bell"

        shadow = QtWidgets.QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(16)
        shadow.setColor(QtGui.QColor(0, 0, 0, 110 if self.is_dark else 38))
        shadow.setOffset(0, 4)
        self.setGraphicsEffect(shadow)

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(12, 9, 10, 9)
        layout.setSpacing(9)

        icon_lbl = QtWidgets.QLabel()
        icon_lbl.setPixmap(get_icon(icon_name, color=accent, size=16).pixmap(16, 16))
        layout.addWidget(icon_lbl)

        self.msg_lbl = QtWidgets.QLabel(message)
        self.msg_lbl.setObjectName("toastMsgLabel")
        self.msg_lbl.setWordWrap(True)
        layout.addWidget(self.msg_lbl, 1)

        self.undo_btn = None
        if undo_callback:
            self.undo_btn = QtWidgets.QPushButton(f" {undo_text}")
            self.undo_btn.setObjectName("toastUndoBtn")
            self.undo_btn.setProperty("toastTone", toast_type)
            self.undo_btn.setIcon(get_icon("undo", color=accent, size=13))
            self.undo_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            self.undo_btn.clicked.connect(self._on_undo)
            layout.addWidget(self.undo_btn)

        close_btn = QtWidgets.QPushButton()
        close_btn.setObjectName("toastCloseBtn")
        close_btn.setIcon(get_icon("x", color=tokens["text_muted"], size=13))
        close_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        close_btn.setFixedSize(22, 22)
        close_btn.clicked.connect(self.close_toast)
        layout.addWidget(close_btn)

        if duration_ms > 0:
            self.timer = QtCore.QTimer(self)
            self.timer.setSingleShot(True)
            self.timer.timeout.connect(self.animate_out)
            self.timer.start(duration_ms)

    def slide_in(self, target_x: int, target_y: int, width: int, height: int):
        self.setGeometry(target_x, target_y, width, height)
        self.show()
        self.raise_()

        if not os.environ.get("QT_QPA_PLATFORM"):
            start_x = target_x + 48
            self.move(start_x, target_y)
            self.anim = QtCore.QPropertyAnimation(self, b"pos")
            self.anim.setDuration(220)
            self.anim.setStartValue(QtCore.QPoint(start_x, target_y))
            self.anim.setEndValue(QtCore.QPoint(target_x, target_y))
            self.anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
            self.anim.start()

    def animate_out(self):
        if self.is_closing:
            return
        self.is_closing = True
        if hasattr(self, 'timer') and self.timer.isActive():
            self.timer.stop()

        if not os.environ.get("QT_QPA_PLATFORM") and self.parent_widget:
            curr_pos = self.pos()
            end_x = self.parent_widget.rect().right() + 12
            self.anim = QtCore.QPropertyAnimation(self, b"pos")
            self.anim.setDuration(180)
            self.anim.setStartValue(curr_pos)
            self.anim.setEndValue(QtCore.QPoint(end_x, curr_pos.y()))
            self.anim.setEasingCurve(QtCore.QEasingCurve.Type.InCubic)
            self.anim.finished.connect(self._finish_close)
            self.anim.start()
        else:
            self._finish_close()

    def _on_undo(self):
        if self.undo_callback:
            try:
                self.undo_callback()
            except Exception as exc:
                logger.error("Undo callback hatası: %s", exc)
        self.close_toast()

    def close_toast(self):
        if hasattr(self, 'timer') and self.timer.isActive():
            self.timer.stop()
        if self.anim and self.anim.state() == QtCore.QAbstractAnimation.State.Running:
            self.anim.stop()
        self._finish_close()

    def _finish_close(self):
        if self._closed_emitted:
            return
        self._closed_emitted = True
        self.closed.emit(self)
        self.deleteLater()


class ToastNotificationManager(QtCore.QObject):
    """Pencere üzerine Toast bildirimlerini üst üste binmeden dikey istifleyen yönetici."""

    def __init__(self, parent_widget):
        super().__init__(parent_widget)
        self.parent_widget = parent_widget
        self.toasts = []

    def show(self, message: str, toast_type: str = "info", duration_ms: int = 4500,
             undo_callback=None, undo_text: str = "Geri Al", type_: str = None):
        if type_ is not None:
            toast_type = type_
        toast = ToastWidget(self.parent_widget, message, toast_type, duration_ms, undo_callback, undo_text)
        toast.closed.connect(self._on_toast_closed)
        self.toasts.append(toast)
        self._reposition_all(new_toast=toast)
        return toast

    def show_success(self, message: str, duration_ms: int = 4500, undo_callback=None):
        return self.show(message, "success", duration_ms, undo_callback)

    def show_info(self, message: str, duration_ms: int = 4500):
        return self.show(message, "info", duration_ms)

    def show_warning(self, message: str, duration_ms: int = 4500):
        return self.show(message, "warning", duration_ms)

    def show_error(self, message: str, duration_ms: int = 5000):
        return self.show(message, "error", duration_ms)

    def _on_toast_closed(self, toast):
        if toast in self.toasts:
            self.toasts.remove(toast)
        self._reposition_all()

    def _reposition_all(self, new_toast=None):
        if not self.parent_widget:
            return
        p_rect = self.parent_widget.rect()
        bottom_offset = 48
        right_offset = 20

        curr_y = p_rect.bottom() - bottom_offset
        for toast in reversed(self.toasts):
            sh = toast.sizeHint()
            t_width = max(280, min(400, sh.width() + 20))
            t_height = max(42, sh.height() + 4)
            x = max(10, p_rect.right() - t_width - right_offset)
            y = max(10, curr_y - t_height)
            if toast is new_toast:
                toast.slide_in(x, y, t_width, t_height)
            else:
                toast.setGeometry(x, y, t_width, t_height)
                toast.raise_()
            curr_y = y - 8

    def _reposition(self):
        self._reposition_all()
