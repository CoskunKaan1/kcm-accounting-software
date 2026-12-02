import calendar
import json
import os
import re
import shutil
import sqlite3
import tempfile
from datetime import datetime, timedelta
from constants import (
    BACKUP_DIR,
    DB_NAME,
    DEFAULT_COMMISSION_RATES,
    DEFAULT_WHATSAPP_TEMPLATES,
    INSURANCE_COMPANIES,
    PDF_ARCHIVE_DIR,
    POLICY_TYPES,
    normalize_payment_type,
)
from utils.formatting import tr_lower, tr_upper
from utils.logger import get_logger

logger = get_logger(__name__)


def _add_months(dt_date, months: int):
    month = dt_date.month - 1 + months
    year = dt_date.year + month // 12
    month = month % 12 + 1
    day = min(dt_date.day, calendar.monthrange(year, month)[1])
    return dt_date.replace(year=year, month=month, day=day)


class Database:
    def __init__(self, db_path=DB_NAME, archive_dir=None):
        self.db_path = db_path
        self._owns_temp_archive = False
        if archive_dir:
            self.archive_dir = os.path.abspath(archive_dir)
        elif db_path == ":memory:":
            self.archive_dir = tempfile.mkdtemp(prefix="kcm_pdf_archive_")
            self._owns_temp_archive = True
        elif os.path.abspath(db_path) == os.path.abspath(DB_NAME):
            self.archive_dir = os.path.abspath(PDF_ARCHIVE_DIR)
        else:
            self.archive_dir = os.path.join(os.path.dirname(os.path.abspath(db_path)), "policy_pdfs")

        self.conn = sqlite3.connect(db_path)
        self.conn.execute("PRAGMA foreign_keys = ON")
        if db_path != ":memory:":
            try:
                self.conn.execute("PRAGMA journal_mode = WAL")
                self.conn.execute("PRAGMA busy_timeout = 5000")
            except sqlite3.Error as exc:
                logger.warning("SQLite WAL/busy_timeout ayarlanamadı: %s", exc)
        self.conn.create_function("TR_LOWER", 1, tr_lower)
        self._create_tables()
        self._migrate_schema()
        self._create_indexes()
        self._clean_and_sync()

    def _create_tables(self):
        self.conn.execute("""
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            first_name TEXT NOT NULL,
            last_name TEXT NOT NULL,
            tc_no TEXT UNIQUE,
            phone TEXT UNIQUE,
            address TEXT,
            notes TEXT,
            debt REAL DEFAULT 0,
            plate_no TEXT,
            ruhsat_no TEXT
        )""")

        self.conn.execute("""
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            description TEXT,
            transaction_type TEXT NOT NULL,
            payment_type TEXT NOT NULL,
            date TEXT NOT NULL,
            policy_type TEXT,
            insurance_company TEXT,
            policy_no TEXT,
            plate_no TEXT,
            end_date TEXT,
            ruhsat_no TEXT,
            is_adjustment INTEGER DEFAULT 0,
            is_renewed INTEGER DEFAULT 0,
            currency TEXT DEFAULT 'TRY',
            original_amount REAL,
            exchange_rate REAL DEFAULT 1.0,
            commission_rate REAL,
            commission_amount REAL,
            installment_count INTEGER DEFAULT 1,
            parent_transaction_id INTEGER REFERENCES transactions(id) ON DELETE SET NULL,
            FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE CASCADE
        )""")

        self.conn.execute("""
        CREATE TABLE IF NOT EXISTS external_policies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name TEXT NOT NULL,
            tc_no TEXT,
            phone TEXT,
            plate_no TEXT,
            ruhsat_no TEXT,
            chassis_no TEXT,
            insurance_company TEXT,
            policy_type TEXT,
            policy_no TEXT,
            issue_date TEXT,
            end_date TEXT NOT NULL,
            premium REAL DEFAULT 0,
            notes TEXT,
            created_at TEXT,
            is_renewed INTEGER DEFAULT 0,
            currency TEXT DEFAULT 'TRY',
            original_amount REAL,
            exchange_rate REAL DEFAULT 1.0
        )""")

        self.conn.execute("""
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )""")

        self.conn.execute("""
        CREATE TABLE IF NOT EXISTS exchange_rates (
            currency TEXT PRIMARY KEY,
            name TEXT,
            forex_buying REAL DEFAULT 1.0,
            forex_selling REAL DEFAULT 1.0,
            banknote_selling REAL DEFAULT 1.0,
            bulletin_date TEXT,
            updated_at TEXT
        )""")

        self.conn.execute("""
        CREATE TABLE IF NOT EXISTS policy_installments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            transaction_id INTEGER NOT NULL,
            installment_no INTEGER NOT NULL,
            due_date TEXT NOT NULL,
            amount REAL NOT NULL,
            is_paid INTEGER DEFAULT 0,
            paid_date TEXT,
            payment_tx_id INTEGER REFERENCES transactions(id) ON DELETE SET NULL,
            FOREIGN KEY (transaction_id) REFERENCES transactions (id) ON DELETE CASCADE
        )""")

        self.conn.execute("""
        CREATE TABLE IF NOT EXISTS customer_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL,
            transaction_id INTEGER REFERENCES transactions(id) ON DELETE SET NULL,
            doc_type TEXT DEFAULT 'Poliçe PDF',
            title TEXT NOT NULL,
            file_name TEXT NOT NULL,
            rel_path TEXT NOT NULL,
            file_size INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE CASCADE
        )""")
        self.conn.commit()

    def _migrate_schema(self):
        """Mevcut veritabanına sigorta, döviz, komisyon ve taksit sütunlarını ekler."""
        columns_to_add = [
            ("customers", "plate_no", "TEXT"),
            ("customers", "ruhsat_no", "TEXT"),
            ("transactions", "policy_type", "TEXT"),
            ("transactions", "insurance_company", "TEXT"),
            ("transactions", "policy_no", "TEXT"),
            ("transactions", "plate_no", "TEXT"),
            ("transactions", "end_date", "TEXT"),
            ("transactions", "ruhsat_no", "TEXT"),
            ("transactions", "is_adjustment", "INTEGER DEFAULT 0"),
            ("transactions", "is_renewed", "INTEGER DEFAULT 0"),
            ("transactions", "currency", "TEXT DEFAULT 'TRY'"),
            ("transactions", "original_amount", "REAL"),
            ("transactions", "exchange_rate", "REAL DEFAULT 1.0"),
            ("transactions", "commission_rate", "REAL"),
            ("transactions", "commission_amount", "REAL"),
            ("transactions", "installment_count", "INTEGER DEFAULT 1"),
            ("transactions", "parent_transaction_id", "INTEGER"),
            ("policy_installments", "payment_tx_id", "INTEGER"),
            ("external_policies", "is_renewed", "INTEGER DEFAULT 0"),
            ("external_policies", "currency", "TEXT DEFAULT 'TRY'"),
            ("external_policies", "original_amount", "REAL"),
            ("external_policies", "exchange_rate", "REAL DEFAULT 1.0"),
            ("external_policies", "pdf_rel_path", "TEXT"),
        ]
        for table, col, col_type in columns_to_add:
            cur = self.conn.execute(f"PRAGMA table_info({table})")
            existing_cols = {row[1] for row in cur.fetchall()}
            if col not in existing_cols:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}")
                self.conn.commit()

        # Geçmiş açılış / düzeltme kayıtlarını otomatik işaretle
        self.conn.execute("""
            UPDATE transactions
            SET is_adjustment = 1
            WHERE COALESCE(is_adjustment, 0) = 0
              AND description IN ('Açılış Borç Bakiyesi', 'Açılış Fazla Ödeme (Avans)', 'Bakiye Düzeltmesi')
        """)
        # Eski ödeme türü kodlarını kanonik forma çevir
        self.conn.execute("UPDATE transactions SET payment_type = 'card' WHERE payment_type = 'credit_card'")
        self.conn.execute("UPDATE transactions SET payment_type = 'transfer' WHERE payment_type = 'bank_transfer'")

        # Döviz alanları boş kalan geçmiş kayıtları baz kur TRY olarak doldur
        self.conn.execute("""
            UPDATE transactions
            SET currency = COALESCE(NULLIF(currency, ''), 'TRY'),
                original_amount = COALESCE(original_amount, amount),
                exchange_rate = COALESCE(exchange_rate, 1.0),
                installment_count = COALESCE(installment_count, 1)
            WHERE original_amount IS NULL OR currency IS NULL OR currency = '' OR exchange_rate IS NULL
        """)
        self.conn.execute("""
            UPDATE external_policies
            SET currency = COALESCE(NULLIF(currency, ''), 'TRY'),
                original_amount = COALESCE(original_amount, premium),
                exchange_rate = COALESCE(exchange_rate, 1.0)
            WHERE original_amount IS NULL OR currency IS NULL OR currency = '' OR exchange_rate IS NULL
        """)
        self.conn.commit()

    def _create_indexes(self):
        """Sık sorgulanan sütunlar için performans indekslerini oluşturur."""
        index_statements = [
            "CREATE INDEX IF NOT EXISTS idx_tx_customer ON transactions(customer_id)",
            "CREATE INDEX IF NOT EXISTS idx_tx_date ON transactions(date)",
            "CREATE INDEX IF NOT EXISTS idx_tx_end_date ON transactions(end_date)",
            "CREATE INDEX IF NOT EXISTS idx_ext_end_date ON external_policies(end_date)",
            "CREATE INDEX IF NOT EXISTS idx_inst_tx ON policy_installments(transaction_id)",
            "CREATE INDEX IF NOT EXISTS idx_inst_due ON policy_installments(due_date)",
            "CREATE INDEX IF NOT EXISTS idx_tx_parent ON transactions(parent_transaction_id)",
            "CREATE INDEX IF NOT EXISTS idx_inst_pay_tx ON policy_installments(payment_tx_id)",
            "CREATE INDEX IF NOT EXISTS idx_cust_docs_cid ON customer_documents(customer_id)",
            "CREATE INDEX IF NOT EXISTS idx_cust_docs_txid ON customer_documents(transaction_id)",
        ]
        for stmt in index_statements:
            self.conn.execute(stmt)
        self.conn.commit()

    def _clean_and_sync(self):
        """Yetim kayıtları temizler."""
        try:
            self.conn.execute("DELETE FROM transactions WHERE customer_id NOT IN (SELECT id FROM customers)")
            self.conn.commit()
        except sqlite3.Error as exc:
            logger.error("Yetim kayıt temizleme hatası: %s", exc)

    # ── Uygulama Ayarları, Profil, Dinamik Listeler & Kurlar ──

    def get_setting(self, key: str, default: str = "") -> str:
        cur = self.conn.cursor()
        cur.execute("SELECT value FROM app_settings WHERE key = ?", (key,))
        row = cur.fetchone()
        return row[0] if row and row[0] is not None else default

    def set_setting(self, key: str, value) -> None:
        val_str = "" if value is None else str(value)
        self.conn.execute(
            "INSERT INTO app_settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, val_str),
        )
        self.conn.commit()

    def get_all_settings(self) -> dict[str, str]:
        cur = self.conn.cursor()
        cur.execute("SELECT key, value FROM app_settings")
        return {r[0]: (r[1] or "") for r in cur.fetchall()}

    def get_agency_profile(self) -> dict[str, str]:
        return {
            "agency_name": self.get_setting("agency_name", "KCM Sigorta"),
            "levha_no": self.get_setting("agency_levha_no", ""),
            "tax_office": self.get_setting("agency_tax_office", ""),
            "tax_no": self.get_setting("agency_tax_no", ""),
            "phone": self.get_setting("agency_phone", ""),
            "address": self.get_setting("agency_address", ""),
            "pdf_footer": self.get_setting("agency_pdf_footer", "KCM Sigorta & Acente Yönetimi"),
        }

    def save_agency_profile(self, profile: dict) -> None:
        mapping = {
            "agency_name": profile.get("agency_name", "KCM Sigorta").strip() or "KCM Sigorta",
            "agency_levha_no": profile.get("levha_no", "").strip(),
            "agency_tax_office": profile.get("tax_office", "").strip(),
            "agency_tax_no": profile.get("tax_no", "").strip(),
            "agency_phone": profile.get("phone", "").strip(),
            "agency_address": profile.get("address", "").strip(),
            "agency_pdf_footer": profile.get("pdf_footer", "").strip() or "KCM Sigorta & Acente Yönetimi",
        }
        for k, v in mapping.items():
            self.set_setting(k, v)

    def get_active_companies(self) -> list[str]:
        raw = self.get_setting("custom_companies_json", "")
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, list) and parsed:
                    return [str(x).strip() for x in parsed if str(x).strip()]
            except (json.JSONDecodeError, TypeError):
                pass
        return list(INSURANCE_COMPANIES)

    def save_active_companies(self, companies: list[str]) -> None:
        cleaned = [str(c).strip() for c in companies if str(c).strip()]
        if not cleaned:
            cleaned = list(INSURANCE_COMPANIES)
        self.set_setting("custom_companies_json", json.dumps(cleaned, ensure_ascii=False))

    def get_active_policy_types(self) -> list[str]:
        raw = self.get_setting("custom_policy_types_json", "")
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, list) and parsed:
                    return [str(x).strip() for x in parsed if str(x).strip()]
            except (json.JSONDecodeError, TypeError):
                pass
        return list(POLICY_TYPES)

    def save_active_policy_types(self, policy_types: list[str]) -> None:
        cleaned = [str(p).strip() for p in policy_types if str(p).strip()]
        if not cleaned:
            cleaned = list(POLICY_TYPES)
        self.set_setting("custom_policy_types_json", json.dumps(cleaned, ensure_ascii=False))

    def get_commission_rates(self) -> dict[str, float]:
        rates = dict(DEFAULT_COMMISSION_RATES)
        for pt in self.get_active_policy_types():
            rates.setdefault(pt, 12.0)
        raw = self.get_setting("commission_rates_json", "")
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    for k, v in parsed.items():
                        try:
                            rates[str(k)] = round(max(0.0, min(100.0, float(v))), 2)
                        except (ValueError, TypeError):
                            pass
            except (json.JSONDecodeError, TypeError):
                pass
        return rates

    def save_commission_rates(self, rates: dict[str, float]) -> None:
        cleaned = {}
        for k, v in rates.items():
            try:
                cleaned[str(k)] = round(max(0.0, min(100.0, float(v))), 2)
            except (ValueError, TypeError):
                cleaned[str(k)] = 12.0
        self.set_setting("commission_rates_json", json.dumps(cleaned, ensure_ascii=False))

    def get_whatsapp_templates(self) -> dict[str, tuple[str, str]]:
        result = dict(DEFAULT_WHATSAPP_TEMPLATES)
        raw = self.get_setting("whatsapp_templates_json", "")
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    for k, v in parsed.items():
                        if isinstance(v, (list, tuple)) and len(v) >= 2:
                            result[k] = (str(v[0]), str(v[1]))
                        elif isinstance(v, dict) and "title" in v and "body" in v:
                            result[k] = (str(v["title"]), str(v["body"]))
            except (json.JSONDecodeError, TypeError):
                pass
        return result

    def save_whatsapp_templates(self, templates: dict) -> None:
        serializable = {}
        for k, v in templates.items():
            if isinstance(v, (list, tuple)) and len(v) >= 2:
                serializable[k] = {"title": str(v[0]), "body": str(v[1])}
            elif isinstance(v, dict):
                serializable[k] = {"title": str(v.get("title", k)), "body": str(v.get("body", ""))}
        self.set_setting("whatsapp_templates_json", json.dumps(serializable, ensure_ascii=False))

    # ── TCMB & Manuel Döviz Kurları ──

    def save_exchange_rates(self, rates_list: list[dict], bulletin_date: str = "") -> None:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for r in rates_list:
            code = str(r.get("currency", "")).strip().upper()
            if not code or code == "TRY":
                continue
            self.conn.execute("""
                INSERT INTO exchange_rates (
                    currency, name, forex_buying, forex_selling, banknote_selling, bulletin_date, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(currency) DO UPDATE SET
                    name = excluded.name,
                    forex_buying = excluded.forex_buying,
                    forex_selling = excluded.forex_selling,
                    banknote_selling = excluded.banknote_selling,
                    bulletin_date = excluded.bulletin_date,
                    updated_at = excluded.updated_at
            """, (
                code,
                str(r.get("name", code)),
                round(float(r.get("forex_buying") or 0), 4),
                round(float(r.get("forex_selling") or 0), 4),
                round(float(r.get("banknote_selling") or r.get("forex_selling") or 0), 4),
                bulletin_date or "",
                now_str,
            ))
        self.conn.commit()

    def get_exchange_rates(self) -> dict[str, dict]:
        cur = self.conn.cursor()
        cur.execute("""
            SELECT currency, name, forex_buying, forex_selling, banknote_selling, bulletin_date, updated_at
            FROM exchange_rates
        """)
        rows = cur.fetchall()
        return {
            r[0]: {
                "currency": r[0],
                "name": r[1] or r[0],
                "forex_buying": float(r[2] or 0),
                "forex_selling": float(r[3] or 0),
                "banknote_selling": float(r[4] or 0),
                "bulletin_date": r[5] or "",
                "updated_at": r[6] or "",
            }
            for r in rows
        }

    def set_manual_exchange_rate(self, currency: str, rate: float) -> None:
        code = (currency or "").strip().upper()
        if not code or code == "TRY":
            return
        safe_rate = round(max(0.0001, float(rate)), 4)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.conn.execute("""
            INSERT INTO exchange_rates (
                currency, name, forex_buying, forex_selling, banknote_selling, bulletin_date, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(currency) DO UPDATE SET
                forex_buying = excluded.forex_buying,
                forex_selling = excluded.forex_selling,
                banknote_selling = excluded.banknote_selling,
                bulletin_date = excluded.bulletin_date,
                updated_at = excluded.updated_at
        """, (code, code, safe_rate, safe_rate, safe_rate, "Manuel", now_str))
        self.conn.commit()

    def get_effective_rate(self, currency: str) -> float:
        code = (currency or "TRY").strip().upper()
        if code == "TRY":
            return 1.0
        rates = self.get_exchange_rates()
        entry = rates.get(code)
        if not entry:
            return 1.0
        rate_type = self.get_setting("tcmb_rate_type", "forex_selling")
        if rate_type not in ("forex_buying", "forex_selling", "banknote_selling"):
            rate_type = "forex_selling"
        val = float(entry.get(rate_type) or entry.get("forex_selling") or 1.0)
        return round(val if val > 0 else 1.0, 4)

    # ── Yedekleme & Geri Yükleme ──

    def restore_from_backup(self, backup_path: str) -> None:
        """Seçili .db yedeğini bütünlük doğrulamasının ardından mevcut veritabanına geri yükler."""
        if not os.path.exists(backup_path):
            raise FileNotFoundError(f"Yedek dosyası bulunamadı: {backup_path}")

        src_conn = sqlite3.connect(backup_path)
        try:
            check_row = src_conn.execute("PRAGMA integrity_check").fetchone()
            if not check_row or check_row[0].lower() != "ok":
                raise ValueError("Seçilen yedek dosyası SQLite bütünlük kontrolünden geçemedi.")
            tbl_row = src_conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='customers'"
            ).fetchone()
            if not tbl_row:
                raise ValueError("Seçilen dosya geçerli bir KCM Muhasebe veritabanı yedeği değil.")

            self.conn.commit()
            if self.db_path != ":memory:":
                os.makedirs(BACKUP_DIR, exist_ok=True)
                safety_path = os.path.join(
                    BACKUP_DIR, f"yedek_sigorta_pre_restore_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
                )
                safety_conn = sqlite3.connect(safety_path)
                try:
                    self.conn.backup(safety_conn)
                finally:
                    safety_conn.close()

            src_conn.backup(self.conn)
        finally:
            src_conn.close()

        self.conn.execute("PRAGMA foreign_keys = ON")
        self._create_tables()
        self._migrate_schema()
        self._create_indexes()
        self._clean_and_sync()

    @staticmethod
    def rotate_backups(backup_dir: str, max_keep: int = 20) -> int:
        """Belirtilen klasörde en yeni max_keep adet yedeği tutar, eskilerini siler."""
        if not os.path.isdir(backup_dir) or max_keep < 1:
            return 0
        files = []
        for fname in os.listdir(backup_dir):
            if fname.lower().endswith(".db") and fname.startswith("yedek_"):
                full_p = os.path.join(backup_dir, fname)
                if os.path.isfile(full_p):
                    files.append((os.path.getmtime(full_p), full_p))
        files.sort(key=lambda x: x[0], reverse=True)
        removed = 0
        for _, old_p in files[max_keep:]:
            try:
                os.remove(old_p)
                removed += 1
            except OSError as exc:
                logger.warning("Eski yedek silinemedi (%s): %s", old_p, exc)
        return removed

    # ── Bakiye Yeniden Hesaplama ──

    def recalculate_customer_debt(self, cust_id: int) -> float:
        """Müşterinin net borcunu baz TL tutarları üzerinden yeniden hesaplar ve yazar."""
        cur = self.conn.cursor()
        cur.execute(
            "SELECT COALESCE(SUM(ABS(amount)), 0) FROM transactions WHERE customer_id = ? AND transaction_type = 'expense'",
            (cust_id,),
        )
        total_expense = float(cur.fetchone()[0] or 0.0)
        cur.execute(
            "SELECT COALESCE(SUM(ABS(amount)), 0) FROM transactions WHERE customer_id = ? AND transaction_type = 'income'",
            (cust_id,),
        )
        total_income = float(cur.fetchone()[0] or 0.0)
        net_debt = round(total_expense - total_income, 2)
        self.conn.execute("UPDATE customers SET debt = ? WHERE id = ?", (net_debt, cust_id))
        return net_debt

    # ── Müşteri CRUD ──

    def add_customer(self, first_name, last_name, tc_no, phone, address, notes, debt, plate_no="", ruhsat_no=""):
        tc_no_db = tc_no.strip() if tc_no and tc_no.strip() else None
        phone_db = phone.strip() if phone and phone.strip() else None
        plate_db = tr_upper(plate_no.strip()) if plate_no and plate_no.strip() else None
        ruhsat_db = tr_upper(ruhsat_no.strip()) if ruhsat_no and ruhsat_no.strip() else None
        try:
            cur = self.conn.cursor()
            initial_debt = round(float(debt or 0), 2)
            cur.execute(
                "INSERT INTO customers (first_name, last_name, tc_no, phone, address, notes, debt, plate_no, ruhsat_no) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (first_name.strip(), last_name.strip(), tc_no_db, phone_db, address, notes, initial_debt, plate_db, ruhsat_db),
            )
            cust_id = cur.lastrowid

            if initial_debt > 0:
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self.conn.execute(
                    "INSERT INTO transactions (customer_id, amount, description, transaction_type, payment_type, date, plate_no, ruhsat_no, is_adjustment, currency, original_amount, exchange_rate) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 'TRY', ?, 1.0)",
                    (cust_id, abs(initial_debt), "Açılış Borç Bakiyesi", "expense", "cash", now_str, plate_db, ruhsat_db, abs(initial_debt)),
                )
            elif initial_debt < 0:
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self.conn.execute(
                    "INSERT INTO transactions (customer_id, amount, description, transaction_type, payment_type, date, plate_no, ruhsat_no, is_adjustment, currency, original_amount, exchange_rate) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 'TRY', ?, 1.0)",
                    (cust_id, abs(initial_debt), "Açılış Fazla Ödeme (Avans)", "income", "cash", now_str, plate_db, ruhsat_db, abs(initial_debt)),
                )

            self.conn.commit()
            return cust_id
        except sqlite3.Error as exc:
            self.conn.rollback()
            logger.error("add_customer hatası: %s", exc)
            raise

    def update_customer(self, cust_id, first_name, last_name, tc_no, phone, address, notes, debt=None, plate_no="", ruhsat_no=""):
        tc_no_db = tc_no.strip() if tc_no and tc_no.strip() else None
        phone_db = phone.strip() if phone and phone.strip() else None
        plate_db = tr_upper(plate_no.strip()) if plate_no and plate_no.strip() else None
        ruhsat_db = tr_upper(ruhsat_no.strip()) if ruhsat_no and ruhsat_no.strip() else None

        try:
            cur = self.conn.cursor()
            cur.execute("SELECT debt FROM customers WHERE id=?", (cust_id,))
            row = cur.fetchone()
            old_debt = round(float(row[0]), 2) if row and row[0] is not None else 0.0
            new_debt = old_debt if debt is None else round(float(debt), 2)
            diff = round(new_debt - old_debt, 2)

            self.conn.execute(
                "UPDATE customers SET first_name=?, last_name=?, tc_no=?, phone=?, address=?, notes=?, debt=?, plate_no=?, ruhsat_no=? WHERE id=?",
                (first_name.strip(), last_name.strip(), tc_no_db, phone_db, address, notes, new_debt, plate_db, ruhsat_db, cust_id),
            )

            if abs(diff) >= 0.01:
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                tx_type = "expense" if diff > 0 else "income"
                self.conn.execute(
                    "INSERT INTO transactions (customer_id, amount, description, transaction_type, payment_type, date, plate_no, ruhsat_no, is_adjustment, currency, original_amount, exchange_rate) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 'TRY', ?, 1.0)",
                    (cust_id, abs(diff), "Bakiye Düzeltmesi", tx_type, "cash", now_str, plate_db, ruhsat_db, abs(diff)),
                )
                self.recalculate_customer_debt(cust_id)

            self.conn.commit()
        except sqlite3.Error as exc:
            self.conn.rollback()
            logger.error("update_customer hatası (id=%s): %s", cust_id, exc)
            raise

    def delete_customer(self, cust_id):
        try:
            self.conn.execute("DELETE FROM customer_documents WHERE customer_id=?", (cust_id,))
            self.conn.execute("DELETE FROM transactions WHERE customer_id=?", (cust_id,))
            self.conn.execute("DELETE FROM customers WHERE id=?", (cust_id,))
            self.conn.commit()
            cust_folder = self.get_customer_archive_folder(cust_id, create=False)
            if os.path.isdir(cust_folder):
                shutil.rmtree(cust_folder, ignore_errors=True)
        except sqlite3.Error as exc:
            self.conn.rollback()
            logger.error("delete_customer hatası (id=%s): %s", cust_id, exc)
            raise

    def list_customers(self, filter_text=None):
        cur = self.conn.cursor()
        if filter_text and filter_text.strip():
            like = f"%{tr_lower(filter_text.strip())}%"
            cur.execute("""
                SELECT id, first_name, last_name, tc_no, phone, address, notes, debt, plate_no, ruhsat_no
                FROM customers
                WHERE TR_LOWER(first_name) LIKE ?
                   OR TR_LOWER(last_name) LIKE ?
                   OR TR_LOWER(first_name || ' ' || last_name) LIKE ?
                   OR COALESCE(phone, '') LIKE ?
                   OR COALESCE(tc_no, '') LIKE ?
                   OR TR_LOWER(COALESCE(plate_no, '')) LIKE ?
                   OR TR_LOWER(COALESCE(ruhsat_no, '')) LIKE ?
                ORDER BY TR_LOWER(last_name), TR_LOWER(first_name)
            """, (like, like, like, like, like, like, like))
        else:
            cur.execute("""
                SELECT id, first_name, last_name, tc_no, phone, address, notes, debt, plate_no, ruhsat_no
                FROM customers
                ORDER BY TR_LOWER(last_name), TR_LOWER(first_name)
            """)
        return cur.fetchall()

    def get_customer(self, cust_id):
        cur = self.conn.cursor()
        cur.execute(
            "SELECT id, first_name, last_name, tc_no, phone, address, notes, debt, plate_no, ruhsat_no FROM customers WHERE id=?",
            (cust_id,),
        )
        return cur.fetchone()

    def get_debt_summary(self):
        cur = self.conn.cursor()
        cur.execute("SELECT COALESCE(SUM(debt), 0) FROM customers WHERE debt > 0")
        total_receivable = round(float(cur.fetchone()[0] or 0), 2)
        cur.execute("SELECT COALESCE(SUM(ABS(debt)), 0) FROM customers WHERE debt < 0")
        total_prepaid = round(float(cur.fetchone()[0] or 0), 2)
        net = round(total_receivable - total_prepaid, 2)
        return {
            'receivable': total_receivable,
            'prepaid': total_prepaid,
            'net': net,
        }

    # ── İşlem, Döviz, Komisyon & Taksit CRUD ──

    @staticmethod
    def _normalize_date(date):
        if date is None:
            return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            datetime.strptime(date, "%Y-%m-%d %H:%M:%S")
            return date
        except ValueError:
            try:
                dt = datetime.strptime(date, "%Y-%m-%d")
                return dt.strftime("%Y-%m-%d %H:%M:%S")
            except ValueError:
                return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def _resolve_currency_amounts(amount, currency="TRY", original_amount=None, exchange_rate=1.0):
        curr = (currency or "TRY").strip().upper()
        if curr != "TRY" and original_amount is not None:
            rate = round(max(0.0001, float(exchange_rate or 1.0)), 4)
            orig = round(abs(float(original_amount or 0)), 2)
            base_tl = round(orig * rate, 2)
            return curr, orig, rate, base_tl
        if curr != "TRY":
            rate = round(max(0.0001, float(exchange_rate or 1.0)), 4)
            base_tl = round(abs(float(amount or 0)), 2)
            orig = round(base_tl / rate, 2)
            return curr, orig, rate, base_tl
        base_tl = round(abs(float(amount or 0)), 2)
        return "TRY", base_tl, 1.0, base_tl

    def _create_installment_plan(self, tx_id: int, total_amount: float, start_date_str: str, count: int) -> None:
        self.conn.execute("DELETE FROM policy_installments WHERE transaction_id = ?", (tx_id,))
        if count <= 1 or total_amount <= 0:
            return
        try:
            base_dt = datetime.strptime(start_date_str[:10], "%Y-%m-%d").date()
        except ValueError:
            base_dt = datetime.now().date()

        per_inst = round(total_amount / count, 2)
        remainder = round(total_amount - per_inst * count, 2)
        for idx in range(count):
            due_dt = _add_months(base_dt, idx)
            inst_amt = round(per_inst + (remainder if idx == 0 else 0.0), 2)
            self.conn.execute(
                "INSERT INTO policy_installments (transaction_id, installment_no, due_date, amount, is_paid) "
                "VALUES (?, ?, ?, ?, 0)",
                (tx_id, idx + 1, due_dt.strftime("%Y-%m-%d"), inst_amt),
            )

    def _resolve_parent_policy(self, customer_id: int, parent_transaction_id, transaction_type: str, is_adjustment: int = 0):
        """Tahsilat işlemlerinde hedef poliçeyi doğrular ve plaka/poliçe üst bilgisini döner."""
        if transaction_type != 'income' or is_adjustment or not parent_transaction_id:
            return None, None, None, None, None, None
        try:
            pid = int(parent_transaction_id)
        except (TypeError, ValueError):
            return None, None, None, None, None, None
        row = self.conn.execute(
            "SELECT id, policy_type, insurance_company, policy_no, plate_no, ruhsat_no "
            "FROM transactions WHERE id = ? AND customer_id = ? AND transaction_type = 'expense'",
            (pid, customer_id),
        ).fetchone()
        if not row:
            return None, None, None, None, None, None
        return int(row[0]), row[1], row[2], row[3], row[4], row[5]

    def add_transaction(self, customer_id, amount, description, transaction_type, payment_type,
                        date=None, policy_type=None, insurance_company=None, policy_no=None,
                        plate_no=None, end_date=None, ruhsat_no=None, is_adjustment=0, is_renewed=0,
                        currency="TRY", original_amount=None, exchange_rate=1.0,
                        commission_rate=None, installment_count=1, parent_transaction_id=None,
                        source_pdf_path=None):
        date = self._normalize_date(date)
        payment_type = normalize_payment_type(payment_type)
        plate_no = tr_upper(plate_no.strip()) if plate_no and plate_no.strip() else None
        ruhsat_no = tr_upper(ruhsat_no.strip()) if ruhsat_no and ruhsat_no.strip() else None
        inst_count = max(1, int(installment_count or 1)) if transaction_type == 'expense' and not is_adjustment else 1

        try:
            parent_id, p_pt, p_comp, p_no, p_plate, p_ruhsat = self._resolve_parent_policy(
                customer_id, parent_transaction_id, transaction_type, is_adjustment
            )
            if parent_id is not None:
                policy_type = policy_type or p_pt
                insurance_company = insurance_company or p_comp
                policy_no = policy_no or p_no
                plate_no = plate_no or p_plate
                ruhsat_no = ruhsat_no or p_ruhsat

            curr, orig, rate, safe_amount = self._resolve_currency_amounts(
                amount, currency=currency, original_amount=original_amount, exchange_rate=exchange_rate
            )

            if transaction_type == 'expense' and not is_adjustment:
                comm_rates = self.get_commission_rates()
                c_rate = float(commission_rate) if commission_rate is not None else float(comm_rates.get(policy_type, 12.0))
                c_amt = round(safe_amount * c_rate / 100.0, 2)
            else:
                c_rate = None
                c_amt = None

            cur = self.conn.cursor()
            cur.execute("""
                INSERT INTO transactions (
                    customer_id, amount, description, transaction_type, payment_type, date,
                    policy_type, insurance_company, policy_no, plate_no, end_date, ruhsat_no,
                    is_adjustment, is_renewed, currency, original_amount, exchange_rate,
                    commission_rate, commission_amount, installment_count, parent_transaction_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (customer_id, safe_amount, description, transaction_type, payment_type, date,
                  policy_type, insurance_company, policy_no, plate_no, end_date, ruhsat_no,
                  int(bool(is_adjustment)), int(bool(is_renewed)), curr, orig, rate,
                  c_rate, c_amt, inst_count, parent_id))
            tx_id = cur.lastrowid

            if inst_count > 1:
                self._create_installment_plan(tx_id, safe_amount, date, inst_count)

            self.recalculate_customer_debt(customer_id)

            if plate_no:
                self.conn.execute("UPDATE customers SET plate_no = COALESCE(plate_no, ?) WHERE id = ?",
                                  (plate_no, customer_id))
            if ruhsat_no:
                self.conn.execute("UPDATE customers SET ruhsat_no = COALESCE(ruhsat_no, ?) WHERE id = ?",
                                  (ruhsat_no, customer_id))

            if source_pdf_path and os.path.isfile(source_pdf_path):
                doc_type = "Poliçe PDF" if transaction_type == 'expense' else "Tahsilat Makbuzu"
                self.add_customer_document(
                    customer_id=customer_id,
                    src_file_path=source_pdf_path,
                    doc_type=doc_type,
                    transaction_id=tx_id,
                    plate_no=plate_no or "",
                    policy_type=policy_type or "",
                    policy_no=policy_no or "",
                    commit=False,
                )

            self.conn.commit()
            return tx_id
        except sqlite3.Error as exc:
            self.conn.rollback()
            logger.error("add_transaction hatası: %s", exc)
            raise

    def delete_transaction(self, transaction_id):
        try:
            cur = self.conn.cursor()
            cur.execute("SELECT customer_id FROM transactions WHERE id=?", (transaction_id,))
            transaction = cur.fetchone()
            if transaction:
                customer_id = transaction[0]
                self.conn.execute(
                    "UPDATE policy_installments SET is_paid = 0, paid_date = NULL, payment_tx_id = NULL WHERE payment_tx_id = ?",
                    (transaction_id,),
                )
                self.conn.execute(
                    "UPDATE transactions SET parent_transaction_id = NULL WHERE parent_transaction_id = ?",
                    (transaction_id,),
                )
                self.conn.execute("DELETE FROM transactions WHERE id=?", (transaction_id,))
                self.recalculate_customer_debt(customer_id)
                self.conn.commit()
                return True
            return False
        except sqlite3.Error as exc:
            self.conn.rollback()
            logger.error("delete_transaction hatası (id=%s): %s", transaction_id, exc)
            raise

    def update_transaction(self, transaction_id, amount, description, transaction_type, payment_type,
                           date=None, policy_type=None, insurance_company=None, policy_no=None,
                           plate_no=None, end_date=None, ruhsat_no=None,
                           currency="TRY", original_amount=None, exchange_rate=1.0,
                           commission_rate=None, installment_count=None, parent_transaction_id=None,
                           source_pdf_path=None):
        try:
            cur = self.conn.cursor()
            cur.execute("SELECT customer_id, COALESCE(is_adjustment, 0), COALESCE(installment_count, 1) FROM transactions WHERE id=?", (transaction_id,))
            old = cur.fetchone()
            if not old:
                return False
            customer_id, is_adj, old_inst_count = old
            curr, orig, rate, safe_amount = self._resolve_currency_amounts(
                amount, currency=currency, original_amount=original_amount, exchange_rate=exchange_rate
            )
            payment_type = normalize_payment_type(payment_type)
            date_str = self._normalize_date(date)
            plate_no = tr_upper(plate_no.strip()) if plate_no and plate_no.strip() else None
            ruhsat_no = tr_upper(ruhsat_no.strip()) if ruhsat_no and ruhsat_no.strip() else None

            parent_id, p_pt, p_comp, p_no, p_plate, p_ruhsat = self._resolve_parent_policy(
                customer_id, parent_transaction_id, transaction_type, is_adj
            )
            if parent_id is not None:
                policy_type = policy_type or p_pt
                insurance_company = insurance_company or p_comp
                policy_no = policy_no or p_no
                plate_no = plate_no or p_plate
                ruhsat_no = ruhsat_no or p_ruhsat

            if transaction_type == 'expense' and not is_adj:
                comm_rates = self.get_commission_rates()
                c_rate = float(commission_rate) if commission_rate is not None else float(comm_rates.get(policy_type, 12.0))
                c_amt = round(safe_amount * c_rate / 100.0, 2)
                new_inst = max(1, int(installment_count if installment_count is not None else old_inst_count))
            else:
                c_rate = None
                c_amt = None
                new_inst = 1

            self.conn.execute("""
                UPDATE transactions SET
                    amount=?, description=?, transaction_type=?, payment_type=?, date=?,
                    policy_type=?, insurance_company=?, policy_no=?, plate_no=?, end_date=?, ruhsat_no=?,
                    currency=?, original_amount=?, exchange_rate=?, commission_rate=?, commission_amount=?,
                    installment_count=?, parent_transaction_id=?
                WHERE id=?
            """, (safe_amount, description, transaction_type, payment_type, date_str,
                  policy_type, insurance_company, policy_no, plate_no, end_date, ruhsat_no,
                  curr, orig, rate, c_rate, c_amt, new_inst, parent_id, transaction_id))

            paid_cnt = self.conn.execute(
                "SELECT COUNT(*) FROM policy_installments WHERE transaction_id = ? AND is_paid = 1",
                (transaction_id,),
            ).fetchone()[0]
            if paid_cnt == 0:
                if new_inst > 1:
                    self._create_installment_plan(transaction_id, safe_amount, date_str, new_inst)
                else:
                    self.conn.execute("DELETE FROM policy_installments WHERE transaction_id = ?", (transaction_id,))

            self.recalculate_customer_debt(customer_id)
            if source_pdf_path and os.path.isfile(source_pdf_path):
                doc_type = "Poliçe PDF" if transaction_type == 'expense' else "Tahsilat Makbuzu"
                self.add_customer_document(
                    customer_id=customer_id,
                    src_file_path=source_pdf_path,
                    doc_type=doc_type,
                    transaction_id=transaction_id,
                    plate_no=plate_no or "",
                    policy_type=policy_type or "",
                    policy_no=policy_no or "",
                    commit=False,
                )
            self.conn.commit()
            return True
        except sqlite3.Error as exc:
            self.conn.rollback()
            logger.error("update_transaction hatası (id=%s): %s", transaction_id, exc)
            raise

    def get_installments(self, transaction_id: int = None, unpaid_only: bool = False) -> list:
        cur = self.conn.cursor()
        query = """
            SELECT id, transaction_id, installment_no, due_date, amount, is_paid, paid_date
            FROM policy_installments WHERE 1=1
        """
        params = []
        if transaction_id is not None:
            query += " AND transaction_id = ?"
            params.append(transaction_id)
        if unpaid_only:
            query += " AND is_paid = 0"
        query += " ORDER BY due_date ASC, installment_no ASC"
        cur.execute(query, params)
        return cur.fetchall()

    def mark_installment_paid(self, installment_id: int, create_income_tx: bool = True,
                              payment_type: str = "cash", notes: str = "") -> bool:
        try:
            cur = self.conn.cursor()
            cur.execute("""
                SELECT i.id, i.transaction_id, i.installment_no, i.amount, i.is_paid,
                       t.customer_id, t.policy_type, t.insurance_company, t.policy_no, t.plate_no, t.ruhsat_no
                FROM policy_installments i
                JOIN transactions t ON i.transaction_id = t.id
                WHERE i.id = ?
            """, (installment_id,))
            row = cur.fetchone()
            if not row or row[4] == 1:
                return False

            _, tx_id, inst_no, inst_amt, _, customer_id, p_type, comp, pol_no, plate_no, ruhsat_no = row
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            pay_method = normalize_payment_type(payment_type)
            pay_tx_id = None

            if create_income_tx:
                desc_parts = [f"{inst_no}. Taksit Tahsilatı"]
                if p_type:
                    desc_parts.append(p_type)
                if pol_no:
                    desc_parts.append(f"No: {pol_no}")
                if notes and notes.strip():
                    desc_parts.append(notes.strip())
                cur.execute("""
                    INSERT INTO transactions (
                        customer_id, amount, description, transaction_type, payment_type, date,
                        policy_type, insurance_company, policy_no, plate_no, ruhsat_no,
                        is_adjustment, currency, original_amount, exchange_rate, installment_count,
                        parent_transaction_id
                    ) VALUES (?, ?, ?, 'income', ?, ?, ?, ?, ?, ?, ?, 0, 'TRY', ?, 1.0, 1, ?)
                """, (
                    customer_id, round(abs(float(inst_amt)), 2), " • ".join(desc_parts), pay_method, now_str,
                    p_type, comp, pol_no, plate_no, ruhsat_no, round(abs(float(inst_amt)), 2), tx_id,
                ))
                pay_tx_id = cur.lastrowid
                self.recalculate_customer_debt(customer_id)

            self.conn.execute(
                "UPDATE policy_installments SET is_paid = 1, paid_date = ?, payment_tx_id = ? WHERE id = ?",
                (now_str, pay_tx_id, installment_id),
            )
            self.conn.commit()
            return True
        except sqlite3.Error as exc:
            self.conn.rollback()
            logger.error("mark_installment_paid hatası (id=%s): %s", installment_id, exc)
            raise

    def get_customer_policies_with_payment_status(self, customer_id: int, exclude_income_tx_id: int = None) -> list[dict]:
        """Müşterinin gerçek poliçelerini araç/poliçe bazında ödenen ve kalan tahsilatlarıyla döner."""
        cur = self.conn.cursor()
        excl_sql = " AND ch.id != ?" if exclude_income_tx_id is not None else ""
        params = [exclude_income_tx_id, customer_id] if exclude_income_tx_id is not None else [customer_id]
        cur.execute(f"""
            SELECT
                p.id, p.customer_id, p.date, p.end_date,
                p.policy_type, p.insurance_company, p.policy_no, p.plate_no, p.ruhsat_no,
                ABS(p.amount) as total_amt,
                COALESCE(p.currency, 'TRY'), COALESCE(p.original_amount, p.amount),
                COALESCE(p.exchange_rate, 1.0), COALESCE(p.installment_count, 1),
                COALESCE(SUM(ABS(ch.amount)), 0.0) as paid_amt,
                COUNT(ch.id) as pay_cnt
            FROM transactions p
            LEFT JOIN transactions ch
                   ON ch.parent_transaction_id = p.id
                  AND ch.transaction_type = 'income'{excl_sql}
            WHERE p.customer_id = ?
              AND p.transaction_type = 'expense'
              AND COALESCE(p.is_adjustment, 0) = 0
            GROUP BY p.id
            ORDER BY (CASE WHEN (ABS(p.amount) - COALESCE(SUM(ABS(ch.amount)), 0.0)) > 0.005 THEN 0 ELSE 1 END) ASC,
                     p.date DESC, p.id DESC
        """, params)
        result = []
        for r in cur.fetchall():
            total_amt = round(float(r[9] or 0.0), 2)
            paid_amt = round(float(r[14] or 0.0), 2)
            remaining = round(max(0.0, total_amt - paid_amt), 2)
            result.append({
                "id": int(r[0]),
                "customer_id": int(r[1]),
                "date": r[2] or "",
                "end_date": r[3] or "",
                "policy_type": r[4] or "Poliçe",
                "insurance_company": r[5] or "",
                "policy_no": r[6] or "",
                "plate_no": r[7] or "",
                "ruhsat_no": r[8] or "",
                "amount": total_amt,
                "currency": r[10] or "TRY",
                "original_amount": round(float(r[11] or total_amt), 2),
                "exchange_rate": float(r[12] or 1.0),
                "installment_count": int(r[13] or 1),
                "paid_amount": paid_amt,
                "remaining_amount": remaining,
                "payment_count": int(r[15] or 0),
            })
        return result

    def get_policy_collections(self, policy_tx_id: int) -> list[dict]:
        """Belirli bir poliçeye (parent_transaction_id) bağlı tüm tahsilat işlemlerini tarih sırasıyla döner."""
        cur = self.conn.cursor()
        cur.execute("""
            SELECT id, date, ABS(amount), payment_type, description,
                   COALESCE(currency, 'TRY'), COALESCE(original_amount, amount),
                   COALESCE(exchange_rate, 1.0), plate_no
            FROM transactions
            WHERE parent_transaction_id = ?
              AND transaction_type = 'income'
            ORDER BY date DESC, id DESC
        """, (policy_tx_id,))
        return [
            {
                "id": int(r[0]),
                "date": r[1] or "",
                "amount": round(float(r[2] or 0.0), 2),
                "payment_type": normalize_payment_type(r[3]),
                "description": r[4] or "",
                "currency": r[5] or "TRY",
                "original_amount": round(float(r[6] or 0.0), 2),
                "exchange_rate": float(r[7] or 1.0),
                "plate_no": r[8] or "",
            }
            for r in cur.fetchall()
        ]

    def get_policy_detail_with_collections(self, policy_tx_id: int):
        """Poliçe özet bilgisini ve ona bağlı tahsilat geçmişini tek sözlükte döner."""
        cur = self.conn.cursor()
        cur.execute("""
            SELECT t.id, t.customer_id, c.first_name || ' ' || c.last_name,
                   t.date, t.end_date, t.policy_type, t.insurance_company,
                   t.policy_no, t.plate_no, t.ruhsat_no, ABS(t.amount),
                   COALESCE(t.currency, 'TRY'), COALESCE(t.original_amount, t.amount),
                   COALESCE(t.exchange_rate, 1.0), COALESCE(t.installment_count, 1)
            FROM transactions t
            JOIN customers c ON t.customer_id = c.id
            WHERE t.id = ?
        """, (policy_tx_id,))
        r = cur.fetchone()
        if not r:
            return None
        collections = self.get_policy_collections(policy_tx_id)
        total_amt = round(float(r[10] or 0.0), 2)
        paid_amt = round(sum(c["amount"] for c in collections), 2)
        remaining = round(max(0.0, total_amt - paid_amt), 2)
        return {
            "id": int(r[0]),
            "customer_id": int(r[1]),
            "customer_name": r[2] or "",
            "date": r[3] or "",
            "end_date": r[4] or "",
            "policy_type": r[5] or "Poliçe",
            "insurance_company": r[6] or "",
            "policy_no": r[7] or "",
            "plate_no": r[8] or "",
            "ruhsat_no": r[9] or "",
            "amount": total_amt,
            "currency": r[11] or "TRY",
            "original_amount": round(float(r[12] or total_amt), 2),
            "exchange_rate": float(r[13] or 1.0),
            "installment_count": int(r[14] or 1),
            "paid_amount": paid_amt,
            "remaining_amount": remaining,
            "collections": collections,
        }

    def mark_policy_renewed(self, transaction_id: int, renewed: bool = True):
        """Yenilenen poliçeyi işaretleyerek vade bildirimlerinden düşürür."""
        try:
            self.conn.execute(
                "UPDATE transactions SET is_renewed = ? WHERE id = ?",
                (1 if renewed else 0, transaction_id),
            )
            self.conn.commit()
        except sqlite3.Error as exc:
            self.conn.rollback()
            logger.error("mark_policy_renewed hatası (id=%s): %s", transaction_id, exc)
            raise

    # ── İşlem & Poliçe Sorgulama ──

    @staticmethod
    def _build_tx_filter_clauses(filters, table_alias="t", include_customer_search=False):
        conditions = []
        params = []
        prefix = f"{table_alias}." if table_alias else ""
        if not filters:
            return conditions, params

        if filters.get('type'):
            conditions.append(f"{prefix}transaction_type = ?")
            params.append(filters['type'])
        if filters.get('payment'):
            conditions.append(f"{prefix}payment_type = ?")
            params.append(normalize_payment_type(filters['payment']))
        if filters.get('policy_type'):
            conditions.append(f"{prefix}policy_type = ?")
            params.append(filters['policy_type'])
        if filters.get('company'):
            conditions.append(f"{prefix}insurance_company = ?")
            params.append(filters['company'])
        if filters.get('search_text'):
            st = f"%{tr_lower(filters['search_text'].strip())}%"
            if include_customer_search:
                conditions.append(
                    f"(TR_LOWER(COALESCE({prefix}plate_no, '')) LIKE ? "
                    f"OR TR_LOWER(COALESCE({prefix}policy_no, '')) LIKE ? "
                    f"OR TR_LOWER(COALESCE({prefix}ruhsat_no, '')) LIKE ? "
                    f"OR TR_LOWER(c.first_name || ' ' || c.last_name) LIKE ?)"
                )
                params.extend([st, st, st, st])
            else:
                conditions.append(
                    f"(TR_LOWER(COALESCE({prefix}plate_no, '')) LIKE ? "
                    f"OR TR_LOWER(COALESCE({prefix}policy_no, '')) LIKE ? "
                    f"OR TR_LOWER(COALESCE({prefix}ruhsat_no, '')) LIKE ?)"
                )
                params.extend([st, st, st])
        if filters.get('start_date'):
            sd = filters['start_date']
            sd_str = sd.strftime("%Y-%m-%d") if hasattr(sd, "strftime") else str(sd)[:10]
            conditions.append(f"{prefix}date >= ?")
            params.append(sd_str)
        if filters.get('end_date'):
            ed = filters['end_date']
            ed_str = ed.strftime("%Y-%m-%d") if hasattr(ed, "strftime") else str(ed)[:10]
            conditions.append(f"{prefix}date <= ?")
            params.append(ed_str + " 23:59:59")

        return conditions, params

    def get_transactions(self, customer_id, filters=None):
        cur = self.conn.cursor()
        query = """
            SELECT t.id, t.amount, t.description, t.transaction_type, t.payment_type, t.date,
                   t.policy_type, t.insurance_company, t.policy_no, t.plate_no, t.end_date, t.ruhsat_no,
                   COALESCE(t.currency, 'TRY'), COALESCE(t.original_amount, t.amount),
                   COALESCE(t.exchange_rate, 1.0), COALESCE(t.installment_count, 1),
                   t.commission_rate, t.commission_amount,
                   t.parent_transaction_id,
                   COALESCE((SELECT SUM(ABS(ch.amount)) FROM transactions ch WHERE ch.parent_transaction_id = t.id AND ch.transaction_type = 'income'), 0.0),
                   (SELECT COALESCE(NULLIF(pt.plate_no, '') || ' • ', '') || COALESCE(NULLIF(pt.policy_type, ''), 'Poliçe') FROM transactions pt WHERE pt.id = t.parent_transaction_id)
            FROM transactions t WHERE t.customer_id = ?
        """
        conds, f_params = self._build_tx_filter_clauses(filters, table_alias="t", include_customer_search=False)
        params = [customer_id] + f_params
        if conds:
            query += " AND " + " AND ".join(conds)
        query += " ORDER BY t.date DESC, t.id DESC"
        cur.execute(query, params)
        return cur.fetchall()

    def get_all_transactions(self, filters=None):
        cur = self.conn.cursor()
        query = """
            SELECT t.id, t.amount, t.description, t.transaction_type, t.payment_type, t.date,
                c.first_name || ' ' || c.last_name as customer_name,
                t.policy_type, t.insurance_company, t.policy_no, t.plate_no, t.end_date, c.phone, t.ruhsat_no,
                t.customer_id,
                COALESCE(t.currency, 'TRY'), COALESCE(t.original_amount, t.amount),
                COALESCE(t.exchange_rate, 1.0), COALESCE(t.installment_count, 1),
                t.commission_rate, t.commission_amount,
                t.parent_transaction_id,
                COALESCE((SELECT SUM(ABS(ch.amount)) FROM transactions ch WHERE ch.parent_transaction_id = t.id AND ch.transaction_type = 'income'), 0.0),
                (SELECT COALESCE(NULLIF(pt.plate_no, '') || ' • ', '') || COALESCE(NULLIF(pt.policy_type, ''), 'Poliçe') FROM transactions pt WHERE pt.id = t.parent_transaction_id)
            FROM transactions t
            JOIN customers c ON t.customer_id = c.id
        """
        conds, params = self._build_tx_filter_clauses(filters, table_alias="t", include_customer_search=True)
        if conds:
            query += " WHERE " + " AND ".join(conds)
        query += " ORDER BY t.date DESC, t.id DESC"
        cur.execute(query, params)
        return cur.fetchall()

    def get_upcoming_renewals(self, days=30, expired_only=False, company=None, policy_type=None):
        """Vadesi yaklaşan veya dolmuş (henüz yenilenmemiş) poliçeleri getirir."""
        cur = self.conn.cursor()
        now_date = datetime.now().strftime("%Y-%m-%d")
        future_date = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d") if days is not None else now_date

        query = """
            SELECT t.id, t.customer_id, c.first_name || ' ' || c.last_name as customer_name,
                   c.phone, t.plate_no, t.policy_type, t.insurance_company, t.policy_no,
                   t.amount, t.end_date, t.date, t.ruhsat_no
            FROM transactions t
            JOIN customers c ON t.customer_id = c.id
            WHERE t.transaction_type = 'expense'
              AND COALESCE(t.is_adjustment, 0) = 0
              AND COALESCE(t.is_renewed, 0) = 0
              AND t.end_date IS NOT NULL AND t.end_date != ''
        """
        params = []
        if expired_only:
            query += " AND t.end_date < ?"
            params.append(now_date)
        elif days is not None:
            query += " AND t.end_date >= ? AND t.end_date <= ?"
            params.extend([now_date, future_date])

        if company:
            query += " AND t.insurance_company = ?"
            params.append(company)
        if policy_type:
            query += " AND t.policy_type = ?"
            params.append(policy_type)

        query += " ORDER BY t.end_date ASC"
        cur.execute(query, params)
        return cur.fetchall()

    def get_company_production_report(self, year=None, month=None):
        """Şirket ve branş bazlı aylık/yıllık gerçek poliçe adedi, prim cirosu ve tahmini komisyon raporu."""
        cur = self.conn.cursor()
        year = year or datetime.now().year
        date_pattern = f"{year}-{month:02d}%" if month else f"{year}%"

        cur.execute("""
            SELECT 
                COALESCE(NULLIF(t.insurance_company, ''), 'Belirtilmemiş') as company,
                COUNT(t.id) as policy_count,
                COALESCE(SUM(ABS(t.amount)), 0) as total_premium,
                COALESCE(SUM(COALESCE(t.commission_amount, ABS(t.amount) * 0.12)), 0) as total_commission
            FROM transactions t
            JOIN customers c ON t.customer_id = c.id
            WHERE t.transaction_type = 'expense'
              AND COALESCE(t.is_adjustment, 0) = 0
              AND t.date LIKE ?
            GROUP BY company
            ORDER BY total_premium DESC
        """, (date_pattern,))
        company_stats = cur.fetchall()

        cur.execute("""
            SELECT 
                COALESCE(NULLIF(t.policy_type, ''), 'Diğer') as p_type,
                COUNT(t.id) as policy_count,
                COALESCE(SUM(ABS(t.amount)), 0) as total_premium,
                COALESCE(SUM(COALESCE(t.commission_amount, ABS(t.amount) * 0.12)), 0) as total_commission
            FROM transactions t
            JOIN customers c ON t.customer_id = c.id
            WHERE t.transaction_type = 'expense'
              AND COALESCE(t.is_adjustment, 0) = 0
              AND t.date LIKE ?
            GROUP BY p_type
            ORDER BY total_premium DESC
        """, (date_pattern,))
        type_stats = cur.fetchall()

        return {
            'companies': company_stats,
            'types': type_stats,
        }

    def get_transaction_stats(self, customer_id=None, filters=None):
        """Aktif filtrelerle uyumlu toplam tahsilat ve borç istatistiğini baz TL olarak döner."""
        cur = self.conn.cursor()
        if customer_id:
            conds, f_params = self._build_tx_filter_clauses(filters, table_alias="", include_customer_search=False)
            where_extra = (" AND " + " AND ".join(conds)) if conds else ""
            cur.execute(
                f"SELECT COALESCE(SUM(ABS(amount)), 0) FROM transactions WHERE customer_id = ? AND transaction_type = 'income'{where_extra}",
                [customer_id] + f_params,
            )
            paid = round(float(cur.fetchone()[0] or 0), 2)
            cur.execute(
                f"SELECT COALESCE(SUM(ABS(amount)), 0) FROM transactions WHERE customer_id = ? AND transaction_type = 'expense'{where_extra}",
                [customer_id] + f_params,
            )
            debt = round(float(cur.fetchone()[0] or 0), 2)
        else:
            conds, f_params = self._build_tx_filter_clauses(filters, table_alias="t", include_customer_search=True)
            where_extra = (" AND " + " AND ".join(conds)) if conds else ""
            cur.execute(
                f"SELECT COALESCE(SUM(ABS(t.amount)), 0) FROM transactions t JOIN customers c ON t.customer_id = c.id WHERE t.transaction_type = 'income'{where_extra}",
                f_params,
            )
            paid = round(float(cur.fetchone()[0] or 0), 2)
            cur.execute(
                f"SELECT COALESCE(SUM(ABS(t.amount)), 0) FROM transactions t JOIN customers c ON t.customer_id = c.id WHERE t.transaction_type = 'expense'{where_extra}",
                f_params,
            )
            debt = round(float(cur.fetchone()[0] or 0), 2)
        return {
            'total_paid': paid,
            'total_debt': debt,
        }

    # ── Dış Poliçeler (External Policies) CRUD ──

    def _archive_external_pdf(self, src_file_path: str, plate_no: str = "", policy_type: str = "", policy_no: str = "") -> str:
        """Dış poliçe PDF'ini dis_policeler/ klasörüne kopyalar ve göreli yolu döner."""
        if not src_file_path or not os.path.isfile(src_file_path):
            return ""
        ext_dir = os.path.join(self.archive_dir, "dis_policeler")
        os.makedirs(ext_dir, exist_ok=True)
        dest_path = self._build_unique_archive_dest(
            ext_dir, src_file_path, plate_no=plate_no, policy_type=policy_type, policy_no=policy_no
        )
        if os.path.abspath(src_file_path) != os.path.abspath(dest_path):
            shutil.copy2(src_file_path, dest_path)
        return os.path.relpath(dest_path, self.archive_dir).replace("\\", "/")

    def add_external_policy(self, customer_name, tc_no="", phone="", plate_no="",
                            ruhsat_no="", chassis_no="", insurance_company="",
                            policy_type="Trafik Sigortası", policy_no="",
                            issue_date=None, end_date=None, premium=0.0, notes="",
                            currency="TRY", original_amount=None, exchange_rate=1.0,
                            source_pdf_path=None):
        try:
            cur = self.conn.cursor()
            created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            if not issue_date:
                issue_date = datetime.now().strftime("%Y-%m-%d")
            if not end_date:
                end_date = (datetime.now() + timedelta(days=365)).strftime("%Y-%m-%d")

            curr, orig, rate, base_premium = self._resolve_currency_amounts(
                premium, currency=currency, original_amount=original_amount, exchange_rate=exchange_rate
            )
            pdf_rel = self._archive_external_pdf(
                source_pdf_path, plate_no=plate_no, policy_type=policy_type, policy_no=policy_no
            ) if source_pdf_path else ""

            cur.execute("""
                INSERT INTO external_policies (
                    customer_name, tc_no, phone, plate_no, ruhsat_no, chassis_no,
                    insurance_company, policy_type, policy_no, issue_date, end_date,
                    premium, notes, created_at, is_renewed, currency, original_amount, exchange_rate, pdf_rel_path
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
            """, (
                customer_name.strip(), (tc_no or "").strip(), (phone or "").strip(),
                tr_upper((plate_no or "").strip()), tr_upper((ruhsat_no or "").strip()),
                tr_upper((chassis_no or "").strip()), (insurance_company or "").strip(),
                (policy_type or "Trafik Sigortası").strip(), (policy_no or "").strip(),
                issue_date[:10] if issue_date else None, end_date[:10] if end_date else None,
                base_premium, (notes or "").strip(), created_at, curr, orig, rate, pdf_rel or None,
            ))
            self.conn.commit()
            return cur.lastrowid
        except sqlite3.Error as exc:
            self.conn.rollback()
            logger.error("add_external_policy hatası: %s", exc)
            raise

    def update_external_policy(self, ep_id, customer_name, tc_no="", phone="",
                               plate_no="", ruhsat_no="", chassis_no="",
                               insurance_company="", policy_type="", policy_no="",
                               issue_date=None, end_date=None, premium=0.0, notes="",
                               currency="TRY", original_amount=None, exchange_rate=1.0,
                               source_pdf_path=None):
        try:
            curr, orig, rate, base_premium = self._resolve_currency_amounts(
                premium, currency=currency, original_amount=original_amount, exchange_rate=exchange_rate
            )
            pdf_sql = ""
            extra_params = []
            if source_pdf_path and os.path.isfile(source_pdf_path):
                pdf_rel = self._archive_external_pdf(
                    source_pdf_path, plate_no=plate_no, policy_type=policy_type, policy_no=policy_no
                )
                pdf_sql = ", pdf_rel_path = ?"
                extra_params.append(pdf_rel)

            self.conn.execute(f"""
                UPDATE external_policies SET
                    customer_name = ?, tc_no = ?, phone = ?, plate_no = ?,
                    ruhsat_no = ?, chassis_no = ?, insurance_company = ?,
                    policy_type = ?, policy_no = ?, issue_date = ?, end_date = ?,
                    premium = ?, notes = ?, currency = ?, original_amount = ?, exchange_rate = ?{pdf_sql}
                WHERE id = ?
            """, (
                customer_name.strip(), (tc_no or "").strip(), (phone or "").strip(),
                tr_upper((plate_no or "").strip()), tr_upper((ruhsat_no or "").strip()),
                tr_upper((chassis_no or "").strip()), (insurance_company or "").strip(),
                (policy_type or "").strip(), (policy_no or "").strip(),
                issue_date[:10] if issue_date else None, end_date[:10] if end_date else None,
                base_premium, (notes or "").strip(), curr, orig, rate, *extra_params, ep_id,
            ))
            self.conn.commit()
        except sqlite3.Error as exc:
            self.conn.rollback()
            logger.error("update_external_policy hatası (id=%s): %s", ep_id, exc)
            raise

    def delete_external_policy(self, ep_id):
        try:
            row = self.conn.execute("SELECT pdf_rel_path FROM external_policies WHERE id = ?", (ep_id,)).fetchone()
            self.conn.execute("DELETE FROM external_policies WHERE id = ?", (ep_id,))
            self.conn.commit()
            if row and row[0]:
                abs_p = self.resolve_document_path(row[0])
                if abs_p and os.path.isfile(abs_p):
                    try:
                        os.remove(abs_p)
                    except OSError:
                        pass
        except sqlite3.Error as exc:
            self.conn.rollback()
            logger.error("delete_external_policy hatası (id=%s): %s", ep_id, exc)
            raise

    def mark_external_policy_renewed(self, ep_id: int, renewed: bool = True):
        try:
            self.conn.execute(
                "UPDATE external_policies SET is_renewed = ? WHERE id = ?",
                (1 if renewed else 0, ep_id),
            )
            self.conn.commit()
        except sqlite3.Error as exc:
            self.conn.rollback()
            logger.error("mark_external_policy_renewed hatası (id=%s): %s", ep_id, exc)
            raise

    def get_external_policy(self, ep_id):
        cur = self.conn.cursor()
        cur.execute("""
            SELECT id, customer_name, tc_no, phone, plate_no, ruhsat_no, chassis_no,
                   insurance_company, policy_type, policy_no, issue_date, end_date,
                   premium, notes, created_at, COALESCE(is_renewed, 0),
                   COALESCE(currency, 'TRY'), COALESCE(original_amount, premium), COALESCE(exchange_rate, 1.0),
                   pdf_rel_path
            FROM external_policies WHERE id = ?
        """, (ep_id,))
        return cur.fetchone()

    def list_external_policies(self, days=None, company=None, policy_type=None, search=None, expired_only=False):
        cur = self.conn.cursor()
        today = datetime.now().date()
        today_str = today.strftime("%Y-%m-%d")

        query = """
            SELECT id, customer_name, tc_no, phone, plate_no, ruhsat_no, chassis_no,
                   insurance_company, policy_type, policy_no, issue_date, end_date,
                   premium, notes, created_at, COALESCE(is_renewed, 0),
                   COALESCE(currency, 'TRY'), COALESCE(original_amount, premium), COALESCE(exchange_rate, 1.0),
                   pdf_rel_path
            FROM external_policies WHERE COALESCE(is_renewed, 0) = 0
        """
        params = []

        if expired_only:
            query += " AND end_date < ?"
            params.append(today_str)
        elif days is not None and days > 0:
            target = (today + timedelta(days=days)).strftime("%Y-%m-%d")
            query += " AND end_date >= ? AND end_date <= ?"
            params.extend([today_str, target])

        if company:
            query += " AND insurance_company = ?"
            params.append(company)

        if policy_type:
            query += " AND policy_type = ?"
            params.append(policy_type)

        if search and search.strip():
            s = f"%{tr_lower(search.strip())}%"
            query += (
                " AND (TR_LOWER(customer_name) LIKE ? "
                "OR TR_LOWER(COALESCE(plate_no, '')) LIKE ? "
                "OR TR_LOWER(COALESCE(policy_no, '')) LIKE ? "
                "OR COALESCE(phone, '') LIKE ? "
                "OR COALESCE(tc_no, '') LIKE ?)"
            )
            params.extend([s, s, s, s, s])

        query += " ORDER BY end_date ASC"
        cur.execute(query, params)
        return cur.fetchall()

    def get_all_notifications(self, max_days=None):
        """İç poliçeler, dış poliçeler ve ödenmemiş taksitlerden vadesi yaklaşan veya geçen bildirimleri döner."""
        if max_days is None:
            try:
                max_days = int(self.get_setting("notification_days", "30") or 30)
            except ValueError:
                max_days = 30

        notifications = []
        today = datetime.now().date()
        limit_date_str = (today + timedelta(days=max_days)).strftime("%Y-%m-%d")

        cur = self.conn.cursor()
        cur.execute("""
            SELECT 
                t.id, t.customer_id, c.first_name || ' ' || c.last_name as customer_name,
                c.phone, COALESCE(t.plate_no, c.plate_no, '') as plate,
                t.policy_type, t.insurance_company, t.policy_no, t.amount, t.end_date
            FROM transactions t
            JOIN customers c ON t.customer_id = c.id
            WHERE t.transaction_type = 'expense'
              AND COALESCE(t.is_adjustment, 0) = 0
              AND COALESCE(t.is_renewed, 0) = 0
              AND t.end_date IS NOT NULL AND t.end_date != ''
              AND t.end_date <= ?
            ORDER BY t.end_date ASC
        """, (limit_date_str,))
        for r in cur.fetchall():
            end_date_str = r[9][:10] if r[9] else ""
            try:
                ed = datetime.strptime(end_date_str, "%Y-%m-%d").date()
                diff_days = (ed - today).days
                is_overdue = diff_days < 0
            except ValueError:
                diff_days = 0
                is_overdue = False

            notifications.append({
                'source': 'internal',
                'source_label': 'İç Poliçe',
                'id': r[0],
                'customer_id': r[1],
                'customer_name': r[2],
                'phone': r[3] or "",
                'plate_no': r[4] or "",
                'policy_type': r[5] or "Poliçe",
                'insurance_company': r[6] or "—",
                'policy_no': r[7] or "—",
                'amount': float(r[8] or 0),
                'end_date': end_date_str,
                'days_left': diff_days,
                'is_overdue': is_overdue,
            })

        cur.execute("""
            SELECT 
                id, customer_name, phone, plate_no, policy_type,
                insurance_company, policy_no, premium, end_date
            FROM external_policies
            WHERE COALESCE(is_renewed, 0) = 0
              AND end_date IS NOT NULL AND end_date != ''
              AND end_date <= ?
            ORDER BY end_date ASC
        """, (limit_date_str,))
        for r in cur.fetchall():
            end_date_str = r[8][:10] if r[8] else ""
            try:
                ed = datetime.strptime(end_date_str, "%Y-%m-%d").date()
                diff_days = (ed - today).days
                is_overdue = diff_days < 0
            except ValueError:
                diff_days = 0
                is_overdue = False

            notifications.append({
                'source': 'external',
                'source_label': 'Dış Poliçe',
                'id': r[0],
                'customer_id': None,
                'customer_name': r[1],
                'phone': r[2] or "",
                'plate_no': r[3] or "",
                'policy_type': r[4] or "Poliçe",
                'insurance_company': r[5] or "—",
                'policy_no': r[6] or "—",
                'amount': float(r[7] or 0),
                'end_date': end_date_str,
                'days_left': diff_days,
                'is_overdue': is_overdue,
            })

        cur.execute("""
            SELECT
                i.id, i.transaction_id, i.installment_no, i.due_date, i.amount,
                t.customer_id, c.first_name || ' ' || c.last_name as customer_name,
                c.phone, COALESCE(t.plate_no, c.plate_no, '') as plate,
                t.policy_type, t.insurance_company, t.policy_no
            FROM policy_installments i
            JOIN transactions t ON i.transaction_id = t.id
            JOIN customers c ON t.customer_id = c.id
            WHERE i.is_paid = 0
              AND i.due_date <= ?
            ORDER BY i.due_date ASC
        """, (limit_date_str,))
        for r in cur.fetchall():
            due_str = r[3][:10] if r[3] else ""
            try:
                ed = datetime.strptime(due_str, "%Y-%m-%d").date()
                diff_days = (ed - today).days
                is_overdue = diff_days < 0
            except ValueError:
                diff_days = 0
                is_overdue = False

            notifications.append({
                'source': 'installment',
                'source_label': 'Taksit',
                'installment_id': r[0],
                'id': r[1],
                'customer_id': r[5],
                'customer_name': r[6],
                'phone': r[7] or "",
                'plate_no': r[8] or "",
                'policy_type': f"{r[2]}. Taksit ({r[9] or 'Poliçe'})",
                'insurance_company': r[10] or "—",
                'policy_no': r[11] or "—",
                'amount': float(r[4] or 0),
                'end_date': due_str,
                'days_left': diff_days,
                'is_overdue': is_overdue,
            })

        notifications.sort(key=lambda x: x['days_left'])
        return notifications

    # ── Kişiye Özel PDF Arşivi (Customer Documents) CRUD ──

    def get_customer_archive_folder(self, customer_id: int, create: bool = False) -> str:
        """Müşteriye özel PDF arşiv klasörü (<archive_dir>/musteri_<id>) yolunu döner."""
        folder = os.path.join(self.archive_dir, f"musteri_{int(customer_id)}")
        if create:
            os.makedirs(folder, exist_ok=True)
        return folder

    def resolve_document_path(self, rel_path: str) -> str:
        """Göreli belge yolunu arşiv kökü altında doğrular ve mutlak yol döner."""
        if not rel_path:
            return ""
        base_abs = os.path.abspath(self.archive_dir)
        cand_abs = os.path.abspath(os.path.join(base_abs, rel_path))
        try:
            if os.path.commonpath([base_abs, cand_abs]) != base_abs:
                return ""
        except ValueError:
            return ""
        return cand_abs

    @staticmethod
    def _sanitize_pdf_stem(raw_stem: str) -> str:
        """Dosya adı kökü için güvenli ASCII/Türkçe karakterleri korur."""
        cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', '_', (raw_stem or '').strip())
        cleaned = re.sub(r'\s+', '_', cleaned)
        cleaned = re.sub(r'_+', '_', cleaned).strip('_.')
        return cleaned[:90] or "belge"

    def _build_unique_archive_dest(self, target_dir: str, src_file_path: str,
                                   plate_no: str = "", policy_type: str = "", policy_no: str = "") -> str:
        _, ext = os.path.splitext(src_file_path)
        ext = (ext or ".pdf").lower()
        parts = []
        if plate_no and plate_no.strip():
            parts.append(re.sub(r'\s+', '', plate_no.strip().upper()))
        if policy_type and policy_type.strip():
            parts.append(policy_type.strip())
        if policy_no and policy_no.strip():
            parts.append(policy_no.strip())

        if parts:
            stem = self._sanitize_pdf_stem("_".join(parts))
        else:
            orig_stem = os.path.splitext(os.path.basename(src_file_path))[0]
            stem = self._sanitize_pdf_stem(orig_stem)

        candidate = os.path.join(target_dir, f"{stem}{ext}")
        src_abs = os.path.abspath(src_file_path)
        idx = 2
        while os.path.exists(candidate) and os.path.abspath(candidate) != src_abs:
            candidate = os.path.join(target_dir, f"{stem}_{idx}{ext}")
            idx += 1
        return candidate

    @staticmethod
    def _build_default_doc_title(src_file_path: str, plate_no: str = "", policy_type: str = "", policy_no: str = "") -> str:
        segments = []
        if plate_no and plate_no.strip():
            segments.append(f"[{plate_no.strip().upper()}]")
        if policy_type and policy_type.strip():
            segments.append(policy_type.strip())
        if policy_no and policy_no.strip():
            segments.append(f"No: {policy_no.strip()}")
        if segments:
            return " ".join(segments)
        return os.path.splitext(os.path.basename(src_file_path))[0] or "Belge PDF"

    def add_customer_document(
        self,
        customer_id: int,
        src_file_path: str,
        title: str = "",
        doc_type: str = "Poliçe PDF",
        transaction_id: int = None,
        plate_no: str = "",
        policy_type: str = "",
        policy_no: str = "",
        replace_existing_for_tx: bool = True,
        commit: bool = True,
    ) -> int:
        """PDF dosyasını müşterinin kişisel arşiv klasörüne kopyalar ve veritabanına bağlar."""
        if not src_file_path or not os.path.isfile(src_file_path):
            raise FileNotFoundError(f"Arşivlenecek dosya bulunamadı: {src_file_path}")

        cust_dir = self.get_customer_archive_folder(customer_id, create=True)
        if transaction_id is not None and replace_existing_for_tx:
            old_rows = self.conn.execute(
                "SELECT id, rel_path FROM customer_documents WHERE transaction_id = ?",
                (int(transaction_id),),
            ).fetchall()
            for old_id, old_rel in old_rows:
                old_abs = self.resolve_document_path(old_rel)
                if old_abs and os.path.isfile(old_abs) and os.path.abspath(old_abs) != os.path.abspath(src_file_path):
                    try:
                        os.remove(old_abs)
                    except OSError:
                        pass
                self.conn.execute("DELETE FROM customer_documents WHERE id = ?", (old_id,))

        dest_path = self._build_unique_archive_dest(
            cust_dir, src_file_path, plate_no=plate_no, policy_type=policy_type, policy_no=policy_no
        )
        if os.path.abspath(src_file_path) != os.path.abspath(dest_path):
            shutil.copy2(src_file_path, dest_path)

        rel_path = os.path.relpath(dest_path, self.archive_dir).replace("\\", "/")
        file_name = os.path.basename(dest_path)
        file_size = os.path.getsize(dest_path) if os.path.isfile(dest_path) else 0
        final_title = (title or "").strip() or self._build_default_doc_title(
            src_file_path, plate_no=plate_no, policy_type=policy_type, policy_no=policy_no
        )
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        cur = self.conn.cursor()
        cur.execute("""
            INSERT INTO customer_documents (
                customer_id, transaction_id, doc_type, title, file_name, rel_path, file_size, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            int(customer_id),
            int(transaction_id) if transaction_id is not None else None,
            (doc_type or "Poliçe PDF").strip(),
            final_title,
            file_name,
            rel_path,
            int(file_size),
            now_str,
        ))
        doc_id = cur.lastrowid
        if commit:
            self.conn.commit()
        return doc_id

    def _row_to_doc_dict(self, r) -> dict:
        abs_p = self.resolve_document_path(r[6])
        return {
            "id": int(r[0]),
            "customer_id": int(r[1]),
            "transaction_id": int(r[2]) if r[2] is not None else None,
            "doc_type": r[3] or "Poliçe PDF",
            "title": r[4] or r[5] or "Belge PDF",
            "file_name": r[5] or "",
            "rel_path": r[6] or "",
            "abs_path": abs_p,
            "exists": bool(abs_p and os.path.isfile(abs_p)),
            "file_size": int(r[7] or 0),
            "created_at": r[8] or "",
            "plate_no": (r[9] or "") if len(r) > 9 else "",
            "policy_type": (r[10] or "") if len(r) > 10 else "",
            "policy_no": (r[11] or "") if len(r) > 11 else "",
            "insurance_company": (r[12] or "") if len(r) > 12 else "",
        }

    def list_customer_documents(self, customer_id: int, transaction_id: int = None) -> list[dict]:
        cur = self.conn.cursor()
        sql = """
            SELECT d.id, d.customer_id, d.transaction_id, d.doc_type, d.title,
                   d.file_name, d.rel_path, d.file_size, d.created_at,
                   t.plate_no, t.policy_type, t.policy_no, t.insurance_company
            FROM customer_documents d
            LEFT JOIN transactions t ON d.transaction_id = t.id
            WHERE d.customer_id = ?
        """
        params = [int(customer_id)]
        if transaction_id is not None:
            sql += " AND d.transaction_id = ?"
            params.append(int(transaction_id))
        sql += " ORDER BY d.created_at DESC, d.id DESC"
        cur.execute(sql, params)
        return [self._row_to_doc_dict(r) for r in cur.fetchall()]

    def get_customer_document(self, doc_id: int):
        cur = self.conn.cursor()
        cur.execute("""
            SELECT d.id, d.customer_id, d.transaction_id, d.doc_type, d.title,
                   d.file_name, d.rel_path, d.file_size, d.created_at,
                   t.plate_no, t.policy_type, t.policy_no, t.insurance_company
            FROM customer_documents d
            LEFT JOIN transactions t ON d.transaction_id = t.id
            WHERE d.id = ?
        """, (int(doc_id),))
        row = cur.fetchone()
        return self._row_to_doc_dict(row) if row else None

    def get_document_for_transaction(self, transaction_id: int):
        if transaction_id is None:
            return None
        cur = self.conn.cursor()
        cur.execute("""
            SELECT d.id, d.customer_id, d.transaction_id, d.doc_type, d.title,
                   d.file_name, d.rel_path, d.file_size, d.created_at,
                   t.plate_no, t.policy_type, t.policy_no, t.insurance_company
            FROM customer_documents d
            LEFT JOIN transactions t ON d.transaction_id = t.id
            WHERE d.transaction_id = ?
            ORDER BY d.id DESC LIMIT 1
        """, (int(transaction_id),))
        row = cur.fetchone()
        return self._row_to_doc_dict(row) if row else None

    def get_transaction_document_map(self, customer_id: int = None) -> dict[int, dict]:
        cur = self.conn.cursor()
        sql = """
            SELECT d.id, d.customer_id, d.transaction_id, d.doc_type, d.title,
                   d.file_name, d.rel_path, d.file_size, d.created_at,
                   t.plate_no, t.policy_type, t.policy_no, t.insurance_company
            FROM customer_documents d
            LEFT JOIN transactions t ON d.transaction_id = t.id
            WHERE d.transaction_id IS NOT NULL
        """
        params = []
        if customer_id is not None:
            sql += " AND d.customer_id = ?"
            params.append(int(customer_id))
        sql += " ORDER BY d.id ASC"
        cur.execute(sql, params)
        doc_map = {}
        for r in cur.fetchall():
            d = self._row_to_doc_dict(r)
            if d["transaction_id"] is not None:
                doc_map[d["transaction_id"]] = d
        return doc_map

    def update_customer_document_title(self, doc_id: int, new_title: str) -> bool:
        cleaned = (new_title or "").strip()
        if not cleaned:
            return False
        cur = self.conn.execute(
            "UPDATE customer_documents SET title = ? WHERE id = ?",
            (cleaned, int(doc_id)),
        )
        self.conn.commit()
        return cur.rowcount > 0

    def delete_customer_document(self, doc_id: int, delete_file: bool = True) -> bool:
        row = self.conn.execute("SELECT rel_path FROM customer_documents WHERE id = ?", (int(doc_id),)).fetchone()
        if not row:
            return False
        self.conn.execute("DELETE FROM customer_documents WHERE id = ?", (int(doc_id),))
        self.conn.commit()
        if delete_file and row[0]:
            abs_p = self.resolve_document_path(row[0])
            if abs_p and os.path.isfile(abs_p):
                try:
                    os.remove(abs_p)
                except OSError as exc:
                    logger.warning("Arşiv PDF silinemedi (%s): %s", abs_p, exc)
        return True

    @staticmethod
    def _masked_token_matches(masked: str, actual: str, min_literal: int = 2) -> bool:
        """'53*******68' veya 'İb****' gibi maskeli alanların gerçek değerle uyumunu kontrol eder."""
        if not masked or not actual or '*' not in masked:
            return False
        lit_count = sum(1 for c in masked if c not in ('*', ' ', '-', '.', '(', ')'))
        if lit_count < min_literal:
            return False
        parts = [re.escape(p) for p in re.sub(r'\*+', '*', masked).split('*')]
        pat = '^' + '.*'.join(parts) + '$'
        return bool(re.match(pat, actual))

    def find_matching_customers_for_pdf(self, parsed: dict) -> list[dict]:
        """
        Ayrıştırılmış poliçe PDF bilgisini mevcut müşteriler ve geçmiş araç kayıtlarıyla eşleştirir.
        Tam eşleşme (TC, plaka, ad soyad, ruhsat, telefon) ve maskeli eşleşmelere puan verir.
        """
        if not parsed:
            return []

        p_tc_raw = re.sub(r'[^\d*]', '', str(parsed.get('tc_no') or ''))
        p_plate_raw = (parsed.get('plate_no') or '').strip()
        p_plate_norm = re.sub(r'\s+', '', tr_upper(p_plate_raw)) if ('*' not in p_plate_raw and p_plate_raw) else ''
        p_ruhsat_norm = re.sub(r'\s+', '', tr_upper((parsed.get('ruhsat_no') or '').strip()))
        if '*' in p_ruhsat_norm or len(p_ruhsat_norm) < 4:
            p_ruhsat_norm = ''
        p_phone_raw = re.sub(r'[^\d*]', '', str(parsed.get('phone') or ''))
        p_phone_digits = p_phone_raw if ('*' not in p_phone_raw and len(p_phone_raw) >= 10) else ''
        p_name_raw = (parsed.get('customer_name') or '').strip()
        p_name_norm = re.sub(r'\s+', ' ', tr_lower(p_name_raw))

        # Müşterilerin poliçe geçmişindeki tüm plaka ve ruhsat numaralarını topla
        tx_rows = self.conn.execute("""
            SELECT customer_id, plate_no, ruhsat_no
            FROM transactions
            WHERE (plate_no IS NOT NULL AND plate_no != '')
               OR (ruhsat_no IS NOT NULL AND ruhsat_no != '')
        """).fetchall()
        cust_plates = {}
        cust_ruhsats = {}
        for cid_t, pl_t, rh_t in tx_rows:
            cid_t = int(cid_t)
            if pl_t:
                cust_plates.setdefault(cid_t, set()).add(re.sub(r'\s+', '', tr_upper(pl_t)))
            if rh_t:
                cust_ruhsats.setdefault(cid_t, set()).add(re.sub(r'\s+', '', tr_upper(rh_t)))

        cust_rows = self.conn.execute("""
            SELECT id, first_name, last_name, tc_no, phone, plate_no, ruhsat_no
            FROM customers
        """).fetchall()

        matches = []
        for cid, fn, ln, c_tc, c_phone, c_plate, c_ruhsat in cust_rows:
            cid = int(cid)
            score = 0
            reasons = []

            full_name = f"{fn or ''} {ln or ''}".strip()
            c_name_norm = re.sub(r'\s+', ' ', tr_lower(full_name))
            c_tc_clean = re.sub(r'\D', '', str(c_tc or ''))
            c_phone_clean = re.sub(r'\D', '', str(c_phone or ''))

            plates = set(cust_plates.get(cid, set()))
            if c_plate:
                plates.add(re.sub(r'\s+', '', tr_upper(c_plate)))

            ruhsats = set(cust_ruhsats.get(cid, set()))
            if c_ruhsat:
                ruhsats.add(re.sub(r'\s+', '', tr_upper(c_ruhsat)))

            # 1. TC Kimlik / VKN
            if p_tc_raw:
                if '*' not in p_tc_raw and len(p_tc_raw) >= 10 and c_tc_clean == p_tc_raw:
                    score += 100
                    reasons.append("TC/VKN")
                elif '*' in p_tc_raw:
                    if c_tc_clean and self._masked_token_matches(p_tc_raw, c_tc_clean, min_literal=2):
                        score += 55
                        reasons.append("Maskeli TC")
                    elif str(c_tc or '').strip() == p_tc_raw and sum(ch.isdigit() for ch in p_tc_raw) >= 2:
                        score += 55
                        reasons.append("Maskeli TC")

            # 2. Araç Plakası (Müşteri kartı + tüm geçmiş poliçe plakaları)
            if p_plate_norm and p_plate_norm in plates:
                score += 90
                reasons.append("Plaka")

            # 3. Ad Soyad (Tam veya ilk+soyad maskeli)
            if p_name_norm and c_name_norm:
                if '*' not in p_name_norm:
                    if p_name_norm == c_name_norm:
                        score += 85
                        reasons.append("Ad Soyad")
                else:
                    p_words = p_name_norm.split()
                    c_words = c_name_norm.split()
                    if len(p_words) >= 2 and len(c_words) >= 2:
                        first_ok = (
                            self._masked_token_matches(p_words[0], c_words[0], min_literal=1)
                            if '*' in p_words[0] else p_words[0] == c_words[0]
                        )
                        last_ok = (
                            self._masked_token_matches(p_words[-1], c_words[-1], min_literal=1)
                            if '*' in p_words[-1] else p_words[-1] == c_words[-1]
                        )
                        if first_ok and last_ok:
                            score += 45
                            reasons.append("Maskeli Ad Soyad")

            # 4. Ruhsat Seri No
            if p_ruhsat_norm and p_ruhsat_norm in ruhsats:
                score += 80
                reasons.append("Ruhsat No")

            # 5. Telefon
            if p_phone_digits and c_phone_clean and c_phone_clean[-10:] == p_phone_digits[-10:]:
                score += 75
                reasons.append("Telefon")
            elif p_phone_raw and '*' in p_phone_raw and c_phone_clean:
                c_tail10 = c_phone_clean[-10:]
                p_tail = p_phone_raw.lstrip('0')
                if len(c_tail10) == 10 and self._masked_token_matches(p_tail, c_tail10, min_literal=3):
                    score += 45
                    reasons.append("Maskeli Telefon")

            if score > 0:
                matches.append({
                    'id': cid,
                    'full_name': full_name,
                    'plate_no': c_plate or (next(iter(plates), "")),
                    'tc_no': c_tc or "",
                    'phone': c_phone or "",
                    'score': score,
                    'reasons': reasons,
                })

        matches.sort(key=lambda m: (-m['score'], m['full_name']))
        return matches

    def close(self):
        try:
            self.conn.close()
        except sqlite3.Error as exc:
            logger.warning("Veritabanı kapatma hatası: %s", exc)
        if self._owns_temp_archive and self.archive_dir and os.path.isdir(self.archive_dir):
            shutil.rmtree(self.archive_dir, ignore_errors=True)
