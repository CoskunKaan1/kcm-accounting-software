"""
ui/widgets/charts.py - %100 Yerel PyQt6 QPainter Etkileşimli Finansal Grafikler
Matplotlib yerine yüksek DPI uyumlu, fare üzerine gelindiğinde (hover) dinamik
vurgulama ve tooltip sunan yerel Donut ve Çubuk grafik bileşenleri.
"""

import math
from PyQt6 import QtWidgets, QtGui, QtCore

from utils.formatting import format_currency
from ui.theme import get_tokens, FONT_MONO, FONT_SANS
from ui.widgets.animations import is_animation_enabled


def _compact_tl(val: float) -> str:
    if val >= 1_000_000:
        return f"₺ {val / 1_000_000:.1f}M"
    if val >= 1_000:
        return f"₺ {val / 1_000:.0f}B"
    return f"₺ {val:.0f}"


class InteractiveDonutChart(QtWidgets.QWidget):
    """Şirket üretim dağılımı için hover etkileşimli yerel QPainter halka grafiği."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(210)
        self.setMouseTracking(True)
        self._segments = []
        self._tokens = get_tokens(False)
        self._empty_text = "Bu Ay Henüz Poliçe Üretimi Yok"
        self._hover_idx = -1
        self._arc_spans = []  # (start_deg_cw_top, span_deg, seg_dict)
        self._ring_center = QtCore.QPointF(0, 0)
        self._outer_r = 0.0
        self._inner_r = 0.0
        self._anim_progress = 1.0
        self._reveal_anim = None

    def _on_reveal_tick(self, val):
        self._anim_progress = float(val)
        self.update()

    def set_data(self, segments: list, tokens: dict, empty_text: str = "Bu Ay Henüz Poliçe Üretimi Yok"):
        self._segments = [s for s in (segments or []) if float(s.get("value", 0)) > 0]
        self._tokens = tokens
        self._empty_text = empty_text
        self._hover_idx = -1
        if self._reveal_anim is not None:
            try:
                if self._reveal_anim.state() == QtCore.QAbstractAnimation.State.Running:
                    self._reveal_anim.stop()
            except RuntimeError:
                pass
        if self._segments and is_animation_enabled(self):
            self._anim_progress = 0.0
            anim = QtCore.QVariantAnimation(self)
            anim.setDuration(340)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
            anim.valueChanged.connect(self._on_reveal_tick)
            self._reveal_anim = anim
            anim.start()
        else:
            self._anim_progress = 1.0
            self.update()

    def leaveEvent(self, event):
        if self._hover_idx != -1:
            self._hover_idx = -1
            self.update()
        QtWidgets.QToolTip.hideText()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event):
        if not self._arc_spans or self._outer_r <= 0:
            return
        pos = event.position()
        dx = pos.x() - self._ring_center.x()
        dy = pos.y() - self._ring_center.y()
        dist = math.hypot(dx, dy)

        new_hover = -1
        if self._inner_r - 4 <= dist <= self._outer_r + 10:
            # Qt startAngle: 0 at 3 o'clock, counter-clockwise positive
            ang_ccw = (math.degrees(math.atan2(-dy, dx))) % 360.0
            for idx, (qt_start, qt_span, _) in enumerate(self._arc_spans):
                # qt_span is negative (clockwise sweep from qt_start)
                sweep = abs(qt_span)
                delta = (qt_start - ang_ccw) % 360.0
                if delta <= sweep:
                    new_hover = idx
                    break

        if new_hover != self._hover_idx:
            self._hover_idx = new_hover
            self.update()

        if new_hover != -1:
            _, _, seg = self._arc_spans[new_hover]
            total = sum(float(s["value"]) for s in self._segments) or 1.0
            pct = (float(seg["value"]) / total) * 100.0
            cnt_txt = f" ({seg['count']} poliçe)" if seg.get("count") else ""
            tip = f"{seg['label']}{cnt_txt}\n{format_currency(seg['value'])}  (%{pct:.1f})"
            QtWidgets.QToolTip.showText(event.globalPosition().toPoint(), tip, self)
        else:
            QtWidgets.QToolTip.hideText()
        super().mouseMoveEvent(event)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        t = self._tokens

        if not self._segments:
            painter.setPen(QtGui.QColor(t["text_muted"]))
            painter.setFont(QtGui.QFont("Segoe UI", 9))
            painter.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, self._empty_text)
            return

        w, h = self.width(), self.height()
        ring_area_w = min(w * 0.54, max(h, 140))
        size = max(84.0, min(ring_area_w - 22.0, h - 22.0))
        cx = 16.0 + size / 2.0 + max(0.0, (ring_area_w - 22.0 - size) * 0.35)
        cy = h / 2.0

        self._ring_center = QtCore.QPointF(cx, cy)
        self._outer_r = size / 2.0
        self._inner_r = self._outer_r * 0.58

        total = sum(float(s["value"]) for s in self._segments) or 1.0
        palette = t["chart_palette"]
        self._arc_spans = []

        start_deg = 90.0
        for idx, seg in enumerate(self._segments):
            val = float(seg["value"])
            span_deg = -(val / total) * 360.0 * self._anim_progress
            self._arc_spans.append((start_deg % 360.0, span_deg, seg))
            if abs(span_deg) < 0.2:
                continue

            is_hov = idx == self._hover_idx
            r_out = self._outer_r + (5.0 if is_hov else 0.0)
            r_in = self._inner_r - (2.0 if is_hov else 0.0)

            outer_rect = QtCore.QRectF(cx - r_out, cy - r_out, r_out * 2, r_out * 2)
            inner_rect = QtCore.QRectF(cx - r_in, cy - r_in, r_in * 2, r_in * 2)

            path = QtGui.QPainterPath()
            path.arcMoveTo(outer_rect, start_deg)
            path.arcTo(outer_rect, start_deg, span_deg)
            end_deg = start_deg + span_deg
            path.arcTo(inner_rect, end_deg, -span_deg)
            path.closeSubpath()

            col = QtGui.QColor(palette[idx % len(palette)])
            if is_hov:
                col = col.lighter(112)
            painter.setBrush(col)
            painter.setPen(QtGui.QPen(QtGui.QColor(t["bg_surface"]), 2.2))
            painter.drawPath(path)

            start_deg = end_deg

        # Merkez Metni
        inner_box = QtCore.QRectF(cx - self._inner_r + 6, cy - 26, (self._inner_r - 6) * 2, 52)
        if 0 <= self._hover_idx < len(self._segments):
            hov_seg = self._segments[self._hover_idx]
            center_top = hov_seg["label"][:15]
            center_val = format_currency(hov_seg["value"])
        else:
            center_top = "TOPLAM"
            center_val = format_currency(total)

        painter.setPen(QtGui.QColor(t["text_muted"]))
        top_font = QtGui.QFont("Segoe UI", 7)
        top_font.setBold(True)
        painter.setFont(top_font)
        painter.drawText(
            QtCore.QRectF(inner_box.left(), cy - 18, inner_box.width(), 14),
            QtCore.Qt.AlignmentFlag.AlignCenter,
            center_top,
        )

        painter.setPen(QtGui.QColor(t["text_primary"]))
        val_font = QtGui.QFont("Cascadia Mono", 8)
        val_font.setBold(True)
        painter.setFont(val_font)
        painter.drawText(
            QtCore.QRectF(inner_box.left(), cy - 2, inner_box.width(), 20),
            QtCore.Qt.AlignmentFlag.AlignCenter,
            center_val,
        )

        # Sağ Lejant Listesi
        leg_x = cx + self._outer_r + 22.0
        leg_w = max(80.0, w - leg_x - 10.0)
        row_h = 26.0
        total_leg_h = len(self._segments) * row_h
        leg_y = max(14.0, (h - total_leg_h) / 2.0)

        lbl_font = QtGui.QFont("Segoe UI", 8)
        pct_font = QtGui.QFont("Cascadia Mono", 8)
        pct_font.setBold(True)

        for idx, seg in enumerate(self._segments):
            y = leg_y + idx * row_h
            is_hov = idx == self._hover_idx
            col = QtGui.QColor(palette[idx % len(palette)])

            if is_hov:
                hi_rect = QtCore.QRectF(leg_x - 6, y - 2, leg_w + 4, 22)
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.setBrush(QtGui.QColor(t["bg_hover"]))
                painter.drawRoundedRect(hi_rect, 5, 5)

            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(col)
            painter.drawEllipse(QtCore.QRectF(leg_x, y + 4, 9, 9))

            painter.setPen(QtGui.QColor(t["text_primary"] if is_hov else t["text_secondary"]))
            f = QtGui.QFont(lbl_font)
            f.setBold(is_hov)
            painter.setFont(f)
            name_rect = QtCore.QRectF(leg_x + 15, y, max(40.0, leg_w - 58), 18)
            elided = painter.fontMetrics().elidedText(seg["label"], QtCore.Qt.TextElideMode.ElideRight, int(name_rect.width()))
            painter.drawText(name_rect, QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft, elided)

            pct = (float(seg["value"]) / total) * 100.0
            painter.setPen(QtGui.QColor(t["text_primary"]))
            painter.setFont(pct_font)
            pct_rect = QtCore.QRectF(w - 52, y, 42, 18)
            painter.drawText(pct_rect, QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignRight, f"%{pct:.0f}")


class InteractiveBarChart(QtWidgets.QWidget):
    """Son 6 ay üretim trendi için yuvarlatılmış yerel QPainter çubuk grafiği."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(210)
        self.setMouseTracking(True)
        self._labels = []
        self._values = []
        self._tokens = get_tokens(False)
        self._hover_idx = -1
        self._bar_rects = []
        self._anim_progress = 1.0
        self._reveal_anim = None

    def _on_reveal_tick(self, val):
        self._anim_progress = float(val)
        self.update()

    def set_data(self, labels: list, values: list, tokens: dict):
        self._labels = list(labels or [])
        self._values = [float(v or 0.0) for v in (values or [])]
        self._tokens = tokens
        self._hover_idx = -1
        if self._reveal_anim is not None:
            try:
                if self._reveal_anim.state() == QtCore.QAbstractAnimation.State.Running:
                    self._reveal_anim.stop()
            except RuntimeError:
                pass
        if any(v > 0 for v in self._values) and is_animation_enabled(self):
            self._anim_progress = 0.0
            anim = QtCore.QVariantAnimation(self)
            anim.setDuration(340)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
            anim.valueChanged.connect(self._on_reveal_tick)
            self._reveal_anim = anim
            anim.start()
        else:
            self._anim_progress = 1.0
            self.update()

    def leaveEvent(self, event):
        if self._hover_idx != -1:
            self._hover_idx = -1
            self.update()
        QtWidgets.QToolTip.hideText()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event):
        pos = event.position()
        new_hover = -1
        for idx, rect in enumerate(self._bar_rects):
            hit = QtCore.QRectF(rect.left() - 6, 16, rect.width() + 12, self.height() - 38)
            if hit.contains(pos):
                new_hover = idx
                break

        if new_hover != self._hover_idx:
            self._hover_idx = new_hover
            self.update()

        if 0 <= new_hover < len(self._values):
            lbl = self._labels[new_hover]
            val = self._values[new_hover]
            QtWidgets.QToolTip.showText(
                event.globalPosition().toPoint(),
                f"{lbl}\nPrim Üretimi: {format_currency(val)}",
                self,
            )
        else:
            QtWidgets.QToolTip.hideText()
        super().mouseMoveEvent(event)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        t = self._tokens

        if not self._labels:
            painter.setPen(QtGui.QColor(t["text_muted"]))
            painter.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, "Veri yok")
            return

        w, h = self.width(), self.height()
        pad_l, pad_r, pad_t, pad_b = 58.0, 14.0, 22.0, 30.0
        plot_w = max(40.0, w - pad_l - pad_r)
        plot_h = max(40.0, h - pad_t - pad_b)

        max_val = max(self._values) if any(v > 0 for v in self._values) else 1000.0
        max_val *= 1.15

        # Yatay kılavuz çizgileri + Y ekseni etiketleri
        grid_pen = QtGui.QPen(QtGui.QColor(t["border_subtle"]), 1.0, QtCore.Qt.PenStyle.DashLine)
        tick_font = QtGui.QFont("Cascadia Mono", 7)
        painter.setFont(tick_font)

        for step in range(4):
            frac = step / 3.0
            y = pad_t + plot_h * (1.0 - frac)
            painter.setPen(grid_pen)
            painter.drawLine(QtCore.QPointF(pad_l, y), QtCore.QPointF(w - pad_r, y))
            painter.setPen(QtGui.QColor(t["text_muted"]))
            tick_txt = _compact_tl(max_val * frac)
            painter.drawText(
                QtCore.QRectF(4, y - 9, pad_l - 10, 18),
                QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter,
                tick_txt,
            )

        # Çubuklar
        n = len(self._labels)
        slot_w = plot_w / max(n, 1)
        bar_w = min(38.0, max(14.0, slot_w * 0.52))
        self._bar_rects = []

        lbl_font = QtGui.QFont("Segoe UI", 8)
        val_font = QtGui.QFont("Cascadia Mono", 7)
        val_font.setBold(True)

        for i, (lbl, val) in enumerate(zip(self._labels, self._values)):
            cx = pad_l + slot_w * (i + 0.5)
            bx = cx - bar_w / 2.0
            bar_h = (val / max_val) * plot_h if max_val > 0 else 0.0
            if val > 0:
                bar_h = max(bar_h, 4.0)
            bar_h *= self._anim_progress
            by = pad_t + plot_h - bar_h
            rect = QtCore.QRectF(bx, by, bar_w, bar_h)
            self._bar_rects.append(rect)

            is_hov = i == self._hover_idx
            is_last = i == (n - 1)
            base_col = QtGui.QColor(t["accent_hover"] if is_hov else (t["accent"] if is_last else t["accent"]))
            if not is_last and not is_hov:
                base_col.setAlpha(185)

            if bar_h > 0:
                r_rad = min(6.0, bar_w / 3.0, bar_h / 2.0)
                path = QtGui.QPainterPath()
                path.moveTo(rect.left(), rect.bottom())
                path.lineTo(rect.left(), rect.top() + r_rad)
                path.quadTo(rect.left(), rect.top(), rect.left() + r_rad, rect.top())
                path.lineTo(rect.right() - r_rad, rect.top())
                path.quadTo(rect.right(), rect.top(), rect.right(), rect.top() + r_rad)
                path.lineTo(rect.right(), rect.bottom())
                path.closeSubpath()

                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.setBrush(base_col)
                painter.drawPath(path)

            if is_hov and val > 0:
                painter.setPen(QtGui.QColor(t["text_primary"]))
                painter.setFont(val_font)
                painter.drawText(
                    QtCore.QRectF(cx - 42, max(2.0, by - 18), 84, 16),
                    QtCore.Qt.AlignmentFlag.AlignCenter,
                    _compact_tl(val),
                )

            painter.setPen(QtGui.QColor(t["text_primary"] if (is_hov or is_last) else t["text_secondary"]))
            f = QtGui.QFont(lbl_font)
            f.setBold(is_hov or is_last)
            painter.setFont(f)
            painter.drawText(
                QtCore.QRectF(cx - slot_w / 2.0, pad_t + plot_h + 6, slot_w, 18),
                QtCore.Qt.AlignmentFlag.AlignCenter,
                lbl,
            )
