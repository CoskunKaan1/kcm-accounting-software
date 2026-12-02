import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

class TursoException implements Exception {
  const TursoException(this.message, {this.statusCode});

  final String message;
  final int? statusCode;

  @override
  String toString() =>
      statusCode == null ? 'TursoException: $message' : 'TursoException($statusCode): $message';
}

/// Typed argument for Turso Hrana HTTP v2 `/v2/pipeline`.
class HranaArg {
  const HranaArg._(this.json);

  final Map<String, dynamic> json;

  factory HranaArg.nullValue() => const HranaArg._({'type': 'null'});

  factory HranaArg.integer(int value) =>
      HranaArg._({'type': 'integer', 'value': value.toString()});

  factory HranaArg.float(double value) =>
      HranaArg._({'type': 'float', 'value': value});

  factory HranaArg.text(String value) =>
      HranaArg._({'type': 'text', 'value': value});

  factory HranaArg.blob(Uint8List bytes) =>
      HranaArg._({'type': 'blob', 'base64': base64Encode(bytes)});
}

class HranaStmt {
  const HranaStmt(this.sql, [this.args = const <HranaArg>[]]);

  final String sql;
  final List<HranaArg> args;

  Map<String, dynamic> toJson() => <String, dynamic>{
        'sql': sql,
        'args': args.map((a) => a.json).toList(growable: false),
      };
}

class RemoteSnapshotRow {
  const RemoteSnapshotRow({
    required this.id,
    required this.schemaVersion,
    required this.updatedAt,
    required this.sha256,
    required this.nonce,
    required this.payload,
  });

  final String id;
  final int schemaVersion;
  final String updatedAt;
  final String sha256;
  final Uint8List nonce;
  final Uint8List payload;
}

class RemotePdfMeta {
  const RemotePdfMeta({
    required this.pathHash,
    required this.sha256,
    required this.totalChunks,
    required this.sizeBytes,
    required this.updatedAt,
  });

  final String pathHash;
  final String sha256;
  final int totalChunks;
  final int sizeBytes;
  final String updatedAt;
}

class RemotePdfChunk {
  const RemotePdfChunk({
    required this.pathHash,
    required this.chunkIndex,
    required this.nonce,
    required this.payload,
  });

  final String pathHash;
  final int chunkIndex;
  final Uint8List nonce;
  final Uint8List payload;
}

/// Read-only Turso Hrana HTTP v2 (`/v2/pipeline`) client.
class TursoClient {
  TursoClient({
    required String tursoUrl,
    required String readOnlyToken,
    http.Client? httpClient,
    bool allowInsecureForTesting = false,
  })  : pipelineUri = normalizePipelineUri(
          tursoUrl,
          allowInsecureForTesting: allowInsecureForTesting,
        ),
        _readOnlyToken = readOnlyToken.trim(),
        _httpClient = httpClient ?? http.Client(),
        _ownsClient = httpClient == null {
    if (_readOnlyToken.isEmpty) {
      throw ArgumentError.value(readOnlyToken, 'readOnlyToken', 'Must not be empty.');
    }
  }

  final Uri pipelineUri;
  final String _readOnlyToken;
  final http.Client _httpClient;
  final bool _ownsClient;

  /// Normalizes `libsql://host` or `https://host` into `https://host/v2/pipeline`.
  /// Rejects `http://` unless [allowInsecureForTesting] is explicitly `true`.
  static Uri normalizePipelineUri(
    String rawUrl, {
    bool allowInsecureForTesting = false,
  }) {
    final trimmed = rawUrl.trim();
    if (trimmed.isEmpty) {
      throw const FormatException('Turso URL cannot be empty.');
    }

    final rewritten = trimmed.length >= 9 &&
            trimmed.substring(0, 9).toLowerCase() == 'libsql://'
        ? 'https://${trimmed.substring(9)}'
        : trimmed;

    final parsed = Uri.parse(rewritten);
    final scheme = parsed.scheme.toLowerCase();
    final isAllowedScheme =
        scheme == 'https' || (allowInsecureForTesting && scheme == 'http');
    if (!isAllowedScheme) {
      throw FormatException(
        'Unsupported Turso URL scheme "$scheme". Only HTTPS/libsql URLs are allowed.',
      );
    }
    if (parsed.host.isEmpty) {
      throw const FormatException('Turso URL must contain a valid host.');
    }

    var path = parsed.path;
    while (path.endsWith('/')) {
      path = path.substring(0, path.length - 1);
    }
    if (path.endsWith('/v2/pipeline')) {
      path = path.substring(0, path.length - '/v2/pipeline'.length);
    }
    final normalizedPath = '$path/v2/pipeline';

    return parsed.replace(
      scheme: scheme,
      path: normalizedPath,
      query: null,
      fragment: null,
    );
  }

  String _redactToken(String message) {
    if (_readOnlyToken.isEmpty) return message;
    return message.replaceAll(_readOnlyToken, '***');
  }

  Future<List<List<Map<String, dynamic>>>> executePipeline(
    List<HranaStmt> statements,
  ) async {
    final requests = <Map<String, dynamic>>[
      for (final stmt in statements)
        <String, dynamic>{
          'type': 'execute',
          'stmt': stmt.toJson(),
        },
      const <String, dynamic>{'type': 'close'},
    ];

    final http.Response response;
    try {
      response = await _httpClient
          .post(
            pipelineUri,
            headers: <String, String>{
              'Authorization': 'Bearer $_readOnlyToken',
              'Content-Type': 'application/json',
              'Accept': 'application/json',
            },
            body: jsonEncode(<String, dynamic>{'requests': requests}),
          )
          .timeout(const Duration(seconds: 20));
    } on TimeoutException {
      throw const TursoException(
        'Turso sunucusu zaman aşımına uğradı (20 sn). Lütfen bağlantınızı kontrol edin.',
      );
    } on TursoException {
      rethrow;
    } catch (e) {
      throw TursoException('Turso bağlantı hatası: ${_redactToken(e.toString())}');
    }

    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw TursoException(
        'HTTP ${response.statusCode}: ${_redactToken(response.body)}',
        statusCode: response.statusCode,
      );
    }

    final dynamic decoded;
    try {
      decoded = jsonDecode(response.body);
    } on FormatException catch (e) {
      throw TursoException(
        'Geçersiz Hrana JSON yanıtı: ${_redactToken(e.message)}',
      );
    }
    if (decoded is! Map<String, dynamic>) {
      throw const TursoException('Invalid Hrana response payload.');
    }
    final results = decoded['results'];
    if (results is! List) {
      throw const TursoException('Missing results array in Hrana response.');
    }

    final out = <List<Map<String, dynamic>>>[];
    for (var i = 0; i < statements.length; i++) {
      if (i >= results.length) {
        throw const TursoException('Hrana response shorter than request count.');
      }
      final item = results[i];
      if (item is! Map<String, dynamic>) {
        throw const TursoException('Invalid Hrana result item.');
      }
      final type = item['type']?.toString();
      if (type == 'error') {
        final err = item['error'];
        final msg = err is Map<String, dynamic>
            ? (err['message']?.toString() ?? 'Unknown Hrana error')
            : 'Unknown Hrana error';
        throw TursoException(_redactToken(msg));
      }
      if (type != 'ok') {
        throw TursoException('Unexpected Hrana result type: ${_redactToken(type.toString())}');
      }
      final innerResponse = item['response'] as Map<String, dynamic>?;
      final resultObj = innerResponse?['result'] as Map<String, dynamic>?;
      if (resultObj == null) {
        out.add(const <Map<String, dynamic>>[]);
        continue;
      }
      out.add(_decodeRows(resultObj));
    }
    return out;
  }

  Future<RemoteSnapshotRow?> fetchLatestSnapshot() async {
    final resultSets = await executePipeline(<HranaStmt>[
      HranaStmt(
        'SELECT id, schema_version, updated_at, sha256, nonce, payload '
        'FROM sync_snapshots WHERE id = ? LIMIT 1',
        <HranaArg>[HranaArg.text('latest')],
      ),
    ]);
    final rows = resultSets.first;
    if (rows.isEmpty) {
      return null;
    }
    final r = rows.first;
    final nonce = r['nonce'];
    final payload = r['payload'];
    if (nonce is! Uint8List || payload is! Uint8List) {
      throw const TursoException('Snapshot nonce/payload must be BLOB.');
    }
    return RemoteSnapshotRow(
      id: r['id']?.toString() ?? 'latest',
      schemaVersion: _requireInt(r['schema_version'], 'schema_version'),
      updatedAt: r['updated_at']?.toString() ?? '',
      sha256: r['sha256']?.toString() ?? '',
      nonce: nonce,
      payload: payload,
    );
  }

  Future<RemotePdfMeta?> fetchPdfMeta(String pathHash) async {
    final resultSets = await executePipeline(<HranaStmt>[
      HranaStmt(
        'SELECT path_hash, sha256, total_chunks, size_bytes, updated_at '
        'FROM encrypted_pdf_meta WHERE path_hash = ? LIMIT 1',
        <HranaArg>[HranaArg.text(pathHash)],
      ),
    ]);
    final rows = resultSets.first;
    if (rows.isEmpty) {
      return null;
    }
    final r = rows.first;
    return RemotePdfMeta(
      pathHash: r['path_hash']?.toString() ?? pathHash,
      sha256: r['sha256']?.toString() ?? '',
      totalChunks: _requireInt(r['total_chunks'], 'total_chunks'),
      sizeBytes: _requireInt(r['size_bytes'], 'size_bytes'),
      updatedAt: r['updated_at']?.toString() ?? '',
    );
  }

  Future<List<RemotePdfChunk>> fetchPdfChunks(String pathHash) async {
    final resultSets = await executePipeline(<HranaStmt>[
      HranaStmt(
        'SELECT path_hash, chunk_index, nonce, payload '
        'FROM encrypted_pdf_chunks WHERE path_hash = ? ORDER BY chunk_index ASC',
        <HranaArg>[HranaArg.text(pathHash)],
      ),
    ]);
    final rows = resultSets.first;
    final chunks = <RemotePdfChunk>[];
    for (final r in rows) {
      final nonce = r['nonce'];
      final payload = r['payload'];
      if (nonce is! Uint8List || payload is! Uint8List) {
        throw const TursoException('PDF chunk nonce/payload must be BLOB.');
      }
      chunks.add(
        RemotePdfChunk(
          pathHash: r['path_hash']?.toString() ?? pathHash,
          chunkIndex: _requireInt(r['chunk_index'], 'chunk_index'),
          nonce: nonce,
          payload: payload,
        ),
      );
    }
    return chunks;
  }

  void close() {
    if (_ownsClient) {
      _httpClient.close();
    }
  }

  static List<Map<String, dynamic>> _decodeRows(Map<String, dynamic> resultObj) {
    final colsRaw = resultObj['cols'];
    final rowsRaw = resultObj['rows'];
    if (colsRaw is! List || rowsRaw is! List) {
      return const <Map<String, dynamic>>[];
    }
    final colNames = <String>[
      for (final c in colsRaw)
        if (c is Map<String, dynamic>) (c['name']?.toString() ?? '') else '',
    ];

    final out = <Map<String, dynamic>>[];
    for (final row in rowsRaw) {
      if (row is! List) continue;
      final map = <String, dynamic>{};
      for (var i = 0; i < colNames.length && i < row.length; i++) {
        map[colNames[i]] = _decodeCell(row[i]);
      }
      out.add(map);
    }
    return out;
  }

  static dynamic _decodeCell(dynamic cell) {
    if (cell is! Map<String, dynamic>) {
      return cell;
    }
    final type = cell['type']?.toString();
    switch (type) {
      case 'null':
        return null;
      case 'integer':
        final raw = cell['value'];
        if (raw is int) return raw;
        return int.parse(raw.toString());
      case 'float':
        final raw = cell['value'];
        if (raw is num) return raw.toDouble();
        return double.parse(raw.toString());
      case 'text':
        return cell['value']?.toString();
      case 'blob':
        final b64 = cell['base64']?.toString() ?? '';
        return Uint8List.fromList(base64.decode(base64.normalize(b64)));
      default:
        return cell['value'];
    }
  }

  static int _requireInt(dynamic value, String field) {
    if (value is int) return value;
    if (value is num) return value.toInt();
    final parsed = int.tryParse(value?.toString() ?? '');
    if (parsed == null) {
      throw TursoException('Invalid integer field "$field": $value');
    }
    return parsed;
  }
}
