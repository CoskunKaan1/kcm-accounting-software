import 'package:material_ui/material_ui.dart';

import '../models/snapshot_models.dart';
import '../services/sync_repository.dart';
import '../theme/swiss_ledger_theme.dart';
import '../utils/ledger_analytics.dart';
import '../utils/tr_utils.dart';
import '../widgets/swiss_ledger_widgets.dart';
import 'customer_detail_screen.dart';
import 'pdf_viewer_screen.dart';

class RenewalsScreen extends StatefulWidget {
  const RenewalsScreen({
    super.key,
    required this.snapshot,
    required this.syncRepository,
    this.initialSegment = RenewalSegment.all,
    this.onSelectCustomer,
    this.onRefresh,
    this.nowProvider,
    this.urlLauncher,
    this.pdfViewerBuilder,
    this.sharePdfFn,
    this.savePdfFn,
    this.tempDirProvider,
  });

  final SnapshotPayload snapshot;
  final SyncRepository syncRepository;
  final RenewalSegment initialSegment;
  final ValueChanged<CustomerModel>? onSelectCustomer;
  final Future<void> Function()? onRefresh;
  final DateTime Function()? nowProvider;
  final ExternalUrlLauncher? urlLauncher;
  final PdfViewerBuilder? pdfViewerBuilder;
  final SharePdfFn? sharePdfFn;
  final SavePdfFn? savePdfFn;
  final TempDirProvider? tempDirProvider;

  @override
  State<RenewalsScreen> createState() => _RenewalsScreenState();
}

class _RenewalsScreenState extends State<RenewalsScreen> {
  final TextEditingController _searchController = TextEditingController();
  late RenewalSegment _segment;
  String _query = '';
  String _companyFilter = 'Tümü';
  String _policyTypeFilter = 'Tümü';
  bool _showFilters = false;

  @override
  void initState() {
    super.initState();
    _segment = widget.initialSegment;
  }

  @override
  void didUpdateWidget(covariant RenewalsScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.initialSegment != oldWidget.initialSegment) {
      _segment = widget.initialSegment;
    }
  }

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  void _openEntryPdf(RenewalEntry entry) {
    final relPath = entry.pdfRelPath;
    if (relPath == null || relPath.isEmpty) return;
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => PdfViewerScreen(
          relPath: relPath,
          title: entry.pdfTitle ?? '${entry.customerName} - Poliçe PDF',
          fileName: entry.pdfFileName ?? 'police.pdf',
          syncRepository: widget.syncRepository,
          viewerBuilder: widget.pdfViewerBuilder,
          shareFn: widget.sharePdfFn,
          saveFn: widget.savePdfFn,
          tempDirProvider: widget.tempDirProvider,
        ),
      ),
    );
  }

  void _openEntryCustomer(CustomerModel customer) {
    if (widget.onSelectCustomer != null) {
      widget.onSelectCustomer!(customer);
      return;
    }
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => CustomerDetailScreen(
          customer: customer,
          snapshot: widget.snapshot,
          syncRepository: widget.syncRepository,
          nowProvider: widget.nowProvider,
          urlLauncher: widget.urlLauncher,
          pdfViewerBuilder: widget.pdfViewerBuilder,
          sharePdfFn: widget.sharePdfFn,
          savePdfFn: widget.savePdfFn,
          tempDirProvider: widget.tempDirProvider,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.ledgerColors;
    final now = (widget.nowProvider ?? DateTime.now)();

    final companies = <String>[
      'Tümü',
      ...resolveInsuranceCompanies(widget.snapshot.settings.customCompanies),
    ];
    final policyTypes = <String>[
      'Tümü',
      ...resolvePolicyTypes(widget.snapshot.settings.customPolicyTypes),
    ];

    final entries = buildRenewalEntries(
      widget.snapshot,
      segment: _segment,
      query: _query,
      companyFilter: _companyFilter,
      policyTypeFilter: _policyTypeFilter,
      now: now,
    );

    final overdueCount =
        entries.where((e) => e.dueStatus.diffDays < 0).length;

    final listContent = entries.isEmpty
        ? ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.all(16),
            children: <Widget>[
              LedgerEmptyState(
                icon: Icons.event_available_rounded,
                title: 'Kayıt Bulunamadı',
                description:
                    'Seçili vade aralığı veya arama kriterlerine uyan yenilenmemiş poliçe yok.',
                actionLabel: _segment != RenewalSegment.all ||
                        _query.isNotEmpty ||
                        _companyFilter != 'Tümü' ||
                        _policyTypeFilter != 'Tümü'
                    ? 'Tümünü Göster'
                    : null,
                onAction: () {
                  _searchController.clear();
                  setState(() {
                    _segment = RenewalSegment.all;
                    _query = '';
                    _companyFilter = 'Tümü';
                    _policyTypeFilter = 'Tümü';
                  });
                },
              ),
            ],
          )
        : ListView.separated(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.fromLTRB(16, 10, 16, 24),
            itemCount: entries.length,
            separatorBuilder: (_, _) => const SizedBox(height: 10),
            itemBuilder: (BuildContext ctx, int index) {
              final e = entries[index];
              final accentColor = toneForeground(colors, e.dueStatus.tone);

              return LedgerCard(
                leftAccentColor: accentColor,
                padding: const EdgeInsets.all(13),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: <Widget>[
                              Wrap(
                                spacing: 6,
                                runSpacing: 4,
                                crossAxisAlignment: WrapCrossAlignment.center,
                                children: <Widget>[
                                  LedgerBadgePill(
                                    label: e.isExternal
                                        ? 'DIŞ POLİÇE'
                                        : 'ACENTE POLİÇESİ',
                                    tone: e.isExternal
                                        ? LedgerTone.warning
                                        : LedgerTone.info,
                                    compact: true,
                                  ),
                                  LedgerBadgePill(
                                    label: e.dueStatus.label,
                                    tone: e.dueStatus.tone,
                                    compact: true,
                                  ),
                                ],
                              ),
                              const SizedBox(height: 6),
                              Text(
                                e.customerName,
                                style: Theme.of(ctx).textTheme.titleMedium,
                              ),
                              const SizedBox(height: 2),
                              Text(
                                <String>[
                                  if ((e.policyType ?? '').isNotEmpty)
                                    e.policyType!,
                                  if ((e.insuranceCompany ?? '').isNotEmpty)
                                    e.insuranceCompany!,
                                  if ((e.policyNo ?? '').isNotEmpty)
                                    'No: ${e.policyNo!}',
                                ].join(' • '),
                                style: Theme.of(ctx).textTheme.bodySmall,
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(width: 8),
                        Column(
                          crossAxisAlignment: CrossAxisAlignment.end,
                          children: <Widget>[
                            Text(
                              formatCurrency(e.premiumTry),
                              style: monoStyle(
                                fontSize: 14.5,
                                fontWeight: FontWeight.w800,
                                color: colors.textPrimary,
                              ),
                            ),
                            if (e.currency != 'TRY' &&
                                e.originalAmount != null)
                              Text(
                                '${formatCurrency(e.originalAmount, currency: e.currency)} @ ${e.exchangeRate.toStringAsFixed(4)}',
                                style: monoStyle(
                                  fontSize: 11,
                                  color: colors.textMuted,
                                ),
                              ),
                            const SizedBox(height: 2),
                            Text(
                              'Bitiş: ${formatDateTr(e.endDate)}',
                              style: monoStyle(
                                fontSize: 11.5,
                                color: colors.textSecondary,
                              ),
                            ),
                          ],
                        ),
                      ],
                    ),
                    if ((e.plateNo ?? '').trim().isNotEmpty) ...<Widget>[
                      const SizedBox(height: 8),
                      PlateTag(plate: e.plateNo!),
                    ],
                    const SizedBox(height: 10),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: <Widget>[
                        OutlinedButton.icon(
                          onPressed: () => launchPhoneDialer(
                            ctx,
                            e.phone,
                            launcher: widget.urlLauncher,
                          ),
                          icon: const Icon(Icons.phone_outlined, size: 16),
                          label: const Text('Ara'),
                        ),
                        FilledButton.icon(
                          style: FilledButton.styleFrom(
                            backgroundColor: colors.whatsapp,
                            foregroundColor: Colors.white,
                          ),
                          onPressed: () => showWhatsappComposerSheet(
                            context: ctx,
                            snapshot: widget.snapshot,
                            customerName: e.customerName,
                            phone: e.phone,
                            plateNo: e.plateNo,
                            policyType: e.policyType,
                            dueDate: e.endDate,
                            policyNo: e.policyNo,
                            insuranceCompany: e.insuranceCompany,
                            balanceOrAmount: e.premiumTry,
                            initialTemplateKey: e.isExternal
                                ? 'dis_police_teklif'
                                : 'police_yenileme',
                            launcher: widget.urlLauncher,
                          ),
                          icon: const Icon(
                            Icons.chat_bubble_outline_rounded,
                            size: 16,
                          ),
                          label: Text(
                            e.isExternal ? 'Teklif Gönder' : 'WhatsApp',
                          ),
                        ),
                        if (e.pdfRelPath != null)
                          OutlinedButton.icon(
                            onPressed: () => _openEntryPdf(e),
                            icon: Icon(
                              Icons.picture_as_pdf_rounded,
                              size: 16,
                              color: colors.danger,
                            ),
                            label: const Text('PDF Aç'),
                          ),
                        if (e.customer != null)
                          TextButton.icon(
                            onPressed: () => _openEntryCustomer(e.customer!),
                            icon: const Icon(Icons.person_outline_rounded,
                                size: 16),
                            label: const Text('Detay'),
                          ),
                      ],
                    ),
                  ],
                ),
              );
            },
          );

    return SafeArea(
      child: Column(
        children: <Widget>[
          Container(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 10),
            decoration: BoxDecoration(
              color: colors.bgSurface,
              border: Border(
                bottom: BorderSide(color: colors.borderSubtle, width: 1),
              ),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                LedgerSegmentedBar<RenewalSegment>(
                  scrollable: true,
                  selected: _segment,
                  onChanged: (next) => setState(() => _segment = next),
                  options: const <LedgerSegmentOption<RenewalSegment>>[
                    LedgerSegmentOption(
                        value: RenewalSegment.all, label: 'Tümü'),
                    LedgerSegmentOption(
                        value: RenewalSegment.days15, label: '15G'),
                    LedgerSegmentOption(
                        value: RenewalSegment.days30, label: '30G'),
                    LedgerSegmentOption(
                        value: RenewalSegment.days60, label: '60G'),
                    LedgerSegmentOption(
                        value: RenewalSegment.overdue, label: 'Gecikenler'),
                    LedgerSegmentOption(
                      value: RenewalSegment.externalOnly,
                      label: 'Dış Poliçeler',
                    ),
                  ],
                ),
                const SizedBox(height: 10),
                Row(
                  children: <Widget>[
                    Expanded(
                      child: TextField(
                        controller: _searchController,
                        decoration: InputDecoration(
                          hintText: 'Müşteri, plaka, poliçe no ara...',
                          prefixIcon:
                              const Icon(Icons.search_rounded, size: 20),
                          suffixIcon: _query.isNotEmpty
                              ? IconButton(
                                  onPressed: () {
                                    _searchController.clear();
                                    setState(() => _query = '');
                                  },
                                  icon:
                                      const Icon(Icons.close_rounded, size: 18),
                                )
                              : null,
                        ),
                        onChanged: (val) => setState(() => _query = val),
                      ),
                    ),
                    const SizedBox(width: 8),
                    IconButton.outlined(
                      tooltip: 'Şirket / Branş Filtresi',
                      onPressed: () =>
                          setState(() => _showFilters = !_showFilters),
                      icon: Icon(
                        _showFilters
                            ? Icons.filter_alt_off_rounded
                            : Icons.filter_alt_outlined,
                      ),
                    ),
                  ],
                ),
                if (_showFilters) ...<Widget>[
                  const SizedBox(height: 10),
                  Row(
                    children: <Widget>[
                      Expanded(
                        child: DropdownButtonFormField<String>(
                          initialValue: companies.contains(_companyFilter)
                              ? _companyFilter
                              : 'Tümü',
                          isExpanded: true,
                          decoration:
                              const InputDecoration(labelText: 'Şirket'),
                          items: <DropdownMenuItem<String>>[
                            for (final c in companies)
                              DropdownMenuItem(
                                value: c,
                                child: Text(c, overflow: TextOverflow.ellipsis),
                              ),
                          ],
                          onChanged: (val) {
                            if (val != null) {
                              setState(() => _companyFilter = val);
                            }
                          },
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: DropdownButtonFormField<String>(
                          initialValue: policyTypes.contains(_policyTypeFilter)
                              ? _policyTypeFilter
                              : 'Tümü',
                          isExpanded: true,
                          decoration: const InputDecoration(labelText: 'Branş'),
                          items: <DropdownMenuItem<String>>[
                            for (final t in policyTypes)
                              DropdownMenuItem(
                                value: t,
                                child: Text(t, overflow: TextOverflow.ellipsis),
                              ),
                          ],
                          onChanged: (val) {
                            if (val != null) {
                              setState(() => _policyTypeFilter = val);
                            }
                          },
                        ),
                      ),
                    ],
                  ),
                ],
                const SizedBox(height: 8),
                Row(
                  children: <Widget>[
                    Text(
                      '${entries.length} poliçe listeleniyor',
                      style: monoStyle(
                        fontSize: 11.5,
                        color: colors.textSecondary,
                      ),
                    ),
                    const Spacer(),
                    if (overdueCount > 0)
                      LedgerBadgePill(
                        label: '$overdueCount Geciken',
                        tone: LedgerTone.danger,
                        compact: true,
                      ),
                  ],
                ),
              ],
            ),
          ),
          Expanded(
            child: widget.onRefresh != null
                ? RefreshIndicator(
                    onRefresh: widget.onRefresh!,
                    child: listContent,
                  )
                : listContent,
          ),
        ],
      ),
    );
  }
}
