import 'dart:convert';
import 'dart:io';
import 'dart:isolate';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:cryptography/cryptography.dart';

/// Cryptographic utilities interoperable with desktop `utils/crypto_sync.py`.
///
/// Wire contract (`PROJECT.md § Interface Contracts #1`):
/// - Master key: 32 random bytes encoded as Base64URL.
/// - AES-256-GCM: 12-byte nonce, empty AAD, `payload = ciphertext || tag_16`.
/// - Path hash: `rel_path.replace('\\', '/').trim()`, strip leading `/`,
///   UTF-8 lowercase hex SHA-256.
/// - Chunk size: 524,288 bytes (512 KB).
class CryptoService {
  const CryptoService();

  static const int chunkSize = 524288;
  static const int keyLengthBytes = 32;
  static const int nonceLengthBytes = 12;
  static const int macLengthBytes = 16;

  /// Decodes a Base64URL-encoded 256-bit master key and validates 32-byte length.
  Uint8List decodeMasterKey(String keyB64) {
    final trimmed = keyB64.trim();
    if (trimmed.isEmpty) {
      throw const FormatException('Master key cannot be empty.');
    }
    final normalized = base64Url.normalize(trimmed);
    final decoded = Uint8List.fromList(base64Url.decode(normalized));
    if (decoded.length != keyLengthBytes) {
      throw FormatException(
        'Master key must decode to $keyLengthBytes bytes, got ${decoded.length}.',
      );
    }
    return decoded;
  }

  /// Computes lowercase hex SHA-256 of [bytes].
  String sha256Hex(List<int> bytes) {
    return sha256.convert(bytes).toString();
  }

  /// Normalizes a relative document/policy path and returns its lowercase hex SHA-256.
  String hashRelPath(String relPath) {
    final normalized = relPath
        .replaceAll('\\', '/')
        .trim()
        .replaceFirst(RegExp(r'^/+'), '');
    if (normalized.isEmpty) {
      throw const FormatException('Relative path cannot be empty.');
    }
    return sha256Hex(utf8.encode(normalized));
  }

  /// Decrypts an AES-256-GCM [payload] (`ciphertext || tag_16`) using [nonce]
  /// and a Base64URL [masterKeyB64].
  Future<Uint8List> decryptBytes({
    required Uint8List nonce,
    required Uint8List payload,
    required String masterKeyB64,
  }) {
    final keyBytes = decodeMasterKey(masterKeyB64);
    return decryptBytesWithKey(
      nonce: nonce,
      payload: payload,
      keyBytes: keyBytes,
    );
  }

  /// Decrypts an AES-256-GCM [payload] (`ciphertext || tag_16`) using [nonce]
  /// and raw 32-byte [keyBytes].
  Future<Uint8List> decryptBytesWithKey({
    required Uint8List nonce,
    required Uint8List payload,
    required Uint8List keyBytes,
  }) {
    return _decryptAesGcm(nonce: nonce, payload: payload, keyBytes: keyBytes);
  }

  /// Encrypts [plaintext] using AES-256-GCM with [nonce] and [masterKeyB64],
  /// returning `ciphertext || tag_16`.
  Future<Uint8List> encryptBytes({
    required Uint8List nonce,
    required Uint8List plaintext,
    required String masterKeyB64,
  }) async {
    final keyBytes = decodeMasterKey(masterKeyB64);
    if (nonce.length != nonceLengthBytes) {
      throw FormatException(
        'Nonce must be $nonceLengthBytes bytes, got ${nonce.length}.',
      );
    }
    final algorithm = AesGcm.with256bits();
    final secretBox = await algorithm.encrypt(
      plaintext,
      secretKey: SecretKey(keyBytes),
      nonce: nonce,
    );
    return Uint8List.fromList(<int>[
      ...secretBox.cipherText,
      ...secretBox.mac.bytes,
    ]);
  }

  /// Decrypts, gunzips, verifies optional [expectedSha256], and parses a JSON
  /// snapshot off the main UI isolate via [Isolate.run].
  Future<Map<String, dynamic>> decryptSnapshot({
    required Uint8List nonce,
    required Uint8List payload,
    required String masterKeyB64,
    String? expectedSha256,
  }) async {
    final keyBytes = decodeMasterKey(masterKeyB64);
    if (nonce.length != nonceLengthBytes) {
      throw FormatException(
        'Nonce must be $nonceLengthBytes bytes, got ${nonce.length}.',
      );
    }
    if (payload.length < macLengthBytes) {
      throw FormatException(
        'Ciphertext payload too short (${payload.length} bytes).',
      );
    }

    final expectedNorm = expectedSha256?.trim().toLowerCase();

    return Isolate.run(() async {
      final compressed = await _decryptAesGcm(
        nonce: nonce,
        payload: payload,
        keyBytes: keyBytes,
      );
      final uncompressed = gzip.decode(compressed);
      if (expectedNorm != null && expectedNorm.isNotEmpty) {
        final actualSha = sha256.convert(uncompressed).toString();
        if (actualSha != expectedNorm) {
          throw FormatException(
            'Snapshot SHA-256 mismatch: expected $expectedNorm, got $actualSha.',
          );
        }
      }
      final jsonStr = utf8.decode(uncompressed);
      final decoded = jsonDecode(jsonStr);
      if (decoded is! Map<String, dynamic>) {
        throw const FormatException('Snapshot JSON root must be an object.');
      }
      return decoded;
    });
  }

  static Future<Uint8List> _decryptAesGcm({
    required Uint8List nonce,
    required Uint8List payload,
    required Uint8List keyBytes,
  }) async {
    if (keyBytes.length != keyLengthBytes) {
      throw FormatException(
        'Master key must be $keyLengthBytes bytes, got ${keyBytes.length}.',
      );
    }
    if (nonce.length != nonceLengthBytes) {
      throw FormatException(
        'Nonce must be $nonceLengthBytes bytes, got ${nonce.length}.',
      );
    }
    if (payload.length < macLengthBytes) {
      throw FormatException(
        'Ciphertext payload must be at least $macLengthBytes bytes, got ${payload.length}.',
      );
    }

    final splitAt = payload.length - macLengthBytes;
    final cipherText = payload.sublist(0, splitAt);
    final tag = payload.sublist(splitAt);
    final algorithm = AesGcm.with256bits();
    final secretBox = SecretBox(
      cipherText,
      nonce: nonce,
      mac: Mac(tag),
    );
    final plain = await algorithm.decrypt(
      secretBox,
      secretKey: SecretKey(keyBytes),
    );
    return Uint8List.fromList(plain);
  }
}
