"""
utils/cloud_sync.py - Masaüstü -> Turso Tek Yönlü Sıfır-Bilgi Bulut Eşitleme Motoru
Kimlik bilgisi saklama (Windows Credential Manager / keyring), arındırılmış anlık görüntü
derleme, artımlı 512 KB PDF parçalama/temizleme ve lazy PyQt6 QThread işçisi sağlar.
"""

from __future__ import annotations

import gzip
import json
import math
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from utils.crypto_sync import (
    CHUNK_SIZE,
    decode_master_key,
    encrypt_bytes,
    hash_rel_path,
    sha256_bytes,
)
from utils.logger import get_logger
from utils.turso_client import TursoClient, normalize_turso_url

logger = get_logger(__name__)

KEYRING_SERVICE = "KCM_Muhasebe_CloudSync"
CREDENTIAL_KEYS = ("turso_url", "rw_token", "ro_token", "master_key")
SNAPSHOT_SCHEMA_VERSION = 1

# PROJECT.md § Interface Contracts #3 ile uyumlu güvenli ayar izin listesi.
# pin_hash, pin_enabled, yerel yedekleme ve bulut gizli bilgileri ASLA dışa aktarılmaz.
SAFE_SETTING_KEYS: tuple[str, ...] = (
    "monthly_target",
    "notification_days",
    "critical_days",
    "tcmb_rate_type",
    "default_policy_currency",
    "custom_companies_json",
    "custom_policy_types_json",
    "commission_rates_json",
    "whatsapp_templates_json",
)

_CHUNK_BATCH_SIZE = 4


class CredentialStore:
    """Enjekte edilebilir kimlik bilgisi saklama arayüzü."""

    def get(self, service: str, key: str) -> str | None:  # pragma: no cover - interface
        raise NotImplementedError

    def set(self, service: str, key: str, value: str) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def delete(self, service: str, key: str) -> None:  # pragma: no cover - interface
        raise NotImplementedError


class KeyringCredentialStore(CredentialStore):
    """Windows Credential Manager / sistem keyring arka ucu."""

    def __init__(self, backend: Any = None) -> None:
        self._backend = backend

    def _keyring(self) -> Any:
        if self._backend is not None:
            return self._backend
        import keyring

        return keyring

    def get(self, service: str, key: str) -> str | None:
        return self._keyring().get_password(service, key)

    def set(self, service: str, key: str, value: str) -> None:
        self._keyring().set_password(service, key, value)

    def delete(self, service: str, key: str) -> None:
        kr = self._keyring()
        try:
            kr.delete_password(service, key)
        except Exception as exc:
            # keyring.errors.PasswordDeleteError veya bulunamayan kayıt hatalarını yut
            exc_name = type(exc).__name__
            if "PasswordDeleteError" in exc_name or "not found" in str(exc).lower():
                return
            raise


class InMemoryCredentialStore(CredentialStore):
    """Birim testleri için bellek içi kimlik bilgisi deposu."""

    def __init__(self, initial: dict[tuple[str, str], str] | None = None) -> None:
        self._data: dict[tuple[str, str], str] = dict(initial or {})

    def get(self, service: str, key: str) -> str | None:
        return self._data.get((service, key))

    def set(self, service: str, key: str, value: str) -> None:
        self._data[(service, key)] = value

    def delete(self, service: str, key: str) -> None:
        self._data.pop((service, key), None)


@dataclass
class CloudCredentials:
    """Masaüstü bulut eşitleme kimlik bilgileri."""

    turso_url: str = ""
    rw_token: str = ""
    ro_token: str = ""
    master_key: str = ""

    def __repr__(self) -> str:
        return (
            "CloudCredentials("
            f"turso_url={self.turso_url!r}, "
            f"rw_token={'***' if self.rw_token else ''!r}, "
            f"ro_token={'***' if self.ro_token else ''!r}, "
            f"master_key={'***' if self.master_key else ''!r}"
            ")"
        )

    def is_sync_configured(self) -> bool:
        if not (self.turso_url.strip() and self.rw_token.strip() and self.master_key.strip()):
            return False
        try:
            normalize_turso_url(self.turso_url)
            decode_master_key(self.master_key)
            return True
        except ValueError:
            return False

    def is_pairing_configured(self) -> bool:
        if not (self.turso_url.strip() and self.ro_token.strip() and self.master_key.strip()):
            return False
        try:
            normalize_turso_url(self.turso_url)
            decode_master_key(self.master_key)
            return True
        except ValueError:
            return False


def _resolve_store(store: CredentialStore | None) -> CredentialStore:
    return store if store is not None else KeyringCredentialStore()


def load_cloud_credentials(store: CredentialStore | None = None) -> CloudCredentials:
    """Kayıtlı bulut kimlik bilgilerini güvenli depodan okur."""
    backend = _resolve_store(store)
    values: dict[str, str] = {}
    for key in CREDENTIAL_KEYS:
        raw = backend.get(KEYRING_SERVICE, key)
        values[key] = raw.strip() if isinstance(raw, str) else ""
    return CloudCredentials(**values)


def save_cloud_credentials(
    creds: CloudCredentials | None = None,
    *,
    turso_url: str | None = None,
    rw_token: str | None = None,
    ro_token: str | None = None,
    master_key: str | None = None,
    store: CredentialStore | None = None,
) -> CloudCredentials:
    """Bulut kimlik bilgilerini güvenli depoya kaydeder; boş alanları siler."""
    backend = _resolve_store(store)
    if creds is not None:
        resolved = CloudCredentials(
            turso_url=(creds.turso_url or "").strip(),
            rw_token=(creds.rw_token or "").strip(),
            ro_token=(creds.ro_token or "").strip(),
            master_key=(creds.master_key or "").strip(),
        )
    else:
        resolved = CloudCredentials(
            turso_url=(turso_url or "").strip(),
            rw_token=(rw_token or "").strip(),
            ro_token=(ro_token or "").strip(),
            master_key=(master_key or "").strip(),
        )

    mapping = {
        "turso_url": resolved.turso_url,
        "rw_token": resolved.rw_token,
        "ro_token": resolved.ro_token,
        "master_key": resolved.master_key,
    }
    for key, val in mapping.items():
        if val:
            backend.set(KEYRING_SERVICE, key, val)
        else:
            backend.delete(KEYRING_SERVICE, key)

    return resolved


def clear_cloud_credentials(store: CredentialStore | None = None) -> None:
    """Tüm bulut kimlik bilgilerini güvenli depodan temizler."""
    backend = _resolve_store(store)
    for key in CREDENTIAL_KEYS:
        backend.delete(KEYRING_SERVICE, key)


def build_pairing_payload(
    turso_url: str | CloudCredentials,
    ro_token: str | None = None,
    master_key: str | None = None,
) -> dict[str, str]:
    """
    Mobil QR eşleştirme yükünü üretir.
    Yalnızca {"turso_url", "read_only_token", "master_key"} içerir;
    Read-Write token ASLA dahil edilmez.
    """
    if isinstance(turso_url, CloudCredentials):
        raw_url = turso_url.turso_url
        raw_ro = turso_url.ro_token if ro_token is None else ro_token
        raw_key = turso_url.master_key if master_key is None else master_key
    else:
        raw_url = turso_url
        raw_ro = ro_token or ""
        raw_key = master_key or ""

    normalized_url = normalize_turso_url(raw_url)
    clean_ro = raw_ro.strip() if isinstance(raw_ro, str) else ""
    if not clean_ro:
        raise ValueError("Mobil eşleştirme için Read-Only token zorunludur.")

    if isinstance(turso_url, CloudCredentials):
        clean_rw = (turso_url.rw_token or "").strip()
        if clean_rw and clean_ro == clean_rw:
            raise ValueError(
                "Güvenlik nedeniyle Read-Only token, Read-Write token ile aynı olamaz."
            )

    clean_key = raw_key.strip() if isinstance(raw_key, str) else ""
    decode_master_key(clean_key)

    return {
        "turso_url": normalized_url,
        "read_only_token": clean_ro,
        "master_key": clean_key,
    }


def build_pairing_payload_json(
    turso_url: str | CloudCredentials,
    ro_token: str | None = None,
    master_key: str | None = None,
) -> str:
    """QR koda yazılacak sıkıştırılmış JSON metnini döndürür."""
    payload = build_pairing_payload(turso_url, ro_token, master_key)
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _query_dicts(conn: Any, sql: str) -> list[dict[str, Any]]:
    cur = conn.execute(sql)
    col_names = [desc[0] for desc in (cur.description or ())]
    rows = cur.fetchall()
    return [dict(zip(col_names, row)) for row in rows]


def build_snapshot_dict(db: Any) -> dict[str, Any]:
    """
    SQLite veritabanından arındırılmış anlık görüntü sözlüğü derler.
    Çağıran iş parçacığında (caller thread) senkron çalıştırılmalıdır.
    """
    prof = db.get_agency_profile() or {}
    agency_profile = {
        "agency_name": prof.get("agency_name", "KCM Sigorta"),
        "agency_levha_no": prof.get("levha_no", ""),
        "agency_tax_office": prof.get("tax_office", ""),
        "agency_tax_no": prof.get("tax_no", ""),
        "agency_phone": prof.get("phone", ""),
        "agency_address": prof.get("address", ""),
        "agency_pdf_footer": prof.get("pdf_footer", "KCM Sigorta & Acente Yönetimi"),
    }

    all_settings = db.get_all_settings() or {}
    safe_settings = {
        key: all_settings[key]
        for key in SAFE_SETTING_KEYS
        if key in all_settings
    }

    customers = _query_dicts(
        db.conn,
        "SELECT id, first_name, last_name, tc_no, phone, address, notes, debt, "
        "plate_no, ruhsat_no FROM customers ORDER BY id ASC",
    )
    transactions = _query_dicts(
        db.conn,
        "SELECT id, customer_id, amount, description, transaction_type, payment_type, "
        "date, policy_type, insurance_company, policy_no, plate_no, end_date, ruhsat_no, "
        "COALESCE(is_adjustment, 0) AS is_adjustment, "
        "COALESCE(is_renewed, 0) AS is_renewed, "
        "COALESCE(NULLIF(currency, ''), 'TRY') AS currency, "
        "original_amount, "
        "COALESCE(exchange_rate, 1.0) AS exchange_rate, "
        "commission_rate, commission_amount, "
        "COALESCE(installment_count, 1) AS installment_count, "
        "parent_transaction_id FROM transactions ORDER BY id ASC",
    )
    external_policies = _query_dicts(
        db.conn,
        "SELECT id, customer_name, tc_no, phone, plate_no, ruhsat_no, chassis_no, "
        "insurance_company, policy_type, policy_no, issue_date, end_date, premium, "
        "notes, created_at, "
        "COALESCE(is_renewed, 0) AS is_renewed, "
        "COALESCE(NULLIF(currency, ''), 'TRY') AS currency, "
        "original_amount, "
        "COALESCE(exchange_rate, 1.0) AS exchange_rate, "
        "pdf_rel_path FROM external_policies ORDER BY id ASC",
    )
    policy_installments = _query_dicts(
        db.conn,
        "SELECT id, transaction_id, installment_no, due_date, amount, "
        "COALESCE(is_paid, 0) AS is_paid, paid_date, payment_tx_id "
        "FROM policy_installments ORDER BY id ASC",
    )
    customer_documents = _query_dicts(
        db.conn,
        "SELECT id, customer_id, transaction_id, doc_type, title, file_name, "
        "rel_path, file_size, created_at FROM customer_documents ORDER BY id ASC",
    )
    exchange_rates = _query_dicts(
        db.conn,
        "SELECT currency, name, forex_buying, forex_selling, banknote_selling, "
        "bulletin_date, updated_at FROM exchange_rates ORDER BY currency ASC",
    )

    return {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "exported_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "agency_profile": agency_profile,
        "settings": safe_settings,
        "customers": customers,
        "transactions": transactions,
        "external_policies": external_policies,
        "policy_installments": policy_installments,
        "customer_documents": customer_documents,
        "exchange_rates": exchange_rates,
    }


extract_snapshot_data = build_snapshot_dict


def collect_local_pdfs(db: Any) -> list[dict[str, str]]:
    """
    `customer_documents.rel_path` ve `external_policies.pdf_rel_path` yollarındaki
    geçerli yerel PDF dosyalarını çeker ve `path_hash` ile tekilleştirir.
    Çağıran iş parçacığında senkron çalıştırılmalıdır.
    """
    raw_paths: list[str] = []
    for sql in (
        "SELECT DISTINCT rel_path FROM customer_documents WHERE rel_path IS NOT NULL AND TRIM(rel_path) != ''",
        "SELECT DISTINCT pdf_rel_path FROM external_policies WHERE pdf_rel_path IS NOT NULL AND TRIM(pdf_rel_path) != ''",
    ):
        for row in db.conn.execute(sql).fetchall():
            if row and row[0]:
                raw_paths.append(str(row[0]))

    seen_hashes: set[str] = set()
    collected: list[dict[str, str]] = []

    for raw_rel in raw_paths:
        norm_rel = raw_rel.replace("\\", "/").strip().lstrip("/")
        if not norm_rel:
            continue
        path_hash = hash_rel_path(norm_rel)
        if path_hash in seen_hashes:
            continue

        abs_path = db.resolve_document_path(norm_rel)
        if not abs_path or not os.path.isfile(abs_path):
            logger.warning("Bulut eşitlemede eksik/geçersiz PDF atlandı (hash=%s)", path_hash[:12])
            continue

        seen_hashes.add(path_hash)
        collected.append(
            {
                "rel_path": norm_rel,
                "path_hash": path_hash,
                "abs_path": abs_path,
            }
        )

    return collected


def _sanitize_error_message(exc: Exception, creds: CloudCredentials | None = None) -> str:
    msg = f"{type(exc).__name__}: {exc}"
    if creds is not None:
        for secret in (creds.rw_token, creds.ro_token, creds.master_key):
            if secret and secret in msg:
                msg = msg.replace(secret, "***")
    return msg


def sync_prepared_data(
    snapshot_dict: dict[str, Any],
    local_pdfs: list[dict[str, str]],
    turso_url: str,
    rw_token: str,
    master_key: str,
    *,
    client: TursoClient | None = None,
    timeout: float = 15.0,
    progress_cb: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """
    Önceden çıkarılmış anlık görüntü ve PDF listesini şifreleyip Turso'ya yükler.
    SQLite bağlantısına erişmez; QThread içinde güvenle çalışır.
    """
    decode_master_key(master_key)
    active_client = client or TursoClient(turso_url, rw_token, timeout=timeout)

    if progress_cb:
        progress_cb("Uzak veritabanı şeması doğrulanıyor...")
    active_client.ensure_remote_schema()

    if progress_cb:
        progress_cb("Anlık görüntü şifreleniyor ve yükleniyor...")

    raw_json_bytes = json.dumps(
        snapshot_dict, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    snapshot_sha256 = sha256_bytes(raw_json_bytes)
    gz_bytes = gzip.compress(raw_json_bytes, compresslevel=6)
    snap_nonce, snap_payload = encrypt_bytes(gz_bytes, master_key)
    updated_at = str(
        snapshot_dict.get("exported_at")
        or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    )

    active_client.execute(
        "INSERT OR REPLACE INTO sync_snapshots "
        "(id, schema_version, updated_at, sha256, nonce, payload) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            "latest",
            int(snapshot_dict.get("schema_version") or SNAPSHOT_SCHEMA_VERSION),
            updated_at,
            snapshot_sha256,
            snap_nonce,
            snap_payload,
        ),
    )

    remote_meta_res = active_client.execute(
        "SELECT path_hash, sha256, total_chunks, size_bytes FROM encrypted_pdf_meta"
    )
    remote_meta: dict[str, dict[str, Any]] = {
        str(row["path_hash"]): row
        for row in remote_meta_res.get("dicts", [])
        if row.get("path_hash") is not None
    }

    pdf_uploaded = 0
    pdf_skipped = 0
    pdf_deleted = 0

    total_pdfs = len(local_pdfs)
    for idx, item in enumerate(local_pdfs, start=1):
        path_hash = item["path_hash"]
        abs_path = item["abs_path"]

        with open(abs_path, "rb") as f:
            raw_pdf = f.read()

        file_sha = sha256_bytes(raw_pdf)
        size_bytes = len(raw_pdf)
        total_chunks = math.ceil(size_bytes / CHUNK_SIZE) if size_bytes > 0 else 0

        existing = remote_meta.get(path_hash)
        if (
            existing is not None
            and existing.get("sha256") == file_sha
            and int(existing.get("total_chunks") or 0) == total_chunks
            and int(existing.get("size_bytes") or 0) == size_bytes
        ):
            pdf_skipped += 1
            continue

        if progress_cb:
            progress_cb(f"PDF yükleniyor ({idx}/{total_pdfs})...")

        chunk_stmts: list[tuple[str, tuple[Any, ...]]] = []
        for chunk_idx in range(total_chunks):
            start = chunk_idx * CHUNK_SIZE
            chunk_plain = raw_pdf[start : start + CHUNK_SIZE]
            chunk_nonce, chunk_payload = encrypt_bytes(chunk_plain, master_key)
            chunk_stmts.append(
                (
                    "INSERT OR REPLACE INTO encrypted_pdf_chunks "
                    "(path_hash, chunk_index, nonce, payload) VALUES (?, ?, ?, ?)",
                    (path_hash, chunk_idx, chunk_nonce, chunk_payload),
                )
            )

        for batch_start in range(0, len(chunk_stmts), _CHUNK_BATCH_SIZE):
            active_client.execute_batch(
                chunk_stmts[batch_start : batch_start + _CHUNK_BATCH_SIZE]
            )

        # Küçülen PDF'lerde kalan eski parçaları temizle ve meta kaydını EN SON yaz (çökme güvenliği)
        active_client.execute_batch(
            [
                (
                    "DELETE FROM encrypted_pdf_chunks WHERE path_hash = ? AND chunk_index >= ?",
                    (path_hash, total_chunks),
                ),
                (
                    "INSERT OR REPLACE INTO encrypted_pdf_meta "
                    "(path_hash, sha256, total_chunks, size_bytes, updated_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (path_hash, file_sha, total_chunks, size_bytes, updated_at),
                ),
            ]
        )
        pdf_uploaded += 1

    local_hashes = {item["path_hash"] for item in local_pdfs}
    stale_hashes = [ph for ph in remote_meta if ph not in local_hashes]
    if stale_hashes:
        if progress_cb:
            progress_cb("Silinen PDF kayıtları buluttan temizleniyor...")
        delete_stmts: list[tuple[str, tuple[Any, ...]]] = []
        for stale_hash in stale_hashes:
            delete_stmts.append(
                ("DELETE FROM encrypted_pdf_chunks WHERE path_hash = ?", (stale_hash,))
            )
            delete_stmts.append(
                ("DELETE FROM encrypted_pdf_meta WHERE path_hash = ?", (stale_hash,))
            )
        for batch_start in range(0, len(delete_stmts), 20):
            active_client.execute_batch(delete_stmts[batch_start : batch_start + 20])
        pdf_deleted = len(stale_hashes)

    customer_count = len(snapshot_dict.get("customers", []))
    transaction_count = len(snapshot_dict.get("transactions", []))
    external_policy_count = len(snapshot_dict.get("external_policies", []))

    logger.info(
        "Bulut eşitleme tamamlandı: customers=%d, tx=%d, ext=%d, pdf_uploaded=%d, pdf_skipped=%d, pdf_deleted=%d",
        customer_count,
        transaction_count,
        external_policy_count,
        pdf_uploaded,
        pdf_skipped,
        pdf_deleted,
    )

    return {
        "success": True,
        "synced_at": updated_at,
        "snapshot_sha256": snapshot_sha256,
        "customer_count": customer_count,
        "transaction_count": transaction_count,
        "external_policy_count": external_policy_count,
        "pdf_total": total_pdfs,
        "pdf_uploaded": pdf_uploaded,
        "pdf_skipped": pdf_skipped,
        "pdf_deleted": pdf_deleted,
    }


def sync_to_cloud(
    db: Any,
    creds: CloudCredentials | None = None,
    store: CredentialStore | None = None,
    client: TursoClient | None = None,
    timeout: float = 15.0,
    progress_cb: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """
    Veritabanı ve yerel PDF'leri senkron olarak Turso'ya eşitler.
    Hata durumunda istisna fırlatmaz; `{"success": False, "error": ...}` döndürür.
    """
    resolved_creds = creds if creds is not None else load_cloud_credentials(store)
    try:
        if client is None and not resolved_creds.is_sync_configured():
            return {
                "success": False,
                "error": "Bulut eşitleme kimlik bilgileri eksik veya geçersiz.",
            }
        if client is not None:
            decode_master_key(resolved_creds.master_key)

        snapshot_dict = build_snapshot_dict(db)
        local_pdfs = collect_local_pdfs(db)
        return sync_prepared_data(
            snapshot_dict,
            local_pdfs,
            resolved_creds.turso_url,
            resolved_creds.rw_token,
            resolved_creds.master_key,
            client=client,
            timeout=timeout,
            progress_cb=progress_cb,
        )
    except Exception as exc:
        safe_err = _sanitize_error_message(exc, resolved_creds)
        logger.warning("Bulut eşitleme başarısız: %s", safe_err)
        return {"success": False, "error": safe_err}


def create_cloud_sync_worker(
    db: Any,
    creds: CloudCredentials | None = None,
    store: CredentialStore | None = None,
    client: TursoClient | None = None,
    timeout: float = 15.0,
    parent: Any = None,
):
    """
    Arka planda bulut eşitlemesi yapan QThread işçisi oluşturur (lazy PyQt6 import).
    SQLite `check_same_thread=True` uyumluluğu için anlık görüntü ve PDF listesi
    çağıran iş parçacığında önceden çıkarılır.
    """
    from PyQt6 import QtCore

    resolved_creds = creds if creds is not None else load_cloud_credentials(store)
    prep_error: str | None = None
    snapshot_dict: dict[str, Any] | None = None
    local_pdfs: list[dict[str, str]] = []

    try:
        if client is None and not resolved_creds.is_sync_configured():
            prep_error = "Bulut eşitleme kimlik bilgileri eksik veya geçersiz."
        else:
            decode_master_key(resolved_creds.master_key)
            snapshot_dict = build_snapshot_dict(db)
            local_pdfs = collect_local_pdfs(db)
    except Exception as exc:
        prep_error = _sanitize_error_message(exc, resolved_creds)

    class CloudSyncWorker(QtCore.QThread):
        result_ready = QtCore.pyqtSignal(dict)
        progress_changed = QtCore.pyqtSignal(str)

        def run(self) -> None:
            if prep_error is not None or snapshot_dict is None:
                err = prep_error or "Anlık görüntü hazırlanamadı."
                logger.warning("Bulut eşitleme hazırlığı başarısız: %s", err)
                self.result_ready.emit({"success": False, "error": err})
                return

            try:
                res = sync_prepared_data(
                    snapshot_dict,
                    local_pdfs,
                    resolved_creds.turso_url,
                    resolved_creds.rw_token,
                    resolved_creds.master_key,
                    client=client,
                    timeout=timeout,
                    progress_cb=self.progress_changed.emit,
                )
            except Exception as exc:
                safe_err = _sanitize_error_message(exc, resolved_creds)
                logger.warning("Bulut eşitleme işçisi hatası: %s", safe_err)
                res = {"success": False, "error": safe_err}

            self.result_ready.emit(res)

    return CloudSyncWorker(parent)
