"""
utils/turso_client.py - Standart Kütüphane Tabanlı Turso Hrana HTTP v2 İstemcisi
Sadece urllib.request, json, base64, math vb. stdlib modülleri kullanır.
"""

from __future__ import annotations

import base64
import binascii
import json
import math
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Sequence

_INT64_MIN = -(2**63)
_INT64_MAX = (2**63) - 1


class TursoError(Exception):
    """Turso istemcisi temel hata sınıfı."""


class TursoHTTPError(TursoError):
    """HTTP durum kodu hatası (token asla hata mesajına eklenmez)."""

    def __init__(self, message: str, status_code: int, body: str = "") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.body = body


class TursoQueryError(TursoError):
    """Turso Hrana SQL yürütme hatası."""

    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.sql_message = message


def normalize_turso_url(url: str) -> str:
    """
    Turso veritabanı URL'sini normalleştirir:
    - libsql:// -> https://
    - https:// ve http:// (yerel test sunucusu) korunur
    - Sondaki '/' ve varsa '/v2/pipeline' tekilleştirilerek temel URL döndürülür.
    """
    if not isinstance(url, str):
        raise ValueError("Turso URL metin olmalıdır.")
    raw = url.strip().rstrip("/")
    if not raw:
        raise ValueError("Turso URL boş olamaz.")

    parsed = urllib.parse.urlsplit(raw)
    scheme = (parsed.scheme or "").lower()
    if scheme == "libsql":
        scheme = "https"
    elif scheme not in ("https", "http"):
        raise ValueError(
            f"Desteklenmeyen Turso URL şeması: '{parsed.scheme}'. "
            "libsql://, https:// veya http:// kullanın."
        )

    if not parsed.netloc:
        raise ValueError("Geçersiz Turso URL: sunucu adresi bulunamadı.")

    path = (parsed.path or "").rstrip("/")
    if path.endswith("/v2/pipeline"):
        path = path[: -len("/v2/pipeline")].rstrip("/")

    return urllib.parse.urlunsplit((scheme, parsed.netloc, path, "", ""))


def build_pipeline_url(url: str) -> str:
    """Verilen Turso URL'sinden tekilleştirilmiş `/v2/pipeline` uç noktasını üretir."""
    return f"{normalize_turso_url(url)}/v2/pipeline"


def encode_hrana_arg(value: Any) -> dict[str, Any]:
    """Python değerini Turso Hrana v2 tipli argüman sözlüğüne dönüştürür."""
    if value is None:
        return {"type": "null"}
    # bool MUST be checked before int because isinstance(True, int) is True in Python
    if isinstance(value, bool):
        return {"type": "integer", "value": "1" if value else "0"}
    if isinstance(value, int):
        if value < _INT64_MIN or value > _INT64_MAX:
            raise ValueError(f"Tamsayı 64-bit işaretli sınır dışında: {value}")
        return {"type": "integer", "value": str(value)}
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("NaN veya sonsuz float değeri Hrana argümanı olamaz.")
        return {"type": "float", "value": value}
    if isinstance(value, str):
        return {"type": "text", "value": value}
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {
            "type": "blob",
            "base64": base64.b64encode(bytes(value)).decode("ascii"),
        }
    raise TypeError(f"Desteklenmeyen Hrana argüman tipi: {type(value).__name__}")


def decode_hrana_cell(cell: dict[str, Any]) -> Any:
    """Turso Hrana v2 hücre sözlüğünü Python değerine dönüştürür."""
    if not isinstance(cell, dict):
        raise TursoError("Geçersiz Hrana hücre biçimi.")
    ctype = cell.get("type")
    if ctype == "null":
        return None
    if ctype == "integer":
        return int(cell["value"])
    if ctype == "float":
        return float(cell["value"])
    if ctype == "text":
        return str(cell.get("value", ""))
    if ctype == "blob":
        b64 = str(cell.get("base64", "")).strip()
        if not b64:
            return b""
        pad_len = (-len(b64)) % 4
        if pad_len == 3:
            raise TursoError("Geçersiz Hrana blob base64 uzunluğu.")
        try:
            return base64.b64decode(b64 + ("=" * pad_len))
        except (binascii.Error, ValueError) as exc:
            raise TursoError("Hrana blob base64 çözülemedi.") from exc
    raise TursoError(f"Bilinmeyen Hrana hücre tipi: {ctype!r}")


class TursoClient:
    """Turso Hrana HTTP v2 (`/v2/pipeline`) istemcisi."""

    def __init__(self, url: str, token: str, timeout: float = 15.0) -> None:
        if not isinstance(token, str) or not token.strip():
            raise ValueError("Turso token boş olamaz.")
        if timeout is None or timeout <= 0:
            raise ValueError("Timeout pozitif bir sayı olmalıdır.")

        self.base_url = normalize_turso_url(url)
        self.pipeline_url = build_pipeline_url(self.base_url)
        self._token = token.strip()
        self.timeout = float(timeout)

    def __repr__(self) -> str:
        return f"TursoClient(base_url={self.base_url!r}, timeout={self.timeout!r})"

    def execute_batch(
        self, statements: Sequence[str | tuple[str, Sequence[Any]]]
    ) -> list[dict[str, Any]]:
        """
        Birden fazla SQL ifadesini tek bir Hrana `/v2/pipeline` isteğiyle yürütür.
        """
        if not statements:
            return []

        requests_list: list[dict[str, Any]] = []
        for stmt in statements:
            if isinstance(stmt, str):
                sql, args = stmt, ()
            elif isinstance(stmt, (tuple, list)) and len(stmt) == 2:
                sql, args = stmt[0], stmt[1]
            else:
                raise TypeError("Her ifade 'sql' veya '(sql, args)' biçiminde olmalıdır.")

            if not isinstance(sql, str) or not sql.strip():
                raise ValueError("SQL ifadesi boş olamaz.")

            encoded_args = [encode_hrana_arg(a) for a in (args or ())]
            requests_list.append(
                {
                    "type": "execute",
                    "stmt": {
                        "sql": sql,
                        "args": encoded_args,
                    },
                }
            )

        requests_list.append({"type": "close"})
        body_bytes = json.dumps(
            {"requests": requests_list},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")

        req = urllib.request.Request(
            self.pipeline_url,
            data=body_bytes,
            method="POST",
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "KCM-Muhasebe/1.0",
            },
        )

        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw_resp = resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="replace")[:300]
            except Exception:
                err_body = ""
            if self._token and self._token in err_body:
                err_body = err_body.replace(self._token, "***")
            raise TursoHTTPError(
                f"Turso HTTP hatası ({exc.code})",
                status_code=int(exc.code),
                body=err_body,
            ) from exc
        except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
            msg = str(exc)
            if self._token and self._token in msg:
                msg = msg.replace(self._token, "***")
            raise TursoError(f"Turso bağlantı hatası ({type(exc).__name__}): {msg}") from exc

        try:
            payload = json.loads(raw_resp)
        except json.JSONDecodeError as exc:
            raise TursoError("Turso sunucusundan geçersiz JSON yanıtı alındı.") from exc

        results = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(results, list) or len(results) < len(statements):
            raise TursoError("Turso yanıtındaki 'results' listesi eksik veya hatalı.")

        parsed_results: list[dict[str, Any]] = []
        for idx in range(len(statements)):
            item = results[idx]
            if not isinstance(item, dict):
                raise TursoError("Geçersiz Hrana sonuç öğesi.")

            item_type = item.get("type")
            if item_type == "error":
                err = item.get("error") or {}
                err_msg = str(err.get("message") or "Turso SQL yürütme hatası")
                if self._token and self._token in err_msg:
                    err_msg = err_msg.replace(self._token, "***")
                raise TursoQueryError(err_msg, code=err.get("code"))
            if item_type != "ok":
                raise TursoError(f"Beklenmeyen Hrana sonuç tipi: {item_type!r}")

            result_obj = (item.get("response") or {}).get("result") or {}
            raw_cols = result_obj.get("cols") or []
            cols = [
                str(c.get("name") or f"col_{col_i}") if isinstance(c, dict) else f"col_{col_i}"
                for col_i, c in enumerate(raw_cols)
            ]
            raw_rows = result_obj.get("rows") or []
            rows = [
                [decode_hrana_cell(cell) for cell in row]
                for row in raw_rows
            ]
            dicts = [dict(zip(cols, row)) for row in rows]
            parsed_results.append(
                {
                    "cols": cols,
                    "rows": rows,
                    "dicts": dicts,
                    "affected_row_count": int(result_obj.get("affected_row_count") or 0),
                    "last_insert_rowid": result_obj.get("last_insert_rowid"),
                }
            )

        return parsed_results

    def execute(self, sql: str, args: Sequence[Any] | None = None) -> dict[str, Any]:
        """Tek bir SQL ifadesini yürütür."""
        return self.execute_batch([(sql, tuple(args) if args is not None else ())])[0]

    def test_connection(self) -> tuple[bool, str]:
        """Turso bağlantısını ve yetki token'ını `SELECT 1` ile sınar."""
        try:
            self.execute("SELECT 1")
            return True, "Turso bağlantısı başarılı."
        except Exception as exc:
            return False, str(exc)

    def ensure_remote_schema(self) -> None:
        """Uzak Turso veritabanında şifreli eşitleme tablolarını oluşturur."""
        self.execute_batch(
            [
                (
                    "CREATE TABLE IF NOT EXISTS sync_snapshots ("
                    "id TEXT PRIMARY KEY, "
                    "schema_version INTEGER, "
                    "updated_at TEXT, "
                    "sha256 TEXT, "
                    "nonce BLOB, "
                    "payload BLOB"
                    ")"
                ),
                (
                    "CREATE TABLE IF NOT EXISTS encrypted_pdf_meta ("
                    "path_hash TEXT PRIMARY KEY, "
                    "sha256 TEXT, "
                    "total_chunks INTEGER, "
                    "size_bytes INTEGER, "
                    "updated_at TEXT"
                    ")"
                ),
                (
                    "CREATE TABLE IF NOT EXISTS encrypted_pdf_chunks ("
                    "path_hash TEXT, "
                    "chunk_index INTEGER, "
                    "nonce BLOB, "
                    "payload BLOB, "
                    "PRIMARY KEY (path_hash, chunk_index)"
                    ")"
                ),
            ]
        )
