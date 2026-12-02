"""
ui/widgets/cards.py - Editoryal Kart, Boş Durum (Empty State) ve Segmentli Anahtar Bileşenleri
"""

from PyQt6 import QtWidgets, QtCore
from ui.icons import get_pixmap, get_icon


class SectionCard(QtWidgets.QFrame):
    """Eski QGroupBox yerine geçen modern 1px kenarlıklı editoryal kart bileşeni."""

    def __init__(self, title: str = "", subtitle: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("sectionCard")

        self._root_layout = QtWidgets.QVBoxLayout(self)
        self._root_layout.setContentsMargins(14, 12, 14, 12)
        self._root_layout.setSpacing(10)

        self.header_right_layout = QtWidgets.QHBoxLayout()
        self.header_right_layout.setSpacing(6)
        self.title_lbl = None
        self.subtitle_lbl = None

        if title or subtitle:
            head_row = QtWidgets.QHBoxLayout()
            head_row.setSpacing(8)
            title_col = QtWidgets.QVBoxLayout()
            title_col.setSpacing(2)

            if title:
                self.title_lbl = QtWidgets.QLabel(title)
                self.title_lbl.setProperty("role", "cardTitle")
                title_col.addWidget(self.title_lbl)

            if subtitle:
                self.subtitle_lbl = QtWidgets.QLabel(subtitle)
                self.subtitle_lbl.setProperty("role", "kpiSub")
                self.subtitle_lbl.setWordWrap(True)
                title_col.addWidget(self.subtitle_lbl)

            head_row.addLayout(title_col, 1)
            head_row.addLayout(self.header_right_layout)
            self._root_layout.addLayout(head_row)

        self.body_layout = QtWidgets.QVBoxLayout()
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(8)
        self._root_layout.addLayout(self.body_layout, 1)

    def addWidget(self, widget, stretch: int = 0):
        self.body_layout.addWidget(widget, stretch)

    def addLayout(self, layout, stretch: int = 0):
        self.body_layout.addLayout(layout, stretch)


class EmptyStateWidget(QtWidgets.QFrame):
    """Tablo veya liste boş olduğunda kullanıcıyı yönlendiren boş durum kartı."""

    def __init__(
        self,
        icon_name: str,
        title: str,
        description: str,
        action_text: str = "",
        on_action=None,
        tokens: dict = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("emptyStateCard")
        self._icon_name = icon_name
        self._tokens = tokens or {"text_muted": "#7A8596"}

        lay = QtWidgets.QVBoxLayout(self)
        lay.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        lay.setContentsMargins(24, 28, 24, 28)
        lay.setSpacing(10)

        self.icon_lbl = QtWidgets.QLabel()
        self.icon_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.icon_lbl)

        self.title_lbl = QtWidgets.QLabel(title)
        self.title_lbl.setProperty("role", "sectionTitle")
        self.title_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.title_lbl)

        self.desc_lbl = QtWidgets.QLabel(description)
        self.desc_lbl.setProperty("role", "kpiSub")
        self.desc_lbl.setWordWrap(True)
        self.desc_lbl.setMaximumWidth(440)
        self.desc_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.desc_lbl)

        self.action_btn = None
        if action_text:
            self.action_btn = QtWidgets.QPushButton(f" {action_text}")
            self.action_btn.setIcon(get_icon("plus", color="#ffffff", size=14))
            self.action_btn.setObjectName("primaryBtn")
            self.action_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            if on_action:
                self.action_btn.clicked.connect(on_action)
            lay.addSpacing(4)
            lay.addWidget(self.action_btn, alignment=QtCore.Qt.AlignmentFlag.AlignCenter)

        self.refresh_theme(self._tokens)

    def set_message(self, title: str = None, description: str = None, action_visible: bool = None):
        if title is not None:
            self.title_lbl.setText(title)
        if description is not None:
            self.desc_lbl.setText(description)
        if action_visible is not None and self.action_btn is not None:
            self.action_btn.setVisible(action_visible)

    def refresh_theme(self, tokens: dict):
        self._tokens = tokens
        self.icon_lbl.setPixmap(get_pixmap(self._icon_name, color=tokens.get("text_muted", "#7A8596"), size=36))


class SegmentedControl(QtWidgets.QFrame):
    """Pürüzsüz çok-seçenekli mod ve filtre anahtarı."""

    selection_changed = QtCore.pyqtSignal(object)

    def __init__(self, items: list, parent=None):
        super().__init__(parent)
        self.setObjectName("segmentedControl")
        self._items = list(items)
        self._buttons = []
        self._current_index = 0

        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(3)

        for idx, (label, data) in enumerate(self._items):
            btn = QtWidgets.QPushButton(str(label).replace("&", "&&"))
            btn.setObjectName("segmentBtn")
            btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            btn.setProperty("active", idx == 0)
            btn.setAutoDefault(False)
            btn.clicked.connect(lambda _, i=idx: self.set_current_index(i, emit=True))
            lay.addWidget(btn, 1)
            self._buttons.append(btn)

    def current_data(self):
        if 0 <= self._current_index < len(self._items):
            return self._items[self._current_index][1]
        return None

    def set_current_index(self, idx: int, emit: bool = False):
        if not (0 <= idx < len(self._items)):
            return
        changed = idx != self._current_index
        self._current_index = idx
        for i, btn in enumerate(self._buttons):
            btn.setProperty("active", i == idx)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if emit and changed:
            self.selection_changed.emit(self.current_data())

    def set_current_data(self, target, emit: bool = False):
        for i, (_, val) in enumerate(self._items):
            if val == target:
                self.set_current_index(i, emit=emit)
                return

    def set_item_label(self, target, label: str):
        for i, (_, val) in enumerate(self._items):
            if val == target:
                self._items[i] = (label, val)
                if i < len(self._buttons):
                    self._buttons[i].setText(str(label).replace("&", "&&"))
                return


class ResponsiveToolbar(QtWidgets.QWidget):
    """Geniş ekranda sol/sağ tek satırda hizalanan, dar ekranda taşmadan alt satıra saran duyarlı araç çubuğu."""

    def __init__(self, h_spacing: int = 8, v_spacing: int = 6, parent=None):
        super().__init__(parent)
        self.setObjectName("responsiveToolbar")
        self._h_spacing = max(0, int(h_spacing))
        self._v_spacing = max(0, int(v_spacing))
        self._left_items: list[QtWidgets.QWidget] = []
        self._right_items: list[QtWidgets.QWidget] = []
        self._last_calc_height = -1

        sp = QtWidgets.QSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)

    def add_left(self, widget: QtWidgets.QWidget):
        self._register_child(widget)
        self._left_items.append(widget)
        self._relayout_now()

    def add_right(self, widget: QtWidgets.QWidget):
        self._register_child(widget)
        self._right_items.append(widget)
        self._relayout_now()

    def _register_child(self, widget: QtWidgets.QWidget):
        widget.setParent(self)
        widget.installEventFilter(self)

    def _sync_fixed_height(self, h: int):
        target_h = max(0, int(h))
        if target_h != self._last_calc_height:
            self._last_calc_height = target_h
            self.setFixedHeight(target_h)
            self.updateGeometry()

    def _relayout_now(self):
        if self.width() > 0:
            new_h = self._do_layout(self.rect(), apply_geo=True)
            self._sync_fixed_height(new_h)
        else:
            sh = self.sizeHint()
            self._sync_fixed_height(sh.height())

    def eventFilter(self, obj, event):
        if obj in self._left_items or obj in self._right_items:
            etype = event.type()
            if etype in (
                QtCore.QEvent.Type.Show,
                QtCore.QEvent.Type.Hide,
                QtCore.QEvent.Type.LayoutRequest,
            ):
                self._relayout_now()
        return super().eventFilter(obj, event)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QtCore.QRect(0, 0, max(1, int(width)), 0), apply_geo=False)

    def sizeHint(self) -> QtCore.QSize:
        vis_l = [w for w in self._left_items if not w.isHidden()]
        vis_r = [w for w in self._right_items if not w.isHidden()]
        total_w = 0
        max_h = 0
        all_items = vis_l + vis_r
        for idx, w in enumerate(all_items):
            sz = self._natural_size(w)
            total_w += sz.width()
            max_h = max(max_h, sz.height())
            if idx > 0:
                total_w += self._h_spacing
        if vis_l and vis_r:
            total_w += self._h_spacing
        h = self.heightForWidth(self.width()) if self.width() > 0 else max_h
        return QtCore.QSize(total_w, h)

    def minimumSizeHint(self) -> QtCore.QSize:
        vis = [w for w in (self._left_items + self._right_items) if not w.isHidden()]
        if not vis:
            return QtCore.QSize(60, 0)
        max_item_w = max(self._natural_size(w).width() for w in vis)
        h = self.heightForWidth(self.width()) if self.width() > 0 else max(self._natural_size(w).height() for w in vis)
        return QtCore.QSize(min(max_item_w, 260), h)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        new_h = self._do_layout(self.rect(), apply_geo=True)
        self._sync_fixed_height(new_h)

    @staticmethod
    def _natural_size(w: QtWidgets.QWidget) -> QtCore.QSize:
        sh = w.sizeHint()
        msh = w.minimumSizeHint()
        nw = max(w.minimumWidth(), sh.width(), msh.width())
        max_w = w.maximumWidth()
        if max_w < 16777215:
            nw = min(nw, max_w)
        nh = max(w.minimumHeight(), sh.height(), msh.height())
        max_h = w.maximumHeight()
        if max_h < 16777215:
            nh = min(nh, max_h)
        return QtCore.QSize(max(1, nw), max(1, nh))

    def _place_row(self, placements: list[tuple[QtWidgets.QWidget, int, int, int]], y: int, row_h: int):
        for w, x, iw, ih in placements:
            iy = y + max(0, (row_h - ih) // 2)
            w.setGeometry(x, iy, iw, ih)

    def _do_layout(self, rect: QtCore.QRect, apply_geo: bool) -> int:
        vis_l = [w for w in self._left_items if not w.isHidden()]
        vis_r = [w for w in self._right_items if not w.isHidden()]
        if not vis_l and not vis_r:
            return 0

        avail_w = max(1, rect.width())
        hs = self._h_spacing
        vs = self._v_spacing

        l_sizes = [(w, self._natural_size(w)) for w in vis_l]
        r_sizes = [(w, self._natural_size(w)) for w in vis_r]

        l_total = sum(sz.width() for _, sz in l_sizes) + hs * max(0, len(l_sizes) - 1)
        r_total = sum(sz.width() for _, sz in r_sizes) + hs * max(0, len(r_sizes) - 1)
        gap = hs * 2 if (l_sizes and r_sizes) else 0

        # Geniş görünüm: tüm elemanlar tek satıra sığıyorsa sol/sağ yaslı yerleştir
        if l_total + r_total + gap <= avail_w:
            row_h = max(sz.height() for _, sz in (l_sizes + r_sizes))
            if apply_geo:
                extra = avail_w - (l_total + r_total + gap)
                # Sağ grupta genişleyebilen QLineEdit varsa kalan alandan pay ver
                r_widths = []
                for w, sz in r_sizes:
                    iw = sz.width()
                    if isinstance(w, QtWidgets.QLineEdit) and w.maximumWidth() > iw and extra > 0:
                        grow = min(extra, w.maximumWidth() - iw)
                        iw += grow
                        extra -= grow
                    r_widths.append((w, iw, sz.height()))

                cx = rect.x()
                for w, sz in l_sizes:
                    ih = sz.height()
                    w.setGeometry(cx, rect.y() + max(0, (row_h - ih) // 2), sz.width(), ih)
                    cx += sz.width() + hs

                rx = rect.x() + avail_w
                for w, iw, ih in reversed(r_widths):
                    rx -= iw
                    w.setGeometry(rx, rect.y() + max(0, (row_h - ih) // 2), iw, ih)
                    rx -= hs
            return row_h

        # Dar görünüm: satırlara sar
        y = rect.y()
        cur_x = rect.x()
        row_h = 0
        last_row_end_x = rect.x()
        row_placements: list[tuple[QtWidgets.QWidget, int, int, int]] = []

        for w, sz in l_sizes:
            iw = min(sz.width(), avail_w)
            ih = sz.height()
            if cur_x > rect.x() and (cur_x - rect.x()) + iw > avail_w:
                if apply_geo:
                    self._place_row(row_placements, y, row_h)
                y += row_h + vs
                cur_x = rect.x()
                row_h = 0
                row_placements = []
            row_placements.append((w, cur_x, iw, ih))
            last_row_end_x = cur_x + iw
            cur_x += iw + hs
            row_h = max(row_h, ih)

        if r_sizes:
            fits_same_row = bool(l_sizes) and ((last_row_end_x - rect.x()) + hs + r_total <= avail_w)
            if fits_same_row:
                combined_h = max(row_h, max(sz.height() for _, sz in r_sizes))
                if apply_geo:
                    self._place_row(row_placements, y, combined_h)
                    rx = rect.x() + avail_w
                    for w, sz in reversed(r_sizes):
                        iw = min(sz.width(), avail_w)
                        rx -= iw
                        w.setGeometry(rx, y + max(0, (combined_h - sz.height()) // 2), iw, sz.height())
                        rx -= hs
                y += combined_h
            else:
                if l_sizes and row_placements:
                    if apply_geo:
                        self._place_row(row_placements, y, row_h)
                    y += row_h + vs

                # Sağ grubu satırlara sar / son satırda sağa yasla
                r_cur_x = rect.x()
                r_row_h = 0
                r_row_items: list[tuple[QtWidgets.QWidget, int, int]] = []
                for w, sz in r_sizes:
                    iw = min(sz.width(), avail_w)
                    ih = sz.height()
                    if r_cur_x > rect.x() and (r_cur_x - rect.x()) + iw > avail_w:
                        if apply_geo:
                            self._flush_right_wrapped_row(r_row_items, rect.x(), avail_w, y, r_row_h, hs)
                        y += r_row_h + vs
                        r_cur_x = rect.x()
                        r_row_h = 0
                        r_row_items = []
                    r_row_items.append((w, iw, ih))
                    r_cur_x += iw + hs
                    r_row_h = max(r_row_h, ih)
                if r_row_items:
                    if apply_geo:
                        self._flush_right_wrapped_row(r_row_items, rect.x(), avail_w, y, r_row_h, hs)
                    y += r_row_h
        else:
            if row_placements:
                if apply_geo:
                    self._place_row(row_placements, y, row_h)
                y += row_h

        return max(0, y - rect.y())

    @staticmethod
    def _flush_right_wrapped_row(
        items: list[tuple[QtWidgets.QWidget, int, int]],
        start_x: int,
        avail_w: int,
        y: int,
        row_h: int,
        hs: int,
    ):
        used_w = sum(iw for _, iw, _ in items) + hs * max(0, len(items) - 1)
        extra = max(0, avail_w - used_w)
        adjusted = []
        for w, iw, ih in items:
            if isinstance(w, QtWidgets.QLineEdit) and w.maximumWidth() > iw and extra > 0:
                grow = min(extra, w.maximumWidth() - iw)
                iw += grow
                extra -= grow
            adjusted.append((w, iw, ih))
        rx = start_x + avail_w
        for w, iw, ih in reversed(adjusted):
            rx -= iw
            w.setGeometry(rx, y + max(0, (row_h - ih) // 2), iw, ih)
            rx -= hs
