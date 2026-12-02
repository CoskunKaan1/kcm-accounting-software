import os
import sys

# ──────────────────────────────────────────────
#  Veritabanı ve Dosya Yolu Sabitleri
# ──────────────────────────────────────────────
if getattr(sys, 'frozen', False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DB_NAME = os.path.join(BASE_DIR, "customers.db")
BACKUP_DIR = os.path.join(BASE_DIR, "backups")
LOGS_DIR = os.path.join(BASE_DIR, "logs")
PDF_ARCHIVE_DIR = os.path.join(BASE_DIR, "policy_pdfs")

# ──────────────────────────────────────────────
#  Para Birimleri & TCMB Kur Sabitleri
# ──────────────────────────────────────────────
SUPPORTED_CURRENCIES = [
    ("TRY", "Türk Lirası (₺)", "₺"),
    ("USD", "ABD Doları ($)", "$"),
    ("EUR", "Euro (€)", "€"),
    ("GBP", "İngiliz Sterlini (£)", "£"),
]

CURRENCY_SYMBOLS = {
    "TRY": "₺",
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
}

TCMB_RATE_TYPES = [
    ("forex_selling", "Döviz Satış (Standart)"),
    ("forex_buying", "Döviz Alış"),
    ("banknote_selling", "Efektif Satış"),
]

# ──────────────────────────────────────────────
#  Ödeme Şekilleri (Kanonik Kodlar + Geriye Uyumluluk)
# ──────────────────────────────────────────────
PAYMENT_TYPES = [
    ("cash", "Nakit"),
    ("card", "Kredi Kartı"),
    ("transfer", "Havale / EFT"),
]

PAYMENT_TYPE_LABELS = {
    "cash": "Nakit",
    "card": "Kredi Kartı",
    "credit_card": "Kredi Kartı",
    "transfer": "Havale / EFT",
    "bank_transfer": "Havale / EFT",
}


def normalize_payment_type(code: str) -> str:
    """Eski ve yeni ödeme türü kodlarını kanonik forma dönüştürür."""
    mapping = {
        "cash": "cash",
        "card": "card",
        "credit_card": "card",
        "transfer": "transfer",
        "bank_transfer": "transfer",
    }
    return mapping.get((code or "").strip().lower(), "cash")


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

# ──────────────────────────────────────────────
#  Varsayılan Branş Komisyon Oranları (%)
# ──────────────────────────────────────────────
DEFAULT_COMMISSION_RATES = {
    "Trafik Sigortası": 10.0,
    "Kasko": 15.0,
    "DASK (Deprem)": 12.5,
    "Konut Sigortası": 20.0,
    "Tamamlayıcı Sağlık": 12.0,
    "Özel Sağlık": 12.0,
    "İşyeri Sigortası": 20.0,
    "Seyahat Sağlık": 22.0,
    "Ferdi Kaza": 20.0,
    "Nakliyat Sigortası": 15.0,
    "BES (Bireysel Emeklilik)": 10.0,
    "Diğer": 12.0,
}

# ──────────────────────────────────────────────
#  Varsayılan WhatsApp Mesaj Şablonları
# ──────────────────────────────────────────────
DEFAULT_WHATSAPP_TEMPLATES = {
    "odeme_hatirlatma": (
        "Ödeme Hatırlatma",
        "Sayın {ad_soyad},\n\n{acente_adi} nezdindeki poliçenize ait {bakiye} tutarındaki vadesi gelen ödemenizi hatırlatmak isteriz.\n\nBilgi ve destek için bizimle iletişime geçebilirsiniz.\nİyi günler dileriz.\n\n{acente_adi}"
    ),
    "police_yenileme": (
        "Poliçe Yenileme / Vade Bildirimi",
        "Sayın {ad_soyad},\n\n{plaka} plakalı aracınıza ait {police_turu} poliçenizin bitiş tarihi ({vade_tarihi}) yaklaşmaktadır. Aracınızın güvencesiz kalmaması ve en uygun teklifler için lütfen bizimle iletişime geçiniz.\n\n{acente_adi}"
    ),
    "dis_police_teklif": (
        "Dış Poliçe Yenileme / Özel Teklif",
        "Sayın {ad_soyad},\n\n{plaka} plakalı aracınıza ait {police_turu} poliçenizin bitiş tarihi ({vade_tarihi}) yaklaşmaktadır.\n\n{acente_adi} olarak aracınız için en avantajlı fiyat ve en geniş teminatlı yenileme teklifinizi hazırladık.\n\nDetaylı bilgi ve teklifimizi iletmemiz için bize bu numaradan ulaşabilirsiniz.\n\nİyi günler dileriz.\n{acente_adi}"
    ),
    "bilgi_mesaji": (
        "Genel Bilgilendirme",
        "Sayın {ad_soyad},\n\n{acente_adi} olarak poliçe ve işlemlerinizle ilgili her zaman yanınızdayız. Sorularınız için bu numaradan bize ulaşabilirsiniz.\n\nİyi günler dileriz.\n{acente_adi}"
    ),
}
