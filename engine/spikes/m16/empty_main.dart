// Spike F (M16): the fixed template of ADR-019 6.1, an empty FactoryApp.
import 'package:flutter/widgets.dart';

void main() {
  runApp(const FactoryApp());
}

class FactoryApp extends StatelessWidget {
  const FactoryApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const SizedBox.shrink();
  }
}
