import re
from datetime import datetime
from pypdf import PdfReader
from constants import INSURANCE_COMPANIES, POLICY_TYPES


# ══════════════════════════════════════════════════════════════
#  Yardımcı Fonksiyonlar
# ══════════════════════════════════════════════════════════════

def clean_tr(s):
    """Türkçe karakterleri standartlaştırarak regex eşleştirmesini garanti altına alır."""
    if not s:
        return ""
    tr_map = {
        'İ': 'I', 'ı': 'i', 'I': 'I', 'i': 'i',
        'Ğ': 'G', 'ğ': 'g',
        'Ü': 'U', 'ü': 'u',
        'Ş': 'S', 'ş': 's',
        'Ö': 'O', 'ö': 'o',
        'Ç': 'C', 'ç': 'c'
    }
    return ''.join(tr_map.get(c, c) for c in s).upper()


def title_case_tr(s):
    """Türkçe karakter uyumlu Title Case dönüşümü (combining dot temizlenmiş)."""
    if not s:
        return ""
    s = s.replace('\u0307', '')
    words = s.split()
    clean_words = []
    for w in words:
        w_clean = w.replace('\u0307', '')
        if w_clean:
            first = w_clean[0].upper()
            rest = w_clean[1:].replace('İ', 'i').lower().replace('\u0307', '')
            clean_words.append(first + rest)
    return " ".join(clean_words)


def parse_turkish_date(date_str):
    """Farklı Türk tarih formatlarını (GG.AA.YYYY, GG/AA/YYYY, GG-AA-YYYY) YYYY-MM-DD formatına çevirir."""
    if not date_str:
        return None
    cleaned = date_str.strip().replace('/', '.').replace('-', '.')
    match = re.search(r'(\d{1,2})\.(\d{1,2})\.(\d{4})', cleaned)
    if match:
        day, month, year = match.groups()
        try:
            d = datetime(int(year), int(month), int(day))
            return d.strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None


def parse_turkish_currency(curr_str):
    """Türkçe para formatını (31.434,82 TL veya 17,481.19 TL) float sayıya dönüştürür."""
    if not curr_str:
        return 0.0
    s = curr_str.strip().replace('₺', '').replace('TL', '').replace('EUR', '').replace('USD', '').strip()

    # 31.434,82 -> nokta binlik, virgül ondalık
    # 17,481.19 -> virgül binlik, nokta ondalık
    if ',' in s and '.' in s:
        last_comma = s.rfind(',')
        last_dot = s.rfind('.')
        if last_comma > last_dot:
            # 31.434,82 -> 31434.82
            s = s.replace('.', '').replace(',', '.')
        else:
            # 17,481.19 -> 17481.19
            s = s.replace(',', '')
    elif ',' in s:
        s = s.replace(',', '.')
    elif '.' in s:
        # Noktadan sonra tam 3 rakam varsa → Türk binlik ayırıcısı (örn: "1.200" = 1200)
        if len(s.rsplit('.', 1)[-1]) == 3:
            s = s.replace('.', '')

    try:
        val = float(re.sub(r'[^\d.]', '', s))
        return round(val, 2)
    except ValueError:
        return 0.0


def format_plate(raw_plate):
    """Plakayı standart '34 ABC 123' formatına dönüştürür."""
    if not raw_plate:
        return ""
    p = re.sub(r'\s+', '', raw_plate.upper())
    m = re.match(r'^(0[1-9]|[1-7][0-9]|8[01])([A-Z]{1,3})(\d{2,4})$', p)
    if m:
        return f"{m.group(1)} {m.group(2)} {m.group(3)}"
    return raw_plate.upper().strip()


def extract_text_from_pdf(pdf_path):
    """PDF dosyasından tüm sayfaların metinlerini birleştirip döner."""
    try:
        reader = PdfReader(pdf_path)
        full_text = []
        for page in reader.pages:
            t = page.extract_text()
            if t:
                full_text.append(t)
        return "\n".join(full_text)
    except Exception as e:
        return f"ERROR: {str(e)}"


# ══════════════════════════════════════════════════════════════
#  Katman 1: Akıllı Anahtar-Değer Sözlüğü Oluşturma
# ══════════════════════════════════════════════════════════════

# Bilinen anahtar etiketlerinin normalize edilmiş halleri.
# Sıra önemli: daha uzun / spesifik olanlar önce gelmelidir.
_KNOWN_KEYS_NORM = [
    "POLICE NO / TECDIT NO",
    "POLICE NO / YENILEME NO",
    "SBM POLICE NUMARASI",
    "POLICE NUMARASI",
    "POLICE NO",
    "TANZIM TARIHI",
    "DUZENLEME TARIHI",
    "YURURLUK TARIHI",
    "BASLANGIC TARIHI",
    "BITIS TARIHI",
    "BASLANGIC - BITIS TARIHI",
    "VADE BASLANGIC",
    "VADE BITIS",
    "SIGORTA ETTIREN ADI SOYADI VE IMZASI",
    "SIGORTA ETTIREN / SIGORTALI",
    "SIGORTA ETTIREN",
    "SIGORTALI ADI SOYADI / UNVANI",
    "SIGORTALI AD SOYAD / UNVAN",
    "SIGORTALI ADI SOYADI",
    "ADI SOYADI / UNVANI",
    "AD SOYAD / UNVAN",
    "ADI SOYADI",
    "SIGORTALI",
    "MUSTERI",
    "TCKN / VKN",
    "TC KIMLIK NO",
    "TC KIMLIK NUMARASI",
    "TCKN",
    "VKN",
    "VERGI NO",
    "VERGI NUMARASI",
    "TELEFON",
    "CEP TEL",
    "GSM",
    "TEL",
    "ADRES",
    "PLAKA NO",
    "PLAKA",
    "BELGE SERI NO",
    "BELGE NO",
    "TESCIL SERI NO",
    "ASBIS NO",
    "RUHSAT NO",
    "SASI NO",
    "VIN",
    "MOTOR NO",
    "MARKA / TIP",
    "MARKA",
    "TIPI",
    "TIP",
    "MODEL YILI",
    "MODEL",
    "KOLTUK SAYISI",
    "TOPLAM ODENECEK PRIM",
    "ODENECEK PRIM",
    "ODENECEK TUTAR",
    "TAHSIL EDILEN TUTAR",
    "BRUT PRIM",
    "TOPLAM PRIM",
    "NET PRIM",
    "SIGORTA ARACISI UNVANI",
    "ACENTE ADI / UNVANI",
    "ACENTE UNVANI",
    "ACENTE ADI",
    "ACENTE",
    "UAVT KODU",
    "UAVT",
    "YAPI TARZI",
    "BINA INSAAT YILI",
    "KAT SAYISI",
    "DAIRE NO",
    "DOGUM TARIHI",
    "CINSIYET",
    "VERGI DAIRESI",
    "FAALIYET KONUSU",
    "EMTIA TANIMI",
    "EMTIA CINSI",
    "SEVKIYAT",
    "SOZLESME NO",
    "PLAN ADI",
]


def _is_key_line(norm_line):
    """
    Normalize edilmiş satırın bilinen bir anahtar olup olmadığını kontrol eder.
    Anahtar satırları genellikle ':' ile biter.
    Döndürür: (anahtar_adı, True) veya (None, False)
    """
    stripped = norm_line.strip().rstrip(':').strip()
    for key in _KNOWN_KEYS_NORM:
        if stripped == key or stripped.startswith(key + " "):
            return key, True
        # Sonunda ':' olmadan bile eşleşen anahtar
        if norm_line.strip().endswith(':') and key in stripped:
            return key, True
    # ':' ile biten herhangi bir satır da olabilir
    if norm_line.strip().endswith(':') and len(norm_line.strip()) < 50:
        return stripped, True
    return None, False


def build_kv_dict(text):
    """
    PDF metninden anahtar-değer sözlüğü oluşturur.

    Desteklenen formatlar:
    1. Çok satırlı: "Anahtar:\\n  Değer"
    2. Tek satırlı: "Anahtar: Değer"
    3. Tablo satırı: "Anahtar1  Anahtar2\\nDeğer1  Değer2"

    Döndürür: {normalize_edilmiş_anahtar: orijinal_değer}
    """
    lines = text.splitlines()
    kv = {}
    i = 0

    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue

        norm_line = clean_tr(line)

        # Tek satırlı "Anahtar: Değer" kontrolü
        colon_match = re.match(r'^(.+?):\s+(.+)$', line)
        if colon_match:
            key_part = clean_tr(colon_match.group(1)).strip()
            val_part = colon_match.group(2).strip()
            # Bilinen bir anahtarsa ve değer kısmı boş değilse
            matched_key = None
            for known in _KNOWN_KEYS_NORM:
                if key_part == known or key_part.endswith(known):
                    matched_key = known
                    break
            if matched_key and val_part:
                # Değerde '\xa0' gibi non-breaking space temizle
                val_clean = val_part.replace('\xa0', ' ').strip()
                if matched_key not in kv or not kv[matched_key]:
                    kv[matched_key] = val_clean
                i += 1
                continue

        # Sadece anahtar olan satır "Anahtar:" → sonraki satır değer
        key_name, is_key = _is_key_line(norm_line)
        if is_key and key_name:
            # Satırın kendisinde ':' den sonra değer var mı kontrol et
            after_colon = ""
            if ':' in line:
                after_colon = line.split(':', 1)[1].strip().replace('\xa0', ' ').strip()

            if after_colon and len(after_colon) > 1:
                # "Anahtar: Değer" tek satırda
                if key_name not in kv or not kv[key_name]:
                    kv[key_name] = after_colon
            else:
                # Sonraki satır(lar)ı değer olarak al
                value_parts = []
                j = i + 1
                while j < len(lines):
                    next_line = lines[j].strip()
                    if not next_line:
                        break
                    next_norm = clean_tr(next_line)
                    # Sonraki satır da bir anahtar mı?
                    _, next_is_key = _is_key_line(next_norm)
                    if next_is_key:
                        break
                    # Bilgi bölüm başlığı mı? (ARAÇ BİLGİLERİ, PRİM BİLGİLERİ vb.)
                    if re.match(r'^[A-Z\sÇĞİÖŞÜ]{4,}:?\s*$', next_norm) and not any(c.isdigit() for c in next_line):
                        section_words = next_norm.strip().rstrip(':').split()
                        if len(section_words) >= 2 and any(w in ['BILGILERI', 'BILGISI'] for w in section_words):
                            break
                    value_parts.append(next_line.replace('\xa0', ' ').strip())
                    # Genelde ilk satır yeterli, ama bazı adresler 2 satırlık olabilir
                    if len(value_parts) >= 2:
                        break
                    j += 1

                if value_parts:
                    value = " ".join(value_parts).strip()
                    if key_name not in kv or not kv[key_name]:
                        kv[key_name] = value

            i += 1
            continue

        i += 1

    return kv


def _kv_get(kv, *keys):
    """Sözlükten birden fazla anahtar adıyla değer arar. İlk bulunanı döner."""
    for key in keys:
        if key in kv and kv[key]:
            return kv[key].strip()
    return ""


# ══════════════════════════════════════════════════════════════
#  Katman 2: Alan Çıkarma
# ══════════════════════════════════════════════════════════════

def parse_policy_pdf(pdf_path):
    """
    Sigorta şirketi tarafından kesilmiş poliçe PDF'ini analiz eder
    ve müşteri, plaka, şirket, vade tarihi, prim vb. bilgileri döner.
    """
    text = extract_text_from_pdf(pdf_path)
    if text.startswith("ERROR:"):
        return {'success': False, 'error': text}

    return parse_policy_text(text)


def parse_policy_text(text):
    """
    Ham poliçe metnini ayrıştırarak yapısal sözlük döner.
    İki katmanlı mimari: önce KV sözlüğü oluşturur, sonra alanları çıkarır.
    HDI, Sompo, Allianz, Anadolu, Quick, Türkiye Sigorta vb. tüm yapılara uyumludur.
    """
    norm = clean_tr(text)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    norm_lines = [clean_tr(line) for line in lines]

    # Anahtar-değer sözlüğü oluştur
    kv = build_kv_dict(text)

    data = {
        'success': True,
        'raw_text': text,
        'customer_name': '',
        'tc_no': '',
        'phone': '',
        'plate_no': '',
        'ruhsat_no': '',
        'chassis_no': '',
        'engine_no': '',
        'vehicle_info': '',
        'insurance_company': '',
        'agency_name': '',
        'policy_type': '',
        'policy_no': '',
        'issue_date': '',
        'end_date': '',
        'premium': 0.0,
        'notes': ''
    }

    # ─── 1. Sigorta Şirketi Tespiti ───
    known_companies = [
        ("HDI SIGORTA", "HDI Sigorta"),
        ("HDI", "HDI Sigorta"),
        ("SOMPO SIGORTA", "Sompo Sigorta"),
        ("SOMPO", "Sompo Sigorta"),
        ("TURKIYE SIGORTA", "Türkiye Sigorta"),
        ("ALLIANZ", "Allianz Sigorta"),
        ("ANADOLU SIGORTA", "Anadolu Sigorta"),
        ("QUICK SIGORTA", "Quick Sigorta"),
        ("QUICK", "Quick Sigorta"),
        ("AXA SIGORTA", "Axa Sigorta"),
        ("AXA", "Axa Sigorta"),
        ("AKSIGORTA", "Aksigorta"),
        ("AK SIGORTA", "Aksigorta"),
        ("RAY SIGORTA", "Ray Sigorta"),
        ("NEOVA SIGORTA", "Neova Sigorta"),
        ("NEOVA", "Neova Sigorta"),
        ("DOGA SIGORTA", "Doğa Sigorta"),
        ("HEPIYI SIGORTA", "Hepiyi Sigorta"),
        ("HEPIYI", "Hepiyi Sigorta"),
        ("MAPFRE", "Mapfre Sigorta"),
        ("EUREKO", "Eureko Sigorta"),
        ("ZURICH", "Zurich Sigorta"),
        ("TURK NIPPON", "Türk Nippon Sigorta"),
        ("UNICO", "Unico Sigorta"),
        ("KORU SIGORTA", "Koru Sigorta"),
        ("ANKARA SIGORTA", "Ankara Sigorta"),
        ("BEREKET SIGORTA", "Bereket Sigorta"),
        ("MAGDEBURGER", "Magdeburger Sigorta"),
        ("CORPUS SIGORTA", "Corpus Sigorta"),
        ("SEKER SIGORTA", "Şeker Sigorta"),
        ("GROUPAMA", "Groupama Sigorta"),
        ("GENERALI", "Generali Sigorta"),
        ("SBN SIGORTA", "SBN Sigorta"),
        ("GUNES SIGORTA", "Güneş Sigorta"),
        ("ERGO SIGORTA", "Ergo Sigorta"),
        ("ERGO", "Ergo Sigorta"),
    ]
    for key, name in known_companies:
        if key in norm:
            data['insurance_company'] = name
            break

    # ─── 2. Poliçe Türü / Branş Tespiti ───
    _detect_policy_type(norm, data)

    # ─── 3. Müşteri Adı Soyadı ───
    _extract_customer_name(kv, text, norm, data)

    # ─── 4. TC Kimlik / VKN ───
    _extract_tc_no(kv, text, norm, data)

    # ─── 5. Telefon ───
    _extract_phone(kv, text, data)

    # ─── 6. Araç Plakası ───
    _extract_plate(kv, norm, data)

    # ─── 7. Ruhsat / Belge Seri No ───
    _extract_ruhsat(kv, norm, data)

    # ─── 8. Şasi No & Motor No ───
    _extract_chassis_engine(kv, text, norm, data)

    # ─── 9. Araç Bilgisi (Marka / Tip / Model) ───
    _extract_vehicle_info(kv, text, norm, data)

    # ─── 10. Poliçe Numarası ───
    _extract_policy_no(kv, text, norm, lines, norm_lines, data)

    # ─── 11. Tarihler (Tanzim & Vade) ───
    _extract_dates(kv, text, norm, data)

    # ─── 12. Prim Tutarı ───
    _extract_premium(kv, norm, data)

    # ─── 13. Acente Adı ───
    _extract_agency(kv, text, data)

    # Eğer poliçe türü tespit edilemediyse akıllı fallback
    if not data['policy_type']:
        if data['plate_no'] or data['chassis_no']:
            data['policy_type'] = "Trafik Sigortası"
        else:
            data['policy_type'] = "Diğer"

    # ─── 14. Notlar ───
    _build_notes(kv, data)

    return data


# ══════════════════════════════════════════════════════════════
#  Alt Çıkarma Fonksiyonları
# ══════════════════════════════════════════════════════════════

def _detect_policy_type(norm, data):
    """Poliçe türünü normalize edilmiş metinden tespit eder."""
    # Öncelik sırasına göre — daha spesifik ve çakışabilecek olanlar önce
    type_rules = [
        # DASK
        (["ZORUNLU DEPREM", "DASK", "DOGAL AFET SIGORTALARI KURUMU", "TCIP", "DEPREM SIGORTASI"], "DASK (Deprem)"),
        # Seyahat Sağlık (Özel Sağlıktan önce çünkü içinde Sağlık kelimesi geçebilir)
        (["SEYAHAT SAGLIK", "YURTDISI SAGLIK", "YURT DISI SAGLIK", "SEYAHAT SIGORTA", "SEYAHAT POLICESI", "SEYAHAT"], "Seyahat Sağlık"),
        # Tamamlayıcı Sağlık (Özel Sağlıktan önce)
        (["TAMAMLAYICI SAGLIK", "TSS POLICESI", "TSS SIGORTA", "TSS"], "Tamamlayıcı Sağlık"),
        # Özel Sağlık
        (["OZEL SAGLIK", "SAGLIK SIGORTASI", "SAGLIK SIGORTA", "GRUP SAGLIK", "SAGLIK POLICESI"], "Özel Sağlık"),
        # Kasko
        (["KASKO", "GENISLETILMIS KASKO", "FULL KASKO", "MINI KASKO",
          "GENISLETILMIS FULL KASKO", "KASKO SIGORTA POLICESI", "DAR KASKO"], "Kasko"),
        # Trafik
        (["ZORUNLU MALI SORUMLULUK", "KARAYOLLARI MOTORLU", "TRAFIK SIGORTASI",
          "TRAFIK SIGORTA POLICESI", "TRAFIK POLICESI", "TRAFIK"], "Trafik Sigortası"),
        # BES
        (["BIREYSEL EMEKLILIK", "BES POLICESI", "EMEKLILIK SOZLESMESI", "BES"], "BES (Bireysel Emeklilik)"),
        # Konut
        (["KONUT SIGORTASI", "KONUT PAKET", "EVIM SIGORTASI", "YUVAM SIGORTASI",
          "MESKEN SIGORTASI", "KONUT POLICESI", "KONUT"], "Konut Sigortası"),
        # Nakliyat (İşyeri veya diğerlerinden önce)
        (["NAKLIYAT SIGORTASI", "EMTIA SIGORTASI", "EMTIA NAKLIYAT", "TASIYICI SORUMLULUK",
          "NAKLIYAT POLICESI", "NAKLIYAT", "EMTIA", "CMR"], "Nakliyat Sigortası"),
        # İşyeri
        (["ISYERI SIGORTASI", "ISYERI PAKET", "KOBI POLICESI", "KOBI SIGORTASI",
          "ISLETME SIGORTASI", "TICARI SIGORTASI", "ISYERI"], "İşyeri Sigortası"),
        # Ferdi Kaza
        (["FERDI KAZA", "FERDI KAZA SIGORTASI", "KOLTUK FERDI KAZA"], "Ferdi Kaza"),
    ]

    for keywords, policy_type in type_rules:
        for kw in keywords:
            if kw in norm:
                data['policy_type'] = policy_type
                return


def _extract_customer_name(kv, text, norm, data):
    """Müşteri adını sözlük ve fallback regex ile çıkarır."""
    # Sözlükten dene
    raw_name = _kv_get(kv,
                       "ADI SOYADI / UNVANI",
                       "AD SOYAD / UNVAN",
                       "SIGORTALI ADI SOYADI / UNVANI",
                       "SIGORTALI AD SOYAD / UNVAN",
                       "SIGORTALI ADI SOYADI",
                       "SIGORTA ETTIREN ADI SOYADI VE IMZASI",
                       "SIGORTA ETTIREN / SIGORTALI",
                       "SIGORTA ETTIREN",
                       "SIGORTALI",
                       "MUSTERI")

    if not raw_name:
        # Fallback regex — çok satırlı format için
        name_patterns = [
            r'(?:AD[IÎ]\s*SOYAD[IÎ]\s*/\s*[ÜU]NVAN[IÎ])\s*[:.]?\s*\n\s*([A-ZÇĞİÖŞÜa-zçğıöşü\s]{3,45})',
            r'(?:S[İI]GORTALI\s*AD[IÎ]\s*SOYAD[IÎ])\s*[:.]?\s*\n\s*([A-ZÇĞİÖŞÜa-zçğıöşü\s]{3,45})',
            r'(?:S[İI]GORTA\s*ETT[İI]REN)\s*[:.]?\s*\n\s*([A-ZÇĞİÖŞÜa-zçğıöşü\s]{3,45})',
            r'(?:AD\s*SOYAD\s*/\s*[ÜU]NVAN)\s*[:.]?\s*([A-ZÇĞİÖŞÜ\s]{3,45})',
            r'(?:S[İI]GORTALI)\s*[:.]?\s*([A-ZÇĞİÖŞÜ\s]{3,40})',
            r'(?:M[ÜU][SŞ]TER[İI])\s*[:.]?\s*([A-ZÇĞİÖŞÜ\s]{3,40})',
        ]
        for pat in name_patterns:
            m = re.search(pat, text, re.IGNORECASE)
            if not m:
                m = re.search(pat, norm)
            if m:
                raw_name = m.group(1).strip()
                break

    if raw_name:
        # İsim temizleme: Anahtar kelime kalıntılarını sil
        raw_name = re.sub(
            r'\b(T\.?C\.?|TCKN|VKN|KİMLİK|KIMLIK|ADRES|TEL|GSM|NO|UNVAN|ÜNVAN|'
            r'BİLGİLERİ|BILGILERI|VERGİ|VERGI|TELEFON|CEP|PLAKA|POLICE|PRIM)\b.*',
            '', raw_name, flags=re.IGNORECASE
        ).strip()
        parts = [w for w in raw_name.split() if len(w) > 1 and not any(c.isdigit() for c in w)]
        if len(parts) >= 2:
            data['customer_name'] = title_case_tr(" ".join(parts))
        elif len(parts) == 1 and len(parts[0]) >= 3:
            data['customer_name'] = title_case_tr(parts[0])


def _extract_tc_no(kv, text, norm, data):
    """TC Kimlik No veya VKN çıkarır."""
    raw_tc = _kv_get(kv, "TCKN / VKN", "TC KIMLIK NO", "TC KIMLIK NUMARASI",
                     "TCKN", "VKN", "VERGI NO", "VERGI NUMARASI")

    if raw_tc:
        # Sadece rakam ve * karakterlerini al
        tc_clean = re.sub(r'[^\d*]', '', raw_tc)
        if len(tc_clean) >= 4:
            data['tc_no'] = tc_clean
            return

    # Fallback regex
    tc_patterns = [
        r'(?:T\.?C\.?\s*K[İI]ML[İI]K\s*(?:NO|NUMARASI)|TCKN|VKN|VERG[İI]\s*NO)\s*[:.]?\s*([0-9*]{4,11})',
        r'\b(\d{11})\b'
    ]
    for pat in tc_patterns:
        m = re.search(pat, text, re.IGNORECASE) or re.search(pat, norm)
        if m:
            cand = m.group(1).strip()
            if len(cand) >= 4:
                data['tc_no'] = cand
                return


def _extract_phone(kv, text, data):
    """Telefon numarasını çıkarır."""
    raw_phone = _kv_get(kv, "TELEFON", "CEP TEL", "GSM", "TEL")

    if raw_phone:
        # Telefon formatını temizle
        phone_clean = re.sub(r'[^\d\s\-\+\(\)]', '', raw_phone).strip()
        if len(phone_clean) >= 10:
            data['phone'] = phone_clean
            return

    # Fallback regex: 05XX formatı
    phone_patterns = [
        r'(?:TELEFON|CEP\s*TEL|GSM|TEL)\s*[:.]?\s*\n?\s*(0\s*5\d[\d\s\-]{8,15})',
        r'\b(0\s*5\d{2}\s*\d{3}\s*\d{2}\s*\d{2})\b',
        r'\b(\+90\s*5\d{2}\s*\d{3}\s*\d{2}\s*\d{2})\b',
    ]
    for pat in phone_patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            phone_clean = re.sub(r'[^\d\s]', '', m.group(1)).strip()
            if len(phone_clean) >= 10:
                data['phone'] = phone_clean
                return


def _extract_plate(kv, norm, data):
    """Araç plakasını çıkarır."""
    raw_plate = _kv_get(kv, "PLAKA NO", "PLAKA")

    if raw_plate:
        data['plate_no'] = format_plate(raw_plate)
        if data['plate_no']:
            return

    # Fallback regex
    plate_patterns = [
        r'(?:PLAKA\s*NO|PLAKA)\s*[:.]?\s*([0-8][0-9]\s*[A-Z]{1,3}\s*\d{2,4})',
        r'\b(0[1-9]|[1-7][0-9]|8[01])\s*([A-Z]{1,3})\s*(\d{2,4})\b'
    ]
    for pat in plate_patterns:
        m = re.search(pat, norm)
        if m:
            if m.lastindex >= 3:
                raw_p = f"{m.group(1)}{m.group(2)}{m.group(3)}"
            else:
                raw_p = m.group(1)
            data['plate_no'] = format_plate(raw_p)
            return


def _extract_ruhsat(kv, norm, data):
    """Ruhsat / Belge Seri No çıkarır — sınır kontrolü ile."""
    raw_ruhsat = _kv_get(kv, "BELGE SERI NO", "BELGE NO", "TESCIL SERI NO",
                         "ASBIS NO", "RUHSAT NO")

    if raw_ruhsat:
        # Sınır kontrolü: Sonraki anahtar kelime kalıntılarını temizle
        raw_ruhsat = re.sub(
            r'\b(SASI|MOTOR|MARKA|TIP|MODEL|PLAKA|KOLTUK|TESCIL|ARAC)\b.*',
            '', clean_tr(raw_ruhsat), flags=re.IGNORECASE
        ).strip()
        if len(raw_ruhsat) >= 4:
            data['ruhsat_no'] = raw_ruhsat
            return

    # Fallback regex
    ruhsat_m = re.search(
        r'(?:BELGE\s*SERI\s*NO|ASBIS\s*NO|BELGE\s*NO|TESCIL\s*SERI\s*NO)\s*[:.]?\s*([A-Z0-9\s]{4,20})',
        norm
    )
    if ruhsat_m:
        val = ruhsat_m.group(1).strip()
        # Sonraki anahtar kelimeye taşmayı önle
        val = re.sub(r'\b(SASI|MOTOR|MARKA|TIP|MODEL)\b.*', '', val).strip()
        if len(val) >= 4:
            data['ruhsat_no'] = val


def _extract_chassis_engine(kv, text, norm, data):
    """Şasi No ve Motor No çıkarır."""
    # Şasi No
    raw_chassis = _kv_get(kv, "SASI NO", "VIN")
    if raw_chassis:
        chassis_clean = re.sub(r'[^A-HJ-NPR-Z0-9]', '', raw_chassis.upper())
        if len(chassis_clean) == 17:
            data['chassis_no'] = chassis_clean
    if not data['chassis_no']:
        chassis_m = (re.search(r'(?:[SŞ]AS[İI]\s*NO|VIN)\s*[:.]?\s*([A-HJ-NPR-Z0-9]{17})', text, re.IGNORECASE)
                     or re.search(r'(?:SASI\s*NO|VIN)\s*[:.]?\s*([A-HJ-NPR-Z0-9]{17})', norm))
        if chassis_m:
            data['chassis_no'] = chassis_m.group(1).strip().upper()

    # Motor No
    raw_engine = _kv_get(kv, "MOTOR NO")
    if raw_engine:
        engine_clean = re.sub(r'[^A-Z0-9]', '', raw_engine.upper())
        if 6 <= len(engine_clean) <= 20:
            data['engine_no'] = engine_clean
    if not data['engine_no']:
        engine_m = (re.search(r'(?:MOTOR\s*NO)\s*[:.]?\s*([A-Z0-9]{6,20})', text, re.IGNORECASE)
                    or re.search(r'(?:MOTOR\s*NO)\s*[:.]?\s*([A-Z0-9]{6,20})', norm))
        if engine_m:
            data['engine_no'] = engine_m.group(1).strip().upper()


def _extract_vehicle_info(kv, text, norm, data):
    """Araç Marka / Tip / Model bilgisini çıkarır."""
    v_parts = []

    # Marka / Tip (birleşik anahtar)
    raw_marka_tip = _kv_get(kv, "MARKA / TIP")
    if raw_marka_tip:
        # Anahtar kelime kalıntılarını temizle
        clean_val = raw_marka_tip
        for stop_word in ['MODEL', 'SASI', 'MOTOR', 'TESCIL', 'KOLTUK', 'ALT', 'BELGE']:
            idx = clean_tr(clean_val).find(stop_word)
            if idx > 0:
                clean_val = clean_val[:idx].strip()
        if clean_val:
            v_parts.append(clean_val)
    else:
        # Ayrı ayrı Marka ve Tip
        raw_marka = _kv_get(kv, "MARKA")
        if raw_marka:
            clean_val = raw_marka
            for stop_word in ['TIP', 'TIPI', 'MODEL', 'SASI', 'MOTOR', 'TESCIL', 'KOLTUK', 'KODU']:
                idx = clean_tr(clean_val).find(stop_word)
                if idx > 0:
                    clean_val = clean_val[:idx].strip()
            if clean_val:
                v_parts.append(clean_val)

        raw_tip = _kv_get(kv, "TIPI", "TIP")
        if raw_tip:
            clean_val = raw_tip
            for stop_word in ['MODEL', 'SASI', 'MOTOR', 'TESCIL', 'KOLTUK', 'ALT', 'HASARSIZLIK', 'GECIKME']:
                idx = clean_tr(clean_val).find(stop_word)
                if idx > 0:
                    clean_val = clean_val[:idx].strip()
            if clean_val:
                v_parts.append(clean_val)

    # Fallback regex (sözlükte bulamazsa)
    if not v_parts:
        brand_m = re.search(r'(?:^|\n|\r)\s*(?:MARKA\s*/\s*T[İI]P|MARKA)\s*[:.]?\s*\n?\s*([^\n\r]+)', text, re.IGNORECASE)
        if brand_m:
            val = brand_m.group(1).strip()
            for stop_word in ['MODEL', 'SASI', 'MOTOR', 'TESCIL', 'KOLTUK']:
                idx = clean_tr(val).find(stop_word)
                if idx > 0:
                    val = val[:idx].strip()
            if val and len(val) > 2:
                v_parts.append(val)

    # Model yılı
    raw_model = _kv_get(kv, "MODEL YILI", "MODEL")
    if raw_model:
        year_m = re.search(r'(\d{4})', raw_model)
        if year_m:
            v_parts.append(f"({year_m.group(1)})")
    elif not any('(' in p for p in v_parts):
        model_m = re.search(r'(?:MODEL\s*YILI|MODEL)\s*[:.]?\s*(\d{4})', norm)
        if model_m:
            v_parts.append(f"({model_m.group(1)})")

    if v_parts:
        data['vehicle_info'] = " ".join(v_parts)


def _extract_policy_no(kv, text, norm, lines, norm_lines, data):
    """Poliçe numarasını çıkarır — tecdit numarasını ayırır."""
    # Sözlükten dene
    raw_pol = _kv_get(kv, "POLICE NO / TECDIT NO", "POLICE NO / YENILEME NO",
                      "SBM POLICE NUMARASI", "POLICE NUMARASI", "POLICE NO")

    if raw_pol:
        # Tecdit/Yenileme no'yu ayır: "123456789 / 1" → "123456789"
        if '/' in raw_pol:
            pol_part = raw_pol.split('/')[0].strip()
        else:
            pol_part = raw_pol.strip()
        # Sadece rakam ve tire/slash içeren kısmı al
        pol_clean = re.sub(r'[^\d\-/]', '', pol_part).strip('-/')
        if len(pol_clean) >= 5:
            data['policy_no'] = pol_clean
            return

    # Tablo formatı: "POLICE NO  BASLANGIC  BITIS ..." → sonraki satırdaki değerler
    for i, nl in enumerate(norm_lines):
        if "POLICE NO" in nl and ("BASLANGIC" in nl or "BITIS" in nl or "MUSTERI NO" in nl):
            if i + 1 < len(lines):
                val_line = lines[i + 1]
                tokens = val_line.split()
                # İlk 7+ haneli sayıyı poliçe no olarak al
                for tok in tokens:
                    if tok.isdigit() and len(tok) >= 7:
                        data['policy_no'] = tok
                        break
                if data['policy_no']:
                    # Tarihleri de çıkar
                    date_matches = re.findall(r'(\d{1,2}/\d{1,2}/\d{4})', val_line)
                    if len(date_matches) >= 2:
                        data['issue_date'] = parse_turkish_date(date_matches[0]) or data['issue_date']
                        data['end_date'] = parse_turkish_date(date_matches[1]) or data['end_date']
                    elif len(date_matches) == 1:
                        data['end_date'] = parse_turkish_date(date_matches[0]) or data['end_date']
                    return

    # Fallback regex
    pol_patterns = [
        r'(?:POL[İI][ÇC]E\s*NO|POLICE\s*NO|POL[İI][ÇC]E\s*NUMARASI|POLICE\s*NUMARASI)\s*[:.]?\s*([0-9/\-]{5,25})',
        r'(?:SBM\s*POL[İI][ÇC]E\s*NUMARASI|SBM\s*POLICE\s*NUMARASI)\s*[:.]?\s*([0-9]{6,20})',
    ]
    for pat in pol_patterns:
        m = re.search(pat, text, re.IGNORECASE) or re.search(pat, norm)
        if m:
            pol_raw = m.group(1).strip()
            if '/' in pol_raw:
                pol_raw = pol_raw.split('/')[0].strip()
            pol_clean = re.sub(r'[^\d\-]', '', pol_raw).strip('-')
            if len(pol_clean) >= 5:
                data['policy_no'] = pol_clean
                return


def _extract_dates(kv, text, norm, data):
    """Tanzim ve vade bitiş tarihlerini çıkarır."""

    # ── Yürürlük tarihi (başlangıç - bitiş) ──
    raw_yururluk = _kv_get(kv, "YURURLUK TARIHI", "BASLANGIC - BITIS TARIHI")
    if raw_yururluk:
        # "15.03.2025 12:00 - 15.03.2026 12:00" formatı
        date_matches = re.findall(r'(\d{1,2}[./\-]\d{1,2}[./\-]\d{4})', raw_yururluk)
        if len(date_matches) >= 2:
            data['issue_date'] = parse_turkish_date(date_matches[0]) or data['issue_date']
            data['end_date'] = parse_turkish_date(date_matches[1]) or data['end_date']
        elif len(date_matches) == 1:
            data['issue_date'] = parse_turkish_date(date_matches[0]) or data['issue_date']

    # ── Tanzim Tarihi ──
    if not data['issue_date']:
        raw_tanzim = _kv_get(kv, "TANZIM TARIHI", "DUZENLEME TARIHI",
                             "BASLANGIC TARIHI", "VADE BASLANGIC")
        if raw_tanzim:
            data['issue_date'] = parse_turkish_date(raw_tanzim) or data['issue_date']

    if not data['issue_date']:
        issue_patterns = [
            r'(?:BASLANGIC\s*TARIHI|BASLANGIC|DUZENLEME\s*TARIHI|TANZIM\s*TARIHI|YURURLUK)\s*[:.]?\s*(\d{1,2}[./\-]\d{1,2}[./\-]\d{4})',
        ]
        for pat in issue_patterns:
            m = re.search(pat, norm)
            if m:
                parsed_d = parse_turkish_date(m.group(1))
                if parsed_d:
                    data['issue_date'] = parsed_d
                    break

    # ── Bitiş Tarihi ──
    if not data['end_date']:
        raw_bitis = _kv_get(kv, "BITIS TARIHI", "VADE BITIS")
        if raw_bitis:
            data['end_date'] = parse_turkish_date(raw_bitis) or data['end_date']

    if not data['end_date']:
        # Full-text regex arama
        range_m = re.search(
            r'(?:BASLANGIC\s*[-–]\s*BITIS\s*TARIHI)\s*[:.]?\s*(\d{1,2}/\d{1,2}/\d{4})\s*[-–]\s*(\d{1,2}/\d{1,2}/\d{4})',
            norm
        )
        if range_m:
            data['issue_date'] = parse_turkish_date(range_m.group(1)) or data['issue_date']
            data['end_date'] = parse_turkish_date(range_m.group(2)) or data['end_date']

    if not data['end_date']:
        end_patterns = [
            r'(?:BITIS\s*TARIHI|VADE\s*BITIS|BITIS|SONA\s*ERME)\s*[:.]?\s*(\d{1,2}[./\-]\d{1,2}[./\-]\d{4})',
            r'(\d{1,2}[./\-]\d{1,2}[./\-]\d{4})\s*GUNU\s*SAAT\s*12:00\s*(?:DA|DE)\s*SONA\s*ERER',
        ]
        for pat in end_patterns:
            m = re.search(pat, norm)
            if m:
                parsed_d = parse_turkish_date(m.group(1))
                if parsed_d:
                    data['end_date'] = parsed_d
                    break

    # Eğer bitiş tarihi yoksa ama başlangıç varsa → +1 yıl
    if not data['end_date'] and data['issue_date']:
        try:
            id_date = datetime.strptime(data['issue_date'], "%Y-%m-%d")
            data['end_date'] = (id_date.replace(year=id_date.year + 1)).strftime("%Y-%m-%d")
        except Exception:
            pass


def _extract_premium(kv, norm, data):
    """
    Prim tutarını çıkarır.
    Öncelik sırası: Ödenecek Tutar > Brüt Prim > Toplam Prim > Net Prim
    """
    # Sözlükten — öncelik sırasına göre dene
    premium_keys = [
        ("TOPLAM ODENECEK PRIM", None),
        ("ODENECEK PRIM", None),
        ("ODENECEK TUTAR", None),
        ("TAHSIL EDILEN TUTAR", None),
        ("BRUT PRIM", None),
        ("TOPLAM PRIM", None),
        ("NET PRIM", None),
    ]
    for key, _ in premium_keys:
        raw_val = _kv_get(kv, key)
        if raw_val:
            p_val = parse_turkish_currency(raw_val)
            if p_val > 0:
                data['premium'] = p_val
                return

    # Fallback regex — öncelik sırasına göre
    premium_patterns = [
        r'(?:TOPLAM\s*ODENECEK\s*PRIM|ODENECEK\s*PRIM)\s*[:.]?\s*([0-9.,]+)\s*(?:TL|₺)?',
        r'(?:ODENECEK\s*TUTAR|TAHSIL\s*EDILEN\s*TUTAR)\s*[:.]?\s*([0-9.,]+)\s*(?:TL|₺)?',
        r'(?:BRUT\s*PRIM)\s*[:.]?\s*([0-9.,]+)\s*(?:TL|₺)?',
        r'(?:TOPLAM\s*PRIM)\s*[:.]?\s*([0-9.,]+)\s*(?:TL|₺)?',
        r'(?:NET\s*PRIM)\s*[:.]?\s*([0-9.,]+)\s*(?:TL|₺)?',
    ]
    for pat in premium_patterns:
        m = re.search(pat, norm)
        if m:
            p_val = parse_turkish_currency(m.group(1))
            if p_val > 0:
                data['premium'] = p_val
                return


def _extract_agency(kv, text, data):
    """Acente adını çıkarır."""
    raw_agency = _kv_get(kv, "SIGORTA ARACISI UNVANI", "ACENTE ADI / UNVANI",
                         "ACENTE UNVANI", "ACENTE ADI", "ACENTE")

    if raw_agency:
        clean_ag = re.sub(r'\b(LEVHA|ADRES|TEL|NO|TELEFON)\b.*', '', raw_agency, flags=re.IGNORECASE).strip()
        if len(clean_ag) >= 3:
            data['agency_name'] = title_case_tr(clean_ag)
            return

    # Fallback regex
    agency_m = re.search(
        r'(?:S[İI]GORTA\s*ARACISI\s*[ÜU]NVANI|ACENTE\s*AD[IÎ]\s*/\s*[ÜU]NVAN[IÎ]|'
        r'ACENTE\s*[ÜU]NVAN[IÎ])\s*[:.]?\s*([A-ZÇĞİÖŞÜ0-9.\s]{4,60})(?:\n|\r|LEVHA|ADRES|TEL|\()',
        text, re.IGNORECASE
    )
    if agency_m:
        clean_ag = re.sub(r'\b(LEVHA|ADRES|TEL|NO)\b.*', '', agency_m.group(1).strip(), flags=re.IGNORECASE).strip()
        data['agency_name'] = title_case_tr(clean_ag)


def _build_notes(kv, data):
    """Otomatik not alanını oluşturur — sigorta türüne göre ek bilgiler ekler."""
    notes_list = []

    if data.get('agency_name'):
        notes_list.append(f"Acente: {data['agency_name']}")
    if data.get('vehicle_info'):
        notes_list.append(f"Araç: {data['vehicle_info']}")
    if data.get('engine_no'):
        notes_list.append(f"Motor: {data['engine_no']}")
    if data.get('chassis_no'):
        notes_list.append(f"Şasi: {data['chassis_no']}")

    # Sigorta türüne göre ek bilgiler
    policy_type = data.get('policy_type', '')

    if policy_type in ('DASK (Deprem)', 'Konut Sigortası'):
        # DASK / Konut → Adres, UAVT, yapı tarzı
        raw_adres = _kv_get(kv, "ADRES")
        if raw_adres:
            notes_list.append(f"Adres: {raw_adres[:80]}")
        uavt = _kv_get(kv, "UAVT KODU", "UAVT")
        if uavt:
            notes_list.append(f"UAVT: {uavt}")
        yapi = _kv_get(kv, "YAPI TARZI")
        if yapi:
            notes_list.append(f"Yapı Tarzı: {yapi}")
        bina_yil = _kv_get(kv, "BINA INSAAT YILI")
        if bina_yil:
            notes_list.append(f"İnşaat Yılı: {bina_yil}")

    elif policy_type in ('Tamamlayıcı Sağlık', 'Özel Sağlık', 'Seyahat Sağlık'):
        # Sağlık → Doğum tarihi, cinsiyet
        dogum = _kv_get(kv, "DOGUM TARIHI")
        if dogum:
            notes_list.append(f"Doğum Tarihi: {dogum}")
        cinsiyet = _kv_get(kv, "CINSIYET")
        if cinsiyet:
            notes_list.append(f"Cinsiyet: {cinsiyet}")

    elif policy_type == 'İşyeri Sigortası':
        # İşyeri → Faaliyet, Adres, Vergi Dairesi
        vd = _kv_get(kv, "VERGI DAIRESI")
        if vd:
            notes_list.append(f"Vergi Dairesi: {vd}")
        faal = _kv_get(kv, "FAALIYET KONUSU")
        if faal:
            notes_list.append(f"Faaliyet: {faal}")
        raw_adres = _kv_get(kv, "ADRES")
        if raw_adres:
            notes_list.append(f"Adres: {raw_adres[:80]}")

    elif policy_type == 'Nakliyat Sigortası':
        # Nakliyat → Emtia, Sevk
        emtia = _kv_get(kv, "EMTIA TANIMI", "EMTIA CINSI")
        if emtia:
            notes_list.append(f"Emtia: {emtia}")
        sevk = _kv_get(kv, "SEVKIYAT")
        if sevk:
            notes_list.append(f"Sevk: {sevk}")

    elif policy_type == 'BES (Bireysel Emeklilik)':
        # BES → Sözleşme No, Plan
        sozlesme = _kv_get(kv, "SOZLESME NO")
        if sozlesme:
            notes_list.append(f"Sözleşme No: {sozlesme}")
        plan = _kv_get(kv, "PLAN ADI")
        if plan:
            notes_list.append(f"Plan: {plan}")

    data['notes'] = " | ".join(notes_list)
