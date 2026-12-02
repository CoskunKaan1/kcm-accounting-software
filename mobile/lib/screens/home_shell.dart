import 'package:material_ui/material_ui.dart';

import '../models/snapshot_models.dart';
import '../services/secure_store.dart';
import '../services/sync_repository.dart';
import '../theme/swiss_ledger_theme.dart';
import '../utils/ledger_analytics.dart';
import '../utils/tr_utils.dart';
import '../widgets/swiss_ledger_widgets.dart';
import 'customer_detail_screen.dart';
import 'customers_screen.dart';
import 'pdf_viewer_screen.dart';
import 'renewals_screen.dart';

class HomeShell extends StatefulWidget {
  const HomeShell({
    super.key,
    required this.credentials,
    required this.secureStore,
    required this.onUnpaired,
    this.syncRepository,
    this.themeModeNotifier,
    this.nowProvider,
    this.urlLauncher,
    this.pdfViewerBuilder,
    this.sharePdfFn,
    this.savePdfFn,
    this.tempDirProvider,
  });

  final PairingCredentials credentials;
  final SecureStore secureStore;
  final VoidCallback onUnpaired;
  final SyncRepository? syncRepository;
  final ValueNotifier<ThemeMode>? themeModeNotifier;
  final DateTime Function()? nowProvider;
  final ExternalUrlLauncher? urlLauncher;
  final PdfViewerBuilder? pdfViewerBuilder;
  final SharePdfFn? sharePdfFn;
  final SavePdfFn? savePdfFn;
  final TempDirProvider? tempDirProvider;

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  late final SyncRepository _syncRepo;
  int _tabIndex = 0;
  bool _syncing = false;
  SnapshotPayload? _snapshot;
  String? _lastSyncAt;
  String? _errorMessage;

  CustomerFilter _customerFilter = CustomerFilter.all;
  RenewalSegment _renewalSegment = RenewalSegment.all;
  int? _selectedCustomerId;

  @override
  void initState() {
    super.initState();
    _syncRepo =
        widget.syncRepository ?? SyncRepository(secureStore: widget.secureStore);
    _lastSyncAt = widget.credentials.lastSyncAt;
    _syncNow();
  }

  Future<void> _syncNow() async {
    if (_syncing) return;
    setState(() {
      _syncing = true;
      _errorMessage = null;
    });
    try {
      final result = await _syncRepo.fetchAndDecryptSnapshot();
      if (!mounted) return;
      setState(() {
        _snapshot = result.snapshot;
        _lastSyncAt = result.syncedAt;
        _syncing = false;
        _errorMessage = null;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _errorMessage = e.toString();
        _syncing = false;
      });
    }
  }

  Future<void> _confirmUnpair() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (BuildContext dialogContext) => AlertDialog(
        title: const Text('Eşleştirmeyi Kaldır'),
        content: const Text(
          'Cihazdaki Turso okuma anahtarı ve şifreleme anahtarı silinecek. '
          'Devam edilsin mi?',
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('İptal'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Kaldır'),
          ),
        ],
      ),
    );
    if (confirmed == true) {
      await widget.secureStore.clearAll();
      if (!mounted) return;
      widget.onUnpaired();
    }
  }

  void _toggleTheme() {
    final notifier = widget.themeModeNotifier;
    if (notifier == null) return;
    final isDark = Theme.of(context).brightness == Brightness.dark;
    notifier.value = isDark ? ThemeMode.light : ThemeMode.dark;
  }

  void _selectCustomerAndOpenDetail(CustomerModel customer) {
    setState(() {
      _selectedCustomerId = customer.id;
      _tabIndex = 2;
    });
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.ledgerColors;
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final snapshot = _snapshot;
    final now = (widget.nowProvider ?? DateTime.now)();

    final metrics = snapshot != null
        ? computeDashboardMetrics(snapshot, now: now)
        : null;
    final urgentBadgeCount = metrics != null
        ? metrics.overdueCount + metrics.within7DaysCount
        : 0;

    CustomerModel? activeCustomer;
    if (snapshot != null && _selectedCustomerId != null) {
      for (final c in snapshot.customers) {
        if (c.id == _selectedCustomerId) {
          activeCustomer = c;
          break;
        }
      }
    }

    return Scaffold(
      backgroundColor: colors.bgCanvas,
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            const Text('KCM Muhasebe'),
            if (snapshot != null &&
                snapshot.agencyProfile.agencyName.trim().isNotEmpty)
              Text(
                snapshot.agencyProfile.agencyName.trim(),
                style: TextStyle(
                  fontSize: 11.5,
                  fontWeight: FontWeight.w600,
                  color: colors.textSecondary,
                ),
              ),
          ],
        ),
        actions: <Widget>[
          if (widget.themeModeNotifier != null)
            IconButton(
              tooltip: isDark ? 'Açık Tema' : 'Koyu Tema',
              onPressed: _toggleTheme,
              icon: Icon(
                isDark ? Icons.light_mode_outlined : Icons.dark_mode_outlined,
              ),
            ),
          IconButton(
            tooltip: 'Yenile / Eşitle',
            onPressed: _syncing ? null : _syncNow,
            icon: _syncing
                ? SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(
                      strokeWidth: 2,
                      color: colors.accent,
                    ),
                  )
                : const Icon(Icons.sync_rounded),
          ),
          IconButton(
            tooltip: 'Eşleştirmeyi Kaldır',
            onPressed: _syncing ? null : _confirmUnpair,
            icon: const Icon(Icons.link_off_rounded),
          ),
        ],
      ),
      body: _buildTabBody(snapshot, metrics, activeCustomer, now),
      bottomNavigationBar: Container(
        decoration: BoxDecoration(
          border: Border(top: BorderSide(color: colors.border, width: 1)),
        ),
        child: NavigationBar(
          selectedIndex: _tabIndex,
          onDestinationSelected: (int idx) => setState(() => _tabIndex = idx),
          destinations: <NavigationDestination>[
            const NavigationDestination(
              icon: Icon(Icons.space_dashboard_outlined),
              selectedIcon: Icon(Icons.space_dashboard_rounded),
              label: 'Özet',
            ),
            const NavigationDestination(
              icon: Icon(Icons.people_outline_rounded),
              selectedIcon: Icon(Icons.people_rounded),
              label: 'Müşteriler',
            ),
            const NavigationDestination(
              icon: Icon(Icons.folder_shared_outlined),
              selectedIcon: Icon(Icons.folder_shared_rounded),
              label: 'Detay & PDF',
            ),
            NavigationDestination(
              icon: Badge(
                isLabelVisible: urgentBadgeCount > 0,
                label: Text('$urgentBadgeCount'),
                child: const Icon(Icons.schedule_outlined),
              ),
              selectedIcon: Badge(
                isLabelVisible: urgentBadgeCount > 0,
                label: Text('$urgentBadgeCount'),
                child: const Icon(Icons.schedule_rounded),
              ),
              label: 'Yenilemeler',
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildTabBody(
    SnapshotPayload? snapshot,
    DashboardMetrics? metrics,
    CustomerModel? activeCustomer,
    DateTime now,
  ) {
    if (snapshot == null) {
      if (_syncing) {
        return const Center(
          child: Padding(
            padding: EdgeInsets.all(24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                CircularProgressIndicator(),
                SizedBox(height: 16),
                Text('Bulut verisi indiriliyor ve bellekte çözülüyor...'),
              ],
            ),
          ),
        );
      }
      return LedgerEmptyState(
        icon: Icons.cloud_sync_outlined,
        title: 'Veri Eşitlenemedi',
        description: _errorMessage ??
            'Turso bulut deposundan şifreli anlık görüntü alınamadı.',
        actionLabel: 'Yenile / Eşitle',
        onAction: _syncNow,
      );
    }

    switch (_tabIndex) {
      case 0:
        return _SummaryTab(
          snapshot: snapshot,
          metrics: metrics!,
          lastSyncAt: _lastSyncAt,
          syncing: _syncing,
          errorMessage: _errorMessage,
          onRefresh: _syncNow,
          onOpenDebtors: () {
            setState(() {
              _customerFilter = CustomerFilter.debtor;
              _tabIndex = 1;
            });
          },
          onOpenCustomers: () {
            setState(() {
              _customerFilter = CustomerFilter.all;
              _tabIndex = 1;
            });
          },
          onOpenRenewals: (RenewalSegment seg) {
            setState(() {
              _renewalSegment = seg;
              _tabIndex = 3;
            });
          },
          onSelectCustomer: _selectCustomerAndOpenDetail,
          urlLauncher: widget.urlLauncher,
        );
      case 1:
        return CustomersScreen(
          snapshot: snapshot,
          syncRepository: _syncRepo,
          filter: _customerFilter,
          onFilterChanged: (f) => setState(() => _customerFilter = f),
          onCustomerSelected: _selectCustomerAndOpenDetail,
          onRefresh: _syncNow,
          nowProvider: widget.nowProvider,
          urlLauncher: widget.urlLauncher,
          pdfViewerBuilder: widget.pdfViewerBuilder,
          sharePdfFn: widget.sharePdfFn,
          savePdfFn: widget.savePdfFn,
          tempDirProvider: widget.tempDirProvider,
        );
      case 2:
        return CustomerDetailScreen(
          snapshot: snapshot,
          syncRepository: _syncRepo,
          customer: activeCustomer,
          isEmbeddedTab: true,
          onSelectCustomer: (c) => setState(() => _selectedCustomerId = c.id),
          onGoToCustomersTab: () => setState(() => _tabIndex = 1),
          nowProvider: widget.nowProvider,
          urlLauncher: widget.urlLauncher,
          pdfViewerBuilder: widget.pdfViewerBuilder,
          sharePdfFn: widget.sharePdfFn,
          savePdfFn: widget.savePdfFn,
          tempDirProvider: widget.tempDirProvider,
        );
      case 3:
      default:
        return RenewalsScreen(
          snapshot: snapshot,
          syncRepository: _syncRepo,
          initialSegment: _renewalSegment,
          onSelectCustomer: _selectCustomerAndOpenDetail,
          onRefresh: _syncNow,
          nowProvider: widget.nowProvider,
          urlLauncher: widget.urlLauncher,
          pdfViewerBuilder: widget.pdfViewerBuilder,
          sharePdfFn: widget.sharePdfFn,
          savePdfFn: widget.savePdfFn,
          tempDirProvider: widget.tempDirProvider,
        );
    }
  }
}

class _SummaryTab extends StatelessWidget {
  const _SummaryTab({
    required this.snapshot,
    required this.metrics,
    required this.lastSyncAt,
    required this.syncing,
    required this.errorMessage,
    required this.onRefresh,
    required this.onOpenDebtors,
    required this.onOpenCustomers,
    required this.onOpenRenewals,
    required this.onSelectCustomer,
    this.urlLauncher,
  });

  final SnapshotPayload snapshot;
  final DashboardMetrics metrics;
  final String? lastSyncAt;
  final bool syncing;
  final String? errorMessage;
  final Future<void> Function() onRefresh;
  final VoidCallback onOpenDebtors;
  final VoidCallback onOpenCustomers;
  final ValueChanged<RenewalSegment> onOpenRenewals;
  final ValueChanged<CustomerModel> onSelectCustomer;
  final ExternalUrlLauncher? urlLauncher;

  String _formatSyncStamp(String? iso) {
    if (iso == null || iso.trim().isEmpty) return 'Henüz eşitlenmedi';
    final dt = DateTime.tryParse(iso)?.toLocal();
    if (dt == null) return iso;
    final dd = dt.day.toString().padLeft(2, '0');
    final mm = dt.month.toString().padLeft(2, '0');
    final hh = dt.hour.toString().padLeft(2, '0');
    final min = dt.minute.toString().padLeft(2, '0');
    return '$dd.$mm.${dt.year} $hh:$min';
  }

  double _rateForSetting(ExchangeRateModel r, String rateType) {
    switch (rateType) {
      case 'forex_buying':
        return r.forexBuying;
      case 'banknote_selling':
        return r.banknoteSelling;
      case 'forex_selling':
      default:
        return r.forexSelling;
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.ledgerColors;
    final agency = snapshot.agencyProfile;
    final agencyTitle = agency.agencyName.trim().isNotEmpty
        ? agency.agencyName.trim()
        : 'KCM Sigorta';

    final fxList = snapshot.exchangeRates
        .where(
          (r) =>
              r.currency == 'USD' || r.currency == 'EUR' || r.currency == 'GBP',
        )
        .toList(growable: false);

    final customerById = <int, CustomerModel>{
      for (final c in snapshot.customers) c.id: c,
    };

    final targetLabel = metrics.monthlyTarget > 0
        ? 'Hedef: ${formatCurrency(metrics.monthlyTarget)} • %${metrics.targetPercent} tamamlandı '
            '(${metrics.remainingTarget <= 0 ? 'Hedefe ulaşıldı!' : 'Kalan: ${formatCurrency(metrics.remainingTarget)}'})'
        : 'Hedef tanımlanmadı';

    return SafeArea(
      child: RefreshIndicator(
        onRefresh: onRefresh,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
          children: <Widget>[
            // Agency + Sync Header Card
            LedgerCard(
              padding: const EdgeInsets.all(14),
              child: Row(
                children: <Widget>[
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          trUpper(agencyTitle),
                          style: Theme.of(context)
                              .textTheme
                              .labelSmall
                              ?.copyWith(color: colors.accent),
                        ),
                        const SizedBox(height: 4),
                        if (agency.levhaNo.trim().isNotEmpty ||
                            agency.phone.trim().isNotEmpty)
                          Text(
                            <String>[
                              if (agency.levhaNo.trim().isNotEmpty)
                                'Levha: ${agency.levhaNo.trim()}',
                              if (agency.phone.trim().isNotEmpty)
                                agency.phone.trim(),
                            ].join(' • '),
                            style: monoStyle(
                              fontSize: 11.5,
                              color: colors.textSecondary,
                            ),
                          ),
                        const SizedBox(height: 3),
                        Text(
                          'Son Eşitleme: ${_formatSyncStamp(lastSyncAt ?? snapshot.exportedAt)}',
                          style: monoStyle(
                            fontSize: 11.5,
                            color: colors.textMuted,
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  OutlinedButton.icon(
                    onPressed: syncing ? null : onRefresh,
                    icon: const Icon(Icons.sync_rounded, size: 16),
                    label: const Text('Yenile'),
                  ),
                ],
              ),
            ),

            if (errorMessage != null) ...<Widget>[
              const SizedBox(height: 10),
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: colors.dangerSoft,
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(color: colors.danger, width: 1),
                ),
                child: Row(
                  children: <Widget>[
                    Icon(Icons.error_outline_rounded,
                        color: colors.danger, size: 18),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        errorMessage!,
                        style: TextStyle(
                          fontSize: 12.5,
                          color: colors.danger,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ],

            const SizedBox(height: 12),

            // Asymmetric Hero Card: Monthly Production
            LedgerCard(
              leftAccentColor: colors.accent,
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    'BU AYKİ PRİM ÜRETİMİ',
                    style: Theme.of(context)
                        .textTheme
                        .labelSmall
                        ?.copyWith(color: colors.accent),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    formatCurrency(metrics.monthlyProduction),
                    style: monoStyle(
                      fontSize: 26,
                      fontWeight: FontWeight.w800,
                      color: colors.textPrimary,
                    ),
                  ),
                  const SizedBox(height: 10),
                  ClipRRect(
                    borderRadius: BorderRadius.circular(4),
                    child: LinearProgressIndicator(
                      value: metrics.targetProgress,
                      minHeight: 7,
                      backgroundColor: colors.bgElevated,
                      color: metrics.targetPercent >= 100
                          ? colors.success
                          : colors.accent,
                    ),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    targetLabel,
                    style: Theme.of(context)
                        .textTheme
                        .bodySmall
                        ?.copyWith(color: colors.textSecondary),
                  ),
                ],
              ),
            ),

            // TCMB Live FX Strip
            if (fxList.isNotEmpty) ...<Widget>[
              const SizedBox(height: 10),
              SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: Row(
                  children: <Widget>[
                    for (final fx in fxList) ...<Widget>[
                      Container(
                        margin: const EdgeInsets.only(right: 8),
                        padding: const EdgeInsets.symmetric(
                          horizontal: 10,
                          vertical: 7,
                        ),
                        decoration: BoxDecoration(
                          color: colors.bgSurface,
                          borderRadius: BorderRadius.circular(8),
                          border: Border.all(color: colors.border, width: 1),
                        ),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: <Widget>[
                            Text(
                              'TCMB ${fx.currency}',
                              style: Theme.of(context)
                                  .textTheme
                                  .labelSmall
                                  ?.copyWith(
                                    color: colors.textSecondary,
                                    fontSize: 10.5,
                                  ),
                            ),
                            const SizedBox(width: 6),
                            Text(
                              '₺ ${_rateForSetting(fx, snapshot.settings.tcmbRateType).toStringAsFixed(4).replaceAll('.', ',')}',
                              style: monoStyle(
                                fontSize: 12.5,
                                fontWeight: FontWeight.w700,
                                color: colors.textPrimary,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ],

            const SizedBox(height: 12),

            // Full-width Receivables KPI Card
            LedgerCard(
              topAccentColor: colors.danger,
              onTap: onOpenDebtors,
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Row(
                    children: <Widget>[
                      Expanded(
                        child: Text(
                          'BEKLEYEN TOPLAM ALACAK',
                          style: Theme.of(context).textTheme.labelSmall,
                        ),
                      ),
                      Icon(
                        Icons.arrow_forward_rounded,
                        size: 16,
                        color: colors.textMuted,
                      ),
                    ],
                  ),
                  const SizedBox(height: 6),
                  Text(
                    formatCurrency(metrics.totalReceivable),
                    style: monoStyle(
                      fontSize: 22,
                      fontWeight: FontWeight.w800,
                      color: colors.danger,
                    ),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    'Avans: ${formatCurrency(metrics.totalPrepaid)} • Net: ${formatCurrency(metrics.netReceivable)}',
                    style: monoStyle(
                      fontSize: 11.5,
                      color: colors.textSecondary,
                    ),
                  ),
                ],
              ),
            ),

            const SizedBox(height: 10),

            // 2-column KPI Row
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Expanded(
                  child: LedgerCard(
                    topAccentColor: colors.accent,
                    onTap: onOpenCustomers,
                    padding: const EdgeInsets.all(14),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          'AKTİF MÜŞTERİ',
                          style: Theme.of(context).textTheme.labelSmall,
                        ),
                        const SizedBox(height: 8),
                        Text(
                          '${metrics.activeCustomerCount}',
                          style: monoStyle(
                            fontSize: 24,
                            fontWeight: FontWeight.w800,
                            color: colors.textPrimary,
                          ),
                        ),
                        const SizedBox(height: 4),
                        Text(
                          'Müşteriler listesi',
                          style: Theme.of(context).textTheme.bodySmall,
                        ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: LedgerCard(
                    topAccentColor: metrics.overdueCount > 0
                        ? colors.danger
                        : colors.accentAmber,
                    onTap: () => onOpenRenewals(RenewalSegment.all),
                    padding: const EdgeInsets.all(14),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          'KRİTİK YENİLEMELER',
                          style: Theme.of(context).textTheme.labelSmall,
                        ),
                        const SizedBox(height: 8),
                        Wrap(
                          spacing: 5,
                          runSpacing: 5,
                          children: <Widget>[
                            LedgerBadgePill(
                              label: 'Geciken: ${metrics.overdueCount}',
                              tone: metrics.overdueCount > 0
                                  ? LedgerTone.danger
                                  : LedgerTone.info,
                              compact: true,
                            ),
                            LedgerBadgePill(
                              label: '7G: ${metrics.within7DaysCount}',
                              tone: LedgerTone.warning,
                              compact: true,
                            ),
                            LedgerBadgePill(
                              label: '15G: ${metrics.within15DaysCount}',
                              tone: LedgerTone.info,
                              compact: true,
                            ),
                            LedgerBadgePill(
                              label: '30G: ${metrics.within30DaysCount}',
                              tone: LedgerTone.success,
                              compact: true,
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ),

            const SizedBox(height: 16),

            // Urgent 5 Notifications
            Row(
              children: <Widget>[
                Expanded(
                  child: Text(
                    'EN ACİL VADE BİLDİRİMLERİ',
                    style: Theme.of(context).textTheme.labelSmall,
                  ),
                ),
                TextButton(
                  onPressed: () => onOpenRenewals(RenewalSegment.all),
                  child: const Text('Tümünü Gör'),
                ),
              ],
            ),
            const SizedBox(height: 4),
            if (metrics.urgentNotifications.isEmpty)
              const LedgerCard(
                padding: EdgeInsets.all(14),
                child: Text('Yaklaşan veya gecikmiş vade bildirimi yok.'),
              )
            else
              for (final item
                  in metrics.urgentNotifications.take(5)) ...<Widget>[
                LedgerCard(
                  padding: const EdgeInsets.all(12),
                  onTap: item.customer != null
                      ? () => onSelectCustomer(item.customer!)
                      : () => onOpenRenewals(RenewalSegment.all),
                  child: Row(
                    children: <Widget>[
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Text(
                              item.title,
                              style: Theme.of(context).textTheme.titleMedium,
                            ),
                            const SizedBox(height: 2),
                            Text(
                              item.subtitle,
                              style: Theme.of(context).textTheme.bodySmall,
                            ),
                            const SizedBox(height: 6),
                            Wrap(
                              spacing: 6,
                              runSpacing: 4,
                              crossAxisAlignment: WrapCrossAlignment.center,
                              children: <Widget>[
                                LedgerBadgePill(
                                  label: item.dueStatus.label,
                                  tone: item.dueStatus.tone,
                                  compact: true,
                                ),
                                Text(
                                  '${formatDateTr(item.dueDate)} • ${formatCurrency(item.amount)}',
                                  style: monoStyle(
                                    fontSize: 11.5,
                                    color: colors.textSecondary,
                                  ),
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                      if (isValidWhatsappPhone(
                          cleanPhoneForWhatsapp(item.phone)))
                        IconButton(
                          tooltip: 'WhatsApp Gönder',
                          onPressed: () => showWhatsappComposerSheet(
                            context: context,
                            snapshot: snapshot,
                            customerName: item.title,
                            phone: item.phone,
                            plateNo: item.plateNo,
                            policyType: item.policyType,
                            dueDate: item.dueDate,
                            policyNo: item.policyNo,
                            insuranceCompany: item.insuranceCompany,
                            balanceOrAmount: item.amount,
                            initialTemplateKey:
                                item.kind == NotificationKind.externalPolicy
                                    ? 'dis_police_teklif'
                                    : (item.kind == NotificationKind.installment
                                        ? 'odeme_hatirlatma'
                                        : 'police_yenileme'),
                            launcher: urlLauncher,
                          ),
                          icon: Icon(
                            Icons.chat_bubble_outline_rounded,
                            color: colors.whatsapp,
                          ),
                        ),
                    ],
                  ),
                ),
                const SizedBox(height: 8),
              ],

            const SizedBox(height: 12),

            // Recent 5 Transactions
            Text(
              'SON EKLENEN İŞLEMLER',
              style: Theme.of(context).textTheme.labelSmall,
            ),
            const SizedBox(height: 8),
            if (metrics.recentTransactions.isEmpty)
              const LedgerCard(
                padding: EdgeInsets.all(14),
                child: Text('Kayıtlı işlem bulunmuyor.'),
              )
            else
              for (final tx in metrics.recentTransactions) ...<Widget>[
                Builder(
                  builder: (BuildContext ctx) {
                    final customer = customerById[tx.customerId];
                    final isIncome = tx.transactionType == 'income';
                    return LedgerCard(
                      padding: const EdgeInsets.all(12),
                      onTap: customer != null
                          ? () => onSelectCustomer(customer)
                          : null,
                      child: Row(
                        children: <Widget>[
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: <Widget>[
                                Text(
                                  customer?.fullName ??
                                      'Müşteri #${tx.customerId}',
                                  style: Theme.of(ctx).textTheme.titleMedium,
                                ),
                                const SizedBox(height: 2),
                                Text(
                                  '${formatDateTr(tx.date)} • ${tx.policyType ?? (isIncome ? 'Tahsilat' : 'İşlem')}',
                                  style: Theme.of(ctx).textTheme.bodySmall,
                                ),
                              ],
                            ),
                          ),
                          const SizedBox(width: 8),
                          Text(
                            '${isIncome ? '+' : '-'} ${formatCurrency(tx.amount.abs())}',
                            style: monoStyle(
                              fontSize: 13.5,
                              fontWeight: FontWeight.w700,
                              color: isIncome ? colors.success : colors.danger,
                            ),
                          ),
                        ],
                      ),
                    );
                  },
                ),
                const SizedBox(height: 8),
              ],
          ],
        ),
      ),
    );
  }
}
