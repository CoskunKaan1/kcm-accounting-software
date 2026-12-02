import '../models/snapshot_models.dart';

enum LedgerTone { danger, warning, info, success }

class DueStatus {
  const DueStatus({
    required this.label,
    required this.tone,
    required this.diffDays,
  });

  final String label;
  final LedgerTone tone;
  final int diffDays;
}

class DebtBadge {
  const DebtBadge({
    required this.label,
    required this.tone,
  });

  final String label;
  final LedgerTone tone;
}

const Map<String, String> currencySymbols = <String, String>{
  'TRY': '₺',
  'USD': r'$',
  'EUR': '€',
  'GBP': '£',
};

/// Turkish-aware lowercase normalization matching desktop `utils/formatting.py:tr_lower`
/// plus safe handling of NFD decomposed `I\u0307`.
String trLower(String? text) {
  if (text == null || text.isEmpty) return '';
  return text
      .replaceAll('I\u0307', 'i')
      .replaceAll('\u0307', '')
      .replaceAll('İ', 'i')
      .replaceAll('I', 'ı')
      .replaceAll('Ğ', 'ğ')
      .replaceAll('Ü', 'ü')
      .replaceAll('Ş', 'ş')
      .replaceAll('Ö', 'ö')
      .replaceAll('Ç', 'ç')
      .toLowerCase();
}

String trUpper(String? text) {
  if (text == null || text.isEmpty) return '';
  return text
      .replaceAll('i', 'İ')
      .replaceAll('ı', 'I')
      .replaceAll('ğ', 'Ğ')
      .replaceAll('ü', 'Ü')
      .replaceAll('ş', 'Ş')
      .replaceAll('ö', 'Ö')
      .replaceAll('ç', 'Ç')
      .toUpperCase();
}

/// Formats numeric currency matching desktop `utils/formatting.py:format_currency`
/// (e.g., `106000` -> `"₺ 106.000,00"`, `-1234.5` -> `"₺ -1.234,50"`).
String formatCurrency(num? amount, {String currency = 'TRY'}) {
  final code = currency.trim().toUpperCase();
  final sym = currencySymbols[code] ?? '₺';
  if (amount == null || amount.isNaN || amount.isInfinite) {
    return '$sym 0,00';
  }
  var val = amount.toDouble();
  if (val.abs() < 0.005) {
    val = 0.0;
  }

  final isNeg = val < 0;
  final fixed = val.abs().toStringAsFixed(2);
  final parts = fixed.split('.');
  final intPart = parts[0];
  final decPart = parts[1];

  final buf = StringBuffer();
  for (var i = 0; i < intPart.length; i++) {
    if (i > 0 && (intPart.length - i) % 3 == 0) {
      buf.write('.');
    }
    buf.write(intPart[i]);
  }
  final sign = isNeg ? '-' : '';
  return '$sym $sign${buf.toString()},$decPart';
}

/// Cleans Turkish phone numbers for WhatsApp `wa.me` links matching
/// desktop `utils/whatsapp.py:clean_phone_for_whatsapp`.
String cleanPhoneForWhatsapp(String? phone) {
  if (phone == null || phone.isEmpty) return '';
  final digits = phone.replaceAll(RegExp(r'\D'), '');
  if (digits.length == 10 && digits.startsWith('5')) {
    return '90$digits';
  }
  if (digits.length == 11 && digits.startsWith('05')) {
    return '9$digits';
  }
  if (digits.length == 12 && digits.startsWith('90')) {
    return digits;
  }
  return digits;
}

bool isValidWhatsappPhone(String cleanedDigits) {
  return cleanedDigits.length >= 10;
}

/// Computes Turkish due-date badge status using UTC calendar days to avoid
/// local DST 23h/25h truncation bugs.
DueStatus? computeDueStatus(String? endDateStr, {DateTime? now}) {
  if (endDateStr == null) return null;
  final trimmed = endDateStr.trim();
  if (trimmed.length < 8) return null;

  final datePart = trimmed.length >= 10 ? trimmed.substring(0, 10) : trimmed;
  final match = RegExp(r'^(\d{4})-(\d{1,2})-(\d{1,2})$').firstMatch(datePart);
  if (match == null) return null;

  final year = int.parse(match.group(1)!);
  final month = int.parse(match.group(2)!);
  final day = int.parse(match.group(3)!);
  final parsed = DateTime.utc(year, month, day);
  if (parsed.year != year || parsed.month != month || parsed.day != day) {
    return null;
  }

  final ref = (now ?? DateTime.now()).toLocal();
  final todayUtc = DateTime.utc(ref.year, ref.month, ref.day);
  final diff = parsed.difference(todayUtc).inDays;

  if (diff < 0) {
    return DueStatus(
      label: 'Geçti (${diff.abs()}g)',
      tone: LedgerTone.danger,
      diffDays: diff,
    );
  }
  if (diff == 0) {
    return const DueStatus(
      label: 'Bugün Son',
      tone: LedgerTone.warning,
      diffDays: 0,
    );
  }
  if (diff <= 7) {
    return DueStatus(
      label: 'Kritik (${diff}g)',
      tone: LedgerTone.warning,
      diffDays: diff,
    );
  }
  if (diff <= 30) {
    return DueStatus(
      label: '$diff gün',
      tone: LedgerTone.info,
      diffDays: diff,
    );
  }
  return DueStatus(
    label: '$diff gün',
    tone: LedgerTone.success,
    diffDays: diff,
  );
}

/// Formats customer balance badge text & semantic tone matching `ui/tabs/customers_tab.py`.
DebtBadge formatDebtBadge(double debt) {
  if (debt > 0.005) {
    return DebtBadge(
      label: 'Borç: ${formatCurrency(debt)}',
      tone: LedgerTone.danger,
    );
  }
  if (debt < -0.005) {
    return DebtBadge(
      label: 'Avans: ${formatCurrency(debt.abs())}',
      tone: LedgerTone.success,
    );
  }
  return const DebtBadge(
    label: 'Bakiye: ₺ 0,00 (Kapalı)',
    tone: LedgerTone.info,
  );
}

/// Safely interpolates `{placeholder}` tokens in WhatsApp templates without
/// throwing on missing/unknown keys.
String formatWhatsappTemplate(String template, Map<String, String> values) {
  return template.replaceAllMapped(
    RegExp(r'\{([a-zA-Z0-9_]+)\}'),
    (match) => values[match.group(1)!] ?? '',
  );
}

/// Payment type labels matching desktop `constants.py:PAYMENT_TYPE_LABELS`.
const Map<String, String> paymentTypeLabels = <String, String>{
  'cash': 'Nakit',
  'card': 'Kredi Kartı',
  'credit_card': 'Kredi Kartı',
  'transfer': 'Havale / EFT',
  'bank_transfer': 'Havale / EFT',
};

String formatPaymentTypeLabel(String? code) {
  if (code == null || code.trim().isEmpty) return 'Belirtilmemiş';
  final key = code.trim().toLowerCase();
  return paymentTypeLabels[key] ?? code.trim();
}

DebtBadge paymentTypeBadge(String? code) {
  final key = (code ?? '').trim().toLowerCase();
  switch (key) {
    case 'cash':
      return const DebtBadge(label: 'Nakit', tone: LedgerTone.success);
    case 'card':
    case 'credit_card':
      return const DebtBadge(label: 'Kart', tone: LedgerTone.info);
    case 'transfer':
    case 'bank_transfer':
      return const DebtBadge(label: 'Havale', tone: LedgerTone.warning);
    default:
      return DebtBadge(
        label: formatPaymentTypeLabel(code),
        tone: LedgerTone.info,
      );
  }
}

/// Default insurance companies matching desktop `constants.py:INSURANCE_COMPANIES`.
const List<String> defaultInsuranceCompanies = <String>[
  'Allianz Sigorta',
  'Anadolu Sigorta',
  'AXA Sigorta',
  'Sompo Sigorta',
  'Türkiye Sigorta',
  'HDI Sigorta',
  'Quick Sigorta',
  'Aksigorta',
  'Mapfre Sigorta',
  'Doğa Sigorta',
  'Ray Sigorta',
  'Unico Sigorta',
  'Neova Sigorta',
  'Hepiyi Sigorta',
  'Koru Sigorta',
  'Diğer',
];

/// Default policy types matching desktop `constants.py:POLICY_TYPES`.
const List<String> defaultPolicyTypes = <String>[
  'Trafik Sigortası',
  'Kasko',
  'DASK (Deprem)',
  'Konut Sigortası',
  'Tamamlayıcı Sağlık',
  'Özel Sağlık',
  'İşyeri Sigortası',
  'Seyahat Sağlık',
  'Ferdi Kaza',
  'Nakliyat Sigortası',
  'BES (Bireysel Emeklilik)',
  'Diğer',
];

/// Default WhatsApp templates matching desktop `constants.py:DEFAULT_WHATSAPP_TEMPLATES`.
const Map<String, WhatsappTemplate> defaultWhatsappTemplates =
    <String, WhatsappTemplate>{
  'odeme_hatirlatma': WhatsappTemplate(
    title: 'Ödeme Hatırlatma',
    body:
        'Sayın {ad_soyad},\n\n{acente_adi} nezdindeki poliçenize ait {bakiye} tutarındaki vadesi gelen ödemenizi hatırlatmak isteriz.\n\nBilgi ve destek için bizimle iletişime geçebilirsiniz.\nİyi günler dileriz.\n\n{acente_adi}',
  ),
  'police_yenileme': WhatsappTemplate(
    title: 'Poliçe Yenileme / Vade Bildirimi',
    body:
        'Sayın {ad_soyad},\n\n{plaka} plakalı aracınıza ait {police_turu} poliçenizin bitiş tarihi ({vade_tarihi}) yaklaşmaktadır. Aracınızın güvencesiz kalmaması ve en uygun teklifler için lütfen bizimle iletişime geçiniz.\n\n{acente_adi}',
  ),
  'dis_police_teklif': WhatsappTemplate(
    title: 'Dış Poliçe Yenileme / Özel Teklif',
    body:
        'Sayın {ad_soyad},\n\n{plaka} plakalı aracınıza ait {police_turu} poliçenizin bitiş tarihi ({vade_tarihi}) yaklaşmaktadır.\n\n{acente_adi} olarak aracınız için en avantajlı fiyat ve en geniş teminatlı yenileme teklifinizi hazırladık.\n\nDetaylı bilgi ve teklifimizi iletmemiz için bize bu numaradan ulaşabilirsiniz.\n\nİyi günler dileriz.\n{acente_adi}',
  ),
  'bilgi_mesaji': WhatsappTemplate(
    title: 'Genel Bilgilendirme',
    body:
        'Sayın {ad_soyad},\n\n{acente_adi} olarak poliçe ve işlemlerinizle ilgili her zaman yanınızdayız. Sorularınız için bu numaradan bize ulaşabilirsiniz.\n\nİyi günler dileriz.\n{acente_adi}',
  ),
};

/// Merges desktop defaults with custom overrides from `SafeSettings`, matching
/// `database/db.py:get_whatsapp_templates()`.
Map<String, WhatsappTemplate> resolveWhatsappTemplates(
  Map<String, WhatsappTemplate> custom,
) {
  final merged = Map<String, WhatsappTemplate>.from(defaultWhatsappTemplates);
  for (final entry in custom.entries) {
    if (entry.value.title.trim().isNotEmpty ||
        entry.value.body.trim().isNotEmpty) {
      merged[entry.key] = entry.value;
    }
  }
  return Map<String, WhatsappTemplate>.unmodifiable(merged);
}

List<String> resolveInsuranceCompanies(List<String> custom) {
  final seen = <String>{};
  final result = <String>[];
  for (final c in <String>[...defaultInsuranceCompanies, ...custom]) {
    final trimmed = c.trim();
    if (trimmed.isNotEmpty && seen.add(trimmed)) {
      result.add(trimmed);
    }
  }
  return List<String>.unmodifiable(result);
}

List<String> resolvePolicyTypes(List<String> custom) {
  final seen = <String>{};
  final result = <String>[];
  for (final p in <String>[...defaultPolicyTypes, ...custom]) {
    final trimmed = p.trim();
    if (trimmed.isNotEmpty && seen.add(trimmed)) {
      result.add(trimmed);
    }
  }
  return List<String>.unmodifiable(result);
}

/// Formats an ISO date (`YYYY-MM-DD` or ISO timestamp) into `DD.MM.YYYY`,
/// returning `fallback` if empty/unparseable.
String formatDateTr(String? isoDate, {String fallback = '—'}) {
  if (isoDate == null) return fallback;
  final trimmed = isoDate.trim();
  if (trimmed.isEmpty) return fallback;
  final datePart = trimmed.length >= 10 ? trimmed.substring(0, 10) : trimmed;
  final match = RegExp(r'^(\d{4})-(\d{2})-(\d{2})$').firstMatch(datePart);
  if (match == null) return trimmed;
  return '${match.group(3)}.${match.group(2)}.${match.group(1)}';
}

String formatFileSize(int bytes) {
  if (bytes <= 0) return '1 KB';
  if (bytes < 1024 * 1024) {
    final kb = (bytes / 1024).round();
    return '${kb < 1 ? 1 : kb} KB';
  }
  final mb = bytes / (1024 * 1024);
  return '${mb.toStringAsFixed(1)} MB';
}
