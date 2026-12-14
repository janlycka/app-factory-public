// M50 K1 and C1: the shared kit, no backdrop blur, and the new launcher icon.
import 'dart:io';

import 'package:app_factory_phone/ui/kit.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

Widget _host(Widget child) => MaterialApp(
  home: Scaffold(
    backgroundColor: navy,
    body: Center(child: child),
  ),
);

/// Width and height from a PNG's IHDR (bytes 16–23, big endian).
(int, int) _pngSize(File f) {
  final b = f.readAsBytesSync();
  expect(b.sublist(1, 4), 'PNG'.codeUnits, reason: '${f.path} is no PNG');
  int u32(int o) =>
      (b[o] << 24) | (b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3];
  return (u32(16), u32(20));
}

void main() {
  group('K1', () {
    testWidgets('every kit widget builds', (tester) async {
      await tester.pumpWidget(
        _host(
          SingleChildScrollView(
            child: Column(
              children: [
                const GlassCard(child: Text('glass')),
                const WhiteCard(child: Text('white')),
                PearlRow(onTap: () {}, child: const Text('row')),
                NavyButton(label: 'Open', onPressed: () {}),
                NavyButton(
                  label: 'Send',
                  icon: Icons.send,
                  wide: true,
                  onPressed: () {},
                ),
                GlassCircleButton(
                  icon: Icons.send,
                  label: 'Send',
                  onPressed: () {},
                ),
                SilverMic(listening: false, onPressed: () {}),
              ],
            ),
          ),
        ),
      );
      for (final t in ['glass', 'white', 'row', 'Open', 'Send']) {
        expect(find.text(t), findsWidgets);
      }
      expect(tester.takeException(), isNull);
      final wide = tester.getSize(find.widgetWithText(FilledButton, 'Send'));
      expect(wide.height, 48);
      expect(
        tester.getSize(find.widgetWithText(FilledButton, 'Open')).height,
        32,
      );
    });

    testWidgets('NavyPage has a navy background', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(home: NavyPage(child: Text('x'))),
      );
      expect(
        tester.widget<Scaffold>(find.byType(Scaffold)).backgroundColor,
        navy,
      );
    });

    for (final onGlass in [true, false]) {
      testWidgets('Switcher (onGlass: $onGlass) reports the tapped value '
          'and fills the chosen part', (tester) async {
        var selected = 'all';
        await tester.pumpWidget(
          StatefulBuilder(
            builder: (context, setState) => _host(
              SizedBox(
                width: 320,
                child: Switcher<String>(
                  segments: const [
                    ('all', 'All 3'),
                    ('pending', 'Pending 1'),
                    ('done', 'Done 2'),
                  ],
                  selected: selected,
                  onGlass: onGlass,
                  height: 40,
                  onChanged: (v) => setState(() => selected = v),
                ),
              ),
            ),
          ),
        );
        expect(tester.getSize(find.byType(Switcher<String>)).height, 40);
        Color? fillOf(String label) {
          final box = tester.widget<AnimatedContainer>(
            find.descendant(
              of: find.byKey(Switcher.keyFor(label)),
              matching: find.byType(AnimatedContainer),
            ),
          );
          return (box.decoration as BoxDecoration?)?.color;
        }

        final pill = onGlass ? Switcher.pillOnGlass : Switcher.pillOnWhite;
        expect(fillOf('All 3'), pill);
        expect(fillOf('Done 2'), isNull);

        await tester.tap(find.byKey(Switcher.keyFor('Done 2')));
        await tester.pumpAndSettle();
        expect(selected, 'done');
        expect(fillOf('Done 2'), pill);
        expect(fillOf('All 3'), isNull);
        final text = tester.widget<Text>(find.text('Done 2'));
        expect(text.style?.color, onGlass ? navy : Colors.white);
      });
    }

    testWidgets('SilverMic: rings and a red face only while listening', (
      tester,
    ) async {
      var taps = 0;
      Future<void> show(bool listening) => tester.pumpWidget(
        _host(SilverMic(listening: listening, onPressed: () => taps++)),
      );
      LinearGradient faceGradient() =>
          (tester.widget<Container>(find.byKey(SilverMic.faceKey)).decoration!
                      as BoxDecoration)
                  .gradient!
              as LinearGradient;

      await show(false);
      expect(find.byKey(SilverMic.ringsKey), findsNothing);
      expect(faceGradient().colors, SilverMic.face);
      expect(find.byTooltip('Dictate'), findsOneWidget);
      expect(
        tester.getSize(find.byType(SilverMic)),
        Size.square(2 * SilverMic.outerRing(48)),
      );
      expect(
        tester.getSize(find.byKey(SilverMic.faceKey)).width,
        closeTo(96 * 0.93, 0.01),
      );
      await tester.tap(find.byKey(SilverMic.faceKey));
      expect(taps, 1);

      await show(true);
      expect(find.byKey(SilverMic.ringsKey), findsOneWidget);
      expect(faceGradient().colors, [
        const Color(0xFFEC544A),
        const Color(0xFFBA2424),
      ]);
      expect(find.byTooltip('Stop'), findsOneWidget);
      expect(SilverMic.outerRing(48), 72);
    });

    test('no BackdropFilter anywhere in phone/lib (M47)', () {
      final hits = [
        for (final f in Directory('lib').listSync(recursive: true))
          if (f is File &&
              f.path.endsWith('.dart') &&
              f.readAsStringSync().contains('BackdropFilter'))
            f.path,
      ];
      expect(hits, isEmpty);
    });
  });

  group('C1', () {
    const res = 'android/app/src/main/res';

    test('the launcher background is navy', () {
      final xml = File('$res/values/ic_launcher_background.xml');
      expect(xml.readAsStringSync(), contains('#14213D'));
    });

    test('the launcher icons have their sizes', () {
      const sizes = {
        'mipmap-mdpi/ic_launcher.png': 48,
        'mipmap-hdpi/ic_launcher.png': 72,
        'mipmap-xhdpi/ic_launcher.png': 96,
        'mipmap-xxhdpi/ic_launcher.png': 144,
        'mipmap-xxxhdpi/ic_launcher.png': 192,
        'drawable-nodpi/ic_launcher_foreground.png': 432,
      };
      for (final MapEntry(key: path, value: px) in sizes.entries) {
        final f = File('$res/$path');
        expect(f.existsSync(), isTrue, reason: path);
        expect(_pngSize(f), (px, px), reason: path);
      }
    });
  });
}
