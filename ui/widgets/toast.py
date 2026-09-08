"""
ui/widgets/toast.py - Modern Toast Bildirim & Geri Al (Undo) Sistemi
Pencerenin sağ kenarından yumuşakça kayarak (slide-in) gelen, 4-5 saniye sonra otomatik kaybolan modern bildirim kartları.
"""

import os
from PyQt6 import QtWidgets, QtCore, QtGui
from ui.icons import get_icon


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
        self.is_dark = getattr(parent, 'is_dark_mode', True) if parent else True
        self.is_closing = False
        self.anim = None

        self.setObjectName("toastFrame")
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground, True)

        # Renk & İkon Yapılandırması
        if toast_type == "success":
            accent = "#3fb950" if self.is_dark else "#1a7f37"
            icon_name = "check"
            bg = "#161b22" if self.is_dark else "#ffffff"
        elif toast_type == "warning":
            accent = "#d29922" if self.is_dark else "#9a6700"
            icon_name = "clock"
            bg = "#161b22" if self.is_dark else "#ffffff"
        elif toast_type == "error":
            accent = "#f85149" if self.is_dark else "#cf222e"
            icon_name = "trash"
            bg = "#161b22" if self.is_dark else "#ffffff"
        else:  # info
            accent = "#58a6ff" if self.is_dark else "#0969da"
            icon_name = "bell"
            bg = "#161b22" if self.is_dark else "#ffffff"

        border = "#30363d" if self.is_dark else "#d0d7de"
        text_color = "#e6edf3" if self.is_dark else "#1f2328"

        self.setStyleSheet(f"""
            QFrame#toastFrame {{
                background-color: {bg};
                border: 1px solid {border};
                border-left: 4px solid {accent};
                border-radius: 8px;
            }}
        """)

        # Drop Shadow (Gölge efekti)
        shadow = QtWidgets.QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(14)
        shadow.setColor(QtGui.QColor(0, 0, 0, 110 if self.is_dark else 40))
        shadow.setOffset(0, 3)
        self.setGraphicsEffect(shadow)

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 10, 8)
        layout.setSpacing(8)

        # İkon
        icon_lbl = QtWidgets.QLabel()
        icon_lbl.setPixmap(get_icon(icon_name, color=accent, size=16).pixmap(16, 16))
        icon_lbl.setStyleSheet("background: transparent; border: none;")
        layout.addWidget(icon_lbl)

        # Metin
        self.msg_lbl = QtWidgets.QLabel(message)
        self.msg_lbl.setStyleSheet(f"background: transparent; border: none; color: {text_color}; font-size: 9pt; font-weight: 500;")
        layout.addWidget(self.msg_lbl, 1)

        # Geri Al Butonu
        self.undo_btn = None
        if undo_callback:
            self.undo_btn = QtWidgets.QPushButton(f"↶ {undo_text}")
            self.undo_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            self.undo_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {'rgba(88, 166, 255, 0.15)' if self.is_dark else 'rgba(9, 105, 218, 0.1)'};
                    color: {accent};
                    font-weight: 700;
                    font-size: 8.5pt;
                    padding: 3px 8px;
                    border: 1px solid {accent};
                    border-radius: 5px;
                }}
                QPushButton:hover {{
                    background-color: {accent};
                    color: #ffffff;
                }}
            """)
            self.undo_btn.clicked.connect(self._on_undo)
            layout.addWidget(self.undo_btn)

        # Kapat Butonu
        close_btn = QtWidgets.QPushButton("✕")
        close_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        close_btn.setFixedSize(18, 18)
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                border: none;
                color: {'#8b949e' if self.is_dark else '#6e7681'};
                font-weight: bold;
                font-size: 8.5pt;
            }}
            QPushButton:hover {{
                color: #f85149;
            }}
        """)
        close_btn.clicked.connect(self.close_toast)
        layout.addWidget(close_btn)

        # Otomatik Kapanma Zamanlayıcısı (4-5 saniye)
        if duration_ms > 0:
            self.timer = QtCore.QTimer(self)
            self.timer.setSingleShot(True)
            self.timer.timeout.connect(self.animate_out)
            self.timer.start(duration_ms)

    def slide_in(self, target_x: int, target_y: int, width: int, height: int):
        """Kenardan yumuşak kayma animasyonuyla giriş yapar."""
        self.setGeometry(target_x, target_y, width, height)
        self.show()
        self.raise_()

        # Offscreen / test ortamında animasyon beklememesi için
        if not os.environ.get("QT_QPA_PLATFORM"):
            start_x = target_x + 50
            self.move(start_x, target_y)
            self.anim = QtCore.QPropertyAnimation(self, b"pos")
            self.anim.setDuration(220)
            self.anim.setStartValue(QtCore.QPoint(start_x, target_y))
            self.anim.setEndValue(QtCore.QPoint(target_x, target_y))
            self.anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
            self.anim.start()

    def animate_out(self):
        """Kenara kayarak yumuşakça kapanış."""
        if self.is_closing:
            return
        self.is_closing = True
        if hasattr(self, 'timer') and self.timer.isActive():
            self.timer.stop()

        if not os.environ.get("QT_QPA_PLATFORM") and self.parent_widget:
            curr_pos = self.pos()
            end_x = self.parent_widget.rect().right() + 10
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
            except Exception as e:
                print(f"Undo callback error: {e}")
        self.close_toast()

    def close_toast(self):
        if hasattr(self, 'timer') and self.timer.isActive():
            self.timer.stop()
        self._finish_close()

    def _finish_close(self):
        self.closed.emit(self)
        self.deleteLater()


class ToastNotificationManager(QtCore.QObject):
    """
    Pencere üzerine Toast bildirimlerini dikey olarak istifleyen ve kenardan getiren yönetici.
    """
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

        self._reposition_toast(toast, is_new=True)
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

    def _reposition_toast(self, toast, is_new=False):
        if not self.parent_widget:
            return
        p_rect = self.parent_widget.rect()
        bottom_offset = 46
        right_offset = 20

        # Hesaplanan içerik boyutuna göre kompakt boyut
        sh = toast.sizeHint()
        t_width = max(260, min(380, sh.width() + 16))
        t_height = max(40, sh.height() + 2)

        # Y pozisyonunu önceki toastların üzerine göre belirle
        curr_y = p_rect.bottom() - bottom_offset
        for t in reversed(self.toasts):
            h = max(40, t.sizeHint().height() + 2)
            if t == toast:
                y = curr_y - t_height
                x = p_rect.right() - t_width - right_offset
                if is_new:
                    toast.slide_in(max(10, x), max(10, y), t_width, t_height)
                else:
                    toast.setGeometry(max(10, x), max(10, y), t_width, t_height)
                    toast.raise_()
                break
            curr_y -= (h + 8)

    def _reposition_all(self):
        if not self.parent_widget:
            return
        p_rect = self.parent_widget.rect()
        bottom_offset = 46
        right_offset = 20

        curr_y = p_rect.bottom() - bottom_offset
        for toast in reversed(self.toasts):
            sh = toast.sizeHint()
            t_width = max(260, min(380, sh.width() + 16))
            t_height = max(40, sh.height() + 2)
            x = p_rect.right() - t_width - right_offset
            y = curr_y - t_height
            toast.setGeometry(max(10, x), max(10, y), t_width, t_height)
            toast.raise_()
            curr_y = y - 8

    def _reposition(self):
        self._reposition_all()
