import 'dart:math' as math;

import '../models/snapshot_models.dart';
import 'tr_utils.dart';

enum NotificationKind { internalPolicy, externalPolicy, installment }

class UrgentNotificationItem {
  const UrgentNotificationItem({
    required this.kind,
    required this.title,
    required this.subtitle,
    required this.dueDate,
    required this.dueStatus,
    required this.amount,
    this.currency = 'TRY',
    this.customer,
    this.transaction,
    this.externalPolicy,
    this.phone,
    this.plateNo,
    this.policyType,
    this.policyNo,
    this.insuranceCompany,
  });

  final NotificationKind kind;
  final String title;
  final String subtitle;
  final String dueDate;
  final DueStatus dueStatus;
  final double amount;
  final String currency;
  final CustomerModel? customer;
  final TransactionModel? transaction;
  final ExternalPolicyModel? externalPolicy;
  final String? phone;
  final String? plateNo;
  final String? policyType;
  final String? policyNo;
  final String? insuranceCompany;
}

class DashboardMetrics {
  const DashboardMetrics({
    required this.monthlyProduction,
    required this.monthlyTarget,
    required this.targetProgress,
    required this.targetPercent,
    required this.remainingTarget,
    required this.totalReceivable,
    required this.totalPrepaid,
    required this.netReceivable,
    required this.activeCustomerCount,
    required this.overdueCount,
    required this.within7DaysCount,
    required this.within15DaysCount,
    required this.within30DaysCount,
    required this.urgentNotifications,
    required this.recentTransactions,
  });

  final double monthlyProduction;
  final double monthlyTarget;
  final double targetProgress;
  final int targetPercent;
  final double remainingTarget;
  final double totalReceivable;
  final double totalPrepaid;
  final double netReceivable;
  final int activeCustomerCount;
  final int overdueCount;
  final int within7DaysCount;
  final int within15DaysCount;
  final int within30DaysCount;
  final List<UrgentNotificationItem> urgentNotifications;
  final List<TransactionModel> recentTransactions;
}

class PolicyGroupSummary {
  const PolicyGroupSummary({
    required this.policy,
    required this.collections,
    required this.installments,
    required this.linkedDocuments,
    required this.paidAmount,
    required this.remainingAmount,
  });

  final TransactionModel policy;
  final List<TransactionModel> collections;
  final List<PolicyInstallmentModel> installments;
  final List<CustomerDocumentModel> linkedDocuments;
  final double paidAmount;
  final double remainingAmount;

  bool get isFullyPaid => remainingAmount <= 0.005 && policy.amount.abs() > 0;
  bool get isPartiallyPaid => !isFullyPaid && paidAmount > 0.005;
}

enum CustomerFilter { all, debtor, advance, closed }

enum RenewalSegment { all, days15, days30, days60, overdue, externalOnly }

class RenewalEntry {
  const RenewalEntry({
    required this.isExternal,
    required this.customerName,
    required this.endDate,
    required this.dueStatus,
    required this.premiumTry,
    required this.currency,
    this.originalAmount,
    this.exchangeRate = 1.0,
    this.insuranceCompany,
    this.policyType,
    this.policyNo,
    this.plateNo,
    this.phone,
    this.tcNo,
    this.customer,
    this.transaction,
    this.externalPolicy,
    this.pdfRelPath,
    this.pdfFileName,
    this.pdfTitle,
  });

  final bool isExternal;
  final String customerName;
  final String endDate;
  final DueStatus dueStatus;
  final double premiumTry;
  final String currency;
  final double? originalAmount;
  final double exchangeRate;
  final String? insuranceCompany;
  final String? policyType;
  final String? policyNo;
  final String? plateNo;
  final String? phone;
  final String? tcNo;
  final CustomerModel? customer;
  final TransactionModel? transaction;
  final ExternalPolicyModel? externalPolicy;
  final String? pdfRelPath;
  final String? pdfFileName;
  final String? pdfTitle;
}

DashboardMetrics computeDashboardMetrics(
  SnapshotPayload snapshot, {
  DateTime? now,
}) {
  final ref = (now ?? DateTime.now()).toLocal();
  final monthPrefix =
      '${ref.year.toString().padLeft(4, '0')}-${ref.month.toString().padLeft(2, '0')}';

  final customerById = <int, CustomerModel>{
    for (final c in snapshot.customers) c.id: c,
  };
  final txById = <int, TransactionModel>{
    for (final t in snapshot.transactions) t.id: t,
  };

  double monthlyProduction = 0.0;
  for (final tx in snapshot.transactions) {
    if (tx.transactionType == 'expense' &&
        !tx.isAdjustment &&
        tx.date.trim().startsWith(monthPrefix)) {
      monthlyProduction += tx.amount.abs();
    }
  }

  final monthlyTarget = snapshot.settings.monthlyTarget;
  final double targetProgress;
  final int targetPercent;
  final double remainingTarget;
  if (monthlyTarget > 0) {
    final ratio = monthlyProduction / monthlyTarget;
    targetProgress = ratio.clamp(0.0, 1.0);
    targetPercent = (ratio * 100).round().clamp(0, 100);
    remainingTarget = math.max(0.0, monthlyTarget - monthlyProduction);
  } else {
    targetProgress = 0.0;
    targetPercent = 0;
    remainingTarget = 0.0;
  }

  double totalReceivable = 0.0;
  double totalPrepaid = 0.0;
  for (final c in snapshot.customers) {
    if (c.debt > 0.005) {
      totalReceivable += c.debt;
    } else if (c.debt < -0.005) {
      totalPrepaid += c.debt.abs();
    }
  }
  final netReceivable = totalReceivable - totalPrepaid;

  final maxDays =
      snapshot.settings.notificationDays > 0 ? snapshot.settings.notificationDays : 30;

  final allAlerts = <UrgentNotificationItem>[];
  var overdueCount = 0;
  var within7 = 0;
  var within15 = 0;
  var within30 = 0;

  void countDiff(int diff) {
    if (diff < 0) {
      overdueCount++;
    } else {
      if (diff <= 7) within7++;
      if (diff <= 15) within15++;
      if (diff <= 30) within30++;
    }
  }

  // 1. Unrenewed internal policies
  for (final tx in snapshot.transactions) {
    if (tx.transactionType != 'expense' || tx.isAdjustment || tx.isRenewed) {
      continue;
    }
    final due = computeDueStatus(tx.endDate, now: ref);
    if (due == null) continue;
    countDiff(due.diffDays);
    if (due.diffDays <= maxDays) {
      final customer = customerById[tx.customerId];
      allAlerts.add(
        UrgentNotificationItem(
          kind: NotificationKind.internalPolicy,
          title: customer?.fullName ?? 'Müşteri #${tx.customerId}',
          subtitle:
              '${tx.policyType ?? 'Poliçe'} • ${tx.insuranceCompany ?? 'Belirtilmemiş'}',
          dueDate: tx.endDate ?? '',
          dueStatus: due,
          amount: tx.amount.abs(),
          currency: 'TRY',
          customer: customer,
          transaction: tx,
          phone: customer?.phone,
          plateNo: tx.plateNo ?? customer?.plateNo,
          policyType: tx.policyType,
          policyNo: tx.policyNo,
          insuranceCompany: tx.insuranceCompany,
        ),
      );
    }
  }

  // 2. Unrenewed external policies
  for (final ext in snapshot.externalPolicies) {
    if (ext.isRenewed) continue;
    final due = computeDueStatus(ext.endDate, now: ref);
    if (due == null) continue;
    countDiff(due.diffDays);
    if (due.diffDays <= maxDays) {
      allAlerts.add(
        UrgentNotificationItem(
          kind: NotificationKind.externalPolicy,
          title: ext.customerName.isEmpty ? 'Dış Müşteri' : ext.customerName,
          subtitle:
              'Dış Poliçe • ${ext.policyType ?? 'Poliçe'} (${ext.insuranceCompany ?? 'Belirtilmemiş'})',
          dueDate: ext.endDate,
          dueStatus: due,
          amount: ext.premium.abs(),
          currency: 'TRY',
          externalPolicy: ext,
          phone: ext.phone,
          plateNo: ext.plateNo,
          policyType: ext.policyType,
          policyNo: ext.policyNo,
          insuranceCompany: ext.insuranceCompany,
        ),
      );
    }
  }

  // 3. Unpaid policy installments
  for (final inst in snapshot.policyInstallments) {
    if (inst.isPaid) continue;
    final due = computeDueStatus(inst.dueDate, now: ref);
    if (due == null) continue;
    countDiff(due.diffDays);
    if (due.diffDays <= maxDays) {
      final parentTx = txById[inst.transactionId];
      final customer =
          parentTx != null ? customerById[parentTx.customerId] : null;
      allAlerts.add(
        UrgentNotificationItem(
          kind: NotificationKind.installment,
          title: customer?.fullName ?? 'Taksit #${inst.transactionId}',
          subtitle:
              'Taksit ${inst.installmentNo} • ${parentTx?.policyType ?? 'Poliçe'}',
          dueDate: inst.dueDate,
          dueStatus: due,
          amount: inst.amount.abs(),
          currency: 'TRY',
          customer: customer,
          transaction: parentTx,
          phone: customer?.phone,
          plateNo: parentTx?.plateNo ?? customer?.plateNo,
          policyType: parentTx?.policyType,
          policyNo: parentTx?.policyNo,
          insuranceCompany: parentTx?.insuranceCompany,
        ),
      );
    }
  }

  allAlerts.sort((a, b) {
    final cmp = a.dueStatus.diffDays.compareTo(b.dueStatus.diffDays);
    if (cmp != 0) return cmp;
    return a.dueDate.compareTo(b.dueDate);
  });

  final sortedTx = List<TransactionModel>.from(snapshot.transactions)
    ..sort((a, b) {
      final dateCmp = b.date.compareTo(a.date);
      if (dateCmp != 0) return dateCmp;
      return b.id.compareTo(a.id);
    });

  return DashboardMetrics(
    monthlyProduction: monthlyProduction,
    monthlyTarget: monthlyTarget,
    targetProgress: targetProgress,
    targetPercent: targetPercent,
    remainingTarget: remainingTarget,
    totalReceivable: totalReceivable,
    totalPrepaid: totalPrepaid,
    netReceivable: netReceivable,
    activeCustomerCount: snapshot.customers.length,
    overdueCount: overdueCount,
    within7DaysCount: within7,
    within15DaysCount: within15,
    within30DaysCount: within30,
    urgentNotifications: List<UrgentNotificationItem>.unmodifiable(allAlerts),
    recentTransactions:
        List<TransactionModel>.unmodifiable(sortedTx.take(5)),
  );
}

List<CustomerModel> filterAndSortCustomers(
  List<CustomerModel> customers, {
  String query = '',
  CustomerFilter filter = CustomerFilter.all,
}) {
  final q = trLower(query.trim());
  final qDigits = query.replaceAll(RegExp(r'\D'), '');

  final filtered = customers.where((c) {
    switch (filter) {
      case CustomerFilter.debtor:
        if (c.debt <= 0.005) return false;
      case CustomerFilter.advance:
        if (c.debt >= -0.005) return false;
      case CustomerFilter.closed:
        if (c.debt.abs() > 0.005) return false;
      case CustomerFilter.all:
        break;
    }

    if (q.isEmpty) return true;
    final fields = <String>[
      c.firstName,
      c.lastName,
      c.fullName,
      c.tcNo ?? '',
      c.phone ?? '',
      c.plateNo ?? '',
      c.ruhsatNo ?? '',
    ];
    for (final f in fields) {
      if (trLower(f).contains(q)) return true;
    }
    if (qDigits.length >= 3) {
      final phoneDigits = (c.phone ?? '').replaceAll(RegExp(r'\D'), '');
      final tcDigits = (c.tcNo ?? '').replaceAll(RegExp(r'\D'), '');
      if (phoneDigits.contains(qDigits) || tcDigits.contains(qDigits)) {
        return true;
      }
    }
    return false;
  }).toList();

  filtered.sort((a, b) {
    final lastCmp = trLower(a.lastName).compareTo(trLower(b.lastName));
    if (lastCmp != 0) return lastCmp;
    final firstCmp = trLower(a.firstName).compareTo(trLower(b.firstName));
    if (firstCmp != 0) return firstCmp;
    return a.id.compareTo(b.id);
  });

  return filtered;
}

List<PolicyGroupSummary> buildCustomerPolicySummaries(
  int customerId,
  SnapshotPayload snapshot,
) {
  final customerTxs = snapshot.transactions
      .where((t) => t.customerId == customerId)
      .toList(growable: false);

  final policies = customerTxs
      .where((t) => t.transactionType == 'expense' && !t.isAdjustment)
      .toList(growable: false);

  final incomesByParent = <int, List<TransactionModel>>{};
  for (final t in customerTxs) {
    if (t.transactionType == 'income' && t.parentTransactionId != null) {
      incomesByParent
          .putIfAbsent(t.parentTransactionId!, () => <TransactionModel>[])
          .add(t);
    }
  }

  final installmentsByTx = <int, List<PolicyInstallmentModel>>{};
  for (final inst in snapshot.policyInstallments) {
    installmentsByTx
        .putIfAbsent(inst.transactionId, () => <PolicyInstallmentModel>[])
        .add(inst);
  }

  final docsByTx = <int, List<CustomerDocumentModel>>{};
  for (final doc in snapshot.customerDocuments) {
    if (doc.customerId == customerId && doc.transactionId != null) {
      docsByTx
          .putIfAbsent(doc.transactionId!, () => <CustomerDocumentModel>[])
          .add(doc);
    }
  }

  final summaries = <PolicyGroupSummary>[];
  for (final policy in policies) {
    final collections = List<TransactionModel>.from(
      incomesByParent[policy.id] ?? const <TransactionModel>[],
    )..sort((a, b) {
        final cmp = b.date.compareTo(a.date);
        return cmp != 0 ? cmp : b.id.compareTo(a.id);
      });

    final paidAmount = collections.fold<double>(
      0.0,
      (sum, item) => sum + item.amount.abs(),
    );
    final remaining = math.max(0.0, policy.amount.abs() - paidAmount);

    final installments = List<PolicyInstallmentModel>.from(
      installmentsByTx[policy.id] ?? const <PolicyInstallmentModel>[],
    )..sort((a, b) {
        final cmp = a.dueDate.compareTo(b.dueDate);
        return cmp != 0 ? cmp : a.installmentNo.compareTo(b.installmentNo);
      });

    final linkedDocs = List<CustomerDocumentModel>.from(
      docsByTx[policy.id] ?? const <CustomerDocumentModel>[],
    )..sort((a, b) {
        final cmp = b.createdAt.compareTo(a.createdAt);
        return cmp != 0 ? cmp : b.id.compareTo(a.id);
      });

    summaries.add(
      PolicyGroupSummary(
        policy: policy,
        collections: List<TransactionModel>.unmodifiable(collections),
        installments: List<PolicyInstallmentModel>.unmodifiable(installments),
        linkedDocuments: List<CustomerDocumentModel>.unmodifiable(linkedDocs),
        paidAmount: paidAmount,
        remainingAmount: remaining,
      ),
    );
  }

  summaries.sort((a, b) {
    final aUnpaid = a.remainingAmount > 0.005 ? 0 : 1;
    final bUnpaid = b.remainingAmount > 0.005 ? 0 : 1;
    if (aUnpaid != bUnpaid) return aUnpaid.compareTo(bUnpaid);
    final dateCmp = b.policy.date.compareTo(a.policy.date);
    if (dateCmp != 0) return dateCmp;
    return b.policy.id.compareTo(a.policy.id);
  });

  return summaries;
}

List<RenewalEntry> buildRenewalEntries(
  SnapshotPayload snapshot, {
  RenewalSegment segment = RenewalSegment.all,
  String query = '',
  String? companyFilter,
  String? policyTypeFilter,
  DateTime? now,
}) {
  final ref = (now ?? DateTime.now()).toLocal();
  final customerById = <int, CustomerModel>{
    for (final c in snapshot.customers) c.id: c,
  };
  final docByTxId = <int, CustomerDocumentModel>{};
  for (final doc in snapshot.customerDocuments) {
    if (doc.transactionId != null && !docByTxId.containsKey(doc.transactionId)) {
      docByTxId[doc.transactionId!] = doc;
    }
  }

  final entries = <RenewalEntry>[];

  if (segment != RenewalSegment.externalOnly) {
    for (final tx in snapshot.transactions) {
      if (tx.transactionType != 'expense' || tx.isAdjustment || tx.isRenewed) {
        continue;
      }
      final due = computeDueStatus(tx.endDate, now: ref);
      if (due == null) continue;
      final customer = customerById[tx.customerId];
      final linkedDoc = docByTxId[tx.id];
      entries.add(
        RenewalEntry(
          isExternal: false,
          customerName: customer?.fullName ?? 'Müşteri #${tx.customerId}',
          endDate: tx.endDate ?? '',
          dueStatus: due,
          premiumTry: tx.amount.abs(),
          currency: tx.currency,
          originalAmount: tx.originalAmount,
          exchangeRate: tx.exchangeRate,
          insuranceCompany: tx.insuranceCompany,
          policyType: tx.policyType,
          policyNo: tx.policyNo,
          plateNo: tx.plateNo ?? customer?.plateNo,
          phone: customer?.phone,
          tcNo: customer?.tcNo,
          customer: customer,
          transaction: tx,
          pdfRelPath: linkedDoc?.relPath,
          pdfFileName: linkedDoc?.fileName,
          pdfTitle: linkedDoc?.title,
        ),
      );
    }
  }

  for (final ext in snapshot.externalPolicies) {
    if (ext.isRenewed) continue;
    final due = computeDueStatus(ext.endDate, now: ref);
    if (due == null) continue;
    final hasPdf = ext.pdfRelPath != null && ext.pdfRelPath!.trim().isNotEmpty;
    entries.add(
      RenewalEntry(
        isExternal: true,
        customerName: ext.customerName.isEmpty ? 'Dış Müşteri' : ext.customerName,
        endDate: ext.endDate,
        dueStatus: due,
        premiumTry: ext.premium.abs(),
        currency: ext.currency,
        originalAmount: ext.originalAmount,
        exchangeRate: ext.exchangeRate,
        insuranceCompany: ext.insuranceCompany,
        policyType: ext.policyType,
        policyNo: ext.policyNo,
        plateNo: ext.plateNo,
        phone: ext.phone,
        tcNo: ext.tcNo,
        externalPolicy: ext,
        pdfRelPath: hasPdf ? ext.pdfRelPath!.trim() : null,
        pdfFileName: hasPdf
            ? '${(ext.policyNo?.trim().isNotEmpty ?? false) ? ext.policyNo!.trim() : 'dis_police_${ext.id}'}.pdf'
            : null,
        pdfTitle: hasPdf
            ? '${ext.customerName} - ${ext.policyType ?? 'Dış Poliçe'}'
            : null,
      ),
    );
  }

  final q = trLower(query.trim());
  final comp = companyFilter?.trim();
  final pType = policyTypeFilter?.trim();

  final filtered = entries.where((e) {
    switch (segment) {
      case RenewalSegment.days15:
        if (e.dueStatus.diffDays < 0 || e.dueStatus.diffDays > 15) return false;
      case RenewalSegment.days30:
        if (e.dueStatus.diffDays < 0 || e.dueStatus.diffDays > 30) return false;
      case RenewalSegment.days60:
        if (e.dueStatus.diffDays < 0 || e.dueStatus.diffDays > 60) return false;
      case RenewalSegment.overdue:
        if (e.dueStatus.diffDays >= 0) return false;
      case RenewalSegment.externalOnly:
        if (!e.isExternal) return false;
      case RenewalSegment.all:
        break;
    }

    if (comp != null && comp.isNotEmpty && comp != 'Tümü') {
      if (trLower(e.insuranceCompany) != trLower(comp)) return false;
    }
    if (pType != null && pType.isNotEmpty && pType != 'Tümü') {
      if (trLower(e.policyType) != trLower(pType)) return false;
    }
    if (q.isNotEmpty) {
      final hay = <String>[
        e.customerName,
        e.plateNo ?? '',
        e.policyNo ?? '',
        e.phone ?? '',
        e.tcNo ?? '',
        e.insuranceCompany ?? '',
        e.policyType ?? '',
      ];
      if (!hay.any((item) => trLower(item).contains(q))) return false;
    }
    return true;
  }).toList();

  filtered.sort((a, b) {
    final diffCmp = a.dueStatus.diffDays.compareTo(b.dueStatus.diffDays);
    if (diffCmp != 0) return diffCmp;
    return a.endDate.compareTo(b.endDate);
  });

  return filtered;
}
