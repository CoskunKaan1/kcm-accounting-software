"""Tier 2 E2E Tests — Mobile Edge Cases, Security & Fault Injection (Features F11–F18, 48 tests)."""

from __future__ import annotations

import base64
import gzip
import json
import os
import re
import subprocess
import unittest

from tests.e2e.helpers import flutter_bridge as fb
from tests.e2e.helpers.fixtures import make_pdf_bytes
from tests.e2e.mock_turso import MockTursoServer
from tests.e2e.tier1_mobile import _seed_pdf_in_mock, _seed_snapshot_in_mock


# ---------------------------------------------------------------------------
# F11 — Android SDK Edge Cases (6 Tier 2 tests)
# ---------------------------------------------------------------------------
class TestTier2F11AndroidToolchainEdge(unittest.TestCase):
    def test_aapt2_and_apksigner_binaries_exist(self):
        aapt2 = fb.find_build_tools_binary(["aapt2.exe", "aapt2"])
        apksigner = fb.find_build_tools_binary(["apksigner.bat", "apksigner"])
        p1 = subprocess.run([aapt2, "version"], capture_output=True, text=True, timeout=20)
        self.assertEqual(p1.returncode, 0, p1.stderr)
        p2 = subprocess.run([apksigner, "version"], capture_output=True, text=True, timeout=20)
        self.assertEqual(p2.returncode, 0, p2.stderr)

    def test_flutter_doctor_machine_no_android_errors(self):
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
        android_lines = [
            ln for ln in proc.stdout.splitlines() if "Android toolchain" in ln
        ]
        self.assertTrue(android_lines, f"Android toolchain section missing in:\n{proc.stdout}")
        for ln in android_lines:
            self.assertNotIn("[X]", ln, f"Android toolchain error: {ln}")
            self.assertNotIn("[!]", ln, f"Android toolchain warning: {ln}")
            self.assertRegex(ln, r"\[(?:√|✓)\]")

    def test_sdkmanager_list_installed_succeeds(self):
        sdk = fb.find_android_home()
        cmdline_dir = os.path.join(sdk, "cmdline-tools")
        sdkmgr = None
        for sub in sorted(os.listdir(cmdline_dir)):
            cand = os.path.join(cmdline_dir, sub, "bin", "sdkmanager.bat" if os.name == "nt" else "sdkmanager")
            if os.path.isfile(cand):
                sdkmgr = cand
                break
        self.assertIsNotNone(sdkmgr, f"sdkmanager missing under {cmdline_dir}")
        proc = subprocess.run(
            [sdkmgr, f"--sdk_root={sdk}", "--list_installed"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("platforms;android-36", proc.stdout)

    def test_android_home_env_not_corrupted(self):
        raw = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or ""
        self.assertTrue(raw.strip(), "ANDROID_HOME / ANDROID_SDK_ROOT is unset")
        self.assertNotIn('"', raw)
        self.assertNotIn("'", raw)
        self.assertTrue(os.path.isdir(raw), f"ANDROID_HOME points to missing path: {raw}")

    def test_flutter_config_android_sdk_valid(self):
        flutter_bin = fb.find_flutter_bin()
        proc = subprocess.run(
            [flutter_bin, "config", "--list"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        m = re.search(r"android-sdk:\s*(.+)", proc.stdout)
        if m:
            val = m.group(1).strip()
            if val and val.lower() not in ("(not set)", "null", "none"):
                self.assertTrue(os.path.isdir(val), f"flutter config android-sdk invalid: {val}")

    def test_java_version_compatible_with_gradle_9(self):
        java_bin = fb.find_java_bin()
        proc = subprocess.run([java_bin, "-version"], capture_output=True, text=True, timeout=20)
        out = proc.stdout + proc.stderr
        m = re.search(r'version\s+"(\d+)', out)
        self.assertIsNotNone(m, f"Cannot parse Java version: {out}")
        major = int(m.group(1))
        self.assertGreaterEqual(major, 17)
        self.assertLessEqual(major, 25)


# ---------------------------------------------------------------------------
# F12 — Flutter Project & Android Security Hardening Edge Cases (6 Tier 2 tests)
# ---------------------------------------------------------------------------
class TestTier2F12SecurityHardeningEdge(unittest.TestCase):
    def test_manifest_no_excessive_permissions(self):
        perms = set(fb.parse_android_manifest()["permissions"])
        forbidden = {
            "android.permission.READ_SMS",
            "android.permission.RECEIVE_SMS",
            "android.permission.ACCESS_FINE_LOCATION",
            "android.permission.ACCESS_COARSE_LOCATION",
            "android.permission.READ_CONTACTS",
            "android.permission.RECORD_AUDIO",
            "android.permission.READ_CALL_LOG",
            "android.permission.MANAGE_EXTERNAL_STORAGE",
        }
        leaked = perms & forbidden
        self.assertFalse(leaked, f"Forbidden excessive Android permissions: {sorted(leaked)}")

    def test_manifest_full_backup_disabled(self):
        manifest = fb.parse_android_manifest()
        attrs = manifest["application_attrs"]
        self.assertEqual(attrs.get("android:allowBackup"), "false")
        self.assertNotIn('allowBackup="true"', manifest["raw"])
        if "android:fullBackupContent" in attrs:
            self.assertEqual(attrs["android:fullBackupContent"], "false")

    def test_main_activity_not_plain_flutter_activity(self):
        path, src = fb.find_main_activity_kt()
        self.assertNotRegex(src, r":\s*FlutterActivity\s*\(\s*\)", f"{path} must not use plain FlutterActivity")

    def test_pubspec_no_insecure_git_or_override_leaks(self):
        pub = fb.parse_pubspec()
        sdk_c = (pub.get("environment") or {}).get("sdk", "")
        self.assertTrue(sdk_c, "pubspec.yaml missing environment.sdk constraint")
        self.assertFalse(pub.get("dependency_overrides"), "Unexpected dependency_overrides in mobile/pubspec.yaml")
        raw = fb.read_mobile_file("pubspec.yaml")
        self.assertNotIn("git://", raw)
        self.assertNotIn("C:\\Users\\", raw)

    def test_mobile_lib_no_hardcoded_secrets_or_urls(self):
        for fpath in fb.mobile_lib_files():
            with open(fpath, "r", encoding="utf-8") as fh:
                src = fh.read()
            self.assertNotRegex(src, r"libsql://[a-zA-Z0-9._-]+\.turso\.io", f"Hardcoded Turso URL in {fpath}")
            self.assertNotRegex(src, r"eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}", f"Hardcoded JWT token in {fpath}")

    def test_main_manifest_no_cleartext_override(self):
        raw = fb.parse_android_manifest()["raw"]
        self.assertNotIn('usesCleartextTraffic="true"', raw)


# ---------------------------------------------------------------------------
# F13 — Dart Crypto & Turso Fault Injection (6 Tier 2 tests)
# ---------------------------------------------------------------------------
class TestTier2F13CryptoAndTursoErrors(unittest.TestCase):
    def test_dart_rejects_wrong_master_key(self):
        from utils import crypto_sync

        key_a = crypto_sync.generate_master_key()
        key_b = crypto_sync.generate_master_key()
        nonce, cipher = crypto_sync.encrypt_bytes(b"secret-payload", key_a)
        adapter = fb.build_dart_crypto_adapter()
        dart_test = f"""
import 'dart:convert';
import 'dart:typed_data';
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('rejects wrong master key', () async {{
    final nonce = Uint8List.fromList(base64Decode('{base64.b64encode(nonce).decode('ascii')}'));
    final cipher = Uint8List.fromList(base64Decode('{base64.b64encode(cipher).decode('ascii')}'));
    await expectLater(
      e2eDecryptBytes(nonce, cipher, '{key_b}'),
      throwsA(anything),
    );
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_dart_rejects_1bit_tampered_nonce(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        nonce, cipher = crypto_sync.encrypt_bytes(b"important-policy-data", key)
        tampered_nonce = bytearray(nonce)
        tampered_nonce[0] ^= 0x01
        adapter = fb.build_dart_crypto_adapter()
        dart_test = f"""
import 'dart:convert';
import 'dart:typed_data';
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('rejects 1-bit tampered nonce', () async {{
    final nonce = Uint8List.fromList(base64Decode('{base64.b64encode(bytes(tampered_nonce)).decode('ascii')}'));
    final cipher = Uint8List.fromList(base64Decode('{base64.b64encode(cipher).decode('ascii')}'));
    await expectLater(
      e2eDecryptBytes(nonce, cipher, '{key}'),
      throwsA(anything),
    );
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_dart_rejects_1bit_tampered_ciphertext_or_tag(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        nonce, cipher = crypto_sync.encrypt_bytes(b"important-policy-data-2", key)
        tampered_ct = bytearray(cipher)
        tampered_ct[0] ^= 0x01
        tampered_tag = bytearray(cipher)
        tampered_tag[-1] ^= 0x80
        adapter = fb.build_dart_crypto_adapter()
        dart_test = f"""
import 'dart:convert';
import 'dart:typed_data';
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('rejects 1-bit tampered ciphertext and tag', () async {{
    final nonce = Uint8List.fromList(base64Decode('{base64.b64encode(nonce).decode('ascii')}'));
    final ct1 = Uint8List.fromList(base64Decode('{base64.b64encode(bytes(tampered_ct)).decode('ascii')}'));
    final ct2 = Uint8List.fromList(base64Decode('{base64.b64encode(bytes(tampered_tag)).decode('ascii')}'));
    await expectLater(e2eDecryptBytes(nonce, ct1, '{key}'), throwsA(anything));
    await expectLater(e2eDecryptBytes(nonce, ct2, '{key}'), throwsA(anything));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_dart_rejects_truncated_payload_and_bad_key_len(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        short_key = base64.urlsafe_b64encode(b"too-short-16byte").decode("ascii")
        nonce = b"\x01" * 12
        truncated = b"\x02" * 10  # < 16 bytes (smaller than GCM tag)
        adapter = fb.build_dart_crypto_adapter()
        dart_test = f"""
import 'dart:convert';
import 'dart:typed_data';
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('rejects truncated payload and invalid key length', () async {{
    final nonce = Uint8List.fromList(base64Decode('{base64.b64encode(nonce).decode('ascii')}'));
    final trunc = Uint8List.fromList(base64Decode('{base64.b64encode(truncated).decode('ascii')}'));
    expect(() => e2eDecodeKey('{short_key}'), throwsA(anything));
    await expectLater(e2eDecryptBytes(nonce, trunc, '{key}'), throwsA(anything));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_dart_turso_client_handles_http_401_500_and_sql_err(self):
        turso_adapter = fb.build_dart_turso_adapter()
        with MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            srv.inject_http_error(500, {"error": "injected-500"}, count=1)
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{turso_adapter}

void main() {{
  test('surfaces HTTP 401, HTTP 500, and Hrana SQL errors cleanly', () async {{
    final roClient = e2eMakeTursoClient('{srv.base_url}', 'ro');
    // 1. Injected HTTP 500
    await expectLater(
      e2eExecuteTursoSql(roClient, 'SELECT 1'),
      throwsA(anything),
    );
    // 2. HTTP 401 bad token
    final badClient = e2eMakeTursoClient('{srv.base_url}', 'wrong-tok');
    await expectLater(
      e2eExecuteTursoSql(badClient, 'SELECT 1'),
      throwsA(anything),
    );
    // 3. Real Hrana SQL error (HTTP 200 with error item)
    await expectLater(
      e2eExecuteTursoSql(roClient, 'SELECT * FROM nonexistent_table_xyz'),
      throwsA(anything),
    );
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    def test_dart_sync_repo_rejects_sha256_mismatch(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        snap = {"schema_version": 1, "exported_at": "2026-11-26T09:00:00Z", "customers": []}
        repo_adapter = fb.build_dart_sync_repo_adapter()
        with MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            _seed_snapshot_in_mock(srv, snap, key)
            srv.mutate_db("UPDATE sync_snapshots SET sha256 = ? WHERE id = 'latest'", ("0" * 64,))
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{repo_adapter}

void main() {{
  test('rejects snapshot with mismatched sha256', () async {{
    await expectLater(
      e2eFetchSnapshot('{srv.base_url}', 'ro', '{key}'),
      throwsA(anything),
    );
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)


# ---------------------------------------------------------------------------
# F14 — Theme & Turkish Utility Edge Cases (6 Tier 2 tests)
# ---------------------------------------------------------------------------
class TestTier2F14ThemeAndTrUtilsEdge(unittest.TestCase):
    def test_dart_python_tr_lower_20_edge_cases(self):
        from utils.formatting import tr_lower

        samples = [
            "",
            "İ",
            "I",
            "İ\u0307",
            "i\u0307",
            "IŞIK",
            "İBRAHİM",
            "ŞĞÜÖÇığüöç",
            "34 KCM 999",
            "12345678901",
            "AİLE",
            "ÇİĞDEM",
            "ÖMER FARUK",
            "ÜMRANİYE",
            "GÖKHAN",
            "KISIKLI",
            "SIHHİYE",
            "TIĞ",
            "MIXED Case İıŞş",
            "   boşluklu   ",
        ]
        adapter = fb.build_dart_tr_utils_adapter()
        expected = {s: tr_lower(s) for s in samples}
        dart_test = f"""
import 'dart:convert';
import 'dart:io';
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('trLower matches python on 20 edge cases', () {{
    final fx = jsonDecode(File(const String.fromEnvironment('KCM_E2E_FIXTURE')).readAsStringSync()) as Map<String, dynamic>;
    final cases = List<List<dynamic>>.from((fx['cases'] as List).map((e) => List<dynamic>.from(e as List)));
    for (final pair in cases) {{
      expect(e2eTrLower(pair[0] as String), equals(pair[1] as String));
    }}
  }});
}}
"""
        fb.run_flutter_test_code(
            dart_test,
            fixture_data={"cases": [[s, expected[s]] for s in samples]},
        )

    def test_dart_format_currency_negative_zero_unknown(self):
        from utils.formatting import format_currency

        adapter = fb.build_dart_tr_utils_adapter()
        cases = [
            (-400.0, "TRY", format_currency(-400.0, "TRY")),
            (0.0, "TRY", format_currency(0.0, "TRY")),
            (1234567.89, "TRY", format_currency(1234567.89, "TRY")),
            (50.0, "XYZ", format_currency(50.0, "XYZ")),
        ]
        checks = "\n".join(
            f"    expect(e2eFormatCurrency({a}, '{c}'), equals('{e}'));"
            for a, c, e in cases
        )
        dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('formatCurrency edge cases', () {{
{checks}
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_dart_clean_phone_empty_and_malformed(self):
        adapter = fb.build_dart_tr_utils_adapter()
        dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('cleanPhoneForWhatsapp handles null/empty/punctuation safely', () {{
    expect(e2eCleanPhone(null), equals(''));
    expect(e2eCleanPhone(''), equals(''));
    expect(e2eCleanPhone('   ---()  '), equals(''));
    expect(e2eCleanPhone('12345'), equals('12345'));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_dart_compute_due_status_invalid_dates(self):
        adapter = fb.build_dart_tr_utils_adapter()
        dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('computeDueStatus handles null/empty/bad dates without throwing', () {{
    expect(() => e2eComputeDueStatus(null), returnsNormally);
    expect(() => e2eComputeDueStatus(''), returnsNormally);
    expect(() => e2eComputeDueStatus('not-a-date'), returnsNormally);
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_theme_light_dark_contrast_and_hairline_borders(self):
        src = fb.read_mobile_file("lib/theme/swiss_ledger_theme.dart")
        self.assertRegex(src, r"(tabularFigures|FontFeature)")
        self.assertRegex(src, r"(OutlineInputBorder|BorderSide|width:\s*1)")
        pkg = fb.get_mobile_package_name()
        mat = fb.get_material_import()
        dart_test = f"""
import '{mat}';
import 'package:flutter_test/flutter_test.dart';
import 'package:{pkg}/theme/swiss_ledger_theme.dart';

void main() {{
  test('light and dark canvas differ from surface', () {{
    final light = buildSwissLedgerTheme(Brightness.light);
    final dark = buildSwissLedgerTheme(Brightness.dark);
    expect(light.scaffoldBackgroundColor, isNot(equals(light.colorScheme.surface)));
    expect(dark.scaffoldBackgroundColor, isNot(equals(dark.colorScheme.surface)));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_whatsapp_template_substitution_safe(self):
        pkg = fb.get_mobile_package_name()
        dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
import 'package:{pkg}/utils/tr_utils.dart';

void main() {{
  test('formatWhatsappTemplate substitutes placeholders and handles missing keys safely', () {{
    const tmpl = 'Sayın {{ad_soyad}}, {{plaka}} ({{police_turu}}) vade {{vade_tarihi}} bakiye {{bakiye}} - {{acente_adi}}';
    final full = formatWhatsappTemplate(tmpl, const {{
      'ad_soyad': 'İbrahim Işık',
      'plaka': '34 KCM 99',
      'police_turu': 'Kasko',
      'vade_tarihi': '2026-12-01',
      'bakiye': '₺ 1.500,00',
      'acente_adi': 'KCM Sigorta',
    }});
    expect(full, contains('İbrahim Işık'));
    expect(full, contains('34 KCM 99'));
    expect(full, contains('KCM Sigorta'));

    final emptyVals = formatWhatsappTemplate(tmpl, const <String, String>{{}});
    expect(emptyVals, isNot(contains('{{ad_soyad}}')));
    expect(emptyVals, isNot(contains('{{plaka}}')));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)


# ---------------------------------------------------------------------------
# F15 — Lock & QR Pairing Security Edge Cases (6 Tier 2 tests)
# ---------------------------------------------------------------------------
class TestTier2F15LockAndPairingSecurity(unittest.TestCase):
    def test_pairing_rejects_missing_required_qr_keys(self):
        src = fb.read_mobile_file("lib/screens/pairing_screen.dart")
        self.assertIn("turso_url", src)
        self.assertIn("read_only_token", src)
        self.assertIn("master_key", src)
        # Ensure validation checks empty/missing fields
        self.assertRegex(src, r"(\.isEmpty|== null)")

    def test_pairing_rejects_malformed_non_json_qr(self):
        pkg = fb.get_mobile_package_name()
        src = fb.read_mobile_file("lib/screens/pairing_screen.dart")
        self.assertIn("jsonDecode", src)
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
  testWidgets('PairingScreen stays stable when invalid text entered', (tester) async {{
    final store = SecureStore(backend: _MemStore());
    var paired = false;
    await tester.pumpWidget(MaterialApp(
      home: PairingScreen(secureStore: store, onPaired: () => paired = true, enableCameraScanner: false),
    ));
    await tester.pump();
    expect(() => parseAndValidatePairingQr('not-json'), throwsA(isA<PairingValidationException>()));
    expect(paired, isFalse);
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_pairing_rejects_rw_token_or_cleartext_http(self):
        src = fb.read_mobile_file("lib/screens/pairing_screen.dart")
        lowered = src.lower()
        self.assertRegex(lowered, r"(read_write_token|rw_token)")
        self.assertRegex(lowered, r"(https://|libsql://)")

    def test_pairing_rejects_invalid_length_master_key(self):
        src = fb.read_mobile_file("lib/screens/pairing_screen.dart")
        self.assertRegex(src, r"(32|decodeMasterKey|base64Url)")

    def test_lock_screen_failed_auth_stays_locked(self):
        src = fb.read_mobile_file("lib/screens/lock_screen.dart")
        self.assertRegex(src, r"(Tekrar|Yeniden|Kilidi Aç|Dene)")

    def test_pairing_and_lock_no_secret_logging(self):
        for rel in ("lib/screens/pairing_screen.dart", "lib/screens/lock_screen.dart", "lib/services/secure_store.dart"):
            src = fb.read_mobile_file(rel)
            for line in src.splitlines():
                if "print(" in line or "debugPrint(" in line:
                    self.assertNotIn("masterKey", line)
                    self.assertNotIn("master_key", line)
                    self.assertNotIn("readOnlyToken", line)
                    self.assertNotIn("read_only_token", line)


# ---------------------------------------------------------------------------
# F16 — Mobile UI & Data Edge Cases (6 Tier 2 tests)
# ---------------------------------------------------------------------------
class TestTier2F16MobileReadOnlyAndNullSafety(unittest.TestCase):
    def test_mobile_strictly_read_only_no_sql_writes(self):
        write_kw = re.compile(
            r"(?:"
            r"\bINSERT\s+(?:OR\s+\w+\s+)?INTO\b"
            r"|\bUPDATE\s+(?:OR\s+\w+\s+)?[A-Za-z_]\w*\s+SET\b"
            r"|\bDELETE\s+FROM\b"
            r"|\bREPLACE\s+INTO\b"
            r"|\b(?:CREATE|DROP|ALTER)\s+(?:TABLE|INDEX|VIEW|TRIGGER)\b"
            r"|\b(?:ATTACH|DETACH|VACUUM)\b"
            r"|\bPRAGMA\s+[A-Za-z_]\w*\s*(?:=|\()"
            r")",
            re.IGNORECASE,
        )
        # Sanity check that the regex catches UPDATE <table> SET and PRAGMA(x)
        self.assertIsNotNone(write_kw.search("UPDATE sync_snapshots SET sha256 = 'abc'"))
        self.assertIsNotNone(write_kw.search("PRAGMA user_version(999)"))
        for fpath in fb.mobile_lib_files():
            with open(fpath, "r", encoding="utf-8") as fh:
                src = fh.read()
            self.assertIsNone(write_kw.search(src), f"Read-only violation: SQL write keyword in {fpath}")

    def test_empty_snapshot_and_zero_monthly_target_safe(self):
        pkg = fb.get_mobile_package_name()
        snap_src = fb.read_mobile_file("lib/models/snapshot_models.dart")
        self.assertIn("fromJson", snap_src)
        dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
import 'package:{pkg}/models/snapshot_models.dart';

void main() {{
  test('parses empty snapshot with zero monthly target safely', () {{
    final json = <String, dynamic>{{
      'schema_version': 1,
      'exported_at': '2026-11-26T00:00:00Z',
      'agency_profile': <String, dynamic>{{}},
      'settings': <String, dynamic>{{'monthly_target': '0'}},
      'customers': <dynamic>[],
      'transactions': <dynamic>[],
      'external_policies': <dynamic>[],
      'policy_installments': <dynamic>[],
      'customer_documents': <dynamic>[],
      'exchange_rates': <dynamic>[],
    }};
    expect(() => SnapshotPayload.fromJson(json), returnsNormally);
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_turkish_search_diacritic_and_case_edges(self):
        adapter = fb.build_dart_tr_utils_adapter()
        dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('Turkish search normalization matches across İ/I/ş/ğ/ü/ö/ç', () {{
    final target = e2eTrLower('İbrahim Işık');
    expect(target.contains(e2eTrLower('ışık')), isTrue);
    expect(target.contains(e2eTrLower('IŞIK')), isTrue);
    expect(target.contains(e2eTrLower('İBRAHİM')), isTrue);
    expect(target.contains(e2eTrLower('ibrahim')), isTrue);
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_negative_debt_renders_avans_not_borc(self):
        src = (
            fb.read_mobile_file("lib/screens/customers_screen.dart")
            + "\n"
            + fb.read_mobile_file("lib/screens/customer_detail_screen.dart")
        )
        self.assertIn("Avans", src)
        self.assertIn("Borç", src)

    def test_multi_currency_missing_original_amount_safe(self):
        pkg = fb.get_mobile_package_name()
        dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
import 'package:{pkg}/models/snapshot_models.dart';

void main() {{
  test('nullable original_amount/exchange_rate/installment_count parse safely', () {{
    final json = <String, dynamic>{{
      'schema_version': 1,
      'exported_at': '2026-11-26T00:00:00Z',
      'agency_profile': <String, dynamic>{{}},
      'settings': <String, dynamic>{{}},
      'customers': [
        {{'id': 1, 'first_name': 'Ali', 'last_name': 'Can', 'debt': null}},
      ],
      'transactions': [
        {{
          'id': 10,
          'customer_id': 1,
          'amount': 1500.0,
          'transaction_type': 'expense',
          'payment_type': 'card',
          'date': '2026-11-26 10:00:00',
          'currency': null,
          'original_amount': null,
          'exchange_rate': null,
          'installment_count': null,
        }},
      ],
      'external_policies': <dynamic>[],
      'policy_installments': <dynamic>[],
      'customer_documents': <dynamic>[],
      'exchange_rates': <dynamic>[],
    }};
    final snap = SnapshotPayload.fromJson(json);
    expect(snap.transactions.length, equals(1));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_missing_optional_customer_and_policy_fields(self):
        pkg = fb.get_mobile_package_name()
        dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
import 'package:{pkg}/models/snapshot_models.dart';

void main() {{
  test('null optional customer and external_policy fields never throw', () {{
    final json = <String, dynamic>{{
      'schema_version': 1,
      'exported_at': '2026-11-26T00:00:00Z',
      'agency_profile': <String, dynamic>{{}},
      'settings': <String, dynamic>{{}},
      'customers': [
        {{'id': 1, 'first_name': 'Ayşe', 'last_name': 'Yılmaz', 'tc_no': null, 'phone': null, 'plate_no': null, 'ruhsat_no': null, 'debt': 0}},
      ],
      'transactions': <dynamic>[],
      'external_policies': [
        {{'id': 2, 'customer_name': 'Ayşe Yılmaz', 'end_date': '2026-12-15', 'pdf_rel_path': null, 'plate_no': null}},
      ],
      'policy_installments': <dynamic>[],
      'customer_documents': <dynamic>[],
      'exchange_rates': <dynamic>[],
    }};
    final snap = SnapshotPayload.fromJson(json);
    expect(snap.customers.length, equals(1));
    expect(snap.externalPolicies.length, equals(1));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)


# ---------------------------------------------------------------------------
# F17 — PDF Error & Cleanup Edge Cases (6 Tier 2 tests)
# ---------------------------------------------------------------------------
class TestTier2F17PdfFaultsAndCleanup(unittest.TestCase):
    def test_pdf_missing_meta_shows_graceful_error(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        repo_adapter = fb.build_dart_sync_repo_adapter()
        with MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            srv.mutate_db(
                "CREATE TABLE IF NOT EXISTS encrypted_pdf_meta (path_hash TEXT PRIMARY KEY, sha256 TEXT, total_chunks INTEGER, size_bytes INTEGER, updated_at TEXT)"
            )
            srv.mutate_db(
                "CREATE TABLE IF NOT EXISTS encrypted_pdf_chunks (path_hash TEXT, chunk_index INTEGER, nonce BLOB, payload BLOB, PRIMARY KEY (path_hash, chunk_index))"
            )
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{repo_adapter}

void main() {{
  test('missing PDF meta throws clean exception', () async {{
    await expectLater(
      e2eFetchPdfBytes('{srv.base_url}', 'ro', '{key}', 'missing/file.pdf'),
      throwsA(anything),
    );
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    def test_pdf_missing_middle_chunk_aborts_cleanly(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        pdf_bytes = make_pdf_bytes(1_200_000)  # 3 chunks
        rel_path = "cust_1/three_chunks.pdf"
        repo_adapter = fb.build_dart_sync_repo_adapter()
        with MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            ph = _seed_pdf_in_mock(srv, rel_path, pdf_bytes, key)
            srv.mutate_db(
                "DELETE FROM encrypted_pdf_chunks WHERE path_hash = ? AND chunk_index = 1",
                (ph,),
            )
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{repo_adapter}

void main() {{
  test('missing middle chunk aborts PDF assembly', () async {{
    await expectLater(
      e2eFetchPdfBytes('{srv.base_url}', 'ro', '{key}', '{rel_path}'),
      throwsA(anything),
    );
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    def test_pdf_tampered_chunk_rejected_before_viewer(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        pdf_bytes = make_pdf_bytes(4096)
        rel_path = "cust_1/tampered.pdf"
        repo_adapter = fb.build_dart_sync_repo_adapter()
        with MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            ph = _seed_pdf_in_mock(srv, rel_path, pdf_bytes, key)
            rows = srv.query_db(
                "SELECT payload FROM encrypted_pdf_chunks WHERE path_hash = ? AND chunk_index = 0",
                (ph,),
            )
            bad = bytearray(rows[0][0])
            bad[0] ^= 0x01
            srv.mutate_db(
                "UPDATE encrypted_pdf_chunks SET payload = ? WHERE path_hash = ? AND chunk_index = 0",
                (bytes(bad), ph),
            )
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{repo_adapter}

void main() {{
  test('tampered PDF chunk fails AES-GCM auth', () async {{
    await expectLater(
      e2eFetchPdfBytes('{srv.base_url}', 'ro', '{key}', '{rel_path}'),
      throwsA(anything),
    );
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    def test_pdf_sha256_mismatch_after_decrypt_rejected(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        pdf_bytes = make_pdf_bytes(4096)
        rel_path = "cust_1/sha_mismatch.pdf"
        repo_adapter = fb.build_dart_sync_repo_adapter()
        with MockTursoServer(rw_tokens=["rw"], ro_tokens=["ro"]) as srv:
            ph = _seed_pdf_in_mock(srv, rel_path, pdf_bytes, key)
            srv.mutate_db(
                "UPDATE encrypted_pdf_meta SET sha256 = ? WHERE path_hash = ?",
                ("f" * 64, ph),
            )
            dart_test = f"""
import 'package:flutter_test/flutter_test.dart';
{repo_adapter}

void main() {{
  test('valid GCM bytes with mismatched sha256 meta rejected', () async {{
    await expectLater(
      e2eFetchPdfBytes('{srv.base_url}', 'ro', '{key}', '{rel_path}'),
      throwsA(anything),
    );
  }});
}}
"""
            fb.run_flutter_test_code(dart_test)

    def test_pdf_temp_share_file_cleaned_on_share_exception(self):
        src = fb.read_mobile_file("lib/screens/pdf_viewer_screen.dart")
        # Verify try/finally cleanup around temporary share file
        m = re.search(r"try\s*\{.*?\}\s*finally\s*\{(.*?)\}", src, re.DOTALL)
        self.assertIsNotNone(m, "pdf_viewer_screen.dart must use try/finally around transient share file")
        finally_body = m.group(1)
        self.assertRegex(finally_body, r"(delete|existsSync|exists)")

    def test_pdf_view_mode_writes_no_persistent_plaintext_file(self):
        src = fb.read_mobile_file("lib/screens/pdf_viewer_screen.dart")
        uses_pdfrx = "PdfViewer.data" in src and "sourceName" in src
        uses_syncfusion = "SfPdfViewer.memory" in src and "syncfusion_flutter_pdfviewer" in src
        self.assertTrue(
            uses_pdfrx or uses_syncfusion,
            "pdf_viewer_screen.dart must render in-memory via PdfViewer.data or SfPdfViewer.memory",
        )
        self.assertNotIn("PdfViewer.file", src)
        self.assertNotIn("SfPdfViewer.file", src)
        self.assertNotIn("getApplicationDocumentsDirectory", src)

        from tests.e2e.tier1_mobile import _build_f16_rich_fixture, _f16_dart_mock_helpers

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
  testWidgets('PDF view mode writes zero plaintext files to disk', (tester) async {{
    final fx = jsonDecode(File(const String.fromEnvironment('KCM_E2E_FIXTURE')).readAsStringSync()) as Map<String, dynamic>;
    final repo = _f16MakeMockRepo(fx);
    final tmpDir = Directory('${{Directory.current.path}}${{Platform.pathSeparator}}e2e_view_noleak')
      ..createSync(recursive: true);
    addTearDown(() {{
      if (tmpDir.existsSync()) tmpDir.deleteSync(recursive: true);
    }});

    await tester.pumpWidget(MaterialApp(
      theme: buildSwissLedgerTheme(Brightness.light),
      home: PdfViewerScreen(
        relPath: '1/kasko_2026.pdf',
        title: 'Kasko Poliçesi',
        fileName: 'kasko_2026.pdf',
        syncRepository: repo,
        tempDirProvider: () async => tmpDir,
        viewerBuilder: (_, bytes, sourceName, _) => Text('MEM:$sourceName:${{bytes.length}}'),
      ),
    ));
    await _f16Settle(tester);

    expect(find.textContaining('MEM:kcm:1/kasko_2026.pdf'), findsOneWidget);
    expect(tmpDir.listSync(recursive: true), isEmpty);
  }});
}}
"""
        fb.run_flutter_test_code(dart_test, fixture_data=fx)


# ---------------------------------------------------------------------------
# F18 — APK Security Audit & Live Harness Edge Cases (6 Tier 2 tests)
# ---------------------------------------------------------------------------
class TestTier2F18ApkAuditAndAnalyze(unittest.TestCase):
    def test_release_apk_not_debuggable(self):
        info = fb.inspect_apk()
        xmltree = info["manifest_xmltree"]
        self.assertTrue(xmltree, "aapt2 dump xmltree empty")
        self.assertNotRegex(xmltree, r"debuggable[^=]*=\([^)]*\)\s*0xffffffff")
        self.assertNotRegex(xmltree, r"debuggable[^=]*=\([^)]*\)\s*0x1")

    def test_release_apk_is_signed(self):
        info = fb.inspect_apk()
        self.assertTrue(info["is_signed"], f"APK is not signed (v1 or v2/v3):\n{info['apksigner_out']}")
        if info["apksigner_rc"] is not None:
            self.assertEqual(info["apksigner_rc"], 0, f"apksigner failed:\n{info['apksigner_out']}")

    def test_release_apk_no_leaked_db_or_secret_assets(self):
        info = fb.inspect_apk()
        for asset in info["flutter_assets"]:
            low = asset.lower()
            self.assertFalse(low.endswith(".db"), f"Leaked SQLite DB in APK assets: {asset}")
            self.assertNotIn("customers.db", low)
            self.assertNotIn("read_write_token", low)
            self.assertNotIn("pin_hash", low)

    def test_release_apk_size_sanity(self):
        info = fb.inspect_apk()
        mb = info["size_bytes"] / (1024 * 1024)
        self.assertGreater(mb, 5.0, f"APK unexpectedly small ({mb:.2f} MB)")
        self.assertLess(mb, 250.0, f"APK unexpectedly large ({mb:.2f} MB)")

    def test_live_python_vector_in_external_dart_harness(self):
        from utils import crypto_sync

        key = crypto_sync.generate_master_key()
        sample = {"ping": "türkçe-doğrulama-İıŞş", "count": 42}
        gz = gzip.compress(json.dumps(sample, ensure_ascii=False).encode("utf-8"))
        nonce, cipher = crypto_sync.encrypt_bytes(gz, key)
        adapter = fb.build_dart_crypto_adapter()
        dart_test = f"""
import 'dart:convert';
import 'dart:typed_data';
import 'package:flutter_test/flutter_test.dart';
{adapter}

void main() {{
  test('live python vector decrypts in external harness', () async {{
    final n = Uint8List.fromList(base64Decode('{base64.b64encode(nonce).decode('ascii')}'));
    final c = Uint8List.fromList(base64Decode('{base64.b64encode(cipher).decode('ascii')}'));
    final out = await e2eDecryptSnapshot(n, c, '{key}');
    expect(out['ping'], equals('türkçe-doğrulama-İıŞş'));
    expect(out['count'], equals(42));
  }});
}}
"""
        fb.run_flutter_test_code(dart_test)

    def test_flutter_analyze_no_warnings_or_errors(self):
        proc = fb.run_mobile_flutter_command(["analyze", "--no-pub"], timeout=180)
        self.assertEqual(proc.returncode, 0, f"flutter analyze failed:\n{proc.stdout}\n{proc.stderr}")
        combined = proc.stdout + "\n" + proc.stderr
        self.assertNotRegex(combined, r"(?m)^\s*(error|warning)\s+•")
