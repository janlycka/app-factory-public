// M27 N3: the Details screen is retired; its Stages and Trace views live on the run page
// (run_details.dart's RunDetailsPane). The sequence tests measure the view itself, so they
// host the pane alone under the ribbon, filling the window, fed the way the run page feeds it: the graph,
// the run and its live progress from the engine.
import 'dart:async';

import 'package:app_factory_desktop/engine/engine_client.dart';
import 'package:app_factory_desktop/engine/models.dart';
import 'package:app_factory_desktop/engine/run_progress.dart';
import 'package:app_factory_desktop/ui/ribbon.dart';
import 'package:app_factory_desktop/ui/run_details.dart';
import 'package:material_ui/material_ui.dart';

class RunPaneHost extends StatefulWidget {
  const RunPaneHost({super.key, required this.client, required this.runId, this.showing = RunPaneView.stages});

  final EngineClient client;
  final String runId;
  final RunPaneView showing;

  @override
  State<RunPaneHost> createState() => _RunPaneHostState();
}

class _RunPaneHostState extends State<RunPaneHost> {
  EngineGraph? _graph;
  RunView? _view;
  RunProgress _progress = const RunProgress();
  StreamSubscription<EngineEvent>? _sub;

  @override
  void initState() {
    super.initState();
    () async {
      final graph = await widget.client.graph();
      final view = await widget.client.run(widget.runId);
      if (!mounted) return;
      setState(() {
        _graph = graph;
        _view = view;
        _progress = RunProgress.fromView(view);
      });
      _sub = widget.client.events(runId: widget.runId).listen((e) {
        if (e.runId == widget.runId && mounted) setState(() => _progress = _progress.apply(e));
      });
    }();
  }

  @override
  void dispose() {
    _sub?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final graph = _graph, view = _view;
    // Under the ribbon, as on the run page.
    return FactoryScaffold(
      title: 'Run',
      body: graph == null || view == null
          ? const SizedBox.shrink()
          : RunDetailsPane(
              client: widget.client,
              runId: widget.runId,
              graph: graph,
              view: view,
              progress: _progress,
              showing: widget.showing,
            ),
    );
  }
}
