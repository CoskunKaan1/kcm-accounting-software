"""
utils/currency_service.py - TCMB Canlı Döviz Kuru Servisi
TCMB'nin resmi today.xml bültenini ayrıştırır; arayüzü dondurmamak için
arka plan QThread işçisi sağlar.
"""

import urllib.request
import xml.etree.ElementTree as ET
from utils.logger import get_logger

logger = get_logger(__name__)

TCMB_TODAY_URL = "https://www.tcmb.gov.tr/kurlar/today.xml"
TARGET_CURRENCIES = ("USD", "EUR", "GBP")


def _safe_float(text: str, unit: float = 1.0) -> float:
    if not text or not text.strip():
        return 0.0
    try:
        val = float(text.strip().replace(",", "."))
        return round(val / max(unit, 1.0), 4)
    except (ValueError, TypeError):
        return 0.0


def parse_tcmb_xml(xml_content: str | bytes) -> tuple[str, list[dict]]:
    """
    TCMB Tarih_Date XML içeriğini ayrıştırarak (bülten_tarihi, kur_listesi) döner.
    Unit değeri (ör. 1 veya 100) dikkate alınarak 1 birim dövizin TL karşılığı hesaplanır.
    """
    if isinstance(xml_content, bytes):
        root = ET.fromstring(xml_content)
    else:
        root = ET.fromstring(xml_content.encode("utf-8"))

    bulletin_date = (root.attrib.get("Tarih") or root.attrib.get("Date") or "").strip()
    rates = []

    for curr_el in root.findall("Currency"):
        code = (curr_el.attrib.get("CurrencyCode") or curr_el.attrib.get("Kod") or "").strip().upper()
        if code not in TARGET_CURRENCIES:
            continue

        unit_text = curr_el.findtext("Unit") or "1"
        try:
            unit = float(unit_text.strip().replace(",", "."))
        except ValueError:
            unit = 1.0

        name = (curr_el.findtext("Isim") or curr_el.findtext("CurrencyName") or code).strip()
        forex_buying = _safe_float(curr_el.findtext("ForexBuying") or "", unit)
        forex_selling = _safe_float(curr_el.findtext("ForexSelling") or "", unit)
        banknote_selling = _safe_float(curr_el.findtext("BanknoteSelling") or "", unit)
        if banknote_selling <= 0:
            banknote_selling = forex_selling

        rates.append({
            "currency": code,
            "name": name,
            "forex_buying": forex_buying,
            "forex_selling": forex_selling,
            "banknote_selling": banknote_selling,
        })

    order = {c: idx for idx, c in enumerate(TARGET_CURRENCIES)}
    rates.sort(key=lambda r: order.get(r["currency"], 99))
    return bulletin_date, rates


def fetch_tcmb_rates(url: str = TCMB_TODAY_URL, timeout: int = 20, retries: int = 2) -> dict:
    """TCMB'den güncel döviz kurlarını çeker (yavaş SSL el sıkışması için 20 sn zaman aşımı ve tekrar deneme)."""
    last_exc: Exception | None = None
    for attempt in range(max(1, int(retries))):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "KCM-Muhasebe/1.0 (+https://www.tcmb.gov.tr)",
                    "Accept": "application/xml,text/xml,*/*",
                },
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw_bytes = resp.read()
            bulletin_date, rates = parse_tcmb_xml(raw_bytes)
            if not rates:
                return {"success": False, "error": "TCMB XML içinde beklenen döviz kodları bulunamadı."}
            return {
                "success": True,
                "bulletin_date": bulletin_date,
                "rates": rates,
            }
        except Exception as exc:
            last_exc = exc
            logger.warning("TCMB kur çekimi başarısız (deneme %d/%d): %s", attempt + 1, max(1, int(retries)), exc)
    return {"success": False, "error": str(last_exc) if last_exc else "Bilinmeyen hata"}


def create_tcmb_worker(parent=None):
    """Arka planda TCMB kuru çeken QThread işçisi oluşturur (lazy PyQt6 import)."""
    from PyQt6 import QtCore

    class TcmbRateWorker(QtCore.QThread):
        result_ready = QtCore.pyqtSignal(dict)

        def run(self):
            res = fetch_tcmb_rates()
            self.result_ready.emit(res)

    return TcmbRateWorker(parent)
