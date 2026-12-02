import gzip
import json
import os
import re
import sqlite3
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtWidgets import QMessageBox

from database.db import Database
from tests.test_cloud_sync import MockTursoServer
from ui.main_window import MainWindow
from ui.tabs.settings_tab import CloudPairingQrDialog
from ui.widgets import ResponsiveToolbar
from utils.cloud_sync import (
    KEYRING_SERVICE,
    InMemoryCredentialStore,
    load_cloud_credentials,
    save_cloud_credentials,
)
from utils.crypto_sync import decode_master_key, decrypt_bytes, generate_master_key
from utils.qr_scanner import read_qr_from_image

_APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _pump_until(predicate, timeout_ms: int = 5000) -> bool:
    loop = QtCore.QEventLoop()
    timer = QtCore.QTimer()
    timer.setInterval(15)
    elapsed = [0]

    def _tick():
        elapsed[0] += 15
        if predicate() or elapsed[0] >= timeout_ms:
            timer.stop()
            loop.quit()

    timer.timeout.connect(_tick)
    timer.start()
    if not predicate():
        loop.exec()
    timer.stop()
    return bool(predicate())


class CloudSyncUITests(unittest.TestCase):
    def setUp(self):
        self._servers: list[MockTursoServer] = []
        self._windows: list[MainWindow] = []

    def tearDown(self):
        for win in self._windows:
            try:
                if not getattr(win, "_close_handled", False):
                    win.close()
                win.deleteLater()
            except Exception:
                pass
        self._windows.clear()
        _APP.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        _APP.processEvents()
        for srv in self._servers:
            try:
                srv.close()
            except Exception:
                pass
        self._servers.clear()

    def _new_server(self, rw_token: str = "rw-ui-token", ro_token: str = "ro-ui-token") -> MockTursoServer:
        srv = MockTursoServer(rw_token=rw_token, ro_token=ro_token)
        self._servers.append(srv)
        return srv

    def _new_window(self, db: Database, store=None) -> MainWindow:
        win = MainWindow(db=db, credential_store=store)
        self._windows.append(win)
        return win

    def test_settings_tab_5_categories_and_cloud_sync_controls(self):
        store = InMemoryCredentialStore()
        db = Database(":memory:")
        win = self._new_window(db, store=store)

        self.assertEqual(win.settings_nav_list.count(), 5)
        self.assertIn("Yedek & Güvenlik", win.settings_nav_list.item(4).text())

        win.sidebar_nav._on_nav_clicked(6)
        win.settings_nav_list.setCurrentRow(4)
        self.assertEqual(win.settings_stack.currentIndex(), 4)

        page4 = win.settings_stack.widget(4)
        scroll = page4.findChild(QtWidgets.QScrollArea)
        self.assertIsNotNone(scroll)
        self.assertTrue(scroll.widgetResizable())
        self.assertEqual(scroll.frameShape(), QtWidgets.QFrame.Shape.NoFrame)
        self.assertEqual(scroll.widget().objectName(), "scrollContent")

        # Verify all 4 secret inputs default to Password mode and toggle cleanly
        secret_pairs = [
            (win.cloud_url_edit, win.cloud_url_toggle_btn),
            (win.cloud_rw_token_edit, win.cloud_rw_toggle_btn),
            (win.cloud_ro_token_edit, win.cloud_ro_toggle_btn),
            (win.cloud_master_key_edit, win.cloud_key_toggle_btn),
        ]
        for edit, toggle_btn in secret_pairs:
            self.assertEqual(edit.echoMode(), QtWidgets.QLineEdit.EchoMode.Password)
            toggle_btn.click()
            self.assertEqual(edit.echoMode(), QtWidgets.QLineEdit.EchoMode.Normal)
            toggle_btn.click()
            self.assertEqual(edit.echoMode(), QtWidgets.QLineEdit.EchoMode.Password)

        # Theme toggle refreshes icons cleanly without exceptions
        win.toggle_theme()
        win.toggle_theme()

        # Verify zero inline setStyleSheet in settings_tab.py
        settings_path = os.path.join(BASE_DIR, "ui", "tabs", "settings_tab.py")
        with open(settings_path, "r", encoding="utf-8") as f:
            self.assertNotIn("setStyleSheet", f.read())

        # Verify 1280x800, 1080x680, and 960x680 layout:
        # no unescaped & on QPushButton, ResponsiveToolbar bounds valid,
        # zero horizontal scroll overflow in Category 4, and all Cloud Sync controls within viewport.
        vp = scroll.viewport()
        cloud_controls = (
            win.cloud_url_edit,
            win.cloud_rw_token_edit,
            win.cloud_ro_token_edit,
            win.cloud_master_key_edit,
            win.cloud_url_toggle_btn,
            win.cloud_rw_toggle_btn,
            win.cloud_ro_toggle_btn,
            win.cloud_key_toggle_btn,
            win.cloud_gen_key_btn,
            win.cloud_auto_sync_chk,
            win.cloud_save_btn,
            win.cloud_test_btn,
            win.cloud_sync_now_btn,
            win.cloud_qr_btn,
            win.set_auto_backup_chk,
            win.set_max_backups_spin,
        )
        for size in ((1280, 800), (1080, 680), (960, 680)):
            win.show()
            win.resize(*size)
            for _ in range(4):
                _APP.processEvents()

            for btn in win.findChildren(QtWidgets.QPushButton):
                self.assertIsNone(
                    re.search(r"(?<!&)&(?!&)", btn.text()),
                    f"Unescaped & in button text at {size}: {btn.text()!r}",
                )

            for tb in win.findChildren(ResponsiveToolbar):
                if tb.isVisible() and tb.width() > 0:
                    max_bottom = 0
                    for child in tb.findChildren(
                        QtWidgets.QWidget,
                        options=QtCore.Qt.FindChildOption.FindDirectChildrenOnly,
                    ):
                        if not child.isHidden():
                            g = child.geometry()
                            max_bottom = max(max_bottom, g.bottom() + 1)
                            self.assertGreaterEqual(g.x(), 0)
                            self.assertLessEqual(g.right() + 1, tb.width())
                    if max_bottom > 0:
                        self.assertLessEqual(tb.height(), max_bottom + 4)

            vp_w = vp.width()
            self.assertGreater(vp_w, 0)
            self.assertLessEqual(
                scroll.widget().width(),
                vp_w,
                f"Category 4 inner widget overflowed viewport at {size}: "
                f"inner={scroll.widget().width()} > vp={vp_w}",
            )
            self.assertEqual(
                scroll.horizontalScrollBar().maximum(),
                0,
                f"Category 4 horizontal scrollbar appeared at {size}: "
                f"hbar_max={scroll.horizontalScrollBar().maximum()}",
            )
            self.assertGreaterEqual(win.backups_table.height(), 165)

            for ctrl in cloud_controls:
                self.assertGreater(ctrl.width(), 0, f"{ctrl.objectName()} width <= 0 at {size}")
                left_x = ctrl.mapTo(vp, QtCore.QPoint(0, 0)).x()
                right_x = left_x + ctrl.width()
                self.assertGreaterEqual(
                    left_x,
                    0,
                    f"{ctrl.objectName() or type(ctrl).__name__} clipped on left at {size}: left={left_x}",
                )
                self.assertLessEqual(
                    right_x,
                    vp_w,
                    f"{ctrl.objectName() or type(ctrl).__name__} clipped on right at {size}: "
                    f"right={right_x} > vp={vp_w}",
                )

    def test_key_generation_and_credential_store_isolation(self):
        store = InMemoryCredentialStore()
        db = Database(":memory:")
        win = self._new_window(db, store=store)

        with mock.patch.object(win.toast, "show"):
            win._generate_cloud_master_key()
            first_key = win.cloud_master_key_edit.text().strip()
            self.assertEqual(len(decode_master_key(first_key)), 32)

            # Non-empty overwrite prompt: No keeps key, Yes replaces it
            with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
                win._generate_cloud_master_key()
                self.assertEqual(win.cloud_master_key_edit.text().strip(), first_key)

            with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
                win._generate_cloud_master_key()
                second_key = win.cloud_master_key_edit.text().strip()
                self.assertEqual(len(decode_master_key(second_key)), 32)
                self.assertNotEqual(second_key, first_key)

            # Invalid URL validation blocks save
            win.cloud_url_edit.setText("ftp://invalid-scheme.example")
            with mock.patch.object(QMessageBox, "warning") as warn_mock:
                self.assertFalse(win._save_cloud_settings())
                warn_mock.assert_called_once()

            # Valid credentials save to store and never leak into SQLite app_settings
            win.cloud_url_edit.setText("libsql://agency-kcm.turso.io/")
            win.cloud_rw_token_edit.setText("rw-super-secret-value")
            win.cloud_ro_token_edit.setText("ro-super-secret-value")
            win.cloud_auto_sync_chk.setChecked(True)
            self.assertTrue(win._save_cloud_settings())

        self.assertEqual(store.get(KEYRING_SERVICE, "turso_url"), "https://agency-kcm.turso.io")
        self.assertEqual(store.get(KEYRING_SERVICE, "rw_token"), "rw-super-secret-value")
        self.assertEqual(store.get(KEYRING_SERVICE, "ro_token"), "ro-super-secret-value")
        self.assertEqual(store.get(KEYRING_SERVICE, "master_key"), second_key)
        loaded_creds = load_cloud_credentials(store)
        self.assertEqual(loaded_creds.turso_url, "https://agency-kcm.turso.io")
        self.assertEqual(db.get_setting("auto_cloud_sync_on_close"), "1")

        all_db_settings = db.get_all_settings()
        serialized_settings = json.dumps(all_db_settings, ensure_ascii=False)
        for secret_key in ("turso_url", "rw_token", "ro_token", "master_key"):
            self.assertNotIn(secret_key, all_db_settings)
        for secret_val in ("agency-kcm.turso.io", "rw-super-secret-value", "ro-super-secret-value", second_key):
            self.assertNotIn(secret_val, serialized_settings)

        # Fresh MainWindow reloads credentials from injected store and preference from db
        win2 = self._new_window(db, store=store)
        self.assertEqual(win2.cloud_url_edit.text(), "https://agency-kcm.turso.io")
        self.assertEqual(win2.cloud_rw_token_edit.text(), "rw-super-secret-value")
        self.assertEqual(win2.cloud_ro_token_edit.text(), "ro-super-secret-value")
        self.assertEqual(win2.cloud_master_key_edit.text(), second_key)
        self.assertTrue(win2.cloud_auto_sync_chk.isChecked())

        # Broken credential store on load does not crash UI
        class BrokenStore:
            def get(self, service: str, key: str):
                raise RuntimeError("keyring locked")

            def set(self, service: str, key: str, value: str):
                raise RuntimeError("keyring locked")

            def delete(self, service: str, key: str):
                raise RuntimeError("keyring locked")

        win.set_cloud_credential_store(BrokenStore())
        self.assertEqual(win.cloud_url_edit.text(), "")

    def test_async_test_connection_success_and_auth_failure(self):
        srv = self._new_server(rw_token="rw-valid-123", ro_token="ro-valid-456")
        store = InMemoryCredentialStore()
        db = Database(":memory:")
        win = self._new_window(db, store=store)

        with mock.patch.object(win.toast, "show") as toast_mock:
            # 1. Valid RW token succeeds asynchronously
            win.cloud_url_edit.setText(srv.url)
            win.cloud_rw_token_edit.setText("rw-valid-123")
            win._test_cloud_connection()
            self.assertFalse(win.cloud_test_btn.isEnabled())

            done = _pump_until(lambda: win._turso_test_worker is None, timeout_ms=5000)
            self.assertTrue(done)
            self.assertTrue(win.cloud_test_btn.isEnabled())
            self.assertIn("başarılı", win.cloud_status_lbl.text().lower())
            self.assertEqual(win.cloud_status_lbl.property("role"), "infoBannerText")
            toast_mock.assert_called()

            # 2. Invalid token fails and scrubs token from UI status
            bad_tok = "bad-secret-token-xyz-987"
            win.cloud_rw_token_edit.setText(bad_tok)
            win._test_cloud_connection()
            done = _pump_until(lambda: win._turso_test_worker is None, timeout_ms=5000)
            self.assertTrue(done)
            self.assertTrue(win.cloud_test_btn.isEnabled())
            self.assertEqual(win.cloud_status_lbl.property("role"), "infoBannerDanger")
            self.assertNotIn(bad_tok, win.cloud_status_lbl.text())

            # 3. RO token fallback works when RW token is blank
            win.cloud_rw_token_edit.clear()
            win.cloud_ro_token_edit.setText("ro-valid-456")
            win._test_cloud_connection()
            done = _pump_until(lambda: win._turso_test_worker is None, timeout_ms=5000)
            self.assertTrue(done)
            self.assertIn("Read-Only", win.cloud_status_lbl.text())

    def test_async_sync_now_uploads_encrypted_data_and_persists_status(self):
        srv = self._new_server(rw_token="rw-sync-tok", ro_token="ro-sync-tok")
        store = InMemoryCredentialStore()
        key = generate_master_key()

        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "agency.db")
            archive_dir = os.path.join(tmp, "policy_pdfs")
            sample_pdf = os.path.join(tmp, "sample.pdf")
            with open(sample_pdf, "wb") as f:
                f.write(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n")

            db = Database(db_path=db_path, archive_dir=archive_dir)
            cid = db.add_customer("Ayşe", "Yılmaz", "12345678901", "05321112233", "", "", -1200.0, "34 KCM 01")
            tx_id = db.add_transaction(cid, 1200.0, "Kasko", "expense", "card", policy_type="Kasko")
            db.add_customer_document(cid, sample_pdf, title="Kasko Poliçe", transaction_id=tx_id)

            win = self._new_window(db, store=store)
            win.cloud_url_edit.setText(srv.url)
            win.cloud_rw_token_edit.setText("rw-sync-tok")
            win.cloud_ro_token_edit.setText("ro-sync-tok")
            win.cloud_master_key_edit.setText(key)

            with mock.patch.object(win.toast, "show"):
                win._sync_cloud_now()
                self.assertFalse(win.cloud_sync_now_btn.isEnabled())
                done = _pump_until(lambda: win._cloud_sync_worker is None, timeout_ms=8000)
                self.assertTrue(done)

            self.assertTrue(win.cloud_sync_now_btn.isEnabled())
            self.assertEqual(win.cloud_status_lbl.property("role"), "infoBannerText")
            self.assertIn("Başarılı", win.cloud_status_lbl.text())

            saved_status = db.get_setting("last_cloud_sync_status")
            saved_at = db.get_setting("last_cloud_sync_at")
            self.assertEqual(saved_status, win.cloud_status_lbl.text())
            self.assertTrue(bool(saved_at))

            # Verify encrypted snapshot in MockTursoServer decrypts with key
            row = srv.conn.execute("SELECT nonce, payload FROM sync_snapshots WHERE id = 'latest'").fetchone()
            self.assertIsNotNone(row)
            snap = json.loads(gzip.decompress(decrypt_bytes(row[0], row[1], key)).decode("utf-8"))
            self.assertEqual(len(snap["customers"]), 1)
            self.assertEqual(snap["customers"][0]["first_name"], "Ayşe")
            pdf_meta_count = srv.conn.execute("SELECT COUNT(*) FROM encrypted_pdf_meta").fetchone()[0]
            self.assertEqual(pdf_meta_count, 1)

            win.close()

    def test_qr_pairing_dialog_decodes_cleanly_and_never_leaks_rw_token(self):
        store = InMemoryCredentialStore()
        db = Database(":memory:")
        win = self._new_window(db, store=store)
        key = generate_master_key()

        win.cloud_url_edit.setText("libsql://kcm-prod.turso.io")
        win.cloud_rw_token_edit.setText("rw_SUPER_SECRET_NEVER_IN_QR")
        win.cloud_ro_token_edit.setText("ro_MOBILE_READ_ONLY_TOKEN")
        win.cloud_master_key_edit.setText(key)

        dlg = win._build_pairing_qr_dialog()
        self.assertIsInstance(dlg, CloudPairingQrDialog)
        self.assertFalse(dlg.qr_pixmap.isNull())

        for btn in dlg.findChildren(QtWidgets.QPushButton):
            self.assertIsNone(re.search(r"(?<!&)&(?!&)", btn.text()))

        for lbl in dlg.findChildren(QtWidgets.QLabel):
            self.assertNotIn("rw_SUPER_SECRET_NEVER_IN_QR", lbl.text())

        with tempfile.TemporaryDirectory() as tmp:
            png_path = os.path.join(tmp, "pairing_qr.png")
            self.assertTrue(dlg.qr_label.pixmap().save(png_path, "PNG"))
            decoded_text, err = read_qr_from_image(png_path)
            self.assertIsNone(err)
            self.assertIsNotNone(decoded_text)

        payload = json.loads(decoded_text)
        self.assertEqual(set(payload.keys()), {"turso_url", "read_only_token", "master_key"})
        self.assertEqual(payload["turso_url"], "https://kcm-prod.turso.io")
        self.assertEqual(payload["read_only_token"], "ro_MOBILE_READ_ONLY_TOKEN")
        self.assertEqual(payload["master_key"], key)
        self.assertNotIn("rw_SUPER_SECRET_NEVER_IN_QR", decoded_text)
        self.assertNotIn("rw_token", payload)
        self.assertNotIn("read_write_token", payload)

        # Missing RO token triggers warning and does not build dialog
        win.cloud_ro_token_edit.clear()
        with mock.patch.object(QMessageBox, "warning") as warn_mock:
            self.assertIsNone(win._build_pairing_qr_dialog())
            warn_mock.assert_called_once()

    def test_close_event_skips_memory_db(self):
        srv = self._new_server()
        store = InMemoryCredentialStore()
        key = generate_master_key()
        save_cloud_credentials(
            turso_url=srv.url,
            rw_token=srv.rw_token,
            ro_token=srv.ro_token,
            master_key=key,
            store=store,
        )
        db = Database(":memory:")
        db.set_setting("auto_cloud_sync_on_close", "1")
        win = self._new_window(db, store=store)

        win.close()
        self.assertEqual(srv.sql_log, [])

    def test_close_event_triggers_silent_sync_on_file_db_and_persists_status(self):
        srv = self._new_server(rw_token="rw-close-tok", ro_token="ro-close-tok")
        store = InMemoryCredentialStore()
        key = generate_master_key()
        save_cloud_credentials(
            turso_url=srv.url,
            rw_token="rw-close-tok",
            ro_token="ro-close-tok",
            master_key=key,
            store=store,
        )

        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "close_sync.db")
            archive_dir = os.path.join(tmp, "policy_pdfs")
            db = Database(db_path=db_path, archive_dir=archive_dir)
            db.add_customer("Mehmet", "Demir", "", "05339998877", "", "", 0.0, "06 DEF 06")
            db.set_setting("auto_cloud_sync_on_close", "1")

            win = self._new_window(db, store=store)
            with mock.patch.object(QMessageBox, "warning") as warn_mock, \
                 mock.patch.object(QMessageBox, "critical") as crit_mock:
                win.close()
                warn_mock.assert_not_called()
                crit_mock.assert_not_called()

            row = srv.conn.execute("SELECT nonce, payload FROM sync_snapshots WHERE id = 'latest'").fetchone()
            self.assertIsNotNone(row)
            snap = json.loads(gzip.decompress(decrypt_bytes(row[0], row[1], key)).decode("utf-8"))
            self.assertEqual(snap["customers"][0]["first_name"], "Mehmet")

            reopened = Database(db_path=db_path, archive_dir=archive_dir)
            try:
                self.assertTrue(bool(reopened.get_setting("last_cloud_sync_at")))
                self.assertIn("Başarılı", reopened.get_setting("last_cloud_sync_status"))
            finally:
                reopened.close()

    def test_close_event_offline_http500_timeout_and_double_close_resilience(self):
        srv = self._new_server(rw_token="rw-err-tok", ro_token="ro-err-tok")
        srv.force_http_status = 500
        store = InMemoryCredentialStore()
        key = generate_master_key()
        save_cloud_credentials(
            turso_url=srv.url,
            rw_token="rw-err-tok",
            ro_token="ro-err-tok",
            master_key=key,
            store=store,
        )

        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "err_close.db")
            archive_dir = os.path.join(tmp, "policy_pdfs")
            db = Database(db_path=db_path, archive_dir=archive_dir)
            db.set_setting("auto_cloud_sync_on_close", "1")
            win = self._new_window(db, store=store)
            win._cloud_sync_close_timeout = 0.2

            with mock.patch.object(QMessageBox, "warning") as warn_mock, \
                 mock.patch.object(QMessageBox, "critical") as crit_mock:
                win.close()
                # Double closeEvent must not raise sqlite3.ProgrammingError
                win.closeEvent(QtGui.QCloseEvent())
                warn_mock.assert_not_called()
                crit_mock.assert_not_called()

            with self.assertRaises(sqlite3.ProgrammingError):
                db.conn.execute("SELECT 1")

            # Also test slow server timeout on close does not hang
            srv.force_http_status = None
            srv.response_delay = 0.25
            db2 = Database(db_path=os.path.join(tmp, "slow_close.db"), archive_dir=archive_dir)
            db2.set_setting("auto_cloud_sync_on_close", "1")
            win2 = self._new_window(db2, store=store)
            win2._cloud_sync_close_timeout = 0.05
            win2.close()
            time.sleep(0.35)

    def test_close_event_waits_for_running_manual_sync_worker(self):
        srv = self._new_server(rw_token="rw-wait-tok", ro_token="ro-wait-tok")
        srv.response_delay = 0.25
        store = InMemoryCredentialStore()
        key = generate_master_key()

        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "worker_close.db")
            archive_dir = os.path.join(tmp, "policy_pdfs")
            db = Database(db_path=db_path, archive_dir=archive_dir)
            db.add_customer("Can", "Öztürk", "", "05301234567", "", "", 0.0, "")

            win = self._new_window(db, store=store)
            win.cloud_url_edit.setText(srv.url)
            win.cloud_rw_token_edit.setText("rw-wait-tok")
            win.cloud_ro_token_edit.setText("ro-wait-tok")
            win.cloud_master_key_edit.setText(key)

            win._sync_cloud_now()
            self.assertIsNotNone(win._cloud_sync_worker)
            win.close()
            self.assertIsNone(win._cloud_sync_worker)
            self.assertTrue(win._close_handled)
            row = srv.conn.execute("SELECT COUNT(*) FROM sync_snapshots").fetchone()[0]
            self.assertEqual(row, 1)


if __name__ == "__main__":
    unittest.main()
