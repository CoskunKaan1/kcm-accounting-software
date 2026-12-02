import 'package:flutter/services.dart';
import 'package:local_auth/local_auth.dart';
import 'package:material_ui/material_ui.dart';

import '../theme/swiss_ledger_theme.dart';

class AuthAttemptResult {
  const AuthAttemptResult({
    required this.authenticated,
    this.errorMessage,
  });

  final bool authenticated;
  final String? errorMessage;
}

/// Abstraction over `local_auth` v3 for deterministic testing.
abstract interface class LocalAuthService {
  Future<AuthAttemptResult> authenticate({required String localizedReason});
}

class DeviceLocalAuthService implements LocalAuthService {
  DeviceLocalAuthService({LocalAuthentication? auth})
      : _auth = auth ?? LocalAuthentication();

  final LocalAuthentication _auth;

  @override
  Future<AuthAttemptResult> authenticate({
    required String localizedReason,
  }) async {
    try {
      final canCheckBiometrics = await _auth.canCheckBiometrics;
      final isSupported = await _auth.isDeviceSupported();
      if (!canCheckBiometrics && !isSupported) {
        return const AuthAttemptResult(
          authenticated: false,
          errorMessage:
              'Cihazda biyometrik doğrulama veya ekran kilidi tanımlı değil.',
        );
      }

      final ok = await _auth.authenticate(
        localizedReason: localizedReason,
        biometricOnly: false,
        persistAcrossBackgrounding: true,
      );
      if (ok) {
        return const AuthAttemptResult(authenticated: true);
      }
      return const AuthAttemptResult(
        authenticated: false,
        errorMessage: 'Kimlik doğrulama iptal edildi.',
      );
    } on LocalAuthException catch (e) {
      return AuthAttemptResult(
        authenticated: false,
        errorMessage: _mapLocalAuthException(e),
      );
    } on PlatformException catch (e) {
      return AuthAttemptResult(
        authenticated: false,
        errorMessage: e.message ?? 'Cihaz kimlik doğrulaması başlatılamadı.',
      );
    }
  }

  static String _mapLocalAuthException(LocalAuthException e) {
    switch (e.code) {
      case LocalAuthExceptionCode.noCredentialsSet:
      case LocalAuthExceptionCode.noBiometricsEnrolled:
        return 'Cihazınızda PIN, desen veya biyometrik kilit ayarlanmamış.';
      case LocalAuthExceptionCode.noBiometricHardware:
      case LocalAuthExceptionCode.biometricHardwareTemporarilyUnavailable:
        return 'Biyometrik donanım kullanılamıyor. Cihaz kilidinizi kontrol edin.';
      case LocalAuthExceptionCode.temporaryLockout:
      case LocalAuthExceptionCode.biometricLockout:
        return 'Çok fazla başarısız deneme. Lütfen biraz bekleyip tekrar deneyin.';
      case LocalAuthExceptionCode.userCanceled:
      case LocalAuthExceptionCode.systemCanceled:
        return 'Kimlik doğrulama iptal edildi.';
      default:
        return e.description ?? 'Kimlik doğrulama başarısız (${e.code.name}).';
    }
  }
}

/// Protects the application on cold start and whenever returning from background.
class LockGate extends StatefulWidget {
  const LockGate({
    super.key,
    required this.child,
    this.authService,
    this.onResetPairing,
  });

  final Widget child;
  final LocalAuthService? authService;
  final Future<void> Function()? onResetPairing;

  @override
  State<LockGate> createState() => _LockGateState();
}

class _LockGateState extends State<LockGate> with WidgetsBindingObserver {
  late final LocalAuthService _authService;
  bool _unlocked = false;
  bool _isAuthenticating = false;
  bool _relockOnResume = false;
  String? _errorMessage;

  @override
  void initState() {
    super.initState();
    _authService = widget.authService ?? DeviceLocalAuthService();
    WidgetsBinding.instance.addObserver(this);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        _authenticate();
      }
    });
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (!_isAuthenticating &&
        (state == AppLifecycleState.paused ||
            state == AppLifecycleState.hidden)) {
      if (_unlocked) {
        setState(() {
          _unlocked = false;
          _relockOnResume = true;
          _errorMessage = null;
        });
      } else {
        _relockOnResume = true;
      }
      return;
    }

    if (state == AppLifecycleState.resumed &&
        _relockOnResume &&
        !_isAuthenticating) {
      _relockOnResume = false;
      _authenticate();
    }
  }

  Future<void> _authenticate() async {
    if (_isAuthenticating) return;
    setState(() {
      _isAuthenticating = true;
      _errorMessage = null;
    });

    final result = await _authService.authenticate(
      localizedReason: 'KCM Muhasebe verilerine erişmek için kilidi açın.',
    );

    if (!mounted) return;
    setState(() {
      _isAuthenticating = false;
      _unlocked = result.authenticated;
      _errorMessage = result.authenticated ? null : result.errorMessage;
    });
  }

  Future<void> _confirmResetPairing() async {
    if (widget.onResetPairing == null) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (BuildContext dialogContext) => AlertDialog(
        title: const Text('Eşleştirmeyi Sıfırla'),
        content: const Text(
          'Bu cihazdaki Turso bağlantı bilgileri ve şifreleme anahtarları silinecek. '
          'Yeniden erişim için masaüstü uygulamadan QR kodu okutmanız gerekecek. Devam edilsin mi?',
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('İptal'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Sıfırla'),
          ),
        ],
      ),
    );
    if (confirmed == true) {
      await widget.onResetPairing!.call();
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Eşleştirme sıfırlandı. Kilidi açtığınızda yeni QR kodu okutabilirsiniz.',
          ),
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_unlocked) {
      return widget.child;
    }

    final colors = context.ledgerColors;
    return Scaffold(
      backgroundColor: colors.bgCanvas,
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 400),
              child: Container(
                decoration: BoxDecoration(
                  color: colors.bgSurface,
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: colors.border, width: 1),
                ),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: <Widget>[
                    Container(
                      height: 4,
                      decoration: BoxDecoration(
                        color: colors.accent,
                        borderRadius: const BorderRadius.vertical(
                          top: Radius.circular(9),
                        ),
                      ),
                    ),
                    Padding(
                      padding: const EdgeInsets.all(24),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Row(
                            children: <Widget>[
                              Container(
                                width: 44,
                                height: 44,
                                decoration: BoxDecoration(
                                  color: colors.accentSoft,
                                  borderRadius: BorderRadius.circular(8),
                                  border: Border.all(
                                    color: colors.border,
                                    width: 1,
                                  ),
                                ),
                                child: Icon(
                                  Icons.lock_outline_rounded,
                                  color: colors.accent,
                                  size: 22,
                                ),
                              ),
                              const SizedBox(width: 14),
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: <Widget>[
                                    Text(
                                      'KCM MUHASEBE',
                                      style: Theme.of(context)
                                          .textTheme
                                          .labelSmall
                                          ?.copyWith(color: colors.accent),
                                    ),
                                    const SizedBox(height: 2),
                                    Text(
                                      'Güvenli Kasa Kilidi',
                                      style: Theme.of(context)
                                          .textTheme
                                          .titleLarge,
                                    ),
                                  ],
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 16),
                          Text(
                            'Müşteri kayıtları, poliçeler ve şifreli PDF belgeleri '
                            'yalnızca cihaz doğrulaması sonrasında bellekte çözülür.',
                            style: Theme.of(context)
                                .textTheme
                                .bodyMedium
                                ?.copyWith(color: colors.textSecondary),
                          ),
                          if (_errorMessage != null) ...<Widget>[
                            const SizedBox(height: 16),
                            Container(
                              padding: const EdgeInsets.all(12),
                              decoration: BoxDecoration(
                                color: colors.dangerSoft,
                                borderRadius: BorderRadius.circular(8),
                                border: Border.all(
                                  color: colors.danger,
                                  width: 1,
                                ),
                              ),
                              child: Row(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: <Widget>[
                                  Icon(
                                    Icons.error_outline_rounded,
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
                          const SizedBox(height: 20),
                          SizedBox(
                            width: double.infinity,
                            child: FilledButton.icon(
                              onPressed:
                                  _isAuthenticating ? null : _authenticate,
                              icon: _isAuthenticating
                                  ? const SizedBox(
                                      width: 16,
                                      height: 16,
                                      child: CircularProgressIndicator(
                                        strokeWidth: 2,
                                        color: Colors.white,
                                      ),
                                    )
                                  : const Icon(Icons.fingerprint_rounded),
                              label: Text(
                                _isAuthenticating
                                    ? 'Doğrulanıyor...'
                                    : 'Kilidi Aç',
                              ),
                            ),
                          ),
                          if (widget.onResetPairing != null) ...<Widget>[
                            const SizedBox(height: 12),
                            SizedBox(
                              width: double.infinity,
                              child: OutlinedButton(
                                onPressed: _isAuthenticating
                                    ? null
                                    : _confirmResetPairing,
                                child: const Text('Eşleştirmeyi Sıfırla'),
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
