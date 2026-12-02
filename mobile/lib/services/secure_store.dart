import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

@immutable
class PairingCredentials {
  const PairingCredentials({
    required this.tursoUrl,
    required this.readOnlyToken,
    required this.masterKey,
    this.lastSyncAt,
    this.snapshotUpdatedAt,
  });

  final String tursoUrl;
  final String readOnlyToken;
  final String masterKey;
  final String? lastSyncAt;
  final String? snapshotUpdatedAt;
}

/// Abstract key-value secure storage backend for unit testability.
abstract interface class SecureStorageBackend {
  Future<String?> read(String key);
  Future<void> write(String key, String value);
  Future<void> delete(String key);
}

class FlutterSecureStorageBackend implements SecureStorageBackend {
  const FlutterSecureStorageBackend({
    this.storage = const FlutterSecureStorage(
      aOptions: AndroidOptions(),
    ),
  });

  final FlutterSecureStorage storage;

  @override
  Future<String?> read(String key) => storage.read(key: key);

  @override
  Future<void> write(String key, String value) =>
      storage.write(key: key, value: value);

  @override
  Future<void> delete(String key) => storage.delete(key: key);
}

/// Stores Turso pairing credentials and master key in Android Keystore via
/// `flutter_secure_storage` v11 (`const AndroidOptions()`).
class SecureStore {
  SecureStore({SecureStorageBackend? backend})
      : _backend = backend ?? const FlutterSecureStorageBackend();

  static const String keyTursoUrl = 'turso_url';
  static const String keyReadOnlyToken = 'read_only_token';
  static const String keyMasterKey = 'master_key';
  static const String keyLastSyncAt = 'last_sync_at';
  static const String keySnapshotUpdatedAt = 'snapshot_updated_at';

  final SecureStorageBackend _backend;

  Future<void> saveCredentials({
    required String tursoUrl,
    required String readOnlyToken,
    required String masterKey,
  }) async {
    await _backend.write(keyTursoUrl, tursoUrl.trim());
    await _backend.write(keyReadOnlyToken, readOnlyToken.trim());
    await _backend.write(keyMasterKey, masterKey.trim());
  }

  Future<PairingCredentials?> readCredentials() async {
    final url = await _backend.read(keyTursoUrl);
    final token = await _backend.read(keyReadOnlyToken);
    final masterKey = await _backend.read(keyMasterKey);
    if (url == null ||
        url.trim().isEmpty ||
        token == null ||
        token.trim().isEmpty ||
        masterKey == null ||
        masterKey.trim().isEmpty) {
      return null;
    }
    final lastSyncAt = await _backend.read(keyLastSyncAt);
    final snapshotUpdatedAt = await _backend.read(keySnapshotUpdatedAt);
    return PairingCredentials(
      tursoUrl: url.trim(),
      readOnlyToken: token.trim(),
      masterKey: masterKey.trim(),
      lastSyncAt: lastSyncAt,
      snapshotUpdatedAt: snapshotUpdatedAt,
    );
  }

  Future<bool> hasCredentials() async {
    return (await readCredentials()) != null;
  }

  Future<void> updateSyncTimestamps({
    required String lastSyncAt,
    String? snapshotUpdatedAt,
  }) async {
    await _backend.write(keyLastSyncAt, lastSyncAt);
    if (snapshotUpdatedAt != null && snapshotUpdatedAt.isNotEmpty) {
      await _backend.write(keySnapshotUpdatedAt, snapshotUpdatedAt);
    }
  }

  Future<void> clearAll() async {
    await _backend.delete(keyTursoUrl);
    await _backend.delete(keyReadOnlyToken);
    await _backend.delete(keyMasterKey);
    await _backend.delete(keyLastSyncAt);
    await _backend.delete(keySnapshotUpdatedAt);
  }
}
