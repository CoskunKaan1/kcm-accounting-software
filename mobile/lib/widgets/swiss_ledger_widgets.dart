import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../models/snapshot_models.dart';
import '../theme/swiss_ledger_theme.dart';
import '../utils/tr_utils.dart';

typedef ExternalUrlLauncher = Future<bool> Function(Uri uri);

Future<bool> defaultExternalUrlLauncher(Uri uri) {
  return launchUrl(uri, mode: LaunchMode.externalApplication);
}

Future<void> launchPhoneDialer(
  BuildContext context,
  String? phone, {
  ExternalUrlLauncher? launcher,
}) async {
  final raw = (phone ?? '').trim();
  final digits = raw.replaceAll(RegExp(r'[^\d+]'), '');
  if (digits.length < 7) {
    if (!context.mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(content: Text('Geçerli bir telefon numarası bulunamadı.')),
    );
    return;
  }

  final uri = Uri(scheme: 'tel', path: digits);
  final launch = launcher ?? defaultExternalUrlLauncher;
  final ok = await launch(uri);
  if (!ok && context.mounted) {
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(content: Text('Arama ekranı başlatılamadı.')),
    );
  }
}

Color toneForeground(SwissLedgerColors colors, LedgerTone tone) {
  switch (tone) {
    case LedgerTone.danger:
      return colors.danger;
    case LedgerTone.warning:
      return colors.accentAmber;
    case LedgerTone.info:
      return colors.accent;
    case LedgerTone.success:
      return colors.success;
  }
}

Color toneBackground(SwissLedgerColors colors, LedgerTone tone) {
  switch (tone) {
    case LedgerTone.danger:
      return colors.dangerSoft;
    case LedgerTone.warning:
      return colors.accentAmberSoft;
    case LedgerTone.info:
      return colors.accentSoft;
    case LedgerTone.success:
      return colors.successSoft;
  }
}

/// Swiss Ledger card with 1px hairline border and optional 4px left hero bar
/// or 3px top KPI accent bar.
class LedgerCard extends StatelessWidget {
  const LedgerCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(14),
    this.leftAccentColor,
    this.topAccentColor,
    this.backgroundColor,
    this.onTap,
    this.borderRadius = 10,
  });

  final Widget child;
  final EdgeInsetsGeometry padding;
  final Color? leftAccentColor;
  final Color? topAccentColor;
  final Color? backgroundColor;
  final VoidCallback? onTap;
  final double borderRadius;

  @override
  Widget build(BuildContext context) {
    final colors = context.ledgerColors;
    final radius = BorderRadius.circular(borderRadius);

    Widget content = Padding(
      padding: padding,
      child: child,
    );

    if (leftAccentColor != null) {
      content = IntrinsicHeight(
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            Container(width: 4, color: leftAccentColor),
            Expanded(child: content),
          ],
        ),
      );
    } else if (topAccentColor != null) {
      content = Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Container(height: 3, color: topAccentColor),
          content,
        ],
      );
    }

    return Material(
      color: backgroundColor ?? colors.bgSurface,
      shape: RoundedRectangleBorder(
        borderRadius: radius,
        side: BorderSide(color: colors.border, width: 1),
      ),
      clipBehavior: Clip.antiAlias,
      child: onTap != null
          ? InkWell(
              onTap: onTap,
              borderRadius: radius,
              child: content,
            )
          : content,
    );
  }
}

class LedgerBadgePill extends StatelessWidget {
  const LedgerBadgePill({
    super.key,
    required this.label,
    required this.tone,
    this.icon,
    this.compact = false,
  });

  final String label;
  final LedgerTone tone;
  final IconData? icon;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final colors = context.ledgerColors;
    final fg = toneForeground(colors, tone);
    final bg = toneBackground(colors, tone);

    return Container(
      padding: EdgeInsets.symmetric(
        horizontal: compact ? 7 : 9,
        vertical: compact ? 3 : 4,
      ),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(9),
        border: Border.all(color: fg.withValues(alpha: 0.45), width: 1),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          if (icon != null) ...<Widget>[
            Icon(icon, size: compact ? 12 : 13, color: fg),
            const SizedBox(width: 4),
          ],
          Text(
            label,
            style: TextStyle(
              fontSize: compact ? 11 : 11.5,
              fontWeight: FontWeight.w700,
              color: fg,
              height: 1.1,
            ),
          ),
        ],
      ),
    );
  }
}

class PlateTag extends StatelessWidget {
  const PlateTag({super.key, required this.plate});

  final String plate;

  @override
  Widget build(BuildContext context) {
    final colors = context.ledgerColors;
    final trimmed = plate.trim();
    if (trimmed.isEmpty) return const SizedBox.shrink();

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
      decoration: BoxDecoration(
        color: colors.accentSoft,
        borderRadius: BorderRadius.circular(5),
        border: Border.all(color: colors.border, width: 1),
      ),
      child: Text(
        trimmed.toUpperCase(),
        style: monoStyle(
          fontSize: 11.5,
          fontWeight: FontWeight.w700,
          color: colors.accent,
          letterSpacing: 0.4,
        ),
      ),
    );
  }
}

class LedgerSegmentOption<T> {
  const LedgerSegmentOption({required this.value, required this.label});

  final T value;
  final String label;
}

class LedgerSegmentedBar<T> extends StatelessWidget {
  const LedgerSegmentedBar({
    super.key,
    required this.options,
    required this.selected,
    required this.onChanged,
    this.scrollable = false,
  });

  final List<LedgerSegmentOption<T>> options;
  final T selected;
  final ValueChanged<T> onChanged;
  final bool scrollable;

  @override
  Widget build(BuildContext context) {
    final colors = context.ledgerColors;

    Widget buildItem(LedgerSegmentOption<T> opt) {
      final isSelected = opt.value == selected;
      return InkWell(
        onTap: () => onChanged(opt.value),
        borderRadius: BorderRadius.circular(6),
        child: AnimatedContainer(
          duration: const Duration(milliseconds: 160),
          curve: Curves.easeOutCubic,
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          decoration: BoxDecoration(
            color: isSelected ? colors.bgSurface : Colors.transparent,
            borderRadius: BorderRadius.circular(6),
            border: isSelected
                ? Border.all(color: colors.border, width: 1)
                : Border.all(color: Colors.transparent, width: 1),
          ),
          alignment: Alignment.center,
          child: Text(
            opt.label,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(
              fontSize: 12.5,
              fontWeight: isSelected ? FontWeight.w700 : FontWeight.w600,
              color: isSelected ? colors.accent : colors.textSecondary,
            ),
          ),
        ),
      );
    }

    return Container(
      padding: const EdgeInsets.all(3),
      decoration: BoxDecoration(
        color: colors.bgElevated,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: colors.border, width: 1),
      ),
      child: scrollable
          ? SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  for (var i = 0; i < options.length; i++) ...<Widget>[
                    if (i > 0) const SizedBox(width: 2),
                    buildItem(options[i]),
                  ],
                ],
              ),
            )
          : Row(
              children: <Widget>[
                for (var i = 0; i < options.length; i++) ...<Widget>[
                  if (i > 0) const SizedBox(width: 2),
                  Expanded(child: buildItem(options[i])),
                ],
              ],
            ),
    );
  }
}

class LedgerEmptyState extends StatelessWidget {
  const LedgerEmptyState({
    super.key,
    required this.icon,
    required this.title,
    required this.description,
    this.actionLabel,
    this.onAction,
  });

  final IconData icon;
  final String title;
  final String description;
  final String? actionLabel;
  final VoidCallback? onAction;

  @override
  Widget build(BuildContext context) {
    final colors = context.ledgerColors;
    return Center(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            Container(
              width: 52,
              height: 52,
              decoration: BoxDecoration(
                color: colors.bgElevated,
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: colors.border, width: 1),
              ),
              child: Icon(icon, size: 26, color: colors.textMuted),
            ),
            const SizedBox(height: 14),
            Text(
              title,
              textAlign: TextAlign.center,
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 6),
            Text(
              description,
              textAlign: TextAlign.center,
              style: Theme.of(context)
                  .textTheme
                  .bodySmall
                  ?.copyWith(color: colors.textSecondary),
            ),
            if (actionLabel != null && onAction != null) ...<Widget>[
              const SizedBox(height: 14),
              OutlinedButton(
                onPressed: onAction,
                child: Text(actionLabel!),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// Opens a Swiss Ledger WhatsApp composer bottom sheet prefilled from
/// `SafeSettings.whatsappTemplates` merged with desktop defaults.
Future<void> showWhatsappComposerSheet({
  required BuildContext context,
  required SnapshotPayload snapshot,
  required String customerName,
  String? phone,
  String? plateNo,
  String? policyType,
  String? dueDate,
  String? policyNo,
  String? insuranceCompany,
  double? balanceOrAmount,
  String currency = 'TRY',
  String? initialTemplateKey,
  ExternalUrlLauncher? launcher,
}) async {
  final cleanedPhone = cleanPhoneForWhatsapp(phone);
  if (!isValidWhatsappPhone(cleanedPhone)) {
    if (!context.mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(
        content: Text('WhatsApp için geçerli bir cep telefonu numarası bulunamadı.'),
      ),
    );
    return;
  }

  final templates =
      resolveWhatsappTemplates(snapshot.settings.whatsappTemplates);
  final templateKeys = templates.keys.toList(growable: false);
  var selectedKey = (initialTemplateKey != null &&
          templates.containsKey(initialTemplateKey))
      ? initialTemplateKey
      : templateKeys.first;

  final agencyName = snapshot.agencyProfile.agencyName.trim().isNotEmpty
      ? snapshot.agencyProfile.agencyName.trim()
      : 'KCM Sigorta';
  final formattedAmount = formatCurrency(balanceOrAmount ?? 0, currency: currency);
  final formattedDue = formatDateTr(dueDate, fallback: dueDate ?? '');

  final placeholders = <String, String>{
    'ad_soyad': customerName.trim(),
    'bakiye': formattedAmount,
    'tutar': formattedAmount,
    'plaka': (plateNo ?? '').trim().toUpperCase(),
    'police_turu': (policyType ?? '').trim(),
    'brans': (policyType ?? '').trim(),
    'vade_tarihi': formattedDue,
    'bitis_tarihi': formattedDue,
    'police_no': (policyNo ?? '').trim(),
    'sigorta_sirketi': (insuranceCompany ?? '').trim(),
    'acente_adi': agencyName,
    'acente_telefon': snapshot.agencyProfile.phone.trim(),
  };

  final bodyController = TextEditingController(
    text: formatWhatsappTemplate(templates[selectedKey]!.body, placeholders),
  );

  await showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    backgroundColor: Colors.transparent,
    builder: (BuildContext sheetContext) {
      final colors = sheetContext.ledgerColors;
      return StatefulBuilder(
        builder: (BuildContext ctx, StateSetter setSheetState) {
          return Padding(
            padding: EdgeInsets.only(
              bottom: MediaQuery.of(ctx).viewInsets.bottom,
            ),
            child: Container(
              decoration: BoxDecoration(
                color: colors.bgSurface,
                borderRadius:
                    const BorderRadius.vertical(top: Radius.circular(14)),
                border: Border(
                  top: BorderSide(color: colors.border, width: 1),
                ),
              ),
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 20),
              child: SingleChildScrollView(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: <Widget>[
                    Center(
                      child: Container(
                        width: 36,
                        height: 4,
                        decoration: BoxDecoration(
                          color: colors.borderStrong,
                          borderRadius: BorderRadius.circular(2),
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                    Row(
                      children: <Widget>[
                        Icon(
                          Icons.chat_bubble_outline_rounded,
                          color: colors.whatsapp,
                          size: 20,
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: <Widget>[
                              Text(
                                'WhatsApp Mesajı Hazırla',
                                style: Theme.of(ctx).textTheme.titleMedium,
                              ),
                              Text(
                                '$customerName • +$cleanedPhone',
                                style: monoStyle(
                                  fontSize: 12,
                                  color: colors.textSecondary,
                                ),
                              ),
                            ],
                          ),
                        ),
                        IconButton(
                          tooltip: 'Kapat',
                          onPressed: () => Navigator.of(sheetContext).pop(),
                          icon: const Icon(Icons.close_rounded),
                        ),
                      ],
                    ),
                    const SizedBox(height: 12),
                    DropdownButtonFormField<String>(
                      initialValue: selectedKey,
                      decoration: const InputDecoration(
                        labelText: 'Mesaj Şablonu',
                      ),
                      items: <DropdownMenuItem<String>>[
                        for (final key in templateKeys)
                          DropdownMenuItem<String>(
                            value: key,
                            child: Text(
                              templates[key]!.title.isEmpty
                                  ? key
                                  : templates[key]!.title,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                      ],
                      onChanged: (String? nextKey) {
                        if (nextKey == null) return;
                        setSheetState(() {
                          selectedKey = nextKey;
                          bodyController.text = formatWhatsappTemplate(
                            templates[nextKey]!.body,
                            placeholders,
                          );
                        });
                      },
                    ),
                    const SizedBox(height: 12),
                    TextField(
                      controller: bodyController,
                      maxLines: 6,
                      minLines: 4,
                      decoration: const InputDecoration(
                        labelText: 'Mesaj İçeriği',
                        alignLabelWithHint: true,
                      ),
                    ),
                    const SizedBox(height: 14),
                    FilledButton.icon(
                      style: FilledButton.styleFrom(
                        backgroundColor: colors.whatsapp,
                        foregroundColor: Colors.white,
                      ),
                      onPressed: () async {
                        final text = bodyController.text.trim();
                        final uri = Uri.https(
                          'wa.me',
                          '/$cleanedPhone',
                          <String, String>{'text': text},
                        );
                        final launch = launcher ?? defaultExternalUrlLauncher;
                        final ok = await launch(uri);
                        if (sheetContext.mounted) {
                          Navigator.of(sheetContext).pop();
                        }
                        if (!ok && context.mounted) {
                          ScaffoldMessenger.of(context).showSnackBar(
                            const SnackBar(
                              content: Text('WhatsApp açılamadı.'),
                            ),
                          );
                        }
                      },
                      icon: const Icon(Icons.send_rounded),
                      label: const Text('WhatsApp ile Gönder'),
                    ),
                  ],
                ),
              ),
            ),
          );
        },
      );
    },
  );
  bodyController.dispose();
}
