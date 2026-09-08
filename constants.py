import os

# ──────────────────────────────────────────────
#  Veritabanı ve Dosya Yolu Sabitleri
# ──────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_NAME = os.path.join(BASE_DIR, "customers.db")
BACKUP_DIR = os.path.join(BASE_DIR, "backups")

# ──────────────────────────────────────────────
#  Sigorta Şirketleri Listesi
# ──────────────────────────────────────────────
INSURANCE_COMPANIES = [
    "Allianz Sigorta",
    "Anadolu Sigorta",
    "AXA Sigorta",
    "Sompo Sigorta",
    "Türkiye Sigorta",
    "HDI Sigorta",
    "Quick Sigorta",
    "Aksigorta",
    "Mapfre Sigorta",
    "Doğa Sigorta",
    "Ray Sigorta",
    "Unico Sigorta",
    "Neova Sigorta",
    "Hepiyi Sigorta",
    "Koru Sigorta",
    "Diğer"
]

# ──────────────────────────────────────────────
#  Poliçe / Ürün Türleri Listesi
# ──────────────────────────────────────────────
POLICY_TYPES = [
    "Trafik Sigortası",
    "Kasko",
    "DASK (Deprem)",
    "Konut Sigortası",
    "Tamamlayıcı Sağlık",
    "Özel Sağlık",
    "İşyeri Sigortası",
    "Seyahat Sağlık",
    "Ferdi Kaza",
    "Nakliyat Sigortası",
    "BES (Bireysel Emeklilik)",
    "Diğer"
]
