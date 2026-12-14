// Spike B (throwaway): connect to the engine, show its graph and live events.
//
// Defaults come from the environment: SPIKE_B_URL (http://127.0.0.1:8765) and
// SPIKE_B_TOKEN.
import 'dart:io';

import 'package:material_ui/material_ui.dart';

import 'engine_client.dart';
import 'engine_event.dart';
import 'live_run_view.dart';

void main() {
  runApp(const SpikeApp());
}

class SpikeApp extends StatelessWidget {
  const SpikeApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Spike B: live events',
      theme: ThemeData(colorSchemeSeed: Colors.indigo),
      home: const ConnectScreen(),
    );
  }
}

class ConnectScreen extends StatefulWidget {
  const ConnectScreen({super.key});

  @override
  State<ConnectScreen> createState() => _ConnectScreenState();
}

class _ConnectScreenState extends State<ConnectScreen> {
  final _url = TextEditingController(
      text: Platform.environment['SPIKE_B_URL'] ?? 'http://127.0.0.1:8765');
  final _token =
      TextEditingController(text: Platform.environment['SPIKE_B_TOKEN'] ?? '');
  HttpEngineSource? _source;
  GraphSpec? _graph;
  String? _error;

  Future<void> _connect() async {
    _source?.close();
    final source = HttpEngineSource(Uri.parse(_url.text.trim()), _token.text);
    setState(() {
      _error = null;
      _graph = null;
    });
    try {
      final g = await source.fetchGraph();
      setState(() {
        _source = source;
        _graph = g;
      });
    } catch (e) {
      source.close();
      setState(() => _error = '$e');
    }
  }

  @override
  void initState() {
    super.initState();
    if (_token.text.isNotEmpty) _connect();
  }

  @override
  void dispose() {
    _source?.close();
    _url.dispose();
    _token.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final graph = _graph, source = _source;
    return Scaffold(
      appBar: AppBar(title: const Text('Spike B: live events')),
      body: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.all(12),
            child: Row(children: [
              Expanded(
                  child: TextField(
                      controller: _url,
                      decoration: const InputDecoration(labelText: 'Engine URL'))),
              const SizedBox(width: 12),
              Expanded(
                  child: TextField(
                      controller: _token,
                      obscureText: true,
                      decoration: const InputDecoration(labelText: 'Token'))),
              const SizedBox(width: 12),
              FilledButton(onPressed: _connect, child: const Text('Connect')),
            ]),
          ),
          if (_error != null)
            Padding(
                padding: const EdgeInsets.all(12),
                child: Text(_error!,
                    style: TextStyle(
                        color: Theme.of(context).colorScheme.error))),
          if (graph != null && source != null)
            Expanded(
              child: LiveRunView(
                key: ObjectKey(source),
                graph: graph,
                events: source.events(),
              ),
            ),
        ],
      ),
    );
  }
}
