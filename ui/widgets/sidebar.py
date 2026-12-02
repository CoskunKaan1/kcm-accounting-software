"""
ui/widgets/sidebar.py - Swiss Ledger Sol Dikey Navigasyon Kenar Çubuğu
"""

from PyQt6 import QtWidgets, QtCore
from ui.icons import get_icon, get_pixmap
from ui.widgets.animations import is_animation_enabled


class SidebarNav(QtWidgets.QFrame):
    """Daraltılabilir koyu arduvaz navigasyon çubuğu (228px ↔ 64px)."""

    page_selected = QtCore.pyqtSignal(int)
    theme_toggle_requested = QtCore.pyqtSignal()
    collapse_changed = QtCore.pyqtSignal(bool)

    NAV_SECTIONS = [
        ("OPERASYON", [
            (0, "Genel Bakış", "home"),
            (1, "Müşteriler", "users"),
            (2, "Poliçeler & İşlemler", "file_text"),
        ]),
        ("TAKİP", [
            (3, "Vadesi Yaklaşanlar", "clock"),
            (4, "Dış Poliçeler", "folder"),
        ]),
        ("ANALİZ & SİSTEM", [
            (5, "Üretim Raporu", "chart"),
            (6, "Ayarlar", "settings"),
        ]),
    ]

    def __init__(self, tokens: dict, is_dark: bool = False, collapsed: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebarFrame")
        self.tokens = tokens
        self.is_dark = is_dark
        self.collapsed = collapsed
        self.active_index = 0
        self._nav_buttons = {}
        self._nav_meta = {}
        self._group_labels = []
        self._badges = {}
        self._badge_counts = {}
        self._width_anim = None

        self.setFixedWidth(64 if self.collapsed else 228)

        root_lay = QtWidgets.QVBoxLayout(self)
        root_lay.setContentsMargins(10, 14, 10, 12)
        root_lay.setSpacing(6)

        # Üst Marka Alanı
        brand_row = QtWidgets.QHBoxLayout()
        brand_row.setContentsMargins(4, 2, 4, 8)
        brand_row.setSpacing(10)

        self.brand_icon_lbl = QtWidgets.QLabel()
        self.brand_icon_lbl.setFixedSize(26, 26)
        self.brand_icon_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        brand_row.addWidget(self.brand_icon_lbl)

        self.brand_text_widget = QtWidgets.QWidget()
        self.brand_text_widget.setObjectName("sidebarContainer")
        b_col = QtWidgets.QVBoxLayout(self.brand_text_widget)
        b_col.setContentsMargins(0, 0, 0, 0)
        b_col.setSpacing(1)

        self.brand_title_lbl = QtWidgets.QLabel("KCM SİGORTA")
        self.brand_title_lbl.setObjectName("sidebarBrandTitle")
        self.brand_sub_lbl = QtWidgets.QLabel("ACENTE YÖNETİMİ")
        self.brand_sub_lbl.setObjectName("sidebarBrandSub")
        b_col.addWidget(self.brand_title_lbl)
        b_col.addWidget(self.brand_sub_lbl)
        brand_row.addWidget(self.brand_text_widget, 1)
        root_lay.addLayout(brand_row)

        # Navigasyon Bölümleri
        for group_title, items in self.NAV_SECTIONS:
            g_lbl = QtWidgets.QLabel(group_title)
            g_lbl.setObjectName("sidebarGroupLabel")
            root_lay.addWidget(g_lbl)
            self._group_labels.append(g_lbl)

            for idx, title, icon_name in items:
                btn = QtWidgets.QPushButton(f"  {title.replace('&', '&&')}")
                btn.setObjectName("sidebarNavBtn")
                btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
                btn.setToolTip(title)
                btn.setProperty("active", idx == self.active_index)
                btn.clicked.connect(lambda _, i=idx: self._on_nav_clicked(i))

                if idx == 3:
                    btn_lay = QtWidgets.QHBoxLayout(btn)
                    btn_lay.setContentsMargins(0, 0, 8, 0)
                    btn_lay.setSpacing(0)
                    btn_lay.addStretch()
                    badge = QtWidgets.QLabel("0")
                    badge.setObjectName("sidebarBadge")
                    badge.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                    badge.setVisible(False)
                    btn_lay.addWidget(badge)
                    self._badges[idx] = badge
                    self._badge_counts[idx] = (0, False)

                root_lay.addWidget(btn)
                self._nav_buttons[idx] = btn
                self._nav_meta[idx] = (title, icon_name)

        root_lay.addStretch()

        # Alt Kontroller (Tema & Kenar Çubuğu Daraltma)
        self.theme_btn = QtWidgets.QPushButton(" Aydınlık Mod" if self.is_dark else " Karanlık Mod")
        self.theme_btn.setObjectName("sidebarFooterBtn")
        self.theme_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.theme_btn.setToolTip("Temayı Değiştir (Ctrl+T)")
        self.theme_btn.clicked.connect(self.theme_toggle_requested.emit)
        root_lay.addWidget(self.theme_btn)

        self.collapse_btn = QtWidgets.QPushButton(" Menüyü Daralt")
        self.collapse_btn.setObjectName("sidebarFooterBtn")
        self.collapse_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.collapse_btn.setToolTip("Kenar Çubuğunu Daralt / Genişlet (Ctrl+\\)")
        self.collapse_btn.clicked.connect(self.toggle_collapsed)
        root_lay.addWidget(self.collapse_btn)

        self._apply_collapsed_state()
        self.refresh_theme(self.tokens, self.is_dark)

    def _on_nav_clicked(self, idx: int):
        self.set_active_index(idx)
        self.page_selected.emit(idx)

    def set_active_index(self, idx: int):
        self.active_index = idx
        for b_idx, btn in self._nav_buttons.items():
            is_act = b_idx == idx
            btn.setProperty("active", is_act)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self._refresh_icons()

    def set_agency_name(self, name: str):
        clean = (name or "KCM Sigorta").strip().upper()
        self.brand_title_lbl.setText(clean)
        self.brand_title_lbl.setToolTip(clean)

    def set_badge_count(self, idx: int, count: int, urgent: bool = False):
        self._badge_counts[idx] = (count, urgent)
        badge = self._badges.get(idx)
        if not badge:
            return
        badge.setText(str(count))
        badge.setProperty("urgent", urgent)
        badge.style().unpolish(badge)
        badge.style().polish(badge)
        badge.setVisible(count > 0 and not self.collapsed)

        btn = self._nav_buttons.get(idx)
        if btn and idx in self._nav_meta:
            title = self._nav_meta[idx][0]
            btn.setToolTip(f"{title} ({count})" if count > 0 else title)

    def toggle_collapsed(self):
        self.set_collapsed(not self.collapsed)

    def set_collapsed(self, collapsed: bool):
        self.collapsed = bool(collapsed)
        target_w = 64 if self.collapsed else 228

        if self._width_anim is not None:
            try:
                if self._width_anim.state() == QtCore.QAbstractAnimation.State.Running:
                    self._width_anim.stop()
            except RuntimeError:
                pass

        if not is_animation_enabled(self):
            self.setFixedWidth(target_w)
            self._apply_collapsed_state()
            self._refresh_icons()
        else:
            if self.collapsed:
                self._apply_collapsed_state()
                self._refresh_icons()
            anim = QtCore.QVariantAnimation(self)
            anim.setDuration(210)
            anim.setStartValue(int(self.width()))
            anim.setEndValue(int(target_w))
            anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
            anim.valueChanged.connect(lambda v: self.setFixedWidth(int(v)))
            if not self.collapsed:
                def _on_expanded():
                    self._apply_collapsed_state()
                    self._refresh_icons()
                anim.finished.connect(_on_expanded)
            self._width_anim = anim
            anim.start()

        self.collapse_changed.emit(self.collapsed)

    def _apply_collapsed_state(self):
        self.brand_text_widget.setVisible(not self.collapsed)
        for lbl in self._group_labels:
            lbl.setVisible(not self.collapsed)
        for idx, btn in self._nav_buttons.items():
            title, _ = self._nav_meta[idx]
            btn.setText("" if self.collapsed else f"  {title.replace('&', '&&')}")
            badge = self._badges.get(idx)
            if badge:
                cnt, _ = self._badge_counts.get(idx, (0, False))
                badge.setVisible(cnt > 0 and not self.collapsed)
        if self.collapsed:
            self.theme_btn.setText("")
            self.collapse_btn.setText("")
        else:
            self.theme_btn.setText(" Aydınlık Mod" if self.is_dark else " Karanlık Mod")
            self.collapse_btn.setText(" Menüyü Daralt")

    def refresh_theme(self, tokens: dict, is_dark: bool):
        self.tokens = tokens
        self.is_dark = is_dark
        if not self.collapsed:
            self.theme_btn.setText(" Aydınlık Mod" if self.is_dark else " Karanlık Mod")
        self._refresh_icons()

    def _refresh_icons(self):
        t = self.tokens
        self.brand_icon_lbl.setPixmap(get_pixmap("shield", color=t["sidebar_accent"], size=24))
        for idx, btn in self._nav_buttons.items():
            _, icon_name = self._nav_meta[idx]
            col = t["sidebar_active_text"] if idx == self.active_index else t["sidebar_muted"]
            btn.setIcon(get_icon(icon_name, color=col, size=17))
            btn.setIconSize(QtCore.QSize(17, 17))
        self.theme_btn.setIcon(get_icon("sun" if self.is_dark else "moon", color=t["accent_amber"], size=15))
        self.collapse_btn.setIcon(
            get_icon("chevron_right" if self.collapsed else "panel_left", color=t["sidebar_muted"], size=15)
        )
