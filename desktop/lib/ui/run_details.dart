// M14 D1 (ADR-018 section 1.2): the run's mechanics: the Stages view has the flow and
// sequence diagrams and a stage log dialog, live over `/events`; the Trace view has every
// model call and tool call.
// M27 N3 (ADR-028 section 6): no longer a screen of its own. [RunDetailsPane] is the run
// page's right-hand view, one of the two at a time (an IndexedStack, never a swipe), fed
// with the graph, the run and the progress the run page already holds.
import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/models.dart';
import '../engine/run_progress.dart';
import 'diagram_painter.dart';
import 'document_dialog.dart';
import 'help.dart';
import 'segmented_pill.dart';
import 'sequence_view.dart';
import 'trace_view.dart';
import 'words.dart';

/// Which view the run page's right side shows.
enum RunPaneView { stages, trace }

class RunDetailsPane extends StatefulWidget {
  const RunDetailsPane({
    super.key,
    required this.client,
    required this.runId,
    required this.graph,
    required this.view,
    required this.progress,
    required this.showing,
  });

  final EngineClient client;
  final String runId;
  final EngineGraph graph;
  final RunView view;
  final RunProgress progress;
  final RunPaneView showing;

  @override
  State<RunDetailsPane> createState() => _RunDetailsPaneState();
}

class _RunDetailsPaneState extends State<RunDetailsPane> {
  /// M54 C1: the layout for the sheet's width, made again when the width or graph changes.
  late DiagramLayout _layout = DiagramLayout.of(widget.graph);
  double? _layoutWidth;

  /// M54 S1: Chart (the dots alone) or Sequence (the dots over the sequence).
  bool _sequence =
      true; // Jan, 13 Dec: the sequence shows under the chart, as before

  DiagramLayout _layoutFor(double width) {
    if (width != _layoutWidth) {
      _layoutWidth = width;
      _layout = DiagramLayout.of(widget.graph, width: width);
    }
    return _layout;
  }

  // The stage log dialog listens to it, so it stays live while open.
  late final _progress = ValueNotifier(widget.progress);
  final _diagramScroll = ScrollController();
  final _sequenceScroll = ScrollController();
  final _sequenceScrollbarTarget = GlobalKey();

  @override
  void didUpdateWidget(RunDetailsPane old) {
    super.didUpdateWidget(old);
    if (old.graph != widget.graph) {
      _layoutWidth = null;
      _layout = DiagramLayout.of(widget.graph);
    }
    _progress.value = widget.progress;
  }

  @override
  void dispose() {
    _progress.dispose();
    _diagramScroll.dispose();
    _sequenceScroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => IndexedStack(
    key: const Key('run-pane'),
    index: widget.showing.index,
    sizing: StackFit.expand,
    children: [
      _stages(context, widget.graph, widget.view),
      TraceView(
        client: widget.client,
        runId: widget.runId,
        graph: widget.graph,
      ),
    ],
  );

  Widget _stages(BuildContext context, EngineGraph graph, RunView view) {
    final colors = Theme.of(context).colorScheme;
    return ScrollConfiguration(
      behavior: ScrollConfiguration.of(context).copyWith(scrollbars: false),
      child: CustomScrollView(
        key: const PageStorageKey('stages-scroll'),
        primary: false,
        slivers: [
          // M62: the run's id moved to the glass pane, under the app's name.
          const SliverToBoxAdapter(child: SizedBox(height: 8)),
          SliverToBoxAdapter(
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: Row(
                children: [
                  // M54 S1: Chart | Sequence as a segmented pill, navy on the white sheet.
                  SegmentedPill<bool>(
                    key: const Key('chart-switch'),
                    selected: _sequence,
                    onSelected: (v) => setState(() => _sequence = v),
                    segments: const [
                      PillSegment(
                        false,
                        'Chart',
                        key: Key('show-chart'),
                        help: HelpTopic.detailsDiagram,
                      ),
                      PillSegment(
                        true,
                        'Sequence',
                        key: Key('show-sequence'),
                        help: HelpTopic.detailsSequence,
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
          SliverLayoutBuilder(
            builder: (context, constraints) => SliverToBoxAdapter(
              child: _diagrams(
                graph,
                view,
                colors,
                width: math.max(
                  constraints.crossAxisExtent,
                  _layoutFor(constraints.crossAxisExtent).size.width,
                ),
                availableHeight:
                    constraints.viewportMainAxisExtent -
                    constraints.precedingScrollExtent,
              ),
            ),
          ),
        ],
      ),
    );
  }

  bool _forwardSequenceScroll(Notification notification) {
    if (notification is ScrollNotification ||
        notification is ScrollMetricsNotification) {
      final target = _sequenceScrollbarTarget.currentContext;
      if (target != null) notification.dispatch(target);
    }
    return false;
  }

  Widget _diagrams(
    EngineGraph graph,
    RunView view,
    ColorScheme colors, {
    required double width,
    required double availableHeight,
  }) {
    const minSequenceHeight = 160.0;
    const dividerHeight = 1.0;
    const bottomGutter = 12.0;
    final size = _layout.size;
    final sequenceTop = size.height + dividerHeight;
    final height = math.max(
      availableHeight,
      _sequence
          ? sequenceTop + minSequenceHeight + bottomGutter
          : size.height + bottomGutter,
    );
    final progress = _progress.value;
    return SizedBox(
      height: height,
      child: Stack(
        fit: StackFit.expand,
        children: [
          // Both diagrams use the same horizontal scroll position.
          Scrollbar(
            controller: _diagramScroll,
            thumbVisibility: true,
            child: SingleChildScrollView(
              key: const PageStorageKey('diagram-scroll'),
              controller: _diagramScroll,
              scrollDirection: Axis.horizontal,
              child: SizedBox(
                width: width,
                child: Padding(
                  padding: const EdgeInsets.only(bottom: bottomGutter),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      CustomPaint(
                        key: const Key('diagram'),
                        size: size,
                        painter: DiagramPainter(
                          graph: graph,
                          layout: _layout,
                          current: progress.current,
                          finished: progress.finished,
                          colors: colors,
                          font:
                              Theme.of(context).textTheme.bodySmall ??
                              const TextStyle(),
                        ),
                      ),
                      if (_sequence) ...[
                        const Divider(height: dividerHeight),
                        Expanded(
                          child: NotificationListener<Notification>(
                            onNotification: _forwardSequenceScroll,
                            child: SequenceView(
                              graph: graph,
                              layout: _layout,
                              view: view,
                              events: progress.log,
                              controller: _sequenceScroll,
                            ),
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
            ),
          ),
          // The sequence sends its scroll notifications here so the thumb stays
          // alongside its viewport at the window edge during horizontal scrolling.
          if (_sequence)
            Positioned(
              top: sequenceTop,
              right: 0,
              bottom: bottomGutter,
              width: 16,
              child: Scrollbar(
                controller: _sequenceScroll,
                scrollbarOrientation: ScrollbarOrientation.right,
                thumbVisibility: true,
                child: SizedBox.expand(key: _sequenceScrollbarTarget),
              ),
            ),
        ],
      ),
    );
  }
}

/// M62 (Jan, 14 Dec): the stage log, opened from the run's glass pane (it was a button on
/// the sheet). [progress] keeps the dialog live while the run moves.
void showStageLog(
  BuildContext context,
  ValueListenable<RunProgress> progress,
  EngineGraph graph,
) {
  showDialog<void>(
    context: context,
    // M27 S3: a DocumentDialog as tall as the log, scrolling only when taller.
    builder: (context) => DocumentDialog(
      title: 'Stage log (newest first)',
      width: 720,
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Close'),
        ),
      ],
      children: [
        ValueListenableBuilder(
          valueListenable: progress,
          builder: (_, progress, _) {
            final log = progress.stageLog;
            return Column(
              key: const Key('log'),
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (final e in log.reversed)
                  ListTile(
                    dense: true,
                    leading: Text(clockWords(e.at)),
                    title: Text(eventLine(e, graph)),
                  ),
              ],
            );
          },
        ),
      ],
    ),
  );
}
