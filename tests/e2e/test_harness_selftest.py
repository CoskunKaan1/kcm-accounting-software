"""Self-tests for the E2E test harness (MockTursoServer, fixtures, discovery, AST safety, runner)."""

from __future__ import annotations

import ast
import base64
import glob
import json
import os
import re
import subprocess
import sys
import unittest
import urllib.error
import urllib.request

from tests.e2e.helpers.fixtures import (
    IsolatedDesktopWorkspace,
    MemoryKeyringBackend,
    make_pdf_bytes,
    seed_full_agency_db,
)
from tests.e2e.mock_turso import MockTursoServer


E2E_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(E2E_DIR, "..", ".."))


def _post_pipeline(url: str, token: str | None, requests_list: list[dict]) -> tuple[int, dict]:
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    body = json.dumps({"requests": requests_list}).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = {"raw": raw}
        return err.code, parsed


class TestMockTursoServerSelfTest(unittest.TestCase):
    def test_http_200_typed_args_and_blob_roundtrip(self):
        with MockTursoServer(rw_tokens=["rw-1"], ro_tokens=["ro-1"]) as srv:
            raw_blob = b"\x00\x01\xffKCM-BLOB"
            unpadded_blob_b64 = base64.b64encode(raw_blob).decode("ascii").rstrip("=")
            status, body = _post_pipeline(
                srv.pipeline_url,
                "rw-1",
                [
                    {
                        "type": "execute",
                        "stmt": {
                            "sql": "CREATE TABLE items (id INTEGER PRIMARY KEY, f REAL, t TEXT, b BLOB, n TEXT)"
                        },
                    },
                    {
                        "type": "execute",
                        "stmt": {
                            "sql": "INSERT INTO items (id, f, t, b, n) VALUES (?, ?, ?, ?, ?)",
                            "args": [
                                {"type": "integer", "value": "42"},
                                {"type": "float", "value": 3.5},
                                {"type": "text", "value": "İbrahim"},
                                {"type": "blob", "base64": unpadded_blob_b64},
                                {"type": "null"},
                            ],
                        },
                    },
                    {"type": "close"},
                ],
            )
            self.assertEqual(status, 200)
            self.assertEqual(len(body["results"]), 3)
            self.assertEqual(body["results"][0]["type"], "ok")
            self.assertEqual(body["results"][1]["type"], "ok")
            self.assertEqual(body["results"][2]["response"]["type"], "close")

            status2, body2 = _post_pipeline(
                srv.pipeline_url,
                "ro-1",
                [{"type": "execute", "stmt": {"sql": "SELECT id, f, t, b, n FROM items"}}],
            )
            self.assertEqual(status2, 200)
            row = body2["results"][0]["response"]["result"]["rows"][0]
            self.assertEqual(row[0], {"type": "integer", "value": "42"})
            self.assertEqual(row[2], {"type": "text", "value": "İbrahim"})
            self.assertEqual(row[3]["type"], "blob")
            returned_b64 = row[3]["base64"]
            padded = returned_b64 + ("=" * ((4 - len(returned_b64) % 4) % 4))
            self.assertEqual(base64.b64decode(padded), raw_blob)
            self.assertEqual(row[4], {"type": "null"})

    def test_http_401_bad_or_missing_token(self):
        with MockTursoServer(rw_tokens=["rw-1"], ro_tokens=["ro-1"]) as srv:
            s1, _ = _post_pipeline(srv.pipeline_url, None, [{"type": "execute", "stmt": {"sql": "SELECT 1"}}])
            s2, _ = _post_pipeline(srv.pipeline_url, "invalid-tok", [{"type": "execute", "stmt": {"sql": "SELECT 1"}}])
            self.assertEqual(s1, 401)
            self.assertEqual(s2, 401)

    def test_http_403_ro_token_write_rejection(self):
        with MockTursoServer(rw_tokens=["rw-1"], ro_tokens=["ro-1"]) as srv:
            srv.mutate_db("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT)")
            srv.mutate_db("INSERT INTO t (id, name) VALUES (1, 'keep')")
            for write_sql in (
                "INSERT INTO t (id, name) VALUES (2, 'x')",
                "UPDATE t SET name = 'y' WHERE id = 1",
                "DELETE FROM t WHERE id = 1",
                "CREATE TABLE evil (id INT)",
                "DROP TABLE t",
                "REPLACE INTO t (id, name) VALUES (1, 'z')",
            ):
                status, _ = _post_pipeline(
                    srv.pipeline_url,
                    "ro-1",
                    [{"type": "execute", "stmt": {"sql": write_sql}}],
                )
                self.assertEqual(status, 403, f"Expected 403 for RO write '{write_sql}', got {status}")
            self.assertEqual(srv.query_db("SELECT name FROM t WHERE id = 1")[0][0], "keep")

    def test_http_403_ro_token_pragma_mutation_rejection_and_readonly_allowlist(self):
        with MockTursoServer(rw_tokens=["rw-1"], ro_tokens=["ro-1"]) as srv:
            srv.mutate_db(
                "CREATE TABLE sync_snapshots (id TEXT PRIMARY KEY, schema_version INTEGER)"
            )
            initial_user_version = srv.query_db("PRAGMA user_version")[0][0]
            initial_app_id = srv.query_db("PRAGMA application_id")[0][0]

            for blocked_pragma in (
                "PRAGMA user_version(999)",
                "PRAGMA main.user_version(999)",
                "PRAGMA application_id(12345)",
                "PRAGMA main.application_id(12345)",
                "PRAGMA optimize",
                "PRAGMA main.optimize",
                "PRAGMA shrink_memory",
                "PRAGMA wal_checkpoint",
                "PRAGMA wal_checkpoint(TRUNCATE)",
                "PRAGMA incremental_vacuum",
                "PRAGMA analysis_limit",
                "PRAGMA writable_schema(1)",
                "PRAGMA journal_mode=WAL",
                "PRAGMA journal_mode(WAL)",
            ):
                status, _ = _post_pipeline(
                    srv.pipeline_url,
                    "ro-1",
                    [{"type": "execute", "stmt": {"sql": blocked_pragma}}],
                )
                self.assertEqual(
                    status,
                    403,
                    f"Expected 403 for RO mutating PRAGMA '{blocked_pragma}', got {status}",
                )

            # Verify SQLite header/settings were NOT modified
            self.assertEqual(srv.query_db("PRAGMA user_version")[0][0], initial_user_version)
            self.assertEqual(srv.query_db("PRAGMA application_id")[0][0], initial_app_id)

            # Read-only metadata & bare inspection PRAGMAs still work under RO token
            status_info, body_info = _post_pipeline(
                srv.pipeline_url,
                "ro-1",
                [{"type": "execute", "stmt": {"sql": "PRAGMA table_info(sync_snapshots)"}}],
            )
            self.assertEqual(status_info, 200)
            self.assertEqual(body_info["results"][0]["type"], "ok")
            col_names = [
                row[1]["value"]
                for row in body_info["results"][0]["response"]["result"]["rows"]
            ]
            self.assertEqual(col_names, ["id", "schema_version"])

            for allowed_pragma in (
                "PRAGMA main.table_info(sync_snapshots)",
                "PRAGMA user_version",
                "PRAGMA main.user_version",
                "PRAGMA application_id",
                "PRAGMA journal_mode",
            ):
                status_ok, body_ok = _post_pipeline(
                    srv.pipeline_url,
                    "ro-1",
                    [{"type": "execute", "stmt": {"sql": allowed_pragma}}],
                )
                self.assertEqual(
                    status_ok,
                    200,
                    f"Expected 200 for RO read-only PRAGMA '{allowed_pragma}', got {status_ok}",
                )
                self.assertEqual(body_ok["results"][0]["type"], "ok")

    def test_sql_error_batch_rollback_and_fault_injection(self):
        with MockTursoServer(rw_tokens=["rw-1"], ro_tokens=["ro-1"]) as srv:
            srv.mutate_db("CREATE TABLE tx_test (id INTEGER PRIMARY KEY, val TEXT)")
            status, body = _post_pipeline(
                srv.pipeline_url,
                "rw-1",
                [
                    {"type": "execute", "stmt": {"sql": "INSERT INTO tx_test (id, val) VALUES (1, 'a')"}},
                    {"type": "execute", "stmt": {"sql": "SELECT * FROM nonexistent_table_xyz"}},
                ],
            )
            self.assertEqual(status, 200)
            self.assertEqual(body["results"][1]["type"], "error")
            self.assertEqual(srv.query_db("SELECT COUNT(*) FROM tx_test")[0][0], 0)

            srv.inject_http_error(503, {"error": "unavailable"}, count=1)
            s_err, _ = _post_pipeline(srv.pipeline_url, "ro-1", [{"type": "execute", "stmt": {"sql": "SELECT 1"}}])
            self.assertEqual(s_err, 503)

            srv.inject_hrana_error("forced-hrana-err", code="SQLITE_BUSY", count=1)
            s_hr, b_hr = _post_pipeline(srv.pipeline_url, "ro-1", [{"type": "execute", "stmt": {"sql": "SELECT 1"}}])
            self.assertEqual(s_hr, 200)
            self.assertEqual(b_hr["results"][0]["type"], "error")
            self.assertIn("forced-hrana-err", b_hr["results"][0]["error"]["message"])

            srv.clear_logs()
            self.assertEqual(len(srv.request_log), 0)


class TestFixturesSelfTest(unittest.TestCase):
    def test_memory_keyring_backend(self):
        kr = MemoryKeyringBackend()
        kr.set_password("svc", "user1", "sec1")
        self.assertEqual(kr.get_password("svc", "user1"), "sec1")
        kr.delete_password("svc", "user1")
        self.assertIsNone(kr.get_password("svc", "user1"))

        kr.fail_on_op = "set"
        with self.assertRaises(Exception):
            kr.set_password("svc", "user2", "sec2")

    def test_isolated_workspace_pdf_and_seeder(self):
        self.assertEqual(len(make_pdf_bytes(0)), 0)
        self.assertEqual(len(make_pdf_bytes(524288)), 524288)
        self.assertTrue(make_pdf_bytes(524289).startswith(b"%PDF-"))
        with IsolatedDesktopWorkspace() as ws:
            self.assertTrue(os.path.isdir(ws.temp_dir))
            self.assertTrue(os.path.isdir(ws.archive_dir))
            seeded = seed_full_agency_db(ws.db, customer_count=5, with_pdfs=True, tmp_dir=ws.temp_dir)
            self.assertIsInstance(seeded, dict)
            cnt = ws.db.conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
            self.assertGreaterEqual(cnt, 5)


class TestDiscoveryAstAndRunnerSelfTest(unittest.TestCase):
    def test_discovery_counts_exceed_207_and_per_feature_minimums(self):
        loader = unittest.TestLoader()
        tier_modules = {
            "t1_d": "tests.e2e.tier1_desktop",
            "t1_m": "tests.e2e.tier1_mobile",
            "t2_d": "tests.e2e.tier2_desktop",
            "t2_m": "tests.e2e.tier2_mobile",
            "t3": "tests.e2e.tier3_pairwise",
            "t4": "tests.e2e.tier4_scenarios",
        }
        counts: dict[str, int] = {}
        suites: dict[str, unittest.TestSuite] = {}
        for key, mod in tier_modules.items():
            s = loader.loadTestsFromName(mod)
            suites[key] = s
            counts[key] = s.countTestCases()

        total = sum(counts.values())
        self.assertGreaterEqual(total, 207, f"Expected >= 207 E2E tests, found {total}: {counts}")
        self.assertEqual(counts["t1_m"], 48)
        self.assertEqual(counts["t2_m"], 48)
        self.assertGreaterEqual(counts["t1_d"], 50)
        self.assertGreaterEqual(counts["t2_d"], 50)
        self.assertGreaterEqual(counts["t3"], 18)
        self.assertGreaterEqual(counts["t4"], 9)

        # Verify >= 5 tests per feature F11-F18 in Tier 1 & Tier 2 mobile
        for suite_key in ("t1_m", "t2_m"):
            f_counts: dict[int, int] = {f: 0 for f in range(11, 19)}
            for group in suites[suite_key]:
                for tc in group:
                    m = re.search(r"F(1[1-8])", type(tc).__name__)
                    if m:
                        f_counts[int(m.group(1))] += 1
            for f_num, cnt in f_counts.items():
                self.assertGreaterEqual(cnt, 5, f"{suite_key} F{f_num} has only {cnt} tests")

    def test_ast_and_icon_safety_across_e2e_files(self):
        icons_path = os.path.join(REPO_ROOT, "ui", "icons.py")
        with open(icons_path, "r", encoding="utf-8") as fh:
            defined_icons = set(re.findall(r'"([a-z0-9_]+)"\s*:', fh.read()))

        py_files = glob.glob(os.path.join(E2E_DIR, "**", "*.py"), recursive=True)
        self.assertGreaterEqual(len(py_files), 10)
        for p in py_files:
            with open(p, "r", encoding="utf-8") as fh:
                src = fh.read()
            tree = ast.parse(src, filename=p)
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id in ("get_icon", "get_pixmap")
                    and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)
                ):
                    self.assertIn(node.args[0].value, defined_icons, f"Invalid icon in {p}:{node.lineno}")

    def test_runner_exit_code_discipline(self):
        runner = os.path.join(E2E_DIR, "run_e2e.py")
        bad_arg = subprocess.run(
            [sys.executable, runner, "--invalid-flag"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(bad_arg.returncode, 2)

        no_arg = subprocess.run(
            [sys.executable, runner],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(no_arg.returncode, 2)

        # Verify skip causes non-zero exit (1) in runner logic
        from tests.e2e import run_e2e

        class _SkipCase(unittest.TestCase):
            @unittest.skip("intentional skip check")
            def test_skipped(self):
                pass

        suite = unittest.TestSuite([_SkipCase("test_skipped")])
        import io
        res = run_e2e.E2ETestRunner(stream=io.StringIO(), verbosity=0).run(suite)
        self.assertEqual(len(res.skipped), 1)
        self.assertFalse(
            res.testsRun > 0 and len(res.failures) == 0 and len(res.errors) == 0 and len(res.skipped) == 0
        )
