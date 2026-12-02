import 'package:material_ui/material_ui.dart';

/// Swiss Ledger v2.0 design token system matching desktop `ui/theme.py`
/// (`LIGHT_TOKENS` & `DARK_TOKENS`).
@immutable
class SwissLedgerColors extends ThemeExtension<SwissLedgerColors> {
  const SwissLedgerColors({
    required this.brightness,
    required this.bgCanvas,
    required this.bgSurface,
    required this.bgElevated,
    required this.bgSubtle,
    required this.bgHover,
    required this.border,
    required this.borderSubtle,
    required this.borderStrong,
    required this.textPrimary,
    required this.textSecondary,
    required this.textMuted,
    required this.accent,
    required this.accentHover,
    required this.accentSoft,
    required this.accentAmber,
    required this.accentAmberSoft,
    required this.success,
    required this.successHover,
    required this.successSoft,
    required this.danger,
    required this.dangerHover,
    required this.dangerSoft,
    required this.whatsapp,
    required this.whatsappHover,
    required this.selectionBg,
    required this.selectionFg,
    required this.chartPalette,
    required this.sidebarBg,
    required this.sidebarSurface,
    required this.sidebarHover,
    required this.sidebarActiveBg,
    required this.sidebarBorder,
    required this.sidebarText,
    required this.sidebarMuted,
    required this.sidebarAccent,
    required this.sidebarActiveText,
  });

  final Brightness brightness;
  final Color bgCanvas;
  final Color bgSurface;
  final Color bgElevated;
  final Color bgSubtle;
  final Color bgHover;
  final Color border;
  final Color borderSubtle;
  final Color borderStrong;
  final Color textPrimary;
  final Color textSecondary;
  final Color textMuted;
  final Color accent;
  final Color accentHover;
  final Color accentSoft;
  final Color accentAmber;
  final Color accentAmberSoft;
  final Color success;
  final Color successHover;
  final Color successSoft;
  final Color danger;
  final Color dangerHover;
  final Color dangerSoft;
  final Color whatsapp;
  final Color whatsappHover;
  final Color selectionBg;
  final Color selectionFg;
  final List<Color> chartPalette;
  final Color sidebarBg;
  final Color sidebarSurface;
  final Color sidebarHover;
  final Color sidebarActiveBg;
  final Color sidebarBorder;
  final Color sidebarText;
  final Color sidebarMuted;
  final Color sidebarAccent;
  final Color sidebarActiveText;

  static const SwissLedgerColors light = SwissLedgerColors(
    brightness: Brightness.light,
    bgCanvas: Color(0xFFF7F7F5),
    bgSurface: Color(0xFFFFFFFF),
    bgElevated: Color(0xFFEFEFE9),
    bgSubtle: Color(0xFFFAF9F6),
    bgHover: Color(0xFFEAEAE2),
    border: Color(0xFFDCDAD2),
    borderSubtle: Color(0xFFE8E6DF),
    borderStrong: Color(0xFFBFC0B8),
    textPrimary: Color(0xFF141B29),
    textSecondary: Color(0xFF505D70),
    textMuted: Color(0xFF7A8596),
    accent: Color(0xFF0F4C81),
    accentHover: Color(0xFF155E9E),
    accentSoft: Color.fromRGBO(15, 76, 129, 0.10),
    accentAmber: Color(0xFFB86E00),
    accentAmberSoft: Color(0xFFFEF5E7),
    success: Color(0xFF157F52),
    successHover: Color(0xFF116943),
    successSoft: Color(0xFFE8F6EF),
    danger: Color(0xFFC83232),
    dangerHover: Color(0xFFA82525),
    dangerSoft: Color(0xFFFDECEC),
    whatsapp: Color(0xFF16804A),
    whatsappHover: Color(0xFF126A3D),
    selectionBg: Color(0xFFE1ECF7),
    selectionFg: Color(0xFF0F2942),
    chartPalette: <Color>[
      Color(0xFF0F4C81),
      Color(0xFF157F52),
      Color(0xFFB86E00),
      Color(0xFF5B4B8A),
      Color(0xFFC83232),
    ],
    sidebarBg: Color(0xFFE8ECF2),
    sidebarSurface: Color(0xFFDDE3EC),
    sidebarHover: Color(0xFFDAE2EE),
    sidebarActiveBg: Color(0xFFFFFFFF),
    sidebarBorder: Color(0xFFCFD7E3),
    sidebarText: Color(0xFF141E2E),
    sidebarMuted: Color(0xFF4B5B70),
    sidebarAccent: Color(0xFF0F4C81),
    sidebarActiveText: Color(0xFF0F4C81),
  );

  static const SwissLedgerColors dark = SwissLedgerColors(
    brightness: Brightness.dark,
    bgCanvas: Color(0xFF0B1017),
    bgSurface: Color(0xFF121924),
    bgElevated: Color(0xFF192331),
    bgSubtle: Color(0xFF0E151F),
    bgHover: Color(0xFF202D3F),
    border: Color(0xFF233043),
    borderSubtle: Color(0xFF1A2535),
    borderStrong: Color(0xFF354760),
    textPrimary: Color(0xFFEEF2F7),
    textSecondary: Color(0xFF9AA6B8),
    textMuted: Color(0xFF6D7A8E),
    accent: Color(0xFF4DA3FF),
    accentHover: Color(0xFF6EB4FF),
    accentSoft: Color.fromRGBO(77, 163, 255, 0.14),
    accentAmber: Color(0xFFE59A2E),
    accentAmberSoft: Color.fromRGBO(229, 154, 46, 0.16),
    success: Color(0xFF36B37E),
    successHover: Color(0xFF49C590),
    successSoft: Color.fromRGBO(54, 179, 126, 0.16),
    danger: Color(0xFFF05A5A),
    dangerHover: Color(0xFFFF7070),
    dangerSoft: Color.fromRGBO(240, 90, 90, 0.16),
    whatsapp: Color(0xFF239B5E),
    whatsappHover: Color(0xFF2BB26E),
    selectionBg: Color(0xFF1B3352),
    selectionFg: Color(0xFFFFFFFF),
    chartPalette: <Color>[
      Color(0xFF4DA3FF),
      Color(0xFF36B37E),
      Color(0xFFE59A2E),
      Color(0xFF9F8FEF),
      Color(0xFFF05A5A),
    ],
    sidebarBg: Color(0xFF070D16),
    sidebarSurface: Color(0xFF0E1726),
    sidebarHover: Color(0xFF162338),
    sidebarActiveBg: Color.fromRGBO(88, 166, 255, 0.20),
    sidebarBorder: Color(0xFF162234),
    sidebarText: Color(0xFFEEF2F7),
    sidebarMuted: Color(0xFF7D8FA8),
    sidebarAccent: Color(0xFF58A6FF),
    sidebarActiveText: Color(0xFFFFFFFF),
  );

  @override
  SwissLedgerColors copyWith({
    Brightness? brightness,
    Color? bgCanvas,
    Color? bgSurface,
    Color? bgElevated,
    Color? bgSubtle,
    Color? bgHover,
    Color? border,
    Color? borderSubtle,
    Color? borderStrong,
    Color? textPrimary,
    Color? textSecondary,
    Color? textMuted,
    Color? accent,
    Color? accentHover,
    Color? accentSoft,
    Color? accentAmber,
    Color? accentAmberSoft,
    Color? success,
    Color? successHover,
    Color? successSoft,
    Color? danger,
    Color? dangerHover,
    Color? dangerSoft,
    Color? whatsapp,
    Color? whatsappHover,
    Color? selectionBg,
    Color? selectionFg,
    List<Color>? chartPalette,
    Color? sidebarBg,
    Color? sidebarSurface,
    Color? sidebarHover,
    Color? sidebarActiveBg,
    Color? sidebarBorder,
    Color? sidebarText,
    Color? sidebarMuted,
    Color? sidebarAccent,
    Color? sidebarActiveText,
  }) {
    return SwissLedgerColors(
      brightness: brightness ?? this.brightness,
      bgCanvas: bgCanvas ?? this.bgCanvas,
      bgSurface: bgSurface ?? this.bgSurface,
      bgElevated: bgElevated ?? this.bgElevated,
      bgSubtle: bgSubtle ?? this.bgSubtle,
      bgHover: bgHover ?? this.bgHover,
      border: border ?? this.border,
      borderSubtle: borderSubtle ?? this.borderSubtle,
      borderStrong: borderStrong ?? this.borderStrong,
      textPrimary: textPrimary ?? this.textPrimary,
      textSecondary: textSecondary ?? this.textSecondary,
      textMuted: textMuted ?? this.textMuted,
      accent: accent ?? this.accent,
      accentHover: accentHover ?? this.accentHover,
      accentSoft: accentSoft ?? this.accentSoft,
      accentAmber: accentAmber ?? this.accentAmber,
      accentAmberSoft: accentAmberSoft ?? this.accentAmberSoft,
      success: success ?? this.success,
      successHover: successHover ?? this.successHover,
      successSoft: successSoft ?? this.successSoft,
      danger: danger ?? this.danger,
      dangerHover: dangerHover ?? this.dangerHover,
      dangerSoft: dangerSoft ?? this.dangerSoft,
      whatsapp: whatsapp ?? this.whatsapp,
      whatsappHover: whatsappHover ?? this.whatsappHover,
      selectionBg: selectionBg ?? this.selectionBg,
      selectionFg: selectionFg ?? this.selectionFg,
      chartPalette: chartPalette ?? this.chartPalette,
      sidebarBg: sidebarBg ?? this.sidebarBg,
      sidebarSurface: sidebarSurface ?? this.sidebarSurface,
      sidebarHover: sidebarHover ?? this.sidebarHover,
      sidebarActiveBg: sidebarActiveBg ?? this.sidebarActiveBg,
      sidebarBorder: sidebarBorder ?? this.sidebarBorder,
      sidebarText: sidebarText ?? this.sidebarText,
      sidebarMuted: sidebarMuted ?? this.sidebarMuted,
      sidebarAccent: sidebarAccent ?? this.sidebarAccent,
      sidebarActiveText: sidebarActiveText ?? this.sidebarActiveText,
    );
  }

  @override
  SwissLedgerColors lerp(ThemeExtension<SwissLedgerColors>? other, double t) {
    if (other is! SwissLedgerColors) return this;
    return SwissLedgerColors(
      brightness: t < 0.5 ? brightness : other.brightness,
      bgCanvas: Color.lerp(bgCanvas, other.bgCanvas, t)!,
      bgSurface: Color.lerp(bgSurface, other.bgSurface, t)!,
      bgElevated: Color.lerp(bgElevated, other.bgElevated, t)!,
      bgSubtle: Color.lerp(bgSubtle, other.bgSubtle, t)!,
      bgHover: Color.lerp(bgHover, other.bgHover, t)!,
      border: Color.lerp(border, other.border, t)!,
      borderSubtle: Color.lerp(borderSubtle, other.borderSubtle, t)!,
      borderStrong: Color.lerp(borderStrong, other.borderStrong, t)!,
      textPrimary: Color.lerp(textPrimary, other.textPrimary, t)!,
      textSecondary: Color.lerp(textSecondary, other.textSecondary, t)!,
      textMuted: Color.lerp(textMuted, other.textMuted, t)!,
      accent: Color.lerp(accent, other.accent, t)!,
      accentHover: Color.lerp(accentHover, other.accentHover, t)!,
      accentSoft: Color.lerp(accentSoft, other.accentSoft, t)!,
      accentAmber: Color.lerp(accentAmber, other.accentAmber, t)!,
      accentAmberSoft: Color.lerp(accentAmberSoft, other.accentAmberSoft, t)!,
      success: Color.lerp(success, other.success, t)!,
      successHover: Color.lerp(successHover, other.successHover, t)!,
      successSoft: Color.lerp(successSoft, other.successSoft, t)!,
      danger: Color.lerp(danger, other.danger, t)!,
      dangerHover: Color.lerp(dangerHover, other.dangerHover, t)!,
      dangerSoft: Color.lerp(dangerSoft, other.dangerSoft, t)!,
      whatsapp: Color.lerp(whatsapp, other.whatsapp, t)!,
      whatsappHover: Color.lerp(whatsappHover, other.whatsappHover, t)!,
      selectionBg: Color.lerp(selectionBg, other.selectionBg, t)!,
      selectionFg: Color.lerp(selectionFg, other.selectionFg, t)!,
      chartPalette: <Color>[
        for (var i = 0; i < chartPalette.length && i < other.chartPalette.length; i++)
          Color.lerp(chartPalette[i], other.chartPalette[i], t)!,
      ],
      sidebarBg: Color.lerp(sidebarBg, other.sidebarBg, t)!,
      sidebarSurface: Color.lerp(sidebarSurface, other.sidebarSurface, t)!,
      sidebarHover: Color.lerp(sidebarHover, other.sidebarHover, t)!,
      sidebarActiveBg: Color.lerp(sidebarActiveBg, other.sidebarActiveBg, t)!,
      sidebarBorder: Color.lerp(sidebarBorder, other.sidebarBorder, t)!,
      sidebarText: Color.lerp(sidebarText, other.sidebarText, t)!,
      sidebarMuted: Color.lerp(sidebarMuted, other.sidebarMuted, t)!,
      sidebarAccent: Color.lerp(sidebarAccent, other.sidebarAccent, t)!,
      sidebarActiveText:
          Color.lerp(sidebarActiveText, other.sidebarActiveText, t)!,
    );
  }
}

/// Returns a tabular monospace style for metrics, currency amounts, plates,
/// TC/VKN numbers, and policy IDs.
TextStyle monoStyle({
  double fontSize = 13,
  FontWeight fontWeight = FontWeight.w600,
  Color? color,
  double? letterSpacing,
}) {
  return TextStyle(
    fontFamily: 'monospace',
    fontFamilyFallback: const <String>[
      'Cascadia Mono',
      'JetBrains Mono',
      'Consolas',
      'Courier New',
    ],
    fontSize: fontSize,
    fontWeight: fontWeight,
    color: color,
    letterSpacing: letterSpacing,
    fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
  );
}

ThemeData buildSwissLedgerTheme(Brightness brightness) {
  final colors = brightness == Brightness.dark
      ? SwissLedgerColors.dark
      : SwissLedgerColors.light;

  final baseScheme = ColorScheme.fromSeed(
    seedColor: colors.accent,
    brightness: brightness,
  );

  final colorScheme = baseScheme.copyWith(
    primary: colors.accent,
    onPrimary: Colors.white,
    secondary: colors.success,
    onSecondary: Colors.white,
    error: colors.danger,
    onError: Colors.white,
    surface: colors.bgSurface,
    onSurface: colors.textPrimary,
    outline: colors.border,
    outlineVariant: colors.borderSubtle,
  );

  return ThemeData(
    useMaterial3: true,
    brightness: brightness,
    colorScheme: colorScheme,
    scaffoldBackgroundColor: colors.bgCanvas,
    dividerColor: colors.borderSubtle,
    extensions: <ThemeExtension<dynamic>>[colors],
    appBarTheme: AppBarTheme(
      backgroundColor: colors.bgSurface,
      foregroundColor: colors.textPrimary,
      elevation: 0,
      scrolledUnderElevation: 0,
      surfaceTintColor: Colors.transparent,
      centerTitle: false,
      shape: Border(
        bottom: BorderSide(color: colors.border, width: 1),
      ),
      titleTextStyle: TextStyle(
        fontSize: 18,
        fontWeight: FontWeight.w800,
        letterSpacing: -0.2,
        color: colors.textPrimary,
      ),
    ),
    cardTheme: CardThemeData(
      color: colors.bgSurface,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(10),
        side: BorderSide(color: colors.border, width: 1),
      ),
    ),
    dividerTheme: DividerThemeData(
      color: colors.borderSubtle,
      thickness: 1,
      space: 1,
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: colors.bgSurface,
      contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 12),
      hintStyle: TextStyle(color: colors.textMuted, fontSize: 14),
      labelStyle: TextStyle(color: colors.textSecondary, fontSize: 13),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(6),
        borderSide: BorderSide(color: colors.border, width: 1),
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(6),
        borderSide: BorderSide(color: colors.border, width: 1),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(6),
        borderSide: BorderSide(color: colors.accent, width: 1.5),
      ),
      errorBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(6),
        borderSide: BorderSide(color: colors.danger, width: 1),
      ),
      focusedErrorBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(6),
        borderSide: BorderSide(color: colors.danger, width: 1.5),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: colors.accent,
        foregroundColor: Colors.white,
        elevation: 0,
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(6),
        ),
        textStyle: const TextStyle(fontSize: 14, fontWeight: FontWeight.w700),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: colors.textPrimary,
        backgroundColor: colors.bgSurface,
        elevation: 0,
        side: BorderSide(color: colors.border, width: 1),
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(6),
        ),
        textStyle: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600),
      ),
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: colors.bgSurface,
      surfaceTintColor: Colors.transparent,
      indicatorColor: colors.accentSoft,
      elevation: 0,
      labelTextStyle: WidgetStateProperty.resolveWith<TextStyle>((states) {
        final selected = states.contains(WidgetState.selected);
        return TextStyle(
          fontSize: 11.5,
          fontWeight: selected ? FontWeight.w700 : FontWeight.w600,
          color: selected ? colors.accent : colors.textSecondary,
        );
      }),
      iconTheme: WidgetStateProperty.resolveWith<IconThemeData>((states) {
        final selected = states.contains(WidgetState.selected);
        return IconThemeData(
          color: selected ? colors.accent : colors.textSecondary,
          size: 22,
        );
      }),
    ),
    textTheme: TextTheme(
      headlineSmall: TextStyle(
        fontSize: 20,
        fontWeight: FontWeight.w800,
        letterSpacing: -0.2,
        color: colors.textPrimary,
      ),
      titleLarge: TextStyle(
        fontSize: 17,
        fontWeight: FontWeight.w800,
        color: colors.textPrimary,
      ),
      titleMedium: TextStyle(
        fontSize: 15,
        fontWeight: FontWeight.w700,
        color: colors.textPrimary,
      ),
      bodyLarge: TextStyle(
        fontSize: 14.5,
        color: colors.textPrimary,
      ),
      bodyMedium: TextStyle(
        fontSize: 13.5,
        color: colors.textPrimary,
      ),
      bodySmall: TextStyle(
        fontSize: 12,
        color: colors.textSecondary,
      ),
      labelSmall: TextStyle(
        fontSize: 11,
        fontWeight: FontWeight.w700,
        letterSpacing: 0.85,
        color: colors.textSecondary,
      ),
    ),
  );
}

extension SwissLedgerContextX on BuildContext {
  SwissLedgerColors get ledgerColors =>
      Theme.of(this).extension<SwissLedgerColors>() ??
      (Theme.of(this).brightness == Brightness.dark
          ? SwissLedgerColors.dark
          : SwissLedgerColors.light);
}
