"""
ui/widgets/animations.py - Hafif ve Akıcı PyQt6 Geçiş Animasyonları
Masaüstü oturumlarında pürüzsüz geçişler sunar; headless (offscreen) testlerde
ve henüz gösterilmemiş başlangıç pencerelerinde gecikmesiz doğrudan değer uygular.
"""

import os
from PyQt6 import QtWidgets, QtCore


def _stop_old_anim(obj, attr: str):
    old = getattr(obj, attr, None)
    if old is not None:
        try:
            if old.state() == QtCore.QAbstractAnimation.State.Running:
                old.stop()
        except RuntimeError:
            pass


def is_animation_enabled(widget=None, force: bool = False) -> bool:
    """Canlı masaüstü penceresi görünürken animasyonları açar; offscreen/başlangıçta kapatır."""
    if force:
        return True
    if os.environ.get("QT_QPA_PLATFORM"):
        return False
    if widget is not None:
        try:
            win = widget.window()
            if win is None or not win.isVisible():
                return False
        except RuntimeError:
            return False
    return True


def fade_in_widget(
    widget: QtWidgets.QWidget,
    duration_ms: int = 175,
    start_opacity: float = 0.35,
    force: bool = False,
):
    """Widget'ı yumuşakça görünür kılar ve bitince geçici GraphicsEffect'i temizler."""
    if widget is None:
        return None
    _stop_old_anim(widget, "_fade_anim")

    if not is_animation_enabled(widget, force=force):
        try:
            if isinstance(widget.graphicsEffect(), QtWidgets.QGraphicsOpacityEffect):
                widget.setGraphicsEffect(None)
        except RuntimeError:
            pass
        return None

    eff = QtWidgets.QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(eff)
    eff.setOpacity(float(start_opacity))

    anim = QtCore.QPropertyAnimation(eff, b"opacity", widget)
    anim.setDuration(int(duration_ms))
    anim.setStartValue(float(start_opacity))
    anim.setEndValue(1.0)
    anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
    widget._fade_anim = anim

    def _cleanup():
        try:
            if widget.graphicsEffect() is eff:
                widget.setGraphicsEffect(None)
        except RuntimeError:
            pass

    anim.finished.connect(_cleanup)
    anim.start()
    return anim


def animate_progress_bar(
    bar: QtWidgets.QProgressBar,
    target_value: int,
    duration_ms: int = 280,
    force: bool = False,
):
    """İlerleme çubuğunu mevcut değerden hedef değere yumuşakça kaydırır."""
    if bar is None:
        return None
    target_val = int(target_value)
    _stop_old_anim(bar, "_val_anim")

    if not is_animation_enabled(bar, force=force) or bar.value() == target_val:
        bar.setValue(target_val)
        return None

    anim = QtCore.QVariantAnimation(bar)
    anim.setDuration(int(duration_ms))
    anim.setStartValue(int(bar.value()))
    anim.setEndValue(target_val)
    anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
    anim.valueChanged.connect(lambda val: bar.setValue(int(val)))
    bar._val_anim = anim
    anim.start()
    return anim


def slide_up_widget(
    widget: QtWidgets.QWidget,
    target_pos: QtCore.QPoint,
    offset_y: int = 16,
    duration_ms: int = 190,
    force: bool = False,
):
    """Yüzen çubuk veya bileşeni aşağıdan yukarı yumuşakça kaydırır (GraphicsEffect'i bozmaz)."""
    if widget is None:
        return None
    _stop_old_anim(widget, "_slide_anim")

    if not is_animation_enabled(widget, force=force):
        widget.move(target_pos)
        return None

    start_pos = QtCore.QPoint(target_pos.x(), target_pos.y() + int(offset_y))
    widget.move(start_pos)
    anim = QtCore.QPropertyAnimation(widget, b"pos", widget)
    anim.setDuration(int(duration_ms))
    anim.setStartValue(start_pos)
    anim.setEndValue(target_pos)
    anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
    widget._slide_anim = anim
    anim.start()
    return anim
