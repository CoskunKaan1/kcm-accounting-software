import os
import re
import json
import urllib.parse
from utils.formatting import title_case_tr
from utils.logger import get_logger

logger = get_logger(__name__)


def parse_ruhsat_qr(text):
    """
    Türkiye Araç Tescil Belgesi (Ruhsat) QR kod içeriğini analiz edip
    Ad, Soyad, TC No, Plaka, Ruhsat Belge Seri No, Şasi No vb. bilgileri ayıklar.
    """
    if not text:
        return {}

    data = {
        'first_name': '',
        'last_name': '',
        'tc_no': '',
        'plate_no': '',
        'ruhsat_no': '',
        'chassis_no': '',
        'raw_text': text
    }

    # 0. URL / Web Doğrulama Linki Kontrolü
    if 'http://' in text or 'https://' in text or '?' in text:
        try:
            parsed_url = urllib.parse.urlparse(text)
            qs = urllib.parse.parse_qs(parsed_url.query)
            for k, v_list in qs.items():
                v = v_list[0] if v_list else ""
                k_l = k.lower()
                if any(x in k_l for x in ['plaka', 'plate']):
                    data['plate_no'] = v.upper()
                elif any(x in k_l for x in ['tc', 'tckn', 'vkn']):
                    data['tc_no'] = "".join(filter(str.isdigit, v))
                elif any(x in k_l for x in ['seri', 'belge', 'ruhsat']):
                    data['ruhsat_no'] = v.upper()
                elif any(x in k_l for x in ['soyad', 'surname']):
                    data['last_name'] = title_case_tr(v)
                elif any(x in k_l for x in ['ad_soyad', 'adsoyad', 'isim_soyisim', 'sahibi', 'unvan']):
                    parts = v.split()
                    if len(parts) >= 2:
                        data['first_name'] = title_case_tr(" ".join(parts[:-1]))
                        data['last_name'] = title_case_tr(parts[-1])
                    elif len(parts) == 1:
                        data['first_name'] = title_case_tr(parts[0])
                elif any(x in k_l for x in ['ad', 'isim', 'name']):
                    if not data['first_name']:
                        data['first_name'] = title_case_tr(v)
        except ValueError as exc:
            logger.debug("QR URL ayrıştırma hatası: %s", exc)

    # 1. JSON kontrolü
    try:
        j = json.loads(text)
        if isinstance(j, dict):
            for k, v in j.items():
                k_lower = str(k).lower()
                val = str(v).strip()
                if any(x in k_lower for x in ['plaka', 'plate']):
                    data['plate_no'] = val.upper()
                elif any(x in k_lower for x in ['tc', 'tckn', 'vkn', 'vergi']):
                    data['tc_no'] = "".join(filter(str.isdigit, val))
                elif any(x in k_lower for x in ['seri', 'belgeno', 'ruhsatno', 'ruhsat_no', 'belge_no', 'cilt']):
                    data['ruhsat_no'] = val.upper()
                elif any(x in k_lower for x in ['soyad', 'last_name', 'surname']):
                    data['last_name'] = title_case_tr(val)
                elif any(x in k_lower for x in ['ad_soyad', 'adsoyad', 'isim_soyisim', 'unvan', 'ad soyad', 'adi soyadi', 'sahibi', 'tescil sahibi']):
                    parts = val.split()
                    if len(parts) >= 2:
                        data['first_name'] = title_case_tr(" ".join(parts[:-1]))
                        data['last_name'] = title_case_tr(parts[-1])
                    elif len(parts) == 1:
                        data['first_name'] = title_case_tr(parts[0])
                elif any(x in k_lower for x in ['ad', 'isim', 'first_name', 'name']):
                    if not data['first_name']:
                        data['first_name'] = title_case_tr(val)
                elif any(x in k_lower for x in ['sasi', 'şasi', 'vin', 'chassis']):
                    data['chassis_no'] = val.upper()
    except (json.JSONDecodeError, TypeError):
        pass

    # 2. Key-Value (| veya ; veya \n veya & ile ayrılmış)
    text_clean = text.replace('\r', '\n')
    tokens = re.split(r'[|\n;,&]+', text_clean)

    for token in tokens:
        token = token.strip()
        if not token:
            continue
        if ':' in token or '=' in token:
            parts = re.split(r'[:=]', token, maxsplit=1)
            if len(parts) == 2:
                k = parts[0].strip().upper()
                v = parts[1].strip()
                if any(x in k for x in ['PLAKA', 'PLATE']):
                    data['plate_no'] = v.upper()
                elif any(x in k for x in ['TC', 'TCKN', 'VKN']):
                    data['tc_no'] = "".join(filter(str.isdigit, v))
                elif any(x in k for x in ['SERI', 'BELGE', 'RUHSAT', 'SIRA']):
                    if not data['ruhsat_no']:
                        data['ruhsat_no'] = v.upper()
                elif any(x in k for x in ['AD SOYAD', 'ADI SOYADI', 'AD_SOYAD', 'ADSOYAD', 'UNVAN', 'SAHİBİ', 'TESCİL SAHİBİ', 'ARAÇ SAHİBİ', 'MÜŞTERİ']):
                    n_parts = v.split()
                    if len(n_parts) >= 2:
                        data['first_name'] = title_case_tr(" ".join(n_parts[:-1]))
                        data['last_name'] = title_case_tr(n_parts[-1])
                    elif len(n_parts) == 1:
                        data['first_name'] = title_case_tr(n_parts[0])
                elif any(x in k for x in ['SOYAD', 'SOYİSİM', 'SURNAME', 'LAST_NAME']):
                    data['last_name'] = title_case_tr(v)
                elif any(x in k for x in ['AD', 'İSİM', 'ISIM', 'FIRST_NAME', 'NAME']):
                    if not data['first_name']:
                        data['first_name'] = title_case_tr(v)
                elif any(x in k for x in ['SASI', 'ŞASİ', 'VIN']):
                    data['chassis_no'] = v.upper()

    # 3. Regex tabanlı genel çıkarımlar
    if not data['tc_no']:
        tc_match = re.search(r'\b[1-9]\d{10}\b', text)
        if tc_match:
            data['tc_no'] = tc_match.group(0)

    if not data['plate_no']:
        plate_match = re.search(r'\b(0[1-9]|[1-7][0-9]|8[01])\s*([A-Z]{1,3})\s*(\d{2,5})\b', text.upper())
        if plate_match:
            data['plate_no'] = f"{plate_match.group(1)} {plate_match.group(2)} {plate_match.group(3)}"

    if not data['ruhsat_no']:
        ruhsat_match = re.search(r'\b([A-Z]{2})\s*(\d{6})\b', text.upper())
        if ruhsat_match:
            data['ruhsat_no'] = f"{ruhsat_match.group(1)} {ruhsat_match.group(2)}"
        else:
            ruhsat_match2 = re.search(r'\b([A-Z]{2}\d{6})\b', text.upper())
            if ruhsat_match2:
                raw_r = ruhsat_match2.group(1)
                data['ruhsat_no'] = f"{raw_r[:2]} {raw_r[2:]}"

    if not data['chassis_no']:
        sasi_match = re.search(r'\b[A-HJ-NPR-Z0-9]{17}\b', text.upper())
        if sasi_match:
            data['chassis_no'] = sasi_match.group(0)

    # 4. Positional Delimited Analiz (Örn: AA123456;12345678901;AHMET YILMAZ;34ABC123)
    if not data['first_name'] and not data['last_name']:
        delims = [';', '|', '\t', '#', '*', '\n']
        for d in delims:
            if d in text:
                segments = [s.strip() for s in text.split(d) if s.strip()]
                for seg in segments:
                    clean_seg = re.sub(r'[^a-zA-ZçğıöşüÇĞİÖŞÜ\s]', '', seg).strip()
                    seg_words = clean_seg.split()
                    ignore_set = {
                        'PLAKA', 'PLATE', 'SERI', 'BELGE', 'RUHSAT', 'SIRA', 'NO', 'TC', 'TCKN', 'VKN', 'SASI', 'VIN',
                        'TESCIL', 'TARIH', 'ARAC', 'MODEL', 'MARKA', 'HUSUSI', 'TICARI', 'DIZEL', 'BENZIN', 'LPG'
                    }
                    valid_words = [w for w in seg_words if w.upper() not in ignore_set and len(w) >= 2]
                    if len(valid_words) >= 2:
                        data['first_name'] = title_case_tr(" ".join(valid_words[:-1]))
                        data['last_name'] = title_case_tr(valid_words[-1])
                        break
                if data['first_name']:
                    break

    # 5. Kalan Kelimelerden Serbest İsim / Soyisim Çıkarımı
    if not data['first_name'] and not data['last_name']:
        rem_text = text
        if data['tc_no']:
            rem_text = rem_text.replace(data['tc_no'], ' ')
        if data['chassis_no']:
            rem_text = rem_text.replace(data['chassis_no'], ' ')

        rem_text = re.sub(r'\b(0[1-9]|[1-7][0-9]|8[01])\s*[A-Z]{1,3}\s*\d{2,5}\b', ' ', rem_text, flags=re.IGNORECASE)
        rem_text = re.sub(r'\b[A-Z]{2}\s*\d{6}\b', ' ', rem_text, flags=re.IGNORECASE)
        rem_text = re.sub(r'\b\d{2}[./-]\d{2}[./-]\d{4}\b', ' ', rem_text)
        rem_text = re.sub(r'\b\d{4}[./-]\d{2}[./-]\d{2}\b', ' ', rem_text)
        rem_text = re.sub(r'\b\d+\b', ' ', rem_text)

        words = [w.strip() for w in re.split(r'[^a-zA-ZçğıöşüÇĞİÖŞÜ]+', rem_text) if len(w.strip()) >= 2]
        ignore_words = {
            'PLAKA', 'PLATE', 'SERI', 'BELGE', 'RUHSAT', 'SIRA', 'NO', 'TC', 'TCKN', 'VKN', 'SASI', 'VIN',
            'TESCIL', 'TARIH', 'TARIHI', 'ARAC', 'MODEL', 'MARKA', 'CINSI', 'RENGI', 'TIPI', 'YILI',
            'HUSUSI', 'TICARI', 'DIZEL', 'BENZIN', 'LPG', 'ELEKTRIK', 'OTOMOBIL', 'KAMYONET', 'MOTOSIKLET',
            'KULLANIM', 'AMACI', 'YOLCU', 'YUK', 'KOLTUK', 'SILINDIR', 'MOTOR', 'GUCU', 'NET', 'AGIRLIK',
            'AZAMI', 'YUKLU', 'DOGRULAMA', 'KODU', 'KOD', 'HTTP', 'HTTPS', 'WWW', 'COM', 'TR', 'ORG', 'GOV'
        }
        name_words = [w for w in words if w.upper() not in ignore_words]
        if len(name_words) >= 2:
            data['first_name'] = title_case_tr(" ".join(name_words[:-1]))
            data['last_name'] = title_case_tr(name_words[-1])
        elif len(name_words) == 1:
            data['first_name'] = title_case_tr(name_words[0])

    return data


def read_qr_from_image(image_path):
    """
    Verilen görsel dosyasındaki QR kodu okur ve metin içeriğini döner.
    OpenCV (cv2) ve pyzbar kütüphanelerini destekler; RGBA ve gri kanallı görsellerle uyumludur.
    """
    if not os.path.exists(image_path):
        return None, "Görsel dosyası bulunamadı."

    # 1. OpenCV (cv2) Denemesi
    try:
        import cv2
        import numpy as np
        img_array = np.fromfile(image_path, dtype=np.uint8)
        img = cv2.imdecode(img_array, cv2.IMREAD_UNCHANGED)
        if img is not None:
            detector = cv2.QRCodeDetector()
            # 4 kanallı PNG ise 3 kanala indirge
            if img.ndim == 3 and img.shape[2] == 4:
                img_bgr = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
            else:
                img_bgr = img

            val, _, _ = detector.detectAndDecode(img_bgr)
            if val and val.strip():
                return val.strip(), None

            # Gri tonlama & kontrast artırma denemesi
            if img_bgr.ndim == 3:
                gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
            else:
                gray = img_bgr

            val, _, _ = detector.detectAndDecode(gray)
            if val and val.strip():
                return val.strip(), None

            # Eşikleme (adaptive threshold) fallback
            thresh = cv2.adaptiveThreshold(
                gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 5
            )
            val, _, _ = detector.detectAndDecode(thresh)
            if val and val.strip():
                return val.strip(), None
    except ImportError:
        pass
    except Exception as exc:
        logger.warning("cv2 QR okuma hatası: %s", exc)

    # 2. pyzbar Denemesi
    try:
        from pyzbar.pyzbar import decode
        from PIL import Image
        img_pil = Image.open(image_path)
        decoded = decode(img_pil)
        if decoded:
            for item in decoded:
                if item.type == 'QRCODE':
                    return item.data.decode('utf-8', errors='ignore').strip(), None
            return decoded[0].data.decode('utf-8', errors='ignore').strip(), None
    except ImportError:
        pass
    except Exception as exc:
        logger.warning("pyzbar QR okuma hatası: %s", exc)

    return None, (
        "Görselde QR kod tespit edilemedi veya görsel net değil.\n\n"
        "İpucu: Ruhsat üzerindeki QR kodun parlama yapmadığından ve net göründüğünden emin olun."
    )
