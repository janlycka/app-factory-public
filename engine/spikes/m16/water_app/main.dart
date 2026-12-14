// Spike F (M16): a hand-made app for the evaluation case f-s2-water (ADR-019 17.3).
import 'package:material_ui/material_ui.dart';

void main() {
  runApp(const FactoryApp());
}

class FactoryApp extends StatelessWidget {
  const FactoryApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const MaterialApp(home: WaterPage());
  }
}

class WaterPage extends StatefulWidget {
  const WaterPage({super.key});

  @override
  State<WaterPage> createState() => _WaterPageState();
}

class _WaterPageState extends State<WaterPage> {
  static const goal = 8;
  int _glasses = 0;

  @override
  Widget build(BuildContext context) {
    final left = goal - _glasses;
    return Scaffold(
      appBar: AppBar(title: const Text('Water today')),
      body: Center(
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Text('Glasses: $_glasses',
                key: const Key('glass-count'),
                style: Theme.of(context).textTheme.displayMedium),
            const SizedBox(height: 16),
            Text(left > 0 ? '$left to go' : 'Goal reached',
                key: const Key('goal-status')),
            const SizedBox(height: 32),
            Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                OutlinedButton(
                  key: const Key('remove-glass'),
                  onPressed: () => setState(() {
                    if (_glasses > 0) _glasses--;
                  }),
                  child: const Text('Remove'),
                ),
                const SizedBox(width: 16),
                FilledButton(
                  key: const Key('add-glass'),
                  onPressed: () => setState(() => _glasses++),
                  child: const Text('Add glass'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
