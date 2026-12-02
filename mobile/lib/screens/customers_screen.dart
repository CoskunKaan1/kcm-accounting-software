import 'package:material_ui/material_ui.dart';

import '../models/snapshot_models.dart';
import '../services/sync_repository.dart';
import '../theme/swiss_ledger_theme.dart';
import '../utils/ledger_analytics.dart';
import '../utils/tr_utils.dart';
import '../widgets/swiss_ledger_widgets.dart';
import 'customer_detail_screen.dart';
import 'pdf_viewer_screen.dart';

class CustomersScreen extends StatefulWidget {
  const CustomersScreen({
    super.key,
    required this.snapshot,
    required this.syncRepository,
    this.filter = CustomerFilter.all,
    this.onFilterChanged,
    this.onCustomerSelected,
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
  final CustomerFilter filter;
  final ValueChanged<CustomerFilter>? onFilterChanged;
  final ValueChanged<CustomerModel>? onCustomerSelected;
  final Future<void> Function()? onRefresh;
  final DateTime Function()? nowProvider;
  final ExternalUrlLauncher? urlLauncher;
  final PdfViewerBuilder? pdfViewerBuilder;
  final SharePdfFn? sharePdfFn;
  final SavePdfFn? savePdfFn;
  final TempDirProvider? tempDirProvider;

  @override
  State<CustomersScreen> createState() => _CustomersScreenState();
}

class _CustomersScreenState extends State<CustomersScreen> {
  final TextEditingController _searchController = TextEditingController();
  String _query = '';
  late CustomerFilter _localFilter;

  @override
  void initState() {
    super.initState();
    _localFilter = widget.filter;
  }

  @override
  void didUpdateWidget(covariant CustomersScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.filter != oldWidget.filter) {
      _localFilter = widget.filter;
    }
  }

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  void _setFilter(CustomerFilter next) {
    setState(() => _localFilter = next);
    widget.onFilterChanged?.call(next);
  }

  void _handleTapCustomer(CustomerModel customer) {
    if (widget.onCustomerSelected != null) {
      widget.onCustomerSelected!(customer);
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
    final filtered = filterAndSortCustomers(
      widget.snapshot.customers,
      query: _query,
      filter: _localFilter,
    );

    final docCountByCustomer = <int, int>{};
    for (final d in widget.snapshot.customerDocuments) {
      docCountByCustomer[d.customerId] =
          (docCountByCustomer[d.customerId] ?? 0) + 1;
    }

    double totalDebts = 0.0;
    double totalAdvance = 0.0;
    for (final c in filtered) {
      if (c.debt > 0.005) {
        totalDebts += c.debt;
      } else if (c.debt < -0.005) {
        totalAdvance += c.debt.abs();
      }
    }

    final listChild = filtered.isEmpty
        ? ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.all(16),
            children: <Widget>[
              LedgerEmptyState(
                icon: Icons.person_search_rounded,
                title: 'Eşleşen Müşteri Bulunamadı',
                description: _query.isNotEmpty || _localFilter != CustomerFilter.all
                    ? 'Arama veya bakiye filtresini temizleyerek tüm müşterileri görebilirsiniz.'
                    : 'Henüz senkronize edilmiş müşteri kaydı bulunmuyor.',
                actionLabel:
                    _query.isNotEmpty || _localFilter != CustomerFilter.all
                        ? 'Filtreyi Temizle'
                        : null,
                onAction: () {
                  _searchController.clear();
                  setState(() => _query = '');
                  _setFilter(CustomerFilter.all);
                },
              ),
            ],
          )
        : ListView.separated(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
            itemCount: filtered.length,
            separatorBuilder: (_, _) => const SizedBox(height: 8),
            itemBuilder: (BuildContext ctx, int index) {
              final customer = filtered[index];
              final badge = formatDebtBadge(customer.debt);
              final pdfCount = docCountByCustomer[customer.id] ?? 0;

              return LedgerCard(
                onTap: () => _handleTapCustomer(customer),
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
                              Text(
                                customer.fullName,
                                style: Theme.of(ctx).textTheme.titleMedium,
                              ),
                              const SizedBox(height: 4),
                              Wrap(
                                spacing: 8,
                                runSpacing: 4,
                                crossAxisAlignment: WrapCrossAlignment.center,
                                children: <Widget>[
                                  if ((customer.plateNo ?? '').trim().isNotEmpty)
                                    PlateTag(plate: customer.plateNo!),
                                  if ((customer.phone ?? '').trim().isNotEmpty)
                                    Text(
                                      customer.phone!,
                                      style: monoStyle(
                                        fontSize: 12,
                                        color: colors.textSecondary,
                                      ),
                                    ),
                                  if ((customer.tcNo ?? '').trim().isNotEmpty)
                                    Text(
                                      'TC: ${customer.tcNo!}',
                                      style: monoStyle(
                                        fontSize: 11.5,
                                        color: colors.textMuted,
                                      ),
                                    ),
                                ],
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(width: 8),
                        Icon(
                          Icons.chevron_right_rounded,
                          color: colors.textMuted,
                          size: 20,
                        ),
                      ],
                    ),
                    const SizedBox(height: 10),
                    Wrap(
                      spacing: 8,
                      runSpacing: 6,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: <Widget>[
                        LedgerBadgePill(
                          label: badge.label,
                          tone: badge.tone,
                          compact: true,
                        ),
                        if (pdfCount > 0)
                          LedgerBadgePill(
                            label: '$pdfCount PDF',
                            tone: LedgerTone.info,
                            icon: Icons.picture_as_pdf_rounded,
                            compact: true,
                          ),
                        if ((customer.ruhsatNo ?? '').trim().isNotEmpty)
                          Text(
                            'Ruhsat: ${customer.ruhsatNo!}',
                            style: monoStyle(
                              fontSize: 11,
                              color: colors.textMuted,
                            ),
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
                TextField(
                  controller: _searchController,
                  decoration: InputDecoration(
                    hintText: 'Ad Soyad, Plaka, Ruhsat, Telefon veya TC ara...',
                    prefixIcon: const Icon(Icons.search_rounded, size: 20),
                    suffixIcon: _query.isNotEmpty
                        ? IconButton(
                            tooltip: 'Temizle',
                            onPressed: () {
                              _searchController.clear();
                              setState(() => _query = '');
                            },
                            icon: const Icon(Icons.close_rounded, size: 18),
                          )
                        : null,
                  ),
                  onChanged: (val) => setState(() => _query = val),
                ),
                const SizedBox(height: 10),
                SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: Row(
                    children: <Widget>[
                      for (final entry in const <(CustomerFilter, String)>[
                        (CustomerFilter.all, 'Tümü'),
                        (CustomerFilter.debtor, 'Borçlu'),
                        (CustomerFilter.advance, 'Avans'),
                        (CustomerFilter.closed, 'Kapalı'),
                      ]) ...<Widget>[
                        Padding(
                          padding: const EdgeInsets.only(right: 8),
                          child: ChoiceChip(
                            label: Text(entry.$2),
                            selected: _localFilter == entry.$1,
                            onSelected: (_) => _setFilter(entry.$1),
                            selectedColor: colors.accentSoft,
                            labelStyle: TextStyle(
                              fontSize: 12.5,
                              fontWeight: _localFilter == entry.$1
                                  ? FontWeight.w700
                                  : FontWeight.w600,
                              color: _localFilter == entry.$1
                                  ? colors.accent
                                  : colors.textSecondary,
                            ),
                            side: BorderSide(
                              color: _localFilter == entry.$1
                                  ? colors.accent
                                  : colors.border,
                            ),
                            backgroundColor: colors.bgSurface,
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
                const SizedBox(height: 6),
                Row(
                  children: <Widget>[
                    Text(
                      '${filtered.length} müşteri',
                      style: monoStyle(
                        fontSize: 11.5,
                        color: colors.textSecondary,
                      ),
                    ),
                    const Spacer(),
                    Text(
                      'Alacak: ${formatCurrency(totalDebts)}',
                      style: monoStyle(fontSize: 11.5, color: colors.danger),
                    ),
                    if (totalAdvance > 0.005) ...<Widget>[
                      const SizedBox(width: 10),
                      Text(
                        'Avans: ${formatCurrency(totalAdvance)}',
                        style: monoStyle(fontSize: 11.5, color: colors.success),
                      ),
                    ],
                  ],
                ),
              ],
            ),
          ),
          Expanded(
            child: widget.onRefresh != null
                ? RefreshIndicator(
                    onRefresh: widget.onRefresh!,
                    child: listChild,
                  )
                : listChild,
          ),
        ],
      ),
    );
  }
}
