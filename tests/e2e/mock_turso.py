"""Local Hrana HTTP v2 (`/v2/pipeline`) mock Turso server for opaque-box E2E tests."""

from __future__ import annotations

import base64
import binascii
import http.server
import json
import math
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
from typing import Any, Iterable

_INT64_MIN = -(2**63)
_INT64_MAX = (2**63) - 1

_READONLY_TOP_KEYWORDS = {"SELECT", "EXPLAIN"}
_DML_IN_WITH_RE = re.compile(r"\b(INSERT|UPDATE|DELETE|REPLACE|CREATE|DROP|ALTER|ATTACH|DETACH|VACUUM|REINDEX)\b", re.IGNORECASE)
_READONLY_PAREN_PRAGMAS = frozenset(
    {
        "table_info",
        "table_xinfo",
        "table_list",
        "index_list",
        "index_info",
        "index_xinfo",
        "foreign_key_list",
        "database_list",
        "collation_list",
        "function_list",
        "module_list",
        "pragma_list",
        "compile_options",
        "integrity_check",
        "quick_check",
    }
)
_READONLY_BARE_PRAGMAS = frozenset(
    {
        "user_version",
        "application_id",
        "schema_version",
        "data_version",
        "encoding",
        "journal_mode",
        "foreign_keys",
        "page_size",
        "cache_size",
        "busy_timeout",
        "synchronous",
        "temp_store",
        "locking_mode",
        "auto_vacuum",
        "page_count",
        "freelist_count",
        "max_page_count",
        "read_uncommitted",
        "recursive_triggers",
        "defer_foreign_keys",
        "query_only",
        "trusted_schema",
        "wal_autocheckpoint",
        "journal_size_limit",
        "mmap_size",
        "cache_spill",
        "secure_delete",
    }
)
_MUTATING_PRAGMAS = frozenset(
    {
        "optimize",
        "writable_schema",
        "wal_checkpoint",
        "shrink_memory",
        "incremental_vacuum",
        "analysis_limit",
    }
)
_PRAGMA_BODY_RE = re.compile(
    r"^(?:([a-z_][a-z0-9_]*)\s*\.\s*)?([a-z_][a-z0-9_]*)(?:\s*\(([^()]*)\))?$",
    re.IGNORECASE,
)


def _strip_comments_and_literals_for_audit(sql: str) -> tuple[str, bool]:
    """
    Scan SQL to:
    1) Build a comment-stripped, string-literal-redacted token view for keyword/chaining checks.
    2) Detect multi-statement `;` followed by non-whitespace/non-comment content.
    """
    out: list[str] = []
    i = 0
    n = len(sql)
    found_semicolon = False
    has_trailing_after_semicolon = False

    while i < n:
        ch = sql[i]
        # Line comment -- ...
        if ch == "-" and i + 1 < n and sql[i + 1] == "-":
            i += 2
            while i < n and sql[i] != "\n":
                i += 1
            out.append(" ")
            continue
        # Block comment /* ... */
        if ch == "/" and i + 1 < n and sql[i + 1] == "*":
            i += 2
            while i + 1 < n and not (sql[i] == "*" and sql[i + 1] == "/"):
                i += 1
            i += 2 if i + 1 < n else 1
            out.append(" ")
            continue
        # Single-quoted / double-quoted / backtick-quoted string or identifier
        if ch in ("'", '"', "`"):
            if found_semicolon:
                has_trailing_after_semicolon = True
            quote = ch
            i += 1
            while i < n:
                if sql[i] == quote:
                    if i + 1 < n and sql[i + 1] == quote:
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            out.append(" _STR_ ")
            continue
        # Bracket-quoted identifier [name]
        if ch == "[":
            if found_semicolon:
                has_trailing_after_semicolon = True
            i += 1
            while i < n and sql[i] != "]":
                i += 1
            i += 1
            out.append(" _ID_ ")
            continue

        if ch == ";":
            if found_semicolon:
                has_trailing_after_semicolon = True
            found_semicolon = True
            out.append(";")
            i += 1
            continue

        if not ch.isspace() and found_semicolon:
            has_trailing_after_semicolon = True

        out.append(ch)
        i += 1

    return "".join(out), has_trailing_after_semicolon


def _is_readonly_sql(sql: str) -> bool:
    """Strictly determine whether a SQL statement is read-only."""
    if not isinstance(sql, str) or not sql.strip():
        return False

    cleaned, has_multi = _strip_comments_and_literals_for_audit(sql)
    if has_multi:
        return False

    stripped = cleaned.strip().rstrip(";").strip()
    if not stripped:
        return False

    tokens = stripped.split()
    first_kw = tokens[0].upper()

    if first_kw in _READONLY_TOP_KEYWORDS:
        return True

    if first_kw == "WITH":
        # CTEs in SQLite can precede DML (INSERT/UPDATE/DELETE/REPLACE) in newer SQLite versions
        if _DML_IN_WITH_RE.search(stripped):
            return False
        return bool(re.search(r"\bSELECT\b", stripped, re.IGNORECASE))

    if first_kw == "PRAGMA":
        # Strictly allowlist read-only PRAGMA queries (with optional schema prefix):
        # reject '=' assignments, mutating pragmas, and non-allowlisted parenthesized calls.
        rest = stripped[len(tokens[0]) :].strip()
        if not rest or "=" in rest:
            return False
        match = _PRAGMA_BODY_RE.match(rest)
        if not match:
            return False
        pragma_name = match.group(2).lower()
        paren_arg = match.group(3)
        if pragma_name in _MUTATING_PRAGMAS:
            return False
        if paren_arg is not None:
            return pragma_name in _READONLY_PAREN_PRAGMAS
        return pragma_name in _READONLY_PAREN_PRAGMAS or pragma_name in _READONLY_BARE_PRAGMAS

    return False


def _decode_hrana_arg(arg: Any) -> Any:
    if not isinstance(arg, dict):
        raise ValueError("Hrana arg must be an object")
    atype = arg.get("type")
    if atype == "null":
        return None
    if atype == "integer":
        val = arg.get("value")
        if isinstance(val, bool) or not isinstance(val, str):
            raise ValueError(f"Hrana integer 'value' must be a string, got {type(val).__name__}")
        try:
            parsed = int(val, 10)
        except ValueError as exc:
            raise ValueError(f"Invalid Hrana integer value: {val!r}") from exc
        if parsed < _INT64_MIN or parsed > _INT64_MAX:
            raise ValueError(f"Hrana integer out of 64-bit signed range: {parsed}")
        return parsed
    if atype == "float":
        val = arg.get("value")
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ValueError(f"Hrana float 'value' must be numeric, got {type(val).__name__}")
        fval = float(val)
        if not math.isfinite(fval):
            raise ValueError("Hrana float must be finite")
        return fval
    if atype == "text":
        val = arg.get("value")
        if not isinstance(val, str):
            raise ValueError(f"Hrana text 'value' must be str, got {type(val).__name__}")
        return val
    if atype == "blob":
        b64 = arg.get("base64")
        if not isinstance(b64, str):
            raise ValueError("Hrana blob 'base64' must be str")
        cleaned = b64.strip()
        if not cleaned:
            return b""
        pad_len = (-len(cleaned)) % 4
        if pad_len == 3:
            raise ValueError("Invalid base64 length in Hrana blob")
        padded = cleaned + ("=" * pad_len)
        try:
            return base64.b64decode(padded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError(f"Invalid base64 in Hrana blob: {exc}") from exc
    raise ValueError(f"Unsupported Hrana arg type: {atype!r}")


def _encode_hrana_cell(val: Any) -> dict[str, Any]:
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
    """Thread-safe local Hrana HTTP v2 (`/v2/pipeline`) mock server backed by SQLite on disk."""

    def __init__(
        self,
        rw_tokens: Iterable[str] | None = None,
        ro_tokens: Iterable[str] | None = None,
        db_path: str | None = None,
    ) -> None:
        self.rw_tokens: set[str] = (
            set(rw_tokens) if rw_tokens is not None else {"test-rw-token"}
        )
        self.ro_tokens: set[str] = (
            set(ro_tokens) if ro_tokens is not None else {"test-ro-token"}
        )

        self._owns_temp_dir = db_path is None
        if db_path is None:
            self._temp_dir: str | None = tempfile.mkdtemp(prefix="kcm_mock_turso_")
            self.db_file = os.path.join(self._temp_dir, "mock_turso.db")
        else:
            self._temp_dir = None
            parent = os.path.dirname(os.path.abspath(db_path))
            if parent:
                os.makedirs(parent, exist_ok=True)
            self.db_file = os.path.abspath(db_path)

        # isolation_level=None gives manual transaction control (BEGIN / COMMIT / ROLLBACK)
        self._conn = sqlite3.connect(
            self.db_file, check_same_thread=False, isolation_level=None
        )
        self._lock = threading.Lock()
        self.request_log: list[dict[str, Any]] = []
        self._http_faults: list[tuple[int, dict[str, Any]]] = []
        self._hrana_faults: list[tuple[str, str]] = []
        self.response_delay: float = 0.0

        self._httpd: http.server.ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.port: int = 0

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def pipeline_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v2/pipeline"

    def __enter__(self) -> MockTursoServer:
        return self.start()

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.stop()

    def start(self) -> MockTursoServer:
        if self._httpd is not None:
            return self

        server_ref = self

        class _Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                return

            def _send_json(self, status_code: int, payload: dict[str, Any]) -> None:
                body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                try:
                    self.send_response(status_code)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body_bytes)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    if self.command != "HEAD":
                        self.wfile.write(body_bytes)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

            def _record_log(
                self,
                *,
                role: str,
                method: str,
                path: str,
                status: int,
                sqls: list[str],
                raw_body: str,
            ) -> None:
                with server_ref._lock:
                    server_ref.request_log.append(
                        {
                            "role": role,
                            "method": method,
                            "path": path,
                            "status": status,
                            "sqls": sqls,
                            "raw_body": raw_body,
                        }
                    )

            def _classify_role(self) -> str:
                auth = self.headers.get("Authorization", "")
                if not auth.startswith("Bearer "):
                    return "none"
                token = auth[len("Bearer ") :]
                if not token:
                    return "none"
                if token in server_ref.rw_tokens:
                    return "rw"
                if token in server_ref.ro_tokens:
                    return "ro"
                return "none"

            def _handle_non_post(self, method: str) -> None:
                path = self.path.split("?", 1)[0]
                role = self._classify_role()
                if path == "/v2/pipeline":
                    self._record_log(
                        role=role,
                        method=method,
                        path=path,
                        status=405,
                        sqls=[],
                        raw_body="",
                    )
                    self._send_json(405, {"error": "Method not allowed"})
                else:
                    self._record_log(
                        role=role,
                        method=method,
                        path=path,
                        status=404,
                        sqls=[],
                        raw_body="",
                    )
                    self._send_json(404, {"error": "Not found"})

            def do_GET(self) -> None:
                self._handle_non_post("GET")

            def do_PUT(self) -> None:
                self._handle_non_post("PUT")

            def do_DELETE(self) -> None:
                self._handle_non_post("DELETE")

            def do_PATCH(self) -> None:
                self._handle_non_post("PATCH")

            def do_HEAD(self) -> None:
                self._handle_non_post("HEAD")

            def do_POST(self) -> None:
                if server_ref.response_delay > 0:
                    time.sleep(server_ref.response_delay)

                path = self.path.split("?", 1)[0]
                role = self._classify_role()
                length = int(self.headers.get("Content-Length") or 0)
                raw_bytes = self.rfile.read(length) if length > 0 else b""
                raw_body = raw_bytes.decode("utf-8", errors="replace")

                if path != "/v2/pipeline":
                    self._record_log(
                        role=role,
                        method="POST",
                        path=path,
                        status=404,
                        sqls=[],
                        raw_body=raw_body,
                    )
                    self._send_json(404, {"error": "Not found"})
                    return

                # Check injected HTTP fault
                fault_http: tuple[int, dict[str, Any]] | None = None
                with server_ref._lock:
                    if server_ref._http_faults:
                        fault_http = server_ref._http_faults.pop(0)
                if fault_http is not None:
                    f_status, f_body = fault_http
                    self._record_log(
                        role=role,
                        method="POST",
                        path=path,
                        status=f_status,
                        sqls=[],
                        raw_body=raw_body,
                    )
                    self._send_json(f_status, f_body)
                    return

                if role == "none":
                    self._record_log(
                        role="none",
                        method="POST",
                        path=path,
                        status=401,
                        sqls=[],
                        raw_body=raw_body,
                    )
                    self._send_json(401, {"error": "Unauthorized"})
                    return

                try:
                    req_json = json.loads(raw_bytes.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._record_log(
                        role=role,
                        method="POST",
                        path=path,
                        status=400,
                        sqls=[],
                        raw_body=raw_body,
                    )
                    self._send_json(400, {"error": "Invalid JSON body"})
                    return

                if not isinstance(req_json, dict) or not isinstance(req_json.get("requests"), list):
                    self._record_log(
                        role=role,
                        method="POST",
                        path=path,
                        status=400,
                        sqls=[],
                        raw_body=raw_body,
                    )
                    self._send_json(400, {"error": "Missing or invalid 'requests' list"})
                    return

                requests_list: list[Any] = req_json["requests"]
                sqls: list[str] = []
                for step in requests_list:
                    if not isinstance(step, dict):
                        self._record_log(
                            role=role,
                            method="POST",
                            path=path,
                            status=400,
                            sqls=sqls,
                            raw_body=raw_body,
                        )
                        self._send_json(400, {"error": "Pipeline step must be an object"})
                        return
                    stype = step.get("type")
                    if stype == "close":
                        continue
                    if stype != "execute":
                        self._record_log(
                            role=role,
                            method="POST",
                            path=path,
                            status=400,
                            sqls=sqls,
                            raw_body=raw_body,
                        )
                        self._send_json(400, {"error": f"Unknown step type: {stype!r}"})
                        return
                    stmt = step.get("stmt")
                    if not isinstance(stmt, dict) or not isinstance(stmt.get("sql"), str):
                        self._record_log(
                            role=role,
                            method="POST",
                            path=path,
                            status=400,
                            sqls=sqls,
                            raw_body=raw_body,
                        )
                        self._send_json(400, {"error": "Execute step missing stmt.sql"})
                        return
                    sqls.append(stmt["sql"])

                # RO token pre-execution check across ALL statements in batch
                if role == "ro":
                    for sql in sqls:
                        if not _is_readonly_sql(sql):
                            self._record_log(
                                role=role,
                                method="POST",
                                path=path,
                                status=403,
                                sqls=sqls,
                                raw_body=raw_body,
                            )
                            self._send_json(
                                403,
                                {"error": "Read-only token cannot execute write operations"},
                            )
                            return

                # Check injected Hrana SQL-level error (HTTP 200 with error result)
                fault_hrana: tuple[str, str] | None = None
                with server_ref._lock:
                    if server_ref._hrana_faults:
                        fault_hrana = server_ref._hrana_faults.pop(0)
                if fault_hrana is not None:
                    f_msg, f_code = fault_hrana
                    self._record_log(
                        role=role,
                        method="POST",
                        path=path,
                        status=200,
                        sqls=sqls,
                        raw_body=raw_body,
                    )
                    self._send_json(
                        200,
                        {
                            "baton": None,
                            "base_url": None,
                            "results": [
                                {
                                    "type": "error",
                                    "error": {"message": f_msg, "code": f_code},
                                }
                            ],
                        },
                    )
                    return

                results: list[dict[str, Any]] = []
                with server_ref._lock:
                    try:
                        server_ref._conn.execute("BEGIN")
                    except sqlite3.Error:
                        pass

                    batch_failed = False
                    for step in requests_list:
                        stype = step.get("type")
                        if stype == "close":
                            results.append({"type": "ok", "response": {"type": "close"}})
                            continue

                        stmt = step["stmt"]
                        sql = stmt["sql"]
                        raw_args = stmt.get("args") or []

                        try:
                            if not isinstance(raw_args, list):
                                raise ValueError("stmt.args must be a list")
                            cleaned_sql, has_multi = _strip_comments_and_literals_for_audit(sql)
                            if has_multi or not cleaned_sql.strip():
                                raise sqlite3.OperationalError(
                                    "Multi-statement or empty SQL is not supported"
                                )
                            bind_args = [_decode_hrana_arg(a) for a in raw_args]
                            cur = server_ref._conn.execute(sql, bind_args)
                            if cur.description is not None:
                                cols = [
                                    {"name": desc[0], "decltype": None}
                                    for desc in cur.description
                                ]
                                rows = [
                                    [_encode_hrana_cell(cell) for cell in row]
                                    for row in cur.fetchall()
                                ]
                                affected = 0
                                last_rowid = None
                            else:
                                cols = []
                                rows = []
                                affected = max(cur.rowcount, 0)
                                last_rowid = (
                                    str(cur.lastrowid) if cur.lastrowid else None
                                )

                            results.append(
                                {
                                    "type": "ok",
                                    "response": {
                                        "type": "execute",
                                        "result": {
                                            "cols": cols,
                                            "rows": rows,
                                            "affected_row_count": affected,
                                            "last_insert_rowid": last_rowid,
                                        },
                                    },
                                }
                            )
                        except (sqlite3.Error, ValueError) as exc:
                            try:
                                if server_ref._conn.in_transaction:
                                    server_ref._conn.execute("ROLLBACK")
                            except sqlite3.Error:
                                pass
                            results.append(
                                {
                                    "type": "error",
                                    "error": {
                                        "message": str(exc),
                                        "code": "SQLITE_ERROR",
                                    },
                                }
                            )
                            batch_failed = True
                            break

                    if not batch_failed:
                        try:
                            if server_ref._conn.in_transaction:
                                server_ref._conn.execute("COMMIT")
                        except sqlite3.Error as exc:
                            try:
                                if server_ref._conn.in_transaction:
                                    server_ref._conn.execute("ROLLBACK")
                            except sqlite3.Error:
                                pass
                            results = [
                                {
                                    "type": "error",
                                    "error": {
                                        "message": str(exc),
                                        "code": "SQLITE_ERROR",
                                    },
                                }
                            ]

                self._record_log(
                    role=role,
                    method="POST",
                    path=path,
                    status=200,
                    sqls=sqls,
                    raw_body=raw_body,
                )
                self._send_json(
                    200,
                    {
                        "baton": None,
                        "base_url": None,
                        "results": results,
                    },
                )

        self._httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.port = int(self._httpd.server_address[1])
        self._thread = threading.Thread(
            target=self._httpd.serve_forever, name="MockTursoServer", daemon=True
        )
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
            except Exception:
                pass
            try:
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None

        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None  # type: ignore[assignment]

        if self._owns_temp_dir and self._temp_dir and os.path.isdir(self._temp_dir):
            shutil.rmtree(self._temp_dir, ignore_errors=True)
            self._temp_dir = None

    def query_db(self, sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
        with self._lock:
            cur = self._conn.execute(sql, params)
            return cur.fetchall()

    def mutate_db(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                self._conn.execute(sql, params)
                self._conn.execute("COMMIT")
            except Exception:
                if self._conn.in_transaction:
                    self._conn.execute("ROLLBACK")
                raise

    def inject_http_error(
        self,
        status_code: int,
        body: dict[str, Any] | None = None,
        count: int = 1,
    ) -> None:
        payload = body if body is not None else {"error": f"Injected HTTP {status_code}"}
        with self._lock:
            for _ in range(max(1, int(count))):
                self._http_faults.append((int(status_code), dict(payload)))

    def inject_hrana_error(
        self,
        message: str,
        code: str = "SQLITE_ERROR",
        count: int = 1,
    ) -> None:
        with self._lock:
            for _ in range(max(1, int(count))):
                self._hrana_faults.append((str(message), str(code)))

    def clear_logs(self) -> None:
        with self._lock:
            self.request_log.clear()
