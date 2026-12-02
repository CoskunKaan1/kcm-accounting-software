import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/models/snapshot_models.dart';

void main() {
  group('SnapshotPayload defensive coercion', () {
    test('parses SQLite 0/1 bools, stringified settings, short agency keys, and tuple WA templates', () {
      final json = <String, dynamic>{
        'schema_version': 1,
        'exported_at': '2026-11-26T07:00:00Z',
        'agency_profile': <String, dynamic>{
          'agency_name': 'KCM Sigorta',
          'levha_no': 'L-99',
          'tax_office': 'Çankaya',
          'tax_no': '1234567890',
          'phone': '03120000000',
          'address': 'Ankara',
          'pdf_footer': 'Bilgi amaçlıdır',
        },
        'settings': <String, dynamic>{
          'monthly_target': '50000.00',
          'notification_days': '30',
          'critical_days': '7',
          'tcmb_rate_type': 'forex_selling',
          'default_policy_currency': 'TRY',
          'custom_companies_json': jsonEncode(<String>['Allianz', 'AXA']),
          'custom_policy_types_json': jsonEncode(<String>['Kasko', 'Trafik']),
          'commission_rates_json': jsonEncode(<String, dynamic>{'Kasko': 12.5}),
          'whatsapp_templates_json': jsonEncode(<String, dynamic>{
            'vade': <String>['Vade Hatırlatma', 'Sayın {ad_soyad}'],
            'borc': <String, String>{
              'title': 'Borç Bildirimi',
              'body': 'Bakiye: {bakiye}',
            },
          }),
        },
        'customers': <Map<String, dynamic>>[
          <String, dynamic>{
            'id': 1,
            'first_name': 'Ayşe',
            'last_name': 'Demir',
            'debt': 1200,
          },
        ],
        'transactions': <Map<String, dynamic>>[
          <String, dynamic>{
            'id': 10,
            'customer_id': 1,
            'amount': 1200.5,
            'transaction_type': 'Poliçe Satışı',
            'payment_type': 'Nakit',
            'date': '2026-11-20',
            'is_adjustment': 0,
            'is_renewed': 1,
          },
        ],
        'external_policies': <Map<String, dynamic>>[
          <String, dynamic>{
            'id': 20,
            'customer_name': 'Veli Kaya',
            'end_date': '2026-12-05',
            'premium': 4500,
            'is_renewed': 0,
            'pdf_rel_path': 'external/veli.pdf',
          },
        ],
        'policy_installments': <Map<String, dynamic>>[
          <String, dynamic>{
            'id': 30,
            'transaction_id': 10,
            'installment_no': 1,
            'due_date': '2026-12-01',
            'amount': 600.25,
            'is_paid': 1,
          },
        ],
        'customer_documents': <Map<String, dynamic>>[
          <String, dynamic>{
            'id': 40,
            'customer_id': 1,
            'title': 'Kasko Poliçesi',
            'file_name': 'kasko.pdf',
            'rel_path': '1/kasko.pdf',
            'file_size': 1024,
            'created_at': '2026-11-20T10:00:00Z',
          },
        ],
        'exchange_rates': <Map<String, dynamic>>[
          <String, dynamic>{
            'currency': 'USD',
            'forex_buying': 34.1,
            'forex_selling': 34.3,
            'banknote_selling': 34.5,
          },
        ],
      };

      final payload = SnapshotPayload.fromJson(json);
      expect(payload.schemaVersion, 1);
      expect(payload.agencyProfile.agencyName, 'KCM Sigorta');
      expect(payload.agencyProfile.levhaNo, 'L-99');
      expect(payload.settings.monthlyTarget, 50000.0);
      expect(payload.settings.notificationDays, 30);
      expect(payload.settings.customCompanies, <String>['Allianz', 'AXA']);
      expect(payload.settings.commissionRates['Kasko'], 12.5);
      expect(payload.settings.whatsappTemplates['vade']?.title, 'Vade Hatırlatma');
      expect(payload.settings.whatsappTemplates['borc']?.body, 'Bakiye: {bakiye}');

      expect(payload.transactions.single.isAdjustment, isFalse);
      expect(payload.transactions.single.isRenewed, isTrue);
      expect(payload.externalPolicies.single.isRenewed, isFalse);
      expect(payload.policyInstallments.single.isPaid, isTrue);
      expect(payload.customerDocuments.single.relPath, '1/kasko.pdf');
      expect(payload.exchangeRates.single.forexSelling, 34.3);
    });
  });
}
