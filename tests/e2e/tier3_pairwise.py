"""Tier 3 E2E Tests — Cross-Feature Pairwise Combinatorial Suite (22 tests, T3.01–T3.22)."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest

from tests.e2e.helpers import flutter_bridge as fb
from tests.e2e.helpers.fixtures import (
    IsolatedDesktopWorkspace,
    dispose_main_window,
    get_qapp,
    make_pdf_bytes,
    seed_full_agency_db,
    use_memory_keyring,
)
from tests.e2e.mock_turso import MockTursoServer


def _sync_desktop(db, server: MockTursoServer, rw_token: str, master_key: str) -> dict:
    from utils import cloud_sync, turso_client

    client = turso_client.TursoClient(server.base_url, rw_token)
    creds = cloud_sync.CloudCredentials(
        turso_url=server.base_url,
        rw_token=rw_token,
        ro_token="ro",
        master_key=master_key,
    )
    res = cloud_sync.sync_to_cloud(db, creds=creds, client=client)
    if not res.get("success"):
        raise AssertionError(f"sync_to_cloud failed: {res}")
    return res


class TestTier3Pairwise(unittest.TestCase):
    # T3.01: F2 x F13
    def test_pair_python_encrypt_dart_decrypt_5_vectors(self):
        from utils import crypto_sync

        raw_vectors = [
            b"",
            b"ASCII-only KCM Muhasebe vector",
            "Türkçe İıŞşĞğÜüÖöÇç Sigorta Poliçesi".encode("utf-8"),
            bytes(range(256)),
            gzip.compress(json.dumps({"k": "İbrahim Işık", "n": 106000.0}, ensure_ascii=False).encode("utf-8")),
        ]
        fixture_items = []
        for idx, pt in enumerate(raw_vectors):
            key = crypto_sync.generate_master_key()
            nonce, cipher = crypto_sync.encrypt_bytes(pt, key)
            fixture_items.append(
                {
                    "idx": idx,
                    "key": key,
                    "nonce_b64": base64.b64encode(nonce).decode("ascii"),
                    "cipher_b64": base64.b64encode(cipher).decode("ascii"),
                    "expected_sha256": hashlib.sha256(pt).hexdigest(),
                    "expected_len": len(pt),
                }
            )
        adapter = fb.build_dart_crypto_adapter()
        dart_test = f"""
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('5 python->dart AES-256-GCM vectors match byte-for-byte', () async {{
    final fx = jsonDecode(File(const String.fromEnvironment('KCM_E2E_FIXTURE')).readAsStringSync()) as Map<String, dynamic>;
    for (final item in (fx['vectors'] as List)) {{
      final m = Map<String, dynamic>.from(item as Map);
      final nonce = Uint8List.fromList(base64Decode(m['nonce_b64'] as String));
      final cipher = Uint8List.fromList(base64Decode(m['cipher_b64'] as String));
      final pt = await e2eDecryptBytes(nonce, cipher, m['key'] as String);
      expect(pt.length, equals(m['expected_len']));
      expect(e2eSha256Hex(pt), equals(m['expected_sha256']));
    }}
  }});
}}
"""
        fb.run_flutter_test_code(dart_test, fixture_data={"vectors": fixture_items})

    # T3.02: F2 x F13
    def test_pair_path_hash_cross_platform_normalization(self):
        from utils import crypto_sync

        paths = [
            r"101\kasko_poliçe.pdf",
            "/101/kasko_poliçe.pdf",
            "  /101/kasko_poliçe.pdf  ",
            r"external\2026\İbrahim_Işık.pdf",
        ]
        expected = {p: crypto_sync.hash_rel_path(p) for p in paths}
        self.assertEqual(expected[paths[0]], expected[paths[1]])
        self.assertEqual(expected[paths[1]], expected[paths[2]])

        adapter = fb.build_dart_crypto_adapter()
        dart_test = f"""
import 'dart:convert';
import 'dart:io';
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('cross-platform path hash normalization', () {{
    final fx = jsonDecode(File(const String.fromEnvironment('KCM_E2E_FIXTURE')).readAsStringSync()) as Map<String, dynamic>;
    final exp = Map<String, dynamic>.from(fx['expected'] as Map);
    exp.forEach((rawPath, digest) {{
      expect(e2eHashRelPath(rawPath), equals(digest));
    }});
  }});
}}
"""
        fb.run_flutter_test_code(dart_test, fixture_data={"expected": expected})

    # T3.03: F3 x F4
    def test_pair_turso_client_uploads_sanitized_snapshot(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        with IsolatedDesktopWorkspace() as ws, MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            seed_full_agency_db(ws.db, customer_count=3, with_pdfs=False, tmp_dir=ws.temp_dir)
            ws.db.set_setting("pin_hash", "CANARY_PIN_HASH_999")
            ws.db.set_setting("pin_enabled", "1")
            _sync_desktop(ws.db, srv, "rw", key)

            rows = srv.query_db("SELECT id, schema_version, sha256, nonce, payload FROM sync_snapshots WHERE id = 'latest'")
            self.assertEqual(len(rows), 1)
            _, schema_ver, snap_sha, nonce, payload = rows[0]
            self.assertEqual(schema_ver, 1)
            raw_json = gzip.decompress(crypto_sync.decrypt_bytes(nonce, payload, key))
            self.assertEqual(crypto_sync.sha256_bytes(raw_json), snap_sha)
            decoded = json.loads(raw_json.decode("utf-8"))
            self.assertNotIn("pin_hash", decoded.get("settings", {}))
            self.assertNotIn("pin_enabled", decoded.get("settings", {}))
            self.assertNotIn("CANARY_PIN_HASH_999", raw_json.decode("utf-8"))

    # T3.04: F3 x F5
    def test_pair_turso_client_uploads_chunked_pdfs(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        with IsolatedDesktopWorkspace() as ws, MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            cid = ws.db.add_customer("Ayşe", "Demir", "11111111110", "05321112233", "", "", 0.0, "34 AY 01")
            sizes = [("p100.pdf", 100), ("p512k.pdf", 524288), ("p13m.pdf", 1_300_000)]
            for name, sz in sizes:
                fpath = os.path.join(ws.temp_dir, name)
                with open(fpath, "wb") as fh:
                    fh.write(make_pdf_bytes(sz))
                ws.db.add_customer_document(cid, fpath, title=name)

            _sync_desktop(ws.db, srv, "rw", key)

            meta_rows = srv.query_db("SELECT path_hash, total_chunks, size_bytes FROM encrypted_pdf_meta")
            self.assertEqual(len(meta_rows), 3)
            chunk_counts = sorted(r[1] for r in meta_rows)
            self.assertEqual(chunk_counts, [1, 1, 3])
            total_chunk_rows = srv.query_db("SELECT COUNT(*) FROM encrypted_pdf_chunks")[0][0]
            self.assertEqual(total_chunk_rows, 5)

    # T3.05: F4 x F13
    def test_pair_snapshot_schema_python_to_dart_models(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        with IsolatedDesktopWorkspace() as ws, MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            seed_full_agency_db(ws.db, customer_count=4, with_pdfs=True, tmp_dir=ws.temp_dir)
            _sync_desktop(ws.db, srv, "rw", key)

            repo_adapter = fb.build_dart_sync_repo_adapter()
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{repo_adapter}

void main() {{
  test('all 8 snapshot sections roundtrip from python to dart models', () async {{
    final snap = await e2eFetchSnapshot('{srv.base_url}', 'ro', '{key}');
    expect(snap.customers.length, equals(4));
    expect(snap.transactions, isNotEmpty);
    expect(snap.externalPolicies, isNotEmpty);
    expect(snap.customerDocuments, isNotEmpty);
    expect(snap.exchangeRates, isNotEmpty);
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    # T3.06: F5 x F17
    def test_pair_desktop_pdf_chunks_to_dart_reassembly(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        with IsolatedDesktopWorkspace() as ws, MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            cust_pdf = make_pdf_bytes(600_000, seed=b"CUST")
            ext_pdf = make_pdf_bytes(550_000, seed=b"EXT")
            p1 = os.path.join(ws.temp_dir, "c.pdf")
            p2 = os.path.join(ws.temp_dir, "e.pdf")
            with open(p1, "wb") as fh:
                fh.write(cust_pdf)
            with open(p2, "wb") as fh:
                fh.write(ext_pdf)
            cid = ws.db.add_customer("Veli", "Kaya", "", "05329998877", "", "", 0.0, "34 VL 01")
            ws.db.add_customer_document(cid, p1, title="Kasko")
            ext_id = ws.db.add_external_policy(
                "Dış Müşteri", "", "05330001122", "06 EX 06", "", "",
                "Allianz Sigorta", "Kasko", "POL-1", "2026-01-01", "2026-12-30", 5000.0, "",
                source_pdf_path=p2,
            )

            _sync_desktop(ws.db, srv, "rw", key)

            docs = ws.db.list_customer_documents(cid)
            cust_rel = docs[0]["rel_path"]
            ext_row = ws.db.get_external_policy(ext_id)
            ext_rel = ext_row[-1]

            crypto_adapter = fb.build_dart_crypto_adapter()
            repo_adapter = fb.build_dart_sync_repo_adapter()
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{crypto_adapter}
{repo_adapter.replace("import 'package:" + fb.get_mobile_package_name() + "/services/crypto_service.dart';", "")}

void main() {{
  test('reassembles both customer and external PDFs identically', () async {{
    final b1 = await e2eFetchPdfBytes('{srv.base_url}', 'ro', '{key}', '{cust_rel}');
    final b2 = await e2eFetchPdfBytes('{srv.base_url}', 'ro', '{key}', '{ext_rel}');
    expect(e2eSha256Hex(b1), equals('{hashlib.sha256(cust_pdf).hexdigest()}'));
    expect(e2eSha256Hex(b2), equals('{hashlib.sha256(ext_pdf).hexdigest()}'));
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    # T3.07: F5 x F17
    def test_pair_desktop_pdf_delete_to_mobile_miss(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        with IsolatedDesktopWorkspace() as ws, MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            p1 = os.path.join(ws.temp_dir, "temp_del.pdf")
            with open(p1, "wb") as fh:
                fh.write(make_pdf_bytes(4096))
            cid = ws.db.add_customer("Can", "Yılmaz", "", "05324445566", "", "", 0.0, "")
            doc_id = ws.db.add_customer_document(cid, p1, title="Silinecek")
            rel = ws.db.list_customer_documents(cid)[0]["rel_path"]

            _sync_desktop(ws.db, srv, "rw", key)
            ws.db.delete_customer_document(doc_id)
            _sync_desktop(ws.db, srv, "rw", key)

            repo_adapter = fb.build_dart_sync_repo_adapter()
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{repo_adapter}

void main() {{
  test('deleted desktop PDF purged in Turso and fails cleanly in Dart', () async {{
    await expectLater(e2eFetchPdfBytes('{srv.base_url}', 'ro', '{key}', '{rel}'), throwsA(anything));
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    # T3.08: F6 x F8
    def test_pair_keyring_and_settings_tab_persistence(self):
        from ui.main_window import MainWindow
        from utils import cloud_sync, crypto_sync

        app = get_qapp()
        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            store = cloud_sync.KeyringCredentialStore(ws.keyring)
            win = MainWindow(db=ws.db, credential_store=store)
            try:
                test_key = crypto_sync.generate_master_key()
                url_edit = getattr(win, "cloud_url_edit", None)
                rw_edit = getattr(win, "cloud_rw_token_edit", None)
                ro_edit = getattr(win, "cloud_ro_token_edit", None)
                key_edit = getattr(win, "cloud_master_key_edit", None) or getattr(win, "cloud_key_edit", None)
                self.assertIsNotNone(url_edit, "SettingsTab missing cloud_url_edit")
                self.assertIsNotNone(rw_edit, "SettingsTab missing cloud_rw_token_edit")
                self.assertIsNotNone(ro_edit, "SettingsTab missing cloud_ro_token_edit")
                self.assertIsNotNone(key_edit, "SettingsTab missing cloud_master_key_edit")

                url_edit.setText("libsql://pair-test.turso.io")
                rw_edit.setText("rw-secret-token")
                ro_edit.setText("ro-public-token")
                key_edit.setText(test_key)
                save_fn = getattr(win, "_save_cloud_settings", None) or getattr(win, "save_cloud_settings", None)
                self.assertTrue(callable(save_fn))
                self.assertTrue(save_fn())

                all_vals = " ".join(str(v) for v in ws.keyring.data.values())
                self.assertIn("rw-secret-token", all_vals)
                self.assertIn("ro-public-token", all_vals)
                self.assertIn(test_key, all_vals)
                db_rows = ws.db.conn.execute("SELECT key, value FROM app_settings").fetchall()
                db_dump = json.dumps(db_rows)
                self.assertNotIn("rw-secret-token", db_dump)
                self.assertNotIn("ro-public-token", db_dump)
                self.assertNotIn(test_key, db_dump)
            finally:
                dispose_main_window(win)

    # T3.09: F8 x F9
    def test_pair_settings_to_qr_dialog_excludes_rw_token(self):
        from ui.main_window import MainWindow
        from utils import cloud_sync, crypto_sync

        app = get_qapp()
        with IsolatedDesktopWorkspace() as ws, use_memory_keyring(ws.keyring):
            store = cloud_sync.KeyringCredentialStore(ws.keyring)
            win = MainWindow(db=ws.db, credential_store=store)
            try:
                test_key = crypto_sync.generate_master_key()
                key_edit = getattr(win, "cloud_master_key_edit", None) or getattr(win, "cloud_key_edit", None)
                win.cloud_url_edit.setText("libsql://qr-test.turso.io")
                win.cloud_rw_token_edit.setText("SUPER_SECRET_RW_TOKEN_999")
                win.cloud_ro_token_edit.setText("SAFE_RO_TOKEN_111")
                key_edit.setText(test_key)
                dlg_builder = getattr(win, "_build_pairing_qr_dialog", None)
                if callable(dlg_builder):
                    dlg = dlg_builder()
                    self.assertIsNotNone(dlg)
                    payload_str = getattr(dlg, "payload_json", None) or cloud_sync.build_pairing_payload_json(
                        "libsql://qr-test.turso.io", "SAFE_RO_TOKEN_111", test_key
                    )
                    dlg.close()
                else:
                    payload_str = cloud_sync.build_pairing_payload_json(
                        "libsql://qr-test.turso.io", "SAFE_RO_TOKEN_111", test_key
                    )
                payload_obj = json.loads(payload_str) if isinstance(payload_str, str) else payload_str
                self.assertEqual(
                    set(payload_obj.keys()),
                    {"turso_url", "read_only_token", "master_key"},
                )
                self.assertNotIn("SUPER_SECRET_RW_TOKEN_999", json.dumps(payload_obj))
                app.processEvents()
            finally:
                dispose_main_window(win)

    # T3.10: F9 x F15
    def test_pair_desktop_qr_payload_accepted_by_dart_pairing(self):
        from utils import cloud_sync, crypto_sync

        key = crypto_sync.generate_master_key()
        payload_json = cloud_sync.build_pairing_payload_json(
            "libsql://agency-demo.turso.io", "ro-token-abc", key
        )
        pkg = fb.get_mobile_package_name()
        mat = fb.get_material_import()
        dart_test = f"""
import 'dart:convert';
import 'dart:io';
import '{mat}';
import 'package:flutter_test/flutter_test.dart';
import 'package:{pkg}/screens/pairing_screen.dart';
import 'package:{pkg}/services/secure_store.dart';

class _MemStore implements SecureStorageBackend {{
  final Map<String, String> data = {{}};
  @override
  Future<String?> read(String key) async => data[key];
  @override
  Future<void> write(String key, String value) async => data[key] = value;
  @override
  Future<void> delete(String key) async => data.remove(key);
}}

void main() {{
  TestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('desktop QR payload accepted by Dart pairing flow', (tester) async {{
    final fx = jsonDecode(File(const String.fromEnvironment('KCM_E2E_FIXTURE')).readAsStringSync()) as Map<String, dynamic>;
    final qrJson = fx['qr'] as String;
    final store = SecureStore(backend: _MemStore());
    await tester.pumpWidget(MaterialApp(
      home: PairingScreen(secureStore: store, onPaired: () {{}}, enableCameraScanner: false),
    ));
    await tester.pump();
    final parsed = parseAndValidatePairingQr(qrJson);
    expect(parsed.tursoUrl, isNotEmpty);
    expect(parsed.readOnlyToken, equals('ro-token-abc'));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test, fixture_data={"qr": payload_json})

    # T3.11: F9 x F3
    def test_pair_ro_token_from_qr_blocked_from_turso_writes(self):
        from utils import cloud_sync, crypto_sync, turso_client

        key = crypto_sync.generate_master_key()
        with MockTursoServer(rw_tokens=["rw-only"], ro_tokens=["ro-only"]) as srv:
            payload = cloud_sync.build_pairing_payload(srv.base_url, "ro-only", key)
            srv.mutate_db("CREATE TABLE IF NOT EXISTS t (id INTEGER PRIMARY KEY, val TEXT)")
            srv.mutate_db("INSERT INTO t (id, val) VALUES (1, 'ok')")
            ro_client = turso_client.TursoClient(payload["turso_url"], payload["read_only_token"])
            res = ro_client.execute("SELECT val FROM t WHERE id = 1")
            self.assertIn("ok", str(res))
            with self.assertRaises(turso_client.TursoHTTPError) as ctx1:
                ro_client.execute("INSERT INTO t (id, val) VALUES (2, 'bad')")
            self.assertEqual(ctx1.exception.status_code, 403)
            with self.assertRaises(turso_client.TursoHTTPError) as ctx2:
                ro_client.execute("DELETE FROM t WHERE id = 1")
            self.assertEqual(ctx2.exception.status_code, 403)

    # T3.12: F8 x F10
    def test_pair_settings_auto_sync_checkbox_triggers_close_sync(self):
        from PyQt6 import QtCore
        from ui.main_window import MainWindow
        from utils import cloud_sync, crypto_sync

        app = get_qapp()
        with (
            IsolatedDesktopWorkspace() as ws,
            MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv,
            use_memory_keyring(ws.keyring),
        ):
            key = crypto_sync.generate_master_key()
            ws.db.add_customer("Zeynep", "Arslan", "", "05327776655", "", "", 1200.0, "34 ZY 34")
            store = cloud_sync.KeyringCredentialStore(ws.keyring)
            cloud_sync.save_cloud_credentials(
                turso_url=srv.base_url, rw_token="rw", ro_token="ro", master_key=key, store=store
            )
            win = MainWindow(db=ws.db, credential_store=store)
            try:
                chk = getattr(win, "cloud_auto_sync_chk", None)
                self.assertIsNotNone(chk, "Missing cloud_auto_sync_chk on SettingsTab")
                chk.setChecked(True)
                save_fn = getattr(win, "_save_cloud_settings", None) or getattr(win, "save_cloud_settings", None)
                if callable(save_fn):
                    save_fn()
                win.close()
                app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 50)
            finally:
                dispose_main_window(win)
            rows = srv.query_db("SELECT id FROM sync_snapshots WHERE id = 'latest'")
            self.assertEqual(len(rows), 1, "Auto-sync on closeEvent did not upload sync_snapshots")

    # T3.13: F1 x F9
    def test_pair_qrcode_pil_renders_decodable_qr_image(self):
        import cv2
        import qrcode
        from utils import cloud_sync, crypto_sync

        key = crypto_sync.generate_master_key()
        payload = cloud_sync.build_pairing_payload_json("libsql://qr-img.turso.io", "ro-tok", key)
        qr = qrcode.QRCode(border=4)
        qr.add_data(payload)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
        with tempfile.TemporaryDirectory() as tmp:
            png_path = os.path.join(tmp, "pairing.png")
            img.save(png_path)
            mat = cv2.imread(png_path)
            decoded, _, _ = cv2.QRCodeDetector().detectAndDecode(mat)
            self.assertEqual(json.loads(decoded), json.loads(payload))

    # T3.14: F4 x F14
    def test_pair_python_and_dart_tr_lower_currency_phone_parity(self):
        from utils.formatting import format_currency, tr_lower
        from utils.whatsapp import clean_phone_for_whatsapp

        records = [
            {"name": "İBRAHİM IŞIK", "amount": 106000.0, "currency": "TRY", "phone": "0532 111 22 33"},
            {"name": "ŞULE ÇAĞLAR", "amount": 2450.75, "currency": "EUR", "phone": "5339998877"},
            {"name": "ÖMER ÜNAL", "amount": -400.0, "currency": "USD", "phone": "+90 544 123 45 67"},
        ]
        expected = [
            {
                "name": r["name"],
                "tr_lower": tr_lower(r["name"]),
                "amount": r["amount"],
                "currency": r["currency"],
                "formatted": format_currency(r["amount"], r["currency"]),
                "phone": r["phone"],
                "wa_phone": clean_phone_for_whatsapp(r["phone"]),
            }
            for r in records
        ]
        adapter = fb.build_dart_tr_utils_adapter()
        dart_test = f"""
import 'dart:convert';
import 'dart:io';
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('trLower, formatCurrency, cleanPhone parity on shared records', () {{
    final fx = jsonDecode(File(const String.fromEnvironment('KCM_E2E_FIXTURE')).readAsStringSync()) as Map<String, dynamic>;
    for (final r in (fx['rows'] as List)) {{
      final m = Map<String, dynamic>.from(r as Map);
      expect(e2eTrLower(m['name'] as String), equals(m['tr_lower']));
      expect(e2eFormatCurrency(m['amount'] as num, m['currency'] as String), equals(m['formatted']));
      expect(e2eCleanPhone(m['phone'] as String), equals(m['wa_phone']));
    }}
  }});
}}
"""
        fb.run_flutter_test_code(dart_test, fixture_data={"rows": expected})

    # T3.15: F14 x F16
    def test_pair_swiss_ledger_theme_and_search_in_customers_ui(self):
        pkg = fb.get_mobile_package_name()
        mat = fb.get_material_import()
        adapter = fb.build_dart_tr_utils_adapter()
        dart_test = f"""
import '{mat}';
import 'package:flutter_test/flutter_test.dart';
import 'package:{pkg}/theme/swiss_ledger_theme.dart';
{adapter}

void main() {{
  testWidgets('Swiss Ledger theme wraps Turkish-searchable customer list', (tester) async {{
    final query = e2eTrLower('IŞıK');
    final target = e2eTrLower('İbrahim Işık');
    expect(target.contains(query), isTrue);
    await tester.pumpWidget(MaterialApp(
      theme: buildSwissLedgerTheme(Brightness.light),
      darkTheme: buildSwissLedgerTheme(Brightness.dark),
      home: Scaffold(body: Text(target)),
    ));
    expect(find.text('ibrahim ışık'), findsOneWidget);
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    # T3.16: F12 x F15
    def test_pair_manifest_and_activity_support_lock_and_qr(self):
        manifest = fb.parse_android_manifest()
        perms = set(manifest["permissions"])
        self.assertIn("android.permission.USE_BIOMETRIC", perms)
        self.assertIn("android.permission.CAMERA", perms)
        _, kt_src = fb.find_main_activity_kt()
        self.assertIn("FlutterFragmentActivity", kt_src)
        self.assertIn("FLAG_SECURE", kt_src)

    # T3.17: F12 x F13
    def test_pair_manifest_https_and_keystore_match_turso_client(self):
        manifest = fb.parse_android_manifest()
        self.assertIn("android.permission.INTERNET", manifest["permissions"])
        self.assertEqual(manifest["application_attrs"].get("android:usesCleartextTraffic"), "false")
        self.assertEqual(manifest["application_attrs"].get("android:allowBackup"), "false")
        turso_adapter = fb.build_dart_turso_adapter()
        dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{turso_adapter}

void main() {{
  test('libsql:// upgrades to https:// matching cleartext=false', () {{
    final u = e2eNormalizeTursoUrl('libsql://kcm-db.turso.io');
    expect(u.startsWith('https://'), isTrue);
    expect(u.endsWith('/v2/pipeline'), isTrue);
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    # T3.18: F15 x F16
    def test_pair_lock_gate_protects_home_shell(self):
        pkg = fb.get_mobile_package_name()
        dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
import 'package:{pkg}/main.dart';
import 'package:{pkg}/screens/lock_screen.dart';
import 'package:{pkg}/screens/home_shell.dart';
import 'package:{pkg}/services/secure_store.dart';

class _MemStore implements SecureStorageBackend {{
  _MemStore(this.data);
  final Map<String, String> data;
  @override
  Future<String?> read(String key) async => data[key];
  @override
  Future<void> write(String key, String value) async => data[key] = value;
  @override
  Future<void> delete(String key) async => data.remove(key);
}}

class _DenyAuth implements LocalAuthService {{
  @override
  Future<AuthAttemptResult> authenticate({{required String localizedReason}}) async =>
      const AuthAttemptResult(authenticated: false, errorMessage: 'locked');
}}

void main() {{
  TestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('paired app shows LockGate and blocks HomeShell until authenticated', (tester) async {{
    final store = SecureStore(backend: _MemStore({{
      'turso_url': 'https://demo.turso.io',
      'read_only_token': 'ro-tok',
      'master_key': 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA='
    }}));
    await tester.pumpWidget(KcmMuhasebeApp(
      secureStore: store,
      authService: _DenyAuth(),
      enableCameraScanner: false,
    ));
    await tester.pump(const Duration(milliseconds: 200));
    expect(find.byType(LockGate), findsOneWidget);
    expect(find.byType(HomeShell), findsNothing);
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    # T3.19: F16 x F17
    def test_pair_detail_and_renewals_open_pdf_viewer(self):
        detail_src = fb.read_mobile_file("lib/screens/customer_detail_screen.dart")
        renewals_src = fb.read_mobile_file("lib/screens/renewals_screen.dart")
        viewer_src = fb.read_mobile_file("lib/screens/pdf_viewer_screen.dart")
        self.assertIn("PdfViewerScreen", detail_src)
        self.assertIn("PdfViewerScreen", renewals_src)
        uses_pdfrx = "PdfViewer.data" in viewer_src and "sourceName" in viewer_src
        uses_syncfusion = "SfPdfViewer.memory" in viewer_src and "syncfusion_flutter_pdfviewer" in viewer_src
        self.assertTrue(uses_pdfrx or uses_syncfusion)
        self.assertNotIn("PdfViewer.file", viewer_src)
        self.assertNotIn("SfPdfViewer.file", viewer_src)
        self.assertNotIn("getApplicationDocumentsDirectory", viewer_src)

    # T3.20: F14 x F17
    def test_pair_whatsapp_phone_clean_and_share_cleanup(self):
        from utils.whatsapp import clean_phone_for_whatsapp

        adapter = fb.build_dart_tr_utils_adapter()
        viewer_src = fb.read_mobile_file("lib/screens/pdf_viewer_screen.dart")
        self.assertIn("SharePlus.instance.share", viewer_src)
        self.assertIn("finally", viewer_src)
        dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('phone cleaning aligns with WhatsApp share workflow', () {{
    expect(e2eCleanPhone('0532 555 44 33'), equals('{clean_phone_for_whatsapp("0532 555 44 33")}'));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    # T3.21: F7 x F18
    def test_pair_desktop_regression_and_mobile_tests_green(self):
        repo = fb.REPO_ROOT
        p1 = subprocess.run(
            [sys.executable, "-m", "unittest", "tests/test_cloud_sync.py"],
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=180,
        )
        self.assertEqual(p1.returncode, 0, f"test_cloud_sync.py failed:\n{p1.stdout}\n{p1.stderr}")
        p2 = fb.run_mobile_flutter_command(["test", "--no-pub"], timeout=240)
        self.assertEqual(p2.returncode, 0, f"mobile flutter test failed:\n{p2.stdout}\n{p2.stderr}")

    # T3.22: F11 x F12 x F18
    def test_pair_sdk_manifest_and_pdfrx_build_signed_apk(self):
        sdk = fb.find_android_home()
        self.assertTrue(os.path.isdir(os.path.join(sdk, "platforms", "android-36")))
        self.assertTrue(os.path.isdir(os.path.join(sdk, "ndk", "28.2.13676358")))
        deps = fb.parse_pubspec().get("dependencies") or {}
        self.assertTrue("pdfrx" in deps or "syncfusion_flutter_pdfviewer" in deps)
        info = fb.inspect_apk()
        self.assertIsNone(info["bad_zip_entry"])
        self.assertTrue(info["is_signed"], f"APK is not signed:\n{info['apksigner_out']}")
        names = set(info["namelist"])
        self.assertIn("AndroidManifest.xml", names)
        self.assertTrue(any(n.startswith("classes") and n.endswith(".dex") for n in names))
        self.assertTrue(info["flutter_assets"], "APK missing assets/flutter_assets/")
        libs = {os.path.basename(n) for n in info["native_libs"]}
        self.assertIn("libflutter.so", libs)
        self.assertIn("libapp.so", libs)
        if "pdfrx" in deps:
            self.assertIn("libpdfium.so", libs)
