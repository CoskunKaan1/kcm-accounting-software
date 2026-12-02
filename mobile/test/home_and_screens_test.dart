import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:file_saver/file_saver.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile/models/snapshot_models.dart';
import 'package:mobile/screens/home_shell.dart';
import 'package:mobile/screens/pdf_viewer_screen.dart';
import 'package:mobile/services/crypto_service.dart';
import 'package:mobile/services/secure_store.dart';
import 'package:mobile/services/sync_repository.dart';
import 'package:mobile/services/turso_client.dart';
import 'package:mobile/utils/ledger_analytics.dart';
import 'package:share_plus/share_plus.dart';

class _MemBackend implements SecureStorageBackend {
  final Map<String, String> _map = <String, String>{};

  @override
  Future<void> delete(String key) async => _map.remove(key);

  @override
  Future<String?> read(String key) async => _map[key];

  @override
  Future<void> write(String key, String value) async => _map[key] = value;
}

Future<({SyncRepository repo, SecureStore store, PairingCredentials creds, Uint8List pdfBytes})>
    _buildRichMockEnv() async {
  const crypto = CryptoService();
  final masterKey = base64Url.encode(List<int>.generate(32, (i) => i + 11));
  final store = SecureStore(backend: _MemBackend());
  await store.saveCredentials(
    tursoUrl: 'https://rich-test.turso.io',
    readOnlyToken: 'ro-rich-token',
    masterKey: masterKey,
  );
  final creds = (await store.readCredentials())!;

  final snapshotMap = <String, dynamic>{
    'schema_version': 1,
    'exported_at': '2026-11-26T09:00:00Z',
    'agency_profile': <String, dynamic>{
      'agency_name': 'KCM Sigorta Merkez',
      'agency_levha_no': 'T2026-001',
      'agency_phone': '02125550000',
    },
    'settings': <String, dynamic>{
      'monthly_target': 50000.0,
      'notification_days': 30,
      'critical_days': 7,
      'tcmb_rate_type': 'forex_selling',
    },
    'customers': <Map<String, dynamic>>[
      <String, dynamic>{
        'id': 1,
        'first_name': 'Çağrı',
        'last_name': 'ŞİMŞEK',
        'tc_no': '12345678901',
        'phone': '0532 111 22 33',
        'plate_no': '34IST123',
        'ruhsat_no': 'AA 123456',
        'debt': 3000.0,
      },
      <String, dynamic>{
        'id': 2,
        'first_name': 'İbrahim',
        'last_name': 'AYDIN',
        'tc_no': '98765432100',
        'phone': '0533 444 55 66',
        'plate_no': '06ANK99',
        'debt': -500.0,
      },
      <String, dynamic>{
        'id': 3,
        'first_name': 'Zeynep',
        'last_name': 'KAYA',
        'phone': '0544 777 88 99',
        'debt': 0.0,
      },
    ],
    'transactions': <Map<String, dynamic>>[
      // This month's policy sale (expense, non-adjustment) -> 10.000 TRY
      <String, dynamic>{
        'id': 101,
        'customer_id': 1,
        'amount': 10000.0,
        'transaction_type': 'expense',
        'payment_type': 'card',
        'date': '2026-11-10',
        'policy_type': 'Kasko',
        'insurance_company': 'Allianz Sigorta',
        'policy_no': 'POL-101',
        'plate_no': '34IST123',
        'end_date': '2026-12-01', // +5 days -> within 7G
        'is_adjustment': 0,
        'is_renewed': 0,
        'currency': 'USD',
        'original_amount': 300.0,
        'exchange_rate': 33.3333,
      },
      // Collection for policy 101 -> 7.000 TRY (remaining 3.000)
      <String, dynamic>{
        'id': 102,
        'customer_id': 1,
        'amount': 7000.0,
        'transaction_type': 'income',
        'payment_type': 'transfer',
        'date': '2026-11-12',
        'parent_transaction_id': 101,
      },
      // Adjustment tx should NOT count toward monthly production
      <String, dynamic>{
        'id': 103,
        'customer_id': 1,
        'amount': 99999.0,
        'transaction_type': 'expense',
        'payment_type': 'cash',
        'date': '2026-11-15',
        'is_adjustment': 1,
      },
      // Overdue unrenewed policy from previous month
      <String, dynamic>{
        'id': 104,
        'customer_id': 2,
        'amount': 2500.0,
        'transaction_type': 'expense',
        'payment_type': 'cash',
        'date': '2025-11-20',
        'policy_type': 'Trafik Sigortası',
        'insurance_company': 'Anadolu Sigorta',
        'policy_no': 'POL-104',
        'plate_no': '06ANK99',
        'end_date': '2026-11-20', // -6 days -> overdue
        'is_adjustment': 0,
        'is_renewed': 0,
      },
    ],
    'external_policies': <Map<String, dynamic>>[
      <String, dynamic>{
        'id': 201,
        'customer_name': 'Mehmet Demir',
        'phone': '0555 222 33 44',
        'plate_no': '35IZM35',
        'insurance_company': 'AXA Sigorta',
        'policy_type': 'Kasko',
        'policy_no': 'EXT-201',
        'end_date': '2026-12-16', // +20 days -> within 30G
        'premium': 14500.0,
        'is_renewed': 0,
        'pdf_rel_path': 'external/ext_201.pdf',
      },
    ],
    'policy_installments': <Map<String, dynamic>>[
      <String, dynamic>{
        'id': 301,
        'transaction_id': 101,
        'installment_no': 1,
        'due_date': '2026-12-10', // +14 days -> within 15G
        'amount': 3000.0,
        'is_paid': 0,
      },
    ],
    'customer_documents': <Map<String, dynamic>>[
      <String, dynamic>{
        'id': 401,
        'customer_id': 1,
        'transaction_id': 101,
        'doc_type': 'Poliçe PDF',
        'title': 'Kasko Poliçesi 2026',
        'file_name': 'kasko_2026.pdf',
        'rel_path': '1/kasko_2026.pdf',
        'file_size': 4096,
        'created_at': '2026-11-10T10:00:00Z',
      },
    ],
    'exchange_rates': <Map<String, dynamic>>[
      <String, dynamic>{
        'currency': 'USD',
        'forex_buying': 34.10,
        'forex_selling': 34.25,
        'banknote_selling': 34.40,
      },
      <String, dynamic>{
        'currency': 'EUR',
        'forex_buying': 36.10,
        'forex_selling': 36.35,
        'banknote_selling': 36.50,
      },
    ],
  };

  final snapBytes = utf8.encode(jsonEncode(snapshotMap));
  final snapSha = crypto.sha256Hex(snapBytes);
  final snapGz = Uint8List.fromList(gzip.encode(snapBytes));
  final snapNonce = Uint8List.fromList(List<int>.filled(12, 1));
  final snapCipher = await crypto.encryptBytes(
    nonce: snapNonce,
    plaintext: snapGz,
    masterKeyB64: masterKey,
  );

  final pdfBytes = Uint8List.fromList(utf8.encode('%PDF-1.4\nSample Policy PDF'));
  final pdfSha = crypto.sha256Hex(pdfBytes);
  final pdfNonce = Uint8List.fromList(List<int>.filled(12, 2));
  final pdfCipher = await crypto.encryptBytes(
    nonce: pdfNonce,
    plaintext: pdfBytes,
    masterKeyB64: masterKey,
  );
  final customerDocHash = crypto.hashRelPath('1/kasko_2026.pdf');
  final extDocHash = crypto.hashRelPath('external/ext_201.pdf');

  final mockHttp = MockClient((http.Request req) async {
    final body = jsonDecode(req.body) as Map<String, dynamic>;
    final stmt = (body['requests'] as List).first['stmt'] as Map<String, dynamic>;
    final sql = stmt['sql'] as String;
    final args = (stmt['args'] as List?) ?? const <dynamic>[];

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
                      {'type': 'text', 'value': '2026-11-26T09:00:00Z'},
                      {'type': 'text', 'value': snapSha},
                      {'type': 'blob', 'base64': base64Encode(snapNonce)},
                      {'type': 'blob', 'base64': base64Encode(snapCipher)},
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

    final reqHash = args.isNotEmpty ? args.first['value']?.toString() : '';
    final isKnownPdf = reqHash == customerDocHash || reqHash == extDocHash;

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
                  'rows': isKnownPdf
                      ? <dynamic>[
                          <dynamic>[
                            {'type': 'text', 'value': reqHash},
                            {'type': 'text', 'value': pdfSha},
                            {'type': 'integer', 'value': '1'},
                            {'type': 'integer', 'value': '${pdfBytes.length}'},
                            {'type': 'text', 'value': '2026-11-26T09:00:00Z'},
                          ],
                        ]
                      : <dynamic>[],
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
                    {'type': 'text', 'value': reqHash},
                    {'type': 'integer', 'value': '0'},
                    {'type': 'blob', 'base64': base64Encode(pdfNonce)},
                    {'type': 'blob', 'base64': base64Encode(pdfCipher)},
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
  return (repo: repo, store: store, creds: creds, pdfBytes: pdfBytes);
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
  final fixedNow = DateTime(2026, 11, 26, 12, 0);

  test('ledger_analytics computes dashboard KPIs, Turkish customer search, and renewals accurately', () {
    final snapshot = SnapshotPayload.fromJson(<String, dynamic>{
      'schema_version': 1,
      'exported_at': '2026-11-26T09:00:00Z',
      'agency_profile': <String, dynamic>{'agency_name': 'KCM'},
      'settings': <String, dynamic>{'monthly_target': 50000.0},
      'customers': <Map<String, dynamic>>[
        {'id': 1, 'first_name': 'Çağrı', 'last_name': 'ŞİMŞEK', 'debt': 3000.0},
        {'id': 2, 'first_name': 'İbrahim', 'last_name': 'AYDIN', 'debt': -500.0},
      ],
      'transactions': <Map<String, dynamic>>[
        {
          'id': 1,
          'customer_id': 1,
          'amount': 10000.0,
          'transaction_type': 'expense',
          'payment_type': 'card',
          'date': '2026-11-10',
          'end_date': '2026-12-01',
          'is_adjustment': 0,
          'is_renewed': 0,
        },
        {
          'id': 2,
          'customer_id': 1,
          'amount': 80000.0,
          'transaction_type': 'expense',
          'payment_type': 'cash',
          'date': '2026-11-11',
          'is_adjustment': 1,
        },
      ],
      'external_policies': <Map<String, dynamic>>[
        {
          'id': 5,
          'customer_name': 'Harici',
          'end_date': '2026-11-20',
          'premium': 5000.0,
          'is_renewed': 0,
        },
      ],
      'policy_installments': <Map<String, dynamic>>[
        {
          'id': 9,
          'transaction_id': 1,
          'installment_no': 1,
          'due_date': '2026-12-10',
          'amount': 3000.0,
          'is_paid': 0,
        },
      ],
      'customer_documents': const <dynamic>[],
      'exchange_rates': const <dynamic>[],
    });

    final metrics = computeDashboardMetrics(snapshot, now: fixedNow);
    expect(metrics.monthlyProduction, 10000.0);
    expect(metrics.targetPercent, 20);
    expect(metrics.totalReceivable, 3000.0);
    expect(metrics.totalPrepaid, 500.0);
    expect(metrics.netReceivable, 2500.0);
    expect(metrics.activeCustomerCount, 2);
    expect(metrics.overdueCount, 1);
    expect(metrics.within7DaysCount, 1);
    expect(metrics.within15DaysCount, 2);
    expect(metrics.within30DaysCount, 2);

    final matched = filterAndSortCustomers(snapshot.customers, query: 'İBRAHİM');
    expect(matched.map((c) => c.id), <int>[2]);
    final matchedTr = filterAndSortCustomers(snapshot.customers, query: 'şimşek');
    expect(matchedTr.map((c) => c.id), <int>[1]);
  });

  testWidgets('HomeShell 4-tab flow: Özet KPIs & theme toggle, Müşteriler Turkish search, Detay & PDF actions, Yenilemeler & PDF viewer', (WidgetTester tester) async {
    final env = await tester.runAsync(() => _buildRichMockEnv());
    final themeNotifier = ValueNotifier<ThemeMode>(ThemeMode.light);
    final launchedUris = <Uri>[];
    String? renderedPdfSource;
    final tempRoot = Directory(
      '${Directory.current.path}${Platform.pathSeparator}build${Platform.pathSeparator}test_tmp_home',
    )..createSync(recursive: true);
    addTearDown(() async {
      if (tempRoot.existsSync()) {
        tempRoot.deleteSync(recursive: true);
      }
      themeNotifier.dispose();
    });

    await tester.pumpWidget(
      ValueListenableBuilder<ThemeMode>(
        valueListenable: themeNotifier,
        builder: (context, mode, _) {
          return MaterialApp(
            themeMode: mode,
            theme: ThemeData.light(),
            darkTheme: ThemeData.dark(),
            home: HomeShell(
              credentials: env!.creds,
              secureStore: env.store,
              syncRepository: env.repo,
              themeModeNotifier: themeNotifier,
              nowProvider: () => fixedNow,
              urlLauncher: (Uri uri) async {
                launchedUris.add(uri);
                return true;
              },
              pdfViewerBuilder: (ctx, bytes, sourceName, controller) {
                renderedPdfSource = sourceName;
                return Center(child: Text('MOCK PDF: $sourceName (${bytes.length})'));
              },
              tempDirProvider: () async => tempRoot,
              onUnpaired: () {},
            ),
          );
        },
      ),
    );
    await _settleRealAsync(tester);

    // Tab 0: Özet
    expect(find.text('BU AYKİ PRİM ÜRETİMİ'), findsOneWidget);
    expect(find.text('₺ 10.000,00'), findsOneWidget);
    expect(find.text('₺ 3.000,00'), findsOneWidget);
    expect(find.text('TCMB USD'), findsOneWidget);

    // Theme toggle switches ThemeMode light -> dark
    await tester.tap(find.byTooltip('Koyu Tema'));
    await tester.pumpAndSettle();
    expect(themeNotifier.value, ThemeMode.dark);

    // Tab 1: Müşteriler + Turkish search
    await tester.tap(find.text('Müşteriler'));
    await tester.pumpAndSettle();
    expect(find.text('Çağrı ŞİMŞEK'), findsOneWidget);
    expect(find.text('İbrahim AYDIN'), findsOneWidget);

    await tester.enterText(
      find.byType(TextField),
      'çağrı',
    );
    await tester.pumpAndSettle();
    expect(find.text('Çağrı ŞİMŞEK'), findsOneWidget);
    expect(find.text('İbrahim AYDIN'), findsNothing);

    // Tapping customer opens Tab 2 (Detay & PDF) with selected customer
    await tester.tap(find.text('Çağrı ŞİMŞEK'));
    await tester.pumpAndSettle();

    expect(find.text('Poliçeler (1)'), findsOneWidget);
    expect(find.text('Hareketler (3)'), findsOneWidget);
    expect(find.text("Kayıtlı PDF'ler (1)"), findsOneWidget);
    expect(find.text('Kalan: ₺ 3.000,00'), findsOneWidget);
    expect(find.textContaining('Taksit 1'), findsOneWidget);

    // Call & WhatsApp actions
    await tester.tap(find.text('Ara'));
    await tester.pumpAndSettle();
    expect(launchedUris.last.scheme, 'tel');

    await tester.tap(find.text('WhatsApp'));
    await tester.pumpAndSettle();
    expect(find.text('WhatsApp Mesajı Hazırla'), findsOneWidget);
    await tester.tap(find.text('WhatsApp ile Gönder'));
    await tester.pumpAndSettle();
    expect(launchedUris.last.host, 'wa.me');
    expect(launchedUris.last.queryParameters['text'], contains('Çağrı ŞİMŞEK'));

    // Hareketler shows Turkish payment label
    await tester.tap(find.text('Hareketler (3)'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Havale / EFT'), findsOneWidget);

    // Kayıtlı PDF'ler opens PdfViewerScreen in memory
    await tester.tap(find.text("Kayıtlı PDF'ler (1)"));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Kasko Poliçesi 2026'));
    await _settleRealAsync(tester);
    expect(renderedPdfSource, 'kcm:1/kasko_2026.pdf');
    expect(find.textContaining('MOCK PDF: kcm:1/kasko_2026.pdf'), findsOneWidget);

    // Navigate back to HomeShell and inspect Tab 3: Yenilemeler
    await tester.pageBack();
    await _settleRealAsync(tester);
    await tester.tap(find.text('Yenilemeler'));
    await tester.pumpAndSettle();

    expect(find.text('İbrahim AYDIN'), findsOneWidget);
    await tester.tap(find.text('Gecikenler'));
    await tester.pumpAndSettle();
    expect(find.text('İbrahim AYDIN'), findsOneWidget);
    expect(find.text('Mehmet Demir'), findsNothing);

    await tester.tap(find.text('Dış Poliçeler'));
    await tester.pumpAndSettle();
    expect(find.text('Mehmet Demir'), findsOneWidget);

    await tester.tap(find.text('PDF Aç'));
    await _settleRealAsync(tester);
    expect(renderedPdfSource, 'kcm:external/ext_201.pdf');
  });

  testWidgets('PdfViewerScreen handles missing cloud PDF, cleans temp share files in finally, and strips .pdf on save', (WidgetTester tester) async {
    final env = (await tester.runAsync(() => _buildRichMockEnv()))!;
    final tempRoot = Directory(
      '${Directory.current.path}${Platform.pathSeparator}build${Platform.pathSeparator}test_tmp_pdf',
    )..createSync(recursive: true);
    final staleDir = Directory('${tempRoot.path}${Platform.pathSeparator}kcm_share${Platform.pathSeparator}stale')
      ..createSync(recursive: true);
    File('${staleDir.path}${Platform.pathSeparator}old.pdf').writeAsBytesSync(<int>[1, 2, 3]);

    addTearDown(() async {
      if (tempRoot.existsSync()) {
        tempRoot.deleteSync(recursive: true);
      }
    });

    await tester.runAsync(() => sweepTempPdfCache(tempDirProvider: () async => tempRoot));
    expect(staleDir.existsSync(), isFalse);

    // 1. Missing PDF -> PdfNotUploadedException ("henüz buluta yüklenmemiş")
    await tester.pumpWidget(
      MaterialApp(
        home: PdfViewerScreen(
          relPath: 'missing/not_uploaded.pdf',
          title: 'Eksik Belge',
          fileName: 'missing.pdf',
          syncRepository: env.repo,
          viewerBuilder: (_, bytes, sourceName, _) => Text(sourceName),
          tempDirProvider: () async => tempRoot,
        ),
      ),
    );
    await _settleRealAsync(tester);
    expect(find.text('PDF Henüz Buluta Yüklenmemiş'), findsOneWidget);
    expect(find.textContaining('henüz buluta yüklenmemiş'), findsOneWidget);

    // 2. Existing PDF -> share cleanup in finally + FileSaver .pdf stripping
    bool fileExistedDuringShare = false;
    String? savedBaseName;
    String? savedExt;

    await tester.pumpWidget(
      MaterialApp(
        home: PdfViewerScreen(
          relPath: '1/kasko_2026.pdf',
          title: 'Kasko Poliçesi',
          fileName: 'kasko_2026.PDF',
          syncRepository: env.repo,
          viewerBuilder: (_, bytes, sourceName, _) => Text('VIEWED:$sourceName'),
          tempDirProvider: () async => tempRoot,
          shareFn: (ShareParams params) async {
            final f = File(params.files!.single.path);
            fileExistedDuringShare = await f.exists();
            return const ShareResult('ok', ShareResultStatus.success);
          },
          saveFn: ({
            required String name,
            required Uint8List bytes,
            required String fileExtension,
            required bool includeExtension,
            required MimeType mimeType,
          }) async {
            savedBaseName = name;
            savedExt = fileExtension;
            return '/downloads/$name.$fileExtension';
          },
        ),
      ),
    );
    await _settleRealAsync(tester);
    expect(find.text('VIEWED:kcm:1/kasko_2026.pdf'), findsOneWidget);

    await tester.tap(find.text('WhatsApp Paylaş'));
    await _settleRealAsync(tester);
    expect(fileExistedDuringShare, isTrue);
    final kcmShareDir = Directory('${tempRoot.path}${Platform.pathSeparator}kcm_share');
    expect(kcmShareDir.existsSync(), isFalse);

    await tester.tap(find.text('Kaydet'));
    await tester.pumpAndSettle();
    expect(savedBaseName, 'kasko_2026');
    expect(savedExt, 'pdf');
    expect(find.text('PDF cihaza kaydedildi: kasko_2026.pdf'), findsOneWidget);
  });
}
