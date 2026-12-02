import sys
import os
from PyQt6 import QtWidgets, QtGui, QtCore
from constants import DB_NAME
from database.db import Database
from ui.styles import DARK_QSS, LIGHT_QSS
from ui.dialogs import PinLockDialog
from ui.main_window import MainWindow


def main():
    app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")

    # Uygulama simgesi
    if getattr(sys, 'frozen', False):
        base_dir = os.path.dirname(os.path.abspath(sys.executable))
        icon_path = os.path.join(base_dir, "logo.ico")
        if not os.path.exists(icon_path):
            icon_path = os.path.join(getattr(sys, '_MEIPASS', ''), "logo.ico")
    else:
        icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.ico")

    if os.path.exists(icon_path):
        app.setWindowIcon(QtGui.QIcon(icon_path))

    # Açılış PIN Kilidi Kontrolü (KVKK koruması)
    db = Database(DB_NAME)
    if db.get_setting("pin_enabled", "0") == "1" and db.get_setting("pin_hash", ""):
        qss_settings = QtCore.QSettings("KCM", "Muhasebe")
        is_dark = bool(qss_settings.value("dark_mode", False, type=bool))
        app.setStyleSheet(DARK_QSS if is_dark else LIGHT_QSS)
        pin_dlg = PinLockDialog(db=db, is_dark=is_dark)
        if pin_dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            db.close()
            sys.exit(0)

    window = MainWindow(db=db)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
