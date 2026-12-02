"""
ui/styles.py - Swiss Ledger v2.0 Token Tabanlı Tekil QSS Üreticisi
Tüm arayüz, sol kenar çubuğu, editoryal kartlar, segment anahtarlar ve toast
bildirimleri satır içi setStyleSheet kullanmadan tek noktadan biçimlendirilir.
"""

from ui.theme import DARK_TOKENS, LIGHT_TOKENS, FONT_SANS, FONT_DISPLAY, FONT_MONO


def build_qss(t: dict) -> str:
    return f"""
/* ── Temel Zemin ve Tipografi ── */
QWidget {{
    background-color: {t['bg_canvas']};
    color: {t['text_primary']};
    font-family: {FONT_SANS};
    font-size: 9.5pt;
}}
QLabel {{
    background-color: transparent;
}}
QScrollArea, QScrollArea#borderlessScroll {{
    background-color: transparent;
    border: none;
}}
QWidget#actionCell, QWidget#transparentContainer, QWidget#scrollContent, QWidget#cardBody, QWidget#responsiveToolbar {{
    background-color: transparent;
    border: none;
}}

/* ── Tipografik Ölçek Hiyerarşisi ── */
QLabel#brandTitle {{
    font-family: {FONT_DISPLAY};
    font-size: 13pt;
    font-weight: 800;
    color: {t['accent']};
    letter-spacing: 0.4px;
}}
QLabel#brandSubtitle {{
    font-size: 8pt;
    font-weight: 600;
    color: {t['text_muted']};
    letter-spacing: 0.8px;
}}
QLabel[role="pageTitle"] {{
    font-family: {FONT_DISPLAY};
    font-size: 14.5pt;
    font-weight: 800;
    color: {t['text_primary']};
    letter-spacing: -0.2px;
}}
QLabel[role="heroValue"] {{
    font-family: {FONT_MONO};
    font-size: 22pt;
    font-weight: 800;
    color: {t['text_primary']};
    letter-spacing: -0.4px;
}}
QLabel[role="detailName"] {{
    font-family: {FONT_DISPLAY};
    font-size: 13pt;
    font-weight: 800;
    color: {t['text_primary']};
}}
QLabel[role="cardTitle"], QLabel[role="sectionTitle"] {{
    font-family: {FONT_DISPLAY};
    font-size: 10.5pt;
    font-weight: 700;
    color: {t['text_primary']};
}}
QLabel[role="sectionTitleDanger"] {{
    font-family: {FONT_DISPLAY};
    font-size: 10.5pt;
    font-weight: 700;
    color: {t['danger']};
}}
QLabel[role="kpiTitle"] {{
    font-size: 7.8pt;
    font-weight: 700;
    color: {t['text_secondary']};
    letter-spacing: 0.85px;
}}
QLabel[role="kpiValue"] {{
    font-family: {FONT_MONO};
    font-size: 16.5pt;
    font-weight: 800;
    color: {t['text_primary']};
}}
QLabel[role="kpiValue"][tone="accent"] {{
    color: {t['accent']};
}}
QLabel[role="kpiValue"][tone="success"] {{
    color: {t['success']};
}}
QLabel[role="kpiValue"][tone="danger"] {{
    color: {t['danger']};
}}
QLabel[role="kpiValue"][tone="warning"] {{
    color: {t['accent_amber']};
}}
QLabel[role="kpiSub"] {{
    font-size: 8.2pt;
    color: {t['text_muted']};
}}
QLabel[role="mutedLabel"] {{
    font-size: 8.5pt;
    font-weight: 600;
    color: {t['text_secondary']};
}}
QLabel[role="monoValue"] {{
    font-family: {FONT_MONO};
    font-size: 9pt;
    font-weight: 600;
    color: {t['text_primary']};
}}
QLabel[role="plateTag"] {{
    font-family: {FONT_MONO};
    font-size: 9pt;
    font-weight: 700;
    color: {t['accent']};
    background-color: {t['accent_soft']};
    border: 1px solid {t['border']};
    border-radius: 5px;
    padding: 2px 7px;
}}
QLabel[role="infoBannerText"] {{
    font-size: 9pt;
    font-weight: 600;
    color: {t['accent']};
}}
QLabel[role="infoBannerDanger"] {{
    font-size: 9pt;
    font-weight: 700;
    color: {t['danger']};
}}

/* ── Swiss Ledger Sol Dikey Kenar Çubuğu ── */
QFrame#sidebarFrame {{
    background-color: {t['sidebar_bg']};
    border-right: 1px solid {t['sidebar_border']};
}}
QWidget#sidebarContainer {{
    background-color: transparent;
    border: none;
}}
QLabel#sidebarBrandTitle {{
    font-family: {FONT_DISPLAY};
    font-size: 11.5pt;
    font-weight: 800;
    color: {t['sidebar_text']};
    letter-spacing: 0.4px;
}}
QLabel#sidebarBrandSub {{
    font-size: 7.4pt;
    font-weight: 700;
    color: {t['sidebar_muted']};
    letter-spacing: 1.0px;
}}
QLabel#sidebarGroupLabel {{
    font-size: 7.4pt;
    font-weight: 700;
    color: {t['sidebar_muted']};
    letter-spacing: 1.1px;
    padding: 8px 10px 3px 10px;
}}
QPushButton#sidebarNavBtn {{
    background-color: transparent;
    color: {t['sidebar_muted']};
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 8px 11px;
    font-size: 9.2pt;
    font-weight: 600;
    text-align: left;
    min-height: 22px;
}}
QPushButton#sidebarNavBtn:hover {{
    background-color: {t['sidebar_hover']};
    color: {t['sidebar_text']};
}}
QPushButton#sidebarNavBtn[active="true"] {{
    background-color: {t['sidebar_active_bg']};
    color: {t['sidebar_active_text']};
    border-left: 3px solid {t['sidebar_accent']};
    font-weight: 700;
}}
QPushButton#sidebarFooterBtn {{
    background-color: {t['sidebar_surface']};
    color: {t['sidebar_text']};
    border: 1px solid {t['sidebar_border']};
    border-radius: 7px;
    padding: 7px 10px;
    font-size: 8.6pt;
    font-weight: 600;
    text-align: left;
    min-height: 20px;
}}
QPushButton#sidebarFooterBtn:hover {{
    background-color: {t['sidebar_hover']};
    border-color: {t['sidebar_accent']};
}}
QLabel#sidebarBadge {{
    background-color: {t['sidebar_accent']};
    color: #ffffff;
    border-radius: 8px;
    padding: 1px 6px;
    font-family: {FONT_MONO};
    font-size: 7.8pt;
    font-weight: 800;
}}
QLabel#sidebarBadge[urgent="true"] {{
    background-color: {t['danger']};
    color: #ffffff;
}}

/* ── İnce Üst Komut & Canlı TCMB Kur Şeridi ── */
QFrame#topCommandBar {{
    background-color: {t['bg_surface']};
    border: 1px solid {t['border']};
    border-radius: 10px;
}}
QPushButton#tcmbTickerChip {{
    background-color: {t['bg_elevated']};
    color: {t['text_primary']};
    border: 1px solid {t['border']};
    border-radius: 6px;
    padding: 4px 10px;
    font-family: {FONT_MONO};
    font-size: 8.3pt;
    font-weight: 700;
    min-height: 18px;
}}
QPushButton#tcmbTickerChip:hover {{
    background-color: {t['accent_soft']};
    color: {t['accent']};
    border-color: {t['accent']};
}}
QPushButton#searchCommandBarBtn {{
    background-color: {t['bg_elevated']};
    color: {t['text_secondary']};
    border: 1px solid {t['border']};
    border-radius: 7px;
    padding: 5px 10px;
    font-size: 8.8pt;
    font-weight: 600;
    text-align: left;
    min-width: 145px;
    min-height: 20px;
}}
QPushButton#searchCommandBarBtn:hover {{
    background-color: {t['bg_hover']};
    border-color: {t['accent']};
    color: {t['text_primary']};
}}

/* ── Durum Rozetleri (Badges) ── */
QLabel[badgeTone="danger"] {{
    background-color: {t['danger_soft']};
    color: {t['danger']};
    border: 1px solid {t['danger']};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 8pt;
    font-weight: 700;
}}
QLabel[badgeTone="warning"] {{
    background-color: {t['accent_amber_soft']};
    color: {t['accent_amber']};
    border: 1px solid {t['accent_amber']};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 8pt;
    font-weight: 700;
}}
QLabel[badgeTone="info"] {{
    background-color: {t['accent_soft']};
    color: {t['accent']};
    border: 1px solid {t['accent']};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 8pt;
    font-weight: 700;
}}
QLabel[badgeTone="success"] {{
    background-color: {t['success_soft']};
    color: {t['success']};
    border: 1px solid {t['success']};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 8pt;
    font-weight: 700;
}}

/* ── Form Girdileri ── */
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox,
QDateEdit, QDateTimeEdit, QDoubleSpinBox {{
    background-color: {t['bg_surface']};
    border: 1px solid {t['border']};
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 9.5pt;
    color: {t['text_primary']};
}}
QDoubleSpinBox {{
    font-family: {FONT_MONO};
    font-weight: 600;
}}
QDateEdit, QDateTimeEdit {{
    padding-right: 18px;
    min-width: 100px;
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus,
QComboBox:focus, QSpinBox:focus, QDateEdit:focus,
QDateTimeEdit:focus, QDoubleSpinBox:focus {{
    border: 1.5px solid {t['accent']};
    background-color: {t['bg_surface']};
}}
QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled, QDoubleSpinBox:disabled {{
    background-color: {t['bg_elevated']};
    color: {t['text_muted']};
}}
QLineEdit[scanned="true"], QTextEdit[scanned="true"], QPlainTextEdit[scanned="true"],
QComboBox[scanned="true"], QDoubleSpinBox[scanned="true"] {{
    border: 1.5px solid {t['success']};
    background-color: {t['success_soft']};
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
}}
QComboBox QAbstractItemView {{
    background-color: {t['bg_surface']};
    color: {t['text_primary']};
    selection-background-color: {t['accent']};
    selection-color: #ffffff;
    border: 1px solid {t['border']};
    border-radius: 6px;
    padding: 4px;
}}

/* ── Segmentli Mod Anahtarı ── */
QFrame#segmentedControl {{
    background-color: {t['bg_elevated']};
    border: 1px solid {t['border']};
    border-radius: 8px;
}}
QPushButton#segmentBtn {{
    background-color: transparent;
    color: {t['text_secondary']};
    border: none;
    border-radius: 6px;
    padding: 5px 8px;
    font-size: 8.5pt;
    font-weight: 600;
    min-width: 0px;
    min-height: 18px;
}}
QPushButton#segmentBtn:hover {{
    color: {t['text_primary']};
    background-color: {t['bg_hover']};
}}
QPushButton#segmentBtn[active="true"] {{
    background-color: {t['bg_surface']};
    color: {t['accent']};
    border: 1px solid {t['border']};
    font-weight: 700;
}}

/* ── Buton Hiyerarşisi ── */
QPushButton {{
    background-color: {t['bg_surface']};
    color: {t['text_primary']};
    border: 1px solid {t['border']};
    border-radius: 6px;
    padding: 6px 12px;
    font-size: 9pt;
    font-weight: 600;
    min-width: 0px;
    min-height: 20px;
}}
QPushButton:hover {{
    background-color: {t['bg_hover']};
    border-color: {t['border_strong']};
}}
QPushButton:pressed {{
    background-color: {t['bg_elevated']};
}}
QPushButton:disabled {{
    background-color: {t['bg_elevated']};
    color: {t['text_muted']};
    border-color: {t['border_subtle']};
}}
QPushButton#primaryBtn {{
    background-color: {t['accent']};
    color: #ffffff;
    border: 1px solid {t['accent']};
    font-weight: 700;
    padding: 6px 15px;
}}
QPushButton#primaryBtn:hover {{
    background-color: {t['accent_hover']};
    border-color: {t['accent_hover']};
}}
QPushButton#successBtn {{
    background-color: {t['success']};
    color: #ffffff;
    border: 1px solid {t['success']};
    font-weight: 700;
    padding: 6px 15px;
}}
QPushButton#successBtn:hover {{
    background-color: {t['success_hover']};
    border-color: {t['success_hover']};
}}
QPushButton#dangerBtn {{
    background-color: {t['danger']};
    color: #ffffff;
    border: 1px solid {t['danger']};
    font-weight: 700;
    padding: 6px 15px;
}}
QPushButton#dangerBtn:hover {{
    background-color: {t['danger_hover']};
    border-color: {t['danger_hover']};
}}
QPushButton#whatsappBtn {{
    background-color: {t['whatsapp']};
    color: #ffffff;
    border: 1px solid {t['whatsapp']};
    font-weight: 700;
    padding: 6px 14px;
}}
QPushButton#whatsappBtn:hover {{
    background-color: {t['whatsapp_hover']};
}}
QPushButton#filterActiveBtn {{
    background-color: {t['accent_soft']};
    color: {t['accent']};
    border: 1.5px solid {t['accent']};
    font-weight: 700;
}}
QPushButton#pillBtn, QPushButton#themeToggleBtn, QPushButton#notifBtn {{
    background-color: {t['bg_surface']};
    border: 1px solid {t['border']};
    border-radius: 15px;
    padding: 5px 13px;
    font-size: 8.8pt;
    font-weight: 600;
    color: {t['text_primary']};
}}
QPushButton#pillBtn:hover, QPushButton#themeToggleBtn:hover, QPushButton#notifBtn:hover {{
    background-color: {t['bg_hover']};
    border-color: {t['accent']};
}}
QPushButton#notifBtn[alertState="overdue"] {{
    background-color: {t['danger_soft']};
    color: {t['danger']};
    border: 1.5px solid {t['danger']};
    font-weight: 700;
}}
QPushButton#notifBtn[alertState="upcoming"] {{
    background-color: {t['accent_soft']};
    color: {t['accent']};
    border: 1.5px solid {t['accent']};
    font-weight: 700;
}}
QPushButton#ghostLinkBtn {{
    background: transparent;
    border: 1px solid transparent;
    color: {t['accent']};
    font-size: 8.5pt;
    font-weight: 700;
    padding: 2px 8px;
}}
QPushButton#ghostLinkBtn:hover {{
    background-color: {t['accent_soft']};
    border-color: {t['accent']};
    border-radius: 5px;
}}

/* ── Tablo İçi Rafine Ghost-Pill Butonlar ── */
QPushButton#tableEditBtn {{
    background-color: {t['bg_surface']};
    color: {t['accent']};
    border: 1px solid {t['border']};
    border-radius: 5px;
    padding: 2px 7px;
    font-size: 8.1pt;
    font-weight: 600;
    min-width: 0px;
    min-height: 20px;
    max-height: 24px;
}}
QPushButton#tableEditBtn:hover {{
    background-color: {t['accent']};
    color: #ffffff;
    border-color: {t['accent']};
}}
QPushButton#tableDelBtn {{
    background-color: {t['bg_surface']};
    color: {t['danger']};
    border: 1px solid {t['border']};
    border-radius: 5px;
    padding: 2px 7px;
    font-size: 8.1pt;
    font-weight: 600;
    min-width: 0px;
    min-height: 20px;
    max-height: 24px;
}}
QPushButton#tableDelBtn:hover {{
    background-color: {t['danger']};
    color: #ffffff;
    border-color: {t['danger']};
}}
QPushButton#tableWaBtn {{
    background-color: {t['success_soft']};
    color: {t['whatsapp']};
    border: 1px solid {t['whatsapp']};
    border-radius: 5px;
    padding: 2px 7px;
    font-size: 8.1pt;
    font-weight: 700;
    min-width: 0px;
    min-height: 20px;
    max-height: 24px;
}}
QPushButton#tableWaBtn:hover {{
    background-color: {t['whatsapp']};
    color: #ffffff;
}}
QPushButton#tableRenewBtn {{
    background-color: {t['accent_soft']};
    color: {t['accent']};
    border: 1px solid {t['accent']};
    border-radius: 5px;
    padding: 2px 7px;
    font-size: 8.1pt;
    font-weight: 700;
    min-width: 0px;
    min-height: 20px;
    max-height: 24px;
}}
QPushButton#tableRenewBtn:hover {{
    background-color: {t['accent']};
    color: #ffffff;
}}
QPushButton#tableEditBtn[iconOnly="true"],
QPushButton#tableDelBtn[iconOnly="true"],
QPushButton#tableWaBtn[iconOnly="true"],
QPushButton#tableRenewBtn[iconOnly="true"] {{
    padding: 2px 5px;
    min-width: 22px;
}}
QPushButton#tableSuccessBtn {{
    background-color: {t['success']};
    color: #ffffff;
    border: 1px solid {t['success']};
    border-radius: 5px;
    padding: 2px 8px;
    font-size: 8.1pt;
    font-weight: 700;
    min-width: 0px;
    min-height: 20px;
    max-height: 24px;
}}
QPushButton#tableSuccessBtn:hover {{
    background-color: {t['success_hover']};
    border-color: {t['success_hover']};
}}

/* ── Kartlar & Konteynerler ── */
QFrame#topHeaderFrame, QFrame#sectionCard, QFrame#emptyStateCard {{
    background-color: {t['bg_surface']};
    border: 1px solid {t['border']};
    border-radius: 10px;
}}
QFrame#heroCard {{
    background-color: {t['bg_surface']};
    border: 1px solid {t['border']};
    border-left: 4px solid {t['accent']};
    border-radius: 10px;
}}
QFrame#statCard {{
    background-color: {t['bg_surface']};
    border: 1px solid {t['border']};
    border-radius: 9px;
}}
QFrame#dropZoneCard {{
    background-color: {t['accent_soft']};
    border: 1.5px dashed {t['accent']};
    border-radius: 8px;
}}
QFrame#kpiCard {{
    background-color: {t['bg_surface']};
    border: 1px solid {t['border']};
    border-top: 3px solid {t['accent']};
    border-radius: 9px;
}}
QFrame#kpiCard[tone="danger"] {{
    border-top: 3px solid {t['danger']};
}}
QFrame#kpiCard[tone="success"] {{
    border-top: 3px solid {t['success']};
}}
QFrame#kpiCard[tone="warning"] {{
    border-top: 3px solid {t['accent_amber']};
}}
QFrame#kpiCard:hover {{
    border-color: {t['accent']};
    background-color: {t['bg_subtle']};
}}
QFrame#customerDetailCard {{
    background-color: {t['bg_surface']};
    border: 1px solid {t['border']};
    border-radius: 10px;
}}
QFrame#batchActionBar {{
    background-color: {t['bg_surface']};
    border: 1.5px solid {t['accent']};
    border-radius: 12px;
}}

/* ── Toast Bildirimleri (Merkezi Token QSS) ── */
QFrame#toastFrame {{
    background-color: {t['bg_surface']};
    border: 1px solid {t['border']};
    border-left: 4px solid {t['accent']};
    border-radius: 8px;
}}
QFrame#toastFrame[toastTone="success"] {{
    border-left: 4px solid {t['success']};
}}
QFrame#toastFrame[toastTone="warning"] {{
    border-left: 4px solid {t['accent_amber']};
}}
QFrame#toastFrame[toastTone="error"] {{
    border-left: 4px solid {t['danger']};
}}
QLabel#toastMsgLabel {{
    color: {t['text_primary']};
    font-size: 9pt;
    font-weight: 600;
}}
QPushButton#toastUndoBtn {{
    background-color: {t['accent_soft']};
    color: {t['accent']};
    border: 1px solid {t['accent']};
    border-radius: 5px;
    font-weight: 700;
    font-size: 8.5pt;
    padding: 3px 9px;
}}
QPushButton#toastUndoBtn[toastTone="success"] {{
    background-color: {t['success_soft']};
    color: {t['success']};
    border-color: {t['success']};
}}
QPushButton#toastUndoBtn[toastTone="warning"] {{
    background-color: {t['accent_amber_soft']};
    color: {t['accent_amber']};
    border-color: {t['accent_amber']};
}}
QPushButton#toastUndoBtn[toastTone="error"] {{
    background-color: {t['danger_soft']};
    color: {t['danger']};
    border-color: {t['danger']};
}}
QPushButton#toastUndoBtn:hover {{
    background-color: {t['accent']};
    color: #ffffff;
}}
QPushButton#toastCloseBtn {{
    background: transparent;
    border: none;
    padding: 2px;
    min-height: 16px;
}}
QPushButton#toastCloseBtn:hover {{
    background-color: {t['bg_hover']};
    border-radius: 4px;
}}

/* ── Tablolar ── */
QTableWidget {{
    background-color: {t['bg_surface']};
    alternate-background-color: {t['bg_subtle']};
    gridline-color: {t['border_subtle']};
    border: 1px solid {t['border']};
    border-radius: 8px;
    font-size: 9.2pt;
    selection-background-color: {t['selection_bg']};
    selection-color: {t['selection_fg']};
}}
QTableWidget::item {{
    padding: 4px 8px;
}}
QHeaderView::section {{
    background-color: {t['bg_elevated']};
    color: {t['text_secondary']};
    font-weight: 700;
    font-size: 8.3pt;
    letter-spacing: 0.35px;
    border: none;
    border-bottom: 1px solid {t['border']};
    border-right: 1px solid {t['border_subtle']};
    padding: 7px 8px;
}}

/* ── Çalışma Alanı Konteyneri & Ayarlar Sol Kategori Listesi ── */
QTabWidget#workspaceTabs::pane {{
    border: none;
    background-color: transparent;
    top: 0px;
}}
QTabWidget::pane {{
    border: 1px solid {t['border']};
    border-radius: 8px;
    background-color: {t['bg_canvas']};
    top: -1px;
}}
QTabBar::tab {{
    background-color: {t['bg_elevated']};
    color: {t['text_secondary']};
    border: 1px solid {t['border']};
    border-bottom: none;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    padding: 8px 16px;
    font-size: 9.2pt;
    font-weight: 600;
    margin-right: 4px;
}}
QTabBar::tab:selected {{
    background-color: {t['bg_surface']};
    color: {t['accent']};
    border-bottom: 2.5px solid {t['accent']};
    font-weight: 700;
}}
QTabBar::tab:hover:!selected {{
    background-color: {t['bg_hover']};
    color: {t['text_primary']};
}}
QListWidget#settingsNavList {{
    background-color: {t['bg_surface']};
    border: 1px solid {t['border']};
    border-radius: 10px;
    padding: 6px;
    outline: none;
    font-size: 9.3pt;
    font-weight: 600;
}}
QListWidget#settingsNavList::item {{
    padding: 10px 12px;
    margin: 2px 0px;
    border-radius: 7px;
    border-bottom: none;
    color: {t['text_secondary']};
}}
QListWidget#settingsNavList::item:hover {{
    background-color: {t['bg_hover']};
    color: {t['text_primary']};
}}
QListWidget#settingsNavList::item:selected {{
    background-color: {t['accent_soft']};
    color: {t['accent']};
    border-left: 3px solid {t['accent']};
    font-weight: 700;
}}

/* ── ScrollBar ── */
QScrollBar:vertical {{
    background-color: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background-color: {t['border_strong']};
    min-height: 28px;
    border-radius: 4px;
    margin: 1px;
}}
QScrollBar::handle:vertical:hover {{
    background-color: {t['accent']};
}}
QScrollBar::sub-line:vertical, QScrollBar::add-line:vertical,
QScrollBar::up-arrow:vertical, QScrollBar::down-arrow:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    height: 0px; width: 0px; background: none; border: none;
}}
QScrollBar:horizontal {{
    background-color: transparent;
    height: 10px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background-color: {t['border_strong']};
    min-width: 28px;
    border-radius: 4px;
    margin: 1px;
}}
QScrollBar::handle:horizontal:hover {{
    background-color: {t['accent']};
}}
QScrollBar::sub-line:horizontal, QScrollBar::add-line:horizontal,
QScrollBar::left-arrow:horizontal, QScrollBar::right-arrow:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    height: 0px; width: 0px; background: none; border: none;
}}

/* ── Durum Çubuğu, Liste, Menü, İlerleme Çubukları, Diyalog ── */
QStatusBar {{
    background-color: {t['bg_surface']};
    color: {t['text_secondary']};
    border-top: 1px solid {t['border']};
    font-size: 8.8pt;
}}
QListWidget {{
    background-color: {t['bg_surface']};
    border: 1px solid {t['border']};
    border-radius: 6px;
    color: {t['text_primary']};
    font-size: 9.5pt;
}}
QListWidget::item {{
    padding: 7px 10px;
    border-bottom: 1px solid {t['border_subtle']};
}}
QListWidget::item:hover {{
    background-color: {t['bg_hover']};
}}
QListWidget::item:selected {{
    background-color: {t['accent']};
    color: #ffffff;
}}
QMenu {{
    background-color: {t['bg_surface']};
    border: 1px solid {t['border']};
    border-radius: 8px;
    padding: 5px;
    color: {t['text_primary']};
}}
QMenu::item {{
    padding: 6px 20px;
    border-radius: 5px;
}}
QMenu::item:selected {{
    background-color: {t['accent']};
    color: #ffffff;
}}
QDialog {{
    background-color: {t['bg_canvas']};
    color: {t['text_primary']};
}}
QGroupBox {{
    background-color: {t['bg_surface']};
    border: 1px solid {t['border']};
    border-radius: 8px;
    margin-top: 14px;
    padding: 16px 10px 8px 10px;
    font-weight: 700;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 1px 8px;
    color: {t['accent']};
    font-size: 9.2pt;
    background-color: {t['bg_surface']};
    border-radius: 4px;
}}
QSplitter::handle:horizontal {{
    background-color: {t['border']};
    border-radius: 3px;
    margin: 6px 2px;
}}
QSplitter::handle:horizontal:hover {{
    background-color: {t['accent']};
}}
QProgressBar#targetProgressBar {{
    background-color: {t['bg_elevated']};
    border: 1px solid {t['border']};
    border-radius: 5px;
    height: 11px;
    text-align: center;
    color: transparent;
}}
QProgressBar#targetProgressBar::chunk {{
    background-color: {t['accent']};
    border-radius: 4px;
}}
QProgressBar#shareBar {{
    background-color: {t['bg_elevated']};
    border: none;
    border-radius: 3px;
    height: 7px;
    text-align: center;
    color: transparent;
}}
QProgressBar#shareBar::chunk {{
    background-color: {t['accent']};
    border-radius: 3px;
}}
QCheckBox {{
    spacing: 8px;
    color: {t['text_primary']};
    font-weight: 500;
}}
QCheckBox::indicator {{
    width: 17px;
    height: 17px;
    border-radius: 4px;
    border: 1.5px solid {t['border_strong']};
    background-color: {t['bg_surface']};
}}
QCheckBox::indicator:checked {{
    background-color: {t['accent']};
    border-color: {t['accent']};
}}
"""


DARK_QSS = build_qss(DARK_TOKENS)
LIGHT_QSS = build_qss(LIGHT_TOKENS)
