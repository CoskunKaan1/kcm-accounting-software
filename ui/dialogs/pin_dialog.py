from PyQt6 import QtWidgets, QtCore
from utils.formatting import verify_pin
from ui.icons import get_icon, get_pixmap
from ui.theme import get_tokens


class PinLockDialog(QtWidgets.QDialog):
    """KVKK veri güvenliği için uygulama açılış PIN / Şifre kilit penceresi."""

    def __init__(self, parent=None, db=None, is_dark: bool = False):
        super().__init__(parent)
        self.db = db
        self.is_dark = is_dark
        self.tokens = get_tokens(is_dark)

        self.setWindowTitle("KCM Sigorta — Güvenlik Kilidi")
        self.setFixedSize(400, 260)
        self.setWindowFlags(self.windowFlags() & ~QtCore.Qt.WindowType.WindowContextHelpButtonHint)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)

        top_row = QtWidgets.QHBoxLayout()
        icon_lbl = QtWidgets.QLabel()
        icon_lbl.setPixmap(get_pixmap("lock", color=self.tokens["accent"], size=28))
        top_row.addWidget(icon_lbl)

        title_box = QtWidgets.QVBoxLayout()
        title_box.setSpacing(2)
        t_lbl = QtWidgets.QLabel("Uygulama Kilidi")
        t_lbl.setProperty("role", "sectionTitle")
        t_lbl.setStyleSheet("font-size: 12pt; font-weight: 800;")
        s_lbl = QtWidgets.QLabel("Müşteri ve kasa verilerine erişmek için PIN kodunu girin.")
        s_lbl.setProperty("role", "kpiSub")
        s_lbl.setWordWrap(True)
        title_box.addWidget(t_lbl)
        title_box.addWidget(s_lbl)
        top_row.addLayout(title_box, 1)
        layout.addLayout(top_row)

        self.pin_edit = QtWidgets.QLineEdit()
        self.pin_edit.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.pin_edit.setPlaceholderText("PIN / Şifrenizi girin...")
        self.pin_edit.returnPressed.connect(self._verify)
        layout.addWidget(self.pin_edit)

        self.err_lbl = QtWidgets.QLabel("")
        self.err_lbl.setProperty("role", "infoBannerDanger")
        self.err_lbl.setVisible(False)
        layout.addWidget(self.err_lbl)

        layout.addStretch()

        btn_row = QtWidgets.QHBoxLayout()
        cancel_btn = QtWidgets.QPushButton("Çıkış")
        cancel_btn.clicked.connect(self.reject)
        unlock_btn = QtWidgets.QPushButton(" Kilidi Aç")
        unlock_btn.setIcon(get_icon("check", color="#ffffff", size=14))
        unlock_btn.setObjectName("primaryBtn")
        unlock_btn.setDefault(True)
        unlock_btn.clicked.connect(self._verify)

        btn_row.addStretch()
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(unlock_btn)
        layout.addLayout(btn_row)

        QtCore.QTimer.singleShot(0, self.pin_edit.setFocus)

    def _verify(self):
        entered = self.pin_edit.text().strip()
        stored = self.db.get_setting("pin_hash", "") if self.db else ""
        if verify_pin(entered, stored):
            self.accept()
        else:
            self.err_lbl.setText("Hatalı PIN kodu! Lütfen tekrar deneyin.")
            self.err_lbl.setVisible(True)
            self.pin_edit.selectAll()
            self.pin_edit.setFocus()
