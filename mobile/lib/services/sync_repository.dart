import 'dart:typed_data';

import '../models/snapshot_models.dart';
import 'crypto_service.dart';
import 'secure_store.dart';
import 'turso_client.dart';

class SyncNotPairedException implements Exception {
  const SyncNotPairedException();

  @override
  String toString() => 'Cihaz henüz eşleştirilmemiş.';
}

class PdfNotUploadedException extends TursoException {
  const PdfNotUploadedException([
    super.message =
        'Bu PDF dosyası henüz buluta yüklenmemiş. Lütfen masaüstü uygulamadan bulut eşitlemesi yapın.',
  ]);
}

class SyncedSnapshotResult {
  const SyncedSnapshotResult({
    required this.snapshot,
    required this.remoteUpdatedAt,
    required this.syncedAt,
  });

  final SnapshotPayload snapshot;
  final String remoteUpdatedAt;
  final String syncedAt;
}

typedef TursoClientFactory = TursoClient Function(
  String tursoUrl,
  String readOnlyToken,
);

/// Coordinates secure credentials, Turso Hrana v2 fetches, and AES-256-GCM
/// in-memory decryption for snapshots and chunked PDFs.
class SyncRepository {
  SyncRepository({
    required this.secureStore,
    this.cryptoService = const CryptoService(),
    TursoClientFactory? clientFactory,
  }) : _clientFactory = clientFactory ?? _defaultClientFactory;

  final SecureStore secureStore;
  final CryptoService cryptoService;
  final TursoClientFactory _clientFactory;

  static TursoClient _defaultClientFactory(
    String tursoUrl,
    String readOnlyToken,
  ) {
    return TursoClient(
      tursoUrl: tursoUrl,
      readOnlyToken: readOnlyToken,
    );
  }

  /// Downloads `sync_snapshots` (`id = 'latest'`), verifies SHA-256, decrypts and
  /// gunzips in a background isolate, parses [SnapshotPayload], and records sync timestamps.
  Future<SyncedSnapshotResult> fetchAndDecryptSnapshot() async {
    final creds = await secureStore.readCredentials();
    if (creds == null) {
      throw const SyncNotPairedException();
    }

    final client = _clientFactory(creds.tursoUrl, creds.readOnlyToken);
    try {
      final row = await client.fetchLatestSnapshot();
      if (row == null) {
        throw const TursoException('Bulutta henüz senkronize edilmiş veri bulunamadı.');
      }
      final expectedSha = row.sha256.trim();
      if (expectedSha.isEmpty) {
        throw const FormatException('Anlık görüntü SHA-256 özeti eksik.');
      }

      final jsonMap = await cryptoService.decryptSnapshot(
        nonce: row.nonce,
        payload: row.payload,
        masterKeyB64: creds.masterKey,
        expectedSha256: expectedSha,
      );
      final snapshot = SnapshotPayload.fromJson(jsonMap);
      final syncedAt = DateTime.now().toUtc().toIso8601String();
      await secureStore.updateSyncTimestamps(
        lastSyncAt: syncedAt,
        snapshotUpdatedAt: row.updatedAt,
      );

      return SyncedSnapshotResult(
        snapshot: snapshot,
        remoteUpdatedAt: row.updatedAt,
        syncedAt: syncedAt,
      );
    } finally {
      client.close();
    }
  }

  /// Fetches chunked encrypted PDF by [relPath], decrypts every chunk strictly
  /// in memory, validates contiguous chunk indices `0..totalChunks-1`, and
  /// verifies the full reassembled PDF SHA-256 against `encrypted_pdf_meta.sha256`.
  Future<Uint8List> fetchAndDecryptPdf(String relPath) async {
    final creds = await secureStore.readCredentials();
    if (creds == null) {
      throw const SyncNotPairedException();
    }

    final keyBytes = cryptoService.decodeMasterKey(creds.masterKey);
    final pathHash = cryptoService.hashRelPath(relPath);
    final client = _clientFactory(creds.tursoUrl, creds.readOnlyToken);

    try {
      final meta = await client.fetchPdfMeta(pathHash);
      if (meta == null) {
        throw const PdfNotUploadedException();
      }
      if (meta.totalChunks < 0) {
        throw TursoException('Geçersiz PDF parça sayısı: ${meta.totalChunks}');
      }

      final chunks = await client.fetchPdfChunks(pathHash);
      if (chunks.length != meta.totalChunks) {
        throw TursoException(
          'Eksik PDF parçası: ${chunks.length}/${meta.totalChunks} alındı.',
        );
      }

      final builder = BytesBuilder(copy: false);
      for (var expectedIdx = 0; expectedIdx < meta.totalChunks; expectedIdx++) {
        final chunk = chunks[expectedIdx];
        if (chunk.chunkIndex != expectedIdx) {
          throw TursoException(
            'PDF parça sırası bozuk: beklenen $expectedIdx, gelen ${chunk.chunkIndex}.',
          );
        }
        final plainChunk = await cryptoService.decryptBytesWithKey(
          nonce: chunk.nonce,
          payload: chunk.payload,
          keyBytes: keyBytes,
        );
        builder.add(plainChunk);
      }

      final pdfBytes = builder.takeBytes();
      final actualSha = cryptoService.sha256Hex(pdfBytes);
      final expectedSha = meta.sha256.trim().toLowerCase();
      if (expectedSha.isEmpty || actualSha != expectedSha) {
        throw FormatException(
          'PDF SHA-256 doğrulaması başarısız: beklenen $expectedSha, alınan $actualSha.',
        );
      }
      if (meta.sizeBytes > 0 && pdfBytes.length != meta.sizeBytes) {
        throw FormatException(
          'PDF boyut doğrulaması başarısız: beklenen ${meta.sizeBytes}, alınan ${pdfBytes.length}.',
        );
      }
      return pdfBytes;
    } finally {
      client.close();
    }
  }
}
