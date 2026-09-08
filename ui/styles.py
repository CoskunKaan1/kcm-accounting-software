# ──────────────────────────────────────────────
#  Temalar: Karanlık (Dark) ve Aydınlık (Light)
# ──────────────────────────────────────────────

DARK_QSS = """
QWidget {
    background-color: #0d1117;
    color: #e6edf3;
    font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Arial, sans-serif;
    font-size: 10pt;
}
QLabel {
    background-color: transparent;
}
QWidget#actionCell {
    background: transparent;
    border: none;
}
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox,
QDateEdit, QDateTimeEdit, QDoubleSpinBox {
    background-color: #161b22;
    border: 1px solid #30363d;
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 9.5pt;
    color: #e6edf3;
}
QDateEdit, QDateTimeEdit {
    padding-right: 18px;
    min-width: 95px;
}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus,
QComboBox:focus, QSpinBox:focus, QDateEdit:focus,
QDateTimeEdit:focus, QDoubleSpinBox:focus {
    border: 1.5px solid #58a6ff;
    background-color: #1c2128;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background-color: #161b22;
    color: #e6edf3;
    selection-background-color: #1f6feb;
    selection-color: #ffffff;
    border: 1px solid #30363d;
    border-radius: 6px;
    padding: 4px;
}
QPushButton {
    background-color: #21262d;
    color: #c9d1d9;
    border: 1px solid #30363d;
    border-radius: 6px;
    padding: 6px 14px;
    font-size: 9.5pt;
    font-weight: 500;
    min-height: 20px;
}
QPushButton:hover {
    background-color: #30363d;
    border-color: #8b949e;
    color: #f0f6fc;
}
QPushButton:pressed {
    background-color: #161b22;
}
QPushButton#primaryBtn {
    background-color: #1f6feb;
    color: #ffffff;
    border: 1px solid #388bfd;
    font-weight: 600;
    padding: 7px 16px;
}
QPushButton#primaryBtn:hover {
    background-color: #388bfd;
}
QPushButton#successBtn {
    background-color: #238636;
    color: #ffffff;
    border: 1px solid #2ea043;
    font-weight: 600;
    padding: 7px 16px;
}
QPushButton#successBtn:hover {
    background-color: #2ea043;
}
QPushButton#dangerBtn {
    background-color: #da3633;
    color: #ffffff;
    border: 1px solid #f85149;
    font-weight: 600;
    padding: 7px 16px;
}
QPushButton#dangerBtn:hover {
    background-color: #f85149;
}
QPushButton#whatsappBtn {
    background-color: #238636;
    color: #ffffff;
    border: 1px solid #2ea043;
    font-weight: 600;
    padding: 6px 14px;
}
QPushButton#whatsappBtn:hover {
    background-color: #2ea043;
}
QPushButton#filterActiveBtn {
    background-color: #1f6feb;
    color: #ffffff;
    border: 1px solid #58a6ff;
    font-weight: 600;
}
QPushButton#themeToggleBtn {
    background-color: #21262d;
    border: 1px solid #30363d;
    border-radius: 14px;
    padding: 5px 14px;
    font-size: 9pt;
    font-weight: 600;
    color: #e6edf3;
    min-height: 20px;
}
QPushButton#themeToggleBtn:hover {
    background-color: #30363d;
    border-color: #58a6ff;
}
QPushButton#notifBtn {
    background-color: #21262d;
    border: 1px solid #30363d;
    border-radius: 14px;
    padding: 5px 14px;
    font-size: 9pt;
    font-weight: 600;
    color: #e6edf3;
    min-height: 20px;
}
QPushButton#notifBtn:hover {
    background-color: #30363d;
    border-color: #58a6ff;
}
QPushButton#tableEditBtn {
    background-color: #1f6feb;
    color: #ffffff;
    border: 1px solid #388bfd;
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 8.5pt;
    font-weight: 600;
    min-width: 50px;
    min-height: 22px;
}
QPushButton#tableEditBtn:hover {
    background-color: #388bfd;
}
QPushButton#tableDelBtn {
    background-color: #da3633;
    color: #ffffff;
    border: 1px solid #f85149;
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 8.5pt;
    font-weight: 600;
    min-width: 40px;
    min-height: 22px;
}
QPushButton#tableDelBtn:hover {
    background-color: #f85149;
}
QPushButton#tableWaBtn {
    background-color: #238636;
    color: #ffffff;
    border: 1px solid #2ea043;
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 8.5pt;
    font-weight: 600;
    min-width: 52px;
    min-height: 22px;
}
QPushButton#tableWaBtn:hover {
    background-color: #2ea043;
}
QPushButton#tableRenewBtn {
    background-color: #1f6feb;
    color: #ffffff;
    border: 1px solid #388bfd;
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 8.5pt;
    font-weight: 600;
    min-width: 54px;
    min-height: 22px;
}
QPushButton#tableRenewBtn:hover {
    background-color: #388bfd;
}
QTableWidget {
    background-color: #0d1117;
    alternate-background-color: #161b22;
    gridline-color: #21262d;
    border: 1px solid #30363d;
    border-radius: 6px;
    font-size: 9.5pt;
    selection-background-color: #1f3d68;
    selection-color: #ffffff;
}
QTableWidget::item {
    padding: 4px 6px;
}
QHeaderView::section {
    background-color: #161b22;
    color: #8b949e;
    font-weight: 600;
    font-size: 9pt;
    border: none;
    border-bottom: 1px solid #30363d;
    border-right: 1px solid #21262d;
    padding: 6px 8px;
}
QTabWidget::pane {
    border: 1px solid #30363d;
    border-radius: 6px;
    background-color: #0d1117;
    top: -1px;
}
QTabBar::tab {
    background-color: #161b22;
    color: #8b949e;
    border: 1px solid #30363d;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 8px 18px;
    font-size: 9.5pt;
    font-weight: 500;
    margin-right: 3px;
}
QTabBar::tab:selected {
    background-color: #0d1117;
    color: #58a6ff;
    border-bottom: 2px solid #58a6ff;
    font-weight: 600;
}
QTabBar::tab:hover:!selected {
    background-color: #21262d;
    color: #c9d1d9;
}
/* Modern Dikey ScrollBar */
QScrollBar:vertical {
    background-color: transparent;
    width: 10px;
    margin: 2px 2px 2px 2px;
    border-radius: 5px;
}
QScrollBar::handle:vertical {
    background-color: #30363d;
    min-height: 28px;
    border-radius: 4px;
    margin: 1px;
}
QScrollBar::handle:vertical:hover {
    background-color: #58a6ff;
}
QScrollBar::handle:vertical:pressed {
    background-color: #1f6feb;
}
QScrollBar::sub-line:vertical, QScrollBar::add-line:vertical {
    height: 0px;
    width: 0px;
    background: none;
    border: none;
}
QScrollBar::up-arrow:vertical, QScrollBar::down-arrow:vertical {
    height: 0px;
    width: 0px;
    background: none;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: none;
}

/* Modern Yatay ScrollBar */
QScrollBar:horizontal {
    background-color: transparent;
    height: 10px;
    margin: 2px 2px 2px 2px;
    border-radius: 5px;
}
QScrollBar::handle:horizontal {
    background-color: #30363d;
    min-width: 28px;
    border-radius: 4px;
    margin: 1px;
}
QScrollBar::handle:horizontal:hover {
    background-color: #58a6ff;
}
QScrollBar::handle:horizontal:pressed {
    background-color: #1f6feb;
}
QScrollBar::sub-line:horizontal, QScrollBar::add-line:horizontal {
    height: 0px;
    width: 0px;
    background: none;
    border: none;
}
QScrollBar::left-arrow:horizontal, QScrollBar::right-arrow:horizontal {
    height: 0px;
    width: 0px;
    background: none;
}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: none;
}
QStatusBar {
    background-color: #161b22;
    color: #8b949e;
    border-top: 1px solid #30363d;
    font-size: 9pt;
}
QFrame#statCard {
    background-color: #161b22;
    border: 1px solid #30363d;
    border-radius: 6px;
}
QListWidget {
    background-color: #161b22;
    border: 1px solid #30363d;
    border-radius: 6px;
    color: #e6edf3;
    font-size: 9.5pt;
}
QListWidget::item {
    padding: 6px 10px;
    border-bottom: 1px solid #21262d;
}
QListWidget::item:hover {
    background-color: #21262d;
}
QListWidget::item:selected {
    background-color: #1f6feb;
    color: #ffffff;
}
QMenu {
    background-color: #161b22;
    border: 1px solid #30363d;
    border-radius: 6px;
    padding: 4px;
    color: #e6edf3;
}
QMenu::item {
    padding: 6px 20px;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: #1f6feb;
    color: white;
}
QDialog {
    background-color: #0d1117;
    color: #e6edf3;
}
QGroupBox {
    background-color: #161b22;
    border: 1px solid #30363d;
    border-radius: 8px;
    margin-top: 14px;
    padding: 16px 10px 8px 10px;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 1px 6px;
    color: #58a6ff;
    font-size: 9.5pt;
    background-color: #161b22;
    border-radius: 3px;
}
QSplitter::handle:horizontal {
    background-color: #21262d;
    border: 1px solid #30363d;
    border-radius: 4px;
    margin: 4px 1px;
}
QSplitter::handle:horizontal:hover {
    background-color: #58a6ff;
    border-color: #58a6ff;
}
QSplitter::handle:horizontal:pressed {
    background-color: #1f6feb;
    border-color: #1f6feb;
}
QFrame#customerDetailCard {
    background-color: #161b22;
    border: 1.5px solid #30363d;
    border-radius: 10px;
}
QFrame#kpiCard {
    background-color: #161b22;
    border: 1px solid #30363d;
    border-radius: 8px;
}
QFrame#kpiCard:hover {
    border-color: #58a6ff;
}
QFrame#batchActionBar {
    background-color: #161b22;
    border: 1.5px solid #388bfd;
    border-radius: 10px;
}
QFrame#batchActionBar QPushButton {
    padding: 5px 12px;
    font-size: 9pt;
    font-weight: 600;
    min-height: 24px;
    border-radius: 6px;
}
QProgressBar#targetProgressBar {
    background-color: #21262d;
    border: 1px solid #30363d;
    border-radius: 6px;
    height: 14px;
    text-align: center;
    color: transparent;
}
QProgressBar#targetProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1f6feb, stop:1 #238636);
    border-radius: 5px;
}
"""

LIGHT_QSS = """
QWidget {
    background-color: #f6f8fa;
    color: #1f2328;
    font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Arial, sans-serif;
    font-size: 10pt;
}
QLabel {
    background-color: transparent;
}
QWidget#actionCell {
    background: transparent;
    border: none;
}
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox,
QDateEdit, QDateTimeEdit, QDoubleSpinBox {
    background-color: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 9.5pt;
    color: #1f2328;
}
QDateEdit, QDateTimeEdit {
    padding-right: 18px;
    min-width: 95px;
}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus,
QComboBox:focus, QSpinBox:focus, QDateEdit:focus,
QDateTimeEdit:focus, QDoubleSpinBox:focus {
    border: 1.5px solid #0969da;
    background-color: #ffffff;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background-color: #ffffff;
    color: #1f2328;
    selection-background-color: #0969da;
    selection-color: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 6px;
    padding: 4px;
}
QPushButton {
    background-color: #ffffff;
    color: #24292f;
    border: 1px solid #d0d7de;
    border-radius: 6px;
    padding: 6px 14px;
    font-size: 9.5pt;
    font-weight: 500;
    min-height: 20px;
}
QPushButton:hover {
    background-color: #f3f4f6;
    border-color: #8c959f;
    color: #1f2328;
}
QPushButton:pressed {
    background-color: #eaeef2;
}
QPushButton#primaryBtn {
    background-color: #0969da;
    color: #ffffff;
    border: 1px solid #0860ca;
    font-weight: 600;
    padding: 7px 16px;
}
QPushButton#primaryBtn:hover {
    background-color: #0860ca;
}
QPushButton#successBtn {
    background-color: #1a7f37;
    color: #ffffff;
    border: 1px solid #166e2f;
    font-weight: 600;
    padding: 7px 16px;
}
QPushButton#successBtn:hover {
    background-color: #166e2f;
}
QPushButton#dangerBtn {
    background-color: #cf222e;
    color: #ffffff;
    border: 1px solid #b91c1c;
    font-weight: 600;
    padding: 7px 16px;
}
QPushButton#dangerBtn:hover {
    background-color: #b91c1c;
}
QPushButton#whatsappBtn {
    background-color: #1a7f37;
    color: #ffffff;
    border: 1px solid #166e2f;
    font-weight: 600;
    padding: 6px 14px;
}
QPushButton#whatsappBtn:hover {
    background-color: #166e2f;
}
QPushButton#filterActiveBtn {
    background-color: #0969da;
    color: #ffffff;
    border: 1px solid #054da7;
    font-weight: 600;
}
QPushButton#themeToggleBtn {
    background-color: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 14px;
    padding: 5px 14px;
    font-size: 9pt;
    font-weight: 600;
    color: #1f2328;
    min-height: 20px;
}
QPushButton#themeToggleBtn:hover {
    background-color: #f3f4f6;
    border-color: #0969da;
}
QPushButton#notifBtn {
    background-color: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 14px;
    padding: 5px 14px;
    font-size: 9pt;
    font-weight: 600;
    color: #1f2328;
    min-height: 20px;
}
QPushButton#notifBtn:hover {
    background-color: #f3f4f6;
    border-color: #0969da;
}
QPushButton#tableEditBtn {
    background-color: #0969da;
    color: #ffffff;
    border: 1px solid #0860ca;
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 8.5pt;
    font-weight: 600;
    min-width: 50px;
    min-height: 22px;
}
QPushButton#tableEditBtn:hover {
    background-color: #0860ca;
}
QPushButton#tableDelBtn {
    background-color: #cf222e;
    color: #ffffff;
    border: 1px solid #b91c1c;
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 8.5pt;
    font-weight: 600;
    min-width: 40px;
    min-height: 22px;
}
QPushButton#tableDelBtn:hover {
    background-color: #a40e26;
}
QPushButton#tableWaBtn {
    background-color: #1a7f37;
    color: #ffffff;
    border: 1px solid #166e2f;
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 8.5pt;
    font-weight: 600;
    min-width: 52px;
    min-height: 22px;
}
QPushButton#tableWaBtn:hover {
    background-color: #166e2f;
}
QPushButton#tableRenewBtn {
    background-color: #0969da;
    color: #ffffff;
    border: 1px solid #0860ca;
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 8.5pt;
    font-weight: 600;
    min-width: 54px;
    min-height: 22px;
}
QPushButton#tableRenewBtn:hover {
    background-color: #0860ca;
}
QTableWidget {
    background-color: #ffffff;
    alternate-background-color: #f6f8fa;
    gridline-color: #eaeef2;
    border: 1px solid #d0d7de;
    border-radius: 6px;
    font-size: 9.5pt;
    selection-background-color: #e8f0fe;
    selection-color: #1f2328;
}
QTableWidget::item {
    padding: 4px 6px;
}
QHeaderView::section {
    background-color: #f6f8fa;
    color: #57606a;
    font-weight: 600;
    font-size: 9pt;
    border: none;
    border-bottom: 1px solid #d0d7de;
    border-right: 1px solid #eaeef2;
    padding: 6px 8px;
}
QTabWidget::pane {
    border: 1px solid #d0d7de;
    border-radius: 6px;
    background-color: #ffffff;
    top: -1px;
}
QTabBar::tab {
    background-color: #eaeef2;
    color: #424a53;
    border: 1px solid #d0d7de;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 8px 18px;
    font-size: 9.5pt;
    font-weight: 600;
    margin-right: 3px;
}
QTabBar::tab:selected {
    background-color: #ffffff;
    color: #0969da;
    border: 1px solid #d0d7de;
    border-bottom: 2px solid #0969da;
    font-weight: 700;
}
QTabBar::tab:hover:!selected {
    background-color: #f3f4f6;
    color: #1f2328;
}
/* Modern Dikey ScrollBar */
QScrollBar:vertical {
    background-color: transparent;
    width: 10px;
    margin: 2px 2px 2px 2px;
    border-radius: 5px;
}
QScrollBar::handle:vertical {
    background-color: #d0d7de;
    min-height: 28px;
    border-radius: 4px;
    margin: 1px;
}
QScrollBar::handle:vertical:hover {
    background-color: #0969da;
}
QScrollBar::handle:vertical:pressed {
    background-color: #0550ae;
}
QScrollBar::sub-line:vertical, QScrollBar::add-line:vertical {
    height: 0px;
    width: 0px;
    background: none;
    border: none;
}
QScrollBar::up-arrow:vertical, QScrollBar::down-arrow:vertical {
    height: 0px;
    width: 0px;
    background: none;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: none;
}

/* Modern Yatay ScrollBar */
QScrollBar:horizontal {
    background-color: transparent;
    height: 10px;
    margin: 2px 2px 2px 2px;
    border-radius: 5px;
}
QScrollBar::handle:horizontal {
    background-color: #d0d7de;
    min-width: 28px;
    border-radius: 4px;
    margin: 1px;
}
QScrollBar::handle:horizontal:hover {
    background-color: #0969da;
}
QScrollBar::handle:horizontal:pressed {
    background-color: #0550ae;
}
QScrollBar::sub-line:horizontal, QScrollBar::add-line:horizontal {
    height: 0px;
    width: 0px;
    background: none;
    border: none;
}
QScrollBar::left-arrow:horizontal, QScrollBar::right-arrow:horizontal {
    height: 0px;
    width: 0px;
    background: none;
}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: none;
}
QStatusBar {
    background-color: #f6f8fa;
    color: #57606a;
    border-top: 1px solid #d0d7de;
    font-size: 9pt;
}
QFrame#statCard {
    background-color: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 6px;
}
QListWidget {
    background-color: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 6px;
    color: #1f2328;
    font-size: 9.5pt;
}
QListWidget::item {
    padding: 6px 10px;
    border-bottom: 1px solid #eaeef2;
}
QListWidget::item:hover {
    background-color: #f6f8fa;
}
QListWidget::item:selected {
    background-color: #0969da;
    color: #ffffff;
}
QMenu {
    background-color: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 6px;
    padding: 4px;
    color: #1f2328;
}
QMenu::item {
    padding: 6px 20px;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: #0969da;
    color: white;
}
QDialog {
    background-color: #f6f8fa;
    color: #1f2328;
}
QGroupBox {
    background-color: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 8px;
    margin-top: 14px;
    padding: 16px 10px 8px 10px;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 1px 6px;
    color: #0969da;
    font-size: 9.5pt;
    background-color: #ffffff;
    border-radius: 3px;
}
QSplitter::handle:horizontal {
    background-color: #eaeef2;
    border: 1px solid #d0d7de;
    border-radius: 4px;
    margin: 4px 1px;
}
QSplitter::handle:horizontal:hover {
    background-color: #0969da;
    border-color: #0969da;
}
QSplitter::handle:horizontal:pressed {
    background-color: #0550ae;
    border-color: #0550ae;
}
QFrame#customerDetailCard {
    background-color: #ffffff;
    border: 1.5px solid #d0d7de;
    border-radius: 10px;
}
QFrame#kpiCard {
    background-color: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 8px;
}
QFrame#kpiCard:hover {
    border-color: #0969da;
}
QFrame#batchActionBar {
    background-color: #ffffff;
    border: 1.5px solid #0969da;
    border-radius: 10px;
}
QFrame#batchActionBar QPushButton {
    padding: 5px 12px;
    font-size: 9pt;
    font-weight: 600;
    min-height: 24px;
    border-radius: 6px;
}
QProgressBar#targetProgressBar {
    background-color: #eaeef2;
    border: 1px solid #d0d7de;
    border-radius: 6px;
    height: 14px;
    text-align: center;
    color: transparent;
}
QProgressBar#targetProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0969da, stop:1 #1a7f37);
    border-radius: 5px;
}
"""
