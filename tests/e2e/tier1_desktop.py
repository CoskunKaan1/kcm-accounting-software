"""Tier 1 (Happy Path) Opaque-Box Desktop E2E Tests covering Features F1–F10 (55 tests)."""

from __future__ import annotations

import base64
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.e2e.helpers.fixtures import (
    IsolatedDesktopWorkspace,
    MemoryKeyringBackend,
    assert_no_unescaped_ampersands,
    dispose_main_window,
    dispose_qthread,
    get_qapp,
    make_pdf_bytes,
    seed_full_agency_db,
    use_memory_keyring,
)
from tests.e2e.mock_turso import MockTursoServer

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _tr_fold(text: str) -> str:
    return (
        (text or "")
        .replace("İ", "i")
        .replace("I", "ı")
        .replace("Ş", "ş")
        .replace("Ğ", "ğ")
        .replace("Ü", "ü")
        .replace("Ö", "ö")
        .replace("Ç", "ç")
        .lower()
    )


def _find_cloud_section_and_controls(win) -> dict:
    """
    Discover Category 4 ('Yedek & Güvenlik') cloud sync SectionCard and its controls
    defensively via widget hierarchy inspection rather than private attribute names.
    """
    from PyQt6 import QtWidgets
    from ui.widgets import SectionCard

    cat4 = win.settings_stack.widget(4)
    if cat4 is None:
        raise AssertionError("Settings Category 4 widget is missing")

    scroll_areas = cat4.findChildren(QtWidgets.QScrollArea)
    cloud_card = None
    for card in cat4.findChildren(SectionCard):
        title_txt = _tr_fold(card.title_lbl.text() if card.title_lbl else "")
        if "bulut" in title_txt and ("eşitleme" in title_txt or "mobil" in title_txt):
            cloud_card = card
            break

    if cloud_card is None:
        raise AssertionError(
            "Settings Category 4 does not contain a 'Bulut & Mobil Eşitleme' SectionCard"
        )

    # Map QLineEdit fields via QFormLayout labels, placeholders, or objectNames
    edits_with_labels: list[tuple[str, QtWidgets.QLineEdit]] = []
    for form in cloud_card.findChildren(QtWidgets.QFormLayout):
        for row in range(form.rowCount()):
            lbl_item = form.itemAt(row, QtWidgets.QFormLayout.ItemRole.LabelRole)
            fld_item = form.itemAt(row, QtWidgets.QFormLayout.ItemRole.FieldRole)
            lbl_txt = ""
            if lbl_item and lbl_item.widget() and isinstance(lbl_item.widget(), QtWidgets.QLabel):
                lbl_txt = lbl_item.widget().text()
            if fld_item and fld_item.widget():
                w = fld_item.widget()
                if isinstance(w, QtWidgets.QLineEdit):
                    edits_with_labels.append((lbl_txt, w))
                else:
                    for sub_edit in w.findChildren(QtWidgets.QLineEdit):
                        edits_with_labels.append((lbl_txt, sub_edit))

    seen_edit_ids = {id(e) for _, e in edits_with_labels}
    for edit in cloud_card.findChildren(QtWidgets.QLineEdit):
        if id(edit) not in seen_edit_ids:
            edits_with_labels.append(("", edit))

    url_edit = None
    rw_edit = None
    ro_edit = None
    key_edit = None
    for lbl_txt, edit in edits_with_labels:
        hint = _tr_fold(f"{lbl_txt} {edit.placeholderText()} {edit.objectName()} {edit.accessibleName()}")
        if any(k in hint for k in ("read-write", "read write", "yazma", "rw")):
            rw_edit = rw_edit or edit
        elif any(k in hint for k in ("read-only", "read only", "salt-okunur", "salt okunur", "okuma", "ro")):
            ro_edit = ro_edit or edit
        elif any(k in hint for k in ("anahtar", "master", "şifreleme", "key")):
            key_edit = key_edit or edit
        elif any(k in hint for k in ("url", "turso", "veritabanı", "adres")):
            url_edit = url_edit or edit

    buttons = cloud_card.findChildren(QtWidgets.QPushButton)
    gen_key_btn = None
    save_btn = None
    test_conn_btn = None
    sync_now_btn = None
    qr_btn = None
    for btn in buttons:
        btxt = _tr_fold(btn.text().replace("&&", "&"))
        if "anahtar" in btxt and ("üret" in btxt or "oluştur" in btxt):
            gen_key_btn = gen_key_btn or btn
        elif "test" in btxt:
            test_conn_btn = test_conn_btn or btn
        elif "qr" in btxt or "eşleştir" in btxt:
            qr_btn = qr_btn or btn
        elif "eşitle" in btxt and "otomatik" not in btxt:
            sync_now_btn = sync_now_btn or btn
        elif "kaydet" in btxt:
            save_btn = save_btn or btn

    auto_sync_chk = None
    for chk in cloud_card.findChildren(QtWidgets.QCheckBox):
        ctext = _tr_fold(chk.text())
        if "otomatik" in ctext and "eşitle" in ctext:
            auto_sync_chk = chk
            break

    status_labels: list[QtWidgets.QLabel] = []
    for lbl in cloud_card.findChildren(QtWidgets.QLabel):
        if lbl in (cloud_card.title_lbl, cloud_card.subtitle_lbl):
            continue
        ltxt = _tr_fold(lbl.text())
        if any(k in ltxt for k in ("son eşitleme", "durum", "hazır", "eşitle", "henüz")):
            status_labels.append(lbl)

    return {
        "cat4": cat4,
        "scroll_areas": scroll_areas,
        "card": cloud_card,
        "url_edit": url_edit,
        "rw_edit": rw_edit,
        "ro_edit": ro_edit,
        "key_edit": key_edit,
        "gen_key_btn": gen_key_btn,
        "save_btn": save_btn,
        "test_conn_btn": test_conn_btn,
        "sync_now_btn": sync_now_btn,
        "qr_btn": qr_btn,
        "auto_sync_chk": auto_sync_chk,
        "status_labels": status_labels,
        "all_buttons": buttons,
    }


def _extract_qr_pixmap_from_dialog(dlg) -> object | None:
    from PyQt6 import QtWidgets

    for lbl in dlg.findChildren(QtWidgets.QLabel):
        pm = lbl.pixmap()
        if pm is not None and not pm.isNull() and pm.width() >= 64 and pm.height() >= 64:
            return pm
    return None


def _process_events_until(predicate, timeout_ms: int = 4000) -> bool:
    app = get_qapp()
    deadline = time.monotonic() + (timeout_ms / 1000.0)
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.02)
    app.processEvents()
    return bool(predicate())


class Tier1DesktopF1DependenciesTests(unittest.TestCase):
    """F1: Desktop dependencies (`requirements.txt` & Python 3.11 runtime)."""

    def test_f1_t1_01_requirements_contains_cloud_sync_packages(self):
        req_path = os.path.join(BASE_DIR, "requirements.txt")
        with open(req_path, "r", encoding="utf-8") as f:
            lines = [ln.strip().lower() for ln in f if ln.strip() and not ln.strip().startswith("#")]
        joined = "\n".join(lines)
        for existing in ("pyqt6", "opencv-python", "numpy", "pillow", "pyzbar", "pypdf", "matplotlib"):
            self.assertIn(existing, joined)
        self.assertTrue(any(ln.startswith("cryptography") for ln in lines))
        self.assertTrue(any(ln.startswith("keyring") for ln in lines))
        self.assertTrue(any("qrcode" in ln and "pil" in ln for ln in lines))

    def test_f1_t1_02_cryptography_aesgcm_functional(self):
        code = (
            "import os; from cryptography.hazmat.primitives.ciphers.aead import AESGCM; "
            "k=os.urandom(32); n=os.urandom(12); pt=b'A'*64; "
            "ct=AESGCM(k).encrypt(n, pt, None); "
            "assert AESGCM(k).decrypt(n, ct, None) == pt"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=BASE_DIR,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_f1_t1_03_keyring_in_memory_backend_roundtrip(self):
        import keyring
        import keyring.backend

        class _LocalMemBackend(keyring.backend.KeyringBackend):
            priority = 1.0

            def __init__(self):
                self._store = {}

            def get_password(self, service, username):
                return self._store.get((service, username))

            def set_password(self, service, username, password):
                self._store[(service, username)] = password

            def delete_password(self, service, username):
                self._store.pop((service, username), None)

        prev = keyring.get_keyring()
        try:
            keyring.set_keyring(_LocalMemBackend())
            keyring.set_password("KCM_E2E_Test", "token", "secret-val-123")
            self.assertEqual(keyring.get_password("KCM_E2E_Test", "token"), "secret-val-123")
            keyring.delete_password("KCM_E2E_Test", "token")
            self.assertIsNone(keyring.get_password("KCM_E2E_Test", "token"))
        finally:
            keyring.set_keyring(prev)

    def test_f1_t1_04_qrcode_pil_generates_decodable_png(self):
        import qrcode
        from utils.qr_scanner import read_qr_from_image

        img = qrcode.make('{"ok":true}')
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        png_bytes = buf.getvalue()
        self.assertTrue(png_bytes.startswith(b"\x89PNG"))
        self.assertGreater(img.size[0], 0)
        self.assertGreater(img.size[1], 0)

        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "qr.png")
            with open(p, "wb") as f:
                f.write(png_bytes)
            val, err = read_qr_from_image(p)
            self.assertIsNone(err)
            self.assertEqual(val, '{"ok":true}')

    def test_f1_t1_05_existing_desktop_imports_unaffected(self):
        code = "import database.db, ui.main_window, utils.qr_scanner"
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=BASE_DIR,
            env=env,
            capture_output=True,
            text=True,
            timeout=25,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


class Tier1DesktopF2CryptoTests(unittest.TestCase):
    """F2: Desktop AES-256-GCM & hashing (`utils/crypto_sync.py`)."""

    def test_f2_t1_01_generate_master_key_unique_256bit_base64url(self):
        from utils.crypto_sync import generate_master_key

        keys = [generate_master_key() for _ in range(100)]
        self.assertEqual(len(set(keys)), 100)
        for k in keys:
            self.assertNotIn("+", k)
            self.assertNotIn("/", k)
            padded = k + ("=" * ((-len(k)) % 4))
            raw = base64.urlsafe_b64decode(padded.encode("ascii"))
            self.assertEqual(len(raw), 32)

    def test_f2_t1_02_encrypt_decrypt_utf8_json_roundtrip(self):
        from utils.crypto_sync import decrypt_bytes, encrypt_bytes, generate_master_key

        key = generate_master_key()
        pt = '{"müşteri":"İbrahim Şahin","tutar":1250.5}'.encode("utf-8")
        nonce, ct = encrypt_bytes(pt, key)
        self.assertEqual(len(nonce), 12)
        self.assertEqual(len(ct), len(pt) + 16)
        self.assertEqual(decrypt_bytes(nonce, ct, key), pt)

    def test_f2_t1_03_fresh_random_nonce_per_encryption(self):
        from utils.crypto_sync import decrypt_bytes, encrypt_bytes, generate_master_key

        key = generate_master_key()
        pt = "Aynı metin iki kez şifrelenir".encode("utf-8")
        n1, ct1 = encrypt_bytes(pt, key)
        n2, ct2 = encrypt_bytes(pt, key)
        self.assertNotEqual(n1, n2)
        self.assertNotEqual(ct1, ct2)
        self.assertEqual(decrypt_bytes(n1, ct1, key), pt)
        self.assertEqual(decrypt_bytes(n2, ct2, key), pt)

    def test_f2_t1_04_hash_rel_path_deterministic_sha256(self):
        from utils.crypto_sync import hash_rel_path

        rel = "musteri_1/34ABC12_Kasko.pdf"
        expected = hashlib.sha256(rel.encode("utf-8")).hexdigest()
        actual = hash_rel_path(rel)
        self.assertEqual(actual, expected)
        self.assertEqual(len(actual), 64)
        self.assertEqual(actual, actual.lower())

    def test_f2_t1_05_sha256_bytes_deterministic(self):
        from utils.crypto_sync import sha256_bytes

        expected = hashlib.sha256(b"hello world").hexdigest()
        self.assertEqual(sha256_bytes(b"hello world"), expected)

    def test_f2_t1_06_large_2mb_payload_roundtrip(self):
        from utils.crypto_sync import decrypt_bytes, encrypt_bytes, generate_master_key

        key = generate_master_key()
        pt = os.urandom(2 * 1024 * 1024)
        nonce, ct = encrypt_bytes(pt, key)
        self.assertEqual(decrypt_bytes(nonce, ct, key), pt)


class Tier1DesktopF3TursoClientTests(unittest.TestCase):
    """F3: Desktop Turso Hrana v2 client (`utils/turso_client.py`)."""

    def setUp(self):
        self.server = MockTursoServer().start()

    def tearDown(self):
        self.server.stop()

    def test_f3_t1_01_url_normalization_across_schemes(self):
        from utils.turso_client import build_pipeline_url

        self.assertEqual(build_pipeline_url("libsql://db.turso.io"), "https://db.turso.io/v2/pipeline")
        self.assertEqual(build_pipeline_url("https://db.turso.io/"), "https://db.turso.io/v2/pipeline")
        self.assertEqual(build_pipeline_url("http://127.0.0.1:8080"), "http://127.0.0.1:8080/v2/pipeline")

    def test_f3_t1_02_test_connection_succeeds_against_mock(self):
        from utils.turso_client import TursoClient

        client = TursoClient(self.server.base_url, "test-rw-token")
        ok, _ = client.test_connection()
        self.assertTrue(ok)
        self.assertTrue(
            any(
                entry["status"] == 200 and any("SELECT 1" in s.upper() for s in entry["sqls"])
                for entry in self.server.request_log
            )
        )

    def test_f3_t1_03_ensure_remote_schema_creates_three_tables(self):
        from utils.turso_client import TursoClient

        client = TursoClient(self.server.base_url, "test-rw-token")
        client.ensure_remote_schema()

        tables = {
            r[0]
            for r in self.server.query_db(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        self.assertEqual(
            tables,
            {"sync_snapshots", "encrypted_pdf_meta", "encrypted_pdf_chunks"},
        )
        snap_cols = [r[1] for r in self.server.query_db("PRAGMA table_info(sync_snapshots)")]
        meta_cols = [r[1] for r in self.server.query_db("PRAGMA table_info(encrypted_pdf_meta)")]
        chunk_cols = [r[1] for r in self.server.query_db("PRAGMA table_info(encrypted_pdf_chunks)")]
        self.assertEqual(snap_cols, ["id", "schema_version", "updated_at", "sha256", "nonce", "payload"])
        self.assertEqual(meta_cols, ["path_hash", "sha256", "total_chunks", "size_bytes", "updated_at"])
        self.assertEqual(chunk_cols, ["path_hash", "chunk_index", "nonce", "payload"])

    def test_f3_t1_04_typed_argument_roundtrip(self):
        from utils.turso_client import TursoClient

        client = TursoClient(self.server.base_url, "test-rw-token")
        client.execute(
            "CREATE TABLE t_types (id INTEGER PRIMARY KEY, n TEXT, i INTEGER, f REAL, t TEXT, b BLOB)"
        )
        self.server.clear_logs()
        client.execute(
            "INSERT INTO t_types (id, n, i, f, t, b) VALUES (?, ?, ?, ?, ?, ?)",
            (1, None, 42, 3.1415, "Türkçe İıŞş", b"\x00\xff\x80"),
        )
        wire_payload = json.loads(self.server.request_log[-1]["raw_body"])
        wire_args = wire_payload["requests"][0]["stmt"]["args"]
        self.assertEqual(wire_args[1], {"type": "null"})
        self.assertEqual(wire_args[2], {"type": "integer", "value": "42"})
        self.assertEqual(wire_args[3], {"type": "float", "value": 3.1415})
        self.assertEqual(wire_args[4], {"type": "text", "value": "Türkçe İıŞş"})
        self.assertEqual(wire_args[5]["type"], "blob")

        res = client.execute("SELECT n, i, f, t, b FROM t_types WHERE id = 1")
        row = res["rows"][0]
        self.assertIsNone(row[0])
        self.assertEqual(row[1], 42)
        self.assertAlmostEqual(row[2], 3.1415)
        self.assertEqual(row[3], "Türkçe İıŞş")
        self.assertEqual(row[4], b"\x00\xff\x80")

    def test_f3_t1_05_atomic_batch_execution_with_close_step(self):
        from utils.turso_client import TursoClient

        client = TursoClient(self.server.base_url, "test-rw-token")
        client.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, val TEXT)")
        self.server.clear_logs()
        results = client.execute_batch(
            [
                ("INSERT INTO items (id, val) VALUES (?, ?)", (1, "bir")),
                ("INSERT INTO items (id, val) VALUES (?, ?)", (2, "iki")),
                "SELECT id, val FROM items ORDER BY id",
            ]
        )
        self.assertEqual(len(self.server.request_log), 1)
        wire = json.loads(self.server.request_log[0]["raw_body"])
        self.assertEqual(wire["requests"][-1], {"type": "close"})
        self.assertEqual(results[2]["rows"], [[1, "bir"], [2, "iki"]])

    def test_f3_t1_06_ensure_remote_schema_idempotent(self):
        from utils.turso_client import TursoClient

        client = TursoClient(self.server.base_url, "test-rw-token")
        client.ensure_remote_schema()
        client.execute(
            "INSERT INTO sync_snapshots (id, schema_version, updated_at, sha256, nonce, payload) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("latest", 1, "2026-11-26T00:00:00Z", "abcd", b"1" * 12, b"2" * 20),
        )
        client.ensure_remote_schema()
        rows = self.server.query_db("SELECT id, sha256 FROM sync_snapshots")
        self.assertEqual(rows, [("latest", "abcd")])


class Tier1DesktopF4SnapshotTests(unittest.TestCase):
    """F4: Sanitized snapshot builder (`utils/cloud_sync.py`)."""

    def setUp(self):
        self.server = MockTursoServer().start()

    def tearDown(self):
        self.server.stop()

    def _creds(self, master_key: str):
        from utils.cloud_sync import CloudCredentials

        return CloudCredentials(
            turso_url=self.server.base_url,
            rw_token="test-rw-token",
            ro_token="test-ro-token",
            master_key=master_key,
        )

    def test_f4_t1_01_full_snapshot_export_and_remote_decryption_roundtrip(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import decrypt_bytes, generate_master_key

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            meta = seed_full_agency_db(ws.db, customer_count=4, with_pdfs=True, tmp_dir=ws.temp_dir)
            store = KeyringCredentialStore(backend=ws.keyring)
            res = sync_to_cloud(ws.db, creds=self._creds(key), store=store)
            self.assertTrue(res["success"], res)

            rows = self.server.query_db(
                "SELECT id, schema_version, updated_at, sha256, nonce, payload FROM sync_snapshots"
            )
            self.assertEqual(len(rows), 1)
            snap_id, ver, _, _, nonce, payload = rows[0]
            self.assertEqual(snap_id, "latest")
            self.assertEqual(ver, 1)

            raw_json = gzip.decompress(decrypt_bytes(nonce, payload, key))
            snap = json.loads(raw_json.decode("utf-8"))
            self.assertEqual(len(snap["customers"]), len(meta["customer_ids"]))
            self.assertGreaterEqual(len(snap["transactions"]), len(meta["transaction_ids"]))
            self.assertEqual(len(snap["external_policies"]), len(meta["external_policy_ids"]))
            self.assertGreaterEqual(len(snap["policy_installments"]), 2)
            self.assertEqual(len(snap["customer_documents"]), len(meta["document_ids"]))
            self.assertEqual(len(snap["exchange_rates"]), 3)

    def test_f4_t1_02_zero_knowledge_ciphertext_has_no_canary_pii(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import generate_master_key

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            seed_full_agency_db(ws.db, customer_count=3, with_pdfs=True, tmp_dir=ws.temp_dir)
            res = sync_to_cloud(
                ws.db, creds=self._creds(key), store=KeyringCredentialStore(backend=ws.keyring)
            )
            self.assertTrue(res["success"], res)

            row = self.server.query_db(
                "SELECT id, updated_at, sha256, nonce, payload FROM sync_snapshots WHERE id='latest'"
            )[0]
            raw_blob = b"".join(
                x.encode("utf-8") if isinstance(x, str) else bytes(x) for x in row
            )
            for needle in ("İbrahim", "Şahin", "10000000146", "34 KCM 99", "05321112233"):
                self.assertNotIn(needle.encode("utf-8"), raw_blob)

    def test_f4_t1_03_snapshot_sha256_integrity(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import decrypt_bytes, generate_master_key, sha256_bytes

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            seed_full_agency_db(ws.db, customer_count=2, with_pdfs=False)
            sync_to_cloud(
                ws.db, creds=self._creds(key), store=KeyringCredentialStore(backend=ws.keyring)
            )
            sha_remote, nonce, payload = self.server.query_db(
                "SELECT sha256, nonce, payload FROM sync_snapshots WHERE id='latest'"
            )[0]
            raw_json = gzip.decompress(decrypt_bytes(nonce, payload, key))
            self.assertEqual(sha256_bytes(raw_json), sha_remote)

    def test_f4_t1_04_agency_profile_canonical_keys_exported(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import decrypt_bytes, generate_master_key

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            seed_full_agency_db(ws.db, customer_count=1, with_pdfs=False)
            sync_to_cloud(
                ws.db, creds=self._creds(key), store=KeyringCredentialStore(backend=ws.keyring)
            )
            nonce, payload = self.server.query_db(
                "SELECT nonce, payload FROM sync_snapshots WHERE id='latest'"
            )[0]
            snap = json.loads(gzip.decompress(decrypt_bytes(nonce, payload, key)).decode("utf-8"))
            self.assertEqual(
                set(snap["agency_profile"].keys()),
                {
                    "agency_name",
                    "agency_levha_no",
                    "agency_tax_office",
                    "agency_tax_no",
                    "agency_phone",
                    "agency_address",
                    "agency_pdf_footer",
                },
            )
            self.assertEqual(snap["agency_profile"]["agency_levha_no"], "T2026-9988")

    def test_f4_t1_05_allowlisted_settings_exported_accurately(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import decrypt_bytes, generate_master_key

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            meta = seed_full_agency_db(ws.db, customer_count=1, with_pdfs=False)
            sync_to_cloud(
                ws.db, creds=self._creds(key), store=KeyringCredentialStore(backend=ws.keyring)
            )
            nonce, payload = self.server.query_db(
                "SELECT nonce, payload FROM sync_snapshots WHERE id='latest'"
            )[0]
            snap = json.loads(gzip.decompress(decrypt_bytes(nonce, payload, key)).decode("utf-8"))
            self.assertEqual(snap["settings"], meta["safe_settings"])

    def test_f4_t1_06_subsequent_sync_overwrites_latest_atomically(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import decrypt_bytes, generate_master_key

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            seed_full_agency_db(ws.db, customer_count=2, with_pdfs=False)
            store = KeyringCredentialStore(backend=ws.keyring)
            sync_to_cloud(ws.db, creds=self._creds(key), store=store)
            sha1 = self.server.query_db("SELECT sha256 FROM sync_snapshots")[0][0]

            ws.db.add_customer("Yeni", "Müşteri", "55555555555", "05390001122", "", "", 0.0)
            sync_to_cloud(ws.db, creds=self._creds(key), store=store)
            rows = self.server.query_db("SELECT id, sha256, nonce, payload FROM sync_snapshots")
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0][0], "latest")
            self.assertNotEqual(rows[0][1], sha1)
            snap = json.loads(gzip.decompress(decrypt_bytes(rows[0][2], rows[0][3], key)).decode("utf-8"))
            self.assertEqual(len(snap["customers"]), 3)


class Tier1DesktopF5PdfSyncTests(unittest.TestCase):
    """F5: Incremental chunked PDF sync (`utils/cloud_sync.py`)."""

    def setUp(self):
        self.server = MockTursoServer().start()

    def tearDown(self):
        self.server.stop()

    def _creds(self, master_key: str):
        from utils.cloud_sync import CloudCredentials

        return CloudCredentials(
            turso_url=self.server.base_url,
            rw_token="test-rw-token",
            ro_token="test-ro-token",
            master_key=master_key,
        )

    def _reassemble_remote_pdf(self, rel_path: str, key: str) -> bytes:
        from utils.crypto_sync import decrypt_bytes, hash_rel_path

        ph = hash_rel_path(rel_path)
        chunks = self.server.query_db(
            "SELECT nonce, payload FROM encrypted_pdf_chunks WHERE path_hash=? ORDER BY chunk_index ASC",
            (ph,),
        )
        return b"".join(decrypt_bytes(n, p, key) for n, p in chunks)

    def test_f5_t1_01_customer_document_pdf_upload_and_reassembly(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import generate_master_key, hash_rel_path, sha256_bytes

        key = generate_master_key()
        pdf_data = make_pdf_bytes(102_400, seed=b"DOC100K")
        with IsolatedDesktopWorkspace() as ws:
            cid = ws.db.add_customer("Ali", "Demir", "", "05321110001", "", "", 0.0)
            src = os.path.join(ws.temp_dir, "doc.pdf")
            with open(src, "wb") as f:
                f.write(pdf_data)
            doc_id = ws.db.add_customer_document(cid, src, title="Poliçe")
            rel_path = ws.db.get_customer_document(doc_id)["rel_path"]

            res = sync_to_cloud(ws.db, creds=self._creds(key), store=KeyringCredentialStore(ws.keyring))
            self.assertTrue(res["success"])

            ph = hash_rel_path(rel_path)
            meta = self.server.query_db(
                "SELECT sha256, total_chunks, size_bytes FROM encrypted_pdf_meta WHERE path_hash=?",
                (ph,),
            )[0]
            self.assertEqual(meta, (sha256_bytes(pdf_data), 1, 102_400))
            self.assertEqual(self._reassemble_remote_pdf(rel_path, key), pdf_data)

    def test_f5_t1_02_external_policy_pdf_upload_and_reassembly(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import generate_master_key, hash_rel_path, sha256_bytes

        key = generate_master_key()
        pdf_data = make_pdf_bytes(204_800, seed=b"EXT200K")
        with IsolatedDesktopWorkspace() as ws:
            src = os.path.join(ws.temp_dir, "ext.pdf")
            with open(src, "wb") as f:
                f.write(pdf_data)
            ep_id = ws.db.add_external_policy("Ayşe Yılmaz", policy_no="EXT-9", source_pdf_path=src)
            rel_path = ws.db.conn.execute(
                "SELECT pdf_rel_path FROM external_policies WHERE id=?", (ep_id,)
            ).fetchone()[0]

            res = sync_to_cloud(ws.db, creds=self._creds(key), store=KeyringCredentialStore(ws.keyring))
            self.assertTrue(res["success"])
            ph = hash_rel_path(rel_path)
            meta = self.server.query_db(
                "SELECT sha256, total_chunks, size_bytes FROM encrypted_pdf_meta WHERE path_hash=?",
                (ph,),
            )[0]
            self.assertEqual(meta, (sha256_bytes(pdf_data), 1, 204_800))
            self.assertEqual(self._reassemble_remote_pdf(rel_path, key), pdf_data)

    def test_f5_t1_03_multi_chunk_512kb_splitting_with_distinct_nonces(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import generate_master_key, hash_rel_path

        key = generate_master_key()
        pdf_data = make_pdf_bytes(1_150_000, seed=b"BIGPDF")
        with IsolatedDesktopWorkspace() as ws:
            cid = ws.db.add_customer("Veli", "Kaya", "", "05321110002", "", "", 0.0)
            src = os.path.join(ws.temp_dir, "big.pdf")
            with open(src, "wb") as f:
                f.write(pdf_data)
            doc_id = ws.db.add_customer_document(cid, src, title="Büyük PDF")
            rel_path = ws.db.get_customer_document(doc_id)["rel_path"]

            sync_to_cloud(ws.db, creds=self._creds(key), store=KeyringCredentialStore(ws.keyring))
            ph = hash_rel_path(rel_path)
            total_chunks = self.server.query_db(
                "SELECT total_chunks FROM encrypted_pdf_meta WHERE path_hash=?", (ph,)
            )[0][0]
            self.assertEqual(total_chunks, 3)

            chunk_rows = self.server.query_db(
                "SELECT chunk_index, nonce FROM encrypted_pdf_chunks WHERE path_hash=? ORDER BY chunk_index ASC",
                (ph,),
            )
            self.assertEqual([r[0] for r in chunk_rows], [0, 1, 2])
            nonces = [r[1] for r in chunk_rows]
            self.assertEqual(len(set(nonces)), 3)
            self.assertTrue(all(len(n) == 12 for n in nonces))
            self.assertEqual(self._reassemble_remote_pdf(rel_path, key), pdf_data)

    def test_f5_t1_04_incremental_skip_when_pdf_unchanged(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import generate_master_key

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            seed_full_agency_db(ws.db, customer_count=2, with_pdfs=True, tmp_dir=ws.temp_dir)
            store = KeyringCredentialStore(ws.keyring)
            creds = self._creds(key)
            res1 = sync_to_cloud(ws.db, creds=creds, store=store)
            self.assertGreater(res1["pdf_uploaded"], 0)

            self.server.clear_logs()
            res2 = sync_to_cloud(ws.db, creds=creds, store=store)
            self.assertEqual(res2["pdf_uploaded"], 0)
            self.assertEqual(res2["pdf_skipped"], res1["pdf_total"])

            all_sqls = [s for entry in self.server.request_log for s in entry["sqls"]]
            self.assertFalse(
                any("INSERT" in s.upper() and "encrypted_pdf_" in s for s in all_sqls)
            )

    def test_f5_t1_05_incremental_reupload_when_pdf_changes(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import generate_master_key, hash_rel_path, sha256_bytes

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            cid = ws.db.add_customer("Deniz", "Ak", "", "05321110003", "", "", 0.0)
            src = os.path.join(ws.temp_dir, "edit.pdf")
            with open(src, "wb") as f:
                f.write(make_pdf_bytes(4096, seed=b"V1"))
            doc_id = ws.db.add_customer_document(cid, src, title="V1")
            rel_path = ws.db.get_customer_document(doc_id)["rel_path"]
            store = KeyringCredentialStore(ws.keyring)
            creds = self._creds(key)
            sync_to_cloud(ws.db, creds=creds, store=store)

            new_bytes = make_pdf_bytes(8192, seed=b"V2")
            abs_path = ws.db.resolve_document_path(rel_path)
            with open(abs_path, "wb") as f:
                f.write(new_bytes)

            res2 = sync_to_cloud(ws.db, creds=creds, store=store)
            self.assertEqual(res2["pdf_uploaded"], 1)
            ph = hash_rel_path(rel_path)
            remote_sha = self.server.query_db(
                "SELECT sha256 FROM encrypted_pdf_meta WHERE path_hash=?", (ph,)
            )[0][0]
            self.assertEqual(remote_sha, sha256_bytes(new_bytes))
            self.assertEqual(self._reassemble_remote_pdf(rel_path, key), new_bytes)

    def test_f5_t1_06_deleted_pdf_cleaned_up_on_remote(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import generate_master_key, hash_rel_path

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            cid = ws.db.add_customer("Ece", "Kara", "", "05321110004", "", "", 0.0)
            src = os.path.join(ws.temp_dir, "del.pdf")
            with open(src, "wb") as f:
                f.write(make_pdf_bytes(4096, seed=b"DEL"))
            doc_id = ws.db.add_customer_document(cid, src, title="Silinecek")
            rel_path = ws.db.get_customer_document(doc_id)["rel_path"]
            store = KeyringCredentialStore(ws.keyring)
            creds = self._creds(key)
            sync_to_cloud(ws.db, creds=creds, store=store)

            ws.db.delete_customer_document(doc_id)
            res2 = sync_to_cloud(ws.db, creds=creds, store=store)
            self.assertEqual(res2["pdf_deleted"], 1)
            ph = hash_rel_path(rel_path)
            self.assertEqual(
                self.server.query_db("SELECT COUNT(*) FROM encrypted_pdf_meta WHERE path_hash=?", (ph,))[0][0],
                0,
            )
            self.assertEqual(
                self.server.query_db("SELECT COUNT(*) FROM encrypted_pdf_chunks WHERE path_hash=?", (ph,))[0][0],
                0,
            )


class Tier1DesktopF6CredentialsAndWorkerTests(unittest.TestCase):
    """F6: Keyring credential storage & QThread worker (`utils/cloud_sync.py`)."""

    def test_f6_t1_01_save_and_load_credentials_via_memory_keyring(self):
        from utils.cloud_sync import (
            CloudCredentials,
            KeyringCredentialStore,
            load_cloud_credentials,
            save_cloud_credentials,
        )
        from utils.crypto_sync import generate_master_key

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            store = KeyringCredentialStore(backend=ws.keyring)
            creds = CloudCredentials(
                turso_url="libsql://kcm-agency.turso.io",
                rw_token="rw-secret-1",
                ro_token="ro-public-1",
                master_key=key,
            )
            save_cloud_credentials(creds, store=store)
            loaded = load_cloud_credentials(store=store)
            self.assertEqual(loaded, creds)
            all_settings = ws.db.get_all_settings()
            joined = json.dumps(all_settings)
            self.assertNotIn("rw-secret-1", joined)
            self.assertNotIn("ro-public-1", joined)
            self.assertNotIn(key, joined)

    def test_f6_t1_02_overwrite_and_clear_credentials_in_keyring(self):
        from utils.cloud_sync import (
            CloudCredentials,
            KeyringCredentialStore,
            clear_cloud_credentials,
            load_cloud_credentials,
            save_cloud_credentials,
        )
        from utils.crypto_sync import generate_master_key

        kr = MemoryKeyringBackend()
        store = KeyringCredentialStore(backend=kr)
        c1 = CloudCredentials("https://a.turso.io", "rw1", "ro1", generate_master_key())
        c2 = CloudCredentials("https://b.turso.io", "rw2", "ro2", generate_master_key())
        save_cloud_credentials(c1, store=store)
        save_cloud_credentials(c2, store=store)
        self.assertEqual(load_cloud_credentials(store=store), c2)

        clear_cloud_credentials(store=store)
        cleared = load_cloud_credentials(store=store)
        self.assertEqual(cleared, CloudCredentials())

    def test_f6_t1_03_non_ui_importability_without_qapplication(self):
        proc = subprocess.run(
            [sys.executable, "-c", "import sys, utils.cloud_sync; assert 'PyQt6' not in sys.modules"],
            cwd=BASE_DIR,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_f6_t1_04_qthread_worker_executes_async_and_emits_result(self):
        from PyQt6 import QtCore
        from utils.cloud_sync import CloudCredentials, KeyringCredentialStore, create_cloud_sync_worker
        from utils.crypto_sync import generate_master_key

        get_qapp()
        key = generate_master_key()
        with MockTursoServer() as server, IsolatedDesktopWorkspace() as ws:
            seed_full_agency_db(ws.db, customer_count=2, with_pdfs=True, tmp_dir=ws.temp_dir)
            creds = CloudCredentials(server.base_url, "test-rw-token", "test-ro-token", key)
            worker = create_cloud_sync_worker(
                ws.db, creds=creds, store=KeyringCredentialStore(ws.keyring)
            )
            results = []
            loop = QtCore.QEventLoop()
            worker.result_ready.connect(lambda r: (results.append(r), loop.quit()))
            timer = QtCore.QTimer()
            timer.setSingleShot(True)
            timer.timeout.connect(loop.quit)
            timer.start(5000)
            try:
                worker.start()
                loop.exec()
            finally:
                timer.stop()
                timer.deleteLater()
                dispose_qthread(worker, wait_ms=5000)

            self.assertEqual(len(results), 1)
            self.assertTrue(results[0]["success"], results[0])
            self.assertEqual(server.query_db("SELECT COUNT(*) FROM sync_snapshots")[0][0], 1)

    def test_f6_t1_05_worker_thread_safe_with_file_backed_db(self):
        from PyQt6 import QtCore
        from utils.cloud_sync import CloudCredentials, KeyringCredentialStore, create_cloud_sync_worker
        from utils.crypto_sync import generate_master_key

        get_qapp()
        key = generate_master_key()
        with MockTursoServer() as server, IsolatedDesktopWorkspace(in_memory=False) as ws:
            seed_full_agency_db(ws.db, customer_count=3, with_pdfs=True, tmp_dir=ws.temp_dir)
            creds = CloudCredentials(server.base_url, "test-rw-token", "test-ro-token", key)
            worker = create_cloud_sync_worker(
                ws.db, creds=creds, store=KeyringCredentialStore(ws.keyring)
            )
            results = []
            loop = QtCore.QEventLoop()
            worker.result_ready.connect(lambda r: (results.append(r), loop.quit()))
            timer = QtCore.QTimer()
            timer.setSingleShot(True)
            timer.timeout.connect(loop.quit)
            timer.start(5000)
            try:
                worker.start()
                # UI thread continues reading DB while worker executes on background thread
                customers = ws.db.list_customers()
                self.assertEqual(len(customers), 3)
                loop.exec()
            finally:
                timer.stop()
                timer.deleteLater()
                dispose_qthread(worker, wait_ms=5000)

            self.assertEqual(len(results), 1)
            self.assertTrue(results[0]["success"], results[0])


class Tier1DesktopF7CloudUnitSuiteTests(unittest.TestCase):
    """F7: Desktop cloud unit/mock test suite (`tests/test_cloud_sync.py`)."""

    def test_f7_t1_01_test_cloud_sync_runs_cleanly_in_isolation(self):
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "tests/test_cloud_sync.py", "-v"],
            cwd=BASE_DIR,
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
        combined = proc.stdout + "\n" + proc.stderr
        m = re.search(r"Ran (\d+) tests?", combined)
        self.assertIsNotNone(m, combined)
        self.assertGreaterEqual(int(m.group(1)), 5)

    def test_f7_t1_02_test_cloud_sync_passes_alongside_test_suite(self):
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"],
            cwd=BASE_DIR,
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
            capture_output=True,
            text=True,
            timeout=45,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)

    def test_f7_t1_03_no_mutation_of_live_customers_db_or_policy_pdfs(self):
        live_db = os.path.join(BASE_DIR, "customers.db")
        live_pdfs = os.path.join(BASE_DIR, "policy_pdfs")

        def _snapshot_tree(path: str):
            if os.path.isfile(path):
                st = os.stat(path)
                return [("file", st.st_mtime_ns, st.st_size)]
            if os.path.isdir(path):
                out = []
                for root, _, files in os.walk(path):
                    for fn in sorted(files):
                        fp = os.path.join(root, fn)
                        st = os.stat(fp)
                        out.append((os.path.relpath(fp, path), st.st_mtime_ns, st.st_size))
                return out
            return None

        before_db = _snapshot_tree(live_db)
        before_pdfs = _snapshot_tree(live_pdfs)

        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "tests/test_cloud_sync.py"],
            cwd=BASE_DIR,
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(_snapshot_tree(live_db), before_db)
        self.assertEqual(_snapshot_tree(live_pdfs), before_pdfs)

    def test_f7_t1_04_suite_passes_offline_under_15s(self):
        t0 = time.monotonic()
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "tests/test_cloud_sync.py"],
            cwd=BASE_DIR,
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
            capture_output=True,
            text=True,
            timeout=20,
        )
        elapsed = time.monotonic() - t0
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertLess(elapsed, 15.0)

    def test_f7_t1_05_ast_and_icon_compliance_passes(self):
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "unittest",
                "tests.test_suite.ParserTemplateAndStaticTests.test_all_python_files_ast_and_svg_icons_exist",
            ],
            cwd=BASE_DIR,
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
            capture_output=True,
            text=True,
            timeout=25,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)


class Tier1DesktopF8SettingsUITests(unittest.TestCase):
    """F8: Desktop Settings UI ('Bulut & Mobil Eşitleme')."""

    def _open_settings_cat4(self, db, keyring_backend=None):
        from ui.main_window import MainWindow
        from utils.cloud_sync import KeyringCredentialStore

        get_qapp()
        store = KeyringCredentialStore(backend=keyring_backend) if keyring_backend is not None else None
        win = MainWindow(db=db, credential_store=store)
        win.sidebar_nav._on_nav_clicked(6)
        win.settings_nav_list.setCurrentRow(4)
        get_qapp().processEvents()
        return win

    def test_f8_t1_01_five_nav_categories_and_category4_scrollable_cloud_card(self):
        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            win = self._open_settings_cat4(ws.db, ws.keyring)
            try:
                self.assertEqual(win.settings_nav_list.count(), 5)
                controls = _find_cloud_section_and_controls(win)
                self.assertGreaterEqual(len(controls["scroll_areas"]), 1)
                self.assertIsNotNone(controls["card"])
            finally:
                dispose_main_window(win)

    def test_f8_t1_02_sensitive_fields_password_masked(self):
        from PyQt6 import QtWidgets

        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            win = self._open_settings_cat4(ws.db, ws.keyring)
            try:
                controls = _find_cloud_section_and_controls(win)
                for field_name in ("url_edit", "rw_edit", "ro_edit", "key_edit"):
                    self.assertIsNotNone(controls[field_name], f"Missing {field_name}")
                for secret_field in ("rw_edit", "ro_edit", "key_edit"):
                    self.assertEqual(
                        controls[secret_field].echoMode(),
                        QtWidgets.QLineEdit.EchoMode.Password,
                        f"{secret_field} must use EchoMode.Password",
                    )
            finally:
                dispose_main_window(win)

    def test_f8_t1_03_generate_key_button_populates_valid_32b_key(self):
        from PyQt6 import QtWidgets

        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            win = self._open_settings_cat4(ws.db, ws.keyring)
            try:
                controls = _find_cloud_section_and_controls(win)
                btn = controls["gen_key_btn"]
                key_edit = controls["key_edit"]
                self.assertIsNotNone(btn)
                self.assertIsNotNone(key_edit)
                with mock.patch.object(QtWidgets.QMessageBox, "information"), mock.patch.object(
                    QtWidgets.QMessageBox, "warning"
                ), mock.patch.object(
                    QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.StandardButton.Yes
                ):
                    btn.click()
                    get_qapp().processEvents()
                val = key_edit.text().strip()
                self.assertTrue(val)
                padded = val + ("=" * ((-len(val)) % 4))
                self.assertEqual(len(base64.urlsafe_b64decode(padded.encode("ascii"))), 32)
            finally:
                dispose_main_window(win)

    def test_f8_t1_04_save_credentials_and_test_connection_via_ui(self):
        from PyQt6 import QtWidgets

        with MockTursoServer() as server, IsolatedDesktopWorkspace() as ws, use_memory_keyring(
            ws.keyring
        ):
            win = self._open_settings_cat4(ws.db, ws.keyring)
            try:
                controls = _find_cloud_section_and_controls(win)
                with mock.patch.object(QtWidgets.QMessageBox, "information"), mock.patch.object(
                    QtWidgets.QMessageBox, "warning"
                ), mock.patch.object(QtWidgets.QMessageBox, "critical"), mock.patch.object(
                    QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.StandardButton.Yes
                ):
                    controls["gen_key_btn"].click()
                    controls["url_edit"].setText(server.base_url)
                    controls["rw_edit"].setText("test-rw-token")
                    controls["ro_edit"].setText("test-ro-token")
                    gen_key = controls["key_edit"].text().strip()

                    controls["save_btn"].click()
                    get_qapp().processEvents()

                    self.assertIn(server.base_url, "".join(ws.keyring.data.values()))
                    self.assertIn("test-rw-token", "".join(ws.keyring.data.values()))
                    self.assertIn("test-ro-token", "".join(ws.keyring.data.values()))
                    self.assertIn(gen_key, "".join(ws.keyring.data.values()))

                    server.clear_logs()
                    controls["test_conn_btn"].click()
                    ok = _process_events_until(
                        lambda: any(
                            any("SELECT 1" in s.upper() for s in e["sqls"])
                            for e in server.request_log
                        ),
                        timeout_ms=4000,
                    )
                    self.assertTrue(ok, f"Expected SELECT 1 in server log: {server.request_log}")
                    _process_events_until(
                        lambda: controls["test_conn_btn"].isEnabled(),
                        timeout_ms=2000,
                    )
            finally:
                dispose_main_window(win)

    def test_f8_t1_05_sync_now_updates_remote_and_status_label(self):
        from PyQt6 import QtWidgets

        with MockTursoServer() as server, IsolatedDesktopWorkspace() as ws, use_memory_keyring(
            ws.keyring
        ):
            seed_full_agency_db(ws.db, customer_count=2, with_pdfs=False)
            win = self._open_settings_cat4(ws.db, ws.keyring)
            try:
                controls = _find_cloud_section_and_controls(win)
                with mock.patch.object(QtWidgets.QMessageBox, "information"), mock.patch.object(
                    QtWidgets.QMessageBox, "warning"
                ), mock.patch.object(QtWidgets.QMessageBox, "critical"), mock.patch.object(
                    QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.StandardButton.Yes
                ):
                    controls["gen_key_btn"].click()
                    controls["url_edit"].setText(server.base_url)
                    controls["rw_edit"].setText("test-rw-token")
                    controls["ro_edit"].setText("test-ro-token")
                    before_texts = [lbl.text() for lbl in controls["status_labels"]]

                    controls["save_btn"].click()
                    get_qapp().processEvents()
                    controls["sync_now_btn"].click()
                    ok = _process_events_until(
                        lambda: bool(
                            server.query_db(
                                "SELECT name FROM sqlite_master WHERE type='table' AND name='sync_snapshots'"
                            )
                            and server.query_db("SELECT COUNT(*) FROM sync_snapshots")[0][0] == 1
                        ),
                        timeout_ms=6000,
                    )
                    self.assertTrue(ok, "Expected encrypted snapshot uploaded via UI Sync Now")

                _process_events_until(
                    lambda: [lbl.text() for lbl in controls["status_labels"]] != before_texts
                    and controls["sync_now_btn"].isEnabled(),
                    timeout_ms=3000,
                )
                after_texts = [lbl.text() for lbl in controls["status_labels"]]
                self.assertNotEqual(after_texts, before_texts)
            finally:
                dispose_main_window(win)

    def test_f8_t1_06_auto_sync_checkbox_persists_setting(self):
        from PyQt6 import QtWidgets

        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            win = self._open_settings_cat4(ws.db, ws.keyring)
            try:
                controls = _find_cloud_section_and_controls(win)
                chk = controls["auto_sync_chk"]
                self.assertIsNotNone(chk)
                with mock.patch.object(QtWidgets.QMessageBox, "information"), mock.patch.object(
                    QtWidgets.QMessageBox, "warning"
                ), mock.patch.object(QtWidgets.QMessageBox, "critical"):
                    chk.setChecked(True)
                    controls["save_btn"].click()
                    get_qapp().processEvents()
                    self.assertEqual(ws.db.get_setting("auto_cloud_sync_on_close"), "1")

                    chk.setChecked(False)
                    controls["save_btn"].click()
                    get_qapp().processEvents()
                    self.assertEqual(ws.db.get_setting("auto_cloud_sync_on_close"), "0")
            finally:
                dispose_main_window(win)


class Tier1DesktopF9QrPairingTests(unittest.TestCase):
    """F9: QR pairing dialog (never includes RW token)."""

    def _open_settings_cat4(self, db, keyring_backend):
        from ui.main_window import MainWindow
        from utils.cloud_sync import KeyringCredentialStore

        get_qapp()
        win = MainWindow(db=db, credential_store=KeyringCredentialStore(backend=keyring_backend))
        win.sidebar_nav._on_nav_clicked(6)
        win.settings_nav_list.setCurrentRow(4)
        get_qapp().processEvents()
        return win

    def _open_qr_and_inspect(self, win, qr_btn, out_dir: str):
        from PyQt6 import QtCore, QtWidgets
        from utils.qr_scanner import read_qr_from_image

        observed: dict = {"opened": False, "decoded": None, "err": None, "button_count": 0}
        deadline = time.monotonic() + 3.0

        timer = QtCore.QTimer()
        timer.setInterval(20)

        def _on_modal():
            dlg = QtWidgets.QApplication.activeModalWidget()
            if dlg is None:
                for d in win.findChildren(QtWidgets.QDialog):
                    if d.isVisible():
                        dlg = d
                        break
            if dlg is not None and isinstance(dlg, QtWidgets.QDialog):
                timer.stop()
                observed["opened"] = True
                observed["button_count"] = len(dlg.findChildren(QtWidgets.QPushButton))
                pm = _extract_qr_pixmap_from_dialog(dlg)
                observed["has_pixmap"] = pm is not None
                if pm is not None:
                    qr_png = os.path.join(out_dir, "dialog_qr.png")
                    pm.save(qr_png, "PNG")
                    val, err = read_qr_from_image(qr_png)
                    observed["decoded"] = val
                    observed["err"] = err
                dlg.accept()
            elif time.monotonic() > deadline:
                timer.stop()

        timer.timeout.connect(_on_modal)
        timer.start()
        try:
            with mock.patch.object(QtWidgets.QMessageBox, "warning") as warn_mock, mock.patch.object(
                QtWidgets.QMessageBox, "information"
            ), mock.patch.object(QtWidgets.QMessageBox, "critical"):
                qr_btn.click()
                get_qapp().processEvents()
                observed["warnings"] = [c.args for c in warn_mock.call_args_list]
        finally:
            timer.stop()
            timer.deleteLater()
            get_qapp().processEvents()
        return observed

    def test_f9_t1_01_qr_pairing_dialog_opens_with_valid_config(self):
        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            from utils.crypto_sync import generate_master_key

            win = self._open_settings_cat4(ws.db, ws.keyring)
            try:
                controls = _find_cloud_section_and_controls(win)
                controls["url_edit"].setText("https://agency.turso.io")
                controls["rw_edit"].setText("rw_secret")
                controls["ro_edit"].setText("ro_secret")
                controls["key_edit"].setText(generate_master_key())
                obs = self._open_qr_and_inspect(win, controls["qr_btn"], ws.temp_dir)
                self.assertTrue(obs["opened"])
                self.assertTrue(obs.get("has_pixmap"))
            finally:
                dispose_main_window(win)

    def test_f9_t1_02_decoded_qr_payload_contains_exact_three_keys(self):
        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            from utils.crypto_sync import generate_master_key

            key = generate_master_key()
            win = self._open_settings_cat4(ws.db, ws.keyring)
            try:
                controls = _find_cloud_section_and_controls(win)
                controls["url_edit"].setText("https://kcm-sync.turso.io")
                controls["rw_edit"].setText("RW_PRIVATE_TOKEN")
                controls["ro_edit"].setText("RO_MOBILE_TOKEN")
                controls["key_edit"].setText(key)
                obs = self._open_qr_and_inspect(win, controls["qr_btn"], ws.temp_dir)
                self.assertIsNotNone(obs["decoded"], obs)
                parsed = json.loads(obs["decoded"])
                self.assertEqual(set(parsed.keys()), {"turso_url", "read_only_token", "master_key"})
                self.assertEqual(parsed["turso_url"], "https://kcm-sync.turso.io")
                self.assertEqual(parsed["read_only_token"], "RO_MOBILE_TOKEN")
                self.assertEqual(parsed["master_key"], key)
            finally:
                dispose_main_window(win)

    def test_f9_t1_03_rw_token_never_appears_in_qr_payload(self):
        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            from utils.crypto_sync import generate_master_key

            win = self._open_settings_cat4(ws.db, ws.keyring)
            try:
                controls = _find_cloud_section_and_controls(win)
                controls["url_edit"].setText("https://kcm-sync.turso.io")
                controls["rw_edit"].setText("RW_SECRET_DO_NOT_LEAK")
                controls["ro_edit"].setText("RO_PUBLIC_MOBILE")
                controls["key_edit"].setText(generate_master_key())
                obs = self._open_qr_and_inspect(win, controls["qr_btn"], ws.temp_dir)
                self.assertIsNotNone(obs["decoded"], obs)
                self.assertNotIn("RW_SECRET_DO_NOT_LEAK", obs["decoded"])
                self.assertNotIn("read_write_token", obs["decoded"])
                self.assertNotIn("rw_token", obs["decoded"])
            finally:
                dispose_main_window(win)

    def test_f9_t1_04_qr_from_libsql_url_normalizes_https(self):
        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            from utils.crypto_sync import generate_master_key

            win = self._open_settings_cat4(ws.db, ws.keyring)
            try:
                controls = _find_cloud_section_and_controls(win)
                controls["url_edit"].setText("libsql://my-db.turso.io")
                controls["rw_edit"].setText("rw_token_1")
                controls["ro_edit"].setText("ro_token_1")
                controls["key_edit"].setText(generate_master_key())
                obs = self._open_qr_and_inspect(win, controls["qr_btn"], ws.temp_dir)
                self.assertIsNotNone(obs["decoded"], obs)
                parsed = json.loads(obs["decoded"])
                self.assertEqual(parsed["turso_url"], "https://my-db.turso.io")
            finally:
                dispose_main_window(win)

    def test_f9_t1_05_qr_dialog_closes_cleanly_without_stray_pngs(self):
        before_pngs = sorted(fn for fn in os.listdir(BASE_DIR) if fn.lower().endswith(".png"))
        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            from utils.crypto_sync import generate_master_key

            win = self._open_settings_cat4(ws.db, ws.keyring)
            try:
                controls = _find_cloud_section_and_controls(win)
                controls["url_edit"].setText("https://kcm-sync.turso.io")
                controls["rw_edit"].setText("rw_token_1")
                controls["ro_edit"].setText("ro_token_1")
                controls["key_edit"].setText(generate_master_key())
                obs = self._open_qr_and_inspect(win, controls["qr_btn"], ws.temp_dir)
                self.assertTrue(obs["opened"])
            finally:
                dispose_main_window(win)
        after_pngs = sorted(fn for fn in os.listdir(BASE_DIR) if fn.lower().endswith(".png"))
        self.assertEqual(before_pngs, after_pngs)


class Tier1DesktopF10AutoSyncCloseTests(unittest.TestCase):
    """F10: Auto-sync on desktop close (`ui/main_window.py`)."""

    def _seed_keyring_and_db(self, ws, server, key: str):
        from utils.cloud_sync import CloudCredentials, KeyringCredentialStore, save_cloud_credentials

        seed_full_agency_db(ws.db, customer_count=2, with_pdfs=False)
        ws.db.set_setting("auto_backup_on_close", "0")
        ws.db.set_setting("auto_cloud_sync_on_close", "1")
        creds = CloudCredentials(server.base_url, "test-rw-token", "test-ro-token", key)
        store = KeyringCredentialStore(ws.keyring)
        save_cloud_credentials(creds, store=store)
        return store

    def test_f10_t1_01_auto_sync_runs_silently_on_close_when_enabled(self):
        from ui.main_window import MainWindow
        from utils.crypto_sync import generate_master_key

        get_qapp()
        key = generate_master_key()
        with MockTursoServer() as server, IsolatedDesktopWorkspace(in_memory=False) as ws, use_memory_keyring(
            ws.keyring
        ):
            store = self._seed_keyring_and_db(ws, server, key)
            win = MainWindow(db=ws.db, credential_store=store)
            try:
                server.clear_logs()
                win.close()
                get_qapp().processEvents()
                rows = server.query_db("SELECT COUNT(*) FROM sync_snapshots WHERE id='latest'")
                self.assertEqual(rows[0][0], 1)
            finally:
                dispose_main_window(win)

    def test_f10_t1_02_uploaded_snapshot_on_close_includes_latest_edits(self):
        from ui.main_window import MainWindow
        from utils.crypto_sync import decrypt_bytes, generate_master_key

        get_qapp()
        key = generate_master_key()
        with MockTursoServer() as server, IsolatedDesktopWorkspace(in_memory=False) as ws, use_memory_keyring(
            ws.keyring
        ):
            store = self._seed_keyring_and_db(ws, server, key)
            win = MainWindow(db=ws.db, credential_store=store)
            try:
                ws.db.add_customer("Kapanış", "Müşterisi", "77777777777", "05397778899", "", "", 0.0)
                win.close()
                get_qapp().processEvents()

                nonce, payload = server.query_db(
                    "SELECT nonce, payload FROM sync_snapshots WHERE id='latest'"
                )[0]
                snap = json.loads(gzip.decompress(decrypt_bytes(nonce, payload, key)).decode("utf-8"))
                names = {(c["first_name"], c["last_name"]) for c in snap["customers"]}
                self.assertIn(("Kapanış", "Müşterisi"), names)
            finally:
                dispose_main_window(win)

    def test_f10_t1_03_auto_sync_updates_last_sync_timestamp_on_close(self):
        from database.db import Database
        from ui.main_window import MainWindow
        from utils.crypto_sync import generate_master_key

        get_qapp()
        key = generate_master_key()
        with MockTursoServer() as server, IsolatedDesktopWorkspace(in_memory=False) as ws, use_memory_keyring(
            ws.keyring
        ):
            store = self._seed_keyring_and_db(ws, server, key)
            win = MainWindow(db=ws.db, credential_store=store)
            try:
                win.close()
                get_qapp().processEvents()
            finally:
                dispose_main_window(win)

            reopened = Database(ws.db_path, archive_dir=ws.archive_dir)
            try:
                settings = reopened.get_all_settings()
                sync_vals = [v for k, v in settings.items() if "cloud_sync" in k and k != "auto_cloud_sync_on_close" and v]
                self.assertTrue(sync_vals, f"Expected last sync timestamp/status setting saved, got: {settings}")
            finally:
                reopened.close()

    def test_f10_t1_04_auto_sync_works_alongside_auto_backup_on_close(self):
        from ui.main_window import MainWindow
        from utils.crypto_sync import generate_master_key

        get_qapp()
        key = generate_master_key()
        with MockTursoServer() as server, IsolatedDesktopWorkspace(in_memory=False) as ws, use_memory_keyring(
            ws.keyring
        ):
            store = self._seed_keyring_and_db(ws, server, key)
            ws.db.set_setting("auto_backup_on_close", "1")
            tmp_backup_dir = os.path.join(ws.temp_dir, "backups")
            with mock.patch("ui.main_window.BACKUP_DIR", tmp_backup_dir):
                win = MainWindow(db=ws.db, credential_store=store)
                try:
                    win.close()
                    get_qapp().processEvents()
                finally:
                    dispose_main_window(win)

            self.assertTrue(os.path.isdir(tmp_backup_dir))
            self.assertTrue(any(fn.endswith(".db") for fn in os.listdir(tmp_backup_dir)))
            self.assertEqual(server.query_db("SELECT COUNT(*) FROM sync_snapshots")[0][0], 1)

    def test_f10_t1_05_inflight_manual_sync_worker_waited_cleanly_on_close(self):
        from ui.main_window import MainWindow
        from utils.crypto_sync import generate_master_key

        get_qapp()
        key = generate_master_key()
        with MockTursoServer() as server, IsolatedDesktopWorkspace(in_memory=False) as ws, use_memory_keyring(
            ws.keyring
        ):
            store = self._seed_keyring_and_db(ws, server, key)
            server.response_delay = 0.25
            win = MainWindow(db=ws.db, credential_store=store)
            try:
                win.sidebar_nav._on_nav_clicked(6)
                win.settings_nav_list.setCurrentRow(4)
                controls = _find_cloud_section_and_controls(win)
                controls["sync_now_btn"].click()
                get_qapp().processEvents()
                win.close()
                get_qapp().processEvents()
                self.assertEqual(server.query_db("SELECT COUNT(*) FROM sync_snapshots")[0][0], 1)
            finally:
                server.response_delay = 0.0
                dispose_main_window(win)


if __name__ == "__main__":
    unittest.main()
