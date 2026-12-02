import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile/main.dart';
import 'package:mobile/screens/lock_screen.dart';
import 'package:mobile/services/crypto_service.dart';
import 'package:mobile/services/secure_store.dart';
import 'package:mobile/services/sync_repository.dart';
import 'package:mobile/services/turso_client.dart';

class _FakeSecureBackend implements SecureStorageBackend {
  final Map<String, String> _data = <String, String>{};

  @override
  Future<void> delete(String key) async => _data.remove(key);

  @override
  Future<String?> read(String key) async => _data[key];

  @override
  Future<void> write(String key, String value) async => _data[key] = value;
}

class _FakeAuthService implements LocalAuthService {
  _FakeAuthService({required this.succeed});

  bool succeed;
  int callCount = 0;

  @override
  Future<AuthAttemptResult> authenticate({
    required String localizedReason,
  }) async {
    callCount++;
    if (succeed) {
      return const AuthAttemptResult(authenticated: true);
    }
    return const AuthAttemptResult(
      authenticated: false,
      errorMessage: 'Doğrulama başarısız',
    );
  }
}

Future<SyncRepository> _buildMockRepo(
  SecureStore store,
  String masterKey,
) async {
  const crypto = CryptoService();
  final snapshotJson = utf8.encode(
    jsonEncode(<String, dynamic>{
      'schema_version': 1,
      'exported_at': '2026-11-26T10:00:00Z',
      'agency_profile': <String, dynamic>{'agency_name': 'KCM Test Acentesi'},
      'settings': <String, dynamic>{'monthly_target': 100000},
      'customers': <Map<String, dynamic>>[
        <String, dynamic>{
          'id': 1,
          'first_name': 'Ali',
          'last_name': 'Yılmaz',
          'debt': 1500.0,
        },
      ],
      'transactions': <dynamic>[],
      'external_policies': <dynamic>[],
      'policy_installments': <dynamic>[],
      'customer_documents': <dynamic>[],
      'exchange_rates': <dynamic>[],
    }),
  );
  final sha = crypto.sha256Hex(snapshotJson);
  final gz = Uint8List.fromList(gzip.encode(snapshotJson));
  final nonce = Uint8List.fromList(List<int>.filled(12, 3));
  final payload = await crypto.encryptBytes(
    nonce: nonce,
    plaintext: gz,
    masterKeyB64: masterKey,
  );

  final mockHttp = MockClient((_) async {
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
                    {'type': 'text', 'value': '2026-11-26T10:00:00Z'},
                    {'type': 'text', 'value': sha},
                    {'type': 'blob', 'base64': base64Encode(nonce)},
                    {'type': 'blob', 'base64': base64Encode(payload)},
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

  return SyncRepository(
    secureStore: store,
    clientFactory: (url, tok) => TursoClient(
      tursoUrl: url,
      readOnlyToken: tok,
      httpClient: mockHttp,
    ),
  );
}

Future<void> _settleRealAsync(WidgetTester tester) async {
  for (var i = 0; i < 20; i++) {
    await tester.pump(const Duration(milliseconds: 20));
    await tester.runAsync(
      () => Future<void>.delayed(const Duration(milliseconds: 25)),
    );
  }
  await tester.pumpAndSettle();
}

void main() {
  testWidgets(
      'LockGate blocks on failure, confirms pairing reset, unlocks to PairingScreen, pairs into HomeShell, and relocks on pause/resume',
      (WidgetTester tester) async {
    final auth = _FakeAuthService(succeed: false);
    final store = SecureStore(backend: _FakeSecureBackend());
    final masterKey = base64Url.encode(List<int>.filled(32, 9));
    await store.saveCredentials(
      tursoUrl: 'https://prepaired.turso.io',
      readOnlyToken: 'ro-pre',
      masterKey: masterKey,
    );

    final repo = await _buildMockRepo(store, masterKey);

    await tester.pumpWidget(
      KcmMuhasebeApp(
        secureStore: store,
        authService: auth,
        syncRepository: repo,
        enableCameraScanner: false,
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Güvenli Kasa Kilidi'), findsOneWidget);
    expect(find.text('Doğrulama başarısız'), findsOneWidget);

    // Cancel pairing reset confirmation keeps credentials intact
    await tester.tap(find.text('Eşleştirmeyi Sıfırla'));
    await tester.pumpAndSettle();
    expect(find.text('İptal'), findsOneWidget);
    expect(find.text('Sıfırla'), findsOneWidget);
    await tester.tap(find.text('İptal'));
    await tester.pumpAndSettle();
    expect(await store.hasCredentials(), isTrue);

    // Confirm pairing reset clears credentials
    await tester.tap(find.text('Eşleştirmeyi Sıfırla'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Sıfırla'));
    await tester.pumpAndSettle();
    expect(await store.hasCredentials(), isFalse);

    // Unlock -> goes to PairingScreen since credentials were reset
    auth.succeed = true;
    await tester.tap(find.text('Kilidi Aç'));
    await tester.pumpAndSettle();

    expect(find.text('Masaüstü ile Eşleştir'), findsOneWidget);

    final validQr = jsonEncode(<String, dynamic>{
      'turso_url': 'libsql://demo.turso.io',
      'read_only_token': 'ro-token',
      'master_key': masterKey,
    });
    await tester.enterText(find.byType(TextField), validQr);
    await tester.tap(find.text('Yapıştırılan QR Verisiyle Eşleştir'));
    await _settleRealAsync(tester);

    expect(find.text('KCM Muhasebe'), findsOneWidget);
    expect(find.text('BU AYKİ PRİM ÜRETİMİ'), findsOneWidget);
    expect(find.text('KCM TEST ACENTESİ'), findsOneWidget);

    final callsBeforePause = auth.callCount;
    auth.succeed = false;
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await _settleRealAsync(tester);
    expect(auth.callCount, greaterThan(callsBeforePause));
    expect(find.text('Güvenli Kasa Kilidi'), findsOneWidget);

    auth.succeed = true;
    await tester.tap(find.text('Kilidi Aç'));
    await _settleRealAsync(tester);
    expect(find.text('BU AYKİ PRİM ÜRETİMİ'), findsOneWidget);
  });
}
