import 'package:material_ui/material_ui.dart';

import '../models/snapshot_models.dart';
import '../services/sync_repository.dart';
import '../theme/swiss_ledger_theme.dart';
import '../utils/ledger_analytics.dart';
import '../utils/tr_utils.dart';
import '../widgets/swiss_ledger_widgets.dart';
import 'pdf_viewer_screen.dart';

enum _DetailSegment { policies, movements, pdfs }

class CustomerDetailScreen extends StatefulWidget {
  const CustomerDetailScreen({
    super.key,
    required this.snapshot,
    required this.syncRepository,
    this.customer,
    this.isEmbeddedTab = false,
    this.onSelectCustomer,
    this.onGoToCustomersTab,
    this.nowProvider,
    this.urlLauncher,
    this.pdfViewerBuilder,
    this.sharePdfFn,
    this.savePdfFn,
    this.tempDirProvider,
  });

  final SnapshotPayload snapshot;
  final SyncRepository syncRepository;
  final CustomerModel? customer;
  final bool isEmbeddedTab;
  final ValueChanged<CustomerModel>? onSelectCustomer;
  final VoidCallback? onGoToCustomersTab;
  final DateTime Function()? nowProvider;
  final ExternalUrlLauncher? urlLauncher;
  final PdfViewerBuilder? pdfViewerBuilder;
  final SharePdfFn? sharePdfFn;
  final SavePdfFn? savePdfFn;
  final TempDirProvider? tempDirProvider;

  @override
  State<CustomerDetailScreen> createState() => _CustomerDetailScreenState();
}

class _CustomerDetailScreenState extends State<CustomerDetailScreen> {
  _DetailSegment _segment = _DetailSegment.policies;

  void _openPdf(CustomerDocumentModel doc) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => PdfViewerScreen(
          relPath: doc.relPath,
          title: doc.title.isNotEmpty ? doc.title : doc.fileName,
          fileName: doc.fileName,
          syncRepository: widget.syncRepository,
          viewerBuilder: widget.pdfViewerBuilder,
          shareFn: widget.sharePdfFn,
          saveFn: widget.savePdfFn,
          tempDirProvider: widget.tempDirProvider,
        ),
      ),
    );
  }

  Future<void> _openCustomerPicker() async {
    final customers = filterAndSortCustomers(widget.snapshot.customers);
    if (customers.isEmpty) return;

    final picked = await showModalBottomSheet<CustomerModel>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      backgroundColor: Colors.transparent,
      builder: (BuildContext ctx) {
        final colors = ctx.ledgerColors;
        var query = '';
        return StatefulBuilder(
          builder: (BuildContext sheetCtx, StateSetter setSheetState) {
            final filtered = filterAndSortCustomers(customers, query: query);
            return DraggableScrollableSheet(
              initialChildSize: 0.72,
              minChildSize: 0.45,
              maxChildSize: 0.92,
              expand: false,
              builder: (_, scrollController) {
                return Container(
                  decoration: BoxDecoration(
                    color: colors.bgSurface,
                    borderRadius:
                        const BorderRadius.vertical(top: Radius.circular(14)),
                    border: Border(
                      top: BorderSide(color: colors.border, width: 1),
                    ),
                  ),
                  child: Column(
                    children: <Widget>[
                      const SizedBox(height: 10),
                      Container(
                        width: 36,
                        height: 4,
                        decoration: BoxDecoration(
                          color: colors.borderStrong,
                          borderRadius: BorderRadius.circular(2),
                        ),
                      ),
                      Padding(
                        padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
                        child: TextField(
                          autofocus: false,
                          decoration: const InputDecoration(
                            hintText: 'Müşteri ara (Ad, Plaka, TC, Telefon)...',
                            prefixIcon: Icon(Icons.search_rounded, size: 20),
                          ),
                          onChanged: (val) => setSheetState(() => query = val),
                        ),
                      ),
                      Expanded(
                        child: ListView.separated(
                          controller: scrollController,
                          padding: const EdgeInsets.fromLTRB(16, 4, 16, 20),
                          itemCount: filtered.length,
                          separatorBuilder: (_, _) => const SizedBox(height: 8),
                          itemBuilder: (_, idx) {
                            final c = filtered[idx];
                            final badge = formatDebtBadge(c.debt);
                            return LedgerCard(
                              padding: const EdgeInsets.all(12),
                              onTap: () => Navigator.of(sheetCtx).pop(c),
                              child: Row(
                                children: <Widget>[
                                  Expanded(
                                    child: Column(
                                      crossAxisAlignment:
                                          CrossAxisAlignment.start,
                                      children: <Widget>[
                                        Text(
                                          c.fullName,
                                          style: Theme.of(sheetCtx)
                                              .textTheme
                                              .titleMedium,
                                        ),
                                        if ((c.plateNo ?? '').isNotEmpty ||
                                            (c.phone ?? '').isNotEmpty)
                                          Text(
                                            <String>[
                                              if ((c.plateNo ?? '').isNotEmpty)
                                                c.plateNo!.toUpperCase(),
                                              if ((c.phone ?? '').isNotEmpty)
                                                c.phone!,
                                            ].join(' • '),
                                            style: monoStyle(
                                              fontSize: 12,
                                              color: colors.textSecondary,
                                            ),
                                          ),
                                      ],
                                    ),
                                  ),
                                  const SizedBox(width: 8),
                                  LedgerBadgePill(
                                    label: badge.label,
                                    tone: badge.tone,
                                    compact: true,
                                  ),
                                ],
                              ),
                            );
                          },
                        ),
                      ),
                    ],
                  ),
                );
              },
            );
          },
        );
      },
    );

    if (picked != null) {
      widget.onSelectCustomer?.call(picked);
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.ledgerColors;
    final customer = widget.customer;

    if (customer == null) {
      final hasCustomers = widget.snapshot.customers.isNotEmpty;
      final body = SafeArea(
        child: LedgerEmptyState(
          icon: Icons.folder_shared_outlined,
          title: 'Müşteri Seçilmedi',
          description: hasCustomers
              ? 'Poliçe, taksit, tahsilat ve kayıtlı PDF arşivini görmek için bir müşteri seçin.'
              : 'Henüz senkronize edilmiş müşteri kaydı bulunmuyor.',
          actionLabel: hasCustomers ? 'Müşteri Seç' : null,
          onAction: hasCustomers ? _openCustomerPicker : null,
        ),
      );
      if (widget.isEmbeddedTab) {
        return Column(
          children: <Widget>[
            Expanded(child: body),
            if (widget.onGoToCustomersTab != null && hasCustomers)
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 20),
                child: OutlinedButton.icon(
                  onPressed: widget.onGoToCustomersTab,
                  icon: const Icon(Icons.people_outline_rounded, size: 18),
                  label: const Text('Müşteriler Sekmesine Git'),
                ),
              ),
          ],
        );
      }
      return Scaffold(
        appBar: AppBar(title: const Text('Müşteri Detayı')),
        body: body,
      );
    }

    final policySummaries =
        buildCustomerPolicySummaries(customer.id, widget.snapshot);
    final movements = widget.snapshot.transactions
        .where((t) => t.customerId == customer.id)
        .toList()
      ..sort((a, b) {
        final cmp = b.date.compareTo(a.date);
        return cmp != 0 ? cmp : b.id.compareTo(a.id);
      });
    final docs = widget.snapshot.customerDocuments
        .where((d) => d.customerId == customer.id)
        .toList()
      ..sort((a, b) {
        final cmp = b.createdAt.compareTo(a.createdAt);
        return cmp != 0 ? cmp : b.id.compareTo(a.id);
      });

    final debtBadge = formatDebtBadge(customer.debt);
    final now = (widget.nowProvider ?? DateTime.now)();

    final content = ListView(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 24),
      children: <Widget>[
        LedgerCard(
          leftAccentColor: colors.accent,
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
                        Text(
                          customer.fullName,
                          style: Theme.of(context).textTheme.headlineSmall,
                        ),
                        const SizedBox(height: 6),
                        Wrap(
                          spacing: 8,
                          runSpacing: 6,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: <Widget>[
                            LedgerBadgePill(
                              label: debtBadge.label,
                              tone: debtBadge.tone,
                            ),
                            if ((customer.plateNo ?? '').trim().isNotEmpty)
                              PlateTag(plate: customer.plateNo!),
                          ],
                        ),
                      ],
                    ),
                  ),
                  if (widget.onSelectCustomer != null)
                    TextButton.icon(
                      onPressed: _openCustomerPicker,
                      icon: const Icon(Icons.swap_horiz_rounded, size: 18),
                      label: const Text('Müşteri Değiştir'),
                    ),
                ],
              ),
              const SizedBox(height: 12),
              Divider(color: colors.borderSubtle),
              const SizedBox(height: 10),
              Wrap(
                spacing: 16,
                runSpacing: 8,
                children: <Widget>[
                  if ((customer.tcNo ?? '').trim().isNotEmpty)
                    _MetaPair(label: 'TC / VKN', value: customer.tcNo!),
                  if ((customer.phone ?? '').trim().isNotEmpty)
                    _MetaPair(label: 'Telefon', value: customer.phone!),
                  if ((customer.ruhsatNo ?? '').trim().isNotEmpty)
                    _MetaPair(label: 'Ruhsat Seri', value: customer.ruhsatNo!),
                ],
              ),
              if ((customer.address ?? '').trim().isNotEmpty) ...<Widget>[
                const SizedBox(height: 8),
                Text(
                  'Adres: ${customer.address!}',
                  style: Theme.of(context)
                      .textTheme
                      .bodySmall
                      ?.copyWith(color: colors.textSecondary),
                ),
              ],
              if ((customer.notes ?? '').trim().isNotEmpty) ...<Widget>[
                const SizedBox(height: 6),
                Container(
                  width: double.infinity,
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(
                    color: colors.bgSubtle,
                    borderRadius: BorderRadius.circular(6),
                    border: Border.all(color: colors.borderSubtle),
                  ),
                  child: Text(
                    customer.notes!,
                    style: Theme.of(context)
                        .textTheme
                        .bodySmall
                        ?.copyWith(color: colors.textPrimary),
                  ),
                ),
              ],
              const SizedBox(height: 14),
              Row(
                children: <Widget>[
                  Expanded(
                    child: OutlinedButton.icon(
                      onPressed: () => launchPhoneDialer(
                        context,
                        customer.phone,
                        launcher: widget.urlLauncher,
                      ),
                      icon: const Icon(Icons.phone_outlined, size: 18),
                      label: const Text('Ara'),
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: FilledButton.icon(
                      style: FilledButton.styleFrom(
                        backgroundColor: colors.whatsapp,
                        foregroundColor: Colors.white,
                      ),
                      onPressed: () => showWhatsappComposerSheet(
                        context: context,
                        snapshot: widget.snapshot,
                        customerName: customer.fullName,
                        phone: customer.phone,
                        plateNo: customer.plateNo,
                        balanceOrAmount: customer.debt.abs(),
                        initialTemplateKey: customer.debt > 0.005
                            ? 'odeme_hatirlatma'
                            : 'bilgi_mesaji',
                        launcher: widget.urlLauncher,
                      ),
                      icon: const Icon(
                        Icons.chat_bubble_outline_rounded,
                        size: 18,
                      ),
                      label: const Text('WhatsApp'),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
        const SizedBox(height: 14),
        LedgerSegmentedBar<_DetailSegment>(
          selected: _segment,
          onChanged: (next) => setState(() => _segment = next),
          options: <LedgerSegmentOption<_DetailSegment>>[
            LedgerSegmentOption<_DetailSegment>(
              value: _DetailSegment.policies,
              label: 'Poliçeler (${policySummaries.length})',
            ),
            LedgerSegmentOption<_DetailSegment>(
              value: _DetailSegment.movements,
              label: 'Hareketler (${movements.length})',
            ),
            LedgerSegmentOption<_DetailSegment>(
              value: _DetailSegment.pdfs,
              label: "Kayıtlı PDF'ler (${docs.length})",
            ),
          ],
        ),
        const SizedBox(height: 12),
        if (_segment == _DetailSegment.policies)
          ..._buildPoliciesSection(context, colors, policySummaries, now)
        else if (_segment == _DetailSegment.movements)
          ..._buildMovementsSection(context, colors, movements)
        else
          ..._buildPdfsSection(context, colors, docs),
      ],
    );

    if (widget.isEmbeddedTab) {
      return SafeArea(child: content);
    }

    return Scaffold(
      backgroundColor: colors.bgCanvas,
      appBar: AppBar(
        title: Text(customer.fullName, overflow: TextOverflow.ellipsis),
      ),
      body: SafeArea(child: content),
    );
  }

  List<Widget> _buildPoliciesSection(
    BuildContext context,
    SwissLedgerColors colors,
    List<PolicyGroupSummary> summaries,
    DateTime now,
  ) {
    if (summaries.isEmpty) {
      return const <Widget>[
        LedgerEmptyState(
          icon: Icons.description_outlined,
          title: 'Poliçe Kaydı Yok',
          description: 'Bu müşteri için kayıtlı poliçe işlemi bulunmuyor.',
        ),
      ];
    }

    return <Widget>[
      for (final summary in summaries) ...<Widget>[
        _PolicySummaryCard(
          summary: summary,
          now: now,
          onOpenPdf: _openPdf,
        ),
        const SizedBox(height: 10),
      ],
    ];
  }

  List<Widget> _buildMovementsSection(
    BuildContext context,
    SwissLedgerColors colors,
    List<TransactionModel> movements,
  ) {
    if (movements.isEmpty) {
      return const <Widget>[
        LedgerEmptyState(
          icon: Icons.receipt_long_outlined,
          title: 'Hesap Hareketi Yok',
          description: 'Bu müşteri için borç veya tahsilat hareketi bulunmuyor.',
        ),
      ];
    }

    return <Widget>[
      for (final tx in movements) ...<Widget>[
        Builder(
          builder: (BuildContext ctx) {
            final isIncome = tx.transactionType == 'income';
            final amountColor = isIncome ? colors.success : colors.danger;
            final prefix = isIncome ? '+' : '-';
            final payBadge = paymentTypeBadge(tx.paymentType);
            final title = (tx.policyType ?? '').trim().isNotEmpty
                ? tx.policyType!
                : (isIncome ? 'Tahsilat' : 'Borç / İşlem');

            return LedgerCard(
              padding: const EdgeInsets.all(12),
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
                            Text(
                              title,
                              style: Theme.of(ctx).textTheme.titleMedium,
                            ),
                            const SizedBox(height: 3),
                            Text(
                              <String>[
                                formatDateTr(tx.date),
                                if ((tx.insuranceCompany ?? '').isNotEmpty)
                                  tx.insuranceCompany!,
                                if ((tx.policyNo ?? '').isNotEmpty)
                                  'No: ${tx.policyNo!}',
                              ].join(' • '),
                              style: monoStyle(
                                fontSize: 11.5,
                                color: colors.textSecondary,
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(width: 8),
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.end,
                        children: <Widget>[
                          Text(
                            '$prefix ${formatCurrency(tx.amount.abs())}',
                            style: monoStyle(
                              fontSize: 14,
                              fontWeight: FontWeight.w700,
                              color: amountColor,
                            ),
                          ),
                          if (tx.currency != 'TRY' &&
                              tx.originalAmount != null) ...<Widget>[
                            const SizedBox(height: 2),
                            Text(
                              '${formatCurrency(tx.originalAmount, currency: tx.currency)} @ ${tx.exchangeRate.toStringAsFixed(4)}',
                              style: monoStyle(
                                fontSize: 11,
                                color: colors.textMuted,
                              ),
                            ),
                          ],
                        ],
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 8,
                    runSpacing: 6,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: <Widget>[
                      LedgerBadgePill(
                        label: isIncome
                            ? '${formatPaymentTypeLabel(tx.paymentType)} (${payBadge.label})'
                            : 'Poliçe / Borç',
                        tone: isIncome ? payBadge.tone : LedgerTone.danger,
                        compact: true,
                      ),
                      if ((tx.plateNo ?? '').trim().isNotEmpty)
                        PlateTag(plate: tx.plateNo!),
                      if ((tx.description ?? '').trim().isNotEmpty)
                        Text(
                          tx.description!.trim(),
                          style: Theme.of(ctx).textTheme.bodySmall,
                        ),
                    ],
                  ),
                ],
              ),
            );
          },
        ),
        const SizedBox(height: 8),
      ],
    ];
  }

  List<Widget> _buildPdfsSection(
    BuildContext context,
    SwissLedgerColors colors,
    List<CustomerDocumentModel> docs,
  ) {
    if (docs.isEmpty) {
      return const <Widget>[
        LedgerEmptyState(
          icon: Icons.picture_as_pdf_outlined,
          title: 'Kayıtlı PDF Yok',
          description:
              'Masaüstü uygulamada bu müşteriye eklenmiş ve eşitlenmiş PDF belgesi bulunamadı.',
        ),
      ];
    }

    return <Widget>[
      for (final doc in docs) ...<Widget>[
        LedgerCard(
          onTap: () => _openPdf(doc),
          padding: const EdgeInsets.all(13),
          child: Row(
            children: <Widget>[
              Container(
                width: 40,
                height: 40,
                decoration: BoxDecoration(
                  color: colors.dangerSoft,
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(
                    color: colors.danger.withValues(alpha: 0.35),
                  ),
                ),
                child: Icon(
                  Icons.picture_as_pdf_rounded,
                  color: colors.danger,
                  size: 20,
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      doc.title.isNotEmpty ? doc.title : doc.fileName,
                      style: Theme.of(context).textTheme.titleMedium,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                    const SizedBox(height: 3),
                    Text(
                      '${doc.docType} • ${doc.fileName}',
                      style: Theme.of(context).textTheme.bodySmall,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                    const SizedBox(height: 3),
                    Text(
                      '${formatFileSize(doc.fileSize)} • ${formatDateTr(doc.createdAt)}',
                      style: monoStyle(
                        fontSize: 11.5,
                        color: colors.textMuted,
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              Icon(Icons.chevron_right_rounded, color: colors.textMuted),
            ],
          ),
        ),
        const SizedBox(height: 8),
      ],
    ];
  }
}

class _MetaPair extends StatelessWidget {
  const _MetaPair({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final colors = context.ledgerColors;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        Text(
          label.toUpperCase(),
          style: Theme.of(context).textTheme.labelSmall?.copyWith(fontSize: 10),
        ),
        const SizedBox(height: 2),
        Text(
          value,
          style: monoStyle(fontSize: 12.5, color: colors.textPrimary),
        ),
      ],
    );
  }
}

class _PolicySummaryCard extends StatelessWidget {
  const _PolicySummaryCard({
    required this.summary,
    required this.now,
    required this.onOpenPdf,
  });

  final PolicyGroupSummary summary;
  final DateTime now;
  final ValueChanged<CustomerDocumentModel> onOpenPdf;

  @override
  Widget build(BuildContext context) {
    final colors = context.ledgerColors;
    final p = summary.policy;
    final due = p.isRenewed ? null : computeDueStatus(p.endDate, now: now);

    final String payLabel;
    final LedgerTone payTone;
    if (summary.isFullyPaid) {
      payLabel = 'Ödendi';
      payTone = LedgerTone.success;
    } else if (summary.isPartiallyPaid) {
      payLabel = 'Kalan: ${formatCurrency(summary.remainingAmount)}';
      payTone = LedgerTone.warning;
    } else {
      payLabel = 'Ödenmedi';
      payTone = LedgerTone.danger;
    }

    return LedgerCard(
      topAccentColor: toneForeground(colors, payTone),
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
                    Text(
                      p.policyType ?? 'Poliçe',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 2),
                    Text(
                      <String>[
                        if ((p.insuranceCompany ?? '').isNotEmpty)
                          p.insuranceCompany!,
                        if ((p.policyNo ?? '').isNotEmpty) 'No: ${p.policyNo!}',
                      ].join(' • '),
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: <Widget>[
                  Text(
                    formatCurrency(p.amount.abs()),
                    style: monoStyle(
                      fontSize: 15,
                      fontWeight: FontWeight.w800,
                      color: colors.textPrimary,
                    ),
                  ),
                  if (p.currency != 'TRY' && p.originalAmount != null)
                    Text(
                      '${formatCurrency(p.originalAmount, currency: p.currency)} @ ${p.exchangeRate.toStringAsFixed(4)}',
                      style: monoStyle(fontSize: 11, color: colors.textMuted),
                    ),
                ],
              ),
            ],
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              LedgerBadgePill(label: payLabel, tone: payTone, compact: true),
              if (p.isRenewed)
                const LedgerBadgePill(
                  label: 'Yenilendi',
                  tone: LedgerTone.success,
                  compact: true,
                )
              else if (due != null)
                LedgerBadgePill(
                  label: 'Vade: ${due.label}',
                  tone: due.tone,
                  compact: true,
                ),
              if ((p.plateNo ?? '').trim().isNotEmpty)
                PlateTag(plate: p.plateNo!),
              Text(
                'Tarih: ${formatDateTr(p.date)}'
                '${(p.endDate ?? '').isNotEmpty ? ' → ${formatDateTr(p.endDate)}' : ''}',
                style: monoStyle(fontSize: 11, color: colors.textSecondary),
              ),
            ],
          ),
          if (summary.collections.isNotEmpty) ...<Widget>[
            const SizedBox(height: 10),
            Divider(color: colors.borderSubtle),
            const SizedBox(height: 8),
            Text(
              'TAHSİLATLAR (${summary.collections.length})',
              style: Theme.of(context).textTheme.labelSmall,
            ),
            const SizedBox(height: 4),
            for (final c in summary.collections)
              Padding(
                padding: const EdgeInsets.only(bottom: 4),
                child: Row(
                  children: <Widget>[
                    Expanded(
                      child: Text(
                        '${formatDateTr(c.date)} • ${formatPaymentTypeLabel(c.paymentType)}',
                        style: Theme.of(context).textTheme.bodySmall,
                      ),
                    ),
                    Text(
                      '+ ${formatCurrency(c.amount.abs())}',
                      style: monoStyle(
                        fontSize: 12,
                        color: colors.success,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ],
                ),
              ),
          ],
          if (summary.installments.isNotEmpty) ...<Widget>[
            const SizedBox(height: 10),
            Divider(color: colors.borderSubtle),
            const SizedBox(height: 8),
            Text(
              'TAKSİT PLANI (${summary.installments.length})',
              style: Theme.of(context).textTheme.labelSmall,
            ),
            const SizedBox(height: 6),
            for (final inst in summary.installments)
              Padding(
                padding: const EdgeInsets.only(bottom: 6),
                child: Row(
                  children: <Widget>[
                    Expanded(
                      child: Text(
                        'Taksit ${inst.installmentNo} • ${formatDateTr(inst.dueDate)}',
                        style: monoStyle(
                          fontSize: 12,
                          color: colors.textPrimary,
                        ),
                      ),
                    ),
                    Text(
                      formatCurrency(inst.amount),
                      style: monoStyle(
                        fontSize: 12,
                        color: colors.textPrimary,
                      ),
                    ),
                    const SizedBox(width: 8),
                    LedgerBadgePill(
                      label: inst.isPaid ? 'Ödendi' : 'Bekliyor',
                      tone: inst.isPaid
                          ? LedgerTone.success
                          : LedgerTone.warning,
                      compact: true,
                    ),
                  ],
                ),
              ),
          ],
          if (summary.linkedDocuments.isNotEmpty) ...<Widget>[
            const SizedBox(height: 10),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                for (final doc in summary.linkedDocuments)
                  OutlinedButton.icon(
                    onPressed: () => onOpenPdf(doc),
                    icon: Icon(
                      Icons.picture_as_pdf_rounded,
                      size: 16,
                      color: colors.danger,
                    ),
                    label: Text(
                      doc.title.isNotEmpty ? doc.title : 'Poliçe PDF Aç',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}
