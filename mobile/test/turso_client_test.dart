import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mobile/services/turso_client.dart';

void main() {
  group('TursoClient URL normalization', () {
    test('converts libsql:// case-insensitively to https://.../v2/pipeline and strips trailing slash', () {
      expect(
        TursoClient.normalizePipelineUri('libsql://my-db.turso.io/').toString(),
        'https://my-db.turso.io/v2/pipeline',
      );
      expect(
        TursoClient.normalizePipelineUri('LIBSQL://my-db.turso.io/').toString(),
        'https://my-db.turso.io/v2/pipeline',
      );
      expect(
        TursoClient.normalizePipelineUri('https://my-db.turso.io/v2/pipeline').toString(),
        'https://my-db.turso.io/v2/pipeline',
      );
    });

    test('rejects http:// unless allowInsecureForTesting is true', () {
      expect(
        () => TursoClient.normalizePipelineUri('http://127.0.0.1:8080'),
        throwsFormatException,
      );
      expect(
        TursoClient.normalizePipelineUri(
          'http://127.0.0.1:8080',
          allowInsecureForTesting: true,
        ).toString(),
        'http://127.0.0.1:8080/v2/pipeline',
      );
    });
  });

  group('TursoClient Hrana v2 pipeline', () {
    test('parses sync_snapshots with integer strings and unpadded blob base64', () async {
      final rawNonce = Uint8List.fromList(List<int>.generate(12, (i) => i));
      final rawPayload = Uint8List.fromList(<int>[1, 2, 3, 4, 5, 6, 7]);
      final unpaddedPayload = base64Encode(rawPayload).replaceAll('=', '');

      late String sentAuth;
      late Map<String, dynamic> sentBody;

      final mockClient = MockClient((http.Request request) async {
        sentAuth = request.headers['Authorization'] ?? '';
        sentBody = jsonDecode(request.body) as Map<String, dynamic>;
        return http.Response(
          jsonEncode(<String, dynamic>{
            'results': <dynamic>[
              <String, dynamic>{
                'type': 'ok',
                'response': <String, dynamic>{
                  'type': 'execute',
                  'result': <String, dynamic>{
                    'cols': <Map<String, dynamic>>[
                      <String, dynamic>{'name': 'id'},
                      <String, dynamic>{'name': 'schema_version'},
                      <String, dynamic>{'name': 'updated_at'},
                      <String, dynamic>{'name': 'sha256'},
                      <String, dynamic>{'name': 'nonce'},
                      <String, dynamic>{'name': 'payload'},
                    ],
                    'rows': <dynamic>[
                      <dynamic>[
                        <String, dynamic>{'type': 'text', 'value': 'latest'},
                        <String, dynamic>{'type': 'integer', 'value': '1'},
                        <String, dynamic>{
                          'type': 'text',
                          'value': '2026-11-26T07:00:00Z',
                        },
                        <String, dynamic>{'type': 'text', 'value': 'abcd'},
                        <String, dynamic>{
                          'type': 'blob',
                          'base64': base64Encode(rawNonce),
                        },
                        <String, dynamic>{
                          'type': 'blob',
                          'base64': unpaddedPayload,
                        },
                      ],
                    ],
                  },
                },
              },
              <String, dynamic>{'type': 'ok'},
            ],
          }),
          200,
        );
      });

      final client = TursoClient(
        tursoUrl: 'libsql://demo.turso.io',
        readOnlyToken: 'ro-token-123',
        httpClient: mockClient,
      );

      final row = await client.fetchLatestSnapshot();
      expect(sentAuth, 'Bearer ro-token-123');
      expect((sentBody['requests'] as List).last['type'], 'close');
      expect(row, isNotNull);
      expect(row!.id, 'latest');
      expect(row.schemaVersion, 1);
      expect(row.nonce, equals(rawNonce));
      expect(row.payload, equals(rawPayload));
    });

    test('throws TursoException on HTTP 401 and Hrana error object', () async {
      final unauthorized = MockClient(
        (_) async => http.Response('Unauthorized', 401),
      );
      final client401 = TursoClient(
        tursoUrl: 'https://demo.turso.io',
        readOnlyToken: 'bad',
        httpClient: unauthorized,
      );
      await expectLater(
        client401.fetchLatestSnapshot(),
        throwsA(isA<TursoException>()),
      );

      final hranaError = MockClient(
        (_) async => http.Response(
          jsonEncode(<String, dynamic>{
            'results': <dynamic>[
              <String, dynamic>{
                'type': 'error',
                'error': <String, dynamic>{'message': 'no such table'},
              },
            ],
          }),
          200,
        ),
      );
      final clientErr = TursoClient(
        tursoUrl: 'https://demo.turso.io',
        readOnlyToken: 'ro',
        httpClient: hranaError,
      );
      await expectLater(
        clientErr.fetchPdfMeta('deadbeef'),
        throwsA(isA<TursoException>()),
      );
    });

    test('maps TimeoutException to Turkish TursoException and redacts readOnlyToken', () async {
      const secretToken = 'super-secret-ro-token-999';

      final timeoutClient = MockClient((_) async {
        throw TimeoutException('timed out');
      });
      final clientTimeout = TursoClient(
        tursoUrl: 'https://demo.turso.io',
        readOnlyToken: secretToken,
        httpClient: timeoutClient,
      );
      await expectLater(
        clientTimeout.fetchLatestSnapshot(),
        throwsA(
          isA<TursoException>().having(
            (e) => e.message,
            'message',
            contains('zaman aşımına uğradı'),
          ),
        ),
      );

      final leakyHttp = MockClient(
        (_) async => http.Response('Auth failed for $secretToken', 403),
      );
      final clientLeaky = TursoClient(
        tursoUrl: 'https://demo.turso.io',
        readOnlyToken: secretToken,
        httpClient: leakyHttp,
      );
      await expectLater(
        clientLeaky.fetchLatestSnapshot(),
        throwsA(
          isA<TursoException>()
              .having((e) => e.toString(), 'toString', isNot(contains(secretToken)))
              .having((e) => e.message, 'message', contains('***')),
        ),
      );
    });
  });
}
