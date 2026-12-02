import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mobile/services/crypto_service.dart';
import 'package:mobile/services/secure_store.dart';
import 'package:mobile/services/sync_repository.dart';
import 'package:mobile/services/turso_client.dart';

class _MemStorage implements SecureStorageBackend {
  final Map<String, String> data = <String, String>{};

  @override
  Future<void> delete(String key) async => data.remove(key);

  @override
  Future<String?> read(String key) async => data[key];

  @override
  Future<void> write(String key, String value) async => data[key] = value;
}

void main() {
  const crypto = CryptoService();
  final masterKey = base64Url.encode(List<int>.generate(32, (i) => i + 5));

  test('SyncRepository fetches, decrypts snapshot and chunked PDF in memory', () async {
    final store = SecureStore(backend: _MemStorage());
    await store.saveCredentials(
      tursoUrl: 'https://sync-test.turso.io',
      readOnlyToken: 'ro-tok',
      masterKey: masterKey,
    );

    final snapshotJson = utf8.encode(
      jsonEncode(<String, dynamic>{
        'schema_version': 1,
        'exported_at': '2026-11-26T07:35:00Z',
        'agency_profile': <String, dynamic>{'agency_name': 'KCM Test'},
        'settings': <String, dynamic>{},
        'customers': <Map<String, dynamic>>[
          <String, dynamic>{'id': 1, 'first_name': 'Ali', 'last_name': 'Veli'},
        ],
        'transactions': <dynamic>[],
        'external_policies': <dynamic>[],
        'policy_installments': <dynamic>[],
        'customer_documents': <dynamic>[],
        'exchange_rates': <dynamic>[],
      }),
    );
    final snapSha = crypto.sha256Hex(snapshotJson);
    final snapGz = Uint8List.fromList(gzip.encode(snapshotJson));
    final snapNonce = Uint8List.fromList(List<int>.filled(12, 1));
    final snapPayload = await crypto.encryptBytes(
      nonce: snapNonce,
      plaintext: snapGz,
      masterKeyB64: masterKey,
    );

    final pdfBytes = Uint8List.fromList(utf8.encode('%PDF-1.4\nTest PDF content'));
    final pdfPart1 = Uint8List.fromList(pdfBytes.sublist(0, 10));
    final pdfPart2 = Uint8List.fromList(pdfBytes.sublist(10));
    final n1 = Uint8List.fromList(List<int>.filled(12, 2));
    final n2 = Uint8List.fromList(List<int>.filled(12, 3));
    final c1 = await crypto.encryptBytes(
      nonce: n1,
      plaintext: pdfPart1,
      masterKeyB64: masterKey,
    );
    final c2 = await crypto.encryptBytes(
      nonce: n2,
      plaintext: pdfPart2,
      masterKeyB64: masterKey,
    );
    final pdfSha = crypto.sha256Hex(pdfBytes);
    final pathHash = crypto.hashRelPath('1/policy.pdf');

    final mockHttp = MockClient((http.Request req) async {
      final body = jsonDecode(req.body) as Map<String, dynamic>;
      final sql = ((body['requests'] as List).first as Map)['stmt']['sql'] as String;

      if (sql.contains('FROM sync_snapshots')) {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'results': <dynamic>[
              <String, dynamic>{
                'type': 'ok',
                'response': <String, dynamic>{
                  'result': <String, dynamic>{
                    'cols': <Map<String, String>>[
                      {'name': 'id'},
                      {'name': 'schema_version'},
                      {'name': 'updated_at'},
                      {'name': 'sha256'},
                      {'name': 'nonce'},
                      {'name': 'payload'},
                    ],
                    'rows': <dynamic>[
                      <dynamic>[
                        {'type': 'text', 'value': 'latest'},
                        {'type': 'integer', 'value': '1'},
                        {'type': 'text', 'value': '2026-11-26T07:35:00Z'},
                        {'type': 'text', 'value': snapSha},
                        {'type': 'blob', 'base64': base64Encode(snapNonce)},
                        {'type': 'blob', 'base64': base64Encode(snapPayload)},
                      ],
                    ],
                  },
                },
              },
            ],
          }),
          200,
        );
      }

      if (sql.contains('FROM encrypted_pdf_meta')) {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'results': <dynamic>[
              <String, dynamic>{
                'type': 'ok',
                'response': <String, dynamic>{
                  'result': <String, dynamic>{
                    'cols': <Map<String, String>>[
                      {'name': 'path_hash'},
                      {'name': 'sha256'},
                      {'name': 'total_chunks'},
                      {'name': 'size_bytes'},
                      {'name': 'updated_at'},
                    ],
                    'rows': <dynamic>[
                      <dynamic>[
                        {'type': 'text', 'value': pathHash},
                        {'type': 'text', 'value': pdfSha},
                        {'type': 'integer', 'value': '2'},
                        {'type': 'integer', 'value': '${pdfBytes.length}'},
                        {'type': 'text', 'value': '2026-11-26T07:35:00Z'},
                      ],
                    ],
                  },
                },
              },
            ],
          }),
          200,
        );
      }

      return http.Response(
        jsonEncode(<String, dynamic>{
          'results': <dynamic>[
            <String, dynamic>{
              'type': 'ok',
              'response': <String, dynamic>{
                'result': <String, dynamic>{
                  'cols': <Map<String, String>>[
                    {'name': 'path_hash'},
                    {'name': 'chunk_index'},
                    {'name': 'nonce'},
                    {'name': 'payload'},
                  ],
                  'rows': <dynamic>[
                    <dynamic>[
                      {'type': 'text', 'value': pathHash},
                      {'type': 'integer', 'value': '0'},
                      {'type': 'blob', 'base64': base64Encode(n1)},
                      {'type': 'blob', 'base64': base64Encode(c1)},
                    ],
                    <dynamic>[
                      {'type': 'text', 'value': pathHash},
                      {'type': 'integer', 'value': '1'},
                      {'type': 'blob', 'base64': base64Encode(n2)},
                      {'type': 'blob', 'base64': base64Encode(c2)},
                    ],
                  ],
                },
              },
            },
          ],
        }),
        200,
      );
    });

    final repo = SyncRepository(
      secureStore: store,
      clientFactory: (url, tok) => TursoClient(
        tursoUrl: url,
        readOnlyToken: tok,
        httpClient: mockHttp,
      ),
    );

    final snapResult = await repo.fetchAndDecryptSnapshot();
    expect(snapResult.snapshot.customers.single.fullName, 'Ali Veli');
    final updatedCreds = await store.readCredentials();
    expect(updatedCreds?.snapshotUpdatedAt, '2026-11-26T07:35:00Z');

    final reassembled = await repo.fetchAndDecryptPdf(r'\1\policy.pdf');
    expect(reassembled, equals(pdfBytes));
  });

  test('SyncRepository rejects missing chunks and PDF SHA-256 mismatch', () async {
    final store = SecureStore(backend: _MemStorage());
    await store.saveCredentials(
      tursoUrl: 'https://sync-test.turso.io',
      readOnlyToken: 'ro-tok',
      masterKey: masterKey,
    );

    final pdfBytes = Uint8List.fromList(utf8.encode('%PDF-1.4\nHello'));
    final n0 = Uint8List.fromList(List<int>.filled(12, 4));
    final c0 = await crypto.encryptBytes(
      nonce: n0,
      plaintext: pdfBytes,
      masterKeyB64: masterKey,
    );
    final pathHash = crypto.hashRelPath('doc.pdf');

    var declaredChunks = 2;
    var declaredSha = crypto.sha256Hex(pdfBytes);

    final mockHttp = MockClient((http.Request req) async {
      final body = jsonDecode(req.body) as Map<String, dynamic>;
      final sql = ((body['requests'] as List).first as Map)['stmt']['sql'] as String;
      if (sql.contains('FROM encrypted_pdf_meta')) {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'results': <dynamic>[
              <String, dynamic>{
                'type': 'ok',
                'response': <String, dynamic>{
                  'result': <String, dynamic>{
                    'cols': <Map<String, String>>[
                      {'name': 'path_hash'},
                      {'name': 'sha256'},
                      {'name': 'total_chunks'},
                      {'name': 'size_bytes'},
                      {'name': 'updated_at'},
                    ],
                    'rows': <dynamic>[
                      <dynamic>[
                        {'type': 'text', 'value': pathHash},
                        {'type': 'text', 'value': declaredSha},
                        {'type': 'integer', 'value': '$declaredChunks'},
                        {'type': 'integer', 'value': '${pdfBytes.length}'},
                        {'type': 'text', 'value': '2026-11-26T07:35:00Z'},
                      ],
                    ],
                  },
                },
              },
            ],
          }),
          200,
        );
      }

      return http.Response(
        jsonEncode(<String, dynamic>{
          'results': <dynamic>[
            <String, dynamic>{
              'type': 'ok',
              'response': <String, dynamic>{
                'result': <String, dynamic>{
                  'cols': <Map<String, String>>[
                    {'name': 'path_hash'},
                    {'name': 'chunk_index'},
                    {'name': 'nonce'},
                    {'name': 'payload'},
                  ],
                  'rows': <dynamic>[
                    <dynamic>[
                      {'type': 'text', 'value': pathHash},
                      {'type': 'integer', 'value': '0'},
                      {'type': 'blob', 'base64': base64Encode(n0)},
                      {'type': 'blob', 'base64': base64Encode(c0)},
                    ],
                  ],
                },
              },
            },
          ],
        }),
        200,
      );
    });

    final repo = SyncRepository(
      secureStore: store,
      clientFactory: (url, tok) => TursoClient(
        tursoUrl: url,
        readOnlyToken: tok,
        httpClient: mockHttp,
      ),
    );

    await expectLater(
      repo.fetchAndDecryptPdf('doc.pdf'),
      throwsA(isA<TursoException>()),
    );

    declaredChunks = 1;
    declaredSha = 'f' * 64;
    await expectLater(
      repo.fetchAndDecryptPdf('doc.pdf'),
      throwsFormatException,
    );
  });

  test('SyncRepository rejects empty snapshot sha256 and throws PdfNotUploadedException on missing PDF meta', () async {
    final store = SecureStore(backend: _MemStorage());
    await store.saveCredentials(
      tursoUrl: 'https://sync-test.turso.io',
      readOnlyToken: 'ro-tok',
      masterKey: masterKey,
    );

    final snapshotJson = utf8.encode(
      jsonEncode(<String, dynamic>{
        'schema_version': 1,
        'exported_at': '2026-11-26T07:35:00Z',
        'agency_profile': <String, dynamic>{'agency_name': 'KCM Test'},
        'settings': <String, dynamic>{},
        'customers': <dynamic>[],
        'transactions': <dynamic>[],
        'external_policies': <dynamic>[],
        'policy_installments': <dynamic>[],
        'customer_documents': <dynamic>[],
        'exchange_rates': <dynamic>[],
      }),
    );
    final snapGz = Uint8List.fromList(gzip.encode(snapshotJson));
    final snapNonce = Uint8List.fromList(List<int>.filled(12, 7));
    final snapPayload = await crypto.encryptBytes(
      nonce: snapNonce,
      plaintext: snapGz,
      masterKeyB64: masterKey,
    );

    final mockHttp = MockClient((http.Request req) async {
      final body = jsonDecode(req.body) as Map<String, dynamic>;
      final sql = ((body['requests'] as List).first as Map)['stmt']['sql'] as String;

      if (sql.contains('FROM sync_snapshots')) {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'results': <dynamic>[
              <String, dynamic>{
                'type': 'ok',
                'response': <String, dynamic>{
                  'result': <String, dynamic>{
                    'cols': <Map<String, String>>[
                      {'name': 'id'},
                      {'name': 'schema_version'},
                      {'name': 'updated_at'},
                      {'name': 'sha256'},
                      {'name': 'nonce'},
                      {'name': 'payload'},
                    ],
                    'rows': <dynamic>[
                      <dynamic>[
                        {'type': 'text', 'value': 'latest'},
                        {'type': 'integer', 'value': '1'},
                        {'type': 'text', 'value': '2026-11-26T07:35:00Z'},
                        {'type': 'text', 'value': '   '},
                        {'type': 'blob', 'base64': base64Encode(snapNonce)},
                        {'type': 'blob', 'base64': base64Encode(snapPayload)},
                      ],
                    ],
                  },
                },
              },
            ],
          }),
          200,
        );
      }

      return http.Response(
        jsonEncode(<String, dynamic>{
          'results': <dynamic>[
            <String, dynamic>{
              'type': 'ok',
              'response': <String, dynamic>{
                'result': <String, dynamic>{
                  'cols': <Map<String, String>>[
                    {'name': 'path_hash'},
                    {'name': 'sha256'},
                    {'name': 'total_chunks'},
                    {'name': 'size_bytes'},
                    {'name': 'updated_at'},
                  ],
                  'rows': <dynamic>[],
                },
              },
            },
          ],
        }),
        200,
      );
    });

    final repo = SyncRepository(
      secureStore: store,
      clientFactory: (url, tok) => TursoClient(
        tursoUrl: url,
        readOnlyToken: tok,
        httpClient: mockHttp,
      ),
    );

    await expectLater(
      repo.fetchAndDecryptSnapshot(),
      throwsFormatException,
    );

    await expectLater(
      repo.fetchAndDecryptPdf('missing.pdf'),
      throwsA(
        isA<PdfNotUploadedException>().having(
          (e) => e.message,
          'message',
          contains('henüz buluta yüklenmemiş'),
        ),
      ),
    );
  });
}
