"""Tier 4 E2E Tests — Real-World Agency End-to-End Scenarios (12 tests, T4.01–T4.12)."""

from __future__ import annotations

import hashlib
import json
import os
import unittest
from datetime import datetime, timedelta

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


def _run_desktop_sync(db, server: MockTursoServer, rw_token: str, master_key: str) -> dict:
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


class TestTier4AgencyScenarios(unittest.TestCase):
    # T4.01
    def test_scenario_320_customers_scale_and_turkish_search(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        with IsolatedDesktopWorkspace() as ws, MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            seed_full_agency_db(ws.db, customer_count=320, with_pdfs=False, tmp_dir=ws.temp_dir)
            ws.db.add_customer("İbrahim", "Işık", "10000000998", "05321110099", "", "", 5000.0, "34 IŞK 99")
            _run_desktop_sync(ws.db, srv, "rw", key)

            repo_adapter = fb.build_dart_sync_repo_adapter()
            tr_adapter = fb.build_dart_tr_utils_adapter()
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{repo_adapter}
{tr_adapter}

void main() {{
  test('320+ customers decrypt and Turkish search finds İbrahim Işık', () async {{
    final snap = await e2eFetchSnapshot('{srv.base_url}', 'ro', '{key}');
    expect(snap.customers.length, greaterThanOrEqualTo(321));
    final q = e2eTrLower('IŞIK');
    final hits = snap.customers.where((c) => e2eTrLower('${{c.firstName}} ${{c.lastName}}').contains(q)).toList();
    expect(hits, isNotEmpty);
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    # T4.02
    def test_scenario_multi_currency_portfolio_and_tcmb_rates(self):
        from utils import crypto_sync
        from utils.formatting import format_currency

        key = crypto_sync.generate_master_key()
        with IsolatedDesktopWorkspace() as ws, MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            ws.db.set_manual_exchange_rate("USD", 34.25)
            ws.db.set_manual_exchange_rate("EUR", 37.80)
            ws.db.set_manual_exchange_rate("GBP", 43.90)
            cid = ws.db.add_customer("Selin", "Kaya", "", "05320001122", "", "", 0.0, "34 SL 01")
            for idx, (cur, orig, rate) in enumerate(
                [("TRY", 5000.0, 1.0), ("USD", 200.0, 34.25), ("EUR", 300.0, 37.80), ("GBP", 100.0, 43.90)]
            ):
                ws.db.add_transaction(
                    cid,
                    orig * rate,
                    f"Poliçe {cur}",
                    "expense",
                    "card",
                    policy_type="Kasko",
                    insurance_company="Allianz Sigorta",
                    policy_no=f"POL-{idx}",
                    end_date="2026-12-30",
                    currency=cur,
                    original_amount=orig,
                    exchange_rate=rate,
                )
            _run_desktop_sync(ws.db, srv, "rw", key)

            repo_adapter = fb.build_dart_sync_repo_adapter()
            tr_adapter = fb.build_dart_tr_utils_adapter()
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{repo_adapter}
{tr_adapter}

void main() {{
  test('multi-currency portfolio and TCMB rates roundtrip', () async {{
    final snap = await e2eFetchSnapshot('{srv.base_url}', 'ro', '{key}');
    expect(snap.exchangeRates.length, greaterThanOrEqualTo(3));
    expect(snap.transactions.length, equals(4));
    expect(e2eFormatCurrency(200.0, 'USD'), equals(r'{format_currency(200.0, "USD")}'));
    expect(e2eFormatCurrency(300.0, 'EUR'), equals(r'{format_currency(300.0, "EUR")}'));
    expect(e2eFormatCurrency(100.0, 'GBP'), equals(r'{format_currency(100.0, "GBP")}'));
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    # T4.03
    def test_scenario_installments_paid_unpaid_overdue_lifecycle(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        with IsolatedDesktopWorkspace() as ws, MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            cid = ws.db.add_customer("Kemal", "Öztürk", "", "05323334455", "", "", 0.0, "06 KM 06")
            tx_id = ws.db.add_transaction(
                cid, 8000.0, "Kasko 4 Taksit", "expense", "card",
                policy_type="Kasko", insurance_company="Anadolu Sigorta",
                end_date="2027-06-01", installment_count=4,
            )
            insts = ws.db.get_installments(transaction_id=tx_id)
            self.assertEqual(len(insts), 4)
            ws.db.mark_installment_paid(insts[0][0], create_income_tx=True, payment_type="card")
            today = datetime.now().date()
            d_over = (today - timedelta(days=4)).strftime("%Y-%m-%d")
            d_crit = (today + timedelta(days=5)).strftime("%Y-%m-%d")
            d_fut = (today + timedelta(days=45)).strftime("%Y-%m-%d")
            ws.db.conn.execute("UPDATE policy_installments SET due_date = ? WHERE id = ?", (d_over, insts[1][0]))
            ws.db.conn.execute("UPDATE policy_installments SET due_date = ? WHERE id = ?", (d_crit, insts[2][0]))
            ws.db.conn.execute("UPDATE policy_installments SET due_date = ? WHERE id = ?", (d_fut, insts[3][0]))
            ws.db.conn.commit()
            _run_desktop_sync(ws.db, srv, "rw", key)

            repo_adapter = fb.build_dart_sync_repo_adapter()
            tr_adapter = fb.build_dart_tr_utils_adapter()
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{repo_adapter}
{tr_adapter}

void main() {{
  test('installment lifecycle paid/overdue/critical/future syncs to Dart', () async {{
    final snap = await e2eFetchSnapshot('{srv.base_url}', 'ro', '{key}');
    expect(snap.policyInstallments.length, equals(4));
    expect(snap.policyInstallments.where((i) => i.isPaid).length, equals(1));
    expect(snap.customers.first.debt, closeTo(6000.0, 0.01));
    expect(e2eComputeDueStatus('{d_over}').toString(), contains('Geçti'));
    expect(e2eComputeDueStatus('{d_crit}').toString(), contains('Kritik'));
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    # T4.04
    def test_scenario_external_policies_with_linked_pdfs(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        with IsolatedDesktopWorkspace() as ws, MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            today = datetime.now().date()
            pdf_bytes = make_pdf_bytes(64000, seed=b"EXT_COMPETITOR")
            pdf_path = os.path.join(ws.temp_dir, "comp.pdf")
            with open(pdf_path, "wb") as fh:
                fh.write(pdf_bytes)

            ext_ids = []
            for idx, delta in enumerate((-3, 10, 25, 50)):
                eid = ws.db.add_external_policy(
                    f"Rakip Müşteri {idx}", "", f"0532100000{idx}", f"34 RK 0{idx}",
                    "ABC123", f"CHS-{idx}", "Sompo Sigorta", "Trafik Sigortası",
                    f"EXT-{idx}", "2026-01-01",
                    (today + timedelta(days=delta)).strftime("%Y-%m-%d"),
                    4200.0, "Not",
                    source_pdf_path=pdf_path if idx == 1 else None,
                )
                ext_ids.append(eid)
            rel_path = ws.db.get_external_policy(ext_ids[1])[-1]
            self.assertTrue(rel_path)
            _run_desktop_sync(ws.db, srv, "rw", key)

            crypto_adapter = fb.build_dart_crypto_adapter()
            repo_adapter = fb.build_dart_sync_repo_adapter()
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{crypto_adapter}
{repo_adapter.replace("import 'package:" + fb.get_mobile_package_name() + "/services/crypto_service.dart';", "")}

void main() {{
  test('external policies and linked encrypted PDF roundtrip', () async {{
    final snap = await e2eFetchSnapshot('{srv.base_url}', 'ro', '{key}');
    expect(snap.externalPolicies.length, equals(4));
    final pdf = await e2eFetchPdfBytes('{srv.base_url}', 'ro', '{key}', '{rel_path}');
    expect(e2eSha256Hex(pdf), equals('{hashlib.sha256(pdf_bytes).hexdigest()}'));
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    # T4.05
    def test_scenario_pdf_chunking_incremental_update_delete(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        with IsolatedDesktopWorkspace() as ws, MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            cid = ws.db.add_customer("Deniz", "Aksoy", "", "05328887766", "", "", 0.0, "")
            specs = [
                ("exact512.pdf", make_pdf_bytes(524288, seed=b"EX512")),
                ("plus1.pdf", make_pdf_bytes(524289, seed=b"PL1")),
                ("big14.pdf", make_pdf_bytes(1_400_000, seed=b"BIG14")),
            ]
            doc_ids = []
            rel_paths = []
            for fn, data in specs:
                fp = os.path.join(ws.temp_dir, fn)
                with open(fp, "wb") as fh:
                    fh.write(data)
                did = ws.db.add_customer_document(cid, fp, title=fn)
                doc_ids.append(did)
                rel_paths.append(ws.db.get_customer_document(did)["rel_path"])

            _run_desktop_sync(ws.db, srv, "rw", key)
            self.assertEqual(srv.query_db("SELECT COUNT(*) FROM encrypted_pdf_meta")[0][0], 3)
            self.assertEqual(srv.query_db("SELECT COUNT(*) FROM encrypted_pdf_chunks")[0][0], 6)

            srv.clear_logs()
            _run_desktop_sync(ws.db, srv, "rw", key)
            chunk_inserts = [
                r for r in srv.request_log
                if any("encrypted_pdf_chunks" in s and "INSERT" in s.upper() for s in r.get("sqls", []))
            ]
            self.assertEqual(len(chunk_inserts), 0, f"Unchanged PDFs re-uploaded chunks: {chunk_inserts}")

            edited_bytes = make_pdf_bytes(530_000, seed=b"EDITED_V2")
            abs_first = ws.db.resolve_document_path(rel_paths[0])
            with open(abs_first, "wb") as fh:
                fh.write(edited_bytes)
            ws.db.delete_customer_document(doc_ids[1])

            _run_desktop_sync(ws.db, srv, "rw", key)
            self.assertEqual(srv.query_db("SELECT COUNT(*) FROM encrypted_pdf_meta")[0][0], 2)

            crypto_adapter = fb.build_dart_crypto_adapter()
            repo_adapter = fb.build_dart_sync_repo_adapter()
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{crypto_adapter}
{repo_adapter.replace("import 'package:" + fb.get_mobile_package_name() + "/services/crypto_service.dart';", "")}

void main() {{
  test('updated PDF decrypts new bytes and deleted PDF errors', () async {{
    final updated = await e2eFetchPdfBytes('{srv.base_url}', 'ro', '{key}', '{rel_paths[0]}');
    expect(e2eSha256Hex(updated), equals('{hashlib.sha256(edited_bytes).hexdigest()}'));
    await expectLater(e2eFetchPdfBytes('{srv.base_url}', 'ro', '{key}', '{rel_paths[1]}'), throwsA(anything));
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    # T4.06
    def test_scenario_zero_knowledge_no_plaintext_pii_in_turso(self):
        from utils import cloud_sync, crypto_sync, turso_client

        key = crypto_sync.generate_master_key()
        rw_canary = "RW_TOKEN_CANARY_DO_NOT_LEAK"
        ro_canary = "RO_TOKEN_OK_ONLY"
        pin_canary = "PIN_HASH_CANARY_SECRET_777"
        name_canary = "IBRAHIM_ISIK_CANARY"
        tc_canary = "10000000146"
        plate_canary = "34KCM999"

        with IsolatedDesktopWorkspace() as ws, MockTursoServer(rw_tokens=[rw_canary], ro_tokens=[ro_canary]) as srv:
            ws.db.set_setting("pin_hash", pin_canary)
            ws.db.set_setting("pin_enabled", "1")
            cid = ws.db.add_customer(name_canary, "Tester", tc_canary, "05329990011", "", "", 9500.0, plate_canary)
            pdf_fp = os.path.join(ws.temp_dir, f"{name_canary}.pdf")
            with open(pdf_fp, "wb") as fh:
                fh.write(make_pdf_bytes(4096, seed=b"PDF_CANARY_BYTES"))
            ws.db.add_customer_document(cid, pdf_fp, title=plate_canary)

            _run_desktop_sync(ws.db, srv, rw_canary, key)
            qr_json = cloud_sync.build_pairing_payload_json(srv.base_url, ro_canary, key)

            self.assertNotIn(rw_canary, qr_json)
            with open(srv.db_file, "rb") as fh:
                raw_db_bytes = fh.read()
            for canary in (name_canary, tc_canary, plate_canary, pin_canary, rw_canary, "PDF_CANARY_BYTES"):
                self.assertNotIn(canary.encode("utf-8"), raw_db_bytes, f"Plaintext canary leaked in Turso SQLite: {canary}")
            http_bodies = json.dumps(srv.request_log)
            for canary in (name_canary, tc_canary, plate_canary, pin_canary, "PDF_CANARY_BYTES"):
                self.assertNotIn(canary, http_bodies, f"Plaintext canary leaked in HTTP payload: {canary}")

            ro_client = turso_client.TursoClient(srv.base_url, ro_canary)
            with self.assertRaises(turso_client.TursoHTTPError) as ctx:
                ro_client.execute("DELETE FROM sync_snapshots")
            self.assertEqual(ctx.exception.status_code, 403)

    # T4.07
    def test_scenario_full_python_turso_dart_roundtrip_and_whatsapp(self):
        from utils import crypto_sync
        from utils.whatsapp import clean_phone_for_whatsapp

        key = crypto_sync.generate_master_key()
        with IsolatedDesktopWorkspace() as ws, MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            ws.db.set_setting("agency_name", "KCM Sigorta Acenteliği")
            ws.db.add_customer("Şule", "Çağlar", "22222222220", "0532 456 78 90", "", "", 3250.0, "34 ŞÇ 34")
            _run_desktop_sync(ws.db, srv, "rw", key)

            repo_adapter = fb.build_dart_sync_repo_adapter()
            tr_adapter = fb.build_dart_tr_utils_adapter()
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{repo_adapter}
{tr_adapter}

void main() {{
  test('full desktop->Turso->Dart roundtrip + WhatsApp formatting', () async {{
    final snap = await e2eFetchSnapshot('{srv.base_url}', 'ro', '{key}');
    final hit = snap.customers.firstWhere((c) => e2eTrLower(c.firstName) == 'şule');
    expect(e2eCleanPhone(hit.phone), equals('{clean_phone_for_whatsapp("0532 456 78 90")}'));
    expect(e2eFormatCurrency(hit.debt, 'TRY'), equals('₺ 3.250,00'));
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    # T4.08
    def test_scenario_desktop_close_auto_sync_to_mobile_refresh(self):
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
            store = cloud_sync.KeyringCredentialStore(ws.keyring)
            cloud_sync.save_cloud_credentials(
                turso_url=srv.base_url, rw_token="rw", ro_token="ro", master_key=key, store=store
            )
            ws.db.set_setting("auto_cloud_sync_on_close", "1")
            win = MainWindow(db=ws.db, credential_store=store)
            try:
                ws.db.add_customer("Hakan", "Yıldız", "", "05351112233", "", "", 1800.0, "34 HK 88")
                win.close()
                app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 50)
            finally:
                dispose_main_window(win)

            repo_adapter = fb.build_dart_sync_repo_adapter()
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{repo_adapter}

void main() {{
  test('mobile refresh reads customer synced on desktop closeEvent', () async {{
    final snap = await e2eFetchSnapshot('{srv.base_url}', 'ro', '{key}');
    expect(snap.customers.any((c) => c.firstName == 'Hakan' && c.lastName == 'Yıldız'), isTrue);
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    # T4.09
    def test_scenario_key_rotation_and_repair_recovery(self):
        from utils import crypto_sync

        key_a = crypto_sync.generate_master_key()
        key_b = crypto_sync.generate_master_key()
        with IsolatedDesktopWorkspace() as ws, MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            ws.db.add_customer("Murat", "Şahin", "", "05327778899", "", "", 500.0, "")
            _run_desktop_sync(ws.db, srv, "rw", key_a)
            _run_desktop_sync(ws.db, srv, "rw", key_b)

            repo_adapter = fb.build_dart_sync_repo_adapter()
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{repo_adapter}

void main() {{
  test('stale key A fails on V2 and rotated key B recovers cleanly', () async {{
    await expectLater(e2eFetchSnapshot('{srv.base_url}', 'ro', '{key_a}'), throwsA(anything));
    final snap = await e2eFetchSnapshot('{srv.base_url}', 'ro', '{key_b}');
    expect(snap.customers.first.firstName, equals('Murat'));
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    # T4.10
    def test_scenario_whatsapp_share_temp_cleanup_and_device_save(self):
        from tests.e2e.tier1_mobile import _build_f16_rich_fixture, _f16_dart_mock_helpers

        viewer_src = fb.read_mobile_file("lib/screens/pdf_viewer_screen.dart")
        self.assertIn("SharePlus.instance.share", viewer_src)
        self.assertIn("FileSaver.instance.saveAs", viewer_src)
        self.assertIn("finally", viewer_src)

        fx = _build_f16_rich_fixture()
        pkg = fb.get_mobile_package_name()
        mat = fb.get_material_import()
        helpers = _f16_dart_mock_helpers(pkg)
        dart_test = f"""
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';
import '{mat}';
import 'package:file_saver/file_saver.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:share_plus/share_plus.dart';
import 'package:{pkg}/screens/pdf_viewer_screen.dart';
import 'package:{pkg}/services/secure_store.dart';
import 'package:{pkg}/services/sync_repository.dart';
import 'package:{pkg}/services/turso_client.dart';
import 'package:{pkg}/theme/swiss_ledger_theme.dart';
{helpers}

void main() {{
  TestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('PdfViewerScreen share cleans temp file in finally on success & exception, and save strips .pdf', (tester) async {{
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final fx = jsonDecode(File(const String.fromEnvironment('KCM_E2E_FIXTURE')).readAsStringSync()) as Map<String, dynamic>;
    final repo = _f16MakeMockRepo(fx);
    final tmpDir = Directory('${{Directory.current.path}}${{Platform.pathSeparator}}e2e_t410_tmp')
      ..createSync(recursive: true);
    addTearDown(() {{
      if (tmpDir.existsSync()) tmpDir.deleteSync(recursive: true);
    }});

    var shouldThrow = false;
    var shareCalls = 0;
    var fileExistedDuringShare = false;
    String? savedName;
    String? savedExt;
    int? savedLen;
    MimeType? savedMime;

    await tester.pumpWidget(MaterialApp(
      theme: buildSwissLedgerTheme(Brightness.light),
      home: PdfViewerScreen(
        relPath: '1/kasko_2026.pdf',
        title: 'Kasko Poliçesi',
        fileName: 'kasko_2026.PDF',
        syncRepository: repo,
        tempDirProvider: () async => tmpDir,
        viewerBuilder: (_, bytes, sourceName, _) => Text('VIEWED:$sourceName'),
        shareFn: (ShareParams params) async {{
          shareCalls++;
          final f = File(params.files!.single.path);
          fileExistedDuringShare = f.existsSync();
          if (shouldThrow) {{
            throw Exception('simulated share failure');
          }}
          return const ShareResult('ok', ShareResultStatus.success);
        }},
        saveFn: ({{
          required String name,
          required Uint8List bytes,
          required String fileExtension,
          required bool includeExtension,
          required MimeType mimeType,
        }}) async {{
          savedName = name;
          savedExt = fileExtension;
          savedLen = bytes.length;
          savedMime = mimeType;
          return '/downloads/$name.$fileExtension';
        }},
      ),
    ));
    await _f16Settle(tester);
    expect(find.text('VIEWED:kcm:1/kasko_2026.pdf'), findsOneWidget);

    // 1. Share succeeds -> temp file existed during share and is deleted after
    await tester.tap(find.text('WhatsApp Paylaş'));
    await _f16Settle(tester);
    expect(shareCalls, equals(1));
    expect(fileExistedDuringShare, isTrue);
    expect(Directory('${{tmpDir.path}}${{Platform.pathSeparator}}kcm_share').existsSync(), isFalse);

    // 2. Share throws -> temp file still cleaned up in finally
    shouldThrow = true;
    fileExistedDuringShare = false;
    await tester.tap(find.text('WhatsApp Paylaş'));
    await _f16Settle(tester);
    expect(shareCalls, equals(2));
    expect(fileExistedDuringShare, isTrue);
    expect(Directory('${{tmpDir.path}}${{Platform.pathSeparator}}kcm_share').existsSync(), isFalse);
    expect(find.textContaining('Paylaşım başlatılamadı'), findsOneWidget);

    // 3. Device save strips trailing .PDF and uses MimeType.pdf
    await tester.tap(find.text('Kaydet'));
    await tester.pumpAndSettle();
    expect(savedName, equals('kasko_2026'));
    expect(savedExt, equals('pdf'));
    expect(savedLen, equals(fx['pdf_len']));
    expect(savedMime, equals(MimeType.pdf));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test, fixture_data=fx)

    # T4.11
    def test_scenario_network_drop_and_tamper_resilience(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        with IsolatedDesktopWorkspace() as ws, MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            fp = os.path.join(ws.temp_dir, "resilient.pdf")
            pdf_bytes = make_pdf_bytes(600_000, seed=b"RESILIENT")
            with open(fp, "wb") as fh:
                fh.write(pdf_bytes)
            cid = ws.db.add_customer("Emre", "Koç", "", "05320009988", "", "", 0.0, "")
            ws.db.add_customer_document(cid, fp, title="Resilient")
            rel = ws.db.list_customer_documents(cid)[0]["rel_path"]
            _run_desktop_sync(ws.db, srv, "rw", key)

            srv.inject_http_error(503, {"error": "service unavailable"}, count=1)
            repo_adapter = fb.build_dart_sync_repo_adapter()
            crypto_adapter = fb.build_dart_crypto_adapter()
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{crypto_adapter}
{repo_adapter.replace("import 'package:" + fb.get_mobile_package_name() + "/services/crypto_service.dart';", "")}

void main() {{
  test('handles transient HTTP 503 and succeeds on retry', () async {{
    await expectLater(e2eFetchPdfBytes('{srv.base_url}', 'ro', '{key}', '{rel}'), throwsA(anything));
    final recovered = await e2eFetchPdfBytes('{srv.base_url}', 'ro', '{key}', '{rel}');
    expect(e2eSha256Hex(recovered), equals('{hashlib.sha256(pdf_bytes).hexdigest()}'));
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    # T4.12
    def test_scenario_release_apk_security_and_binary_audit(self):
        info = fb.inspect_apk()
        self.assertIsNone(info["bad_zip_entry"])
        self.assertTrue(info["is_signed"], f"APK is not signed:\n{info['apksigner_out']}")
        if info["apksigner_rc"] is not None:
            self.assertEqual(info["apksigner_rc"], 0, info["apksigner_out"])

        xmltree = info["manifest_xmltree"]
        self.assertTrue(xmltree, "aapt2 xmltree output missing")
        self.assertIn("android.permission.INTERNET", xmltree)
        self.assertIn("android.permission.USE_BIOMETRIC", xmltree)
        self.assertIn("android.permission.CAMERA", xmltree)
        self.assertRegex(xmltree, r"usesCleartextTraffic[^=]*=(?:\([^)]*\)\s*0x0|false\b)")
        self.assertRegex(xmltree, r"allowBackup[^=]*=(?:\([^)]*\)\s*0x0|false\b)")
        self.assertNotRegex(xmltree, r"debuggable[^=]*=\([^)]*\)\s*0x1")

        deps = fb.parse_pubspec().get("dependencies") or {}
        names = set(info["namelist"])
        self.assertIn("AndroidManifest.xml", names)
        self.assertTrue(any(n.startswith("classes") and n.endswith(".dex") for n in names))
        self.assertTrue(info["flutter_assets"], "APK missing assets/flutter_assets/")

        libs = {os.path.basename(n) for n in info["native_libs"]}
        self.assertIn("libflutter.so", libs)
        self.assertIn("libapp.so", libs)
        if "pdfrx" in deps:
            self.assertIn("libpdfium.so", libs)

        _, kt_src = fb.find_main_activity_kt()
        self.assertIn("FLAG_SECURE", kt_src)
        self.assertIn("FlutterFragmentActivity", kt_src)
        for asset in info["flutter_assets"]:
            self.assertFalse(asset.lower().endswith(".db"))
            self.assertNotIn("read_write_token", asset.lower())
