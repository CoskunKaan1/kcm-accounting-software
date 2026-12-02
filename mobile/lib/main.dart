import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../services/secure_store.dart';
import '../services/sync_repository.dart';
import '../theme/swiss_ledger_theme.dart';
import 'screens/home_shell.dart';
import 'screens/lock_screen.dart';
import 'screens/pairing_screen.dart';
import 'screens/pdf_viewer_screen.dart';
import 'widgets/swiss_ledger_widgets.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  unawaited(sweepTempPdfCache());
  runApp(KcmMuhasebeApp());
}

class KcmMuhasebeApp extends StatefulWidget {
  KcmMuhasebeApp({
    super.key,
    SecureStore? secureStore,
    this.authService,
    this.syncRepository,
    this.enableCameraScanner = true,
    this.initialThemeMode = ThemeMode.system,
    this.nowProvider,
    this.urlLauncher,
    this.pdfViewerBuilder,
    this.sharePdfFn,
    this.savePdfFn,
    this.tempDirProvider,
  }) : secureStore = secureStore ?? SecureStore();

  final SecureStore secureStore;
  final LocalAuthService? authService;
  final SyncRepository? syncRepository;
  final bool enableCameraScanner;
  final ThemeMode initialThemeMode;
  final DateTime Function()? nowProvider;
  final ExternalUrlLauncher? urlLauncher;
  final PdfViewerBuilder? pdfViewerBuilder;
  final SharePdfFn? sharePdfFn;
  final SavePdfFn? savePdfFn;
  final TempDirProvider? tempDirProvider;

  @override
  State<KcmMuhasebeApp> createState() => _KcmMuhasebeAppState();
}

class _KcmMuhasebeAppState extends State<KcmMuhasebeApp> {
  late final ValueNotifier<ThemeMode> _themeModeNotifier;

  @override
  void initState() {
    super.initState();
    _themeModeNotifier = ValueNotifier<ThemeMode>(widget.initialThemeMode);
  }

  @override
  void dispose() {
    _themeModeNotifier.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<ThemeMode>(
      valueListenable: _themeModeNotifier,
      builder: (BuildContext context, ThemeMode mode, _) {
        return MaterialApp(
          title: 'KCM Muhasebe',
          debugShowCheckedModeBanner: false,
          theme: buildSwissLedgerTheme(Brightness.light),
          darkTheme: buildSwissLedgerTheme(Brightness.dark),
          themeMode: mode,
          home: LockGate(
            authService: widget.authService,
            onResetPairing: () async {
              await widget.secureStore.clearAll();
            },
            child: _RootRouter(
              secureStore: widget.secureStore,
              syncRepository: widget.syncRepository,
              enableCameraScanner: widget.enableCameraScanner,
              themeModeNotifier: _themeModeNotifier,
              nowProvider: widget.nowProvider,
              urlLauncher: widget.urlLauncher,
              pdfViewerBuilder: widget.pdfViewerBuilder,
              sharePdfFn: widget.sharePdfFn,
              savePdfFn: widget.savePdfFn,
              tempDirProvider: widget.tempDirProvider,
            ),
          ),
        );
      },
    );
  }
}

class _RootRouter extends StatefulWidget {
  const _RootRouter({
    required this.secureStore,
    required this.enableCameraScanner,
    required this.themeModeNotifier,
    this.syncRepository,
    this.nowProvider,
    this.urlLauncher,
    this.pdfViewerBuilder,
    this.sharePdfFn,
    this.savePdfFn,
    this.tempDirProvider,
  });

  final SecureStore secureStore;
  final SyncRepository? syncRepository;
  final bool enableCameraScanner;
  final ValueNotifier<ThemeMode> themeModeNotifier;
  final DateTime Function()? nowProvider;
  final ExternalUrlLauncher? urlLauncher;
  final PdfViewerBuilder? pdfViewerBuilder;
  final SharePdfFn? sharePdfFn;
  final SavePdfFn? savePdfFn;
  final TempDirProvider? tempDirProvider;

  @override
  State<_RootRouter> createState() => _RootRouterState();
}

class _RootRouterState extends State<_RootRouter> {
  PairingCredentials? _credentials;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _loadCredentials();
  }

  Future<void> _loadCredentials() async {
    setState(() => _loading = true);
    final creds = await widget.secureStore.readCredentials();
    if (!mounted) return;
    setState(() {
      _credentials = creds;
      _loading = false;
    });
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) {
      return const Scaffold(
        body: Center(child: CircularProgressIndicator()),
      );
    }

    if (_credentials == null) {
      return PairingScreen(
        secureStore: widget.secureStore,
        enableCameraScanner: widget.enableCameraScanner,
        onPaired: _loadCredentials,
      );
    }

    return HomeShell(
      credentials: _credentials!,
      secureStore: widget.secureStore,
      syncRepository: widget.syncRepository,
      themeModeNotifier: widget.themeModeNotifier,
      nowProvider: widget.nowProvider,
      urlLauncher: widget.urlLauncher,
      pdfViewerBuilder: widget.pdfViewerBuilder,
      sharePdfFn: widget.sharePdfFn,
      savePdfFn: widget.savePdfFn,
      tempDirProvider: widget.tempDirProvider,
      onUnpaired: _loadCredentials,
    );
  }
}
