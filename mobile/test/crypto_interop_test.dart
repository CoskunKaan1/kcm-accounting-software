import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:cryptography/cryptography.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/services/crypto_service.dart';

void main() {
  const crypto = CryptoService();

  // Real test vector generated via Python 3.11 (`cryptography 50.0.2`) using
  // `utils/crypto_sync.py` (`encrypt_bytes`, `hash_rel_path`, `sha256_bytes`)
  // and `gzip.compress(..., mtime=0)`.
  //
  // Generator script executed in workspace root:
  //   key_bytes = bytes(range(32))
  //   key_b64 = base64.urlsafe_b64encode(key_bytes).decode('ascii')
  //   nonce = bytes(range(100, 112))
  //   snapshot = {
  //     'schema_version': 1,
  //     'exported_at': '2026-11-26T07:30:00Z',
  //     'agency_profile': {'agency_name': 'KCM Sigorta İŞ', 'agency_levha_no': 'L-123'},
  //     'settings': {'monthly_target': '50000.00', 'notification_days': '30'},
  //     'customers': [{'id': 1, 'first_name': 'Çağrı', 'last_name': 'ŞİMŞEK', 'debt': 1250.5}],
  //     'transactions': [], 'external_policies': [], 'policy_installments': [],
  //     'customer_documents': [], 'exchange_rates': [],
  //   }
  //   raw_json = json.dumps(snapshot, ensure_ascii=False).encode('utf-8')
  //   sha = sha256_bytes(raw_json)
  //   gz = gzip.compress(raw_json, mtime=0)
  //   out_nonce, payload = encrypt_bytes(gz, key_b64, nonce=nonce)
  //   path_hash = hash_rel_path(r'  \2026/05\Poliçe_1.pdf  ')
  const pyKeyPadded = 'AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=';
  const pyKeyUnpadded = 'AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8';
  const pyNonceB64 = 'ZGVmZ2hpamtsbW5v';
  const pyPayloadB64 =
      'V5DWZnnpVp48aAq4mwuozVI+TO74729SDxUZonLRzwc5efW12tYJZ96IOXvVpTTt5lnlpLM'
      '1lKbaUxI7I21pJsdAEAS9W3xx1TYuFVh8odZYlbIXi8Hdhoc/xaHhdifv8pId1VISyYB9eNK'
      'Plr+pk0VcynyR59akM0Nd3ScAQZlnhlSIgB0BXH7sp10IsGpIyBXR2eN9Foy4BVewiEf+uQV'
      'fI927rY1Si7lsz2NKZVxM2MS9TThQVcDC9zR2ERiBfCEx70T2uFUzQgfE2Z1b1a9fYt0pp4XT'
      '6PaKdQfKiko1eeVdYkqzo/+nYoocjgBBUzVGbRP1jfC56btYgvsk8VJmxERFHtbP8qijCX6A9'
      'Mb6nxs0Ww4I98zbVNdswB7GrM1urGPJvOhg/eSpfpPbRPiq4CoWhxAwlg==';
  const pyExpectedSha256 =
      'e44812ec2ca262b3e9eb84e44b722e13e91f4c18c249dfff001b316c7ef26ad2';
  const pyExpectedPathHash =
      '1adea4eac396353f9af400a4969be1e28f88e88d1e6552df7095294d3aad8f50';

  group('CryptoService Python<->Dart Interop', () {
    test('decodes padded and unpadded 32-byte Base64URL master keys', () {
      final padded = crypto.decodeMasterKey(pyKeyPadded);
      final unpadded = crypto.decodeMasterKey('  $pyKeyUnpadded  ');
      expect(padded.length, 32);
      expect(unpadded, equals(padded));
      expect(padded, equals(List<int>.generate(32, (i) => i)));
    });

    test('rejects invalid or non-32-byte master keys', () {
      expect(() => crypto.decodeMasterKey(''), throwsFormatException);
      expect(
        () => crypto.decodeMasterKey(base64Url.encode(List<int>.filled(16, 1))),
        throwsFormatException,
      );
      expect(
        () => crypto.decodeMasterKey('not-valid-base64!!!'),
        throwsFormatException,
      );
    });

    test('decrypts and decompresses real Python utils/crypto_sync.py snapshot vector', () async {
      final nonce = Uint8List.fromList(base64.decode(pyNonceB64));
      final payload = Uint8List.fromList(base64.decode(pyPayloadB64));

      final map = await crypto.decryptSnapshot(
        nonce: nonce,
        payload: payload,
        masterKeyB64: pyKeyUnpadded,
        expectedSha256: pyExpectedSha256,
      );

      expect(map['schema_version'], 1);
      expect(map['exported_at'], '2026-11-26T07:30:00Z');
      expect((map['agency_profile'] as Map)['agency_name'], 'KCM Sigorta İŞ');
      final customers = map['customers'] as List;
      expect(customers, hasLength(1));
      expect((customers.first as Map)['first_name'], 'Çağrı');
      expect((customers.first as Map)['last_name'], 'ŞİMŞEK');
    });

    test('rejects wrong master key and SHA-256 mismatch', () async {
      final nonce = Uint8List.fromList(base64.decode(pyNonceB64));
      final payload = Uint8List.fromList(base64.decode(pyPayloadB64));
      final wrongKey = base64Url.encode(List<int>.filled(32, 0xAA));

      await expectLater(
        crypto.decryptSnapshot(
          nonce: nonce,
          payload: payload,
          masterKeyB64: wrongKey,
        ),
        throwsA(isA<SecretBoxAuthenticationError>()),
      );

      await expectLater(
        crypto.decryptSnapshot(
          nonce: nonce,
          payload: payload,
          masterKeyB64: pyKeyPadded,
          expectedSha256: '0' * 64,
        ),
        throwsFormatException,
      );
    });

    test('rejects 1-bit tampered ciphertext, tag, and nonce', () async {
      final nonce = Uint8List.fromList(base64.decode(pyNonceB64));
      final payload = Uint8List.fromList(base64.decode(pyPayloadB64));

      final badCiphertext = Uint8List.fromList(payload);
      badCiphertext[0] ^= 0x01;
      await expectLater(
        crypto.decryptBytes(
          nonce: nonce,
          payload: badCiphertext,
          masterKeyB64: pyKeyPadded,
        ),
        throwsA(isA<SecretBoxAuthenticationError>()),
      );

      final badTag = Uint8List.fromList(payload);
      badTag[badTag.length - 1] ^= 0x01;
      await expectLater(
        crypto.decryptBytes(
          nonce: nonce,
          payload: badTag,
          masterKeyB64: pyKeyPadded,
        ),
        throwsA(isA<SecretBoxAuthenticationError>()),
      );

      final badNonce = Uint8List.fromList(nonce);
      badNonce[0] ^= 0x01;
      await expectLater(
        crypto.decryptBytes(
          nonce: badNonce,
          payload: payload,
          masterKeyB64: pyKeyPadded,
        ),
        throwsA(isA<SecretBoxAuthenticationError>()),
      );
    });

    test('matches Python hash_rel_path normalization and rejects empty path', () {
      expect(
        crypto.hashRelPath(r'  \2026/05\Poliçe_1.pdf  '),
        pyExpectedPathHash,
      );
      expect(
        crypto.hashRelPath('2026/05/Poliçe_1.pdf'),
        pyExpectedPathHash,
      );
      expect(() => crypto.hashRelPath('  ///  '), throwsFormatException);
    });

    test('encryptBytes + decryptBytes + gzip round-trips arbitrary binary chunk', () async {
      final nonce = Uint8List.fromList(List<int>.generate(12, (i) => i + 1));
      final plain = Uint8List.fromList(gzip.encode(utf8.encode('Türkçe PDF test')));
      final encrypted = await crypto.encryptBytes(
        nonce: nonce,
        plaintext: plain,
        masterKeyB64: pyKeyPadded,
      );
      final decrypted = await crypto.decryptBytes(
        nonce: nonce,
        payload: encrypted,
        masterKeyB64: pyKeyPadded,
      );
      expect(utf8.decode(gzip.decode(decrypted)), 'Türkçe PDF test');
    });
  });
}
