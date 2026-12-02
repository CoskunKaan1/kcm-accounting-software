"""Tier 1 E2E Tests — Mobile, Dart/Flutter & Android Release APK (Features F11–F18, 48 tests)."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import re
import subprocess
import unittest
from datetime import datetime, timedelta

from tests.e2e.helpers import flutter_bridge as fb
from tests.e2e.helpers.fixtures import make_pdf_bytes
from tests.e2e.mock_turso import MockTursoServer


def _seed_snapshot_in_mock(
    server: MockTursoServer,
    snapshot_dict: dict,
    master_key: str,
) -> str:
    from utils import crypto_sync

    raw_json = json.dumps(snapshot_dict, ensure_ascii=False).encode("utf-8")
    snap_sha = crypto_sync.sha256_bytes(raw_json)
    gz = gzip.compress(raw_json)
    nonce, payload = crypto_sync.encrypt_bytes(gz, master_key)
    server.mutate_db(
        """
        CREATE TABLE IF NOT EXISTS sync_snapshots (
            id TEXT PRIMARY KEY,
            schema_version INTEGER,
            updated_at TEXT,
            sha256 TEXT,
            nonce BLOB,
            payload BLOB
        )
        """
    )
    server.mutate_db(
        """
        INSERT OR REPLACE INTO sync_snapshots (id, schema_version, updated_at, sha256, nonce, payload)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        ("latest", 1, snapshot_dict.get("exported_at", "2026-11-26T00:00:00Z"), snap_sha, nonce, payload),
    )
    return snap_sha


def _seed_pdf_in_mock(
    server: MockTursoServer,
    rel_path: str,
    pdf_bytes: bytes,
    master_key: str,
    chunk_size: int = 524288,
) -> str:
    from utils import crypto_sync

    path_hash = crypto_sync.hash_rel_path(rel_path)
    pdf_sha = crypto_sync.sha256_bytes(pdf_bytes)
    chunks = [pdf_bytes[i : i + chunk_size] for i in range(0, len(pdf_bytes), chunk_size)] or [b""]

    server.mutate_db(
        """
        CREATE TABLE IF NOT EXISTS encrypted_pdf_meta (
            path_hash TEXT PRIMARY KEY,
            sha256 TEXT,
            total_chunks INTEGER,
            size_bytes INTEGER,
            updated_at TEXT
        )
        """
    )
    server.mutate_db(
        """
        CREATE TABLE IF NOT EXISTS encrypted_pdf_chunks (
            path_hash TEXT,
            chunk_index INTEGER,
            nonce BLOB,
            payload BLOB,
            PRIMARY KEY (path_hash, chunk_index)
        )
        """
    )
    server.mutate_db(
        """
        INSERT OR REPLACE INTO encrypted_pdf_meta (path_hash, sha256, total_chunks, size_bytes, updated_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (path_hash, pdf_sha, len(chunks), len(pdf_bytes), "2026-11-26T00:00:00Z"),
    )
    for idx, ch in enumerate(chunks):
        nonce, payload = crypto_sync.encrypt_bytes(ch, master_key)
        server.mutate_db(
            """
            INSERT OR REPLACE INTO encrypted_pdf_chunks (path_hash, chunk_index, nonce, payload)
            VALUES (?, ?, ?, ?)
            """,
            (path_hash, idx, nonce, payload),
        )
    return path_hash


# ---------------------------------------------------------------------------
# F11 — Android SDK Local Toolchain Setup (6 Tier 1 tests)
# ---------------------------------------------------------------------------
class TestTier1F11AndroidToolchain(unittest.TestCase):
    def test_flutter_and_dart_versions(self):
        flutter_bin = fb.find_flutter_bin()
        dart_bin = fb.find_dart_bin()

        f_proc = subprocess.run([flutter_bin, "--version"], capture_output=True, text=True, timeout=30)
        self.assertEqual(f_proc.returncode, 0, f_proc.stderr)
        fm = re.search(r"Flutter\s+(\d+)\.(\d+)\.(\d+)", f_proc.stdout)
        self.assertIsNotNone(fm, f"Unexpected flutter --version: {f_proc.stdout}")
        f_ver = tuple(int(x) for x in fm.groups())
        self.assertGreaterEqual(f_ver, (3, 50, 1))

        d_proc = subprocess.run([dart_bin, "--version"], capture_output=True, text=True, timeout=30)
        self.assertEqual(d_proc.returncode, 0, d_proc.stderr)
        dm = re.search(r"Dart SDK version:\s+(\d+)\.(\d+)\.(\d+)", d_proc.stdout + d_proc.stderr)
        self.assertIsNotNone(dm, f"Unexpected dart --version: {d_proc.stdout}")
        d_ver = tuple(int(x) for x in dm.groups())
        self.assertGreaterEqual(d_ver, (3, 14, 0))

    def test_java_jdk_17_plus_available(self):
        java_bin = fb.find_java_bin()
        proc = subprocess.run([java_bin, "-version"], capture_output=True, text=True, timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = proc.stdout + proc.stderr
        m = re.search(r'version\s+"(\d+)(?:\.(\d+))?', out)
        self.assertIsNotNone(m, f"Cannot parse Java version: {out}")
        major = int(m.group(1))
        self.assertGreaterEqual(major, 17, f"JDK >= 17 required, found {out}")

    def test_android_sdk_cmdline_and_platform_tools(self):
        sdk = fb.find_android_home()
        cmdline_dir = os.path.join(sdk, "cmdline-tools")
        self.assertTrue(os.path.isdir(cmdline_dir), f"Missing {cmdline_dir}")
        has_sdkmgr = any(
            os.path.isfile(os.path.join(cmdline_dir, sub, "bin", "sdkmanager.bat"))
            or os.path.isfile(os.path.join(cmdline_dir, sub, "bin", "sdkmanager"))
            for sub in os.listdir(cmdline_dir)
            if os.path.isdir(os.path.join(cmdline_dir, sub))
        )
        self.assertTrue(has_sdkmgr, f"sdkmanager not found under {cmdline_dir}")
        adb_name = "adb.exe" if os.name == "nt" else "adb"
        self.assertTrue(os.path.isfile(os.path.join(sdk, "platform-tools", adb_name)))

    def test_android_36_platform_and_build_tools(self):
        sdk = fb.find_android_home()
        self.assertTrue(
            os.path.isdir(os.path.join(sdk, "platforms", "android-36")),
            f"Missing platforms/android-36 in {sdk}",
        )
        bt_dir = os.path.join(sdk, "build-tools")
        self.assertTrue(os.path.isdir(bt_dir))
        versions = [d for d in os.listdir(bt_dir) if d.startswith("36.")]
        self.assertTrue(versions, f"Missing build-tools 36.x in {bt_dir}")

    def test_android_ndk_28_and_cmake_installed(self):
        sdk = fb.find_android_home()
        ndk_path = os.path.join(sdk, "ndk", "28.2.13676358")
        self.assertTrue(os.path.isdir(ndk_path), f"Missing NDK 28.2.13676358 at {ndk_path}")
        cmake_dir = os.path.join(sdk, "cmake")
        self.assertTrue(os.path.isdir(cmake_dir) and len(os.listdir(cmake_dir)) > 0, f"Missing cmake under {sdk}")

    def test_android_licenses_and_flutter_doctor_green(self):
        sdk = fb.find_android_home()
        lic_dir = os.path.join(sdk, "licenses")
        self.assertTrue(os.path.isdir(lic_dir) and len(os.listdir(lic_dir)) > 0, "Android licenses not accepted")
        flutter_bin = fb.find_flutter_bin()
        proc = subprocess.run(
            [flutter_bin, "doctor", "-v"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertRegex(proc.stdout, r"\[(?:√|✓)\]\s+Android toolchain")


# ---------------------------------------------------------------------------
# F12 — Flutter Project & Android Security Hardening (6 Tier 1 tests)
# ---------------------------------------------------------------------------
class TestTier1F12FlutterProjectAndSecurity(unittest.TestCase):
    def test_pubspec_required_packages_declared(self):
        pub = fb.parse_pubspec()
        deps = set((pub.get("dependencies") or {}).keys())
        required = {
            "http",
            "cryptography",
            "flutter_secure_storage",
            "local_auth",
            "mobile_scanner",
            "url_launcher",
            "share_plus",
            "file_saver",
        }
        missing = required - deps
        self.assertFalse(missing, f"Missing packages in mobile/pubspec.yaml: {sorted(missing)}")
        self.assertTrue(
            "pdfrx" in deps or "syncfusion_flutter_pdfviewer" in deps,
            "pubspec.yaml must declare pdfrx or syncfusion_flutter_pdfviewer",
        )

    def test_manifest_required_permissions(self):
        manifest = fb.parse_android_manifest()
        perms = set(manifest["permissions"])
        for req in (
            "android.permission.INTERNET",
            "android.permission.USE_BIOMETRIC",
            "android.permission.CAMERA",
        ):
            self.assertIn(req, perms, f"Missing permission {req}")

    def test_manifest_security_flags(self):
        manifest = fb.parse_android_manifest()
        attrs = manifest["application_attrs"]
        self.assertEqual(attrs.get("android:usesCleartextTraffic"), "false")
        self.assertEqual(attrs.get("android:allowBackup"), "false")

    def test_manifest_url_launcher_queries(self):
        manifest = fb.parse_android_manifest()
        schemes = set(manifest["query_schemes"])
        packages = set(manifest["query_packages"])
        self.assertIn("https", schemes)
        self.assertIn("tel", schemes)
        self.assertTrue(
            "whatsapp" in schemes or "com.whatsapp" in packages,
            "AndroidManifest <queries> must declare whatsapp scheme or com.whatsapp package",
        )

    def test_main_activity_fragment_and_flag_secure(self):
        path, src = fb.find_main_activity_kt()
        self.assertIn("FlutterFragmentActivity", src, f"{path} must extend FlutterFragmentActivity")
        self.assertIn("FLAG_SECURE", src, f"{path} must enable WindowManager.LayoutParams.FLAG_SECURE")

    def test_build_gradle_sdk_and_ndk_versions(self):
        gradle_kts = os.path.join(fb.MOBILE_DIR, "android", "app", "build.gradle.kts")
        gradle_groovy = os.path.join(fb.MOBILE_DIR, "android", "app", "build.gradle")
        target = gradle_kts if os.path.isfile(gradle_kts) else gradle_groovy
        self.assertTrue(os.path.isfile(target), "Missing android/app/build.gradle(.kts)")
        with open(target, "r", encoding="utf-8") as fh:
            src = fh.read()
        self.assertRegex(src, r"minSdk\s*=\s*(?:flutter\.minSdkVersion|2[4-9]|3\d)")
        self.assertRegex(src, r"compileSdk\s*=\s*(?:flutter\.compileSdkVersion|3[4-9])")
        self.assertRegex(src, r"targetSdk\s*=\s*(?:flutter\.targetSdkVersion|3[4-9])")
        self.assertRegex(src, r"ndkVersion\s*=\s*(?:flutter\.ndkVersion|\"28\.)")


# ---------------------------------------------------------------------------
# F13 — Dart Crypto Interop, Turso Client & Secure Store (6 Tier 1 tests)
# ---------------------------------------------------------------------------
class TestTier1F13DartCryptoTursoSecureStore(unittest.TestCase):
    def test_dart_decrypts_python_aes_gcm_gzip_snapshot(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        payload_obj = {
            "schema_version": 1,
            "exported_at": "2026-11-26T08:00:00Z",
            "agency_profile": {"agency_name": "KCM Sigorta Şti."},
            "settings": {"monthly_target": "150000"},
            "customers": [{"id": 1, "first_name": "İbrahim", "last_name": "Işık", "debt": 4500.0}],
            "transactions": [],
            "external_policies": [],
            "policy_installments": [],
            "customer_documents": [],
            "exchange_rates": [],
        }
        raw_json = json.dumps(payload_obj, ensure_ascii=False).encode("utf-8")
        nonce, cipher = crypto_sync.encrypt_bytes(gzip.compress(raw_json), key)

        adapter = fb.build_dart_crypto_adapter()
        dart_test = f"""
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('decrypts python aes-gcm gzip snapshot', () async {{
    final raw = File(const String.fromEnvironment('KCM_E2E_FIXTURE')).readAsStringSync();
    final fx = jsonDecode(raw) as Map<String, dynamic>;
    final nonce = Uint8List.fromList(base64Decode(fx['nonce_b64'] as String));
    final cipher = Uint8List.fromList(base64Decode(fx['cipher_b64'] as String));
    final decoded = await e2eDecryptSnapshot(nonce, cipher, fx['key'] as String);
    expect(decoded['schema_version'], equals(1));
    expect(decoded['agency_profile']['agency_name'], equals('KCM Sigorta Şti.'));
    expect((decoded['customers'] as List).first['first_name'], equals('İbrahim'));
    expect((decoded['customers'] as List).first['last_name'], equals('Işık'));
  }});
}}
"""
        fb.run_flutter_test_code(
            dart_test,
            fixture_data={
                "key": key,
                "nonce_b64": base64.b64encode(nonce).decode("ascii"),
                "cipher_b64": base64.b64encode(cipher).decode("ascii"),
            },
        )

    def test_dart_python_hash_rel_path_parity(self):
        from utils import crypto_sync

        cases = [
            r"a\b/c.pdf",
            "/a/b/c.pdf",
            "  poliçeler/2026/İbrahim_Işık_34KCM99.pdf  ",
            "external/allianz_kasko.pdf",
        ]
        expected = {c: crypto_sync.hash_rel_path(c) for c in cases}
        adapter = fb.build_dart_crypto_adapter()
        dart_test = f"""
import 'dart:convert';
import 'dart:io';
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('hash_rel_path parity', () {{
    final fx = jsonDecode(File(const String.fromEnvironment('KCM_E2E_FIXTURE')).readAsStringSync()) as Map<String, dynamic>;
    final expected = Map<String, dynamic>.from(fx['expected'] as Map);
    expected.forEach((input, expHash) {{
      expect(e2eHashRelPath(input), equals(expHash));
    }});
  }});
}}
"""
        fb.run_flutter_test_code(dart_test, fixture_data={"expected": expected})

    def test_dart_decodes_unpadded_and_padded_master_key(self):
        from utils import crypto_sync

        padded = crypto_sync.generate_master_key()
        if not padded.endswith("="):
            padded = padded + ("=" * ((4 - len(padded) % 4) % 4))
        unpadded = padded.rstrip("=")
        expected_b64 = base64.b64encode(base64.urlsafe_b64decode(padded)).decode("ascii")

        adapter = fb.build_dart_crypto_adapter()
        dart_test = f"""
import 'dart:convert';
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('decodes padded and unpadded base64url master key', () {{
    final k1 = e2eDecodeKey('{padded}');
    final k2 = e2eDecodeKey('{unpadded}');
    expect(k1.length, equals(32));
    expect(k2.length, equals(32));
    expect(base64Encode(k1), equals('{expected_b64}'));
    expect(base64Encode(k2), equals('{expected_b64}'));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_dart_turso_client_queries_mock_server(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        snap = {"schema_version": 1, "exported_at": "2026-11-26T09:00:00Z", "customers": []}
        turso_adapter = fb.build_dart_turso_adapter()
        with MockTursoServer(rw_tokens=["rw-tok"], ro_tokens=["ro-tok"]) as srv:
            expected_sha = _seed_snapshot_in_mock(srv, snap, key)
            srv.clear_logs()
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{turso_adapter}

void main() {{
  test('turso client queries mock server with RO token', () async {{
    final client = e2eMakeTursoClient('{srv.base_url}', 'ro-tok');
    final res = await e2eExecuteTursoSql(
      client,
      'SELECT id, schema_version, sha256 FROM sync_snapshots WHERE id = ?',
      ['latest'],
    );
    final str = res.toString();
    expect(str, contains('{expected_sha}'));
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)
            self.assertTrue(
                any(r.get("role") == "ro" and r.get("status") == 200 for r in srv.request_log),
                f"Expected authenticated RO query in request_log, got {srv.request_log}",
            )

    def test_dart_turso_client_url_norm_and_typed_blobs(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        snap = {"schema_version": 1, "exported_at": "2026-11-26T09:05:00Z", "customers": [{"id": 7, "first_name": "Ali", "last_name": "Veli"}]}
        turso_adapter = fb.build_dart_turso_adapter()
        repo_adapter = fb.build_dart_sync_repo_adapter()
        with MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            _seed_snapshot_in_mock(srv, snap, key)
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{turso_adapter}
{repo_adapter.replace("import 'package:" + fb.get_mobile_package_name() + "/services/turso_client.dart';", "")}

void main() {{
  test('normalizes libsql url and decodes typed blobs from mock', () async {{
    expect(e2eNormalizeTursoUrl('libsql://my-db.turso.io'), equals('https://my-db.turso.io/v2/pipeline'));
    expect(e2eNormalizeTursoUrl('https://my-db.turso.io/'), equals('https://my-db.turso.io/v2/pipeline'));
    final loaded = await e2eFetchSnapshot('{srv.base_url}', 'ro', '{key}');
    expect(loaded.schemaVersion, equals(1));
    expect(loaded.customers.length, equals(1));
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    def test_secure_store_ro_credentials_only(self):
        src = fb.read_mobile_file("lib/services/secure_store.dart")
        lowered = src.lower()
        self.assertNotIn("read_write_token", lowered)
        self.assertNotIn("rw_token", lowered)
        pkg = fb.get_mobile_package_name()
        dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:{pkg}/services/secure_store.dart';

void main() {{
  TestWidgetsFlutterBinding.ensureInitialized();
  test('SecureStore saves, reads, updates timestamps, and clears RO pairing credentials', () async {{
    FlutterSecureStorage.setMockInitialValues({{}});
    final store = SecureStore();
    expect(await store.hasCredentials(), isFalse);
    expect(await store.readCredentials(), isNull);

    await store.saveCredentials(
      tursoUrl: '  https://demo.turso.io  ',
      readOnlyToken: '  ro-token-abc  ',
      masterKey: 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=',
    );
    expect(await store.hasCredentials(), isTrue);

    final creds = await store.readCredentials();
    expect(creds, isNotNull);
    expect(creds!.tursoUrl, equals('https://demo.turso.io'));
    expect(creds.readOnlyToken, equals('ro-token-abc'));
    expect(creds.masterKey, equals('AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA='));

    await store.updateSyncTimestamps(
      lastSyncAt: '2026-11-26T10:00:00Z',
      snapshotUpdatedAt: '2026-11-26T09:55:00Z',
    );
    final updated = await store.readCredentials();
    expect(updated, isNotNull);
    expect(updated!.lastSyncAt, equals('2026-11-26T10:00:00Z'));
    expect(updated.snapshotUpdatedAt, equals('2026-11-26T09:55:00Z'));

    await store.clearAll();
    expect(await store.hasCredentials(), isFalse);
    expect(await store.readCredentials(), isNull);
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)


# ---------------------------------------------------------------------------
# F14 — Swiss Ledger Theme & Turkish Utilities (6 Tier 1 tests)
# ---------------------------------------------------------------------------
class TestTier1F14SwissLedgerThemeAndTrUtils(unittest.TestCase):
    def test_swiss_ledger_light_tokens_parity(self):
        from ui.theme import LIGHT_TOKENS

        src = fb.read_mobile_file("lib/theme/swiss_ledger_theme.dart").upper()
        for key in ("bg_canvas", "bg_surface", "accent", "success", "danger", "accent_amber", "whatsapp"):
            hex_code = LIGHT_TOKENS[key].lstrip("#").upper()
            self.assertIn(hex_code, src, f"Missing light token {key} ({LIGHT_TOKENS[key]}) in swiss_ledger_theme.dart")

        pkg = fb.get_mobile_package_name()
        mat = fb.get_material_import()
        dart_test = f"""
import '{mat}';
import 'package:flutter_test/flutter_test.dart';
import 'package:{pkg}/theme/swiss_ledger_theme.dart';

void main() {{
  testWidgets('light theme renders canvas and accent colors', (tester) async {{
    final theme = buildSwissLedgerTheme(Brightness.light);
    expect(theme.brightness, equals(Brightness.light));
    expect(theme.scaffoldBackgroundColor.toARGB32(), equals(0xFFF7F7F5));
    expect(theme.colorScheme.primary.toARGB32(), equals(0xFF0F4C81));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_swiss_ledger_dark_tokens_parity(self):
        from ui.theme import DARK_TOKENS

        src = fb.read_mobile_file("lib/theme/swiss_ledger_theme.dart").upper()
        for key in ("bg_canvas", "bg_surface", "accent", "success", "danger", "accent_amber", "whatsapp"):
            hex_code = DARK_TOKENS[key].lstrip("#").upper()
            self.assertIn(hex_code, src, f"Missing dark token {key} ({DARK_TOKENS[key]}) in swiss_ledger_theme.dart")

        pkg = fb.get_mobile_package_name()
        mat = fb.get_material_import()
        dart_test = f"""
import '{mat}';
import 'package:flutter_test/flutter_test.dart';
import 'package:{pkg}/theme/swiss_ledger_theme.dart';

void main() {{
  testWidgets('dark theme renders night slate canvas and steel accent', (tester) async {{
    final theme = buildSwissLedgerTheme(Brightness.dark);
    expect(theme.brightness, equals(Brightness.dark));
    expect(theme.scaffoldBackgroundColor.toARGB32(), equals(0xFF0B1017));
    expect(theme.colorScheme.primary.toARGB32(), equals(0xFF4DA3FF));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_dart_tr_lower_turkish_characters(self):
        from utils.formatting import tr_lower

        adapter = fb.build_dart_tr_utils_adapter()
        sample = "İSTANBUL IŞIK ŞĞÜÖÇ"
        exp = tr_lower(sample)
        dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('trLower handles Turkish İ and I properly', () {{
    expect(e2eTrLower('{sample}'), equals('{exp}'));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_dart_format_currency_all_supported(self):
        from utils.formatting import format_currency

        cases = [
            (106000.0, "TRY", format_currency(106000.0, "TRY")),
            (1250.5, "USD", format_currency(1250.5, "USD")),
            (3850.25, "EUR", format_currency(3850.25, "EUR")),
            (999.9, "GBP", format_currency(999.9, "GBP")),
        ]
        adapter = fb.build_dart_tr_utils_adapter()
        checks = "\n".join(
            f"    expect(e2eFormatCurrency({amt}, '{cur}'), equals(r'{exp}'));"
            for amt, cur, exp in cases
        )
        dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('formatCurrency matches desktop across TRY/USD/EUR/GBP', () {{
{checks}
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_dart_clean_phone_for_whatsapp(self):
        from utils.whatsapp import clean_phone_for_whatsapp

        inputs = ["0532 123 45 67", "5321234567", "+90 532 123 45 67", "905321234567"]
        adapter = fb.build_dart_tr_utils_adapter()
        checks = "\n".join(
            f"    expect(e2eCleanPhone('{p}'), equals('{clean_phone_for_whatsapp(p)}'));"
            for p in inputs
        )
        dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('cleanPhoneForWhatsapp matches desktop formatting', () {{
{checks}
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_dart_compute_due_status_buckets(self):
        today = datetime.now().date()
        d_past = (today - timedelta(days=3)).strftime("%Y-%m-%d")
        d_today = today.strftime("%Y-%m-%d")
        d_crit = (today + timedelta(days=5)).strftime("%Y-%m-%d")
        d_soon = (today + timedelta(days=20)).strftime("%Y-%m-%d")
        d_far = (today + timedelta(days=60)).strftime("%Y-%m-%d")

        adapter = fb.build_dart_tr_utils_adapter()
        dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('computeDueStatus classifies overdue, today, critical, <=30, >30', () {{
    final p = e2eComputeDueStatus('{d_past}').toString();
    final t = e2eComputeDueStatus('{d_today}').toString();
    final c = e2eComputeDueStatus('{d_crit}').toString();
    final s = e2eComputeDueStatus('{d_soon}').toString();
    final f = e2eComputeDueStatus('{d_far}').toString();
    expect(p, contains('Geçti'));
    expect(t, contains('Bugün'));
    expect(c, contains('Kritik'));
    expect(s, isNotEmpty);
    expect(f, isNotEmpty);
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)


# ---------------------------------------------------------------------------
# F15 — Mobile Lock & QR Pairing Screens (6 Tier 1 tests)
# ---------------------------------------------------------------------------
class TestTier1F15LockAndPairingScreens(unittest.TestCase):
    def test_lock_screen_local_auth_device_fallback(self):
        src = fb.read_mobile_file("lib/screens/lock_screen.dart")
        self.assertIn("local_auth", src)
        self.assertIn("biometricOnly: false", src)
        self.assertIn("persistAcrossBackgrounding: true", src)

    def test_lock_screen_lifecycle_resume_relock(self):
        src = fb.read_mobile_file("lib/screens/lock_screen.dart") + "\n" + fb.read_mobile_file("lib/main.dart")
        self.assertIn("WidgetsBindingObserver", src)
        self.assertIn("AppLifecycleState", src)
        self.assertRegex(src, r"AppLifecycleState\.(paused|inactive|hidden|resumed)")

    def test_pairing_screen_parses_valid_qr_json(self):
        src = fb.read_mobile_file("lib/screens/pairing_screen.dart")
        self.assertIn("mobile_scanner", src)
        self.assertIn("turso_url", src)
        self.assertIn("read_only_token", src)
        self.assertIn("master_key", src)

    def test_pairing_screen_accepts_libsql_and_https(self):
        src = fb.read_mobile_file("lib/screens/pairing_screen.dart")
        self.assertIn("libsql", src)
        self.assertIn("https", src)
        pkg = fb.get_mobile_package_name()
        mat = fb.get_material_import()
        dart_test = f"""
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
  testWidgets('PairingScreen accepts both libsql:// and https:// URLs', (tester) async {{
    final store = SecureStore(backend: _MemStore());
    await tester.pumpWidget(MaterialApp(
      home: PairingScreen(secureStore: store, onPaired: () {{}}, enableCameraScanner: false),
    ));
    await tester.pump();
    expect(find.byType(PairingScreen), findsOneWidget);
    final c1 = parseAndValidatePairingQr('{{"turso_url":"libsql://a.turso.io","read_only_token":"ro","master_key":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="}}');
    final c2 = parseAndValidatePairingQr('{{"turso_url":"https://a.turso.io","read_only_token":"ro","master_key":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="}}');
    expect(c1.tursoUrl, equals('libsql://a.turso.io'));
    expect(c2.tursoUrl, equals('https://a.turso.io'));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_pairing_screen_manual_entry_and_repair(self):
        from utils import crypto_sync

        key1 = crypto_sync.generate_master_key()
        key2 = crypto_sync.generate_master_key()
        snap_dict = {
            "schema_version": 1,
            "exported_at": "2026-11-26T09:00:00Z",
            "agency_profile": {"agency_name": "KCM Sigorta"},
            "settings": {"monthly_target": "10000"},
            "customers": [],
            "transactions": [],
            "external_policies": [],
            "policy_installments": [],
            "customer_documents": [],
            "exchange_rates": [],
        }
        raw = json.dumps(snap_dict, ensure_ascii=False).encode("utf-8")
        snap_sha = crypto_sync.sha256_bytes(raw)
        gz = gzip.compress(raw)
        n1, c1 = crypto_sync.encrypt_bytes(gz, key1)
        n2, c2 = crypto_sync.encrypt_bytes(gz, key2)

        pkg = fb.get_mobile_package_name()
        mat = fb.get_material_import()
        dart_test = f"""
import 'dart:convert';
import 'dart:io';
import '{mat}';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:{pkg}/main.dart';
import 'package:{pkg}/screens/home_shell.dart';
import 'package:{pkg}/screens/lock_screen.dart';
import 'package:{pkg}/screens/pairing_screen.dart';
import 'package:{pkg}/services/secure_store.dart';
import 'package:{pkg}/services/sync_repository.dart';
import 'package:{pkg}/services/turso_client.dart';

class _MemStore implements SecureStorageBackend {{
  final Map<String, String> data = {{}};
  @override
  Future<String?> read(String key) async => data[key];
  @override
  Future<void> write(String key, String value) async => data[key] = value;
  @override
  Future<void> delete(String key) async => data.remove(key);
}}

class _AllowAuth implements LocalAuthService {{
  @override
  Future<AuthAttemptResult> authenticate({{required String localizedReason}}) async =>
      const AuthAttemptResult(authenticated: true);
}}

Future<void> _settle(WidgetTester tester) async {{
  for (var i = 0; i < 16; i++) {{
    await tester.pump(const Duration(milliseconds: 20));
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 25)));
  }}
  await tester.pumpAndSettle();
}}

void main() {{
  TestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('manual pairing -> HomeShell -> unpair -> re-pair lifecycle', (tester) async {{
    final fx = jsonDecode(File(const String.fromEnvironment('KCM_E2E_FIXTURE')).readAsStringSync()) as Map<String, dynamic>;
    final store = SecureStore(backend: _MemStore());
    final mockHttp = MockClient((http.Request req) async {{
      final useSecond = req.headers['Authorization']?.contains('ro-pair-2') == true;
      return http.Response(
        jsonEncode({{
          'results': [
            {{
              'type': 'ok',
              'response': {{
                'result': {{
                  'cols': [
                    {{'name': 'id'}},
                    {{'name': 'schema_version'}},
                    {{'name': 'updated_at'}},
                    {{'name': 'sha256'}},
                    {{'name': 'nonce'}},
                    {{'name': 'payload'}},
                  ],
                  'rows': [
                    [
                      {{'type': 'text', 'value': 'latest'}},
                      {{'type': 'integer', 'value': '1'}},
                      {{'type': 'text', 'value': '2026-11-26T09:00:00Z'}},
                      {{'type': 'text', 'value': fx['snap_sha']}},
                      {{'type': 'blob', 'base64': useSecond ? fx['n2'] : fx['n1']}},
                      {{'type': 'blob', 'base64': useSecond ? fx['c2'] : fx['c1']}},
                    ],
                  ],
                }},
              }},
            }},
          ],
        }}),
        200,
      );
    }});

    final repo = SyncRepository(
      secureStore: store,
      clientFactory: (u, t) => TursoClient(tursoUrl: u, readOnlyToken: t, httpClient: mockHttp),
    );

    await tester.pumpWidget(KcmMuhasebeApp(
      secureStore: store,
      authService: _AllowAuth(),
      syncRepository: repo,
      enableCameraScanner: false,
    ));
    await _settle(tester);
    expect(find.byType(PairingScreen), findsOneWidget);

    final qr1 = jsonEncode({{
      'turso_url': 'https://pair-one.turso.io',
      'read_only_token': 'ro-pair-1',
      'master_key': fx['key1'],
    }});
    await tester.enterText(find.byType(TextField), qr1);
    await tester.tap(find.text('Yapıştırılan QR Verisiyle Eşleştir'));
    await _settle(tester);

    expect(find.byType(HomeShell), findsOneWidget);
    expect(find.byType(PairingScreen), findsNothing);
    final saved1 = await store.readCredentials();
    expect(saved1?.tursoUrl, equals('https://pair-one.turso.io'));

    // Unpair via HomeShell AppBar action + confirmation dialog
    await tester.tap(find.byTooltip('Eşleştirmeyi Kaldır'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Kaldır'));
    await _settle(tester);

    expect(await store.readCredentials(), isNull);
    expect(find.byType(PairingScreen), findsOneWidget);
    expect(find.byType(HomeShell), findsNothing);

    // Re-pair with rotated credentials
    final qr2 = jsonEncode({{
      'turso_url': 'https://pair-two.turso.io',
      'read_only_token': 'ro-pair-2',
      'master_key': fx['key2'],
    }});
    await tester.enterText(find.byType(TextField), qr2);
    await tester.tap(find.text('Yapıştırılan QR Verisiyle Eşleştir'));
    await _settle(tester);

    expect(find.byType(HomeShell), findsOneWidget);
    final saved2 = await store.readCredentials();
    expect(saved2?.tursoUrl, equals('https://pair-two.turso.io'));
    expect(saved2?.readOnlyToken, equals('ro-pair-2'));
  }});
}}
"""
        fb.run_flutter_test_code(
            dart_test,
            fixture_data={
                "key1": key1,
                "key2": key2,
                "snap_sha": snap_sha,
                "n1": base64.b64encode(n1).decode("ascii"),
                "c1": base64.b64encode(c1).decode("ascii"),
                "n2": base64.b64encode(n2).decode("ascii"),
                "c2": base64.b64encode(c2).decode("ascii"),
            },
        )

    def test_app_routing_unpaired_vs_paired_lock_gate(self):
        pkg = fb.get_mobile_package_name()
        mat = fb.get_material_import()
        main_src = fb.read_mobile_file("lib/main.dart")
        self.assertIn("PairingScreen", main_src)
        self.assertIn("LockGate", main_src)
        dart_test = f"""
import '{mat}';
import 'package:flutter_test/flutter_test.dart';
import 'package:{pkg}/main.dart';
import 'package:{pkg}/screens/pairing_screen.dart';
import 'package:{pkg}/screens/lock_screen.dart';
import 'package:{pkg}/services/secure_store.dart';

class _MemStore implements SecureStorageBackend {{
  _MemStore([Map<String, String>? init]) : data = Map<String, String>.from(init ?? const {{}});
  final Map<String, String> data;
  @override
  Future<String?> read(String key) async => data[key];
  @override
  Future<void> write(String key, String value) async => data[key] = value;
  @override
  Future<void> delete(String key) async => data.remove(key);
}}

class _FakeAuth implements LocalAuthService {{
  _FakeAuth(this.ok);
  final bool ok;
  @override
  Future<AuthAttemptResult> authenticate({{required String localizedReason}}) async =>
      AuthAttemptResult(authenticated: ok, errorMessage: ok ? null : 'locked');
}}

void main() {{
  TestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('Unpaired -> PairingScreen; Paired -> LockGate blocks until unlocked', (tester) async {{
    await tester.pumpWidget(KcmMuhasebeApp(
      key: const ValueKey('unpaired'),
      secureStore: SecureStore(backend: _MemStore()),
      authService: _FakeAuth(true),
      enableCameraScanner: false,
    ));
    await tester.pumpAndSettle();
    expect(find.byType(PairingScreen), findsOneWidget);

    await tester.pumpWidget(KcmMuhasebeApp(
      key: const ValueKey('paired'),
      secureStore: SecureStore(backend: _MemStore({{
        'turso_url': 'https://demo.turso.io',
        'read_only_token': 'ro-tok',
        'master_key': 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=',
      }})),
      authService: _FakeAuth(false),
      enableCameraScanner: false,
    ));
    await tester.pump(const Duration(milliseconds: 200));
    expect(find.byType(LockGate), findsOneWidget);
    expect(find.byType(PairingScreen), findsNothing);
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)


# ---------------------------------------------------------------------------
# F16 — Mobile 4-Tab Home Shell & Feature Screens (6 Tier 1 tests)
# ---------------------------------------------------------------------------
def _build_f16_rich_fixture() -> dict:
    from utils import crypto_sync

    key = crypto_sync.generate_master_key()
    snapshot_dict = {
        "schema_version": 1,
        "exported_at": "2026-11-26T09:00:00Z",
        "agency_profile": {
            "agency_name": "KCM Sigorta Merkez",
            "agency_levha_no": "T2026-001",
            "agency_phone": "02125550000",
        },
        "settings": {
            "monthly_target": "50000",
            "notification_days": "30",
            "critical_days": "7",
            "tcmb_rate_type": "forex_selling",
        },
        "customers": [
            {
                "id": 1,
                "first_name": "Çağrı",
                "last_name": "ŞİMŞEK",
                "tc_no": "12345678901",
                "phone": "0532 111 22 33",
                "plate_no": "34IST123",
                "ruhsat_no": "AA 123456",
                "debt": 3000.0,
            },
            {
                "id": 2,
                "first_name": "İbrahim",
                "last_name": "IŞIK",
                "tc_no": "98765432100",
                "phone": "0533 444 55 66",
                "plate_no": "06ANK99",
                "debt": -500.0,
            },
            {
                "id": 3,
                "first_name": "Zeynep",
                "last_name": "KAYA",
                "phone": "0544 777 88 99",
                "debt": 0.0,
            },
        ],
        "transactions": [
            {
                "id": 101,
                "customer_id": 1,
                "amount": 10000.0,
                "transaction_type": "expense",
                "payment_type": "card",
                "date": "2026-11-10",
                "policy_type": "Kasko",
                "insurance_company": "Allianz Sigorta",
                "policy_no": "POL-101",
                "plate_no": "34IST123",
                "end_date": "2026-12-01",
                "is_adjustment": 0,
                "is_renewed": 0,
                "currency": "TRY",
            },
            {
                "id": 102,
                "customer_id": 1,
                "amount": 7000.0,
                "transaction_type": "income",
                "payment_type": "transfer",
                "date": "2026-11-12",
                "parent_transaction_id": 101,
            },
            {
                "id": 103,
                "customer_id": 1,
                "amount": 99999.0,
                "transaction_type": "expense",
                "payment_type": "cash",
                "date": "2026-11-15",
                "is_adjustment": 1,
            },
            {
                "id": 104,
                "customer_id": 2,
                "amount": 2500.0,
                "transaction_type": "expense",
                "payment_type": "cash",
                "date": "2025-11-20",
                "policy_type": "Trafik Sigortası",
                "insurance_company": "Anadolu Sigorta",
                "policy_no": "POL-104",
                "plate_no": "06ANK99",
                "end_date": "2026-11-20",
                "is_adjustment": 0,
                "is_renewed": 0,
            },
            {
                "id": 105,
                "customer_id": 3,
                "amount": 4200.0,
                "transaction_type": "expense",
                "payment_type": "card",
                "date": "2025-12-10",
                "policy_type": "DASK",
                "insurance_company": "AXA Sigorta",
                "policy_no": "POL-105",
                "end_date": "2027-01-10",
                "is_adjustment": 0,
                "is_renewed": 0,
            },
            {
                "id": 106,
                "customer_id": 3,
                "amount": 1800.0,
                "transaction_type": "expense",
                "payment_type": "card",
                "date": "2026-02-20",
                "policy_type": "Konut Sigortası",
                "insurance_company": "HDI Sigorta",
                "policy_no": "POL-106",
                "end_date": "2027-02-20",
                "is_adjustment": 0,
                "is_renewed": 0,
            },
        ],
        "external_policies": [
            {
                "id": 201,
                "customer_name": "Mehmet 15G",
                "phone": "0555 222 33 44",
                "plate_no": "35IZM15",
                "insurance_company": "AXA Sigorta",
                "policy_type": "Kasko",
                "policy_no": "EXT-201",
                "end_date": "2026-12-06",
                "premium": 14500.0,
                "is_renewed": 0,
                "pdf_rel_path": "external/ext_201.pdf",
            },
            {
                "id": 202,
                "customer_name": "Selin 30G",
                "phone": "0555 333 44 55",
                "plate_no": "35IZM30",
                "insurance_company": "Sompo Sigorta",
                "policy_type": "Kasko",
                "policy_no": "EXT-202",
                "end_date": "2026-12-18",
                "premium": 9200.0,
                "is_renewed": 0,
            },
        ],
        "policy_installments": [
            {
                "id": 301,
                "transaction_id": 101,
                "installment_no": 1,
                "due_date": "2026-11-15",
                "amount": 5000.0,
                "is_paid": 1,
                "paid_date": "2026-11-15",
            },
            {
                "id": 302,
                "transaction_id": 101,
                "installment_no": 2,
                "due_date": "2026-12-10",
                "amount": 5000.0,
                "is_paid": 0,
            },
        ],
        "customer_documents": [
            {
                "id": 401,
                "customer_id": 1,
                "transaction_id": 101,
                "doc_type": "Poliçe PDF",
                "title": "Kasko Poliçesi 2026",
                "file_name": "kasko_2026.pdf",
                "rel_path": "1/kasko_2026.pdf",
                "file_size": 4096,
                "created_at": "2026-11-10T10:00:00Z",
            },
        ],
        "exchange_rates": [
            {
                "currency": "USD",
                "name": "ABD DOLARI",
                "forex_buying": 34.10,
                "forex_selling": 34.25,
                "banknote_selling": 34.40,
            },
        ],
    }

    raw_json = json.dumps(snapshot_dict, ensure_ascii=False).encode("utf-8")
    snap_sha = crypto_sync.sha256_bytes(raw_json)
    snap_nonce, snap_cipher = crypto_sync.encrypt_bytes(gzip.compress(raw_json), key)

    pdf_bytes = make_pdf_bytes(4096, seed=b"F16_RICH_PDF")
    pdf_sha = crypto_sync.sha256_bytes(pdf_bytes)
    pdf_nonce, pdf_cipher = crypto_sync.encrypt_bytes(pdf_bytes, key)

    return {
        "key": key,
        "snapshot": snapshot_dict,
        "snap_sha": snap_sha,
        "snap_nonce_b64": base64.b64encode(snap_nonce).decode("ascii"),
        "snap_cipher_b64": base64.b64encode(snap_cipher).decode("ascii"),
        "cust_doc_hash": crypto_sync.hash_rel_path("1/kasko_2026.pdf"),
        "ext_doc_hash": crypto_sync.hash_rel_path("external/ext_201.pdf"),
        "pdf_sha": pdf_sha,
        "pdf_len": len(pdf_bytes),
        "pdf_nonce_b64": base64.b64encode(pdf_nonce).decode("ascii"),
        "pdf_cipher_b64": base64.b64encode(pdf_cipher).decode("ascii"),
    }


def _f16_dart_mock_helpers(pkg: str) -> str:
    return f"""
class _F16MemStore implements SecureStorageBackend {{
  _F16MemStore(String masterKey)
      : _map = {{
          SecureStore.keyTursoUrl: 'https://f16-test.turso.io',
          SecureStore.keyReadOnlyToken: 'ro-f16-tok',
          SecureStore.keyMasterKey: masterKey,
        }};
  final Map<String, String> _map;
  @override
  Future<String?> read(String key) async => _map[key];
  @override
  Future<void> write(String key, String value) async => _map[key] = value;
  @override
  Future<void> delete(String key) async => _map.remove(key);
}}

SyncRepository _f16MakeMockRepo(Map<String, dynamic> fx, {{void Function()? onSnapshotFetch}}) {{
  final store = SecureStore(backend: _F16MemStore(fx['key'] as String));
  final mockHttp = MockClient((http.Request req) async {{
    final body = jsonDecode(req.body) as Map<String, dynamic>;
    final stmt = (body['requests'] as List).first['stmt'] as Map<String, dynamic>;
    final sql = stmt['sql'] as String;
    final args = (stmt['args'] as List?) ?? const <dynamic>[];
    if (sql.contains('FROM sync_snapshots')) {{
      onSnapshotFetch?.call();
      return http.Response(jsonEncode({{
        'results': [{{
          'type': 'ok',
          'response': {{'result': {{
            'cols': [{{'name':'id'}},{{'name':'schema_version'}},{{'name':'updated_at'}},{{'name':'sha256'}},{{'name':'nonce'}},{{'name':'payload'}}],
            'rows': [[
              {{'type':'text','value':'latest'}},
              {{'type':'integer','value':'1'}},
              {{'type':'text','value':'2026-11-26T09:00:00Z'}},
              {{'type':'text','value':fx['snap_sha']}},
              {{'type':'blob','base64':fx['snap_nonce_b64']}},
              {{'type':'blob','base64':fx['snap_cipher_b64']}},
            ]],
          }}}},
        }}],
      }}), 200);
    }}
    final reqHash = args.isNotEmpty ? args.first['value']?.toString() : '';
    final known = reqHash == fx['cust_doc_hash'] || reqHash == fx['ext_doc_hash'];
    if (sql.contains('FROM encrypted_pdf_meta')) {{
      return http.Response(jsonEncode({{
        'results': [{{
          'type': 'ok',
          'response': {{'result': {{
            'cols': [{{'name':'path_hash'}},{{'name':'sha256'}},{{'name':'total_chunks'}},{{'name':'size_bytes'}},{{'name':'updated_at'}}],
            'rows': known ? [[
              {{'type':'text','value':reqHash}},
              {{'type':'text','value':fx['pdf_sha']}},
              {{'type':'integer','value':'1'}},
              {{'type':'integer','value': '${{fx['pdf_len']}}'}},
              {{'type':'text','value':'2026-11-26T09:00:00Z'}},
            ]] : <dynamic>[],
          }}}},
        }}],
      }}), 200);
    }}
    return http.Response(jsonEncode({{
      'results': [{{
        'type': 'ok',
        'response': {{'result': {{
          'cols': [{{'name':'path_hash'}},{{'name':'chunk_index'}},{{'name':'nonce'}},{{'name':'payload'}}],
          'rows': [[
            {{'type':'text','value':reqHash}},
            {{'type':'integer','value':'0'}},
            {{'type':'blob','base64':fx['pdf_nonce_b64']}},
            {{'type':'blob','base64':fx['pdf_cipher_b64']}},
          ]],
        }}}},
      }}],
    }}), 200);
  }});
  return SyncRepository(
    secureStore: store,
    clientFactory: (u, t) => TursoClient(tursoUrl: u, readOnlyToken: t, httpClient: mockHttp),
  );
}}

Future<void> _f16Settle(WidgetTester tester) async {{
  for (var i = 0; i < 16; i++) {{
    await tester.pump(const Duration(milliseconds: 20));
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 25)));
  }}
  await tester.pumpAndSettle();
}}
"""


class TestTier1F16HomeShellAndScreens(unittest.TestCase):
    def test_home_shell_4_tab_navigation_and_actions(self):
        fx = _build_f16_rich_fixture()
        pkg = fb.get_mobile_package_name()
        mat = fb.get_material_import()
        helpers = _f16_dart_mock_helpers(pkg)
        dart_test = f"""
import 'dart:convert';
import 'dart:io';
import '{mat}';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:{pkg}/screens/customer_detail_screen.dart';
import 'package:{pkg}/screens/customers_screen.dart';
import 'package:{pkg}/screens/home_shell.dart';
import 'package:{pkg}/screens/renewals_screen.dart';
import 'package:{pkg}/services/secure_store.dart';
import 'package:{pkg}/services/sync_repository.dart';
import 'package:{pkg}/services/turso_client.dart';
import 'package:{pkg}/theme/swiss_ledger_theme.dart';
{helpers}

void main() {{
  TestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('HomeShell renders 4 tabs, navigates screens, and supports refresh/unpair actions', (tester) async {{
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final fx = jsonDecode(File(const String.fromEnvironment('KCM_E2E_FIXTURE')).readAsStringSync()) as Map<String, dynamic>;
    var fetchCount = 0;
    final repo = _f16MakeMockRepo(fx, onSnapshotFetch: () => fetchCount++);
    final store = repo.secureStore;
    final creds = (await store.readCredentials())!;
    var unpaired = false;

    await tester.pumpWidget(MaterialApp(
      theme: buildSwissLedgerTheme(Brightness.light),
      home: HomeShell(
        credentials: creds,
        secureStore: store,
        syncRepository: repo,
        nowProvider: () => DateTime(2026, 11, 26, 12, 0),
        onUnpaired: () => unpaired = true,
      ),
    ));
    await _f16Settle(tester);

    expect(find.byType(NavigationBar), findsOneWidget);
    expect(find.byType(NavigationDestination), findsNWidgets(4));
    expect(find.text('Özet'), findsOneWidget);
    expect(find.text('Müşteriler'), findsOneWidget);
    expect(find.text('Detay & PDF'), findsOneWidget);
    expect(find.text('Yenilemeler'), findsOneWidget);
    expect(find.text('BU AYKİ PRİM ÜRETİMİ'), findsOneWidget);
    expect(fetchCount, equals(1));

    await tester.tap(find.text('Müşteriler'));
    await tester.pumpAndSettle();
    expect(find.byType(CustomersScreen), findsOneWidget);

    await tester.tap(find.text('Detay & PDF'));
    await tester.pumpAndSettle();
    expect(find.byType(CustomerDetailScreen), findsOneWidget);

    await tester.tap(find.text('Yenilemeler'));
    await tester.pumpAndSettle();
    expect(find.byType(RenewalsScreen), findsOneWidget);

    await tester.tap(find.text('Özet'));
    await tester.pumpAndSettle();
    expect(find.text('BU AYKİ PRİM ÜRETİMİ'), findsOneWidget);

    await tester.tap(find.byTooltip('Yenile / Eşitle'));
    await _f16Settle(tester);
    expect(fetchCount, equals(2));

    await tester.tap(find.byTooltip('Eşleştirmeyi Kaldır'));
    await tester.pumpAndSettle();
    expect(find.text('Kaldır'), findsOneWidget);
    await tester.tap(find.text('Kaldır'));
    await tester.pumpAndSettle();
    expect(unpaired, isTrue);
  }});
}}
"""
        fb.run_flutter_test_code(dart_test, fixture_data=fx)

    def test_summary_tab_kpi_calculations(self):
        fx = _build_f16_rich_fixture()
        pkg = fb.get_mobile_package_name()
        mat = fb.get_material_import()
        helpers = _f16_dart_mock_helpers(pkg)
        dart_test = f"""
import 'dart:convert';
import 'dart:io';
import '{mat}';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:{pkg}/screens/home_shell.dart';
import 'package:{pkg}/services/secure_store.dart';
import 'package:{pkg}/services/sync_repository.dart';
import 'package:{pkg}/services/turso_client.dart';
import 'package:{pkg}/theme/swiss_ledger_theme.dart';
{helpers}

void main() {{
  TestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('Summary tab displays monthly production, monthlyTarget, receivables, active customers, and FX', (tester) async {{
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final fx = jsonDecode(File(const String.fromEnvironment('KCM_E2E_FIXTURE')).readAsStringSync()) as Map<String, dynamic>;
    final repo = _f16MakeMockRepo(fx);
    final creds = (await repo.secureStore.readCredentials())!;

    await tester.pumpWidget(MaterialApp(
      theme: buildSwissLedgerTheme(Brightness.light),
      home: HomeShell(
        credentials: creds,
        secureStore: repo.secureStore,
        syncRepository: repo,
        nowProvider: () => DateTime(2026, 11, 26, 12, 0),
        onUnpaired: () {{}},
      ),
    ));
    await _f16Settle(tester);

    // Monthly production = 10.000 TRY (adjustment 99.999 excluded), target = 50.000 -> %20
    expect(find.text('₺ 10.000,00'), findsOneWidget);
    expect(find.textContaining('Hedef: ₺ 50.000,00'), findsOneWidget);
    expect(find.textContaining('%20 tamamlandı'), findsOneWidget);
    // Receivables: 3000 debt, 500 advance, 2500 net
    expect(find.text('₺ 3.000,00'), findsOneWidget);
    expect(find.textContaining('Avans: ₺ 500,00'), findsOneWidget);
    expect(find.textContaining('Net: ₺ 2.500,00'), findsOneWidget);
    // Active customers = 3 & FX strip
    expect(find.text('AKTİF MÜŞTERİ'), findsOneWidget);
    expect(find.text('3'), findsOneWidget);
    expect(find.text('TCMB USD'), findsOneWidget);
    // Urgent renewal badge counts
    expect(find.text('Geciken: 1'), findsOneWidget);
    expect(find.text('7G: 1'), findsOneWidget);
  }});
}}
"""
        fb.run_flutter_test_code(dart_test, fixture_data=fx)

    def test_customers_screen_turkish_search_and_badges(self):
        fx = _build_f16_rich_fixture()
        pkg = fb.get_mobile_package_name()
        mat = fb.get_material_import()
        helpers = _f16_dart_mock_helpers(pkg)
        dart_test = f"""
import 'dart:convert';
import 'dart:io';
import '{mat}';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:{pkg}/models/snapshot_models.dart';
import 'package:{pkg}/screens/customers_screen.dart';
import 'package:{pkg}/services/secure_store.dart';
import 'package:{pkg}/services/sync_repository.dart';
import 'package:{pkg}/services/turso_client.dart';
import 'package:{pkg}/theme/swiss_ledger_theme.dart';
{helpers}

void main() {{
  TestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('CustomersScreen filters by Turkish trLower search and debt badges (Borç/Avans/Kapalı)', (tester) async {{
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final fx = jsonDecode(File(const String.fromEnvironment('KCM_E2E_FIXTURE')).readAsStringSync()) as Map<String, dynamic>;
    final snap = SnapshotPayload.fromJson(Map<String, dynamic>.from(fx['snapshot'] as Map));
    final repo = _f16MakeMockRepo(fx);

    await tester.pumpWidget(MaterialApp(
      theme: buildSwissLedgerTheme(Brightness.light),
      home: Scaffold(
        body: CustomersScreen(
          snapshot: snap,
          syncRepository: repo,
        ),
      ),
    ));
    await tester.pumpAndSettle();

    expect(find.text('Çağrı ŞİMŞEK'), findsOneWidget);
    expect(find.text('İbrahim IŞIK'), findsOneWidget);
    expect(find.text('Zeynep KAYA'), findsOneWidget);
    expect(find.textContaining('Borç:'), findsOneWidget);
    expect(find.textContaining('Avans:'), findsAtLeastNWidgets(1));
    expect(find.textContaining('Kapalı'), findsAtLeastNWidgets(1));

    // Turkish lowercase search: 'ışık' matches 'IŞIK', 'İBRAHİM' matches 'İbrahim'
    await tester.enterText(find.byType(TextField), 'ışık');
    await tester.pumpAndSettle();
    expect(find.text('İbrahim IŞIK'), findsOneWidget);
    expect(find.text('Çağrı ŞİMŞEK'), findsNothing);
    expect(find.text('Zeynep KAYA'), findsNothing);

    await tester.enterText(find.byType(TextField), 'İBRAHİM');
    await tester.pumpAndSettle();
    expect(find.text('İbrahim IŞIK'), findsOneWidget);

    await tester.enterText(find.byType(TextField), 'çağrı');
    await tester.pumpAndSettle();
    expect(find.text('Çağrı ŞİMŞEK'), findsOneWidget);
    expect(find.text('İbrahim IŞIK'), findsNothing);

    await tester.enterText(find.byType(TextField), '');
    await tester.pumpAndSettle();

    await tester.tap(find.text('Borçlu'));
    await tester.pumpAndSettle();
    expect(find.text('Çağrı ŞİMŞEK'), findsOneWidget);
    expect(find.text('İbrahim IŞIK'), findsNothing);
    expect(find.text('Zeynep KAYA'), findsNothing);
  }});
}}
"""
        fb.run_flutter_test_code(dart_test, fixture_data=fx)

    def test_customer_detail_actions_and_installments(self):
        fx = _build_f16_rich_fixture()
        pkg = fb.get_mobile_package_name()
        mat = fb.get_material_import()
        helpers = _f16_dart_mock_helpers(pkg)
        dart_test = f"""
import 'dart:convert';
import 'dart:io';
import '{mat}';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:{pkg}/models/snapshot_models.dart';
import 'package:{pkg}/screens/customer_detail_screen.dart';
import 'package:{pkg}/services/secure_store.dart';
import 'package:{pkg}/services/sync_repository.dart';
import 'package:{pkg}/services/turso_client.dart';
import 'package:{pkg}/theme/swiss_ledger_theme.dart';
{helpers}

void main() {{
  TestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('CustomerDetailScreen launches Call (tel:), WhatsApp (wa.me), and shows formatted installments', (tester) async {{
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final fx = jsonDecode(File(const String.fromEnvironment('KCM_E2E_FIXTURE')).readAsStringSync()) as Map<String, dynamic>;
    final snap = SnapshotPayload.fromJson(Map<String, dynamic>.from(fx['snapshot'] as Map));
    final repo = _f16MakeMockRepo(fx);
    final launched = <Uri>[];

    await tester.pumpWidget(MaterialApp(
      theme: buildSwissLedgerTheme(Brightness.light),
      home: CustomerDetailScreen(
        snapshot: snap,
        syncRepository: repo,
        customer: snap.customers.first,
        nowProvider: () => DateTime(2026, 11, 26, 12, 0),
        urlLauncher: (Uri u) async {{
          launched.add(u);
          return true;
        }},
      ),
    ));
    await tester.pumpAndSettle();

    expect(find.text('₺ 10.000,00'), findsOneWidget);
    expect(find.text('Kalan: ₺ 3.000,00'), findsOneWidget);
    expect(find.text('TAKSİT PLANI (2)'), findsOneWidget);
    expect(find.textContaining('Taksit 1'), findsOneWidget);
    expect(find.textContaining('Taksit 2'), findsOneWidget);
    expect(find.text('Ödendi'), findsOneWidget);
    expect(find.text('Bekliyor'), findsOneWidget);

    await tester.tap(find.text('Ara'));
    await tester.pumpAndSettle();
    expect(launched.last.scheme, equals('tel'));
    expect(launched.last.path, equals('05321112233'));

    await tester.tap(find.text('WhatsApp'));
    await tester.pumpAndSettle();
    expect(find.text('WhatsApp Mesajı Hazırla'), findsOneWidget);
    await tester.tap(find.text('WhatsApp ile Gönder'));
    await tester.pumpAndSettle();
    expect(launched.last.scheme, equals('https'));
    expect(launched.last.host, equals('wa.me'));
    expect(launched.last.path, equals('/905321112233'));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test, fixture_data=fx)

    def test_customer_detail_pdf_list_opens_viewer(self):
        fx = _build_f16_rich_fixture()
        pkg = fb.get_mobile_package_name()
        mat = fb.get_material_import()
        helpers = _f16_dart_mock_helpers(pkg)
        dart_test = f"""
import 'dart:convert';
import 'dart:io';
import '{mat}';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:{pkg}/models/snapshot_models.dart';
import 'package:{pkg}/screens/customer_detail_screen.dart';
import 'package:{pkg}/screens/pdf_viewer_screen.dart';
import 'package:{pkg}/services/secure_store.dart';
import 'package:{pkg}/services/sync_repository.dart';
import 'package:{pkg}/services/turso_client.dart';
import 'package:{pkg}/theme/swiss_ledger_theme.dart';
{helpers}

void main() {{
  TestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('CustomerDetailScreen PDF list navigates to PdfViewerScreen with decrypted bytes', (tester) async {{
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final fx = jsonDecode(File(const String.fromEnvironment('KCM_E2E_FIXTURE')).readAsStringSync()) as Map<String, dynamic>;
    final snap = SnapshotPayload.fromJson(Map<String, dynamic>.from(fx['snapshot'] as Map));
    final repo = _f16MakeMockRepo(fx);
    String? openedSource;
    int? openedLen;

    await tester.pumpWidget(MaterialApp(
      theme: buildSwissLedgerTheme(Brightness.light),
      home: CustomerDetailScreen(
        snapshot: snap,
        syncRepository: repo,
        customer: snap.customers.first,
        nowProvider: () => DateTime(2026, 11, 26, 12, 0),
        pdfViewerBuilder: (_, bytes, sourceName, _) {{
          openedSource = sourceName;
          openedLen = bytes.length;
          return Text('VIEW:$sourceName');
        }},
      ),
    ));
    await tester.pumpAndSettle();

    await tester.tap(find.text("Kayıtlı PDF'ler (1)"));
    await tester.pumpAndSettle();
    expect(find.text('Kasko Poliçesi 2026'), findsOneWidget);

    await tester.tap(find.text('Kasko Poliçesi 2026'));
    await _f16Settle(tester);

    expect(find.byType(PdfViewerScreen), findsOneWidget);
    expect(openedSource, equals('kcm:1/kasko_2026.pdf'));
    expect(openedLen, equals(fx['pdf_len']));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test, fixture_data=fx)

    def test_renewals_screen_filters_and_external_pdfs(self):
        fx = _build_f16_rich_fixture()
        pkg = fb.get_mobile_package_name()
        mat = fb.get_material_import()
        helpers = _f16_dart_mock_helpers(pkg)
        dart_test = f"""
import 'dart:convert';
import 'dart:io';
import '{mat}';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:{pkg}/models/snapshot_models.dart';
import 'package:{pkg}/screens/pdf_viewer_screen.dart';
import 'package:{pkg}/screens/renewals_screen.dart';
import 'package:{pkg}/services/secure_store.dart';
import 'package:{pkg}/services/sync_repository.dart';
import 'package:{pkg}/services/turso_client.dart';
import 'package:{pkg}/theme/swiss_ledger_theme.dart';
{helpers}

void main() {{
  TestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('RenewalsScreen filters 15G/30G/60G/external and opens external policy PDF', (tester) async {{
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final fx = jsonDecode(File(const String.fromEnvironment('KCM_E2E_FIXTURE')).readAsStringSync()) as Map<String, dynamic>;
    final snap = SnapshotPayload.fromJson(Map<String, dynamic>.from(fx['snapshot'] as Map));
    final repo = _f16MakeMockRepo(fx);
    String? openedSource;

    await tester.pumpWidget(MaterialApp(
      theme: buildSwissLedgerTheme(Brightness.light),
      home: Scaffold(
        body: RenewalsScreen(
          snapshot: snap,
          syncRepository: repo,
          nowProvider: () => DateTime(2026, 11, 26, 12, 0),
          pdfViewerBuilder: (_, bytes, sourceName, _) {{
            openedSource = sourceName;
            return Text('VIEW:$sourceName');
          }},
        ),
      ),
    ));
    await tester.pumpAndSettle();

    // 15G includes +10d (Mehmet 15G) and +5d (Çağrı), excludes +22d (Selin 30G) and +45d (Ayşe/Zeynep)
    await tester.ensureVisible(find.text('15G'));
    await tester.tap(find.text('15G'));
    await tester.pumpAndSettle();
    expect(find.text('Mehmet 15G'), findsOneWidget);
    expect(find.text('Selin 30G'), findsNothing);
    expect(find.text('Zeynep KAYA'), findsNothing);

    // 30G includes Mehmet 15G & Selin 30G, excludes +45d (DASK) & +86d (Konut)
    await tester.ensureVisible(find.text('30G'));
    await tester.tap(find.text('30G'));
    await tester.pumpAndSettle();
    expect(find.text('Mehmet 15G'), findsOneWidget);
    expect(find.text('Selin 30G'), findsOneWidget);
    expect(find.text('DASK'), findsNothing);

    // 60G includes +45d (DASK), excludes +86d (Konut)
    await tester.ensureVisible(find.text('60G'));
    await tester.tap(find.text('60G'));
    await tester.pumpAndSettle();
    expect(find.textContaining('DASK'), findsAtLeastNWidgets(1));
    expect(find.textContaining('Konut Sigortası'), findsNothing);

    // External filter + open PDF
    await tester.ensureVisible(find.text('Dış Poliçeler'));
    await tester.tap(find.text('Dış Poliçeler'));
    await tester.pumpAndSettle();
    expect(find.text('Mehmet 15G'), findsOneWidget);
    expect(find.text('İbrahim IŞIK'), findsNothing);

    await tester.tap(find.text('PDF Aç'));
    await _f16Settle(tester);
    expect(find.byType(PdfViewerScreen), findsOneWidget);
    expect(openedSource, equals('kcm:external/ext_201.pdf'));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test, fixture_data=fx)


# ---------------------------------------------------------------------------
# F17 — In-Memory PDF Viewer, WhatsApp Share & Save (6 Tier 1 tests)
# ---------------------------------------------------------------------------
class TestTier1F17PdfViewerShareSave(unittest.TestCase):
    def test_pdf_viewer_in_memory_pdfrx_data_load(self):
        src = fb.read_mobile_file("lib/screens/pdf_viewer_screen.dart")
        uses_pdfrx = "PdfViewer.data" in src and "sourceName" in src
        uses_syncfusion = "SfPdfViewer.memory" in src and "syncfusion_flutter_pdfviewer" in src
        self.assertTrue(
            uses_pdfrx or uses_syncfusion,
            "pdf_viewer_screen.dart must use in-memory PdfViewer.data (with sourceName) or SfPdfViewer.memory",
        )
        self.assertNotIn("PdfViewer.file", src)
        self.assertNotIn("SfPdfViewer.file", src)
        self.assertNotIn("getApplicationDocumentsDirectory", src)

        fx = _build_f16_rich_fixture()
        pkg = fb.get_mobile_package_name()
        mat = fb.get_material_import()
        helpers = _f16_dart_mock_helpers(pkg)
        dart_test = f"""
import 'dart:convert';
import 'dart:io';
import '{mat}';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:{pkg}/screens/pdf_viewer_screen.dart';
import 'package:{pkg}/services/secure_store.dart';
import 'package:{pkg}/services/sync_repository.dart';
import 'package:{pkg}/services/turso_client.dart';
import 'package:{pkg}/theme/swiss_ledger_theme.dart';
{helpers}

void main() {{
  TestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('PdfViewerScreen loads decrypted PDF bytes in memory', (tester) async {{
    final fx = jsonDecode(File(const String.fromEnvironment('KCM_E2E_FIXTURE')).readAsStringSync()) as Map<String, dynamic>;
    final repo = _f16MakeMockRepo(fx);
    final tmpDir = Directory('${{Directory.current.path}}${{Platform.pathSeparator}}e2e_f17_view_tmp')
      ..createSync(recursive: true);
    addTearDown(() {{
      if (tmpDir.existsSync()) tmpDir.deleteSync(recursive: true);
    }});

    String? renderedSource;
    int? renderedLen;
    await tester.pumpWidget(MaterialApp(
      theme: buildSwissLedgerTheme(Brightness.light),
      home: PdfViewerScreen(
        relPath: '1/kasko_2026.pdf',
        title: 'Kasko Poliçesi',
        fileName: 'kasko_2026.pdf',
        syncRepository: repo,
        tempDirProvider: () async => tmpDir,
        viewerBuilder: (_, bytes, sourceName, _) {{
          renderedSource = sourceName;
          renderedLen = bytes.length;
          return Text('IN_MEM:$sourceName');
        }},
      ),
    ));
    await _f16Settle(tester);

    expect(renderedSource, equals('kcm:1/kasko_2026.pdf'));
    expect(renderedLen, equals(fx['pdf_len']));
    expect(tmpDir.listSync(recursive: true), isEmpty);
  }});
}}
"""
        fb.run_flutter_test_code(dart_test, fixture_data=fx)

    def test_pdf_download_verifies_sha256_against_meta(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        pdf_bytes = make_pdf_bytes(4096)
        rel_path = "cust_1/test_policy.pdf"
        repo_adapter = fb.build_dart_sync_repo_adapter()

        with MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            _seed_pdf_in_mock(srv, rel_path, pdf_bytes, key)
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{repo_adapter}

void main() {{
  test('downloads and verifies PDF sha256 against meta', () async {{
    final bytes = await e2eFetchPdfBytes('{srv.base_url}', 'ro', '{key}', '{rel_path}');
    expect(bytes.length, equals({len(pdf_bytes)}));
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    def test_pdf_multi_chunk_512kb_reassembly_exact(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        pdf_bytes = make_pdf_bytes(1_200_000)  # 3 chunks: 524288 + 524288 + 151424
        expected_sha = hashlib.sha256(pdf_bytes).hexdigest()
        rel_path = "cust_99/large_kasko.pdf"
        repo_adapter = fb.build_dart_sync_repo_adapter()
        crypto_adapter = fb.build_dart_crypto_adapter()

        with MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            _seed_pdf_in_mock(srv, rel_path, pdf_bytes, key)
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{crypto_adapter}
{repo_adapter.replace("import 'package:" + fb.get_mobile_package_name() + "/services/crypto_service.dart';", "")}

void main() {{
  test('reassembles 3-chunk 1.2MB PDF byte-for-byte', () async {{
    final bytes = await e2eFetchPdfBytes('{srv.base_url}', 'ro', '{key}', '{rel_path}');
    expect(bytes.length, equals({len(pdf_bytes)}));
    expect(e2eSha256Hex(bytes), equals('{expected_sha}'));
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    def test_pdf_whatsapp_share_uses_share_plus_v13(self):
        src = fb.read_mobile_file("lib/screens/pdf_viewer_screen.dart")
        self.assertIn("SharePlus.instance.share", src)
        self.assertIn("ShareParams", src)
        self.assertIn("XFile", src)

    def test_pdf_whatsapp_share_deletes_temp_file(self):
        src = fb.read_mobile_file("lib/screens/pdf_viewer_screen.dart")
        self.assertIn("finally", src)
        self.assertRegex(src, r"\.delete\(")
        self.assertIn("getTemporaryDirectory", src)

    def test_pdf_save_to_device_uses_file_saver(self):
        src = fb.read_mobile_file("lib/screens/pdf_viewer_screen.dart")
        self.assertIn("FileSaver.instance.saveAs", src)
        self.assertIn("MimeType.pdf", src)


# ---------------------------------------------------------------------------
# F18 — Mobile Tests, Static Check & Release APK (6 Tier 1 tests)
# ---------------------------------------------------------------------------
class TestTier1F18MobileChecksAndApk(unittest.TestCase):
    def test_flutter_analyze_zero_errors(self):
        proc = fb.run_mobile_flutter_command(["analyze", "--no-pub"], timeout=180)
        self.assertEqual(proc.returncode, 0, f"flutter analyze failed:\n{proc.stdout}\n{proc.stderr}")

    def test_mobile_crypto_interop_test_passes(self):
        proc = fb.run_mobile_flutter_command(
            ["test", "--no-pub", "test/crypto_interop_test.dart"], timeout=180
        )
        self.assertEqual(proc.returncode, 0, f"crypto_interop_test.dart failed:\n{proc.stdout}\n{proc.stderr}")

    def test_mobile_full_flutter_test_suite_passes(self):
        proc = fb.run_mobile_flutter_command(["test", "--no-pub"], timeout=240)
        self.assertEqual(proc.returncode, 0, f"mobile flutter test failed:\n{proc.stdout}\n{proc.stderr}")

    def test_release_apk_exists_and_valid_zip(self):
        info = fb.inspect_apk()
        self.assertIsNone(info["bad_zip_entry"], f"Corrupt ZIP entry in APK: {info['bad_zip_entry']}")

    def test_release_apk_contains_flutter_and_pdfium_libs(self):
        info = fb.inspect_apk()
        names = set(info["namelist"])
        self.assertIn("AndroidManifest.xml", names)
        self.assertTrue(any(n.startswith("classes") and n.endswith(".dex") for n in names))
        self.assertTrue(info["flutter_assets"], "APK missing assets/flutter_assets/")
        libs_basenames = {os.path.basename(n) for n in info["native_libs"]}
        self.assertIn("libflutter.so", libs_basenames)
        self.assertIn("libapp.so", libs_basenames)
        if "pdfrx" in (fb.parse_pubspec().get("dependencies") or {}):
            self.assertIn("libpdfium.so", libs_basenames, "pdfrx APK must bundle libpdfium.so")

    def test_release_apk_compiled_manifest_security(self):
        info = fb.inspect_apk()
        xmltree = info["manifest_xmltree"]
        self.assertTrue(xmltree, "aapt2 dump xmltree produced empty output")
        self.assertIn("android.permission.INTERNET", xmltree)
        self.assertIn("android.permission.USE_BIOMETRIC", xmltree)
        self.assertIn("android.permission.CAMERA", xmltree)
        self.assertRegex(xmltree, r"usesCleartextTraffic[^=]*=(?:\([^)]*\)\s*0x0|false\b)")
        self.assertRegex(xmltree, r"allowBackup[^=]*=(?:\([^)]*\)\s*0x0|false\b)")
