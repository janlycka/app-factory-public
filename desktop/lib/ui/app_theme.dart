// M34 T1/T2 (docs/milestones/M34.criteria.md, Jan, 12 December): the app's theme, defined
// once. A navy page behind white sheets, the scheme seeded from that navy so the accents
// and the frame's greys belong to it, and one corner radius for every kind of button.
import 'package:material_ui/material_ui.dart';

import 'document_page.dart' show OnPage;

abstract final class AppTheme {
  /// The page behind the sheets, the rail's selected tab and the main view (T1, T3).
  static const Color navy = Color(0xFF14213D);

  /// T2: every button kind, set once here.
  static const double buttonRadius = 12;

  /// The app's theme.
  static ThemeData light({PageTransitionsTheme? pageTransitionsTheme}) => _build(
    ColorScheme.fromSeed(seedColor: navy),
    pageTransitionsTheme,
  );

  /// M64 D2 (Jan, 14 Dec): dark mode. The sheets' theme turns ink with light text; the
  /// colours drawn on the sheets come from its [SheetPalette.dark]. What sits on the navy page
  /// and on the glass keeps the light mode's theme ([onNavy] is seeded as in light mode).
  static ThemeData dark({PageTransitionsTheme? pageTransitionsTheme}) => _build(
    ColorScheme.fromSeed(seedColor: navy, brightness: Brightness.dark).copyWith(
      surface: SheetPalette.inkColor,
      onSurface: SheetPalette.dark.pearlText,
      onSurfaceVariant: SheetPalette.dark.pearlMuted,
      outline: const Color(0xFF8C96AA),
      outlineVariant: const Color(0xFF2A3346),
      surfaceContainerLowest: SheetPalette.inkColor,
      surfaceContainerLow: const Color(0xFF0D1322),
      surfaceContainer: const Color(0xFF111827),
      surfaceContainerHigh: const Color(0xFF172033),
      surfaceContainerHighest: const Color(0xFF1E293D),
    ),
    pageTransitionsTheme,
    extensions: const [SheetPalette.dark],
  );

  /// The light theme's scheme, the seed of [onNavy] in either mode.
  static final _lightScheme = ColorScheme.fromSeed(seedColor: navy);

  static final _onNavy = Expando<ThemeData>();

  /// T1: the theme of what sits straight on the navy page (outside every sheet): light
  /// text, lighter accents, the same shapes, platform and density. Built from [light] (the theme around it), so
  /// a screen pumped in another theme gets a matching one.
  static ThemeData onNavy(ThemeData light) => _onNavy[light] ??= _build(
    ColorScheme.fromSeed(
      // M64: in dark mode the page and the glass stay as in light mode.
      seedColor: SheetPalette.of(light).ink ? _lightScheme.primary : light.colorScheme.primary,
      brightness: Brightness.dark,
    ).copyWith(
      surface: navy,
      onSurface: const Color(0xFFE8ECF4),
      onSurfaceVariant: const Color(0xFFB9C3D6),
    ),
    light.pageTransitionsTheme,
    platform: light.platform,
    visualDensity: light.visualDensity,
    tapTargetSize: light.materialTapTargetSize,
  );

  static ThemeData _build(
    ColorScheme colors,
    PageTransitionsTheme? transitions, {
    TargetPlatform? platform,
    VisualDensity? visualDensity,
    MaterialTapTargetSize? tapTargetSize,
    Iterable<ThemeExtension<dynamic>>? extensions,
  }) {
    final shape = RoundedRectangleBorder(borderRadius: BorderRadius.circular(buttonRadius));
    final button = ButtonStyle(shape: WidgetStatePropertyAll(shape));
    return ThemeData(
      colorScheme: colors,
      extensions: extensions,
      pageTransitionsTheme: transitions,
      // The page theme keeps the platform's behaviour (scrollbars, typography) and density.
      platform: platform,
      visualDensity: visualDensity,
      materialTapTargetSize: tapTargetSize,
      filledButtonTheme: FilledButtonThemeData(style: button),
      outlinedButtonTheme: OutlinedButtonThemeData(style: button),
      textButtonTheme: TextButtonThemeData(style: button),
      elevatedButtonTheme: ElevatedButtonThemeData(style: button),
      segmentedButtonTheme: SegmentedButtonThemeData(style: button),
      iconButtonTheme: IconButtonThemeData(style: button),
      floatingActionButtonTheme: FloatingActionButtonThemeData(shape: shape),
      // Choice chips read as buttons; status pills draw their own shape and keep it.
      chipTheme: ChipThemeData(shape: shape),
    );
  }
}

/// M64 D2: the colours drawn on the sheets and cards (the milky sheets, their bevel, the pearl
/// cards), once: [light] is what the sheets always had, [dark] the ink of dark mode. A theme
/// without one is light. Read it with [SheetPalette.of], from the sheets' theme.
@immutable
class SheetPalette extends ThemeExtension<SheetPalette> {
  const SheetPalette({
    required this.ink,
    required this.sheet,
    required this.milkFill,
    required this.milkEdge,
    required this.sheen,
    required this.grain,
    required this.grainLight,
    required this.bevelLight,
    required this.bevelHighlight,
    required this.bevelShade,
    required this.bevelInner,
    required this.pearlFill,
    required this.pearlEdge,
    required this.pearlHairline,
    required this.pearlShadow,
    required this.pearlSheen,
    required this.pearlText,
    required this.pearlMuted,
    required this.mark,
  });

  /// The production line's ink (M61), the dark sheets' colour.
  static const Color inkColor = Color(0xFF070B16);

  /// Dark mode is on.
  final bool ink;

  /// A document sheet's and a dialog's colour.
  final Color sheet;
  final List<Color> milkFill;
  final Color milkEdge;
  final Color sheen;
  final Color grain;
  final Color grainLight;

  /// The bevel's top-left edge of a document sheet.
  final Color bevelLight;

  /// The milky sheets' bevel: its highlight, its shade and its inner gradient's two ends.
  final Color bevelHighlight;
  final Color bevelShade;
  final List<Color> bevelInner;
  final List<Color> pearlFill;
  final Color pearlEdge;
  final Color pearlHairline;
  final Color pearlShadow;
  final List<Color> pearlSheen;
  final Color pearlText;
  final Color pearlMuted;

  /// A search match's mark.
  final Color mark;

  static const light = SheetPalette(
    ink: false,
    sheet: Color(0xFFFAFBFD),
    milkFill: [Color(0xF7FFFFFF), Color(0xF3FCFDFF)],
    milkEdge: Color(0xFFFFFFFF),
    sheen: Color(0x59FFFFFF),
    grain: Color(0x0A14213D),
    grainLight: Color(0x99FFFFFF),
    bevelLight: Color(0xFFFFFFFF),
    bevelHighlight: Color(0xFFFFFFFF),
    bevelShade: Color(0x3314213D),
    bevelInner: [Color(0x0514213D), Color(0x0D14213D)],
    pearlFill: [Color(0xFFFFFFFF), Color(0xFFF1F3F8), Color(0xFFE8EBF2)],
    pearlEdge: Color(0xFFFFFFFF),
    pearlHairline: Color(0x1A14213D),
    pearlShadow: Color(0x2414213D),
    pearlSheen: [Color(0x00FFFFFF), Color(0x14C7B8FF), Color(0x149FE3F0), Color(0x00FFFFFF)],
    pearlText: Color(0xFF18202F),
    pearlMuted: Color(0xFF555E70),
    mark: Color(0xFFFCE38A),
  );

  static const dark = SheetPalette(
    ink: true,
    sheet: inkColor,
    milkFill: [inkColor, inkColor],
    milkEdge: Color(0x33FFFFFF),
    sheen: Color(0x0AFFFFFF),
    grain: Color(0x0A000000),
    grainLight: Color(0x0FFFFFFF),
    bevelLight: Color(0x40FFFFFF),
    bevelHighlight: Color(0x26FFFFFF),
    bevelShade: Color(0x66000000),
    bevelInner: [Color(0x00000000), Color(0x00000000)],
    pearlFill: [Color(0xFF111827), Color(0xFF111827), Color(0xFF111827)],
    pearlEdge: Color(0x26FFFFFF),
    pearlHairline: Color(0x33000000),
    pearlShadow: Color(0x66000000),
    pearlSheen: [Color(0x00FFFFFF), Color(0x0AC7B8FF), Color(0x0A9FE3F0), Color(0x00FFFFFF)],
    pearlText: Color(0xFFE8ECF4),
    pearlMuted: Color(0xFFAEB7C9),
    mark: Color(0xFF7A5B00),
  );

  /// The palette of the sheets around [context] (or of [theme]); light without one.
  static SheetPalette of(Object contextOrTheme) {
    final theme = switch (contextOrTheme) {
      ThemeData t => t,
      BuildContext c => OnPage.sheetTheme(c),
      _ => throw ArgumentError(contextOrTheme),
    };
    return theme.extension<SheetPalette>() ?? light;
  }

  @override
  SheetPalette copyWith() => this;

  @override
  SheetPalette lerp(SheetPalette? other, double t) => t < 0.5 || other == null ? this : other;
}
