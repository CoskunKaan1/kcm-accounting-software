"""Shared isolated desktop fixtures, synthetic PDF/DB builders, and PyQt6 test helpers."""

from __future__ import annotations

import contextlib
import gc
import hashlib
import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timedelta
from typing import Any, Iterator

from constants import DEFAULT_COMMISSION_RATES, DEFAULT_WHATSAPP_TEMPLATES
from database.db import Database
from utils.formatting import hash_pin

try:
    import keyring as _keyring_mod
    from keyring.backend import KeyringBackend as _BaseKeyringBackend
except ImportError:  # pragma: no cover - fallback when keyring is not installed
    _keyring_mod = None
    _BaseKeyringBackend = object


class MemoryKeyringBackend(_BaseKeyringBackend):  # type: ignore[misc]
    """In-memory keyring backend safe for isolated desktop and UI tests."""

    priority = 1.0

    def __init__(self, fail_on_op: bool = False) -> None:
        self.data: dict[tuple[str, str], str] = {}
        self.fail_on_op: bool = fail_on_op

    def _check_fail(self) -> None:
        if self.fail_on_op:
            raise RuntimeError("Simulated keyring backend failure")

    def get_password(self, service: str, key: str) -> str | None:
        self._check_fail()
        return self.data.get((service, key))

    def set_password(self, service: str, key: str, value: str) -> None:
        self._check_fail()
        self.data[(service, key)] = str(value)

    def delete_password(self, service: str, key: str) -> None:
        self._check_fail()
        self.data.pop((service, key), None)


@contextlib.contextmanager
def use_memory_keyring(
    backend: MemoryKeyringBackend | None = None,
) -> Iterator[MemoryKeyringBackend]:
    """Temporarily bind Python's global `keyring` module to an in-memory backend."""
    mem = backend if backend is not None else MemoryKeyringBackend()
    if _keyring_mod is None:
        yield mem
        return

    previous = _keyring_mod.get_keyring()
    _keyring_mod.set_keyring(mem)
    try:
        yield mem
    finally:
        _keyring_mod.set_keyring(previous)


class IsolatedDesktopWorkspace:
    """Context manager providing a temporary DB file, archive_dir, and MemoryKeyringBackend."""

    def __init__(self, in_memory: bool = False) -> None:
        self._in_memory = in_memory
        self.temp_dir: str = ""
        self.db_path: str = ":memory:" if in_memory else ""
        self.archive_dir: str = ""
        self.db: Database | None = None
        self.keyring = MemoryKeyringBackend()

    def __enter__(self) -> IsolatedDesktopWorkspace:
        self.temp_dir = tempfile.mkdtemp(prefix="kcm_e2e_ws_")
        self.archive_dir = os.path.join(self.temp_dir, "policy_pdfs")
        os.makedirs(self.archive_dir, exist_ok=True)
        if not self._in_memory:
            self.db_path = os.path.join(self.temp_dir, "customers.db")
        self.db = Database(self.db_path, archive_dir=self.archive_dir)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if self.db is not None:
            try:
                self.db.close()
            except Exception:
                pass
            self.db = None
        if self.temp_dir and os.path.isdir(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)
            self.temp_dir = ""


def make_pdf_bytes(size_bytes: int, seed: bytes = b"KCM-PDF") -> bytes:
    """Generate deterministic PDF bytes of exact `size_bytes` length."""
    if size_bytes < 0:
        raise ValueError("size_bytes must be non-negative")
    if size_bytes == 0:
        return b""

    header = b"%PDF-1.4\n"
    footer = b"\n%%EOF\n"
    if size_bytes < 16:
        pattern = (header + seed) * ((size_bytes // (len(header) + len(seed))) + 1)
        return pattern[:size_bytes]

    body_len = size_bytes - len(header) - len(footer)
    chunks: list[bytes] = []
    counter = 0
    remaining = body_len
    while remaining > 0:
        digest = hashlib.sha256(seed + counter.to_bytes(4, "big")).digest()
        take = min(remaining, len(digest))
        chunks.append(digest[:take])
        remaining -= take
        counter += 1
    result = header + b"".join(chunks) + footer
    assert len(result) == size_bytes
    return result


_TR_FIRST_NAMES = [
    "İbrahim",
    "Şule",
    "Çağlar",
    "Gökhan",
    "Ümit",
    "Özgür",
    "Işıl",
    "Ayşe",
    "Mehmet",
    "Fatma",
]
_TR_LAST_NAMES = [
    "Şahin",
    "Öztürk",
    "Çelik",
    "Güneş",
    "Yıldırım",
    "Aydın",
    "Kılıç",
    "Ünal",
    "Işık",
    "Coşkun",
]
_COMPANIES = ["Allianz Sigorta", "AXA Sigorta", "HDI Sigorta", "Sompo Sigorta", "Türkiye Sigorta"]
_POLICY_TYPES = ["Kasko", "Trafik Sigortası", "DASK", "Konut Sigortası", "Sağlık Sigortası"]
_CURRENCIES = ["TRY", "USD", "EUR", "GBP"]


def seed_full_agency_db(
    db: Database,
    customer_count: int = 5,
    with_pdfs: bool = True,
    tmp_dir: str | None = None,
) -> dict[str, Any]:
    """
    Populate `db` with realistic Turkish insurance agency records, safe settings,
    sensitive local settings (PIN hash, backup/TCMB prefs), exchange rates, and PDFs.
    """
    agency_profile = {
        "agency_name": "KCM Anadolu Sigorta Acenteliği",
        "levha_no": "T2026-9988",
        "tax_office": "Kadıköy Vergi Dairesi",
        "tax_no": "1234567890",
        "phone": "0216 555 44 33",
        "address": "Bağdat Cad. No:42 Kadıköy / İstanbul",
        "pdf_footer": "KCM Sigorta — Güvenceniz Bizimle",
    }
    db.save_agency_profile(agency_profile)

    safe_settings = {
        "monthly_target": "250000.00",
        "notification_days": "30",
        "critical_days": "7",
        "tcmb_rate_type": "forex_selling",
        "default_policy_currency": "TRY",
        "custom_companies_json": json.dumps(_COMPANIES, ensure_ascii=False),
        "custom_policy_types_json": json.dumps(_POLICY_TYPES, ensure_ascii=False),
        "commission_rates_json": json.dumps(DEFAULT_COMMISSION_RATES, ensure_ascii=False),
        "whatsapp_templates_json": json.dumps(
            {k: list(v) for k, v in DEFAULT_WHATSAPP_TEMPLATES.items()},
            ensure_ascii=False,
        ),
    }
    for k, v in safe_settings.items():
        db.set_setting(k, v)

    pin_hash_value = hash_pin("4321")
    sensitive_values = {
        "pin_hash": pin_hash_value,
        "pin_enabled": "1",
        "auto_backup_on_close": "1",
        "max_backups": "20",
        "auto_fetch_tcmb": "1",
    }
    for k, v in sensitive_values.items():
        db.set_setting(k, v)

    db.save_exchange_rates(
        [
            {
                "currency": "USD",
                "name": "ABD DOLARI",
                "forex_buying": 34.10,
                "forex_selling": 34.30,
                "banknote_selling": 34.45,
            },
            {
                "currency": "EUR",
                "name": "EURO",
                "forex_buying": 37.20,
                "forex_selling": 37.45,
                "banknote_selling": 37.60,
            },
            {
                "currency": "GBP",
                "name": "İNGİLİZ STERLİNİ",
                "forex_buying": 43.50,
                "forex_selling": 43.80,
                "banknote_selling": 44.00,
            },
        ],
        "26.11.2026",
    )

    owns_tmp = tmp_dir is None and with_pdfs
    src_tmp = tempfile.mkdtemp(prefix="kcm_seed_pdfs_") if owns_tmp else tmp_dir

    customer_ids: list[int] = []
    transaction_ids: list[int] = []
    external_policy_ids: list[int] = []
    document_ids: list[int] = []
    pdf_paths: list[str] = []
    canary_pii: list[str] = []

    now = datetime.now()
    rates_map = {"TRY": 1.0, "USD": 34.30, "EUR": 37.45, "GBP": 43.80}

    try:
        for idx in range(customer_count):
            if idx == 0:
                first_name = "İbrahim"
                last_name = "Şahin"
                tc_no = "10000000146"
                phone = "05321112233"
                plate = "34 KCM 99"
                ruhsat = "AB 100001"
                address = "Şişli / İstanbul"
                notes = "Özel VIP müşteri — İıŞşĞğÜüÖöÇç"
            else:
                first_name = _TR_FIRST_NAMES[idx % len(_TR_FIRST_NAMES)]
                last_name = _TR_LAST_NAMES[(idx * 3) % len(_TR_LAST_NAMES)]
                tc_no = f"{10000000146 + idx:011d}"
                phone = f"0532{1112233 + idx:07d}"
                plate = f"{(34 + (idx % 47)):02d} TR {(100 + idx):03d}"
                ruhsat = f"RH {100000 + idx}"
                address = f"Mahalle {idx + 1}, Cadde Şahin, İstanbul"
                notes = f"Not #{idx + 1} Türkçe karakterler: İıŞşĞğÜüÖöÇç"

            cid = db.add_customer(
                first_name,
                last_name,
                tc_no,
                phone,
                address,
                notes,
                0.0,
                plate_no=plate,
                ruhsat_no=ruhsat,
            )
            customer_ids.append(cid)
            if idx < 3:
                canary_pii.extend([first_name, last_name, tc_no, phone, plate])

            curr = _CURRENCIES[idx % len(_CURRENCIES)]
            orig_amt = 1000.0 + (idx * 150.0)
            ex_rate = rates_map[curr]
            base_amt = round(orig_amt * ex_rate, 2)
            end_d = (now + timedelta(days=(idx % 40) - 5)).strftime("%Y-%m-%d")
            comp = _COMPANIES[idx % len(_COMPANIES)]
            ptype = _POLICY_TYPES[idx % len(_POLICY_TYPES)]
            pol_no = f"POL-{2026000 + idx}"

            tx_id = db.add_transaction(
                cid,
                orig_amt,
                f"{ptype} Poliçe #{idx + 1}",
                "expense",
                "card",
                policy_type=ptype,
                insurance_company=comp,
                policy_no=pol_no,
                plate_no=plate,
                end_date=end_d,
                ruhsat_no=ruhsat,
                currency=curr,
                original_amount=orig_amt,
                exchange_rate=ex_rate,
                installment_count=2 if idx < 5 else 1,
            )
            transaction_ids.append(tx_id)

            if idx == 0:
                insts = db.get_installments(tx_id)
                if insts:
                    db.mark_installment_paid(
                        insts[0][0], create_income_tx=True, payment_type="card"
                    )

            # Seed PDFs for first few customers so even large customer_count=320 runs fast
            if with_pdfs and src_tmp and idx < 2:
                pdf_size = 12_288 if idx == 0 else 530_000
                pdf_file = os.path.join(src_tmp, f"musteri_{idx}_police.pdf")
                with open(pdf_file, "wb") as f:
                    f.write(make_pdf_bytes(pdf_size, seed=f"CUST-{idx}".encode("ascii")))
                doc_id = db.add_customer_document(
                    cid,
                    pdf_file,
                    title=f"[{plate}] {ptype}",
                    transaction_id=tx_id,
                    plate_no=plate,
                    policy_type=ptype,
                    policy_no=pol_no,
                )
                document_ids.append(doc_id)
                doc_row = db.get_customer_document(doc_id)
                if doc_row and doc_row.get("rel_path"):
                    pdf_paths.append(doc_row["rel_path"])

        # Seed external policies
        ext_count = min(max(1, customer_count), 3)
        for eidx in range(ext_count):
            ext_src = None
            if with_pdfs and src_tmp and eidx == 0:
                ext_src = os.path.join(src_tmp, f"dis_police_{eidx}.pdf")
                with open(ext_src, "wb") as f:
                    f.write(make_pdf_bytes(8192, seed=f"EXT-{eidx}".encode("ascii")))

            ext_name = f"Çetin Özgür {eidx + 1}"
            ext_tc = f"990000000{eidx:02d}"
            ext_phone = f"053599900{eidx:02d}"
            ext_plate = f"06 EXT {eidx + 10}"
            if eidx == 0:
                canary_pii.extend([ext_name, ext_tc, ext_phone, ext_plate])

            ep_id = db.add_external_policy(
                ext_name,
                tc_no=ext_tc,
                phone=ext_phone,
                plate_no=ext_plate,
                ruhsat_no=f"EX {eidx + 10}",
                chassis_no=f"CHS{eidx + 1000}",
                insurance_company=_COMPANIES[(eidx + 1) % len(_COMPANIES)],
                policy_type=_POLICY_TYPES[(eidx + 1) % len(_POLICY_TYPES)],
                policy_no=f"EXT-POL-{eidx + 1}",
                issue_date=now.strftime("%Y-%m-%d"),
                end_date=(now + timedelta(days=10 + eidx * 15)).strftime("%Y-%m-%d"),
                premium=2500.0 + eidx * 500.0,
                notes="Rakip acente dış poliçesi",
                currency="TRY",
                source_pdf_path=ext_src,
            )
            external_policy_ids.append(ep_id)
            row = db.conn.execute(
                "SELECT pdf_rel_path FROM external_policies WHERE id = ?", (ep_id,)
            ).fetchone()
            if row and row[0]:
                pdf_paths.append(row[0])
    finally:
        if owns_tmp and src_tmp and os.path.isdir(src_tmp):
            shutil.rmtree(src_tmp, ignore_errors=True)

    return {
        "customer_ids": customer_ids,
        "transaction_ids": transaction_ids,
        "external_policy_ids": external_policy_ids,
        "document_ids": document_ids,
        "pdf_paths": pdf_paths,
        "canary_pii": canary_pii,
        "pin_hash_value": pin_hash_value,
        "sensitive_values": sensitive_values,
        "agency_profile": agency_profile,
        "safe_settings": safe_settings,
    }


_QAPP = None


def get_qapp():
    """Set offscreen Qt platform and return singleton QApplication."""
    global _QAPP
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6 import QtWidgets

    app = QtWidgets.QApplication.instance()
    if app is None:
        _QAPP = QtWidgets.QApplication([])
        app = _QAPP
    else:
        _QAPP = app
    return app


def assert_no_unescaped_ampersands(widget) -> None:
    """Assert every QPushButton in `widget` escapes `&` as `&&`."""
    from PyQt6 import QtWidgets

    buttons: list[QtWidgets.QPushButton] = []
    if isinstance(widget, QtWidgets.QPushButton):
        buttons.append(widget)
    buttons.extend(widget.findChildren(QtWidgets.QPushButton))

    pattern = re.compile(r"(?<!&)&(?!&)")
    for btn in buttons:
        txt = btn.text()
        if pattern.search(txt):
            raise AssertionError(
                f"Unescaped single '&' mnemonic found in QPushButton text: {txt!r}"
            )


def dispose_qthread(worker, wait_ms: int = 5000) -> None:
    """Wait for a QThread worker to finish and schedule safe Qt deletion."""
    if worker is None:
        return
    try:
        if worker.isRunning():
            worker.wait(wait_ms)
    except RuntimeError:
        pass
    try:
        worker.deleteLater()
    except RuntimeError:
        pass
    try:
        get_qapp().processEvents()
    except Exception:
        pass


def dispose_main_window(win) -> None:
    """Close, drain Qt timers/workers/DeferredDelete events, and GC a MainWindow before temp cleanup."""
    if win is None:
        return
    app = get_qapp()
    try:
        if hasattr(win, "toast") and getattr(win.toast, "toasts", None):
            for t in list(win.toast.toasts):
                try:
                    t.close_toast()
                except Exception:
                    pass
    except Exception:
        pass
    try:
        win.close()
    except Exception:
        pass
    app.processEvents()
    for worker_attr in ("_tcmb_worker", "_turso_test_worker", "_cloud_sync_worker"):
        try:
            w = getattr(win, worker_attr, None)
        except Exception:
            w = None
        if w is not None:
            dispose_qthread(w, wait_ms=5000)
    try:
        win.deleteLater()
    except RuntimeError:
        pass
    app.processEvents()
    gc.collect()
    app.processEvents()
