import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/screens/pairing_screen.dart';

void main() {
  final validKey = base64Url.encode(List<int>.generate(32, (i) => i + 1));

  group('parseAndValidatePairingQr', () {
    test('accepts valid libsql:// or https:// read-only QR payload', () {
      final creds = parseAndValidatePairingQr(
        jsonEncode(<String, dynamic>{
          'turso_url': 'libsql://kcm-muhasebe.turso.io',
          'read_only_token': 'ro-jwt-token',
          'master_key': validKey,
        }),
      );
      expect(creds.tursoUrl, 'libsql://kcm-muhasebe.turso.io');
      expect(creds.readOnlyToken, 'ro-jwt-token');
      expect(creds.masterKey, validKey);
    });

    test('rejects read_write_token and rw_token keys', () {
      expect(
        () => parseAndValidatePairingQr(
          jsonEncode(<String, dynamic>{
            'turso_url': 'https://kcm.turso.io',
            'read_only_token': 'ro',
            'read_write_token': 'rw-secret',
            'master_key': validKey,
          }),
        ),
        throwsA(isA<PairingValidationException>()),
      );

      expect(
        () => parseAndValidatePairingQr(
          jsonEncode(<String, dynamic>{
            'turso_url': 'https://kcm.turso.io',
            'read_only_token': 'ro',
            'rw_token': 'rw-secret',
            'master_key': validKey,
          }),
        ),
        throwsA(isA<PairingValidationException>()),
      );
    });

    test('rejects http:// URLs, missing fields, and non-32-byte keys', () {
      expect(
        () => parseAndValidatePairingQr(
          jsonEncode(<String, dynamic>{
            'turso_url': 'http://kcm.turso.io',
            'read_only_token': 'ro',
            'master_key': validKey,
          }),
        ),
        throwsA(isA<PairingValidationException>()),
      );

      expect(
        () => parseAndValidatePairingQr(
          jsonEncode(<String, dynamic>{
            'turso_url': 'https://kcm.turso.io',
            'master_key': validKey,
          }),
        ),
        throwsA(isA<PairingValidationException>()),
      );

      expect(
        () => parseAndValidatePairingQr(
          jsonEncode(<String, dynamic>{
            'turso_url': 'https://kcm.turso.io',
            'read_only_token': 'ro',
            'master_key': base64Url.encode(List<int>.filled(16, 7)),
          }),
        ),
        throwsA(isA<PairingValidationException>()),
      );
    });
  });
}
