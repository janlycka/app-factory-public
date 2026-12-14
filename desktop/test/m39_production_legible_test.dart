// M39 (Jan, 13 December): the Production tab's texts were light grey on its white sheet
// (the navy page's light text leaking onto the sheet). Every text on the sheet is dark.
import 'package:flutter/rendering.dart' show RenderParagraph;
import 'package:flutter_test/flutter_test.dart';
import 'package:app_factory_desktop/ui/production_line.dart' show StationHeader;
import 'package:material_ui/material_ui.dart';

import 'm34_production_line_test.dart' show floor;
import 'm34_production_tab_test.dart' show pumpTab;

void main() {
  testWidgets('the texts on the Production sheet are dark enough to read on white', (tester) async {
    await pumpTab(tester, floor());
    var checked = 0;
    // The texts in the lines and the station header (the page's own title sits on navy).
    final onSheet = find.descendant(
      of: find.byWidgetPredicate((w) {
        final k = w.key;
        return (k is ValueKey<String> && k.value.startsWith('production-row-')) || w is StationHeader;
      }),
      matching: find.byType(RichText),
    );
    for (final e in onSheet.evaluate()) {
      final p = e.renderObject! as RenderParagraph;
      final text = p.text.toPlainText().trim();
      if (text.isEmpty) continue;
      final colour = p.text.style?.color;
      if (colour == null || colour.a < 0.05) continue;
      // White text sits on a coloured badge, not on the sheet.
      if (colour.computeLuminance() > 0.9) continue;
      // Icon glyphs (private-use code points) are not text.
      if (text.runes.every((r) => r >= 0xE000 && r <= 0xF8FF)) continue;
      // A greyed finished line may be muted but still readable: luminance at most 0.45.
      expect(colour.computeLuminance(), lessThanOrEqualTo(0.45), reason: '"$text" in $colour');
      checked++;
    }
    expect(checked, greaterThan(5));
  });
}
