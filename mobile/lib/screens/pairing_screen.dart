import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../services/crypto_service.dart';
import '../services/secure_store.dart';
import '../theme/swiss_ledger_theme.dart';

class PairingValidationException implements Exception {
  const PairingValidationException(this.message);

  final String message;

  @override
  String toString() => message;
}

/// Validates and parses the desktop QR pairing payload strictly per
/// `PROJECT.md § Interface Contracts #4`:
/// - Must be a JSON object with non-empty `turso_url`, `read_only_token`, `master_key`.
/// - MUST reject `read_write_token` / `rw_token` keys.
/// - MUST reject `http://` or non-HTTPS/libsql URLs.
/// - MUST verify `master_key` decodes via Base64URL to 32 bytes.
PairingCredentials parseAndValidatePairingQr(String rawQr) {
  final trimmed = rawQr.trim();
  if (trimmed.isEmpty) {
    throw const PairingValidationException('QR verisi boş.');
  }

  dynamic decoded;
  try {
    decoded = jsonDecode(trimmed);
  } on FormatException {
    throw const PairingValidationException('QR verisi geçerli JSON formatında değil.');
  }

  if (decoded is! Map) {
    throw const PairingValidationException('QR verisi bir JSON nesnesi olmalıdır.');
  }

  final map = Map<String, dynamic>.from(decoded);
  const forbiddenKeys = <String>{
    'read_write_token',
    'rw_token',
    'readwritetoken',
    'rwtoken',
  };
  for (final key in map.keys) {
    if (forbiddenKeys.contains(key.toString().trim().toLowerCase())) {
      throw const PairingValidationException(
        'Güvenlik ihlali: QR kodu Read-Write anahtarı içeremez.',
      );
    }
  }

  String readRequired(String key, String label) {
    final val = map[key];
    if (val is! String || val.trim().isEmpty) {
      throw PairingValidationException('Eksik veya geçersiz alan: $label ($key).');
    }
    return val.trim();
  }

  final tursoUrl = readRequired('turso_url', 'Turso URL');
  final readOnlyToken = readRequired('read_only_token', 'Read-Only Token');
  final masterKey = readRequired('master_key', 'Ana Anahtar');

  final uri = Uri.tryParse(tursoUrl);
  if (uri == null || uri.host.isEmpty) {
    throw const PairingValidationException('Geçersiz Turso sunucu adresi.');
  }
  final scheme = uri.scheme.toLowerCase();
  if (scheme != 'https' && scheme != 'libsql') {
    throw const PairingValidationException(
      'Yalnızca HTTPS veya libsql:// güvenli bağlantıları kabul edilir.',
    );
  }

  try {
    const CryptoService().decodeMasterKey(masterKey);
  } on FormatException {
    throw const PairingValidationException(
      'Geçersiz ana anahtar: 32 bayt Base64URL bekleniyor.',
    );
  }

  return PairingCredentials(
    tursoUrl: tursoUrl,
    readOnlyToken: readOnlyToken,
    masterKey: masterKey,
  );
}

class PairingScreen extends StatefulWidget {
  const PairingScreen({
    super.key,
    required this.secureStore,
    required this.onPaired,
    this.canUnpair = false,
    this.onUnpaired,
    this.enableCameraScanner = true,
  });

  final SecureStore secureStore;
  final VoidCallback onPaired;
  final bool canUnpair;
  final VoidCallback? onUnpaired;
  final bool enableCameraScanner;

  @override
  State<PairingScreen> createState() => _PairingScreenState();
}

class _PairingScreenState extends State<PairingScreen> {
  MobileScannerController? _scannerController;
  final TextEditingController _manualController = TextEditingController();
  bool _processing = false;
  String? _errorMessage;

  @override
  void initState() {
    super.initState();
    if (widget.enableCameraScanner) {
      _scannerController = MobileScannerController(autoStart: true);
    }
  }

  @override
  void dispose() {
    _scannerController?.dispose();
    _manualController.dispose();
    super.dispose();
  }

  Future<void> _handlePayload(String rawPayload) async {
    if (_processing) return;
    setState(() {
      _processing = true;
      _errorMessage = null;
    });

    try {
      final creds = parseAndValidatePairingQr(rawPayload);
      await widget.secureStore.saveCredentials(
        tursoUrl: creds.tursoUrl,
        readOnlyToken: creds.readOnlyToken,
        masterKey: creds.masterKey,
      );
      await _scannerController?.stop();
      if (!mounted) return;
      widget.onPaired();
    } on PairingValidationException catch (e) {
      if (!mounted) return;
      setState(() {
        _errorMessage = e.message;
        _processing = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _errorMessage = 'Eşleştirme kaydedilemedi: $e';
        _processing = false;
      });
    }
  }

  Future<void> _confirmUnpair() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Eşleştirmeyi Kaldır'),
        content: const Text(
          'Cihazdaki Turso okuma anahtarı ve şifreleme anahtarı silinecek. Devam edilsin mi?',
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: const Text('İptal'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(context).pop(true),
            child: const Text('Kaldır'),
          ),
        ],
      ),
    );
    if (confirmed == true) {
      await widget.secureStore.clearAll();
      if (!mounted) return;
      widget.onUnpaired?.call();
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.ledgerColors;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Masaüstü ile Eşleştir'),
        actions: <Widget>[
          if (widget.canUnpair)
            IconButton(
              tooltip: 'Eşleştirmeyi Kaldır',
              onPressed: _processing ? null : _confirmUnpair,
              icon: const Icon(Icons.link_off_rounded),
            ),
        ],
      ),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: <Widget>[
            Container(
              padding: const EdgeInsets.all(16),
              decoration: BoxDecoration(
                color: colors.bgSurface,
                borderRadius: BorderRadius.circular(10),
                border: Border.all(color: colors.border, width: 1),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    '1. MASAÜSTÜ QR KODUNU OKUTUN',
                    style: Theme.of(context)
                        .textTheme
                        .labelSmall
                        ?.copyWith(color: colors.accent),
                  ),
                  const SizedBox(height: 6),
                  Text(
                    'KCM Muhasebe masaüstü uygulamasında Ayarlar → Yedek & Güvenlik → '
                    'Mobil Eşleştirme QR penceresini açın ve kodu okutun.',
                    style: Theme.of(context)
                        .textTheme
                        .bodySmall
                        ?.copyWith(color: colors.textSecondary),
                  ),
                  const SizedBox(height: 14),
                  if (_scannerController != null) ...<Widget>[
                    ClipRRect(
                      borderRadius: BorderRadius.circular(8),
                      child: SizedBox(
                        height: 240,
                        width: double.infinity,
                        child: Stack(
                          fit: StackFit.expand,
                          children: <Widget>[
                            MobileScanner(
                              controller: _scannerController,
                              onDetect: (BarcodeCapture capture) {
                                final raw =
                                    capture.barcodes.firstOrNull?.rawValue;
                                if (raw != null && raw.isNotEmpty) {
                                  _handlePayload(raw);
                                }
                              },
                            ),
                            IgnorePointer(
                              child: Center(
                                child: Container(
                                  width: 170,
                                  height: 170,
                                  decoration: BoxDecoration(
                                    borderRadius: BorderRadius.circular(10),
                                    border: Border.all(
                                      color: colors.accent,
                                      width: 2,
                                    ),
                                  ),
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 10),
                    ValueListenableBuilder<MobileScannerState>(
                      valueListenable: _scannerController!,
                      builder: (context, state, _) {
                        final torchOn = state.torchState == TorchState.on;
                        final isBack =
                            state.cameraDirection == CameraFacing.back;
                        return Row(
                          children: <Widget>[
                            Expanded(
                              child: OutlinedButton.icon(
                                onPressed: () =>
                                    _scannerController?.toggleTorch(),
                                icon: Icon(
                                  torchOn
                                      ? Icons.flash_on_rounded
                                      : Icons.flash_off_rounded,
                                  size: 18,
                                ),
                                label: Text(torchOn ? 'Flaş Açık' : 'Flaş'),
                              ),
                            ),
                            const SizedBox(width: 10),
                            Expanded(
                              child: OutlinedButton.icon(
                                onPressed: () =>
                                    _scannerController?.switchCamera(),
                                icon: Icon(
                                  isBack
                                      ? Icons.camera_rear_rounded
                                      : Icons.camera_front_rounded,
                                  size: 18,
                                ),
                                label: const Text('Kamera Değiştir'),
                              ),
                            ),
                          ],
                        );
                      },
                    ),
                  ],
                ],
              ),
            ),
            if (_errorMessage != null) ...<Widget>[
              const SizedBox(height: 12),
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: colors.dangerSoft,
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(color: colors.danger, width: 1),
                ),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Icon(
                      Icons.warning_amber_rounded,
                      color: colors.danger,
                      size: 18,
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        _errorMessage!,
                        style: TextStyle(
                          fontSize: 13,
                          color: colors.danger,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ],
            const SizedBox(height: 14),
            Container(
              padding: const EdgeInsets.all(16),
              decoration: BoxDecoration(
                color: colors.bgSurface,
                borderRadius: BorderRadius.circular(10),
                border: Border.all(color: colors.border, width: 1),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    '2. MANUEL JSON YAPIŞTIR (OPSİYONEL)',
                    style: Theme.of(context)
                        .textTheme
                        .labelSmall
                        ?.copyWith(color: colors.textSecondary),
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: _manualController,
                    maxLines: 3,
                    style: monoStyle(fontSize: 12, color: colors.textPrimary),
                    decoration: const InputDecoration(
                      hintText:
                          '{"turso_url":"libsql://...","read_only_token":"...","master_key":"..."}',
                    ),
                  ),
                  const SizedBox(height: 12),
                  SizedBox(
                    width: double.infinity,
                    child: FilledButton(
                      onPressed: _processing
                          ? null
                          : () => _handlePayload(_manualController.text),
                      child: Text(
                        _processing
                            ? 'Doğrulanıyor...'
                            : 'Yapıştırılan QR Verisiyle Eşleştir',
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
