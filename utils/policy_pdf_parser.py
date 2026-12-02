import re
from datetime import datetime
from constants import INSURANCE_COMPANIES, POLICY_TYPES


# ══════════════════════════════════════════════════════════════
#  Yardımcı Fonksiyonlar & CID Font Çözücü
# ══════════════════════════════════════════════════════════════

# AXA POS Tahsilat Makbuzu vb. PDF'lerde görülen -29 ASCII kaymalı subset font haritası
_CID_TR_MAP = {
    '\x81': 'ü',
    'ø': 'İ',
    'Õ': 'ı',
    'ù': 'Ş',
    'ú': 'ş',
    'ö': 'Ğ',
    '÷': 'ğ',
    'h': 'Ü',
    'g': 'Ö',
    'd': 'Ç',
    'o': 'ç',
    '|': 'ö',
    '¶': "'",
}

_CID_STRONG_MARKERS = set('\x03\x04\x0b\x0c\x11\x12\x13\x14\x15\x16\x17\x18\x19\x1a\x1b\x1c\x1d\x1e\x1f\x81øÕùú÷¶')


def _is_shifted_cid_segment(seg: str, line_has_cid: bool = False) -> bool:
    """Bir metin parçasının -29 kaymalı CID fontu ile bozulup bozulmadığını tespit eder."""
    if not seg or not seg.strip():
        return False
    if any(ch in _CID_STRONG_MARKERS for ch in seg):
        return True
    if line_has_cid:
        s = seg.strip()
        # Rakam/para/tarih/kart maskesi gibi normal UTF-8 değerleri bozma
        if re.fullmatch(r'[\d.,\-/:\s]+(?:\.-)?-?(?:TL|EUR|USD|GBP)?', s, re.IGNORECASE):
            return False
        if re.fullmatch(r'[\dX*.\s()\-]+', s):
            return False
        if s.lower().startswith(('http://', 'https://', 'tel:')):
            return False
        if re.search(r'[\$\(\)\*\/\\\<\=\];]|^[0-9h][A-Z/\(]', s):
            return True
    return False


def _decode_cid_segment(seg: str) -> str:
    """Kaymış CID karakter dizisini okunabilir Türkçe metne çevirir (para tokenlarını korur)."""
    # Paragraf içindeki normal UTF-8 para/tarih tutarlarını (13255.6.-TL vb.) ayırıp koru
    token_pat = re.compile(r'(\d+(?:[.,]\d{1,2})?(?:\.-|,-)?-?(?:TL|EUR|USD|GBP)|\d{2}[./]\d{2}[./]\d{4})')
    out_parts = []
    for chunk in token_pat.split(seg):
        if not chunk:
            continue
        if token_pat.fullmatch(chunk):
            out_parts.append(chunk)
            continue
        chars = []
        for ch in chunk:
            if ch in _CID_TR_MAP:
                chars.append(_CID_TR_MAP[ch])
            elif ch in (' ', '\t', '\r', '\n'):
                chars.append(ch)
            else:
                code = ord(ch)
                if 0x03 <= code <= 0x1F or 0x21 <= code <= 0x5D:
                    chars.append(chr(code + 29))
                else:
                    chars.append(ch)
        out_parts.append(''.join(chars))
    decoded = ''.join(out_parts)
    # layout modunda kaybolan C1 kontrol baytı (\x81='ü') kaynaklı boşlukları onar
    decoded = re.sub(r'\bÜr\s+n\b', 'Ürün', decoded)
    decoded = re.sub(r'\bM\s+şteri\b', 'Müşteri', decoded)
    decoded = re.sub(r'\bL\s+tfen\b', 'Lütfen', decoded)
    decoded = re.sub(r'\bİç\s+Kapı\b', 'İç Kapı', decoded)
    return decoded


def _decode_shifted_cid_text(text: str) -> str:
    """Metindeki -29 kaymalı CID font segmentlerini otomatik tespit edip çözer."""
    if not text:
        return text
    has_any_marker = any(ch in _CID_STRONG_MARKERS for ch in text) or bool(
        re.search(r'\$;\$|\*h/|6LJRUWDO|3ULP\s*7XWDU|7\$\+6ø', text)
    )
    if not has_any_marker:
        return text

    decoded_lines = []
    for line in text.splitlines():
        line_has_cid = any(ch in _CID_STRONG_MARKERS for ch in line) or bool(
            re.search(r'\$;\$|\*h/|6LJRUWDO|3ULP\s*7XWDU', line)
        )
        if not line_has_cid:
            decoded_lines.append(line)
            continue
        # Sütun boşlukları ve ':' sınırlarından böl ki normal UTF-8 etiket/değerler bozulmasın
        parts = re.split(r'( {2,}| *:(?: *|$))', line)
        new_parts = []
        for part in parts:
            if _is_shifted_cid_segment(part, line_has_cid=line_has_cid):
                new_parts.append(_decode_cid_segment(part))
            else:
                new_parts.append(part)
        decoded_lines.append(''.join(new_parts))
    return '\n'.join(decoded_lines)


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
    """Türkçe karakter uyumlu Title Case dönüşümü (combining dot ve maskeler korunur)."""
    if not s:
        return ""
    s = s.replace('\u0307', '')
    tr_lower_map = {'I': 'ı', 'İ': 'i'}
    clean_words = []
    for w in s.split():
        w_clean = w.replace('\u0307', '')
        if not w_clean:
            continue
        first_ch = w_clean[0]
        if first_ch == 'i':
            first = 'İ'
        elif first_ch == 'ı':
            first = 'I'
        else:
            first = first_ch.upper()
        rest = ''.join(tr_lower_map.get(c, c.lower()) for c in w_clean[1:]).replace('\u0307', '')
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
    """
    Türkçe ve uluslararası para formatlarını float sayıya dönüştürür.
    Destekler: '15.574,83 TL', '5,708.77', '13255,60.-TL', '13255.6.-TL',
    '9,385.92 TL 1. TAKSİT ...', '1.200'
    """
    if not curr_str:
        return 0.0
    s = str(curr_str).strip()
    # '13255,60.-TL', '13255.6.-TL' veya '25.-TL' gibi para eki nokta/tiresini önce temizle
    s = re.sub(r'\s*[.,]?\s*-\s*(?:TL|₺|EUR|€|USD|\$|GBP|£)\b', '', s, flags=re.IGNORECASE)
    for sym in ('₺', 'TL', 'EUR', '€', 'USD', '$', 'GBP', '£'):
        s = s.replace(sym, '')
    s = re.sub(r'[.,]\s*-+\s*$', '', s).strip()

    # Birden fazla sayı varsa (örn: taksit satırının devamı) yalnızca ilk geçerli tutar tokenını al
    m = re.search(r'\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?', s)
    if not m:
        return 0.0
    tok = m.group(0)

    if ',' in tok and '.' in tok:
        last_comma = tok.rfind(',')
        last_dot = tok.rfind('.')
        if last_comma > last_dot:
            # 31.434,82 -> 31434.82
            tok = tok.replace('.', '').replace(',', '.')
        else:
            # 17,481.19 -> 17481.19
            tok = tok.replace(',', '')
    elif ',' in tok:
        parts = tok.split(',')
        if len(parts[-1]) == 3 and len(parts) >= 2 and all(len(p) == 3 for p in parts[1:]):
            tok = tok.replace(',', '')
        else:
            tok = tok.replace(',', '.')
    elif '.' in tok:
        parts = tok.split('.')
        if len(parts[-1]) == 3 and len(parts) >= 2 and all(len(p) == 3 for p in parts[1:]):
            tok = tok.replace('.', '')

    try:
        val = float(re.sub(r'[^\d.]', '', tok))
        return round(val, 2)
    except ValueError:
        return 0.0


def format_plate(raw_plate):
    """Plakayı standart '34 ABC 123' formatına dönüştürür ('034' -> '34', maskeler korunur)."""
    if not raw_plate:
        return ""
    cleaned = raw_plate.strip()
    # Başta geçerli Türk plaka kalıbı varsa sonraki kelimelerden bağımsız çek ('034 FVC295 CITROEN:')
    m_lead = re.match(r'^0?(0[1-9]|[1-7][0-9]|8[01])\s*([A-Z]{1,3})\s*(\d{2,5})\b', clean_tr(cleaned))
    if m_lead:
        return f"{m_lead.group(1)} {m_lead.group(2)} {m_lead.group(3)}"

    # Aynı satırdaki sonraki alan kelimelerinde kes
    cleaned = re.sub(
        r'\b(ARAC|RENGI|RENK|MARKA|MODEL|TIPI?|KULLANIM|YOLCU|CINS|CINSI|MOTOR|SASI)\b.*',
        '', clean_tr(cleaned)
    ).strip()
    if not cleaned:
        return ""
    # Tamamen '*' karakterinden ibaretse boş dön
    if re.fullmatch(r'[*.\-/\s]+', cleaned):
        return ""

    p = re.sub(r'\s+', '', cleaned.upper())
    # Başı sıfırlı 3 haneli il kodu ('034FVC295' -> '34FVC295', '006ABC12' -> '06ABC12')
    m_zero = re.match(r'^0(0[1-9]|[1-7][0-9]|8[01])([A-Z]{1,3})(\d{2,5})$', p)
    if m_zero:
        return f"{m_zero.group(1)} {m_zero.group(2)} {m_zero.group(3)}"

    m = re.match(r'^(0[1-9]|[1-7][0-9]|8[01])([A-Z]{1,3})(\d{2,5})$', p)
    if m:
        return f"{m.group(1)} {m.group(2)} {m.group(3)}"

    # Kısmi maskeli plaka ('* K***5')
    if '*' in cleaned:
        return re.sub(r'\s+', ' ', cleaned).strip()
    return cleaned


def extract_text_from_pdf(pdf_path):
    """
    PDF dosyasından tüm sayfaların metinlerini koordinat-sıralı (layout) modda çıkarır
    ve gerekirse CID font kaymasını çözer.
    """
    try:
        from pypdf import PdfReader
        reader = PdfReader(pdf_path)
        full_text = []
        for page in reader.pages:
            t = ""
            try:
                t = page.extract_text(extraction_mode="layout") or ""
            except TypeError:
                t = ""
            if not t.strip():
                t = page.extract_text() or ""
            if t.strip():
                full_text.append(_decode_shifted_cid_text(t))
        return "\n".join(full_text)
    except Exception as e:
        return f"ERROR: {str(e)}"


# ══════════════════════════════════════════════════════════════
#  Katman 1: Çok Sütunlu & Tablo Farkındalıklı KV Sözlüğü
# ══════════════════════════════════════════════════════════════

# Bilinen anahtar etiketlerinin normalize edilmiş halleri (uzun / spesifik önce)
_KNOWN_KEYS_NORM = [
    "SIGORTA SIRKETI POLICE NO",
    "DASK POLICE NO",
    "POLICE / YENILEME NO",
    "POLICE NO / TECDIT NO",
    "POLICE NO / YENILEME NO",
    "SBM POLICE NUMARASI",
    "SBM POLICE NO",
    "POLICE NUMARASI",
    "POLICE NO",
    "SIGORTA BASLANGIC-BITIS TARIHI",
    "SIGORTA BASLANGIC - BITIS TARIHI",
    "BASLANGIC - BITIS TARIHI",
    "DUZENLEME TARIHI VE SAATI",
    "DUZENLEME TARIHI - SAATI",
    "DUZENLEME TARIHI",
    "TAHSILAT TARIHI",
    "ISLEM TARIHI",
    "TANZIM TARIHI",
    "YURURLUK TARIHI",
    "BASLANGIC TARIHI",
    "BASLAMA TARIHI",
    "BITIS TARIHI",
    "VADE BASLANGIC",
    "VADE BITIS",
    "SIGORTA ETTIRENIN ADI-SOYADI",
    "SIGORTA ETTIRENIN ADI SOYADI",
    "SIGORTA ETTIREN ADI SOYADI/UNVANI",
    "SIGORTA ETTIREN ADI SOYADI VE IMZASI",
    "SIGORTA ETTIREN / SIGORTALI",
    "SIGORTA ETTIREN",
    "SIGORTALININ ADI SOYADI",
    "SIGORTALININ ADRESI",
    "SIGORTALI ADI SOYADI / UNVANI",
    "SIGORTALI ADI SOYADI/UNVANI",
    "SIGORTALI AD SOYAD / UNVAN",
    "SIGORTALI ADI SOYADI",
    "SIGORTALI ADRESI",
    "SIGORTALI / M.NO",
    "ADI SOYADI / UNVANI",
    "ADI SOYADI/UNVANI",
    "AD SOYAD / UNVAN",
    "ADI VE UNVANI",
    "ADI SOYADI",
    "SIGORTALI",
    "MUSTERI NUMARASI",
    "MUSTERI NO",
    "MUSTERI",
    "T.C. KIMLIK NO / VERGI NO",
    "T.C. KIMLIK NO",
    "TCKN/VKN/YKN",
    "TCKN / VKN",
    "TC KIMLIK NUMARASI",
    "TC KIMLIK NO",
    "KIMLIK NUMARASI",
    "KIMLIK NO",
    "TCKN",
    "VKN",
    "VERGI DAIRESI / NO",
    "VERGI NUMARASI",
    "VERGI DAIRESI",
    "VERGI NO",
    "SABIT TELEFONU",
    "CEP TELEFONU",
    "CEP TEL",
    "GSM",
    "TELEFON/FAX",
    "TELEFON",
    "ACENTE TEL / FAKS",
    "ACENTE TEL",
    "TEL",
    "ILETISIM ADRESI",
    "ADRESI",
    "ADRES",
    "PLAKA NO (TRAFIK)",
    "PLAKA NO",
    "PLAKA",
    "RUHSAT BELGE/ASBIS NO",
    "BELGE SERI NO",
    "BELGE NO",
    "TESCIL SERI NO",
    "ASBIS NO",
    "RUHSAT NO",
    "SASI NUMARASI",
    "SASI NO",
    "VIN",
    "MOTOR NUMARASI",
    "MOTOR NO",
    "ARAC MARKASI",
    "EGM MARKA BILGISI",
    "EGM MARKA",
    "MARKA / TIP",
    "MARKA TIPI",
    "MARKASI",
    "MARKA",
    "ARAC TIPI",
    "TIPI",
    "TIP",
    "ARAC MODELI",
    "MODEL YILI",
    "MODEL BILGISI",
    "MODELI",
    "MODEL",
    "KOLTUK SAYISI",
    "KOLTUK ADEDI",
    "TOPLAM ODENECEK PRIM",
    "ODENECEK PRIM",
    "ODENECEK TUTAR",
    "TAHSIL EDILEN TUTAR",
    "TOPLAM BRUT PRIM",
    "BRUT PRIM",
    "POLICE PRIMI",
    "PRIM TUTARI",
    "TOPLAM NET PRIM",
    "TOPLAM PRIM",
    "NET PRIM",
    "SIGORTA SIRKETI UNVANI",
    "SIGORTA SIRKETI",
    "URUN ADI",
    "SIGORTA ARACISI UNVANI",
    "ACENTE ADI / UNVANI",
    "ACENTE ADI/UNVANI",
    "ACENTE AD/UNVAN",
    "ACENTE UNVANI",
    "ACENTE ADI",
    "ACENTE NUMARASI",
    "ACENTE NO",
    "ACENTE",
    "KULLANIM TARZI",
    "BINA YAPI TARZI",
    "YAPI TARZI",
    "BINA INSAAT YILI",
    "BINA INSA YILI",
    "ADRES KODU",
    "UAVT KODU",
    "UAVT",
    "KAT SAYISI",
    "DAIRE NO",
    "DOGUM TARIHI",
    "CINSIYET",
    "FAALIYET KONUSU",
    "EMTIA TANIMI",
    "EMTIA CINSI",
    "SEVKIYAT",
    "SOZLESME NO",
    "PLAN ADI",
    "MAKBUZ NO",
    "PRIM ODEYEN",
    "KART SAHIBI",
]

# Eski/önceki veya sigorta şirketinin kendi kayıt bilgisi olarak genel anahtarları ezmemesi gereken önekler
_FORBIDDEN_KEY_PREFIXES = (
    "ONCEKI ",
    "ESKI ",
    "BOLGE ",
    "ACENTE ",
    "SIGORTA SIRKETI ADRESI",
    "SIRKET ADRESI",
    "EK BELGE",
    "TRAMER ",
    "YAKIT ",
    "SBM ",
    "BIM ",
)

# İki noktasız çok sütunlu satırlarda yeni sütun başlatabilecek anahtarlar
_SPLIT_START_KEYS = sorted(set(_KNOWN_KEYS_NORM) | {
    "T.H. PAYI", "THGF", "GIDER VERGISI", "SGK PAYI", "GUVENCE HESABI",
    "KULLANIM TURU", "ALT KULLANIM TURU", "HASARSIZLIK", "CINS BILGISI",
    "YAKIT TIPI", "TESCIL TARIHI", "TRAFIK TESCIL TARIHI", "BASAMAK NO",
    "EGM TIP", "EGM ARAC CINSI", "EGM ALT CINS", "PUL NO", "RENGI",
    "YOLCU YER ADEDI", "TARIFE BASAMAGI", "SURE", "SUREN",
    "YENILEME NO", "EK BELGE NO", "EK NO", "ZEYIL NO", "ZEYL NO",
    "OTO. YENI. SURESI", "TRAMER BELGE NO", "TRAMER BELGE TARIHI",
    "ONCEKI SIRKETI", "ONCEKI SIRKET ADI", "ONCEKI SIG. SIRKETI",
    "ONCEKI ACENTE KODU", "ONCEKI ACENTE NO", "ONCEKI ACENTE",
    "ONCEKI POLICE NO", "ONCEKI POLICE", "ONCEKI YENILEME NO",
    "BIM REFERANS NO", "LEVHA NO", "LEVHA KAYIT NO",
    "SABIT TELEFONU", "E-POSTA", "MAKBUZ NO",
    "KULLANICI NO", "UYE ISYERI NO", "TERMINAL NO", "PROVIZYON NO",
}, key=len, reverse=True)


def _norm_key_match(segment_norm: str):
    """Verilen normalize edilmiş stringin başında bilinen bir sütun/anahtar varsa döner."""
    for key in _SPLIT_START_KEYS:
        if segment_norm == key:
            return key
        if segment_norm.startswith(key):
            nxt = segment_norm[len(key):]
            if nxt.lstrip().startswith(':') or nxt.startswith('  ') or nxt == '':
                return key
            if key in _KNOWN_KEYS_NORM and nxt.startswith(' '):
                # Tek boşluklu "Adı Soyadı Değer" yalnızca tablo/etiket sınırında kabul edilsin
                return key
    return None


def _split_layout_columns(line: str) -> list:
    """
    Layout modundaki tek satırda yan yana duran 2+ sütunluk anahtar-değer çiftlerini ayırır.
    Örn: 'Plaka : 034 FVC295   Marka : CITROEN' -> ['Plaka : 034 FVC295', 'Marka : CITROEN']
         'Telefon/Fax  2128538900 /   TC Kimlik Numarası  3*********4' -> iki ayrı segment
    """
    segments = []
    start = 0
    for gap_m in re.finditer(r' {2,}', line):
        pos = gap_m.end()
        if pos >= len(line):
            continue
        left_part = line[start:gap_m.start()].strip()
        if not left_part or left_part.endswith(('/', ':', '-')):
            continue
        # Sol tarafta zaten bir anahtar adı (veya limit sayısı) varsa sağdaki yeni anahtarda böl
        right_norm = clean_tr(line[pos:])
        matched_right = _norm_key_match(right_norm)
        if matched_right:
            # Sol parça tek başına anahtarın kendisi ise (ör. "Plaka     34 BPY674") bölme!
            left_norm = clean_tr(left_part).rstrip(':').strip()
            # 'ADRES KODU' içinde 'ADRES' değil, left_part bir anahtar + değer veya sayısal tutar olmalı
            if left_norm not in _SPLIT_START_KEYS and not left_part.rstrip().endswith(':'):
                # ':' içeriyorsa veya bir anahtar+değer (boşlukla ayrılmış >=2 parça) ya da tutar içeriyorsa yeni sütundur
                if ':' in left_part or len(left_part.split()) >= 2 or re.search(r'\d', left_part):
                    segments.append(line[start:gap_m.start()].strip())
                    start = pos
    tail = line[start:].strip()
    if tail:
        segments.append(tail)
    return segments if segments else ([line.strip()] if line.strip() else [])


def _is_key_line(norm_line):
    """Normalize edilmiş satırın yalnız başına bir anahtar satırı olup olmadığını kontrol eder."""
    stripped = norm_line.strip().rstrip(':').strip()
    for prefix in _FORBIDDEN_KEY_PREFIXES:
        if stripped.startswith(prefix):
            return None, False
    for key in _KNOWN_KEYS_NORM:
        if stripped == key:
            return key, True
        if norm_line.strip().endswith(':') and (stripped == key or key in stripped):
            if not any(stripped.startswith(fp) for fp in _FORBIDDEN_KEY_PREFIXES):
                return key, True
    if norm_line.strip().endswith(':') and len(norm_line.strip()) < 50:
        if not any(stripped.startswith(fp) for fp in _FORBIDDEN_KEY_PREFIXES):
            return stripped, True
    return None, False


def _match_known_key(key_part: str):
    """Normalize edilmiş anahtar adını sözlük kanonik adına eşler; eski/önceki alanları dışlar."""
    kp = clean_tr(key_part).rstrip(':').strip()
    if not kp:
        return None
    for known in _KNOWN_KEYS_NORM:
        if kp == known:
            return known
    # Yasaklı önek kontrolü: 'ONCEKI POLICE NO' asla 'POLICE NO'ya eşlenmemeli
    if any(kp.startswith(fp) for fp in _FORBIDDEN_KEY_PREFIXES):
        return None
    for known in _KNOWN_KEYS_NORM:
        if kp.endswith(known) and (len(kp) == len(known) or kp[-len(known) - 1] in (' ', '/', ':')):
            return known
    return None


def _store_kv(kv: dict, key_name: str, val: str):
    """Bulunan anahtar-değer çiftini güvenle sözlüğe yazar."""
    if not key_name or not val:
        return
    val_clean = val.lstrip(':').replace('\xa0', ' ').strip()
    if not val_clean or val_clean == '/' or val_clean == '-':
        return
    if key_name not in kv or not kv[key_name]:
        kv[key_name] = val_clean


def build_kv_dict(text):
    """
    PDF metninden çok sütunlu ve blok farkındalıklı anahtar-değer sözlüğü oluşturur.
    Desteklenen formatlar:
    1. Tek satırlı (':' sonrası boşluklu veya boşluksuz): "Anahtar: Değer", "Anahtar :Değer", "Anahtar: : Değer"
    2. Yan yana çok sütunlu: "Plaka : 034 FVC295   Marka : CITROEN" veya "Brüt Prim   5,708.77"
    3. Alt alta bloklu (AXA / Türkiye Sigorta düz metin): N anahtar satırı + N değer satırı
    4. Çok satırlı: "Anahtar:\\n  Değer"
    """
    lines = text.splitlines()
    kv = {}
    i = 0

    while i < len(lines):
        raw_line = lines[i].strip()
        if not raw_line:
            i += 1
            continue

        # ── 1. Satırı yan yana sütunlara böl ve her sütunu ayrıştır ──
        col_segments = _split_layout_columns(raw_line)
        handled_line = False
        pending_key_only = []

        if len(col_segments) > 1 or ':' in raw_line or re.search(r' {2,}', raw_line):
            for seg in col_segments:
                seg_strip = seg.strip()
                if not seg_strip:
                    continue

                # Format A: "Anahtar: Değer" veya "Anahtar :Değer" veya "Anahtar: : Değer"
                m_col = re.match(r'^([^:]+?):\s*:?\s*(.+)$', seg_strip)
                if m_col:
                    matched_key = _match_known_key(m_col.group(1))
                    if matched_key:
                        ctx_norm = clean_tr(" ".join(lines[max(0, i - 1):min(len(lines), i + 2)]))
                        if matched_key in ("TELEFON", "TEL") and any(
                            w in ctx_norm for w in ("ACENTE", "TAHKIM", "HASAR", "BOLGE", "BROKER", "REASURANS", "A.S", "FAKS", "FAX")
                        ):
                            handled_line = True
                            continue
                        _store_kv(kv, matched_key, m_col.group(2))
                        handled_line = True
                        continue

                # Format B: İki noktasız tablo sütunu "Anahtar     Değer" (2+ boşluk)
                m_sp = re.match(r'^(.+?)\s{2,}(.+)$', seg_strip)
                if m_sp:
                    matched_key = _match_known_key(m_sp.group(1))
                    if matched_key:
                        ctx_norm = clean_tr(" ".join(lines[max(0, i - 1):min(len(lines), i + 2)]))
                        if matched_key in ("TELEFON", "TEL") and any(
                            w in ctx_norm for w in ("ACENTE", "TAHKIM", "HASAR", "BOLGE", "BROKER", "REASURANS", "A.S", "FAKS", "FAX")
                        ):
                            handled_line = True
                            continue
                        _store_kv(kv, matched_key, m_sp.group(2))
                        handled_line = True
                        continue

                # Sadece anahtar içeren segment olabilir
                k_name, is_k = _is_key_line(clean_tr(seg_strip))
                if is_k and k_name:
                    pending_key_only.append(k_name)

        if handled_line and not pending_key_only:
            i += 1
            continue

        # ── 2. Alt alta veya ardışık anahtar bloğu (AXA / Türkiye Sigorta düz metin modu) ──
        norm_line = clean_tr(raw_line)
        key_name, is_key = _is_key_line(norm_line)
        if is_key and key_name:
            # Kaç adet ardışık sadece-anahtar satırı var say (':' sonrası boş olanlar)
            key_block = []
            k_idx = i
            while k_idx < len(lines):
                cand = lines[k_idx].strip()
                if not cand:
                    break
                # Değer içeren "Anahtar: Değer" satırı gelirse blok biter
                if re.match(r'^[^:]+:\s*\S+', cand):
                    break
                if cand.startswith(':'):
                    break
                c_key, c_is_key = _is_key_line(clean_tr(cand))
                if c_is_key and c_key:
                    key_block.append(c_key)
                    k_idx += 1
                else:
                    break

            if len(key_block) >= 2:
                # Ardışık değer satırlarını topla
                val_block = []
                v_idx = k_idx
                while v_idx < len(lines) and len(val_block) < len(key_block):
                    v_cand = lines[v_idx].strip()
                    if not v_cand:
                        v_idx += 1
                        continue
                    v_norm = clean_tr(v_cand)
                    _, v_is_k = _is_key_line(v_norm)
                    if v_is_k and not v_cand.startswith(':'):
                        break
                    val_block.append(v_cand.lstrip(':').strip())
                    v_idx += 1

                if val_block:
                    # Türkiye Sigorta Trafik sırasız yığılmış blok tespiti (TC + Adres + Ad Soyad)
                    has_tc_key = any("KIMLIK" in k or "TCKN" in k for k in key_block)
                    has_addr_key = any("ADRES" in k for k in key_block)
                    has_name_key = any("SIGORTALI" in k or "ADI SOYADI" in k or "AD SOYAD" in k for k in key_block)
                    if len(key_block) == len(val_block) and has_tc_key and has_addr_key and has_name_key and not any(v.startswith(('0', '1', '2')) and '/' in v for v in val_block):
                        # İçerik sınıflandırmasıyla eşleştir (sıra kayması olan PDF'ler için)
                        for v in val_block:
                            vn = clean_tr(v)
                            if re.search(r'(\d+\*+|\*+\d+|^\d{10,11}$)', vn.replace(' ', '')) and '/' in v or re.fullmatch(r'[\d*\s/]{4,20}', v):
                                tc_key = next(k for k in key_block if "KIMLIK" in k or "TCKN" in k)
                                _store_kv(kv, tc_key, v)
                            elif any(w in vn for w in ("MAH", "SOK", "CAD", "APT", "DAIRE", "PK:", "ISTANBUL", "ANKARA", "IZMIR", "TURKIYE")):
                                addr_key = next(k for k in key_block if "ADRES" in k)
                                _store_kv(kv, addr_key, v)
                            else:
                                name_key = next(k for k in key_block if "SIGORTALI" in k or "ADI SOYADI" in k or "AD SOYAD" in k)
                                _store_kv(kv, name_key, v)
                    else:
                        for k_b, v_b in zip(key_block, val_block):
                            _store_kv(kv, k_b, v_b)
                i = v_idx if val_block else k_idx
                continue

            # Tekil çok satırlı anahtar ("Anahtar:\n Değer")
            after_colon = raw_line.split(':', 1)[1].strip() if ':' in raw_line else ""
            if after_colon:
                _store_kv(kv, key_name, after_colon)
            else:
                value_parts = []
                j = i + 1
                while j < len(lines):
                    next_line = lines[j].strip()
                    if not next_line:
                        break
                    next_norm = clean_tr(next_line)
                    _, next_is_key = _is_key_line(next_norm)
                    if next_is_key:
                        break
                    if re.match(r'^[A-Z\sÇĞİÖŞÜ]{4,}:?\s*$', next_norm) and not any(c.isdigit() for c in next_line):
                        section_words = next_norm.strip().rstrip(':').split()
                        if len(section_words) >= 2 and any(w in ['BILGILERI', 'BILGISI'] for w in section_words):
                            break
                    value_parts.append(next_line.replace('\xa0', ' ').strip())
                    if len(value_parts) >= 1:
                        break
                    j += 1
                if value_parts:
                    _store_kv(kv, key_name, " ".join(value_parts))
            i += 1
            continue

        # ── 3. Tek satırlı boşluklu anahtar+değer ("Adı Soyadı M***T U***R C***R") ──
        if ' ' in raw_line and not ':' in raw_line:
            matched_k = _norm_key_match(norm_line)
            if matched_k and not any(norm_line.startswith(fp) for fp in _FORBIDDEN_KEY_PREFIXES):
                rest_val = raw_line[len(matched_k):].strip()
                if rest_val and not any(clean_tr(rest_val).startswith(fp) for fp in ("NO", "TARIHI")):
                    _store_kv(kv, matched_k, rest_val)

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

_KNOWN_COMPANIES = [
    ("HDI SIGORTA", "HDI Sigorta"),
    ("SOMPO SIGORTA", "Sompo Sigorta"),
    ("TURKIYE SIGORTA", "Türkiye Sigorta"),
    ("ALLIANZ SIGORTA", "Allianz Sigorta"),
    ("ALLIANZ", "Allianz Sigorta"),
    ("ANADOLU SIGORTA", "Anadolu Sigorta"),
    ("QUICK SIGORTA", "Quick Sigorta"),
    ("AXA SIGORTA", "AXA Sigorta"),
    ("AKSIGORTA", "Aksigorta"),
    ("AK SIGORTA", "Aksigorta"),
    ("RAY SIGORTA", "Ray Sigorta"),
    ("NEOVA SIGORTA", "Neova Sigorta"),
    ("NEOVA", "Neova Sigorta"),
    ("DOGA SIGORTA", "Doğa Sigorta"),
    ("HEPIYI SIGORTA", "Hepiyi Sigorta"),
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
    # Kısa isimler daha spesifiklerden sonra kontrol edilir
    ("SOMPO", "Sompo Sigorta"),
    ("HEPIYI", "Hepiyi Sigorta"),
    ("AXA", "AXA Sigorta"),
    ("HDI", "HDI Sigorta"),
    ("QUICK", "Quick Sigorta"),
    ("ERGO", "Ergo Sigorta"),
]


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
    Koru, Türkiye Sigorta, DASK, AXA, Sompo, Ray, Hepiyi, Allianz, HDI vb.
    tüm poliçe, teklif ve tahsilat makbuzu formatlarıyla uyumludur.
    """
    text = _decode_shifted_cid_text(text or "")
    norm = clean_tr(text)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    norm_lines = [clean_tr(line) for line in lines]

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
        'currency': 'TRY',
        'notes': ''
    }

    # ─── 1. Sigorta Şirketi Tespiti ───
    _extract_insurance_company(kv, norm, norm_lines, data)

    # ─── 2. Poliçe Türü / Branş Tespiti ───
    _detect_policy_type(kv, norm, norm_lines, data)

    # ─── 3. Müşteri Adı Soyadı ───
    _extract_customer_name(kv, text, norm, data)

    # ─── 4. TC Kimlik / VKN ───
    _extract_tc_no(kv, text, norm, norm_lines, data)

    # ─── 5. Telefon ───
    _extract_phone(kv, text, lines, norm_lines, data)

    # ─── 6. Araç Plakası ───
    _extract_plate(kv, norm, data)

    # ─── 7. Ruhsat / Belge Seri No ───
    _extract_ruhsat(kv, norm, data)

    # ─── 8. Şasi No & Motor No ───
    _extract_chassis_engine(kv, text, norm, data)

    # ─── 9. Araç Bilgisi (Marka / Tip / Model) ───
    _extract_vehicle_info(kv, text, norm, data)

    # ─── 10. Poliçe Numarası & Başlık Tablo Tarihleri ───
    _extract_policy_no(kv, text, norm, lines, norm_lines, data)

    # ─── 11. Tarihler (Vade Başlangıç/Tanzim & Bitiş) ───
    _extract_dates(kv, text, norm, data)

    # ─── 12. Prim Tutarı ───
    _extract_premium(kv, norm, norm_lines, data)

    # ─── 13. Acente Adı ───
    _extract_agency(kv, text, data)

    # Poliçe türü fallback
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

def _extract_insurance_company(kv, norm, norm_lines, data):
    """Önce açık 'Sigorta Şirketi' alanını ve başlığı kontrol eder, 'Önceki Şirket' satırlarını dışlar."""
    raw_comp = clean_tr(_kv_get(kv, "SIGORTA SIRKETI UNVANI", "SIGORTA SIRKETI"))
    if raw_comp:
        for key, name in _KNOWN_COMPANIES:
            if key in raw_comp:
                data['insurance_company'] = name
                return

    # İlk 30 satırda (Önceki/Eski şirket satırları hariç) ara
    top_lines = [nl for nl in norm_lines[:35] if not ("ONCEKI" in nl or "ESKI" in nl)]
    top_block = "\n".join(top_lines)
    for key, name in _KNOWN_COMPANIES:
        if key in top_block:
            data['insurance_company'] = name
            return

    # Tam metinden 'Önceki/Eski Şirket' satırlarını çıkararak ara
    filtered_norm = "\n".join(
        nl for nl in norm_lines if not ("ONCEKI SIRKET" in nl or "ESKI SIGORTA" in nl or "ONCEKI SIG" in nl)
    )
    for key, name in _KNOWN_COMPANIES:
        if key in filtered_norm:
            data['insurance_company'] = name
            return


def _detect_policy_type(kv, norm, norm_lines, data):
    """
    Poliçe türünü önce başlık/ürün adı satırlarından, bulunamazsa gövde metninden tespit eder.
    Çok sayfalı Kasko/Trafik klozlarındaki 'seyahat eden', 'DASK ADR KOD', 'ferdi kaza' gibi
    ifadelerin yanlış pozitif üretmesini önler.
    """
    strict_title_rules = [
        (["ZORUNLU DEPREM", "DASK POLICE", "DOGAL AFET SIGORTALARI KURUMU", "TCIP", "DEPREM SIGORTASI"], "DASK (Deprem)"),
        (["SEYAHAT SAGLIK", "YURTDISI SAGLIK", "YURT DISI SAGLIK", "SEYAHAT SIGORTA", "SEYAHAT POLICESI"], "Seyahat Sağlık"),
        (["TAMAMLAYICI SAGLIK", "TSS POLICESI", "TSS SIGORTA", "TSS"], "Tamamlayıcı Sağlık"),
        (["OZEL SAGLIK", "SAGLIK SIGORTASI", "SAGLIK SIGORTA", "GRUP SAGLIK", "SAGLIK POLICESI"], "Özel Sağlık"),
        (["GENISLETILMIS FULL KASKO", "GENISLETILMIS KASKO", "FULL KASKO", "MINI KASKO", "DAR KASKO", "KASKO SIGORTA", "KASKO"], "Kasko"),
        (["ZORUNLU MALI SORUMLULUK", "KARAYOLLARI MOTORLU", "KARAYOLLARI TRAFIK", "TRAFIK SIGORTASI",
          "TRAFIK SIGORTA POLICESI", "TRAFIK POLICESI", "TRF SATIS", "TRAFIK"], "Trafik Sigortası"),
        (["BIREYSEL EMEKLILIK", "BES POLICESI", "EMEKLILIK SOZLESMESI", "BES"], "BES (Bireysel Emeklilik)"),
        (["EVIM POLICESI", "EVIM SIGORTASI", "KONUT SIGORTASI", "KONUT PAKET",
          "YUVAM SIGORTASI", "MESKEN SIGORTASI", "KONUT POLICESI", "KONUT"], "Konut Sigortası"),
        (["NAKLIYAT SIGORTASI", "EMTIA SIGORTASI", "EMTIA NAKLIYAT", "TASIYICI SORUMLULUK",
          "NAKLIYAT POLICESI", "NAKLIYAT", "EMTIA", "CMR"], "Nakliyat Sigortası"),
        (["ISYERI SIGORTASI", "ISYERI PAKET", "KOBI POLICESI", "KOBI SIGORTASI",
          "ISLETME SIGORTASI", "TICARI SIGORTASI", "ISYERI"], "İşyeri Sigortası"),
        (["FERDI KAZA", "FERDI KAZA SIGORTASI", "KOLTUK FERDI KAZA"], "Ferdi Kaza"),
    ]

    def _match_rules(rules, text_block):
        for keywords, policy_type in rules:
            for kw in keywords:
                if len(kw) <= 5 and " " not in kw:
                    if re.search(rf'\b{re.escape(kw)}\b', text_block):
                        return policy_type
                elif kw in text_block:
                    return policy_type
        return None

    # Aşama 1: Ürün Adı + Belge Başlık satırları (ADRES / KLOZ / DASK ADR KOD hariç)
    title_candidates = []
    urun_adi = clean_tr(_kv_get(kv, "URUN ADI"))
    if urun_adi:
        title_candidates.append(urun_adi)
    for nl in norm_lines[:10]:
        if "ADRES" not in nl and "DASK ADR" not in nl and "KLOZ" not in nl:
            title_candidates.append(nl)
    for nl in norm_lines:
        if "ADRES" in nl or "DASK ADR" in nl or "KLOZ" in nl:
            continue
        if any(tag in nl for tag in ("POLICESI", "TEKLIFI", "ANA POLICE", "SATIS IPTAL", "URUN ADI")):
            if nl not in title_candidates:
                title_candidates.append(nl)
    found = _match_rules(strict_title_rules, "\n".join(title_candidates))
    if found:
        data['policy_type'] = found
        return

    # Aşama 2: İlk 25 satır (adres satırları hariç)
    top_candidates = [nl for nl in norm_lines[:25] if "ADRES" not in nl and "DASK ADR" not in nl]
    found = _match_rules(strict_title_rules, "\n".join(top_candidates))
    if found:
        data['policy_type'] = found
        return

    # Aşama 3: Tüm gövde (yalnızca başlıkta hiçbir şey çıkmadıysa)
    body_rules = [
        (["ZORUNLU DEPREM", "DASK POLICE", "DOGAL AFET SIGORTALARI KURUMU"], "DASK (Deprem)"),
        (["SEYAHAT SAGLIK", "YURTDISI SAGLIK", "YURT DISI SAGLIK", "SEYAHAT SIGORTASI", "SEYAHAT POLICESI"], "Seyahat Sağlık"),
        (["TAMAMLAYICI SAGLIK", "TSS POLICESI", "TSS SIGORTA"], "Tamamlayıcı Sağlık"),
        (["OZEL SAGLIK", "GRUP SAGLIK"], "Özel Sağlık"),
        (["GENISLETILMIS KASKO", "FULL KASKO", "KASKO SIGORTA", "KASKO"], "Kasko"),
        (["ZORUNLU MALI SORUMLULUK", "KARAYOLLARI MOTORLU", "TRAFIK SIGORTASI", "TRAFIK SIGORTA"], "Trafik Sigortası"),
        (["BIREYSEL EMEKLILIK", "EMEKLILIK SOZLESMESI"], "BES (Bireysel Emeklilik)"),
        (["EVIM POLICESI", "KONUT SIGORTASI", "KONUT PAKET", "MESKEN SIGORTASI"], "Konut Sigortası"),
        (["NAKLIYAT SIGORTASI", "EMTIA SIGORTASI", "CMR"], "Nakliyat Sigortası"),
        (["ISYERI SIGORTASI", "ISYERI PAKET", "KOBI POLICESI"], "İşyeri Sigortası"),
        (["FERDI KAZA SIGORTASI"], "Ferdi Kaza"),
    ]
    found = _match_rules(body_rules, norm)
    if found:
        data['policy_type'] = found


_NON_CUSTOMER_COMPANY_WORDS = (
    "SIGORTA", "ARACILIK", "BROKERLIK", "HIZMETLERI", "LTD", "STI", "A.S", "ANONIM",
    "BEYLIK", "SIGORTAM.NET", "TAHKIM", "TURKIYE SIGORTA", "SOMPO", "AXA", "HEPIYI",
    "KORU SIGORTA", "RAY SIGORTA", "ALLIANZ", "ANADOLU", "NEOVA", "QUICK", "ZURICH",
)


def _clean_candidate_name(raw_name: str) -> str:
    """Müşteri adı adayını temizler; şirket/acente adı veya adres/cümle kırıntılarını eler."""
    if not raw_name or ',' in raw_name or ';' in raw_name:
        return ""
    cleaned = re.sub(
        r'\b(T\.?C\.?|TCKN|VKN|KIMLIK|KİMLİK|ADRESI?|TEL|GSM|NO|UNVANI?|ÜNVANI?|'
        r'BILGILERI|BİLGİLERİ|VERGI|VERGİ|TELEFON|CEP|PLAKA|POLICE|PRIM|TARIHI|SIFATI|SABIT|E-POSTA)\b.*',
        '', raw_name, flags=re.IGNORECASE
    ).strip()
    cleaned_norm = clean_tr(cleaned)
    if not cleaned or any(w in cleaned_norm for w in _NON_CUSTOMER_COMPANY_WORDS):
        return ""
    if re.search(r'\b(MAH\.?|SOK\.?|SK\.?|CAD\.?|CD\.?|APT\.?|BLOK|DAIRE|DR\s+\d)\b', cleaned_norm):
        return ""
    if any(w in cleaned_norm for w in ("DAYANARAK", "DETAYLARI", "BELIRTILEN", "FARKLI OLAN", "KAPSAMINDA", "TEKNIK PERSONEL")):
        return ""
    # Her kelimede en az 1 harf bulunmalı (rakam veya yalnız '*' olmasın; 'M***T' kabul!)
    parts = []
    for w in cleaned.split():
        if any(c.isdigit() for c in w):
            continue
        if any(c.isalpha() for c in w) and (len(w) >= 2 or '*' in w):
            parts.append(w)
    if len(parts) > 5:
        return ""
    if len(parts) >= 2:
        return title_case_tr(" ".join(parts))
    if len(parts) == 1 and len(parts[0]) >= 3 and any(c.isalpha() for c in parts[0]):
        return title_case_tr(parts[0])
    return ""


def _extract_customer_name(kv, text, norm, data):
    """Müşteri adını KV sözlüğü ve regex ile çıkarır; acente adını müşteri adı sanmaz."""
    for key in (
        "SIGORTALI ADI SOYADI / UNVANI",
        "SIGORTALI ADI SOYADI/UNVANI",
        "SIGORTALI AD SOYAD / UNVAN",
        "SIGORTALININ ADI SOYADI",
        "SIGORTALI ADI SOYADI",
        "ADI SOYADI / UNVANI",
        "ADI SOYADI/UNVANI",
        "AD SOYAD / UNVAN",
        "ADI SOYADI",
        "SIGORTA ETTIRENIN ADI-SOYADI",
        "SIGORTA ETTIRENIN ADI SOYADI",
        "SIGORTA ETTIREN ADI SOYADI/UNVANI",
        "SIGORTA ETTIREN ADI SOYADI VE IMZASI",
        "SIGORTA ETTIREN / SIGORTALI",
        "SIGORTA ETTIREN",
        "SIGORTALI",
    ):
        cand = _clean_candidate_name(_kv_get(kv, key))
        if cand:
            data['customer_name'] = cand
            return

    name_patterns = [
        r'(?:S[İI]GORTALININ\s+AD[IÎ]\s*SOYAD[IÎ]|S[İI]GORTALI\s*AD[IÎ]\s*SOYAD[IÎ](?:\s*/\s*[ÜU]NVAN[IÎ])?)\s*[:.]?\s*\n?\s*([^\n\r]{3,55})',
        r'(?:AD[IÎ]\s*SOYAD[IÎ](?:\s*/\s*[ÜU]NVAN[IÎ])?)\s*[:.]?\s*\n?\s*([^\n\r]{3,55})',
        r'(?:S[İI]GORTA\s*ETT[İI]REN(?:[İI]N\s*AD[IÎ][-\s]*SOYAD[IÎ])?)\s*[:.]?\s*\n?\s*([^\n\r]{3,55})',
    ]
    for pat in name_patterns:
        for m in re.finditer(pat, text, re.IGNORECASE):
            cand = _clean_candidate_name(m.group(1).strip())
            if cand:
                data['customer_name'] = cand
                return


def _extract_tc_no(kv, text, norm, norm_lines, data):
    """TC Kimlik No veya VKN çıkarır; acente/şirket vergi nosu ve Müşteri No'yu hariç tutar."""
    for key in (
        "TCKN/VKN/YKN",
        "TCKN / VKN",
        "T.C. KIMLIK NO / VERGI NO",
        "T.C. KIMLIK NO",
        "TC KIMLIK NO",
        "TC KIMLIK NUMARASI",
        "KIMLIK NUMARASI",
        "KIMLIK NO",
        "TCKN",
    ):
        raw_tc = _kv_get(kv, key)
        if raw_tc:
            # Sağ sütun veya '/' sonrasını temizle
            left_part = raw_tc.split('/')[0].strip()
            tc_clean = re.sub(r'[^\d*]', '', left_part)
            if 4 <= len(tc_clean) <= 11 and any(c.isdigit() for c in tc_clean):
                data['tc_no'] = tc_clean
                return

    # Regex fallback — şirket vergi levhası/büyük mükellefler satırlarını dışla
    safe_text = "\n".join(
        line for line, nl in zip(text.splitlines(), norm_lines[:len(text.splitlines())])
        if not any(w in nl for w in ("BUYUK MUKELLEF", "VERGI LEVHASI", "ERENKOY", "TICARET SICIL", "V.D."))
    ) if len(norm_lines) == len([l for l in text.splitlines() if l.strip()]) else text

    tc_patterns = [
        r'(?:T\.?C\.?\s*K[İI]ML[İI]K\s*(?:NO|NUMARASI)|TCKN\s*/\s*VKN(?:\s*/\s*YKN)?|K[İI]ML[İI]K\s*(?:NO|NUMARASI))\s*[:.]?\s*([0-9*\s]{4,20})',
    ]
    for pat in tc_patterns:
        m = re.search(pat, safe_text, re.IGNORECASE)
        if m:
            tc_clean = re.sub(r'[^\d*]', '', m.group(1))
            if 4 <= len(tc_clean) <= 11 and any(c.isdigit() for c in tc_clean):
                data['tc_no'] = tc_clean
                return


def _is_valid_customer_phone(phone_raw: str) -> bool:
    """Acente sabit hattı / çağrı merkezi numaralarını müşteri telefonundan ayırt eder."""
    if not phone_raw:
        return False
    compact = re.sub(r'[^\d*]', '', phone_raw)
    if len(compact) < 9:
        return False
    # Çağrı merkezleri & İstanbul sabit acente/tahkim hatlarını eleyelim (0850, 444, 212853..., 216651...)
    digits_only = re.sub(r'\D', '', compact)
    if compact.startswith(('0850', '850', '444')):
        return False
    if digits_only.startswith(('212853', '0212853', '0212334', '212334', '0212252', '0216651', '216651')):
        return False
    return True


def _extract_phone(kv, text, lines, norm_lines, data):
    """Müşteri cep telefonunu önceliklendirir (maskeli '(533)*******02', '555****42' dahil)."""
    for key in ("CEP TELEFONU", "CEP TEL", "GSM", "TELEFON", "TEL"):
        raw_phone = _kv_get(kv, key)
        if raw_phone:
            cand = re.sub(r'[^\d*\s\-\+\(\)]', '', raw_phone).strip()
            if _is_valid_customer_phone(cand):
                data['phone'] = cand
                return

    # Satır bazlı arama (Acente / Hasar / Tahkim / Bölge satırlarını hariç tut)
    for line, nl in zip(lines, norm_lines):
        if any(w in nl for w in ("ACENTE", "HASAR", "TAHKIM", "BOLGE", "FAX", "FAKS", "CAGRI", "ILETISIM HATTI")):
            continue
        m = re.search(r'(?:CEP\s*TELEFONU|CEP\s*TEL|GSM)\s*[:.]?\s*([0-9*\(\)\s\-+]{9,22})', line, re.IGNORECASE)
        if m:
            cand = m.group(1).strip()
            if _is_valid_customer_phone(cand):
                data['phone'] = cand
                return

    for pat in (
        r'\b(0\s*5\d{2}\s*\d{3}\s*\d{2}\s*\d{2})\b',
        r'\b(\+90\s*5\d{2}\s*\d{3}\s*\d{2}\s*\d{2})\b',
    ):
        m = re.search(pat, text)
        if m:
            cand = re.sub(r'[^\d\s+]', '', m.group(1)).strip()
            if _is_valid_customer_phone(cand):
                data['phone'] = cand
                return


def _extract_plate(kv, norm, data):
    """Araç plakasını çıkarır."""
    raw_plate = _kv_get(kv, "PLAKA NO (TRAFIK)", "PLAKA NO", "PLAKA")
    if raw_plate:
        formatted = format_plate(raw_plate)
        if formatted:
            data['plate_no'] = formatted
            return

    plate_patterns = [
        r'(?:PLAKA\s*NO(?:\s*\(TRAFIK\))?|PLAKA)\s*[:.]?\s*([0-8]?\d{2}\s*[A-Z]{1,3}\s*\d{2,5})',
        r'\b(0[1-9]|[1-7][0-9]|8[01])\s*([A-Z]{1,3})\s*(\d{2,4})\b',
    ]
    for pat in plate_patterns:
        m = re.search(pat, norm)
        if m:
            raw_p = f"{m.group(1)}{m.group(2)}{m.group(3)}" if m.lastindex >= 3 else m.group(1)
            formatted = format_plate(raw_p)
            if formatted:
                data['plate_no'] = formatted
                return


def _extract_ruhsat(kv, norm, data):
    """Ruhsat / Belge Seri / Asbıs No çıkarır — Ek Belge / Tramer Belge No hariç."""
    raw_ruhsat = _kv_get(kv, "RUHSAT BELGE/ASBIS NO", "BELGE SERI NO", "TESCIL SERI NO",
                         "ASBIS NO", "RUHSAT NO", "BELGE NO")
    if raw_ruhsat:
        cleaned = re.sub(
            r'\b(SASI|MOTOR|MARKA|TIP|MODEL|PLAKA|KOLTUK|TESCIL|ARAC|YOLCU|RENGI|TARIFE)\b.*',
            '', clean_tr(raw_ruhsat), flags=re.IGNORECASE
        ).strip()
        if (
            len(cleaned) >= 4
            and ':' not in cleaned
            and not any(w in cleaned for w in ("TARIHI", "SURESI", "YENI"))
            and re.fullmatch(r'[A-Z0-9\s\-]{4,18}', cleaned)
        ):
            data['ruhsat_no'] = cleaned
            return

    ruhsat_m = re.search(
        r'(?:RUHSAT\s*BELGE\s*/\s*ASBIS\s*NO|BELGE\s*SERI\s*NO|ASBIS\s*NO|TESCIL\s*SERI\s*NO|RUHSAT\s*NO)\s*[:.]?\s*([A-Z0-9\s]{4,18})',
        norm
    )
    if ruhsat_m:
        val = re.sub(r'\b(SASI|MOTOR|MARKA|TIP|MODEL|YOLCU|RENGI|TARIFE)\b.*', '', ruhsat_m.group(1).strip()).strip()
        if len(val) >= 4 and not any(w in val for w in ("TARIHI", "SURESI")):
            data['ruhsat_no'] = val


def _extract_chassis_engine(kv, text, norm, data):
    """Şasi No ve Motor No çıkarır (maskesiz geçerli değerleri alır)."""
    raw_chassis = _kv_get(kv, "SASI NUMARASI", "SASI NO", "VIN")
    if raw_chassis and '*' not in raw_chassis:
        chassis_clean = re.sub(r'[^A-HJ-NPR-Z0-9]', '', raw_chassis.upper())
        if len(chassis_clean) == 17:
            data['chassis_no'] = chassis_clean
    if not data['chassis_no']:
        chassis_m = (
            re.search(r'(?:[SŞ]AS[İI]\s*(?:NO|NUMARASI)|VIN)\s*[:.]?\s*([A-HJ-NPR-Z0-9]{17})', text, re.IGNORECASE)
            or re.search(r'(?:SASI\s*(?:NO|NUMARASI)|VIN)\s*[:.]?\s*([A-HJ-NPR-Z0-9]{17})', norm)
        )
        if chassis_m:
            data['chassis_no'] = chassis_m.group(1).strip().upper()

    raw_engine = _kv_get(kv, "MOTOR NUMARASI", "MOTOR NO")
    if raw_engine and '*' not in raw_engine:
        engine_clean = re.sub(r'[^A-Z0-9]', '', raw_engine.upper())
        if 6 <= len(engine_clean) <= 20:
            data['engine_no'] = engine_clean
    if not data['engine_no']:
        engine_m = (
            re.search(r'(?:MOTOR\s*(?:NO|NUMARASI))\s*[:.]?\s*([A-Z0-9]{6,20})', text, re.IGNORECASE)
            or re.search(r'(?:MOTOR\s*(?:NO|NUMARASI))\s*[:.]?\s*([A-Z0-9]{6,20})', norm)
        )
        if engine_m:
            data['engine_no'] = engine_m.group(1).strip().upper()


def _extract_vehicle_info(kv, text, norm, data):
    """Araç Marka / Tip / Model bilgisini çıkarır."""
    v_parts = []

    def _clean_v(val, stops):
        c = val.strip()
        for sw in stops:
            idx = clean_tr(c).find(sw)
            if idx > 0:
                c = c[:idx].strip()
        if re.fullmatch(r'[*.\-/\s]+', c or ''):
            return ""
        return c

    raw_marka_tip = _kv_get(kv, "MARKA / TIP")
    if raw_marka_tip:
        cv = _clean_v(raw_marka_tip, ['MODEL', 'SASI', 'MOTOR', 'TESCIL', 'KOLTUK', 'ALT', 'BELGE'])
        if cv:
            v_parts.append(cv)
    else:
        raw_marka = _kv_get(kv, "ARAC MARKASI", "EGM MARKA", "MARKASI", "MARKA")
        if raw_marka:
            cv = _clean_v(raw_marka, ['TIP', 'TIPI', 'MODEL', 'SASI', 'MOTOR', 'TESCIL', 'KOLTUK', 'KODU'])
            if cv:
                v_parts.append(cv)

        raw_tip = _kv_get(kv, "ARAC TIPI", "MARKA TIPI", "TIPI", "TIP")
        if raw_tip:
            cv = _clean_v(raw_tip, ['MODEL', 'SASI', 'MOTOR', 'TESCIL', 'KOLTUK', 'ALT', 'HASARSIZLIK', 'GECIKME', 'PUL'])
            if cv:
                # Tip zaten marka içeriyorsa tekrarını önle (ör. 'MOTORSIKLET' + 'HONDA SH125i' ama 'EGM MARKA' HONDA ise)
                if v_parts and clean_tr(cv).startswith(clean_tr(v_parts[0])):
                    v_parts = [cv]
                elif len(cv) >= 2:
                    v_parts.append(cv)

    raw_model = _kv_get(kv, "MODEL YILI", "ARAC MODELI", "MODEL BILGISI", "MODELI", "MODEL")
    if raw_model:
        ym = re.search(r'(\d{4})', raw_model)
        if ym:
            v_parts.append(f"({ym.group(1)})")
    elif not any('(' in p for p in v_parts):
        mm = re.search(r'(?:MODEL\s*(?:YILI|BILGISI)|ARAC\s*MODELI|MODELI?)\s*[:.]?\s*(?:\*{0,4}|(\d{4}))\b', norm)
        if mm and mm.group(1):
            v_parts.append(f"({mm.group(1)})")

    if v_parts:
        data['vehicle_info'] = " ".join(v_parts)


_TABLE_COL_PATTERN = re.compile(
    r'SIGORTA\s+BASLANGIC\s*[-–]\s*BITIS\s+TARIHI|'
    r'BASLANGIC\s+TARIHI|BASLAMA\s+TARIHI|BITIS\s+TARIHI|TANZIM\s+TARIHI|'
    r'YENILEME\s+NO|EK\s+BELGE\s+NO|POLICE\s+NO|MUSTERI\s+NO|ACENTE\s+NO|'
    r'ZEYIL\s+NO|EK\s+NO|BRANS|SURE\s*\(GUN\)|SURE|GUN'
)


def _extract_from_header_table(lines, norm_lines, data):
    """
    Üst özet tablo satırlarından ('Müşteri No | Acente No | Poliçe No | ... | Başlangıç | Bitiş')
    sütun sırasına göre Poliçe No ve Tarihleri çıkarır.
    """
    for i, nl in enumerate(norm_lines):
        if "POLICE NO" in nl and not ("ONCEKI" in nl or "ESKI" in nl):
            cols = _TABLE_COL_PATTERN.findall(nl)
            if len(cols) >= 3 and i + 1 < len(lines):
                val_line = lines[i + 1].strip()
                if not val_line:
                    continue
                pol_idx = next((idx for idx, c in enumerate(cols) if c == "POLICE NO"), -1)
                if pol_idx >= 0:
                    # Tarih kısmından önceki veya satırdaki tarih olmayan tokenları al
                    # Önce satırdaki tüm tarihleri çıkar
                    dates_in_row = re.findall(r'(\d{1,2}[./\-]\d{1,2}[./\-]\d{4})', val_line)
                    # Satırda tarih olmayan kolon tokenlarını sırala (başlangıç-bitiş arasındaki '-' hariç)
                    val_no_dates = re.sub(r'\d{1,2}[./\-]\d{1,2}[./\-]\d{4}', ' ', val_line)
                    val_no_dates = re.sub(r'\s+-\s+', ' ', val_no_dates)
                    # Koru tablosundaki '-' tek başına bir sütun değeri ('Yenileme No = -') olabilir!
                    # İlk tarih konumundan önceki sütun sayısını ve tokenları al
                    first_date_m = re.search(r'\d{1,2}[./\-]\d{1,2}[./\-]\d{4}', val_line)
                    prefix_str = val_line[:first_date_m.start()] if first_date_m else val_line
                    prefix_tokens = prefix_str.split()
                    if pol_idx < len(prefix_tokens):
                        raw_pol = prefix_tokens[pol_idx].split('/')[0]
                        pol_clean = re.sub(r'[^\d\-]', '', raw_pol).strip('-')
                        if len(pol_clean) >= 5:
                            data['policy_no'] = pol_clean

                    # Tarihleri başlık sütunlarına göre ata
                    if dates_in_row:
                        has_tanzim = any("TANZIM" in c for c in cols)
                        start_pos = next((idx for idx, c in enumerate(cols) if "BASLANGIC" in c or "BASLAMA" in c), -1)
                        tanzim_pos = next((idx for idx, c in enumerate(cols) if "TANZIM" in c), -1)
                        if len(dates_in_row) >= 3 and has_tanzim and start_pos > tanzim_pos >= 0:
                            # Ör: Tanzim (0), Başlangıç (1), Bitiş (2) -> Vade başlangıç & bitiş
                            data['issue_date'] = parse_turkish_date(dates_in_row[1]) or data['issue_date']
                            data['end_date'] = parse_turkish_date(dates_in_row[2]) or data['end_date']
                        elif len(dates_in_row) >= 2:
                            data['issue_date'] = parse_turkish_date(dates_in_row[0]) or data['issue_date']
                            data['end_date'] = parse_turkish_date(dates_in_row[1]) or data['end_date']
                        elif len(dates_in_row) == 1:
                            data['issue_date'] = parse_turkish_date(dates_in_row[0]) or data['issue_date']
                    if data['policy_no']:
                        return


def _extract_policy_no(kv, text, norm, lines, norm_lines, data):
    """Poliçe numarasını çıkarır — Müşteri No ve Önceki Poliçe No tuzaklarından arındırılmıştır."""
    # 1. Öncelikle tablo başlığı varsa hem poliçe no hem tarihleri net al
    _extract_from_header_table(lines, norm_lines, data)
    if data['policy_no']:
        return

    # 2. KV sözlüğü (DASK Poliçe No ve Poliçe / Yenileme No öncelikli)
    raw_pol = _kv_get(
        kv,
        "DASK POLICE NO",
        "POLICE / YENILEME NO",
        "POLICE NO / TECDIT NO",
        "POLICE NO / YENILEME NO",
        "POLICE NUMARASI",
        "POLICE NO",
        "SIGORTA SIRKETI POLICE NO",
        "SBM POLICE NUMARASI",
        "SBM POLICE NO",
    )
    if raw_pol:
        pol_part = raw_pol.split('/')[0].strip()
        pol_clean = re.sub(r'[^\d\-]', '', pol_part).strip('-')
        if len(pol_clean) >= 5:
            data['policy_no'] = pol_clean
            return

    # 3. Satır bazlı regex ('Önceki' / 'Eski' satırlarını dışlar)
    for line, nl in zip(lines, norm_lines):
        if "ONCEKI" in nl or "ESKI" in nl:
            continue
        m = re.search(
            r'(?:DASK\s*POLICE\s*NO|POLICE\s*/\s*YENILEME\s*NO|POLICE\s*NUMARASI|POLICE\s*NO)\s*[:.]*\s*([0-9/\-]{5,25})',
            nl
        )
        if m:
            pol_raw = m.group(1).split('/')[0].strip()
            pol_clean = re.sub(r'[^\d\-]', '', pol_raw).strip('-')
            if len(pol_clean) >= 5:
                data['policy_no'] = pol_clean
                return


def _extract_dates(kv, text, norm, data):
    """Vade başlangıç/tanzim ve vade bitiş tarihlerini çıkarır."""
    raw_yururluk = _kv_get(kv, "YURURLUK TARIHI", "SIGORTA BASLANGIC-BITIS TARIHI",
                           "SIGORTA BASLANGIC - BITIS TARIHI", "BASLANGIC - BITIS TARIHI")
    if raw_yururluk:
        date_matches = re.findall(r'(\d{1,2}[./\-]\d{1,2}[./\-]\d{4})', raw_yururluk)
        if len(date_matches) >= 2:
            data['issue_date'] = parse_turkish_date(date_matches[0]) or data['issue_date']
            data['end_date'] = parse_turkish_date(date_matches[1]) or data['end_date']
        elif len(date_matches) == 1:
            data['issue_date'] = parse_turkish_date(date_matches[0]) or data['issue_date']

    if not data['issue_date']:
        # Vade başlangıcı öncelikli; yoksa tanzim / tahsilat tarihi
        raw_start = _kv_get(
            kv,
            "BASLANGIC TARIHI",
            "BASLAMA TARIHI",
            "VADE BASLANGIC",
            "TANZIM TARIHI",
            "DUZENLEME TARIHI - SAATI",
            "DUZENLEME TARIHI VE SAATI",
            "DUZENLEME TARIHI",
            "TAHSILAT TARIHI",
            "ISLEM TARIHI",
        )
        if raw_start:
            data['issue_date'] = parse_turkish_date(raw_start) or data['issue_date']

    if not data['issue_date']:
        for pat in (
            r'(?:BASLANGIC\s*TARIHI|BASLAMA\s*TARIHI|YURURLUK\s*TARIHI)\s*[:.]?\s*(\d{1,2}[./\-]\d{1,2}[./\-]\d{4})',
            r'(?:TANZIM\s*TARIHI|DUZENLEME\s*TARIHI|TAHSILAT\s*TARIHI|ISLEM\s*TARIHI)\s*[:.]?\s*(\d{1,2}[./\-]\d{1,2}[./\-]\d{4})',
        ):
            m = re.search(pat, norm)
            if m:
                parsed_d = parse_turkish_date(m.group(1))
                if parsed_d:
                    data['issue_date'] = parsed_d
                    break

    if not data['end_date']:
        raw_bitis = _kv_get(kv, "BITIS TARIHI", "VADE BITIS")
        if raw_bitis:
            data['end_date'] = parse_turkish_date(raw_bitis) or data['end_date']

    if not data['end_date']:
        range_m = re.search(
            r'(?:BASLANGIC\s*[-–]\s*BITIS\s*TARIHI)\s*[:.]?\s*(\d{1,2}[./\-]\d{1,2}[./\-]\d{4})\s*[-–]\s*(\d{1,2}[./\-]\d{1,2}[./\-]\d{4})',
            norm
        )
        if range_m:
            data['issue_date'] = parse_turkish_date(range_m.group(1)) or data['issue_date']
            data['end_date'] = parse_turkish_date(range_m.group(2)) or data['end_date']

    if not data['end_date']:
        for pat in (
            r'(?:BITIS\s*TARIHI|VADE\s*BITIS|SONA\s*ERME)\s*[:.]?\s*(\d{1,2}[./\-]\d{1,2}[./\-]\d{4})',
            r'(\d{1,2}[./\-]\d{1,2}[./\-]\d{4})\s*GUNU\s*SAAT\s*12:00\s*(?:DA|DE)\s*SONA\s*ERER',
        ):
            m = re.search(pat, norm)
            if m:
                parsed_d = parse_turkish_date(m.group(1))
                if parsed_d:
                    data['end_date'] = parsed_d
                    break

    # Bitiş tarihi belgede yoksa başlangıç tarihine +1 yıl ekle (makbuz vb.)
    if not data['end_date'] and data['issue_date']:
        try:
            id_date = datetime.strptime(data['issue_date'], "%Y-%m-%d")
            data['end_date'] = (id_date.replace(year=id_date.year + 1)).strftime("%Y-%m-%d")
        except Exception:
            pass


def _detect_currency_token(raw_str: str) -> str:
    """Metin parçasında döviz cinsi (EUR/USD/GBP) varsa döner, yoksa TRY."""
    up = (raw_str or "").upper()
    if "EUR" in up or "€" in up:
        return "EUR"
    if "USD" in up or "$" in up:
        return "USD"
    if "GBP" in up or "£" in up:
        return "GBP"
    return "TRY"


def _extract_premium(kv, norm, norm_lines, data):
    """
    Prim tutarını ve varsa döviz cinsini çıkarır.
    Öncelik sırası: Ödenecek Tutar > Toplam Brüt Prim > Brüt Prim > Poliçe Primi > Prim Tutarı > Toplam Prim > Net Prim
    """
    premium_keys = (
        "TOPLAM ODENECEK PRIM",
        "ODENECEK PRIM",
        "ODENECEK TUTAR",
        "TAHSIL EDILEN TUTAR",
        "TOPLAM BRUT PRIM",
        "BRUT PRIM",
        "POLICE PRIMI",
        "PRIM TUTARI",
        "TOPLAM PRIM",
        "TOPLAM NET PRIM",
        "NET PRIM",
    )
    for key in premium_keys:
        raw_val = _kv_get(kv, key)
        if raw_val:
            p_val = parse_turkish_currency(raw_val)
            if p_val > 0:
                data['premium'] = p_val
                data['currency'] = _detect_currency_token(raw_val)
                return

    premium_patterns = [
        r'(?:TOPLAM\s*ODENECEK\s*PRIM|ODENECEK\s*PRIM)\s*[:.]?\s*([0-9.,]+(?:\.-|,-)?\s*(?:TL|₺|EUR|€|USD|\$|GBP|£)?)',
        r'(?:ODENECEK\s*TUTAR|TAHSIL\s*EDILEN\s*TUTAR)\s*[:.]?\s*([0-9.,]+(?:\.-|,-)?\s*(?:TL|₺|EUR|€|USD|\$|GBP|£)?)',
        r'(?:TOPLAM\s*BRUT\s*PRIM|BRUT\s*PRIM)\s*[:.]?\s*([0-9.,]+(?:\.-|,-)?\s*(?:TL|₺|EUR|€|USD|\$|GBP|£)?)',
        r'(?:POLICE\s*PRIMI|PRIM\s*TUTARI)\s*[:.]?\s*([0-9.,]+(?:\.-|,-)?\s*(?:TL|₺|EUR|€|USD|\$|GBP|£)?)',
        r'(?:TOPLAM\s*PRIM)\s*[:.]?\s*([0-9.,]+(?:\.-|,-)?\s*(?:TL|₺|EUR|€|USD|\$|GBP|£)?)',
        r'(?:TOPLAM\s*NET\s*PRIM|NET\s*PRIM)\s*[:.]?\s*([0-9.,]+(?:\.-|,-)?\s*(?:TL|₺|EUR|€|USD|\$|GBP|£)?)',
    ]
    for pat in premium_patterns:
        for nl in norm_lines:
            m = re.search(pat, nl)
            if m:
                raw_match = m.group(1)
                p_val = parse_turkish_currency(raw_match)
                if p_val > 0:
                    data['premium'] = p_val
                    data['currency'] = _detect_currency_token(raw_match)
                    return


def _extract_agency(kv, text, data):
    """Acente adını çıkarır."""
    raw_agency = _kv_get(
        kv,
        "SIGORTA ARACISI UNVANI",
        "ACENTE ADI / UNVANI",
        "ACENTE ADI/UNVANI",
        "ACENTE AD/UNVAN",
        "ACENTE UNVANI",
        "ACENTE ADI",
        "ADI VE UNVANI",
        "ACENTE",
    )
    if raw_agency:
        clean_ag = re.sub(r'\b(LEVHA|ADRES|TEL|NO|TELEFON)\b.*', '', raw_agency, flags=re.IGNORECASE).strip()
        if len(clean_ag) >= 3:
            data['agency_name'] = title_case_tr(clean_ag)
            return

    agency_m = re.search(
        r'(?:S[İI]GORTA\s*ARACISI\s*[ÜU]NVANI|ACENTE\s*AD[IÎ]?\s*/\s*[ÜU]NVAN[IÎ]?|'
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

    policy_type = data.get('policy_type', '')

    if policy_type in ('DASK (Deprem)', 'Konut Sigortası'):
        raw_adres = _kv_get(kv, "ADRES", "ADRESI", "ILETISIM ADRESI")
        if raw_adres:
            notes_list.append(f"Adres: {raw_adres[:80]}")
        uavt = _kv_get(kv, "ADRES KODU", "UAVT KODU", "UAVT")
        if uavt:
            notes_list.append(f"UAVT: {uavt}")
        yapi = _kv_get(kv, "BINA YAPI TARZI", "YAPI TARZI")
        if yapi:
            notes_list.append(f"Yapı Tarzı: {yapi}")
        bina_yil = _kv_get(kv, "BINA INSAAT YILI", "BINA INSA YILI")
        if bina_yil:
            notes_list.append(f"İnşaat Yılı: {bina_yil}")

    elif policy_type in ('Tamamlayıcı Sağlık', 'Özel Sağlık', 'Seyahat Sağlık'):
        dogum = _kv_get(kv, "DOGUM TARIHI")
        if dogum:
            notes_list.append(f"Doğum Tarihi: {dogum}")
        cinsiyet = _kv_get(kv, "CINSIYET")
        if cinsiyet:
            notes_list.append(f"Cinsiyet: {cinsiyet}")

    elif policy_type == 'İşyeri Sigortası':
        vd = _kv_get(kv, "VERGI DAIRESI")
        if vd:
            notes_list.append(f"Vergi Dairesi: {vd}")
        faal = _kv_get(kv, "FAALIYET KONUSU")
        if faal:
            notes_list.append(f"Faaliyet: {faal}")
        raw_adres = _kv_get(kv, "ADRES", "ADRESI")
        if raw_adres:
            notes_list.append(f"Adres: {raw_adres[:80]}")

    elif policy_type == 'Nakliyat Sigortası':
        emtia = _kv_get(kv, "EMTIA TANIMI", "EMTIA CINSI")
        if emtia:
            notes_list.append(f"Emtia: {emtia}")
        sevk = _kv_get(kv, "SEVKIYAT")
        if sevk:
            notes_list.append(f"Sevk: {sevk}")

    elif policy_type == 'BES (Bireysel Emeklilik)':
        sozlesme = _kv_get(kv, "SOZLESME NO")
        if sozlesme:
            notes_list.append(f"Sözleşme No: {sozlesme}")
        plan = _kv_get(kv, "PLAN ADI")
        if plan:
            notes_list.append(f"Plan: {plan}")

    data['notes'] = " | ".join(notes_list)
