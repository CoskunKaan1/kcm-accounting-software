import base64
import gzip
import http.server
import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from cryptography.exceptions import InvalidTag

from database.db import Database
from utils.cloud_sync import (
    KEYRING_SERVICE,
    SAFE_SETTING_KEYS,
    CloudCredentials,
    InMemoryCredentialStore,
    KeyringCredentialStore,
    build_pairing_payload,
    build_pairing_payload_json,
    build_snapshot_dict,
    clear_cloud_credentials,
    collect_local_pdfs,
    create_cloud_sync_worker,
    load_cloud_credentials,
    save_cloud_credentials,
    sync_to_cloud,
)
from utils.crypto_sync import (
    CHUNK_SIZE,
    GCM_TAG_BYTES,
    MASTER_KEY_BYTES,
    NONCE_BYTES,
    decode_master_key,
    decrypt_bytes,
    encrypt_bytes,
    generate_master_key,
    hash_rel_path,
    sha256_bytes,
)
from utils.turso_client import (
    TursoClient,
    TursoError,
    TursoHTTPError,
    TursoQueryError,
    build_pipeline_url,
    decode_hrana_cell,
    encode_hrana_arg,
    normalize_turso_url,
)

try:
    from PyQt6 import QtCore, QtWidgets

    HAS_PYQT6 = True
    _APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
except ImportError:
    HAS_PYQT6 = False
    _APP = None


def _decode_hrana_arg_for_sqlite(arg: dict):
    atype = arg.get("type")
    if atype == "null":
        return None
    if atype == "integer":
        val = arg.get("value")
        if not isinstance(val, str):
            raise ValueError(f"Hrana integer value must be str, got {type(val).__name__}")
        return int(val)
    if atype == "float":
        return float(arg["value"])
    if atype == "text":
        return str(arg.get("value", ""))
    if atype == "blob":
        if "base64" not in arg:
            raise ValueError("Hrana blob arg missing 'base64' key")
        b64 = str(arg["base64"])
        b64 += "=" * ((-len(b64)) % 4)
        return base64.b64decode(b64)
    raise ValueError(f"Unsupported arg type: {atype}")


def _encode_sqlite_cell_for_hrana(val) -> dict:
    if val is None:
        return {"type": "null"}
    if isinstance(val, bool):
        return {"type": "integer", "value": "1" if val else "0"}
    if isinstance(val, int):
        return {"type": "integer", "value": str(val)}
    if isinstance(val, float):
        return {"type": "float", "value": val}
    if isinstance(val, str):
        return {"type": "text", "value": val}
    if isinstance(val, (bytes, bytearray, memoryview)):
        return {
            "type": "blob",
            "base64": base64.b64encode(bytes(val)).decode("ascii"),
        }
    return {"type": "text", "value": str(val)}


class MockTursoServer:
    """In-memory SQLite backed local HTTP Hrana v2 `/v2/pipeline` mock server."""

    def __init__(self, rw_token: str = "rw-secret-token", ro_token: str = "ro-secret-token") -> None:
        self.rw_token = rw_token
        self.ro_token = ro_token
        self.conn = sqlite3.connect(":memory:", check_same_thread=False)
        self.lock = threading.Lock()
        self.sql_log: list[tuple[str, list]] = []
        self.force_http_status: int | None = None
        self.response_delay: float = 0.0

        server_ref = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_POST(self):
                if server_ref.response_delay > 0:
                    time.sleep(server_ref.response_delay)

                if self.path != "/v2/pipeline":
                    self.send_response(404)
                    self.end_headers()
                    self.wfile.write(b'{"error":"Not Found"}')
                    return

                if server_ref.force_http_status is not None:
                    code = server_ref.force_http_status
                    self.send_response(code)
                    self.end_headers()
                    self.wfile.write(f'{{"error":"Forced HTTP {code}"}}'.encode("utf-8"))
                    return

                auth = self.headers.get("Authorization", "")
                if not auth.startswith("Bearer "):
                    self.send_response(401)
                    self.end_headers()
                    self.wfile.write(b'{"error":"Missing Bearer token"}')
                    return

                token = auth[len("Bearer ") :].strip()
                if token == server_ref.rw_token:
                    is_readonly = False
                elif token == server_ref.ro_token:
                    is_readonly = True
                else:
                    self.send_response(401)
                    self.end_headers()
                    self.wfile.write(b'{"error":"Invalid token"}')
                    return

                length = int(self.headers.get("Content-Length") or 0)
                raw_body = self.rfile.read(length)
                try:
                    req_json = json.loads(raw_body.decode("utf-8"))
                except json.JSONDecodeError:
                    self.send_response(400)
                    self.end_headers()
                    self.wfile.write(b'{"error":"Invalid JSON"}')
                    return

                requests_list = req_json.get("requests") or []
                results = []

                for item in requests_list:
                    rtype = item.get("type")
                    if rtype == "close":
                        results.append({"type": "ok", "response": {"type": "close"}})
                        continue
                    if rtype != "execute":
                        results.append(
                            {
                                "type": "error",
                                "error": {"message": f"Unsupported request type: {rtype}", "code": "BAD_REQ"},
                            }
                        )
                        continue

                    stmt = item.get("stmt") or {}
                    sql = str(stmt.get("sql") or "")
                    raw_args = stmt.get("args") or []
                    try:
                        bind_args = [_decode_hrana_arg_for_sqlite(a) for a in raw_args]
                    except ValueError as exc:
                        self.send_response(400)
                        self.end_headers()
                        self.wfile.write(json.dumps({"error": str(exc)}).encode("utf-8"))
                        return

                    first_word = (sql.strip().split(None, 1)[0] if sql.strip() else "").upper()
                    if is_readonly and first_word not in ("SELECT", "WITH", "EXPLAIN"):
                        self.send_response(403)
                        self.end_headers()
                        self.wfile.write(b'{"error":"Read-only token cannot execute write SQL"}')
                        return

                    with server_ref.lock:
                        server_ref.sql_log.append((sql, bind_args))
                        try:
                            cur = server_ref.conn.execute(sql, bind_args)
                            if cur.description:
                                cols = [{"name": d[0]} for d in cur.description]
                                rows = [
                                    [_encode_sqlite_cell_for_hrana(cell) for cell in r]
                                    for r in cur.fetchall()
                                ]
                                affected = 0
                            else:
                                cols = []
                                rows = []
                                affected = max(cur.rowcount, 0)
                            server_ref.conn.commit()
                            results.append(
                                {
                                    "type": "ok",
                                    "response": {
                                        "type": "execute",
                                        "result": {
                                            "cols": cols,
                                            "rows": rows,
                                            "affected_row_count": affected,
                                            "last_insert_rowid": str(cur.lastrowid) if cur.lastrowid else None,
                                        },
                                    },
                                }
                            )
                        except sqlite3.Error as exc:
                            server_ref.conn.rollback()
                            results.append(
                                {
                                    "type": "error",
                                    "error": {"message": str(exc), "code": "SQLITE_ERROR"},
                                }
                            )

                resp_bytes = json.dumps({"results": results}).encode("utf-8")
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(resp_bytes)))
                    self.end_headers()
                    self.wfile.write(resp_bytes)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

        self._httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

    def clear_log(self) -> None:
        with self.lock:
            self.sql_log.clear()

    def close(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        self.conn.close()


class CryptoSyncTests(unittest.TestCase):
    def test_generate_and_decode_master_key_padding_and_validation(self):
        key_b64 = generate_master_key()
        raw = decode_master_key(key_b64)
        self.assertEqual(len(raw), MASTER_KEY_BYTES)

        # Unpadded Base64URL should decode identically
        unpadded = key_b64.rstrip("=")
        self.assertEqual(decode_master_key(unpadded), raw)
        self.assertEqual(decode_master_key(f"  {unpadded}  "), raw)

        # Reject invalid inputs
        for bad in (
            "",
            "   ",
            "short",
            base64.urlsafe_b64encode(b"a" * 31).decode("ascii"),
            base64.urlsafe_b64encode(b"a" * 33).decode("ascii"),
            key_b64[:-1] + "@",
            key_b64.replace("-", "+").replace("_", "/") if ("-" in key_b64 or "_" in key_b64) else "a+" * 22,
        ):
            with self.assertRaises(ValueError):
                decode_master_key(bad)

        with self.assertRaises(ValueError):
            decode_master_key(None)  # type: ignore[arg-type]

    def test_aes_gcm_roundtrip_and_tamper_rejection(self):
        key1 = generate_master_key()
        key2 = generate_master_key()

        for pt in (b"", b"Merhaba KCM Sigorta \xc5\x9f\xc4\x9f\xc3\xbc\xc3\xb6\xc3\xa7\xc4\xb1", os.urandom(4096)):
            nonce, ct = encrypt_bytes(pt, key1)
            self.assertEqual(len(nonce), NONCE_BYTES)
            self.assertEqual(len(ct), len(pt) + GCM_TAG_BYTES)
            self.assertEqual(decrypt_bytes(nonce, ct, key1), pt)

            # Wrong key rejected
            with self.assertRaises(InvalidTag):
                decrypt_bytes(nonce, ct, key2)

            # 1-bit flip in nonce rejected
            bad_nonce = bytearray(nonce)
            bad_nonce[0] ^= 0x01
            with self.assertRaises(InvalidTag):
                decrypt_bytes(bytes(bad_nonce), ct, key1)

            # 1-bit flip in ciphertext/tag rejected
            bad_ct = bytearray(ct)
            bad_ct[0] ^= 0x01
            with self.assertRaises(InvalidTag):
                decrypt_bytes(nonce, bytes(bad_ct), key1)

            bad_tag = bytearray(ct)
            bad_tag[-1] ^= 0x80
            with self.assertRaises(InvalidTag):
                decrypt_bytes(nonce, bytes(bad_tag), key1)

        with self.assertRaises(ValueError):
            decrypt_bytes(b"short", b"0" * 32, key1)
        with self.assertRaises(ValueError):
            decrypt_bytes(b"0" * 12, b"short", key1)

    def test_hash_rel_path_normalization_and_turkish_filenames(self):
        h1 = hash_rel_path(r"  /Müşteri_12\poliçe_şğüöçı.pdf  ")
        h2 = hash_rel_path("Müşteri_12/poliçe_şğüöçı.pdf")
        h3 = hash_rel_path("///Müşteri_12\\poliçe_şğüöçı.pdf")
        self.assertEqual(h1, h2)
        self.assertEqual(h2, h3)
        self.assertEqual(len(h1), 64)
        self.assertEqual(h1, h1.lower())

        for empty_path in ("", "   ", "/", "\\\\", " / "):
            with self.assertRaises(ValueError):
                hash_rel_path(empty_path)

        self.assertEqual(
            sha256_bytes(b"abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )


class TursoClientTests(unittest.TestCase):
    def setUp(self):
        self.server = MockTursoServer()

    def tearDown(self):
        self.server.close()

    def test_url_normalization_and_pipeline_dedup(self):
        self.assertEqual(normalize_turso_url("libsql://my-db.turso.io/"), "https://my-db.turso.io")
        self.assertEqual(
            build_pipeline_url("libsql://my-db.turso.io/v2/pipeline/"),
            "https://my-db.turso.io/v2/pipeline",
        )
        self.assertEqual(
            build_pipeline_url("https://my-db.turso.io/v2/pipeline"),
            "https://my-db.turso.io/v2/pipeline",
        )
        self.assertEqual(
            build_pipeline_url("http://127.0.0.1:8080/"),
            "http://127.0.0.1:8080/v2/pipeline",
        )

        for bad_url in ("", "   ", "ws://db.turso.io", "ftp://db.turso.io", "https:///nohost"):
            with self.assertRaises(ValueError):
                normalize_turso_url(bad_url)

    def test_hrana_typed_encoding_and_decoding(self):
        self.assertEqual(encode_hrana_arg(None), {"type": "null"})
        self.assertEqual(encode_hrana_arg(True), {"type": "integer", "value": "1"})
        self.assertEqual(encode_hrana_arg(False), {"type": "integer", "value": "0"})
        self.assertEqual(encode_hrana_arg(2**62), {"type": "integer", "value": str(2**62)})
        self.assertEqual(encode_hrana_arg(-(2**62)), {"type": "integer", "value": str(-(2**62))})
        self.assertEqual(encode_hrana_arg(12.5), {"type": "float", "value": 12.5})
        self.assertEqual(encode_hrana_arg("Türkçe"), {"type": "text", "value": "Türkçe"})
        self.assertEqual(
            encode_hrana_arg(bytearray(b"\x00\xff")),
            {"type": "blob", "base64": "AP8="},
        )
        self.assertEqual(
            encode_hrana_arg(memoryview(b"\x01\x02")),
            {"type": "blob", "base64": "AQI="},
        )

        with self.assertRaises(ValueError):
            encode_hrana_arg(2**63)
        with self.assertRaises(ValueError):
            encode_hrana_arg(float("nan"))
        with self.assertRaises(ValueError):
            encode_hrana_arg(float("inf"))

        # Unpadded base64 blob decoding
        self.assertEqual(decode_hrana_cell({"type": "blob", "base64": "AQI"}), b"\x01\x02")
        self.assertEqual(decode_hrana_cell({"type": "integer", "value": "42"}), 42)
        self.assertIsNone(decode_hrana_cell({"type": "null"}))

    def test_client_execution_auth_errors_and_timeout(self):
        rw_client = TursoClient(self.server.url, self.server.rw_token)
        ro_client = TursoClient(self.server.url, self.server.ro_token)
        bad_client = TursoClient(self.server.url, "invalid-token-xyz")

        self.assertNotIn(self.server.rw_token, repr(rw_client))
        self.assertEqual(rw_client.test_connection(), (True, "Turso bağlantısı başarılı."))
        self.assertEqual(ro_client.test_connection(), (True, "Turso bağlantısı başarılı."))

        ok, msg = bad_client.test_connection()
        self.assertFalse(ok)
        self.assertIn("401", msg)
        self.assertNotIn("invalid-token-xyz", msg)

        rw_client.ensure_remote_schema()
        tables = ro_client.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        self.assertEqual(
            [r[0] for r in tables["rows"]],
            ["encrypted_pdf_chunks", "encrypted_pdf_meta", "sync_snapshots"],
        )

        # RO token blocked from writing (HTTP 403)
        with self.assertRaises(TursoHTTPError) as ctx:
            ro_client.execute(
                "INSERT INTO sync_snapshots (id, schema_version, updated_at, sha256, nonce, payload) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("latest", 1, "2026-01-01T00:00:00Z", "abc", b"n" * 12, b"p" * 16),
            )
        self.assertEqual(ctx.exception.status_code, 403)
        self.assertNotIn(self.server.ro_token, str(ctx.exception))

        # SQL error raises TursoQueryError
        with self.assertRaises(TursoQueryError):
            rw_client.execute("SELECT * FROM nonexistent_table_xyz")

        # HTTP 500 handling
        self.server.force_http_status = 500
        try:
            with self.assertRaises(TursoHTTPError) as err500:
                rw_client.execute("SELECT 1")
            self.assertEqual(err500.exception.status_code, 500)
        finally:
            self.server.force_http_status = None

        # Timeout handling
        self.server.response_delay = 0.35
        try:
            short_client = TursoClient(self.server.url, self.server.rw_token, timeout=0.05)
            with self.assertRaises(TursoError):
                short_client.execute("SELECT 1")
        finally:
            self.server.response_delay = 0.0


class CloudSyncEngineTests(unittest.TestCase):
    def setUp(self):
        self.server = MockTursoServer()
        self.master_key = generate_master_key()
        self.store = InMemoryCredentialStore()
        self.creds = CloudCredentials(
            turso_url=self.server.url,
            rw_token=self.server.rw_token,
            ro_token=self.server.ro_token,
            master_key=self.master_key,
        )
        self.db = Database(":memory:")
        self.temp_dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.db.close()
        self.temp_dir.cleanup()
        self.server.close()

    def _write_temp_file(self, name: str, data: bytes) -> str:
        path = os.path.join(self.temp_dir.name, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def test_snapshot_privacy_schema_and_agency_profile_mapping(self):
        # Set agency profile, safe settings, and sensitive/local settings
        self.db.set_setting("agency_name", "KCM Test Sigorta")
        self.db.set_setting("agency_levha_no", "T12345")
        self.db.set_setting("agency_tax_office", "Kadıköy")
        self.db.set_setting("agency_tax_no", "1234567890")
        self.db.set_setting("agency_phone", "02165550000")
        self.db.set_setting("agency_address", "İstanbul")
        self.db.set_setting("agency_pdf_footer", "Test Altbilgi")

        for idx, key in enumerate(SAFE_SETTING_KEYS):
            self.db.set_setting(key, f"safe_val_{idx}")

        # Sensitive & local-only keys that MUST NEVER be exported
        for forbidden_key in (
            "pin_hash",
            "pin_enabled",
            "auto_backup_on_close",
            "max_backups",
            "auto_fetch_tcmb",
            "auto_cloud_sync_on_close",
            "last_cloud_sync_at",
            "rw_token",
            "master_key",
        ):
            self.db.set_setting(forbidden_key, f"SECRET_{forbidden_key}")

        cid = self.db.add_customer(
            "Ahmet", "Öztürk", "12345678901", "05321112233", "Ankara", "Not", 0.0, "06 ABC 12", "AB 1234"
        )
        tx_id = self.db.add_transaction(
            cid,
            3000.0,
            "Kasko Poliçesi",
            "expense",
            "card",
            policy_type="Kasko",
            insurance_company="Allianz Sigorta",
            policy_no="POL-100",
            plate_no="06 ABC 12",
            end_date="2027-06-01",
            currency="USD",
            original_amount=100.0,
            exchange_rate=30.0,
            commission_rate=15.0,
            installment_count=2,
        )
        insts = self.db.get_installments(tx_id)
        self.assertEqual(len(insts), 2)
        self.db.mark_installment_paid(insts[0][0], create_income_tx=True, payment_type="card")

        ep_active = self.db.add_external_policy(
            "Mehmet Demir", "98765432109", "05334445566", "34 XYZ 99", "CD 9999",
            "CHS001", "Axa Sigorta", "Trafik Sigortası", "EXT-1",
            "2026-01-01", "2027-01-01", 4500.0, "Dış poliçe",
        )
        ep_renewed = self.db.add_external_policy(
            "Ayşe Kaya", "11122233344", "05357778899", "35 KLM 55", "", "",
            "Sompo Sigorta", "DASK", "EXT-2", "2025-01-01", "2026-01-01", 1200.0, "",
        )
        self.db.mark_external_policy_renewed(ep_renewed, True)
        doc_file = self._write_temp_file("snap_doc.pdf", b"%PDF-1.4 snap")
        self.db.add_customer_document(cid, doc_file, transaction_id=tx_id, title="Poliçe")
        self.db.save_exchange_rates(
            [{"currency": "USD", "name": "ABD DOLARI", "forex_buying": 30.0, "forex_selling": 30.2, "banknote_selling": 30.3}],
            "26.11.2026",
        )

        res = sync_to_cloud(self.db, creds=self.creds, store=self.store)
        self.assertTrue(res["success"], res)
        self.assertEqual(res["customer_count"], 1)
        self.assertEqual(res["external_policy_count"], 2)

        # Fetch via RO token and decrypt/decompress
        ro_client = TursoClient(self.server.url, self.server.ro_token)
        snap_row = ro_client.execute(
            "SELECT schema_version, updated_at, sha256, nonce, payload FROM sync_snapshots WHERE id = 'latest'"
        )["dicts"][0]
        self.assertEqual(snap_row["schema_version"], 1)

        gz_bytes = decrypt_bytes(snap_row["nonce"], snap_row["payload"], self.master_key)
        raw_json = gzip.decompress(gz_bytes)
        self.assertEqual(sha256_bytes(raw_json), snap_row["sha256"])

        snap = json.loads(raw_json.decode("utf-8"))
        self.assertEqual(snap["schema_version"], 1)
        self.assertTrue(snap["exported_at"].endswith("Z"))

        # Verify exact PROJECT.md § Interface Contracts #3 agency_profile keys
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
        self.assertEqual(snap["agency_profile"]["agency_levha_no"], "T12345")
        self.assertEqual(snap["agency_profile"]["agency_phone"], "02165550000")

        # Verify allowlisted settings ONLY and absence of sensitive keys
        self.assertEqual(set(snap["settings"].keys()), set(SAFE_SETTING_KEYS))
        raw_json_str = raw_json.decode("utf-8")
        for forbidden in (
            "pin_hash",
            "pin_enabled",
            "auto_backup_on_close",
            "max_backups",
            "auto_fetch_tcmb",
            "auto_cloud_sync_on_close",
            self.server.rw_token,
            self.master_key,
        ):
            self.assertNotIn(forbidden, raw_json_str)

        # Verify exact columns for all 6 tables
        self.assertEqual(len(snap["customers"]), 1)
        self.assertEqual(
            set(snap["customers"][0].keys()),
            {"id", "first_name", "last_name", "tc_no", "phone", "address", "notes", "debt", "plate_no", "ruhsat_no"},
        )
        self.assertGreaterEqual(len(snap["transactions"]), 1)
        self.assertEqual(
            set(snap["transactions"][0].keys()),
            {
                "id", "customer_id", "amount", "description", "transaction_type", "payment_type",
                "date", "policy_type", "insurance_company", "policy_no", "plate_no", "end_date",
                "ruhsat_no", "is_adjustment", "is_renewed", "currency", "original_amount",
                "exchange_rate", "commission_rate", "commission_amount", "installment_count",
                "parent_transaction_id",
            },
        )
        # Includes both active and renewed external policies
        self.assertEqual({ep["id"] for ep in snap["external_policies"]}, {ep_active, ep_renewed})
        self.assertEqual(
            set(snap["external_policies"][0].keys()),
            {
                "id", "customer_name", "tc_no", "phone", "plate_no", "ruhsat_no", "chassis_no",
                "insurance_company", "policy_type", "policy_no", "issue_date", "end_date",
                "premium", "notes", "created_at", "is_renewed", "currency", "original_amount",
                "exchange_rate", "pdf_rel_path",
            },
        )
        self.assertEqual(len(snap["policy_installments"]), 2)
        self.assertEqual(
            set(snap["policy_installments"][0].keys()),
            {"id", "transaction_id", "installment_no", "due_date", "amount", "is_paid", "paid_date", "payment_tx_id"},
        )
        self.assertIsNotNone(snap["policy_installments"][0]["payment_tx_id"])
        self.assertEqual(len(snap["customer_documents"]), 1)
        self.assertEqual(
            set(snap["customer_documents"][0].keys()),
            {"id", "customer_id", "transaction_id", "doc_type", "title", "file_name", "rel_path", "file_size", "created_at"},
        )
        self.assertEqual(len(snap["exchange_rates"]), 1)
        self.assertEqual(
            set(snap["exchange_rates"][0].keys()),
            {"currency", "name", "forex_buying", "forex_selling", "banknote_selling", "bulletin_date", "updated_at"},
        )

    def test_pdf_chunking_reassembly_incremental_shrink_and_delete(self):
        cid = self.db.add_customer("Fatma", "Şahin", "", "05320001122", "", "", 0.0)

        data_0 = b""
        data_small = b"%PDF-1.4 small pdf content " + os.urandom(1200)
        data_exact = b"%PDF-1.4" + os.urandom(CHUNK_SIZE - 8)
        data_plus1 = b"%PDF-1.4" + os.urandom(CHUNK_SIZE + 1 - 8)
        data_big = b"%PDF-1.4" + os.urandom(1_200_000 - 8)

        f0 = self._write_temp_file("empty.pdf", data_0)
        f_small = self._write_temp_file("poliçe_şğüöçı.pdf", data_small)
        f_exact = self._write_temp_file("exact_512k.pdf", data_exact)
        f_plus1 = self._write_temp_file("plus1_512k.pdf", data_plus1)
        f_big = self._write_temp_file("big_1_2mb.pdf", data_big)

        doc_0 = self.db.add_customer_document(cid, f0, title="Boş PDF")
        doc_small = self.db.add_customer_document(cid, f_small, title="Türkçe PDF")
        doc_exact = self.db.add_customer_document(cid, f_exact, title="Tam 512KB")
        ep_plus1 = self.db.add_external_policy(
            "Dış Müşteri 1", policy_no="EP1", source_pdf_path=f_plus1
        )
        ep_big = self.db.add_external_policy(
            "Dış Müşteri 2", policy_no="EP2", source_pdf_path=f_big
        )

        # Sync 1: upload all 5 PDFs
        res1 = sync_to_cloud(self.db, creds=self.creds, store=self.store)
        self.assertTrue(res1["success"], res1)
        self.assertEqual(res1["pdf_total"], 5)
        self.assertEqual(res1["pdf_uploaded"], 5)
        self.assertEqual(res1["pdf_skipped"], 0)
        self.assertEqual(res1["pdf_deleted"], 0)

        ro_client = TursoClient(self.server.url, self.server.ro_token)
        expected_items = [
            (self.db.get_customer_document(doc_0)["rel_path"], data_0, 0),
            (self.db.get_customer_document(doc_small)["rel_path"], data_small, 1),
            (self.db.get_customer_document(doc_exact)["rel_path"], data_exact, 1),
            (
                self.db.conn.execute("SELECT pdf_rel_path FROM external_policies WHERE id = ?", (ep_plus1,)).fetchone()[0],
                data_plus1,
                2,
            ),
            (
                self.db.conn.execute("SELECT pdf_rel_path FROM external_policies WHERE id = ?", (ep_big,)).fetchone()[0],
                data_big,
                3,
            ),
        ]

        for rel_path, expected_bytes, expected_chunks in expected_items:
            ph = hash_rel_path(rel_path)
            meta = ro_client.execute(
                "SELECT sha256, total_chunks, size_bytes FROM encrypted_pdf_meta WHERE path_hash = ?",
                (ph,),
            )["dicts"][0]
            self.assertEqual(meta["sha256"], sha256_bytes(expected_bytes))
            self.assertEqual(meta["total_chunks"], expected_chunks)
            self.assertEqual(meta["size_bytes"], len(expected_bytes))

            chunks = ro_client.execute(
                "SELECT chunk_index, nonce, payload FROM encrypted_pdf_chunks WHERE path_hash = ? ORDER BY chunk_index ASC",
                (ph,),
            )["dicts"]
            self.assertEqual(len(chunks), expected_chunks)
            nonces = [c["nonce"] for c in chunks]
            self.assertEqual(len(set(nonces)), len(nonces), "Each chunk must use a fresh nonce")
            reassembled = b"".join(
                decrypt_bytes(c["nonce"], c["payload"], self.master_key) for c in chunks
            )
            self.assertEqual(reassembled, expected_bytes)

        # Sync 2: unchanged -> all 5 skipped, zero chunk INSERTs in server log
        self.server.clear_log()
        res2 = sync_to_cloud(self.db, creds=self.creds, store=self.store)
        self.assertTrue(res2["success"])
        self.assertEqual(res2["pdf_uploaded"], 0)
        self.assertEqual(res2["pdf_skipped"], 5)
        self.assertEqual(res2["pdf_deleted"], 0)
        chunk_inserts = [
            sql for sql, _ in self.server.sql_log
            if "INSERT" in sql.upper() and "encrypted_pdf_chunks" in sql
        ]
        self.assertEqual(chunk_inserts, [])

        # Sync 3: shrink the 1.2 MB PDF (3 chunks) down to 100 KB (1 chunk) -> stale chunks 1 & 2 deleted
        big_rel = expected_items[4][0]
        big_abs = self.db.resolve_document_path(big_rel)
        shrunk_data = b"%PDF-1.4 shrunk " + os.urandom(100_000)
        with open(big_abs, "wb") as f:
            f.write(shrunk_data)

        res3 = sync_to_cloud(self.db, creds=self.creds, store=self.store)
        self.assertTrue(res3["success"])
        self.assertEqual(res3["pdf_uploaded"], 1)
        self.assertEqual(res3["pdf_skipped"], 4)

        big_hash = hash_rel_path(big_rel)
        big_meta = ro_client.execute(
            "SELECT sha256, total_chunks, size_bytes FROM encrypted_pdf_meta WHERE path_hash = ?",
            (big_hash,),
        )["dicts"][0]
        self.assertEqual(big_meta["total_chunks"], 1)
        self.assertEqual(big_meta["size_bytes"], len(shrunk_data))
        big_chunks = ro_client.execute(
            "SELECT chunk_index, nonce, payload FROM encrypted_pdf_chunks WHERE path_hash = ? ORDER BY chunk_index ASC",
            (big_hash,),
        )["dicts"]
        self.assertEqual([c["chunk_index"] for c in big_chunks], [0])
        self.assertEqual(
            decrypt_bytes(big_chunks[0]["nonce"], big_chunks[0]["payload"], self.master_key),
            shrunk_data,
        )

        # Sync 4: delete 1 customer doc and 1 external policy -> 2 remote PDFs cleaned up
        self.db.delete_customer_document(doc_small)
        self.db.delete_external_policy(ep_plus1)

        res4 = sync_to_cloud(self.db, creds=self.creds, store=self.store)
        self.assertTrue(res4["success"])
        self.assertEqual(res4["pdf_total"], 3)
        self.assertEqual(res4["pdf_deleted"], 2)

        for deleted_rel in (expected_items[1][0], expected_items[3][0]):
            dh = hash_rel_path(deleted_rel)
            self.assertEqual(
                ro_client.execute("SELECT COUNT(*) FROM encrypted_pdf_meta WHERE path_hash = ?", (dh,))["rows"][0][0],
                0,
            )
            self.assertEqual(
                ro_client.execute("SELECT COUNT(*) FROM encrypted_pdf_chunks WHERE path_hash = ?", (dh,))["rows"][0][0],
                0,
            )

    def test_credential_store_and_pairing_payload_never_contains_rw_token(self):
        creds = CloudCredentials(
            turso_url="libsql://kcm-prod.turso.io/v2/pipeline/",
            rw_token="rw_SUPER_SECRET_WRITE",
            ro_token="ro_READ_ONLY",
            master_key=self.master_key,
        )
        save_cloud_credentials(creds, store=self.store)
        loaded = load_cloud_credentials(store=self.store)
        self.assertEqual(loaded, creds)
        self.assertTrue(loaded.is_sync_configured())
        self.assertTrue(loaded.is_pairing_configured())
        self.assertNotIn("rw_SUPER_SECRET_WRITE", repr(loaded))
        self.assertNotIn(self.master_key, repr(loaded))

        # KeyringCredentialStore wrapper with mocked keyring module
        fake_kr = mock.MagicMock()
        fake_kr.get_password.return_value = "val"
        kr_store = KeyringCredentialStore(backend=fake_kr)
        kr_store.set(KEYRING_SERVICE, "turso_url", "https://example.turso.io")
        fake_kr.set_password.assert_called_once_with(KEYRING_SERVICE, "turso_url", "https://example.turso.io")
        self.assertEqual(kr_store.get(KEYRING_SERVICE, "turso_url"), "val")

        class PasswordDeleteError(Exception):
            pass

        fake_kr.delete_password.side_effect = PasswordDeleteError("not found")
        kr_store.delete(KEYRING_SERVICE, "turso_url")  # must not raise

        pairing = build_pairing_payload(loaded)
        self.assertEqual(
            set(pairing.keys()),
            {"turso_url", "read_only_token", "master_key"},
        )
        self.assertEqual(pairing["turso_url"], "https://kcm-prod.turso.io")
        self.assertEqual(pairing["read_only_token"], "ro_READ_ONLY")
        self.assertEqual(pairing["master_key"], self.master_key)

        pairing_json = build_pairing_payload_json(loaded)
        self.assertNotIn("rw_SUPER_SECRET_WRITE", pairing_json)
        self.assertNotIn("rw_token", pairing_json)
        self.assertNotIn("read_write_token", pairing_json)

        clear_cloud_credentials(store=self.store)
        cleared = load_cloud_credentials(store=self.store)
        self.assertEqual(cleared, CloudCredentials())

    def test_sync_failure_does_not_leak_secrets_in_logs_or_result(self):
        self.server.force_http_status = 500
        try:
            with self.assertLogs("utils.cloud_sync", level="WARNING") as cm:
                res = sync_to_cloud(self.db, creds=self.creds, store=self.store)
            self.assertFalse(res["success"])
            joined_logs = "\n".join(cm.output)
            for secret in (self.creds.rw_token, self.creds.ro_token, self.creds.master_key):
                self.assertNotIn(secret, joined_logs)
                self.assertNotIn(secret, res["error"])
        finally:
            self.server.force_http_status = None

    def test_collect_local_pdfs_skips_missing_and_traversal_paths(self):
        cid = self.db.add_customer("Can", "Yılmaz", "", "", "", "", 0.0)
        self.db.conn.execute(
            "INSERT INTO customer_documents (customer_id, title, file_name, rel_path, file_size, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (cid, "Traversal", "x.pdf", "../../etc/passwd", 10, "2026-11-26 10:00:00"),
        )
        self.db.conn.execute(
            "INSERT INTO customer_documents (customer_id, title, file_name, rel_path, file_size, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (cid, "Missing", "missing.pdf", "nonexistent/missing.pdf", 10, "2026-11-26 10:00:00"),
        )
        self.db.conn.commit()
        pdfs = collect_local_pdfs(self.db)
        self.assertEqual(pdfs, [])

    @unittest.skipUnless(HAS_PYQT6, "PyQt6 bu Python ortamında kurulu değil")
    def test_headless_qthread_worker_on_in_memory_db(self):
        cid = self.db.add_customer("Zeynep", "Arslan", "11111111111", "05329990011", "", "", 0.0)
        pdf_bytes = b"%PDF-1.4 qthread test payload"
        pdf_path = self._write_temp_file("qthread.pdf", pdf_bytes)
        self.db.add_customer_document(cid, pdf_path, title="QThread Belge")

        worker = create_cloud_sync_worker(self.db, creds=self.creds, store=self.store)
        results = []
        loop = QtCore.QEventLoop()

        def on_result(res):
            results.append(res)
            loop.quit()

        worker.result_ready.connect(on_result)
        QtCore.QTimer.singleShot(5000, loop.quit)
        worker.start()
        loop.exec()
        worker.wait(2000)

        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]["success"], results[0])
        self.assertEqual(results[0]["customer_count"], 1)
        self.assertEqual(results[0]["pdf_uploaded"], 1)

        ro_client = TursoClient(self.server.url, self.server.ro_token)
        snap_count = ro_client.execute("SELECT COUNT(*) FROM sync_snapshots")["rows"][0][0]
        self.assertEqual(snap_count, 1)


if __name__ == "__main__":
    unittest.main()
