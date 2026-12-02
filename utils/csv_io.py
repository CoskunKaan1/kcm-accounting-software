import csv
import sqlite3
from utils.formatting import tr_lower
from utils.logger import get_logger

logger = get_logger(__name__)

CUSTOMER_CSV_HEADERS = [
    "ID", "Ad", "Soyad", "TC No", "Telefon", "Adres", "Notlar", "Bakiye", "Plaka", "Ruhsat No"
]

TRANSACTION_CSV_HEADERS = [
    "ID", "Tutar", "Açıklama", "Tür", "Ödeme Şekli", "Tarih", "Müşteri",
    "Poliçe Türü", "Şirket", "Poliçe No", "Plaka", "Vade Bitiş", "Telefon", "Ruhsat No"
]


def write_customers_csv(file_path: str, customers: list) -> None:
    with open(file_path, mode="w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(CUSTOMER_CSV_HEADERS)
        for c in customers:
            writer.writerow(c[:10])


def write_transactions_csv(file_path: str, transactions: list) -> None:
    with open(file_path, mode="w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(TRANSACTION_CSV_HEADERS)
        for t in transactions:
            writer.writerow(t[:14])


def import_customers_from_csv(file_path: str, db) -> tuple[int, int]:
    """
    Başlık duyarlı (header-aware) müşteri CSV içe aktarımı.
    Hem uygulamanın kendi dışa aktardığı 10 sütunlu CSV'yi hem de basit (Ad;Soyad;Telefon;Plaka;Ruhsat) CSV'leri destekler.
    Döndürür: (eklenen_sayisi, atlanan_sayisi)
    """
    added = 0
    skipped = 0

    with open(file_path, mode="r", encoding="utf-8-sig") as f:
        sample = f.read(4096)
        delimiter = ";" if sample.count(";") >= sample.count(",") else ","
        f.seek(0)
        reader = csv.reader(f, delimiter=delimiter)
        first_row = next(reader, None)
        if not first_row:
            return 0, 0

        norm_headers = [tr_lower(col.strip()) for col in first_row]

        header_aliases = {
            "first_name": {"ad", "adı", "adi", "isim", "first_name", "firstname"},
            "last_name": {"soyad", "soyadı", "soyadi", "soyisim", "last_name", "lastname"},
            "tc_no": {"tc no", "tc", "tckn", "tc kimlik no", "vkn", "tc_no"},
            "phone": {"telefon", "tel", "gsm", "cep", "phone"},
            "address": {"adres", "address"},
            "notes": {"notlar", "not", "notes"},
            "debt": {"bakiye", "borç", "borc", "kalan bakiye", "debt", "balance"},
            "plate_no": {"plaka", "araç plakası", "arac plakasi", "plate", "plate_no"},
            "ruhsat_no": {"ruhsat no", "ruhsat", "belge no", "ruhsat seri no", "ruhsat_no"},
        }

        col_map = {}
        for idx, h in enumerate(norm_headers):
            for field, aliases in header_aliases.items():
                if h in aliases and field not in col_map:
                    col_map[field] = idx

        has_known_header = "first_name" in col_map or "last_name" in col_map

        def _extract_from_row(row):
            if has_known_header:
                def get_col(field, default=""):
                    i = col_map.get(field)
                    return row[i].strip() if (i is not None and i < len(row)) else default

                raw_debt = get_col("debt", "0").replace("₺", "").replace(" ", "")
                if "," in raw_debt and "." in raw_debt:
                    raw_debt = raw_debt.replace(".", "").replace(",", ".")
                elif "," in raw_debt:
                    raw_debt = raw_debt.replace(",", ".")
                try:
                    debt_val = float(raw_debt) if raw_debt else 0.0
                except ValueError:
                    debt_val = 0.0

                return {
                    "first_name": get_col("first_name"),
                    "last_name": get_col("last_name"),
                    "tc_no": get_col("tc_no"),
                    "phone": get_col("phone"),
                    "address": get_col("address"),
                    "notes": get_col("notes"),
                    "debt": debt_val,
                    "plate_no": get_col("plate_no"),
                    "ruhsat_no": get_col("ruhsat_no"),
                }
            else:
                # Başlıksız basit format: Ad;Soyad;Telefon;Plaka;Ruhsat
                return {
                    "first_name": row[0].strip() if len(row) > 0 else "",
                    "last_name": row[1].strip() if len(row) > 1 else "",
                    "tc_no": "",
                    "phone": row[2].strip() if len(row) > 2 else "",
                    "address": "",
                    "notes": "",
                    "debt": 0.0,
                    "plate_no": row[3].strip() if len(row) > 3 else "",
                    "ruhsat_no": row[4].strip() if len(row) > 4 else "",
                }

        rows_to_process = []
        if not has_known_header:
            rows_to_process.append(first_row)
        rows_to_process.extend(reader)

        for row in rows_to_process:
            if not row or not any(cell.strip() for cell in row):
                continue
            item = _extract_from_row(row)
            if not item["first_name"] and not item["last_name"]:
                skipped += 1
                continue
            try:
                db.add_customer(**item)
                added += 1
            except sqlite3.IntegrityError:
                skipped += 1
            except sqlite3.Error as exc:
                logger.warning("CSV satırı eklenemedi: %s", exc)
                skipped += 1

    return added, skipped
