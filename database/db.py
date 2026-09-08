import sqlite3
from datetime import datetime, timedelta
from constants import DB_NAME


class Database:
    def __init__(self, db_path=DB_NAME):
        self.conn = sqlite3.connect(db_path)
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._create_tables()
        self._migrate_schema()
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
            created_at TEXT
        )""")
        self.conn.commit()

    def _migrate_schema(self):
        """Mevcut veritabanına sigorta ve ruhsat sütunlarını ekler."""
        columns_to_add = [
            ("customers", "plate_no", "TEXT"),
            ("customers", "ruhsat_no", "TEXT"),
            ("transactions", "policy_type", "TEXT"),
            ("transactions", "insurance_company", "TEXT"),
            ("transactions", "policy_no", "TEXT"),
            ("transactions", "plate_no", "TEXT"),
            ("transactions", "end_date", "TEXT"),
            ("transactions", "ruhsat_no", "TEXT"),
        ]
        for table, col, col_type in columns_to_add:
            cur = self.conn.execute(f"PRAGMA table_info({table})")
            existing_cols = {row[1] for row in cur.fetchall()}
            if col not in existing_cols:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}")
                self.conn.commit()

    def _clean_and_sync(self):
        """Yetim kayıtları temizler."""
        try:
            self.conn.execute("DELETE FROM transactions WHERE customer_id NOT IN (SELECT id FROM customers)")
            self.conn.commit()
        except sqlite3.Error:
            pass

    # ── Müşteri CRUD ──

    def add_customer(self, first_name, last_name, tc_no, phone, address, notes, debt, plate_no="", ruhsat_no=""):
        tc_no_db = tc_no.strip() if tc_no and tc_no.strip() else None
        phone_db = phone.strip() if phone and phone.strip() else None
        plate_db = plate_no.strip().upper() if plate_no and plate_no.strip() else None
        ruhsat_db = ruhsat_no.strip().upper() if ruhsat_no and ruhsat_no.strip() else None
        try:
            cur = self.conn.cursor()
            initial_debt = float(debt or 0)
            cur.execute(
                "INSERT INTO customers (first_name, last_name, tc_no, phone, address, notes, debt, plate_no, ruhsat_no) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (first_name, last_name, tc_no_db, phone_db, address, notes, initial_debt, plate_db, ruhsat_db))
            cust_id = cur.lastrowid

            if initial_debt > 0:
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self.conn.execute(
                    "INSERT INTO transactions (customer_id, amount, description, transaction_type, payment_type, date, plate_no, ruhsat_no) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (cust_id, initial_debt, "Açılış Borç Bakiyesi", "expense", "cash", now_str, plate_db, ruhsat_db))
            elif initial_debt < 0:
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self.conn.execute(
                    "INSERT INTO transactions (customer_id, amount, description, transaction_type, payment_type, date, plate_no, ruhsat_no) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (cust_id, abs(initial_debt), "Açılış Fazla Ödeme (Avans)", "income", "cash", now_str, plate_db, ruhsat_db))

            self.conn.commit()
            return cust_id
        except Exception:
            self.conn.rollback()
            raise

    def update_customer(self, cust_id, first_name, last_name, tc_no, phone, address, notes, debt, plate_no="", ruhsat_no=""):
        tc_no_db = tc_no.strip() if tc_no and tc_no.strip() else None
        phone_db = phone.strip() if phone and phone.strip() else None
        plate_db = plate_no.strip().upper() if plate_no and plate_no.strip() else None
        ruhsat_db = ruhsat_no.strip().upper() if ruhsat_no and ruhsat_no.strip() else None

        try:
            # Mevcut bakiyeyi al ve farkı hesapla
            cur = self.conn.cursor()
            cur.execute("SELECT debt FROM customers WHERE id=?", (cust_id,))
            row = cur.fetchone()
            old_debt = float(row[0]) if row else 0.0
            new_debt = float(debt or 0)
            diff = new_debt - old_debt

            self.conn.execute(
                "UPDATE customers SET first_name=?, last_name=?, tc_no=?, phone=?, address=?, notes=?, debt=?, plate_no=?, ruhsat_no=? WHERE id=?",
                (first_name, last_name, tc_no_db, phone_db, address, notes, new_debt, plate_db, ruhsat_db, cust_id))

            # Bakiye değişmişse düzeltme işlemi ekle (tutarsızlığı önlemek için)
            if abs(diff) > 0.001:
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                if diff > 0:
                    self.conn.execute(
                        "INSERT INTO transactions (customer_id, amount, description, transaction_type, payment_type, date, plate_no, ruhsat_no) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (cust_id, abs(diff), "Bakiye Düzeltmesi", "expense", "cash", now_str, plate_db, ruhsat_db))
                else:
                    self.conn.execute(
                        "INSERT INTO transactions (customer_id, amount, description, transaction_type, payment_type, date, plate_no, ruhsat_no) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (cust_id, abs(diff), "Bakiye Düzeltmesi", "income", "cash", now_str, plate_db, ruhsat_db))

            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def delete_customer(self, cust_id):
        try:
            self.conn.execute("DELETE FROM transactions WHERE customer_id=?", (cust_id,))
            self.conn.execute("DELETE FROM customers WHERE id=?", (cust_id,))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def list_customers(self, filter_text=None):
        cur = self.conn.cursor()
        if filter_text:
            like = f"%{filter_text}%"
            cur.execute("""
                SELECT id, first_name, last_name, tc_no, phone, address, notes, debt, plate_no, ruhsat_no
                FROM customers
                WHERE first_name LIKE ? OR last_name LIKE ? OR phone LIKE ? OR tc_no LIKE ? OR plate_no LIKE ? OR ruhsat_no LIKE ?
                ORDER BY last_name, first_name
            """, (like, like, like, like, like, like))
        else:
            cur.execute("""
                SELECT id, first_name, last_name, tc_no, phone, address, notes, debt, plate_no, ruhsat_no
                FROM customers
                ORDER BY last_name, first_name
            """)
        return cur.fetchall()

    def get_customer(self, cust_id):
        cur = self.conn.cursor()
        cur.execute(
            "SELECT id, first_name, last_name, tc_no, phone, address, notes, debt, plate_no, ruhsat_no FROM customers WHERE id=?",
            (cust_id,))
        return cur.fetchone()

    def get_debt_summary(self):
        cur = self.conn.cursor()
        cur.execute("SELECT COALESCE(SUM(debt), 0) FROM customers WHERE debt > 0")
        total_receivable = float(cur.fetchone()[0] or 0)
        cur.execute("SELECT COALESCE(SUM(ABS(debt)), 0) FROM customers WHERE debt < 0")
        total_prepaid = float(cur.fetchone()[0] or 0)
        net = total_receivable - total_prepaid
        return {
            'receivable': total_receivable,
            'prepaid': total_prepaid,
            'net': net
        }

    # ── İşlem & Poliçe CRUD ──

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

    def add_transaction(self, customer_id, amount, description, transaction_type, payment_type,
                        date=None, policy_type=None, insurance_company=None, policy_no=None,
                        plate_no=None, end_date=None, ruhsat_no=None):
        date = self._normalize_date(date)
        plate_no = plate_no.strip().upper() if plate_no and plate_no.strip() else None
        ruhsat_no = ruhsat_no.strip().upper() if ruhsat_no and ruhsat_no.strip() else None

        try:
            safe_amount = float(amount or 0)
            self.conn.execute("""
                INSERT INTO transactions (
                    customer_id, amount, description, transaction_type, payment_type, date,
                    policy_type, insurance_company, policy_no, plate_no, end_date, ruhsat_no
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (customer_id, safe_amount, description, transaction_type, payment_type, date,
                  policy_type, insurance_company, policy_no, plate_no, end_date, ruhsat_no))

            change = -abs(safe_amount) if transaction_type == 'income' else abs(safe_amount)
            self.conn.execute("UPDATE customers SET debt = debt + ? WHERE id = ?", (change, customer_id))

            if plate_no:
                self.conn.execute("UPDATE customers SET plate_no = COALESCE(plate_no, ?) WHERE id = ?",
                                  (plate_no, customer_id))
            if ruhsat_no:
                self.conn.execute("UPDATE customers SET ruhsat_no = COALESCE(ruhsat_no, ?) WHERE id = ?",
                                  (ruhsat_no, customer_id))

            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def delete_transaction(self, transaction_id):
        try:
            cur = self.conn.cursor()
            cur.execute("SELECT customer_id, amount, transaction_type FROM transactions WHERE id=?", (transaction_id,))
            transaction = cur.fetchone()
            if transaction:
                customer_id, amount, transaction_type = transaction
                change = amount if transaction_type == 'income' else -amount
                self.conn.execute("UPDATE customers SET debt = debt + ? WHERE id = ?", (change, customer_id))
                self.conn.execute("DELETE FROM transactions WHERE id=?", (transaction_id,))
                self.conn.commit()
                return True
            return False
        except Exception:
            self.conn.rollback()
            raise

    def update_transaction(self, transaction_id, amount, description, transaction_type, payment_type,
                           date=None, policy_type=None, insurance_company=None, policy_no=None,
                           plate_no=None, end_date=None, ruhsat_no=None):
        try:
            cur = self.conn.cursor()
            cur.execute("SELECT customer_id, amount, transaction_type FROM transactions WHERE id=?", (transaction_id,))
            old = cur.fetchone()
            if not old:
                return False
            customer_id, old_amount, old_type = old
            old_change = float(old_amount or 0) if old_type == 'income' else -float(old_amount or 0)
            safe_amount = float(amount or 0)
            new_change = -abs(safe_amount) if transaction_type == 'income' else abs(safe_amount)
            self.conn.execute("UPDATE customers SET debt = debt + ? WHERE id = ?", (old_change + new_change, customer_id))

            date_str = self._normalize_date(date)
            plate_no = plate_no.strip().upper() if plate_no and plate_no.strip() else None
            ruhsat_no = ruhsat_no.strip().upper() if ruhsat_no and ruhsat_no.strip() else None

            self.conn.execute("""
                UPDATE transactions SET
                    amount=?, description=?, transaction_type=?, payment_type=?, date=?,
                    policy_type=?, insurance_company=?, policy_no=?, plate_no=?, end_date=?, ruhsat_no=?
                WHERE id=?
            """, (safe_amount, description, transaction_type, payment_type, date_str,
                  policy_type, insurance_company, policy_no, plate_no, end_date, ruhsat_no, transaction_id))
            self.conn.commit()
            return True
        except Exception:
            self.conn.rollback()
            raise

    # ── İşlem & Poliçe Sorgulama ──

    def get_transactions(self, customer_id, filters=None):
        cur = self.conn.cursor()
        query = """
            SELECT id, amount, description, transaction_type, payment_type, date,
                   policy_type, insurance_company, policy_no, plate_no, end_date, ruhsat_no
            FROM transactions WHERE customer_id = ?
        """
        params = [customer_id]
        if filters:
            if filters.get('type'):
                query += " AND transaction_type = ?"
                params.append(filters['type'])
            if filters.get('payment'):
                query += " AND payment_type = ?"
                params.append(filters['payment'])
            if filters.get('policy_type'):
                query += " AND policy_type = ?"
                params.append(filters['policy_type'])
            if filters.get('company'):
                query += " AND insurance_company = ?"
                params.append(filters['company'])
            if filters.get('start_date'):
                query += " AND date >= ?"
                params.append(filters['start_date'].strftime("%Y-%m-%d"))
            if filters.get('end_date'):
                query += " AND date <= ?"
                params.append(filters['end_date'].strftime("%Y-%m-%d") + " 23:59:59")
        query += " ORDER BY date DESC"
        cur.execute(query, params)
        return cur.fetchall()

    def get_all_transactions(self, filters=None):
        cur = self.conn.cursor()
        query = """
            SELECT t.id, t.amount, t.description, t.transaction_type, t.payment_type, t.date,
                c.first_name || ' ' || c.last_name as customer_name,
                t.policy_type, t.insurance_company, t.policy_no, t.plate_no, t.end_date, c.phone, t.ruhsat_no
            FROM transactions t
            JOIN customers c ON t.customer_id = c.id
        """
        params = []
        conditions = []
        if filters:
            if filters.get('type'):
                conditions.append("t.transaction_type = ?")
                params.append(filters['type'])
            if filters.get('payment'):
                conditions.append("t.payment_type = ?")
                params.append(filters['payment'])
            if filters.get('policy_type'):
                conditions.append("t.policy_type = ?")
                params.append(filters['policy_type'])
            if filters.get('company'):
                conditions.append("t.insurance_company = ?")
                params.append(filters['company'])
            if filters.get('search_text'):
                st = f"%{filters['search_text']}%"
                conditions.append("(t.plate_no LIKE ? OR t.policy_no LIKE ? OR t.ruhsat_no LIKE ? OR c.first_name LIKE ? OR c.last_name LIKE ?)")
                params.extend([st, st, st, st, st])
            if filters.get('start_date'):
                conditions.append("t.date >= ?")
                params.append(filters['start_date'].strftime("%Y-%m-%d"))
            if filters.get('end_date'):
                conditions.append("t.date <= ?")
                params.append(filters['end_date'].strftime("%Y-%m-%d") + " 23:59:59")
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY t.date DESC"
        cur.execute(query, params)
        return cur.fetchall()

    def get_upcoming_renewals(self, days=30, expired_only=False, company=None, policy_type=None):
        """Vadesi yaklaşan veya dolmuş poliçeleri getirir."""
        cur = self.conn.cursor()
        now_date = datetime.now().strftime("%Y-%m-%d")
        future_date = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d")

        query = """
            SELECT t.id, t.customer_id, c.first_name || ' ' || c.last_name as customer_name,
                   c.phone, t.plate_no, t.policy_type, t.insurance_company, t.policy_no,
                   t.amount, t.end_date, t.date, t.ruhsat_no
            FROM transactions t
            JOIN customers c ON t.customer_id = c.id
            WHERE t.transaction_type = 'expense' AND t.end_date IS NOT NULL AND t.end_date != ''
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
        """Şirket bazlı aylık/yıllık poliçe adedi ve üretim (ciro) raporu."""
        cur = self.conn.cursor()
        year = year or datetime.now().year
        date_pattern = f"{year}-{month:02d}%" if month else f"{year}%"

        cur.execute("""
            SELECT 
                COALESCE(t.insurance_company, 'Belirtilmemiş') as company,
                COUNT(t.id) as policy_count,
                COALESCE(SUM(t.amount), 0) as total_premium
            FROM transactions t
            JOIN customers c ON t.customer_id = c.id
            WHERE t.transaction_type = 'expense' AND t.date LIKE ?
            GROUP BY company
            ORDER BY total_premium DESC
        """, (date_pattern,))
        company_stats = cur.fetchall()

        cur.execute("""
            SELECT 
                COALESCE(t.policy_type, 'Diğer') as p_type,
                COUNT(t.id) as policy_count,
                COALESCE(SUM(t.amount), 0) as total_premium
            FROM transactions t
            JOIN customers c ON t.customer_id = c.id
            WHERE t.transaction_type = 'expense' AND t.date LIKE ?
            GROUP BY p_type
            ORDER BY total_premium DESC
        """, (date_pattern,))
        type_stats = cur.fetchall()

        return {
            'companies': company_stats,
            'types': type_stats
        }

    def get_transaction_stats(self, customer_id=None):
        cur = self.conn.cursor()
        if customer_id:
            cur.execute("SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE customer_id = ? AND transaction_type = 'income'", (customer_id,))
            paid = float(cur.fetchone()[0] or 0)
            cur.execute("SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE customer_id = ? AND transaction_type = 'expense'", (customer_id,))
            debt = float(cur.fetchone()[0] or 0)
        else:
            cur.execute("SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE transaction_type = 'income'")
            paid = float(cur.fetchone()[0] or 0)
            cur.execute("SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE transaction_type = 'expense'")
            debt = float(cur.fetchone()[0] or 0)
        return {
            'total_paid': paid,
            'total_debt': debt
        }

    # ── Dış Poliçeler (External Policies) CRUD ──

    def add_external_policy(self, customer_name, tc_no="", phone="", plate_no="",
                            ruhsat_no="", chassis_no="", insurance_company="",
                            policy_type="Trafik Sigortası", policy_no="",
                            issue_date=None, end_date=None, premium=0.0, notes=""):
        try:
            cur = self.conn.cursor()
            created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            if not issue_date:
                issue_date = datetime.now().strftime("%Y-%m-%d")
            if not end_date:
                end_date = (datetime.now() + timedelta(days=365)).strftime("%Y-%m-%d")

            cur.execute("""
                INSERT INTO external_policies (
                    customer_name, tc_no, phone, plate_no, ruhsat_no, chassis_no,
                    insurance_company, policy_type, policy_no, issue_date, end_date,
                    premium, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                customer_name.strip(), (tc_no or "").strip(), (phone or "").strip(),
                (plate_no or "").strip().upper(), (ruhsat_no or "").strip().upper(),
                (chassis_no or "").strip().upper(), (insurance_company or "").strip(),
                (policy_type or "Trafik Sigortası").strip(), (policy_no or "").strip(),
                issue_date[:10] if issue_date else None, end_date[:10] if end_date else None,
                float(premium or 0), (notes or "").strip(), created_at
            ))
            self.conn.commit()
            return cur.lastrowid
        except Exception:
            self.conn.rollback()
            raise

    def update_external_policy(self, ep_id, customer_name, tc_no="", phone="",
                               plate_no="", ruhsat_no="", chassis_no="",
                               insurance_company="", policy_type="", policy_no="",
                               issue_date=None, end_date=None, premium=0.0, notes=""):
        try:
            cur = self.conn.cursor()
            cur.execute("""
                UPDATE external_policies SET
                    customer_name = ?, tc_no = ?, phone = ?, plate_no = ?,
                    ruhsat_no = ?, chassis_no = ?, insurance_company = ?,
                    policy_type = ?, policy_no = ?, issue_date = ?, end_date = ?,
                    premium = ?, notes = ?
                WHERE id = ?
            """, (
                customer_name.strip(), (tc_no or "").strip(), (phone or "").strip(),
                (plate_no or "").strip().upper(), (ruhsat_no or "").strip().upper(),
                (chassis_no or "").strip().upper(), (insurance_company or "").strip(),
                (policy_type or "").strip(), (policy_no or "").strip(),
                issue_date[:10] if issue_date else None, end_date[:10] if end_date else None,
                float(premium or 0), (notes or "").strip(), ep_id
            ))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def delete_external_policy(self, ep_id):
        try:
            self.conn.execute("DELETE FROM external_policies WHERE id = ?", (ep_id,))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def get_external_policy(self, ep_id):
        cur = self.conn.cursor()
        cur.execute("SELECT * FROM external_policies WHERE id = ?", (ep_id,))
        return cur.fetchone()

    def list_external_policies(self, days=None, company=None, policy_type=None, search=None, expired_only=False):
        cur = self.conn.cursor()
        today = datetime.now().date()
        today_str = today.strftime("%Y-%m-%d")

        query = "SELECT * FROM external_policies WHERE 1=1"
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

        if search:
            s = f"%{search.strip().upper()}%"
            query += " AND (UPPER(customer_name) LIKE ? OR UPPER(plate_no) LIKE ? OR UPPER(policy_no) LIKE ? OR phone LIKE ? OR tc_no LIKE ?)"
            params.extend([s, s, s, s, s])

        query += " ORDER BY end_date ASC"
        cur.execute(query, params)
        return cur.fetchall()

    def get_all_notifications(self, max_days=30):
        """İç yenilemeler ve dış poliçelerden vadesi yaklaşan veya geçen tüm bildirimleri döner."""
        notifications = []
        today = datetime.now().date()
        today_str = today.strftime("%Y-%m-%d")
        limit_date_str = (today + timedelta(days=max_days)).strftime("%Y-%m-%d")

        # 1. İç Acente Poliçeleri (Transactions)
        cur = self.conn.cursor()
        cur.execute("""
            SELECT 
                t.id, t.customer_id, c.first_name || ' ' || c.last_name as customer_name,
                c.phone, COALESCE(t.plate_no, c.plate_no, '') as plate,
                t.policy_type, t.insurance_company, t.policy_no, t.amount, t.end_date
            FROM transactions t
            JOIN customers c ON t.customer_id = c.id
            WHERE t.transaction_type = 'expense' 
              AND t.end_date IS NOT NULL AND t.end_date != ''
              AND t.end_date <= ?
            ORDER BY t.end_date ASC
        """, (limit_date_str,))
        internal_rows = cur.fetchall()

        for r in internal_rows:
            end_date_str = r[9][:10] if r[9] else ""
            try:
                ed = datetime.strptime(end_date_str, "%Y-%m-%d").date()
                diff_days = (ed - today).days
                is_overdue = diff_days < 0
            except Exception:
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
                'is_overdue': is_overdue
            })

        # 2. Dış Acente Poliçeleri (External Policies)
        cur.execute("""
            SELECT 
                id, customer_name, phone, plate_no, policy_type,
                insurance_company, policy_no, premium, end_date
            FROM external_policies
            WHERE end_date IS NOT NULL AND end_date != ''
              AND end_date <= ?
            ORDER BY end_date ASC
        """, (limit_date_str,))
        external_rows = cur.fetchall()

        for r in external_rows:
            end_date_str = r[8][:10] if r[8] else ""
            try:
                ed = datetime.strptime(end_date_str, "%Y-%m-%d").date()
                diff_days = (ed - today).days
                is_overdue = diff_days < 0
            except Exception:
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
                'is_overdue': is_overdue
            })

        # En acilden uzağa sırala (Vadesi en çok geçenler en üstte, sonra en yakın bitenler)
        notifications.sort(key=lambda x: x['days_left'])
        return notifications

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass
