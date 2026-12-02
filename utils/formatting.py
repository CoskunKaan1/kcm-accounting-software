import hashlib
import hmac
import os
from datetime import datetime
from constants import CURRENCY_SYMBOLS


def last_n_calendar_months(n: int = 6, ref_date: datetime = None) -> list[tuple[int, int]]:
    """Son N takvim ayını (yıl, ay) olarak hatasız döner (31 günlük ay / Şubat kayması olmaz)."""
    ref = ref_date or datetime.now()
    result = []
    base_total = ref.year * 12 + (ref.month - 1)
    for offset in range(n - 1, -1, -1):
        ym = base_total - offset
        year, month_zero = divmod(ym, 12)
        result.append((year, month_zero + 1))
    return result


def format_currency(amount, currency: str = "TRY") -> str:
    """Para birimi sembolüyle temiz gösterim: ₺ 106.000,00"""
    sym = CURRENCY_SYMBOLS.get((currency or "TRY").upper(), "₺")
    try:
        val = float(amount)
        formatted = f"{val:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return f"{sym} {formatted}"
    except (ValueError, TypeError):
        return f"{sym} 0,00"


def hash_pin(pin: str) -> str:
    """PBKDF2-SHA256 ile tuzlu PIN özeti üretir ('salt$digest')."""
    if not pin:
        return ""
    salt = os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
    return f"{salt}${digest}"


def verify_pin(pin: str, stored_hash: str) -> bool:
    """Girilen PIN'i saklanan özetle güvenli biçimde doğrular."""
    if not pin or not stored_hash or "$" not in stored_hash:
        return False
    try:
        salt, expected_digest = stored_hash.split("$", 1)
        actual_digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
        return hmac.compare_digest(actual_digest, expected_digest)
    except (ValueError, TypeError):
        return False


class _SafeFormatDict(dict):
    def __missing__(self, key):
        return ""


def safe_format_template(template: str, **kwargs) -> str:
    """Bilinmeyen yer tutucularda KeyError fırlatmadan metin şablonunu doldurur."""
    if not template:
        return ""
    try:
        return template.format_map(_SafeFormatDict(**kwargs))
    except ValueError:
        return template


def tr_lower(text: str) -> str:
    """Türkçe karakter duyarlı küçük harf dönüşümü (İ->i, I->ı)."""
    if not text:
        return ""
    return (
        str(text)
        .replace("\u0307", "")
        .replace("İ", "i")
        .replace("I", "ı")
        .replace("Ğ", "ğ")
        .replace("Ü", "ü")
        .replace("Ş", "ş")
        .replace("Ö", "ö")
        .replace("Ç", "ç")
        .lower()
    )


def tr_upper(text: str) -> str:
    """Türkçe karakter duyarlı büyük harf dönüşümü (i->İ, ı->I)."""
    if not text:
        return ""
    return (
        str(text)
        .replace("\u0307", "")
        .replace("i", "İ")
        .replace("ı", "I")
        .replace("ğ", "Ğ")
        .replace("ü", "Ü")
        .replace("ş", "Ş")
        .replace("ö", "Ö")
        .replace("ç", "Ç")
        .upper()
    )


def title_case_tr(text: str) -> str:
    """Türkçe karakter uyumlu Ad Soyad (Title Case) dönüşümü."""
    if not text:
        return ""
    words = str(text).replace("\u0307", "").split()
    result = []
    for w in words:
        if w:
            result.append(tr_upper(w[0]) + tr_lower(w[1:]))
    return " ".join(result)


def validate_tc_or_vkn(value: str) -> tuple[bool, str]:
    """
    Boş bırakılabilir; doluysa 11 haneli TCKN algoritmasını veya 10 haneli VKN formatını doğrular.
    Maskeli numaralara (örn. PDF'ten gelen 123****890) izin verir.
    """
    if not value or not value.strip():
        return True, ""
    raw = value.strip()
    if "*" in raw:
        return True, ""
    if not raw.isdigit():
        return False, "TC Kimlik / Vergi No yalnızca rakamlardan oluşmalıdır."
    if len(raw) == 10:
        return True, ""
    if len(raw) == 11:
        if raw[0] == "0":
            return False, "TC Kimlik Numarası 0 ile başlayamaz."
        digits = [int(d) for d in raw]
        odd_sum = sum(digits[0:9:2])
        even_sum = sum(digits[1:8:2])
        d10 = ((odd_sum * 7) - even_sum) % 10
        d11 = sum(digits[:10]) % 10
        if digits[9] != d10 or digits[10] != d11:
            return False, "Girilen 11 haneli TC Kimlik Numarası doğrulama kontrolünden geçemedi."
        return True, ""
    return False, "TC Kimlik No 11 hane, Vergi Kimlik No (VKN) 10 hane olmalıdır."
