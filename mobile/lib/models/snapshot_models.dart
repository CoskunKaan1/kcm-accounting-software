import 'dart:convert';

import 'package:flutter/foundation.dart';

int _asInt(dynamic value, {int fallback = 0}) {
  if (value is int) return value;
  if (value is num) return value.toInt();
  if (value is String) return int.tryParse(value.trim()) ?? fallback;
  return fallback;
}

int? _asNullableInt(dynamic value) {
  if (value == null) return null;
  if (value is int) return value;
  if (value is num) return value.toInt();
  if (value is String) {
    final trimmed = value.trim();
    if (trimmed.isEmpty) return null;
    return int.tryParse(trimmed);
  }
  return null;
}

double _asDouble(dynamic value, {double fallback = 0.0}) {
  if (value is double) return value;
  if (value is num) return value.toDouble();
  if (value is String) {
    final normalized = value.trim().replaceAll(',', '.');
    return double.tryParse(normalized) ?? fallback;
  }
  return fallback;
}

double? _asNullableDouble(dynamic value) {
  if (value == null) return null;
  if (value is double) return value;
  if (value is num) return value.toDouble();
  if (value is String) {
    final trimmed = value.trim();
    if (trimmed.isEmpty) return null;
    return double.tryParse(trimmed.replaceAll(',', '.'));
  }
  return null;
}

bool _asBool(dynamic value, {bool fallback = false}) {
  if (value is bool) return value;
  if (value is num) return value != 0;
  if (value is String) {
    final lower = value.trim().toLowerCase();
    if (lower == '1' || lower == 'true' || lower == 'yes') return true;
    if (lower == '0' || lower == 'false' || lower == 'no' || lower.isEmpty) {
      return false;
    }
  }
  return fallback;
}

String _asString(dynamic value, {String fallback = ''}) {
  if (value == null) return fallback;
  return value.toString();
}

String? _asNullableString(dynamic value) {
  if (value == null) return null;
  final s = value.toString();
  return s.isEmpty ? null : s;
}

dynamic _maybeDecodeJson(dynamic value) {
  if (value is String) {
    final trimmed = value.trim();
    if (trimmed.isEmpty) return null;
    try {
      return jsonDecode(trimmed);
    } on FormatException {
      return null;
    }
  }
  return value;
}

@immutable
class AgencyProfile {
  const AgencyProfile({
    this.agencyName = '',
    this.levhaNo = '',
    this.taxOffice = '',
    this.taxNo = '',
    this.phone = '',
    this.address = '',
    this.pdfFooter = '',
  });

  final String agencyName;
  final String levhaNo;
  final String taxOffice;
  final String taxNo;
  final String phone;
  final String address;
  final String pdfFooter;

  /// Accepts both `PROJECT.md #3` (`agency_*`) and `Database.get_agency_profile()` short keys.
  factory AgencyProfile.fromJson(Map<String, dynamic> json) {
    return AgencyProfile(
      agencyName: _asString(json['agency_name'] ?? json['name']),
      levhaNo: _asString(json['agency_levha_no'] ?? json['levha_no']),
      taxOffice: _asString(json['agency_tax_office'] ?? json['tax_office']),
      taxNo: _asString(json['agency_tax_no'] ?? json['tax_no']),
      phone: _asString(json['agency_phone'] ?? json['phone']),
      address: _asString(json['agency_address'] ?? json['address']),
      pdfFooter: _asString(json['agency_pdf_footer'] ?? json['pdf_footer']),
    );
  }
}

@immutable
class WhatsappTemplate {
  const WhatsappTemplate({required this.title, required this.body});

  final String title;
  final String body;
}

@immutable
class SafeSettings {
  const SafeSettings({
    this.monthlyTarget = 0.0,
    this.notificationDays = 30,
    this.criticalDays = 7,
    this.tcmbRateType = 'forex_selling',
    this.defaultPolicyCurrency = 'TRY',
    this.customCompanies = const <String>[],
    this.customPolicyTypes = const <String>[],
    this.commissionRates = const <String, double>{},
    this.whatsappTemplates = const <String, WhatsappTemplate>{},
  });

  final double monthlyTarget;
  final int notificationDays;
  final int criticalDays;
  final String tcmbRateType;
  final String defaultPolicyCurrency;
  final List<String> customCompanies;
  final List<String> customPolicyTypes;
  final Map<String, double> commissionRates;
  final Map<String, WhatsappTemplate> whatsappTemplates;

  factory SafeSettings.fromJson(Map<String, dynamic> json) {
    final companiesDecoded = _maybeDecodeJson(json['custom_companies_json']);
    final customCompanies = <String>[
      if (companiesDecoded is List)
        for (final item in companiesDecoded)
          if (item != null && item.toString().trim().isNotEmpty)
            item.toString().trim(),
    ];

    final typesDecoded = _maybeDecodeJson(json['custom_policy_types_json']);
    final customPolicyTypes = <String>[
      if (typesDecoded is List)
        for (final item in typesDecoded)
          if (item != null && item.toString().trim().isNotEmpty)
            item.toString().trim(),
    ];

    final commDecoded = _maybeDecodeJson(json['commission_rates_json']);
    final commissionRates = <String, double>{};
    if (commDecoded is Map) {
      for (final entry in commDecoded.entries) {
        commissionRates[entry.key.toString()] = _asDouble(entry.value);
      }
    }

    final waDecoded = _maybeDecodeJson(json['whatsapp_templates_json']);
    final whatsappTemplates = <String, WhatsappTemplate>{};
    if (waDecoded is Map) {
      for (final entry in waDecoded.entries) {
        final key = entry.key.toString();
        final val = entry.value;
        if (val is Map) {
          whatsappTemplates[key] = WhatsappTemplate(
            title: _asString(val['title']),
            body: _asString(val['body']),
          );
        } else if (val is List && val.length >= 2) {
          whatsappTemplates[key] = WhatsappTemplate(
            title: _asString(val[0]),
            body: _asString(val[1]),
          );
        }
      }
    }

    return SafeSettings(
      monthlyTarget: _asDouble(json['monthly_target']),
      notificationDays: _asInt(json['notification_days'], fallback: 30),
      criticalDays: _asInt(json['critical_days'], fallback: 7),
      tcmbRateType: _asString(json['tcmb_rate_type'], fallback: 'forex_selling'),
      defaultPolicyCurrency:
          _asString(json['default_policy_currency'], fallback: 'TRY'),
      customCompanies: List<String>.unmodifiable(customCompanies),
      customPolicyTypes: List<String>.unmodifiable(customPolicyTypes),
      commissionRates: Map<String, double>.unmodifiable(commissionRates),
      whatsappTemplates:
          Map<String, WhatsappTemplate>.unmodifiable(whatsappTemplates),
    );
  }
}

@immutable
class CustomerModel {
  const CustomerModel({
    required this.id,
    required this.firstName,
    required this.lastName,
    this.tcNo,
    this.phone,
    this.address,
    this.notes,
    this.debt = 0.0,
    this.plateNo,
    this.ruhsatNo,
  });

  final int id;
  final String firstName;
  final String lastName;
  final String? tcNo;
  final String? phone;
  final String? address;
  final String? notes;
  final double debt;
  final String? plateNo;
  final String? ruhsatNo;

  String get fullName => '$firstName $lastName'.trim();

  factory CustomerModel.fromJson(Map<String, dynamic> json) {
    return CustomerModel(
      id: _asInt(json['id']),
      firstName: _asString(json['first_name']),
      lastName: _asString(json['last_name']),
      tcNo: _asNullableString(json['tc_no']),
      phone: _asNullableString(json['phone']),
      address: _asNullableString(json['address']),
      notes: _asNullableString(json['notes']),
      debt: _asDouble(json['debt']),
      plateNo: _asNullableString(json['plate_no']),
      ruhsatNo: _asNullableString(json['ruhsat_no']),
    );
  }
}

@immutable
class TransactionModel {
  const TransactionModel({
    required this.id,
    required this.customerId,
    required this.amount,
    this.description,
    required this.transactionType,
    required this.paymentType,
    required this.date,
    this.policyType,
    this.insuranceCompany,
    this.policyNo,
    this.plateNo,
    this.endDate,
    this.ruhsatNo,
    this.isAdjustment = false,
    this.isRenewed = false,
    this.currency = 'TRY',
    this.originalAmount,
    this.exchangeRate = 1.0,
    this.commissionRate,
    this.commissionAmount,
    this.installmentCount = 1,
    this.parentTransactionId,
  });

  final int id;
  final int customerId;
  final double amount;
  final String? description;
  final String transactionType;
  final String paymentType;
  final String date;
  final String? policyType;
  final String? insuranceCompany;
  final String? policyNo;
  final String? plateNo;
  final String? endDate;
  final String? ruhsatNo;
  final bool isAdjustment;
  final bool isRenewed;
  final String currency;
  final double? originalAmount;
  final double exchangeRate;
  final double? commissionRate;
  final double? commissionAmount;
  final int installmentCount;
  final int? parentTransactionId;

  factory TransactionModel.fromJson(Map<String, dynamic> json) {
    return TransactionModel(
      id: _asInt(json['id']),
      customerId: _asInt(json['customer_id']),
      amount: _asDouble(json['amount']),
      description: _asNullableString(json['description']),
      transactionType: _asString(json['transaction_type']),
      paymentType: _asString(json['payment_type']),
      date: _asString(json['date']),
      policyType: _asNullableString(json['policy_type']),
      insuranceCompany: _asNullableString(json['insurance_company']),
      policyNo: _asNullableString(json['policy_no']),
      plateNo: _asNullableString(json['plate_no']),
      endDate: _asNullableString(json['end_date']),
      ruhsatNo: _asNullableString(json['ruhsat_no']),
      isAdjustment: _asBool(json['is_adjustment']),
      isRenewed: _asBool(json['is_renewed']),
      currency: _asString(json['currency'], fallback: 'TRY'),
      originalAmount: _asNullableDouble(json['original_amount']),
      exchangeRate: _asDouble(json['exchange_rate'], fallback: 1.0),
      commissionRate: _asNullableDouble(json['commission_rate']),
      commissionAmount: _asNullableDouble(json['commission_amount']),
      installmentCount: _asInt(json['installment_count'], fallback: 1),
      parentTransactionId: _asNullableInt(json['parent_transaction_id']),
    );
  }
}

@immutable
class ExternalPolicyModel {
  const ExternalPolicyModel({
    required this.id,
    required this.customerName,
    this.tcNo,
    this.phone,
    this.plateNo,
    this.ruhsatNo,
    this.chassisNo,
    this.insuranceCompany,
    this.policyType,
    this.policyNo,
    this.issueDate,
    required this.endDate,
    this.premium = 0.0,
    this.notes,
    this.createdAt,
    this.isRenewed = false,
    this.currency = 'TRY',
    this.originalAmount,
    this.exchangeRate = 1.0,
    this.pdfRelPath,
  });

  final int id;
  final String customerName;
  final String? tcNo;
  final String? phone;
  final String? plateNo;
  final String? ruhsatNo;
  final String? chassisNo;
  final String? insuranceCompany;
  final String? policyType;
  final String? policyNo;
  final String? issueDate;
  final String endDate;
  final double premium;
  final String? notes;
  final String? createdAt;
  final bool isRenewed;
  final String currency;
  final double? originalAmount;
  final double exchangeRate;
  final String? pdfRelPath;

  factory ExternalPolicyModel.fromJson(Map<String, dynamic> json) {
    return ExternalPolicyModel(
      id: _asInt(json['id']),
      customerName: _asString(json['customer_name']),
      tcNo: _asNullableString(json['tc_no']),
      phone: _asNullableString(json['phone']),
      plateNo: _asNullableString(json['plate_no']),
      ruhsatNo: _asNullableString(json['ruhsat_no']),
      chassisNo: _asNullableString(json['chassis_no']),
      insuranceCompany: _asNullableString(json['insurance_company']),
      policyType: _asNullableString(json['policy_type']),
      policyNo: _asNullableString(json['policy_no']),
      issueDate: _asNullableString(json['issue_date']),
      endDate: _asString(json['end_date']),
      premium: _asDouble(json['premium']),
      notes: _asNullableString(json['notes']),
      createdAt: _asNullableString(json['created_at']),
      isRenewed: _asBool(json['is_renewed']),
      currency: _asString(json['currency'], fallback: 'TRY'),
      originalAmount: _asNullableDouble(json['original_amount']),
      exchangeRate: _asDouble(json['exchange_rate'], fallback: 1.0),
      pdfRelPath: _asNullableString(json['pdf_rel_path']),
    );
  }
}

@immutable
class PolicyInstallmentModel {
  const PolicyInstallmentModel({
    required this.id,
    required this.transactionId,
    required this.installmentNo,
    required this.dueDate,
    required this.amount,
    this.isPaid = false,
    this.paidDate,
    this.paymentTxId,
  });

  final int id;
  final int transactionId;
  final int installmentNo;
  final String dueDate;
  final double amount;
  final bool isPaid;
  final String? paidDate;
  final int? paymentTxId;

  factory PolicyInstallmentModel.fromJson(Map<String, dynamic> json) {
    return PolicyInstallmentModel(
      id: _asInt(json['id']),
      transactionId: _asInt(json['transaction_id']),
      installmentNo: _asInt(json['installment_no']),
      dueDate: _asString(json['due_date']),
      amount: _asDouble(json['amount']),
      isPaid: _asBool(json['is_paid']),
      paidDate: _asNullableString(json['paid_date']),
      paymentTxId: _asNullableInt(json['payment_tx_id']),
    );
  }
}

@immutable
class CustomerDocumentModel {
  const CustomerDocumentModel({
    required this.id,
    required this.customerId,
    this.transactionId,
    this.docType = 'Poliçe PDF',
    required this.title,
    required this.fileName,
    required this.relPath,
    this.fileSize = 0,
    required this.createdAt,
  });

  final int id;
  final int customerId;
  final int? transactionId;
  final String docType;
  final String title;
  final String fileName;
  final String relPath;
  final int fileSize;
  final String createdAt;

  factory CustomerDocumentModel.fromJson(Map<String, dynamic> json) {
    return CustomerDocumentModel(
      id: _asInt(json['id']),
      customerId: _asInt(json['customer_id']),
      transactionId: _asNullableInt(json['transaction_id']),
      docType: _asString(json['doc_type'], fallback: 'Poliçe PDF'),
      title: _asString(json['title']),
      fileName: _asString(json['file_name']),
      relPath: _asString(json['rel_path']),
      fileSize: _asInt(json['file_size']),
      createdAt: _asString(json['created_at']),
    );
  }
}

@immutable
class ExchangeRateModel {
  const ExchangeRateModel({
    required this.currency,
    this.name,
    this.forexBuying = 1.0,
    this.forexSelling = 1.0,
    this.banknoteSelling = 1.0,
    this.bulletinDate,
    this.updatedAt,
  });

  final String currency;
  final String? name;
  final double forexBuying;
  final double forexSelling;
  final double banknoteSelling;
  final String? bulletinDate;
  final String? updatedAt;

  factory ExchangeRateModel.fromJson(Map<String, dynamic> json) {
    return ExchangeRateModel(
      currency: _asString(json['currency']),
      name: _asNullableString(json['name']),
      forexBuying: _asDouble(json['forex_buying'], fallback: 1.0),
      forexSelling: _asDouble(json['forex_selling'], fallback: 1.0),
      banknoteSelling: _asDouble(json['banknote_selling'], fallback: 1.0),
      bulletinDate: _asNullableString(json['bulletin_date']),
      updatedAt: _asNullableString(json['updated_at']),
    );
  }
}

@immutable
class SnapshotPayload {
  const SnapshotPayload({
    required this.schemaVersion,
    required this.exportedAt,
    required this.agencyProfile,
    required this.settings,
    required this.customers,
    required this.transactions,
    required this.externalPolicies,
    required this.policyInstallments,
    required this.customerDocuments,
    required this.exchangeRates,
  });

  final int schemaVersion;
  final String exportedAt;
  final AgencyProfile agencyProfile;
  final SafeSettings settings;
  final List<CustomerModel> customers;
  final List<TransactionModel> transactions;
  final List<ExternalPolicyModel> externalPolicies;
  final List<PolicyInstallmentModel> policyInstallments;
  final List<CustomerDocumentModel> customerDocuments;
  final List<ExchangeRateModel> exchangeRates;

  factory SnapshotPayload.fromJson(Map<String, dynamic> json) {
    List<T> parseList<T>(
      String key,
      T Function(Map<String, dynamic>) builder,
    ) {
      final raw = json[key];
      if (raw is! List) return List<T>.empty();
      return List<T>.unmodifiable(
        raw
            .whereType<Map>()
            .map((e) => builder(Map<String, dynamic>.from(e))),
      );
    }

    final rawAgency = json['agency_profile'];
    final rawSettings = json['settings'];

    return SnapshotPayload(
      schemaVersion: _asInt(json['schema_version'], fallback: 1),
      exportedAt: _asString(json['exported_at']),
      agencyProfile: rawAgency is Map
          ? AgencyProfile.fromJson(Map<String, dynamic>.from(rawAgency))
          : const AgencyProfile(),
      settings: rawSettings is Map
          ? SafeSettings.fromJson(Map<String, dynamic>.from(rawSettings))
          : const SafeSettings(),
      customers: parseList('customers', CustomerModel.fromJson),
      transactions: parseList('transactions', TransactionModel.fromJson),
      externalPolicies:
          parseList('external_policies', ExternalPolicyModel.fromJson),
      policyInstallments:
          parseList('policy_installments', PolicyInstallmentModel.fromJson),
      customerDocuments:
          parseList('customer_documents', CustomerDocumentModel.fromJson),
      exchangeRates: parseList('exchange_rates', ExchangeRateModel.fromJson),
    );
  }
}
