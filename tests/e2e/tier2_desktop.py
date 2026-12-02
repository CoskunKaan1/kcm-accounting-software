"""Tier 2 (Boundary / Corner / Negative) Opaque-Box Desktop E2E Tests covering Features F1–F10 (61 tests)."""

from __future__ import annotations

import base64
import gzip
import json
import os
import re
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
from tests.e2e.tier1_desktop import (
    BASE_DIR,
    _extract_qr_pixmap_from_dialog,
    _find_cloud_section_and_controls,
    _process_events_until,
)


class Tier2DesktopF1DependenciesBoundaryTests(unittest.TestCase):
    """F1 Tier 2: Dependency & packaging boundaries (5 tests)."""

    def test_f1_t2_01_no_duplicate_or_conflicting_packages_in_requirements(self):
        req_path = os.path.join(BASE_DIR, "requirements.txt")
        with open(req_path, "r", encoding="utf-8") as f:
            lines = [ln.strip() for ln in f if ln.strip() and not ln.strip().startswith("#")]

        seen: dict[str, str] = {}
        for ln in lines:
            pkg = re.split(r"[<>=!~;\[\s]", ln, maxsplit=1)[0].strip().lower().replace("_", "-")
            self.assertTrue(pkg, f"Empty package name in line: {ln!r}")
            self.assertNotIn(pkg, seen, f"Duplicate requirement '{pkg}': {seen.get(pkg)!r} vs {ln!r}")
            seen[pkg] = ln

    def test_f1_t2_02_requirements_utf8_clean_and_valid_pep508(self):
        from packaging.requirements import Requirement

        req_path = os.path.join(BASE_DIR, "requirements.txt")
        with open(req_path, "rb") as f:
            raw = f.read()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "requirements.txt must not have UTF-8 BOM")
        self.assertNotIn(b"\x00", raw, "requirements.txt must not contain null bytes")
        text = raw.decode("utf-8")
        non_empty = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
        self.assertGreaterEqual(len(non_empty), 10)
        for ln in non_empty:
            req = Requirement(ln)
            self.assertTrue(req.name)

    def test_f1_t2_03_qrcode_handles_large_350_char_pairing_json(self):
        import qrcode
        from utils.qr_scanner import read_qr_from_image

        payload = json.dumps(
            {
                "turso_url": "https://kcm-anadolu-sigorta-prod-db.eu-west-1.turso.io",
                "read_only_token": "eyJhbGciOiJFZERTQSIsInR5cCI6IkpXVCJ9." + ("A" * 165),
                "master_key": base64.urlsafe_b64encode(os.urandom(32)).decode("ascii"),
            },
            separators=(",", ":"),
        )
        self.assertGreaterEqual(len(payload), 350)
        img = qrcode.make(payload)
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "large_qr.png")
            img.save(p, format="PNG")
            decoded, err = read_qr_from_image(p)
            self.assertIsNone(err)
            self.assertEqual(decoded, payload)

    def test_f1_t2_04_cryptography_rejects_non_256bit_key_sizes(self):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        for bad_len in (0, 15, 17, 31, 33):
            with self.assertRaises(ValueError):
                AESGCM(b"x" * bad_len)

    def test_f1_t2_05_keyring_missing_secret_returns_none(self):
        kr = MemoryKeyringBackend()
        with use_memory_keyring(kr):
            import keyring

            self.assertIsNone(keyring.get_password("KCM_Muhasebe_CloudSync", "nonexistent_key_xyz"))


class Tier2DesktopF2CryptoBoundaryTests(unittest.TestCase):
    """F2 Tier 2: AES-256-GCM & hashing boundary/negative tests (7 tests)."""

    def test_f2_t2_01_empty_bytes_encrypt_decrypt(self):
        from utils.crypto_sync import decrypt_bytes, encrypt_bytes, generate_master_key

        key = generate_master_key()
        nonce, ct = encrypt_bytes(b"", key)
        self.assertEqual(len(nonce), 12)
        self.assertEqual(len(ct), 16)
        self.assertEqual(decrypt_bytes(nonce, ct, key), b"")

    def test_f2_t2_02_wrong_master_key_rejected(self):
        from cryptography.exceptions import InvalidTag
        from utils.crypto_sync import decrypt_bytes, encrypt_bytes, generate_master_key

        k1 = generate_master_key()
        k2 = generate_master_key()
        nonce, ct = encrypt_bytes(b"gizli veri", k1)
        with self.assertRaises((InvalidTag, ValueError)):
            decrypt_bytes(nonce, ct, k2)

    def test_f2_t2_03_single_bit_tamper_in_ciphertext_or_tag_rejected(self):
        from cryptography.exceptions import InvalidTag
        from utils.crypto_sync import decrypt_bytes, encrypt_bytes, generate_master_key

        key = generate_master_key()
        nonce, ct = encrypt_bytes(b"tamper target payload 123456", key)

        bad_ct = bytearray(ct)
        bad_ct[0] ^= 0x01
        with self.assertRaises(InvalidTag):
            decrypt_bytes(nonce, bytes(bad_ct), key)

        bad_tag = bytearray(ct)
        bad_tag[-1] ^= 0x01
        with self.assertRaises(InvalidTag):
            decrypt_bytes(nonce, bytes(bad_tag), key)

    def test_f2_t2_04_single_bit_tamper_in_nonce_rejected(self):
        from cryptography.exceptions import InvalidTag
        from utils.crypto_sync import decrypt_bytes, encrypt_bytes, generate_master_key

        key = generate_master_key()
        nonce, ct = encrypt_bytes(b"nonce tamper payload", key)
        bad_nonce = bytearray(nonce)
        bad_nonce[0] ^= 0x01
        with self.assertRaises(InvalidTag):
            decrypt_bytes(bytes(bad_nonce), ct, key)

    def test_f2_t2_05_invalid_key_length_and_invalid_base64url_rejected(self):
        from utils.crypto_sync import decode_master_key, encrypt_bytes

        bad_keys = [
            "",
            "not-b64!!!",
            base64.urlsafe_b64encode(b"a" * 16).decode("ascii"),
            base64.urlsafe_b64encode(b"a" * 31).decode("ascii"),
            base64.urlsafe_b64encode(b"a" * 33).decode("ascii"),
        ]
        for bad in bad_keys:
            with self.assertRaises(ValueError):
                decode_master_key(bad)
            with self.assertRaises(ValueError):
                encrypt_bytes(b"abc", bad)

    def test_f2_t2_06_invalid_nonce_length_rejected(self):
        from utils.crypto_sync import decrypt_bytes, encrypt_bytes, generate_master_key

        key = generate_master_key()
        _, ct = encrypt_bytes(b"abc", key)
        for bad_len in (0, 11, 13, 16):
            with self.assertRaises(ValueError):
                decrypt_bytes(b"n" * bad_len, ct, key)

    def test_f2_t2_07_hash_rel_path_normalization_and_turkish_utf8(self):
        from utils.crypto_sync import hash_rel_path

        h1 = hash_rel_path("musteri_1\\a.pdf")
        h2 = hash_rel_path("/musteri_1/a.pdf")
        h3 = hash_rel_path("  musteri_1/a.pdf  ")
        self.assertEqual(h1, h2)
        self.assertEqual(h2, h3)

        tr_hash = hash_rel_path("musteri_1/poliçe_ığüşöç_İ.pdf")
        self.assertEqual(len(tr_hash), 64)
        self.assertEqual(tr_hash, tr_hash.lower())


class Tier2DesktopF3TursoClientBoundaryTests(unittest.TestCase):
    """F3 Tier 2: Turso Hrana v2 client boundary/negative tests (7 tests)."""

    def setUp(self):
        self.server = MockTursoServer().start()

    def tearDown(self):
        self.server.stop()

    def test_f3_t2_01_unauthorized_token_http_401(self):
        from utils.turso_client import TursoClient, TursoHTTPError

        bad_client = TursoClient(self.server.base_url, "wrong-token-xyz")
        ok, msg = bad_client.test_connection()
        self.assertFalse(ok)
        self.assertIn("401", msg)
        self.assertNotIn("wrong-token-xyz", msg)
        with self.assertRaises(TursoHTTPError) as ctx:
            bad_client.execute("SELECT 1")
        self.assertEqual(ctx.exception.status_code, 401)

    def test_f3_t2_02_readonly_token_rejected_on_write_http_403(self):
        from utils.turso_client import TursoClient, TursoHTTPError

        rw_client = TursoClient(self.server.base_url, "test-rw-token")
        rw_client.ensure_remote_schema()

        ro_client = TursoClient(self.server.base_url, "test-ro-token")
        for sql in (
            "CREATE TABLE evil (id INTEGER)",
            "INSERT INTO sync_snapshots (id, schema_version) VALUES ('evil', 1)",
            "DELETE FROM sync_snapshots",
        ):
            with self.assertRaises(TursoHTTPError) as ctx:
                ro_client.execute(sql)
            self.assertEqual(ctx.exception.status_code, 403)
        self.assertEqual(self.server.query_db("SELECT COUNT(*) FROM sync_snapshots")[0][0], 0)

    def test_f3_t2_03_in_body_hrana_sql_error_rolls_back_batch(self):
        from utils.turso_client import TursoClient, TursoQueryError

        client = TursoClient(self.server.base_url, "test-rw-token")
        client.execute("CREATE TABLE rollback_test (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
        with self.assertRaises(TursoQueryError):
            client.execute_batch(
                [
                    ("INSERT INTO rollback_test (id, name) VALUES (?, ?)", (1, "first")),
                    ("INSERT INTO rollback_test (id, name) VALUES (?, ?)", (2, None)),  # NOT NULL violation
                ]
            )
        self.assertEqual(self.server.query_db("SELECT COUNT(*) FROM rollback_test")[0][0], 0)

    def test_f3_t2_04_server_http_500_fault_injection(self):
        from utils.turso_client import TursoClient, TursoHTTPError

        client = TursoClient(self.server.base_url, "test-rw-token")
        self.server.inject_http_error(500, {"error": "Internal Error"}, count=1)
        with self.assertRaises(TursoHTTPError) as ctx:
            client.execute("SELECT 1")
        self.assertEqual(ctx.exception.status_code, 500)
        # Next request succeeds normally
        self.assertTrue(client.test_connection()[0])

    def test_f3_t2_05_unreachable_port_and_timeout_clean_error(self):
        from utils.turso_client import TursoClient, TursoError

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            unused_port = s.getsockname()[1]

        dead_client = TursoClient(f"http://127.0.0.1:{unused_port}", "test-rw-token", timeout=0.5)
        with self.assertRaises(TursoError):
            dead_client.execute("SELECT 1")

        self.server.response_delay = 0.35
        try:
            slow_client = TursoClient(self.server.base_url, "test-rw-token", timeout=0.05)
            with self.assertRaises(TursoError):
                slow_client.execute("SELECT 1")
        finally:
            self.server.response_delay = 0.0

    def test_f3_t2_06_invalid_url_scheme_or_empty_url_raises_value_error(self):
        from utils.turso_client import TursoClient, normalize_turso_url

        for bad in ("", "   ", "ftp://bad.turso.io", "not-a-url", "ws://db.turso.io"):
            with self.assertRaises(ValueError):
                normalize_turso_url(bad)
            with self.assertRaises(ValueError):
                TursoClient(bad, "test-rw-token")

    def test_f3_t2_07_int64_boundary_and_unpadded_base64_blob(self):
        from utils.turso_client import TursoClient, decode_hrana_cell

        client = TursoClient(self.server.base_url, "test-rw-token")
        client.execute("CREATE TABLE edge_vals (id INTEGER PRIMARY KEY, big_i INTEGER, raw_b BLOB)")
        big_int = (2**53) + 99  # 9007199254741091
        for idx, blob in enumerate((b"\x01", b"\x01\x02", b"\x01\x02\x03"), start=1):
            client.execute(
                "INSERT INTO edge_vals (id, big_i, raw_b) VALUES (?, ?, ?)",
                (idx, big_int, blob),
            )
            wire = json.loads(self.server.request_log[-1]["raw_body"])
            self.assertEqual(wire["requests"][0]["stmt"]["args"][1], {"type": "integer", "value": str(big_int)})

        rows = client.execute("SELECT big_i, raw_b FROM edge_vals ORDER BY id")["rows"]
        self.assertEqual(rows, [[big_int, b"\x01"], [big_int, b"\x01\x02"], [big_int, b"\x01\x02\x03"]])
        self.assertEqual(decode_hrana_cell({"type": "blob", "base64": "AQ"}), b"\x01")
        self.assertEqual(decode_hrana_cell({"type": "blob", "base64": "AQI"}), b"\x01\x02")
        self.assertEqual(decode_hrana_cell({"type": "blob", "base64": "AQID"}), b"\x01\x02\x03")


class Tier2DesktopF4SnapshotBoundaryTests(unittest.TestCase):
    """F4 Tier 2: Snapshot privacy, empty DB, Unicode, tamper, RO token, fault tolerance (6 tests)."""

    def setUp(self):
        self.server = MockTursoServer().start()

    def tearDown(self):
        self.server.stop()

    def _creds(self, key: str, rw: str = "test-rw-token"):
        from utils.cloud_sync import CloudCredentials

        return CloudCredentials(self.server.base_url, rw, "test-ro-token", key)

    def test_f4_t2_01_excludes_pin_hash_and_sensitive_local_settings(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import decrypt_bytes, generate_master_key

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            meta = seed_full_agency_db(ws.db, customer_count=1, with_pdfs=False)
            ws.db.set_setting("auto_cloud_sync_on_close", "1")
            ws.db.set_setting("turso_url", "https://leak-test.turso.io")
            ws.db.set_setting("rw_token", "SECRET_RW_LEAK")
            ws.db.set_setting("master_key", "SECRET_MASTER_LEAK")

            res = sync_to_cloud(ws.db, creds=self._creds(key), store=KeyringCredentialStore(ws.keyring))
            self.assertTrue(res["success"])
            nonce, payload = self.server.query_db("SELECT nonce, payload FROM sync_snapshots WHERE id='latest'")[0]
            raw_str = gzip.decompress(decrypt_bytes(nonce, payload, key)).decode("utf-8")

            for forbidden in (
                "pin_hash",
                "pin_enabled",
                "auto_backup_on_close",
                "max_backups",
                "auto_fetch_tcmb",
                "auto_cloud_sync_on_close",
                "turso_url",
                "rw_token",
                "master_key",
                meta["pin_hash_value"],
                "SECRET_RW_LEAK",
                "SECRET_MASTER_LEAK",
                "test-rw-token",
                key,
            ):
                self.assertNotIn(forbidden, raw_str)

    def test_f4_t2_02_empty_database_snapshot(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import decrypt_bytes, generate_master_key

        key = generate_master_key()
        with IsolatedDesktopWorkspace(in_memory=True) as ws:
            res = sync_to_cloud(ws.db, creds=self._creds(key), store=KeyringCredentialStore(ws.keyring))
            self.assertTrue(res["success"])
            nonce, payload = self.server.query_db("SELECT nonce, payload FROM sync_snapshots WHERE id='latest'")[0]
            snap = json.loads(gzip.decompress(decrypt_bytes(nonce, payload, key)).decode("utf-8"))
            self.assertEqual(snap["schema_version"], 1)
            self.assertTrue(snap["exported_at"])
            for tbl in (
                "customers",
                "transactions",
                "external_policies",
                "policy_installments",
                "customer_documents",
                "exchange_rates",
            ):
                self.assertEqual(snap[tbl], [])

    def test_f4_t2_03_unicode_turkish_emojis_and_null_fields(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import decrypt_bytes, generate_master_key

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            cid = ws.db.add_customer(
                "İıŞş", "ĞğÜüÖöÇç", None, None, "Adres 📄", "İıŞşĞğÜüÖöÇç 📄", 0.0
            )
            ws.db.add_transaction(cid, 500.0, "Poliçe 📄", "expense", "cash", end_date=None)
            sync_to_cloud(ws.db, creds=self._creds(key), store=KeyringCredentialStore(ws.keyring))

            nonce, payload = self.server.query_db("SELECT nonce, payload FROM sync_snapshots WHERE id='latest'")[0]
            snap = json.loads(gzip.decompress(decrypt_bytes(nonce, payload, key)).decode("utf-8"))
            cust = snap["customers"][0]
            self.assertEqual(cust["notes"], "İıŞşĞğÜüÖöÇç 📄")
            self.assertIsNone(cust["tc_no"])
            self.assertIsNone(cust["phone"])
            self.assertIsNone(snap["transactions"][0]["end_date"])

    def test_f4_t2_04_tampered_remote_snapshot_payload_detected(self):
        from cryptography.exceptions import InvalidTag
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import decrypt_bytes, generate_master_key

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            seed_full_agency_db(ws.db, customer_count=1, with_pdfs=False)
            sync_to_cloud(ws.db, creds=self._creds(key), store=KeyringCredentialStore(ws.keyring))
            nonce, payload = self.server.query_db("SELECT nonce, payload FROM sync_snapshots WHERE id='latest'")[0]
            tampered = bytearray(payload)
            tampered[len(tampered) // 2] ^= 0xFF
            self.server.mutate_db("UPDATE sync_snapshots SET payload=? WHERE id='latest'", (bytes(tampered),))
            new_nonce, new_payload = self.server.query_db("SELECT nonce, payload FROM sync_snapshots WHERE id='latest'")[0]
            with self.assertRaises(InvalidTag):
                decrypt_bytes(new_nonce, new_payload, key)

    def test_f4_t2_05_readonly_token_cannot_upload_snapshot(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import generate_master_key

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            seed_full_agency_db(ws.db, customer_count=1, with_pdfs=False)
            res = sync_to_cloud(
                ws.db, creds=self._creds(key, rw="test-ro-token"), store=KeyringCredentialStore(ws.keyring)
            )
            self.assertFalse(res["success"])
            self.assertEqual(
                self.server.query_db(
                    "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='sync_snapshots'"
                )[0][0],
                0,
            )

    def test_f4_t2_06_mid_sync_http_500_preserves_previous_snapshot(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import generate_master_key

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            seed_full_agency_db(ws.db, customer_count=1, with_pdfs=False)
            store = KeyringCredentialStore(ws.keyring)
            res1 = sync_to_cloud(ws.db, creds=self._creds(key), store=store)
            self.assertTrue(res1["success"])
            v1_row = self.server.query_db("SELECT sha256, payload FROM sync_snapshots WHERE id='latest'")[0]

            ws.db.add_customer("İkinci", "Kayıt", "22222222222", "05332221100", "", "", 0.0)
            self.server.inject_http_error(500, {"error": "boom"}, count=1)
            res2 = sync_to_cloud(ws.db, creds=self._creds(key), store=store)
            self.assertFalse(res2["success"])
            after_row = self.server.query_db("SELECT sha256, payload FROM sync_snapshots WHERE id='latest'")[0]
            self.assertEqual(after_row, v1_row)


class Tier2DesktopF5PdfSyncBoundaryTests(unittest.TestCase):
    """F5 Tier 2: Chunk boundaries, shrinking, PII hash, missing/traversal PDFs, tamper (7 tests)."""

    def setUp(self):
        self.server = MockTursoServer().start()

    def tearDown(self):
        self.server.stop()

    def _creds(self, key: str):
        from utils.cloud_sync import CloudCredentials

        return CloudCredentials(self.server.base_url, "test-rw-token", "test-ro-token", key)

    def test_f5_t2_01_exact_chunk_boundaries_0_524288_524289(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import decrypt_bytes, generate_master_key, hash_rel_path

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            cid = ws.db.add_customer("Test", "Boundary", "", "05320009988", "", "", 0.0)
            specs = [
                ("zero.pdf", make_pdf_bytes(0), 0),
                ("exact512.pdf", make_pdf_bytes(524288, seed=b"EXACT"), 1),
                ("plus1.pdf", make_pdf_bytes(524289, seed=b"PLUS1"), 2),
            ]
            rels = []
            for fname, data, expected_chunks in specs:
                p = os.path.join(ws.temp_dir, fname)
                with open(p, "wb") as f:
                    f.write(data)
                doc_id = ws.db.add_customer_document(cid, p, title=fname)
                rels.append((ws.db.get_customer_document(doc_id)["rel_path"], data, expected_chunks))

            res = sync_to_cloud(ws.db, creds=self._creds(key), store=KeyringCredentialStore(ws.keyring))
            self.assertTrue(res["success"])

            for rel, data, expected_chunks in rels:
                ph = hash_rel_path(rel)
                meta = self.server.query_db(
                    "SELECT total_chunks, size_bytes FROM encrypted_pdf_meta WHERE path_hash=?", (ph,)
                )[0]
                self.assertEqual(meta, (expected_chunks, len(data)))
                chunks = self.server.query_db(
                    "SELECT nonce, payload FROM encrypted_pdf_chunks WHERE path_hash=? ORDER BY chunk_index",
                    (ph,),
                )
                self.assertEqual(len(chunks), expected_chunks)
                self.assertEqual(b"".join(decrypt_bytes(n, p, key) for n, p in chunks), data)

    def test_f5_t2_02_shrinking_pdf_cleans_stale_tail_chunks(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import decrypt_bytes, generate_master_key, hash_rel_path

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            cid = ws.db.add_customer("Shrink", "Test", "", "05320007766", "", "", 0.0)
            p = os.path.join(ws.temp_dir, "shrink.pdf")
            with open(p, "wb") as f:
                f.write(make_pdf_bytes(1_200_000, seed=b"BIG"))
            doc_id = ws.db.add_customer_document(cid, p, title="Shrink")
            rel = ws.db.get_customer_document(doc_id)["rel_path"]
            store = KeyringCredentialStore(ws.keyring)
            creds = self._creds(key)
            sync_to_cloud(ws.db, creds=creds, store=store)

            ph = hash_rel_path(rel)
            self.assertEqual(
                self.server.query_db("SELECT COUNT(*) FROM encrypted_pdf_chunks WHERE path_hash=?", (ph,))[0][0],
                3,
            )

            small_data = make_pdf_bytes(50_000, seed=b"SMALL")
            with open(ws.db.resolve_document_path(rel), "wb") as f:
                f.write(small_data)
            sync_to_cloud(ws.db, creds=creds, store=store)

            self.assertEqual(
                self.server.query_db("SELECT total_chunks FROM encrypted_pdf_meta WHERE path_hash=?", (ph,))[0][0],
                1,
            )
            rows = self.server.query_db(
                "SELECT chunk_index, nonce, payload FROM encrypted_pdf_chunks WHERE path_hash=?", (ph,)
            )
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0][0], 0)
            self.assertEqual(decrypt_bytes(rows[0][1], rows[0][2], key), small_data)

    def test_f5_t2_03_anonymized_path_hash_leaks_no_pii(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import generate_master_key, hash_rel_path

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            cid = ws.db.add_customer("Ahmet", "Yilmaz", "", "05320001234", "", "", 0.0, plate_no="34ABC99")
            src = os.path.join(ws.temp_dir, "34ABC99_Ahmet_Yilmaz_Kasko.pdf")
            with open(src, "wb") as f:
                f.write(make_pdf_bytes(4096))
            doc_id = ws.db.add_customer_document(cid, src, title="Kasko", plate_no="34ABC99")
            rel = ws.db.get_customer_document(doc_id)["rel_path"]

            sync_to_cloud(ws.db, creds=self._creds(key), store=KeyringCredentialStore(ws.keyring))
            meta_rows = self.server.query_db("SELECT path_hash FROM encrypted_pdf_meta")
            self.assertEqual(meta_rows, [(hash_rel_path(rel),)])
            self.assertEqual(len(meta_rows[0][0]), 64)
            joined = repr(self.server.query_db("SELECT * FROM encrypted_pdf_meta")) + repr(
                self.server.query_db("SELECT * FROM encrypted_pdf_chunks")
            )
            for pii in ("Ahmet", "Yilmaz", "34ABC99", "Kasko"):
                self.assertNotIn(pii, joined)

    def test_f5_t2_04_missing_local_pdf_skipped_gracefully(self):
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import generate_master_key, hash_rel_path

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            cid = ws.db.add_customer("Eksik", "Dosya", "", "05320005544", "", "", 0.0)
            src = os.path.join(ws.temp_dir, "present.pdf")
            with open(src, "wb") as f:
                f.write(make_pdf_bytes(2048))
            ws.db.add_customer_document(cid, src, title="Mevcut")
            ws.db.conn.execute(
                "INSERT INTO customer_documents (customer_id, title, file_name, rel_path, file_size, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (cid, "Eksik", "missing.pdf", "musteri_1/missing.pdf", 1024, "2026-11-26 10:00:00"),
            )
            ws.db.conn.commit()

            res = sync_to_cloud(ws.db, creds=self._creds(key), store=KeyringCredentialStore(ws.keyring))
            self.assertTrue(res["success"])
            self.assertEqual(res["pdf_total"], 1)
            self.assertEqual(
                self.server.query_db(
                    "SELECT COUNT(*) FROM encrypted_pdf_meta WHERE path_hash=?",
                    (hash_rel_path("musteri_1/missing.pdf"),),
                )[0][0],
                0,
            )

    def test_f5_t2_05_path_traversal_in_rel_path_blocked(self):
        from utils.cloud_sync import KeyringCredentialStore, collect_local_pdfs, sync_to_cloud
        from utils.crypto_sync import generate_master_key

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            outside_file = os.path.join(ws.temp_dir, "secret.pdf")
            with open(outside_file, "wb") as f:
                f.write(b"TOP_SECRET_OUTSIDE_ARCHIVE")
            cid = ws.db.add_customer("Hack", "Test", "", "05320006655", "", "", 0.0)
            ws.db.conn.execute(
                "INSERT INTO customer_documents (customer_id, title, file_name, rel_path, file_size, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (cid, "Traversal", "secret.pdf", "../secret.pdf", 26, "2026-11-26 10:00:00"),
            )
            ws.db.conn.commit()

            self.assertEqual(ws.db.resolve_document_path("../secret.pdf"), "")
            self.assertEqual(collect_local_pdfs(ws.db), [])
            res = sync_to_cloud(ws.db, creds=self._creds(key), store=KeyringCredentialStore(ws.keyring))
            self.assertTrue(res["success"])
            self.assertEqual(res["pdf_total"], 0)

    def test_f5_t2_06_windows_backslash_vs_posix_forward_slash_equivalence(self):
        from utils.crypto_sync import hash_rel_path

        self.assertEqual(
            hash_rel_path("dis_policeler\\2026_kasko.pdf"),
            hash_rel_path("dis_policeler/2026_kasko.pdf"),
        )

    def test_f5_t2_07_tampered_chunk_payload_or_nonce_detected(self):
        from cryptography.exceptions import InvalidTag
        from utils.cloud_sync import KeyringCredentialStore, sync_to_cloud
        from utils.crypto_sync import decrypt_bytes, generate_master_key, hash_rel_path

        key = generate_master_key()
        with IsolatedDesktopWorkspace() as ws:
            cid = ws.db.add_customer("Tamper", "Chunk", "", "05320003322", "", "", 0.0)
            src = os.path.join(ws.temp_dir, "chunk.pdf")
            with open(src, "wb") as f:
                f.write(make_pdf_bytes(4096))
            doc_id = ws.db.add_customer_document(cid, src, title="Chunk")
            rel = ws.db.get_customer_document(doc_id)["rel_path"]
            sync_to_cloud(ws.db, creds=self._creds(key), store=KeyringCredentialStore(ws.keyring))

            ph = hash_rel_path(rel)
            nonce, payload = self.server.query_db(
                "SELECT nonce, payload FROM encrypted_pdf_chunks WHERE path_hash=? AND chunk_index=0", (ph,)
            )[0]
            bad = bytearray(payload)
            bad[5] ^= 0x01
            self.server.mutate_db(
                "UPDATE encrypted_pdf_chunks SET payload=? WHERE path_hash=? AND chunk_index=0",
                (bytes(bad), ph),
            )
            n2, p2 = self.server.query_db(
                "SELECT nonce, payload FROM encrypted_pdf_chunks WHERE path_hash=? AND chunk_index=0", (ph,)
            )[0]
            with self.assertRaises(InvalidTag):
                decrypt_bytes(n2, p2, key)


class Tier2DesktopF6CredentialsAndWorkerBoundaryTests(unittest.TestCase):
    """F6 Tier 2: Keyring & QThread worker boundary/negative tests (6 tests)."""

    def test_f6_t2_01_missing_or_incomplete_credentials_handled_gracefully(self):
        from PyQt6 import QtCore
        from utils.cloud_sync import (
            CloudCredentials,
            KeyringCredentialStore,
            create_cloud_sync_worker,
            load_cloud_credentials,
            sync_to_cloud,
        )

        get_qapp()
        with IsolatedDesktopWorkspace() as ws:
            store = KeyringCredentialStore(ws.keyring)
            self.assertEqual(load_cloud_credentials(store=store), CloudCredentials())
            res = sync_to_cloud(ws.db, creds=CloudCredentials(turso_url="https://x.turso.io"), store=store)
            self.assertFalse(res["success"])
            self.assertTrue(res["error"])

            worker = create_cloud_sync_worker(
                ws.db, creds=CloudCredentials(turso_url="https://x.turso.io"), store=store
            )
            out = []
            loop = QtCore.QEventLoop()
            worker.result_ready.connect(lambda r: (out.append(r), loop.quit()))
            timer = QtCore.QTimer()
            timer.setSingleShot(True)
            timer.timeout.connect(loop.quit)
            timer.start(3000)
            try:
                worker.start()
                loop.exec()
            finally:
                timer.stop()
                timer.deleteLater()
                dispose_qthread(worker, wait_ms=5000)
            self.assertEqual(len(out), 1)
            self.assertFalse(out[0]["success"])
            self.assertTrue(out[0]["error"])

    def test_f6_t2_02_keyring_backend_exception_handled_gracefully(self):
        from utils.cloud_sync import (
            CloudCredentials,
            KeyringCredentialStore,
            load_cloud_credentials,
            save_cloud_credentials,
        )
        from utils.crypto_sync import generate_master_key

        failing_kr = MemoryKeyringBackend(fail_on_op=True)
        store = KeyringCredentialStore(backend=failing_kr)
        with self.assertRaises(RuntimeError):
            load_cloud_credentials(store=store)
        with self.assertRaises(RuntimeError):
            save_cloud_credentials(
                CloudCredentials("https://x.turso.io", "rw", "ro", generate_master_key()),
                store=store,
            )

    def test_f6_t2_03_worker_emits_failure_on_http_401_and_500(self):
        from PyQt6 import QtCore
        from utils.cloud_sync import CloudCredentials, KeyringCredentialStore, create_cloud_sync_worker
        from utils.crypto_sync import generate_master_key

        get_qapp()
        key = generate_master_key()
        with MockTursoServer() as server, IsolatedDesktopWorkspace() as ws:
            store = KeyringCredentialStore(ws.keyring)
            # 401
            bad_creds = CloudCredentials(server.base_url, "invalid-rw-token", "test-ro-token", key)
            w1 = create_cloud_sync_worker(ws.db, creds=bad_creds, store=store)
            r1 = []
            loop1 = QtCore.QEventLoop()
            w1.result_ready.connect(lambda r: (r1.append(r), loop1.quit()))
            t1 = QtCore.QTimer()
            t1.setSingleShot(True)
            t1.timeout.connect(loop1.quit)
            t1.start(4000)
            try:
                w1.start()
                loop1.exec()
            finally:
                t1.stop()
                t1.deleteLater()
                dispose_qthread(w1, wait_ms=5000)
            self.assertFalse(r1[0]["success"])
            self.assertTrue(r1[0]["error"])

            # 500
            server.inject_http_error(500, {"error": "server down"}, count=2)
            good_creds = CloudCredentials(server.base_url, "test-rw-token", "test-ro-token", key)
            w2 = create_cloud_sync_worker(ws.db, creds=good_creds, store=store)
            r2 = []
            loop2 = QtCore.QEventLoop()
            w2.result_ready.connect(lambda r: (r2.append(r), loop2.quit()))
            t2 = QtCore.QTimer()
            t2.setSingleShot(True)
            t2.timeout.connect(loop2.quit)
            t2.start(4000)
            try:
                w2.start()
                loop2.exec()
            finally:
                t2.stop()
                t2.deleteLater()
                dispose_qthread(w2, wait_ms=5000)
            self.assertFalse(r2[0]["success"])
            self.assertTrue(r2[0]["error"])

    def test_f6_t2_04_nonexistent_or_unwritable_db_handled_by_worker(self):
        from PyQt6 import QtCore
        from utils.cloud_sync import CloudCredentials, KeyringCredentialStore, create_cloud_sync_worker
        from utils.crypto_sync import generate_master_key

        get_qapp()
        with MockTursoServer() as server:
            creds = CloudCredentials(server.base_url, "test-rw-token", "test-ro-token", generate_master_key())
            worker = create_cloud_sync_worker(
                None, creds=creds, store=KeyringCredentialStore(MemoryKeyringBackend())
            )
            out = []
            loop = QtCore.QEventLoop()
            worker.result_ready.connect(lambda r: (out.append(r), loop.quit()))
            timer = QtCore.QTimer()
            timer.setSingleShot(True)
            timer.timeout.connect(loop.quit)
            timer.start(3000)
            try:
                worker.start()
                loop.exec()
            finally:
                timer.stop()
                timer.deleteLater()
                dispose_qthread(worker, wait_ms=5000)
            self.assertEqual(len(out), 1)
            self.assertFalse(out[0]["success"])

    def test_f6_t2_05_real_windows_credential_manager_untouched(self):
        from utils.cloud_sync import (
            CloudCredentials,
            KeyringCredentialStore,
            clear_cloud_credentials,
            load_cloud_credentials,
            save_cloud_credentials,
            sync_to_cloud,
        )
        from utils.crypto_sync import generate_master_key

        key = generate_master_key()
        with MockTursoServer() as server, IsolatedDesktopWorkspace() as ws:
            store = KeyringCredentialStore(backend=ws.keyring)
            creds = CloudCredentials(server.base_url, "test-rw-token", "test-ro-token", key)
            with mock.patch("keyring.set_password") as real_set, mock.patch(
                "keyring.get_password"
            ) as real_get, mock.patch("keyring.delete_password") as real_del:
                save_cloud_credentials(creds, store=store)
                _ = load_cloud_credentials(store=store)
                sync_to_cloud(ws.db, creds=creds, store=store)
                clear_cloud_credentials(store=store)
                real_set.assert_not_called()
                real_get.assert_not_called()
                real_del.assert_not_called()

    def test_f6_t2_06_sequential_worker_reentrancy(self):
        from PyQt6 import QtCore
        from utils.cloud_sync import CloudCredentials, KeyringCredentialStore, create_cloud_sync_worker
        from utils.crypto_sync import decrypt_bytes, generate_master_key

        get_qapp()
        key = generate_master_key()
        with MockTursoServer() as server, IsolatedDesktopWorkspace() as ws:
            store = KeyringCredentialStore(ws.keyring)
            creds = CloudCredentials(server.base_url, "test-rw-token", "test-ro-token", key)
            ws.db.add_customer("Bir", "Müşteri", "", "05321110001", "", "", 0.0)
            w1 = create_cloud_sync_worker(ws.db, creds=creds, store=store)
            r1 = []
            l1 = QtCore.QEventLoop()
            w1.result_ready.connect(lambda r: (r1.append(r), l1.quit()))
            t1 = QtCore.QTimer()
            t1.setSingleShot(True)
            t1.timeout.connect(l1.quit)
            t1.start(5000)
            try:
                w1.start()
                l1.exec()
            finally:
                t1.stop()
                t1.deleteLater()
                dispose_qthread(w1, wait_ms=5000)
            self.assertTrue(r1[0]["success"])

            ws.db.add_customer("İki", "Müşteri", "", "05321110002", "", "", 0.0)
            w2 = create_cloud_sync_worker(ws.db, creds=creds, store=store)
            r2 = []
            l2 = QtCore.QEventLoop()
            w2.result_ready.connect(lambda r: (r2.append(r), l2.quit()))
            t2 = QtCore.QTimer()
            t2.setSingleShot(True)
            t2.timeout.connect(l2.quit)
            t2.start(5000)
            try:
                w2.start()
                l2.exec()
            finally:
                t2.stop()
                t2.deleteLater()
                dispose_qthread(w2, wait_ms=5000)
            self.assertTrue(r2[0]["success"])

            nonce, payload = server.query_db("SELECT nonce, payload FROM sync_snapshots WHERE id='latest'")[0]
            snap = json.loads(gzip.decompress(decrypt_bytes(nonce, payload, key)).decode("utf-8"))
            self.assertEqual(len(snap["customers"]), 2)


class Tier2DesktopF7CloudUnitSuiteBoundaryTests(unittest.TestCase):
    """F7 Tier 2: Cloud unit suite coverage & runtime hygiene (5 tests)."""

    def _run_cloud_suite_verbose(self):
        return subprocess.run(
            [sys.executable, "-m", "unittest", "tests/test_cloud_sync.py", "-v"],
            cwd=BASE_DIR,
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_f7_t2_01_suite_covers_wrong_key_and_tamper_rejection(self):
        proc = self._run_cloud_suite_verbose()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        output = proc.stdout + "\n" + proc.stderr
        self.assertIn("tamper", output.lower())
        self.assertIn("ok", output.lower())

    def test_f7_t2_02_suite_covers_pin_hash_and_secret_exclusion(self):
        proc = self._run_cloud_suite_verbose()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        output = proc.stdout + "\n" + proc.stderr
        self.assertIn("privacy", output.lower())

    def test_f7_t2_03_suite_covers_chunking_incremental_skip_and_delete(self):
        proc = self._run_cloud_suite_verbose()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        output = proc.stdout + "\n" + proc.stderr
        self.assertIn("chunking", output.lower())
        self.assertIn("delete", output.lower())

    def test_f7_t2_04_ephemeral_port_binding_avoids_port_8080_conflict(self):
        blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        bound = False
        try:
            try:
                blocker.bind(("127.0.0.1", 8080))
                blocker.listen(1)
                bound = True
            except OSError:
                bound = False
            proc = self._run_cloud_suite_verbose()
            self.assertEqual(proc.returncode, 0, proc.stderr)
        finally:
            if bound:
                blocker.close()
            else:
                blocker.close()

    def test_f7_t2_05_clean_teardown_exits_promptly_no_lingering_threads(self):
        t0 = time.monotonic()
        proc = self._run_cloud_suite_verbose()
        elapsed = time.monotonic() - t0
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertLess(elapsed, 15.0)


class Tier2DesktopF8SettingsUIBoundaryTests(unittest.TestCase):
    """F8 Tier 2: Settings UI edge cases & existing controls regression (6 tests)."""

    def _open_cat4(self, db, keyring_backend=None):
        from ui.main_window import MainWindow
        from utils.cloud_sync import KeyringCredentialStore

        get_qapp()
        store = KeyringCredentialStore(backend=keyring_backend) if keyring_backend is not None else None
        win = MainWindow(db=db, credential_store=store)
        win.sidebar_nav._on_nav_clicked(6)
        win.settings_nav_list.setCurrentRow(4)
        get_qapp().processEvents()
        return win

    def test_f8_t2_01_no_unescaped_ampersands_in_settings_buttons(self):
        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            win = self._open_cat4(ws.db, ws.keyring)
            try:
                _ = _find_cloud_section_and_controls(win)
                for w_size in ((1280, 800), (960, 680)):
                    win.resize(*w_size)
                    win.show()
                    get_qapp().processEvents()
                    assert_no_unescaped_ampersands(win)
            finally:
                dispose_main_window(win)

    def test_f8_t2_02_light_and_dark_theme_toggle_on_category4(self):
        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            win = self._open_cat4(ws.db, ws.keyring)
            try:
                _ = _find_cloud_section_and_controls(win)
                initial = win.is_dark_mode
                win.toggle_theme()
                get_qapp().processEvents()
                self.assertEqual(win.is_dark_mode, not initial)
                win.toggle_theme()
                get_qapp().processEvents()
                self.assertEqual(win.is_dark_mode, initial)
            finally:
                dispose_main_window(win)

    def test_f8_t2_03_test_connection_empty_url_or_bad_token_recovers_cleanly(self):
        from PyQt6 import QtWidgets

        with MockTursoServer() as server, IsolatedDesktopWorkspace() as ws, use_memory_keyring(
            ws.keyring
        ):
            win = self._open_cat4(ws.db, ws.keyring)
            try:
                controls = _find_cloud_section_and_controls(win)
                controls["url_edit"].setText("")
                controls["rw_edit"].setText("")
                with mock.patch.object(QtWidgets.QMessageBox, "warning"), mock.patch.object(
                    QtWidgets.QMessageBox, "critical"
                ), mock.patch.object(QtWidgets.QMessageBox, "information"):
                    controls["test_conn_btn"].click()
                    get_qapp().processEvents()
                    self.assertTrue(controls["test_conn_btn"].isEnabled())

                controls["url_edit"].setText(server.base_url)
                controls["rw_edit"].setText("bad-token-xyz")
                with mock.patch.object(QtWidgets.QMessageBox, "warning"), mock.patch.object(
                    QtWidgets.QMessageBox, "critical"
                ), mock.patch.object(QtWidgets.QMessageBox, "information"):
                    controls["test_conn_btn"].click()
                    _process_events_until(
                        lambda: controls["test_conn_btn"].isEnabled(), timeout_ms=3000
                    )
                    self.assertTrue(controls["test_conn_btn"].isEnabled())
            finally:
                dispose_main_window(win)

    def test_f8_t2_04_sync_now_guarded_when_unconfigured_or_concurrent(self):
        from PyQt6 import QtWidgets

        with MockTursoServer() as server, IsolatedDesktopWorkspace() as ws, use_memory_keyring(
            ws.keyring
        ):
            win = self._open_cat4(ws.db, ws.keyring)
            try:
                controls = _find_cloud_section_and_controls(win)
                controls["url_edit"].setText("")
                controls["rw_edit"].setText("")
                with mock.patch.object(QtWidgets.QMessageBox, "warning"), mock.patch.object(
                    QtWidgets.QMessageBox, "critical"
                ), mock.patch.object(QtWidgets.QMessageBox, "information"):
                    controls["sync_now_btn"].click()
                    get_qapp().processEvents()
                self.assertEqual(len(server.request_log), 0)

                # Rapid double-click with valid config should not spawn duplicate parallel uploads
                with mock.patch.object(QtWidgets.QMessageBox, "warning"), mock.patch.object(
                    QtWidgets.QMessageBox, "critical"
                ), mock.patch.object(QtWidgets.QMessageBox, "information"), mock.patch.object(
                    QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.StandardButton.Yes
                ):
                    controls["gen_key_btn"].click()
                    controls["url_edit"].setText(server.base_url)
                    controls["rw_edit"].setText("test-rw-token")
                    controls["ro_edit"].setText("test-ro-token")
                    server.response_delay = 0.2
                    controls["save_btn"].click()
                    get_qapp().processEvents()
                    controls["sync_now_btn"].click()
                    controls["sync_now_btn"].click()
                    _process_events_until(
                        lambda: bool(
                            server.query_db(
                                "SELECT name FROM sqlite_master WHERE type='table' AND name='sync_snapshots'"
                            )
                        )
                        and controls["sync_now_btn"].isEnabled(),
                        timeout_ms=5000,
                    )
                    get_qapp().processEvents()
                    snap_inserts = [
                        s
                        for e in server.request_log
                        for s in e["sqls"]
                        if "sync_snapshots" in s and "INSERT" in s.upper()
                    ]
                    self.assertEqual(len(snap_inserts), 1)
            finally:
                server.response_delay = 0.0
                dispose_main_window(win)

    def test_f8_t2_05_existing_backup_and_pin_controls_remain_functional(self):
        from PyQt6 import QtWidgets

        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            tmp_backup_dir = os.path.join(ws.temp_dir, "backups")
            os.makedirs(tmp_backup_dir, exist_ok=True)
            with mock.patch("ui.tabs.settings_tab.BACKUP_DIR", tmp_backup_dir), mock.patch(
                "ui.main_window.BACKUP_DIR", tmp_backup_dir
            ):
                win = self._open_cat4(ws.db, ws.keyring)
                try:
                    _ = _find_cloud_section_and_controls(win)
                    self.assertIsNotNone(win.backups_table)
                    self.assertIsNotNone(win.set_auto_backup_chk)
                    win.set_pin_1.setText("5678")
                    win.set_pin_2.setText("5678")
                    with mock.patch.object(QtWidgets.QMessageBox, "warning"):
                        win._save_pin_lock()
                    self.assertEqual(ws.db.get_setting("pin_enabled"), "1")
                    self.assertTrue(ws.db.get_setting("pin_hash"))
                finally:
                    dispose_main_window(win)

    def test_f8_t2_06_narrow_window_960x680_layout_and_toolbar_bounds(self):
        from PyQt6 import QtCore, QtWidgets
        from ui.widgets import ResponsiveToolbar

        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            win = self._open_cat4(ws.db, ws.keyring)
            try:
                _ = _find_cloud_section_and_controls(win)
                win.resize(960, 680)
                win.show()
                get_qapp().processEvents()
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
            finally:
                dispose_main_window(win)


class Tier2DesktopF9QrPairingBoundaryTests(unittest.TestCase):
    """F9 Tier 2: QR pairing validation & dialog safety (6 tests)."""

    def _open_cat4(self, db, keyring_backend):
        from ui.main_window import MainWindow
        from utils.cloud_sync import KeyringCredentialStore

        get_qapp()
        win = MainWindow(db=db, credential_store=KeyringCredentialStore(backend=keyring_backend))
        win.sidebar_nav._on_nav_clicked(6)
        win.settings_nav_list.setCurrentRow(4)
        get_qapp().processEvents()
        return win

    def _trigger_qr_expect_blocked(self, win, qr_btn):
        from PyQt6 import QtCore, QtWidgets

        modal_opened = [False]
        timer = QtCore.QTimer()
        timer.setInterval(20)
        deadline = time.monotonic() + 2.0

        def _close_unexpected_modal():
            dlg = QtWidgets.QApplication.activeModalWidget()
            if isinstance(dlg, QtWidgets.QDialog) and not isinstance(dlg, QtWidgets.QMessageBox):
                timer.stop()
                modal_opened[0] = True
                dlg.reject()
            elif time.monotonic() > deadline:
                timer.stop()

        timer.timeout.connect(_close_unexpected_modal)
        timer.start()
        try:
            with mock.patch.object(QtWidgets.QMessageBox, "warning") as warn_mock, mock.patch.object(
                QtWidgets.QMessageBox, "information"
            ), mock.patch.object(QtWidgets.QMessageBox, "critical"):
                qr_btn.click()
                get_qapp().processEvents()
        finally:
            timer.stop()
            timer.deleteLater()
            get_qapp().processEvents()
        return modal_opened[0], warn_mock.call_count

    def _run_qr_modal_action(self, win, qr_btn, action_cb) -> None:
        from PyQt6 import QtCore, QtWidgets

        timer = QtCore.QTimer()
        timer.setInterval(20)
        deadline = time.monotonic() + 3.0

        def _poll_modal():
            dlg = QtWidgets.QApplication.activeModalWidget()
            if dlg is None:
                for d in win.findChildren(QtWidgets.QDialog):
                    if d.isVisible():
                        dlg = d
                        break
            if isinstance(dlg, QtWidgets.QDialog) and not isinstance(dlg, QtWidgets.QMessageBox):
                timer.stop()
                try:
                    action_cb(dlg)
                finally:
                    dlg.accept()
            elif time.monotonic() > deadline:
                timer.stop()

        timer.timeout.connect(_poll_modal)
        timer.start()
        try:
            with mock.patch.object(QtWidgets.QMessageBox, "warning"), mock.patch.object(
                QtWidgets.QMessageBox, "information"
            ), mock.patch.object(QtWidgets.QMessageBox, "critical"):
                qr_btn.click()
                get_qapp().processEvents()
        finally:
            timer.stop()
            timer.deleteLater()
            get_qapp().processEvents()

    def test_f9_t2_01_missing_ro_token_blocks_qr_generation(self):
        from utils.crypto_sync import generate_master_key

        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            win = self._open_cat4(ws.db, ws.keyring)
            try:
                controls = _find_cloud_section_and_controls(win)
                controls["url_edit"].setText("https://kcm-sync.turso.io")
                controls["rw_edit"].setText("rw-token-only")
                controls["ro_edit"].setText("")
                controls["key_edit"].setText(generate_master_key())
                opened, _ = self._trigger_qr_expect_blocked(win, controls["qr_btn"])
                self.assertFalse(opened, "QR pairing dialog must NOT open when RO token is missing")
            finally:
                dispose_main_window(win)

    def test_f9_t2_02_missing_master_key_or_url_blocks_qr_generation(self):
        from utils.crypto_sync import generate_master_key

        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            win = self._open_cat4(ws.db, ws.keyring)
            try:
                controls = _find_cloud_section_and_controls(win)

                # Missing URL
                controls["url_edit"].setText("")
                controls["ro_edit"].setText("ro-token")
                controls["key_edit"].setText(generate_master_key())
                opened1, _ = self._trigger_qr_expect_blocked(win, controls["qr_btn"])
                self.assertFalse(opened1)

                # Missing Master Key
                controls["url_edit"].setText("https://kcm-sync.turso.io")
                controls["key_edit"].setText("")
                opened2, _ = self._trigger_qr_expect_blocked(win, controls["qr_btn"])
                self.assertFalse(opened2)
            finally:
                dispose_main_window(win)

    def test_f9_t2_03_identical_rw_and_ro_token_guard_or_separation(self):
        from utils.crypto_sync import generate_master_key

        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            win = self._open_cat4(ws.db, ws.keyring)
            try:
                controls = _find_cloud_section_and_controls(win)
                controls["url_edit"].setText("https://kcm-sync.turso.io")
                controls["rw_edit"].setText("IDENTICAL_SECRET_TOKEN")
                controls["ro_edit"].setText("IDENTICAL_SECRET_TOKEN")
                controls["key_edit"].setText(generate_master_key())

                opened, warn_count = self._trigger_qr_expect_blocked(win, controls["qr_btn"])
                self.assertTrue(
                    (not opened) or warn_count > 0,
                    "Identical RW and RO token must be warned or blocked from QR pairing",
                )
            finally:
                dispose_main_window(win)

    def test_f9_t2_04_no_unescaped_ampersands_in_qr_dialog_buttons(self):
        from utils.crypto_sync import generate_master_key

        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            win = self._open_cat4(ws.db, ws.keyring)
            try:
                controls = _find_cloud_section_and_controls(win)
                controls["url_edit"].setText("https://kcm-sync.turso.io")
                controls["rw_edit"].setText("rw_token")
                controls["ro_edit"].setText("ro_token")
                controls["key_edit"].setText(generate_master_key())

                checked = [False]

                def _check_dlg(dlg):
                    assert_no_unescaped_ampersands(dlg)
                    checked[0] = True

                self._run_qr_modal_action(win, controls["qr_btn"], _check_dlg)
                self.assertTrue(checked[0])
            finally:
                dispose_main_window(win)

    def test_f9_t2_05_invalid_master_key_rejected_before_qr_generation(self):
        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            win = self._open_cat4(ws.db, ws.keyring)
            try:
                controls = _find_cloud_section_and_controls(win)
                controls["url_edit"].setText("https://kcm-sync.turso.io")
                controls["rw_edit"].setText("rw_token")
                controls["ro_edit"].setText("ro_token")
                controls["key_edit"].setText("short-key")
                opened, _ = self._trigger_qr_expect_blocked(win, controls["qr_btn"])
                self.assertFalse(opened, "Invalid short master key must not open QR dialog")
            finally:
                dispose_main_window(win)

    def test_f9_t2_06_repeated_open_close_qr_dialog(self):
        from utils.crypto_sync import generate_master_key

        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            win = self._open_cat4(ws.db, ws.keyring)
            try:
                controls = _find_cloud_section_and_controls(win)
                controls["url_edit"].setText("https://kcm-sync.turso.io")
                controls["rw_edit"].setText("rw_token")
                controls["ro_edit"].setText("ro_token")
                controls["key_edit"].setText(generate_master_key())

                opened_count = [0]
                for _ in range(3):
                    self._run_qr_modal_action(
                        win,
                        controls["qr_btn"],
                        lambda _dlg: opened_count.__setitem__(0, opened_count[0] + 1),
                    )

                self.assertEqual(opened_count[0], 3)
            finally:
                dispose_main_window(win)


class Tier2DesktopF10AutoSyncCloseBoundaryTests(unittest.TestCase):
    """F10 Tier 2: Auto-sync on desktop close boundary/negative cases (6 tests)."""

    def _configure_creds(self, ws, url: str, rw: str = "test-rw-token"):
        from utils.cloud_sync import CloudCredentials, KeyringCredentialStore, save_cloud_credentials
        from utils.crypto_sync import generate_master_key

        creds = CloudCredentials(url, rw, "test-ro-token", generate_master_key())
        store = KeyringCredentialStore(ws.keyring)
        save_cloud_credentials(creds, store=store)
        return store

    def test_f10_t2_01_disabled_auto_sync_makes_zero_requests_on_close(self):
        from ui.main_window import MainWindow

        get_qapp()
        with MockTursoServer() as server, IsolatedDesktopWorkspace(in_memory=False) as ws, use_memory_keyring(
            ws.keyring
        ):
            ws.db.set_setting("auto_backup_on_close", "0")
            ws.db.set_setting("auto_cloud_sync_on_close", "0")
            store = self._configure_creds(ws, server.base_url)
            win = MainWindow(db=ws.db, credential_store=store)
            try:
                server.clear_logs()
                win.close()
                get_qapp().processEvents()
                self.assertEqual(server.request_log, [])
            finally:
                dispose_main_window(win)

    def test_f10_t2_02_in_memory_db_skips_auto_sync_on_close(self):
        from ui.main_window import MainWindow

        get_qapp()
        with MockTursoServer() as server, IsolatedDesktopWorkspace(in_memory=True) as ws, use_memory_keyring(
            ws.keyring
        ):
            ws.db.set_setting("auto_cloud_sync_on_close", "1")
            store = self._configure_creds(ws, server.base_url)
            win = MainWindow(db=ws.db, credential_store=store)
            try:
                server.clear_logs()
                win.close()
                get_qapp().processEvents()
                self.assertEqual(server.request_log, [])
            finally:
                dispose_main_window(win)

    def test_f10_t2_03_unconfigured_credentials_skip_auto_sync_silently(self):
        from PyQt6 import QtWidgets
        from ui.main_window import MainWindow
        from utils.cloud_sync import KeyringCredentialStore

        get_qapp()
        with IsolatedDesktopWorkspace(in_memory=False) as ws, use_memory_keyring(ws.keyring):
            ws.db.set_setting("auto_backup_on_close", "0")
            ws.db.set_setting("auto_cloud_sync_on_close", "1")
            win = MainWindow(db=ws.db, credential_store=KeyringCredentialStore(ws.keyring))
            try:
                with mock.patch.object(QtWidgets.QMessageBox, "warning") as w_m, mock.patch.object(
                    QtWidgets.QMessageBox, "critical"
                ) as c_m:
                    closed = win.close()
                    get_qapp().processEvents()
                    self.assertTrue(closed)
                    w_m.assert_not_called()
                    c_m.assert_not_called()
            finally:
                dispose_main_window(win)

    def test_f10_t2_04_unreachable_or_http_500_does_not_block_window_close(self):
        from PyQt6 import QtGui
        from ui.main_window import MainWindow

        get_qapp()
        with MockTursoServer() as server, IsolatedDesktopWorkspace(in_memory=False) as ws, use_memory_keyring(
            ws.keyring
        ):
            ws.db.set_setting("auto_backup_on_close", "0")
            ws.db.set_setting("auto_cloud_sync_on_close", "1")
            store = self._configure_creds(ws, server.base_url)
            server.inject_http_error(500, {"error": "down"}, count=5)
            win = MainWindow(db=ws.db, credential_store=store)
            try:
                ev = QtGui.QCloseEvent()
                win.closeEvent(ev)
                self.assertTrue(ev.isAccepted())
            finally:
                dispose_main_window(win)

    def test_f10_t2_05_ro_token_in_rw_slot_fails_safely_on_close(self):
        from PyQt6 import QtGui
        from ui.main_window import MainWindow

        get_qapp()
        with MockTursoServer() as server, IsolatedDesktopWorkspace(in_memory=False) as ws, use_memory_keyring(
            ws.keyring
        ):
            ws.db.set_setting("auto_backup_on_close", "0")
            ws.db.set_setting("auto_cloud_sync_on_close", "1")
            store = self._configure_creds(ws, server.base_url, rw="test-ro-token")
            win = MainWindow(db=ws.db, credential_store=store)
            try:
                ev = QtGui.QCloseEvent()
                win.closeEvent(ev)
                self.assertTrue(ev.isAccepted())
                self.assertTrue(any(e["status"] == 403 for e in server.request_log))
            finally:
                dispose_main_window(win)

    def test_f10_t2_06_db_conn_closed_cleanly_after_failed_auto_sync(self):
        import sqlite3
        from ui.main_window import MainWindow

        get_qapp()
        with MockTursoServer() as server, IsolatedDesktopWorkspace(in_memory=False) as ws, use_memory_keyring(
            ws.keyring
        ):
            ws.db.set_setting("auto_backup_on_close", "0")
            ws.db.set_setting("auto_cloud_sync_on_close", "1")
            store = self._configure_creds(ws, server.base_url)
            server.inject_http_error(500, {"error": "down"}, count=5)
            win = MainWindow(db=ws.db, credential_store=store)
            try:
                win.close()
                get_qapp().processEvents()
                with self.assertRaises(sqlite3.ProgrammingError):
                    ws.db.conn.execute("SELECT 1")
            finally:
                dispose_main_window(win)


if __name__ == "__main__":
    unittest.main()
