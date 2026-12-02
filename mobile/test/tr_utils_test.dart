import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/utils/tr_utils.dart';

void main() {
  group('trLower', () {
    test('normalizes Turkish dotted/dotless I and uppercase characters', () {
      expect(trLower('İSTANBUL IĞDIR ÇAĞRI ŞİMŞEK ÖÜ'), 'istanbul ığdır çağrı şimşek öü');
      expect(trLower('I\u0307ZMİR'), 'izmir');
      expect(trLower(''), '');
      expect(trLower(null), '');
    });
  });

  group('formatCurrency', () {
    test('formats TRY, USD, EUR, GBP with Turkish separators', () {
      expect(formatCurrency(106000), '₺ 106.000,00');
      expect(formatCurrency(0), '₺ 0,00');
      expect(formatCurrency(-0.001), '₺ 0,00');
      expect(formatCurrency(-1234.5), '₺ -1.234,50');
      expect(formatCurrency(2500.75, currency: 'USD'), r'$ 2.500,75');
      expect(formatCurrency(99.9, currency: 'EUR'), '€ 99,90');
      expect(formatCurrency(10, currency: 'GBP'), '£ 10,00');
      expect(formatCurrency(null), '₺ 0,00');
      expect(formatCurrency(double.nan), '₺ 0,00');
    });
  });

  group('cleanPhoneForWhatsapp', () {
    test('normalizes Turkish GSM formats to 905XXXXXXXXX', () {
      expect(cleanPhoneForWhatsapp('+90 (532) 123 45 67'), '905321234567');
      expect(cleanPhoneForWhatsapp('0532 123 45 67'), '905321234567');
      expect(cleanPhoneForWhatsapp('5321234567'), '905321234567');
      expect(cleanPhoneForWhatsapp('abc'), '');
      expect(isValidWhatsappPhone(cleanPhoneForWhatsapp('05321234567')), isTrue);
      expect(isValidWhatsappPhone(cleanPhoneForWhatsapp('123')), isFalse);
    });
  });

  group('computeDueStatus', () {
    final now = DateTime(2026, 11, 26, 23, 50);

    test('computes overdue, today, critical, info, and safe statuses', () {
      final past = computeDueStatus('2026-11-24', now: now);
      expect(past?.label, 'Geçti (2g)');
      expect(past?.tone, LedgerTone.danger);

      final today = computeDueStatus('2026-11-26', now: now);
      expect(today?.label, 'Bugün Son');
      expect(today?.tone, LedgerTone.warning);

      final critical = computeDueStatus('2026-12-03', now: now);
      expect(critical?.label, 'Kritik (7g)');
      expect(critical?.tone, LedgerTone.warning);

      final info = computeDueStatus('2026-12-16', now: now);
      expect(info?.label, '20 gün');
      expect(info?.tone, LedgerTone.info);

      final ok = computeDueStatus('2027-01-10', now: now);
      expect(ok?.label, '45 gün');
      expect(ok?.tone, LedgerTone.success);

      expect(computeDueStatus('', now: now), isNull);
      expect(computeDueStatus('invalid', now: now), isNull);
    });
  });

  group('formatDebtBadge & formatWhatsappTemplate', () {
    test('formats debt, advance, and closed balance badges', () {
      expect(formatDebtBadge(500).label, 'Borç: ₺ 500,00');
      expect(formatDebtBadge(500).tone, LedgerTone.danger);
      expect(formatDebtBadge(-250).label, 'Avans: ₺ 250,00');
      expect(formatDebtBadge(-250).tone, LedgerTone.success);
      expect(formatDebtBadge(0).label, 'Bakiye: ₺ 0,00 (Kapalı)');
      expect(formatDebtBadge(0).tone, LedgerTone.info);
    });

    test('interpolates WhatsApp templates and blanks unknown keys', () {
      final text = formatWhatsappTemplate(
        'Sayın {ad_soyad}, {plaka} bakiyeniz {bakiye}. {unknown}',
        <String, String>{
          'ad_soyad': 'Ali Yılmaz',
          'plaka': '34ABC123',
          'bakiye': '₺ 1.500,00',
        },
      );
      expect(text, 'Sayın Ali Yılmaz, 34ABC123 bakiyeniz ₺ 1.500,00. ');
    });
  });

  group('Payment labels & desktop defaults', () {
    test('maps payment types and merges default WhatsApp templates', () {
      expect(formatPaymentTypeLabel('cash'), 'Nakit');
      expect(formatPaymentTypeLabel('card'), 'Kredi Kartı');
      expect(formatPaymentTypeLabel('credit_card'), 'Kredi Kartı');
      expect(formatPaymentTypeLabel('transfer'), 'Havale / EFT');
      expect(formatPaymentTypeLabel('bank_transfer'), 'Havale / EFT');

      final merged = resolveWhatsappTemplates(const {});
      expect(merged.containsKey('odeme_hatirlatma'), isTrue);
      expect(merged.containsKey('police_yenileme'), isTrue);
      expect(merged.containsKey('dis_police_teklif'), isTrue);
      expect(merged.containsKey('bilgi_mesaji'), isTrue);
      expect(defaultInsuranceCompanies, contains('Allianz Sigorta'));
      expect(defaultPolicyTypes, contains('Trafik Sigortası'));
    });
  });
}
