import 'dart:io';
import 'dart:typed_data';

import 'package:file_saver/file_saver.dart';
import 'package:material_ui/material_ui.dart';
import 'package:path_provider/path_provider.dart';
import 'package:share_plus/share_plus.dart';
import 'package:syncfusion_flutter_pdfviewer/pdfviewer.dart';

import '../services/sync_repository.dart';
import '../services/turso_client.dart';
import '../theme/swiss_ledger_theme.dart';
import '../utils/tr_utils.dart';
import '../widgets/swiss_ledger_widgets.dart';

typedef PdfViewerBuilder = Widget Function(
  BuildContext context,
  Uint8List pdfBytes,
  String sourceName,
  PdfViewerController controller,
);

typedef SharePdfFn = Future<ShareResult> Function(ShareParams params);

typedef SavePdfFn = Future<String?> Function({
  required String name,
  required Uint8List bytes,
  required String fileExtension,
  required bool includeExtension,
  required MimeType mimeType,
});

typedef TempDirProvider = Future<Directory> Function();

/// Strips path separators, unsafe filename characters, and ensures `.pdf`.
String sanitizePdfFileName(String rawName, {String fallback = 'belge.pdf'}) {
  final base = rawName.split(RegExp(r'[/\\]')).last.trim();
  final cleaned = base
      .replaceAll(RegExp(r'[^\w\-. ÇçĞğİıÖöŞşÜü]'), '_')
      .replaceAll(RegExp(r'\s+'), '_')
      .trim();
  if (cleaned.isEmpty || cleaned == '.' || cleaned == '..') {
    return fallback;
  }
  if (cleaned.toLowerCase().endsWith('.pdf')) {
    return cleaned;
  }
  return '$cleaned.pdf';
}

/// Strips trailing `.pdf` (case-insensitive) so `FileSaver.saveAs(..., fileExtension: 'pdf')`
/// never produces `.pdf.pdf`.
String stripPdfExtension(String fileName) {
  final safe = sanitizePdfFileName(fileName);
  if (safe.toLowerCase().endsWith('.pdf') && safe.length > 4) {
    return safe.substring(0, safe.length - 4);
  }
  return safe;
}

/// Best-effort cleanup of transient decrypted PDF share directories (`kcm_share`
/// and `share_plus`). Safe to call on app startup and viewer dispose.
Future<void> sweepTempPdfCache({TempDirProvider? tempDirProvider}) async {
  try {
    final tempDir = await (tempDirProvider ?? getTemporaryDirectory)();
    for (final folderName in const <String>['kcm_share', 'share_plus']) {
      final target = Directory('${tempDir.path}${Platform.pathSeparator}$folderName');
      if (await target.exists()) {
        await target.delete(recursive: true);
      }
    }
  } catch (_) {
    // Best-effort cleanup; never crash startup or dispose if OS holds a handle.
  }
}

Future<String?> _defaultSavePdf({
  required String name,
  required Uint8List bytes,
  required String fileExtension,
  required bool includeExtension,
  required MimeType mimeType,
}) {
  return FileSaver.instance.saveAs(
    name: name,
    bytes: bytes,
    fileExtension: fileExtension,
    includeExtension: includeExtension,
    mimeType: mimeType,
  );
}

class PdfViewerScreen extends StatefulWidget {
  const PdfViewerScreen({
    super.key,
    required this.relPath,
    required this.title,
    required this.fileName,
    required this.syncRepository,
    this.viewerBuilder,
    this.shareFn,
    this.saveFn,
    this.tempDirProvider,
  });

  final String relPath;
  final String title;
  final String fileName;
  final SyncRepository syncRepository;
  final PdfViewerBuilder? viewerBuilder;
  final SharePdfFn? shareFn;
  final SavePdfFn? saveFn;
  final TempDirProvider? tempDirProvider;

  @override
  State<PdfViewerScreen> createState() => _PdfViewerScreenState();
}

class _PdfViewerScreenState extends State<PdfViewerScreen> {
  final PdfViewerController _pdfController = PdfViewerController();

  bool _loading = true;
  bool _actionBusy = false;
  Uint8List? _pdfBytes;
  String? _errorMessage;
  bool _isNotUploaded = false;
  int _currentPage = 1;
  int _pageCount = 0;

  @override
  void initState() {
    super.initState();
    _loadPdf();
  }

  @override
  void didUpdateWidget(covariant PdfViewerScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.relPath != oldWidget.relPath) {
      _pdfBytes = null;
      _loadPdf();
    }
  }

  @override
  void dispose() {
    _pdfBytes = null;
    _pdfController.dispose();
    sweepTempPdfCache(tempDirProvider: widget.tempDirProvider);
    super.dispose();
  }

  Future<void> _loadPdf() async {
    setState(() {
      _loading = true;
      _errorMessage = null;
      _isNotUploaded = false;
    });

    try {
      final bytes = await widget.syncRepository.fetchAndDecryptPdf(widget.relPath);
      if (!mounted) return;
      setState(() {
        _pdfBytes = bytes;
        _loading = false;
      });
    } on PdfNotUploadedException catch (e) {
      if (!mounted) return;
      setState(() {
        _isNotUploaded = true;
        _errorMessage = e.message;
        _loading = false;
      });
    } on TursoException catch (e) {
      if (!mounted) return;
      setState(() {
        _errorMessage = e.message;
        _loading = false;
      });
    } on FormatException catch (e) {
      if (!mounted) return;
      setState(() {
        _errorMessage = 'Belge bütünlüğü doğrulanamadı: ${e.message}';
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _errorMessage = 'PDF indirilemedi veya şifresi çözülemedi: $e';
        _loading = false;
      });
    }
  }

  Future<void> _shareOnWhatsapp() async {
    final bytes = _pdfBytes;
    if (bytes == null || _actionBusy) return;

    setState(() => _actionBusy = true);
    Directory? sessionDir;
    try {
      final tempDir =
          await (widget.tempDirProvider ?? getTemporaryDirectory)();
      final unique = DateTime.now().microsecondsSinceEpoch;
      sessionDir = Directory(
        '${tempDir.path}${Platform.pathSeparator}kcm_share${Platform.pathSeparator}s_$unique',
      );
      await sessionDir.create(recursive: true);

      final safeName = sanitizePdfFileName(widget.fileName);
      final tempFile = File(
        '${sessionDir.path}${Platform.pathSeparator}$safeName',
      );
      await tempFile.writeAsBytes(bytes, flush: true);

      final share = widget.shareFn ?? SharePlus.instance.share;
      await share(
        ShareParams(
          files: <XFile>[
            XFile(
              tempFile.path,
              mimeType: 'application/pdf',
              name: safeName,
            ),
          ],
          text: widget.title,
        ),
      );
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Paylaşım başlatılamadı: $e')),
        );
      }
    } finally {
      if (sessionDir != null) {
        try {
          if (await sessionDir.exists()) {
            await sessionDir.delete(recursive: true);
          }
        } catch (_) {}
      }
      await sweepTempPdfCache(tempDirProvider: widget.tempDirProvider);
      if (mounted) {
        setState(() => _actionBusy = false);
      }
    }
  }

  Future<void> _saveToDevice() async {
    final bytes = _pdfBytes;
    if (bytes == null || _actionBusy) return;

    setState(() => _actionBusy = true);
    try {
      final baseName = stripPdfExtension(widget.fileName);
      final save = widget.saveFn ?? _defaultSavePdf;
      final savedPath = await save(
        name: baseName,
        bytes: bytes,
        fileExtension: 'pdf',
        includeExtension: true,
        mimeType: MimeType.pdf,
      );
      if (!mounted) return;
      if (savedPath != null && savedPath.trim().isNotEmpty) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('PDF cihaza kaydedildi: $baseName.pdf')),
        );
      } else {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Kaydetme işlemi iptal edildi.')),
        );
      }
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('PDF kaydedilemedi: $e')),
      );
    } finally {
      if (mounted) {
        setState(() => _actionBusy = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.ledgerColors;
    final bytes = _pdfBytes;

    return Scaffold(
      backgroundColor: colors.bgCanvas,
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(
              widget.title.isEmpty ? widget.fileName : widget.title,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w800),
            ),
            if (bytes != null)
              Text(
                '${sanitizePdfFileName(widget.fileName)} • ${formatFileSize(bytes.length)}'
                '${_pageCount > 0 ? ' • $_currentPage/$_pageCount' : ''}',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: monoStyle(fontSize: 11, color: colors.textSecondary),
              ),
          ],
        ),
        actions: <Widget>[
          if (bytes != null) ...<Widget>[
            IconButton(
              tooltip: 'WhatsApp / Paylaş',
              onPressed: _actionBusy ? null : _shareOnWhatsapp,
              icon: Icon(Icons.share_rounded, color: colors.whatsapp),
            ),
            IconButton(
              tooltip: 'Telefona Kaydet',
              onPressed: _actionBusy ? null : _saveToDevice,
              icon: Icon(Icons.download_rounded, color: colors.accent),
            ),
          ],
        ],
      ),
      body: SafeArea(
        child: _buildBody(context, colors, bytes),
      ),
      bottomNavigationBar: bytes == null
          ? null
          : Container(
              padding: const EdgeInsets.fromLTRB(14, 10, 14, 12),
              decoration: BoxDecoration(
                color: colors.bgSurface,
                border: Border(top: BorderSide(color: colors.border, width: 1)),
              ),
              child: SafeArea(
                top: false,
                child: Row(
                  children: <Widget>[
                    if (widget.viewerBuilder == null) ...<Widget>[
                      IconButton(
                        tooltip: 'Uzaklaştır',
                        onPressed: () {
                          _pdfController.zoomLevel =
                              (_pdfController.zoomLevel - 0.25).clamp(1.0, 3.0);
                        },
                        icon: const Icon(Icons.zoom_out_rounded),
                      ),
                      IconButton(
                        tooltip: 'Yakınlaştır',
                        onPressed: () {
                          _pdfController.zoomLevel =
                              (_pdfController.zoomLevel + 0.25).clamp(1.0, 3.0);
                        },
                        icon: const Icon(Icons.zoom_in_rounded),
                      ),
                    ],
                    Expanded(
                      child: OutlinedButton.icon(
                        onPressed: _actionBusy ? null : _saveToDevice,
                        icon: const Icon(Icons.download_rounded, size: 18),
                        label: const Text('Kaydet'),
                      ),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: FilledButton.icon(
                        style: FilledButton.styleFrom(
                          backgroundColor: colors.whatsapp,
                          foregroundColor: Colors.white,
                        ),
                        onPressed: _actionBusy ? null : _shareOnWhatsapp,
                        icon: _actionBusy
                            ? const SizedBox(
                                width: 16,
                                height: 16,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2,
                                  color: Colors.white,
                                ),
                              )
                            : const Icon(Icons.share_rounded, size: 18),
                        label: const Text('WhatsApp Paylaş'),
                      ),
                    ),
                  ],
                ),
              ),
            ),
    );
  }

  Widget _buildBody(
    BuildContext context,
    SwissLedgerColors colors,
    Uint8List? bytes,
  ) {
    if (_loading) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: LedgerCard(
            padding: const EdgeInsets.all(20),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                CircularProgressIndicator(color: colors.accent),
                const SizedBox(height: 16),
                Text(
                  'Şifreli PDF İndiriliyor ve Bellekte Çözülüyor...',
                  textAlign: TextAlign.center,
                  style: Theme.of(context).textTheme.titleMedium,
                ),
                const SizedBox(height: 6),
                Text(
                  'Belge disk üzerinde düz metin olarak saklanmaz; SHA-256 doğrulaması ile bellekte açılır.',
                  textAlign: TextAlign.center,
                  style: Theme.of(context).textTheme.bodySmall,
                ),
              ],
            ),
          ),
        ),
      );
    }

    if (_errorMessage != null) {
      return LedgerEmptyState(
        icon: _isNotUploaded
            ? Icons.cloud_off_rounded
            : Icons.error_outline_rounded,
        title: _isNotUploaded
            ? 'PDF Henüz Buluta Yüklenmemiş'
            : 'PDF Görüntülenemedi',
        description: _errorMessage!,
        actionLabel: 'Tekrar Dene',
        onAction: _loadPdf,
      );
    }

    if (bytes == null) {
      return const LedgerEmptyState(
        icon: Icons.picture_as_pdf_outlined,
        title: 'Belge Boş',
        description: 'Görüntülenecek PDF verisi bulunamadı.',
      );
    }

    final sourceName = 'kcm:${widget.relPath}';
    if (widget.viewerBuilder != null) {
      return widget.viewerBuilder!(context, bytes, sourceName, _pdfController);
    }

    return SfPdfViewer.memory(
      bytes,
      controller: _pdfController,
      onDocumentLoaded: (PdfDocumentLoadedDetails details) {
        if (!mounted) return;
        setState(() {
          _pageCount = details.document.pages.count;
          _currentPage =
              _pdfController.pageNumber > 0 ? _pdfController.pageNumber : 1;
        });
      },
      onPageChanged: (PdfPageChangedDetails details) {
        if (!mounted) return;
        setState(() => _currentPage = details.newPageNumber);
      },
      onDocumentLoadFailed: (PdfDocumentLoadFailedDetails details) {
        if (!mounted) return;
        setState(() {
          _errorMessage = 'PDF işlenemedi: ${details.description}';
          _pdfBytes = null;
        });
      },
    );
  }
}
