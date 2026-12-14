// M34 D5 (docs/milestones/M34.criteria.md, ADR-031): the Dashboard's "Live" section, Jan's
// board (`GET /board`): each account as a meter (per cent left, the reserve as a tick, the
// next reset; M35 L1: two bars, "5 h" and "week", each with its own reset), what is running as rows, the active runners.
// M36 A1 (docs/milestones/M36.criteria.md): each account as the compact card of Jan's AI
// Usage app, re-drawn (its code is not a source the porting rule allows): per window one
// line "5h | in 3:22 at 20:47" with the % used in bold, an 8 px bar amber from 70 % used and
// red from 90 %; two cards per row when wide. Read every 5 s while it is
// mounted (the Dashboard shown); the timer stops in dispose. A 404 (not set up) shows
// nothing and stops reading; an error is one line, and the next read tries again.
// Everything from the board is data from outside the engine: plain Text widgets only.
// M37 D1, D4 (docs/milestones/M37.criteria.md): one [BoardPoll] feeds Live (the accounts,
// each a glass card, no "Accounts" label) and the running processes.
// M40 R1, R2 (docs/milestones/M40.criteria.md): the running processes as [RunningItems],
// compact items without a card under Live; the full cards only in the board's dialog.
// M49 R1–R6 (docs/milestones/M49.criteria.md): with two columns the Dashboard places the
// items itself ([RunningItems.pills]); in a third card they are the dialog's cards
// ([RunningStack]). [RunningItems] stays for one column.
import 'app_theme.dart';

import 'dart:async';
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../engine/engine_client.dart';
import '../engine/models.dart';
import 'dashboard_sidebar.dart' show VendorColors, vendorOf;
import 'document_dialog.dart';
import 'document_page.dart';
import 'glass.dart';
import 'help.dart';

/// How often the board is read while it is shown.
const boardEvery = Duration(seconds: 5);

/// "3 s", "4 min", "1 h 02 min", "2 d 3 h".
String durationWords(Duration d) {
  if (d.inSeconds < 60) return '${d.inSeconds < 0 ? 0 : d.inSeconds} s';
  if (d.inMinutes < 60) return '${d.inMinutes} min';
  if (d.inHours < 24) return '${d.inHours} h ${(d.inMinutes % 60).toString().padLeft(2, '0')} min';
  return '${d.inDays} d ${d.inHours % 24} h';
}

String _clock(DateTime t, {bool seconds = false}) {
  final l = t.toLocal();
  String two(int n) => n.toString().padLeft(2, '0');
  return '${two(l.hour)}:${two(l.minute)}${seconds ? ':${two(l.second)}' : ''}';
}

String _pct(double v) => '${v.round()}%';

/// M37 D4: the board read every [every] while it is listened to, shared by Live and the
/// running processes so both show the same read. A 404 (not set up) sets [missing] and
/// stops reading; an error is kept in [error] (the last board stays) and the next read
/// tries again. Dispose stops the timer.
class BoardPoll extends ChangeNotifier {
  BoardPoll({required this.client, this.every = boardEvery}) {
    _read();
    _timer = Timer.periodic(every, (_) => _read());
  }

  final EngineClient client;
  final Duration every;

  BoardView? board;
  String? error;
  bool missing = false;
  bool _reading = false;
  bool _disposed = false;
  Timer? _timer;

  /// Whether there is anything to show: a board or an error, and not a 404.
  bool get shown => !missing && (board != null || error != null);

  Future<void> _read() async {
    if (_reading || missing || _disposed) return; // a slow read is not stacked on
    _reading = true;
    try {
      final read = await client.board();
      if (_disposed) return;
      if (read == null) {
        missing = true;
        _timer?.cancel();
      }
      board = read;
      error = null;
    } on Object catch (e) {
      if (_disposed) return;
      error = e is EngineRefused ? e.error : '$e';
    } finally {
      _reading = false;
    }
    notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _timer?.cancel();
    super.dispose();
  }
}

/// The Live section: the accounts as glass cards. Reads through [poll] when given (the
/// Dashboard's, shared with [RunningItems]), else through a poll of its own.
class LiveBoard extends StatefulWidget {
  const LiveBoard({super.key, required this.client, this.every = boardEvery, this.poll});

  final EngineClient client;
  final Duration every;
  final BoardPoll? poll;

  @override
  State<LiveBoard> createState() => _LiveBoardState();
}

class _LiveBoardState extends State<LiveBoard> {
  BoardPoll? _own;

  BoardPoll get _poll => widget.poll ?? (_own ??= BoardPoll(client: widget.client, every: widget.every));

  @override
  void dispose() {
    _own?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(listenable: _poll, builder: (context, _) => _build(context));

  Widget _build(BuildContext context) {
    final poll = _poll;
    final board = poll.board;
    final error = poll.error;
    if (!poll.shown) return const SizedBox.shrink();
    final style = DocumentStyle.of(context);
    final colors = style.colors;
    return Column(
      key: const Key('board'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            // M48 H2 (Jan): "Usage", was "Live".
            const Expanded(child: DocumentHeading('Usage', help: HelpTopic.dashboardLive)),
            if (board?.readAt case final at?)
              Padding(
                padding: const EdgeInsets.only(bottom: DocumentHeading.below + 2),
                child: Text('read at ${_clock(at, seconds: true)}', style: _small(style)),
              ),
          ],
        ),
        if (error != null)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Text(
              'Could not read the board: $error. It is read again every ${poll.every.inSeconds} seconds.',
              key: const Key('board-error'),
              style: TextStyle(color: colors.error),
            ),
          ),
        if (board != null) ..._content(context, board),
      ],
    );
  }

  static TextStyle _small(DocumentStyle style) => style.note.copyWith(fontSize: 13, height: 1.35);

  List<Widget> _content(BuildContext context, BoardView board) {
    final style = DocumentStyle.of(context);
    final now = board.now ?? DateTime.now();
    return [
      const SizedBox(height: 6),
      if (board.accounts.isEmpty)
        Text(board.budgetTool ? 'No accounts on the board.' : 'The budget tool did not answer.', style: style.note),
      if (board.accounts.isNotEmpty)
        LayoutBuilder(
          builder: (context, c) {
            // M36 A1: two cards per row when both get room for their line; a row's cards
            // equally tall.
            const gap = 14.0;
            final columns = c.maxWidth >= 2 * 230 + gap ? 2 : 1;
            final cards = [for (final (i, a) in board.accounts.indexed) _AccountCard(index: i, account: a, now: now)];
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (var r = 0; r < cards.length; r += columns)
                  Padding(
                    padding: EdgeInsets.only(top: r == 0 ? 0 : gap),
                    child: IntrinsicHeight(
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          for (var k = 0; k < columns; k++) ...[
                            if (k > 0) const SizedBox(width: gap),
                            Expanded(child: r + k < cards.length ? cards[r + k] : const SizedBox.shrink()),
                          ],
                        ],
                      ),
                    ),
                  ),
              ],
            );
          },
        ),
    ];
  }
}

/// M37 D8 (Jan): the Dashboard's white cards with a light but visible bevel: a 1 px
/// highlight along the top and left inner edges and a 1 px shade along the bottom and
/// right ones, over the sheet's own shadow and radius. Only the Dashboard's sheets: the
/// shared sheet style stays as it is.
///
/// M38 M1: on [MilkyGlass] the bevel lies inside the glass's 1 px light edge ([inset]).
class SheetBevel extends StatelessWidget {
  const SheetBevel({super.key, required this.child, this.inset = 0, this.corners});

  final Widget child;
  final double inset;

  /// M48 W1: each corner's radius (a window's half: two corners square); null: all round.
  final BorderRadius? corners;

  @override
  Widget build(BuildContext context) =>
      CustomPaint(
        // M64: dark mode's bevel from the sheets' palette.
        foregroundPainter: SheetBevelPainter(inset: inset, corners: corners, palette: SheetPalette.of(context)),
        child: child,
      );
}

/// M38 M1: a Dashboard white card: milky glass, the bevel inside its light edge, and the
/// sheet on it.
class MilkySheet extends StatelessWidget {
  const MilkySheet({super.key, required this.sheetKey, required this.padding, required this.children});

  /// The sheet's key (`dashboard-left`, `processes`…).
  final Key sheetKey;
  final double padding;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => SheetBevel(
    inset: MilkyGlass.edgeWidth,
    child: MilkyGlass(
      child: DocumentSheet(key: sheetKey, padding: padding, onGlass: true, children: children),
    ),
  );
}

class SheetBevelPainter extends CustomPainter {
  const SheetBevelPainter({
    this.radius = DocumentStyle.radius,
    this.inset = 0,
    this.corners,
    this.palette = SheetPalette.light,
  });

  final double radius;

  /// M64: the colours; [SheetPalette.light] is [highlight], [shade] and the inner ends below.
  final SheetPalette palette;

  /// M48 W1: each corner's radius; null: [radius] all round.
  final BorderRadius? corners;

  /// How far inside the card's edge the bevel's lines start.
  final double inset;

  /// Lighter than the sheet (it is near white: the highlight is pure white, a second,
  /// fainter line inside it widens it a little).
  static const highlight = Color(0xFFFFFFFF);

  /// A shade of the navy page, darker than the sheet.
  static const shade = Color(0x3314213D);

  /// The inner gradient's two ends: the navy at 2 % and 5 %.
  static const innerTop = Color(0x0514213D);
  static const innerBottom = Color(0x0D14213D);

  @override
  void paint(Canvas canvas, Size size) {
    final box = Offset.zero & size;
    Radius less(Radius r, double by) => Radius.circular(math.max(0, r.x - inset - by));
    final c = corners ?? BorderRadius.all(Radius.circular(radius));
    RRect edge(double by) => RRect.fromRectAndCorners(
      box.deflate(inset + by),
      topLeft: less(c.topLeft, by),
      topRight: less(c.topRight, by),
      bottomLeft: less(c.bottomLeft, by),
      bottomRight: less(c.bottomRight, by),
    );
    // The top-left half of the card, cut along the diagonal from bottom-left to top-right.
    final topLeft = Path()
      ..moveTo(0, 0)
      ..lineTo(size.width, 0)
      ..lineTo(0, size.height)
      ..close();
    final bottomRight = Path.combine(PathOperation.difference, Path()..addRect(box), topLeft);
    Paint line(Color c) => Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1
      ..color = c;
    // A faint inner gradient, darker towards the bottom-right, so the white highlight
    // shows on the near-white sheet.
    canvas.drawRRect(
      edge(0),
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: palette.bevelInner,
        ).createShader(box),
    );
    canvas
      ..save()
      ..clipPath(topLeft)
      ..drawRRect(edge(0.5), line(palette.bevelHighlight))
      ..drawRRect(edge(1.5), line(palette.bevelHighlight.withValues(alpha: palette.bevelHighlight.a * 0.7)))
      ..restore()
      ..save()
      ..clipPath(bottomRight)
      ..drawRRect(edge(0.5), line(palette.bevelShade))
      ..restore();
  }

  @override
  bool shouldRepaint(SheetBevelPainter old) =>
      old.radius != radius || old.inset != inset || old.corners != corners || old.palette != palette;
}

/// M40 R1, R2 (docs/milestones/M40.criteria.md): the board's running processes without a
/// card, in the space the equal-height columns leave under Live: a small "Running" heading
/// with its (i), then compact items (twice as wide as tall) in rows from the left. With
/// more than fit in the height given, the last place is a "+N more" item that opens the
/// whole board in a dialog. Nothing without any (M51: [ProcessesNote] says so); the series runners that are not
/// finished after the processes. Not shown without a board (a 404) or before the first read.
/// M43 F3 (docs/milestones/M43.criteria.md): on the navy under the To do card, each item its
/// own glass tile, the heading and "Nothing running" in the glass's light text. Without a
/// bounded height (there) [unboundedRows] rows at most.
class RunningItems extends StatelessWidget {
  const RunningItems({super.key, required this.poll});

  final BoardPoll poll;

  /// An item's least width; the items of a row share the width evenly.
  static const double itemWidth = 150;
  static const double gap = 12;

  /// The heading's line, with the room above it.
  static const double headingHeight = 40;

  /// Rows shown when the height is not bounded (the single column).
  static const int unboundedRows = 2;

  static (int, double) _row(double width) {
    final per = ((width + gap) / (itemWidth + gap)).floor().clamp(1, 99);
    return (per, (width - gap * (per - 1)) / per);
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: poll,
    builder: (context, _) {
      if (poll.missing || poll.board == null) return const SizedBox.shrink();
      final items = pills(poll);
      // M48 P1 (Jan): no "Running" line; each tile carries its own (i) (P2).
      // M51 P1: nothing here when nothing runs; the card's Processes block says so.
      if (items.isEmpty) return const SizedBox.shrink(key: Key('running'));
      return LayoutBuilder(
        builder: (context, c) {
          final (per, width) = _row(c.maxWidth);
          final height = width / 2;
          final rows = c.hasBoundedHeight
              ? math.max(1, ((c.maxHeight + gap + 0.01) / (height + gap)).floor())
              : unboundedRows;
          final room = rows * per;
          final shown = items.length <= room ? items : items.take(room - 1).toList();
          final hidden = items.length - shown.length;
          return Column(
            key: const Key('running'),
            crossAxisAlignment: CrossAxisAlignment.stretch,
            mainAxisSize: MainAxisSize.min,
            children: [
              Wrap(
                spacing: gap,
                runSpacing: gap,
                children: [
                  for (final item in shown) SizedBox(width: width, height: height, child: item),
                  if (hidden > 0)
                    SizedBox(
                      width: width,
                      height: height,
                      child: _MoreItem(hidden: hidden, onTap: () => _openBoard(context)),
                    ),
                ],
              ),
            ],
          );
        },
      );
    },
  );

  void _openBoard(BuildContext context) => showDialog<void>(
    context: context,
    builder: (context) => _RunningDialog(poll: poll),
  );

  /// M49 R1–R5 (docs/milestones/M49.criteria.md): the running processes, then the series
  /// runners that are not finished, each its own pill (keys `process-i`, `runner-i`), for
  /// the Dashboard's grid to place. None without a board (a 404) or before the first read.
  static List<Widget> pills(BoardPoll poll) {
    final board = poll.board;
    if (poll.missing || board == null) return const [];
    return [
      for (final (i, w) in board.running.indexed) _ProcessItem(key: Key('process-$i'), work: w),
      for (final (i, r) in board.runners.where((r) => !r.finished).indexed)
        _RunnerItem(key: Key('runner-$i'), runner: r),
    ];
  }

  /// M49 R1: a pill's height for a slot [slotWidth] wide: half of it (2:1, as before), but
  /// never lower than half the old least width.
  static double pillHeight(double slotWidth) => math.max(itemWidth / 2, slotWidth / 2);
}

/// M49 R6 (docs/milestones/M49.criteria.md): what runs, inside the third white card when the
/// screen has room for it: the board dialog's pearl cards (keys `process-i`, `runner-i`)
/// one under another, [RunningItems.gap] apart; "Nothing is running right now." without any. Nothing
/// without a board.
class RunningStack extends StatelessWidget {
  const RunningStack({super.key, required this.poll});

  final BoardPoll poll;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: poll,
    builder: (context, _) {
      final board = poll.board;
      if (poll.missing || board == null) return const SizedBox.shrink();
      final cards = <Widget>[
        for (final (i, w) in board.running.indexed) _ProcessCard(key: Key('process-$i'), work: w),
        for (final (i, r) in board.runners.where((r) => !r.finished).indexed)
          _RunnerCard(key: Key('runner-$i'), runner: r),
      ];
      return Column(
        key: const Key('running'),
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: cards.isEmpty
            ? [Text(ProcessesNote.sentence, key: const Key('running-none'), style: DocumentStyle.of(context).note)]
            : [
                for (final (i, card) in cards.indexed) ...[if (i > 0) const SizedBox(height: RunningItems.gap), card],
              ],
      );
    },
  );
}

/// M51 P1, P2 (docs/milestones/M51.criteria.md): with nothing running, a "Processes" heading
/// with its (i) and one sentence, in the right card under Usage. Gone while anything runs
/// (the pills say it then), and before the first read of the board or without one (a 404).
class ProcessesNote extends StatelessWidget {
  const ProcessesNote({super.key, required this.poll});

  final BoardPoll poll;

  static const sentence = 'Nothing is running right now.';

  /// M59: the space a section leaves under its cards before the next heading (Trends leaves it
  /// under its tiles), so "Processes" sits as far below the Usage cards as "Usage" below Trends.
  static const sectionEnd = 20.0;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: poll,
    builder: (context, _) {
      if (poll.missing || poll.board == null || RunningItems.pills(poll).isNotEmpty) return const SizedBox.shrink();
      return Column(
        key: const Key('processes-none'),
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          const SizedBox(height: sectionEnd),
          const DocumentHeading('Processes', help: HelpTopic.dashboardProcesses),
          Text(sentence, key: const Key('running-none'), style: DocumentStyle.of(context).body),
        ],
      );
    },
  );
}

/// M40 R2: one process, compact: the vendor dot, the agent and its project; the branch and
/// the time it has run; the last line of its output in the tooltip.
class _ProcessItem extends StatelessWidget {
  const _ProcessItem({super.key, required this.work});

  final BoardWork work;

  @override
  Widget build(BuildContext context) {
    final w = work;
    final elapsed = w.elapsedS;
    final last = (w.last ?? '').trim();
    final where = [
      if ((w.project ?? '').isNotEmpty) 'on ${w.project}',
      if ((w.branch ?? '').isNotEmpty) 'branch ${w.branch}',
    ].join(', ');
    return _Item(
      tooltip: last,
      // M59 (Jan): the (i) says what this process is doing.
      about: [
        '${w.agent ?? 'An agent'}${w.resumed ? ' (resumed)' : ''} is working'
            '${where.isEmpty ? '' : ' $where'}'
            '${elapsed == null ? '' : ', for ${durationWords(Duration(seconds: elapsed.round()))}'}.',
        last.isEmpty ? 'No output yet.' : 'Last output: $last',
      ].join('\n'),
      dot: StateDot.of(VendorColors.of(vendorOf(w.agent ?? ''))),
      title: '${w.agent ?? 'agent'}${w.resumed ? ' (resumed)' : ''}',
      subtitle: w.project ?? '',
      icon: Icons.call_split,
      detail: w.branch ?? '',
      trailing: elapsed == null ? null : durationWords(Duration(seconds: elapsed.round())),
    );
  }
}

/// M40 R2: a series runner that is not finished, as an item: its name and "series runner";
/// "running" or "asleep until 22:20"; its last line in the tooltip.
class _RunnerItem extends StatelessWidget {
  const _RunnerItem({super.key, required this.runner});

  final BoardRunner runner;

  @override
  Widget build(BuildContext context) {
    final r = runner;
    final wakes = r.wakes;
    final last = (r.last ?? '').trim();
    return _Item(
      tooltip: last,
      about: [
        '${r.name} is a series runner, ${wakes != null ? 'asleep until ${_clock(wakes)}' : 'running now'}.',
        last.isEmpty ? 'No output yet.' : 'Last output: $last',
      ].join('\n'),
      dot: StateDot.of(wakes != null ? usedAmber : GlassColors.delivered),
      title: r.name,
      subtitle: 'series runner',
      icon: Icons.repeat,
      detail: wakes != null ? 'asleep until ${_clock(wakes)}' : 'running',
    );
  }
}

/// The compact item's frame: two lines on its own glass tile, the first bold, the second
/// muted (M43 F3; M40: on pearl).
class _Item extends StatelessWidget {
  const _Item({
    required this.tooltip,
    required this.about,
    required this.dot,
    required this.title,
    required this.subtitle,
    required this.icon,
    required this.detail,
    this.trailing,
  });

  final String tooltip;
  final String about;
  final Widget dot;
  final String title;
  final String subtitle;
  final IconData icon;
  final String detail;
  final String? trailing;

  @override
  Widget build(BuildContext context) => Tooltip(
    message: tooltip.isEmpty ? 'No output yet' : tooltip,
    waitDuration: const Duration(milliseconds: 350),
    // M59 (Jan: "the alt text is too light to be seen"): white on the app's navy.
    decoration: BoxDecoration(color: AppTheme.navy, borderRadius: BorderRadius.circular(8)),
    textStyle: const TextStyle(fontFamily: 'monospace', fontSize: 12, color: Colors.white),
    child: GlassPanel(
      borderRadius: const BorderRadius.all(Radius.circular(12)),
      glows: false,
      padding: const EdgeInsets.fromLTRB(12, 9, 12, 9),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.spaceEvenly,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          // The agent up to 60 % of the line; the project takes what is left. Plain Text
          // widgets: the board's strings are data (M34).
          LayoutBuilder(
            builder: (context, c) => Row(
              children: [
                dot,
                const SizedBox(width: 7),
                ConstrainedBox(
                  constraints: BoxConstraints(maxWidth: math.max(0.0, c.maxWidth * 0.6)),
                  child: Text(title, maxLines: 1, overflow: TextOverflow.ellipsis, style: _itemTitle),
                ),
                if (subtitle.isNotEmpty) ...[
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(subtitle, maxLines: 1, overflow: TextOverflow.ellipsis, style: _itemNote),
                  ),
                ] else
                  const Spacer(),
                // M48 P2 (Jan): the (i) on each tile, in place of the "Running" line's.
                const SizedBox(width: 4),
                HelpTip(HelpTopic.dashboardRunning, about: about, size: 14, dense: true),
              ],
            ),
          ),
          // The time keeps its room (up to 60 % of the line); the branch takes the rest.
          LayoutBuilder(
            builder: (context, c) => Row(
              children: [
                Icon(icon, size: 13, color: GlassColors.muted),
                const SizedBox(width: 3),
                Expanded(
                  child: Text(detail, maxLines: 1, overflow: TextOverflow.ellipsis, style: _itemNote),
                ),
                if (trailing case final t?) ...[
                  const SizedBox(width: 6),
                  ConstrainedBox(
                    constraints: BoxConstraints(maxWidth: c.maxWidth * 0.6),
                    child: Text(
                      t,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: _itemNote.copyWith(
                        color: GlassColors.text,
                        fontWeight: FontWeight.w500,
                        fontFeatures: const [FontFeature.tabularFigures()],
                      ),
                    ),
                  ),
                ],
              ],
            ),
          ),
        ],
      ),
    ),
  );
}

const _itemTitle = TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600, height: 1.3, color: GlassColors.text);
const _itemNote = TextStyle(fontSize: 12.5, height: 1.3, color: GlassColors.muted);

/// M40 R1: the last place when not all fit: "+N more", opening the board.
class _MoreItem extends StatelessWidget {
  const _MoreItem({required this.hidden, required this.onTap});

  final int hidden;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => MouseRegion(
    cursor: SystemMouseCursors.click,
    child: GestureDetector(
      key: const Key('running-more'),
      behavior: HitTestBehavior.opaque,
      onTap: onTap,
      child: DecoratedBox(
        decoration: BoxDecoration(
          color: const Color(0x0FFFFFFF),
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: GlassColors.edge),
        ),
        child: Center(
          child: Text('+$hidden more', style: _itemTitle.copyWith(color: GlassColors.muted)),
        ),
      ),
    ),
  );
}

/// M40 R1: the whole board's running work as the full cards (M37 D4), read live from the
/// same poll.
class _RunningDialog extends StatelessWidget {
  const _RunningDialog({required this.poll});

  final BoardPoll poll;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: poll,
    builder: (context, _) {
      final board = poll.board;
      final runners = [
        for (final r in board?.runners ?? const <BoardRunner>[])
          if (!r.finished) r,
      ];
      final cards = <Widget>[
        for (final (i, w) in (board?.running ?? const <BoardWork>[]).indexed)
          _ProcessCard(key: Key('board-process-$i'), work: w),
        for (final (i, r) in runners.indexed) _RunnerCard(key: Key('board-runner-$i'), runner: r),
      ];
      return DocumentDialog(
        key: const Key('running-dialog'),
        title: 'Running (${cards.length})',
        help: HelpTopic.dashboardRunning,
        closeKey: const Key('running-dialog-close'),
        width: 1000,
        children: [
          LayoutBuilder(
            builder: (context, c) {
              const cardWidth = 300.0, gap = 16.0;
              final per = ((c.maxWidth + gap) / (cardWidth + gap)).floor().clamp(1, 99);
              final width = (c.maxWidth - gap * (per - 1)) / per;
              return Wrap(
                spacing: gap,
                runSpacing: gap,
                children: [for (final card in cards) SizedBox(width: width, child: card)],
              );
            },
          ),
        ],
      );
    },
  );
}

/// A small rounded label ("this session", "stale").
class _Tag extends StatelessWidget {
  const _Tag(this.text, {required this.color});

  final String text;
  final Color color;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
    decoration: BoxDecoration(color: color.withValues(alpha: 0.12), borderRadius: BorderRadius.circular(6)),
    child: Text(
      text,
      maxLines: 1,
      overflow: TextOverflow.ellipsis,
      style: DocumentStyle.of(context).note.copyWith(fontSize: 11.5, height: 1.3, color: color),
    ),
  );
}

/// M36 A1: the bar's colour from the share used: [base] under 70 %, amber from 70 %, red
/// from 90 % (as in Jan's AI Usage app).
const usedAmber = Color(0xFFE0A21E);
const usedRed = Color(0xFFD64545);

Color usedColor(double? used, Color base) => switch (used) {
  null => base,
  >= 90 => usedRed,
  >= 70 => usedAmber,
  _ => base,
};

/// M36 A1: the share of a window used, 0–100: its own figure, else 100 minus what is left;
/// null when the board says neither.
double? windowUsed(BoardWindow w) => w.used ?? (w.left == null ? null : 100 - w.left!);

/// M36 A1: a window's short name: "5h", "Week", else its own name.
String windowLabel(BoardWindow w) => switch (w.kind) {
  WindowKind.fiveHour => '5h',
  WindowKind.week => 'Week',
  WindowKind.other => w.name ?? 'Limit',
};

/// "3:22"; "2d 3:22" from a day on.
String _hoursMinutes(Duration d) {
  if (d.isNegative) d = Duration.zero;
  final hm = '${d.inHours % 24}:${(d.inMinutes % 60).toString().padLeft(2, '0')}';
  return d.inDays > 0 ? '${d.inDays}d $hm' : hm;
}

/// "20:47" within the next 20 hours or on the same day; "Mon 20:47" further off.
String _atWords(DateTime at, DateTime now) {
  final l = at.toLocal(), here = now.toLocal();
  final hm = _clock(at);
  final sameDay = l.year == here.year && l.month == here.month && l.day == here.day;
  if (at.difference(now) < const Duration(hours: 20) || sameDay) return hm;
  const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  return '${days[l.weekday - 1]} $hm';
}

/// M36 A1: a window's one line, "5h | in 3:22 at 20:47"; "5h | starts on next use" when it
/// already reset, "5h | reset due" when its time passed, "5h" when the board does not say.
String windowLine(BoardWindow w, DateTime now) {
  final label = windowLabel(w);
  if (w.fresh) return '$label | starts on next use';
  final at = w.resets;
  if (at == null) return label;
  final until = at.difference(now);
  if (until.isNegative) return '$label | reset due';
  return '$label | in ${_hoursMinutes(until)} at ${_atWords(at, now)}';
}

/// M36 A1: one account as a compact card (re-drawn after Jan's AI Usage app): the name as
/// the title, the plan and reserve under it, then one line and bar per window, 5h over Week.
class _AccountCard extends StatelessWidget {
  const _AccountCard({required this.index, required this.account, required this.now});

  final int index;
  final BoardAccount account;
  final DateTime now;

  // M37 D1: on glass. M38 M3: on frosted pearl, dark text; its vendor's colour (the Vendors
  // doughnut's) as the dot before its name.
  @override
  Widget build(BuildContext context) => PearlCard(
    key: Key('board-card-$index'),
    padding: const EdgeInsets.fromLTRB(16, 12, 16, 14),
    child: Builder(builder: _body),
  );

  Widget _body(BuildContext context) {
    final style = DocumentStyle.of(context);
    final colors = style.colors;
    final a = account;
    final reserve = a.reserve;
    final small = _LiveBoardState._small(style);
    final fiveHour = a.fiveHour;
    final week = a.week;
    final about = [
      if ((a.plan ?? '').isNotEmpty) a.plan!,
      if (reserve != null) 'reserve ${_pct(reserve)}',
    ].join('  ·  ');
    Widget slot(String slot, String label, BoardWindow? w) => w == null
        ? _MissingWindow(id: '$index-$slot', text: '$label | no limit')
        : _WindowBar(id: '$index-$slot', window: w, reserve: reserve, now: now, base: GlassColors.local);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            StateDot.of(VendorColors.of(vendorOf(a.worker ?? ''))),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                a.worker ?? 'unknown',
                key: Key('board-title-$index'),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: style.body.copyWith(fontSize: 16, fontWeight: FontWeight.w600, height: 1.3),
              ),
            ),
            // The tags at the card's right edge, never wider than a short word or two.
            if (a.isSelf) ...[
              const SizedBox(width: 6),
              ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 96),
                child: _Tag('this session', color: colors.onSurface),
              ),
            ],
            if (a.stale) ...[
              const SizedBox(width: 6),
              ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 64),
                child: const _Tag('stale', color: _staleInk),
              ),
            ],
          ],
        ),
        if (about.isNotEmpty) Text(about, maxLines: 1, overflow: TextOverflow.ellipsis, style: small),
        const SizedBox(height: 8),
        if (fiveHour == null && week == null)
          Text('No limits reported.', key: Key('board-none-$index'), style: small)
        else ...[
          slot('5h', '5h', fiveHour),
          const SizedBox(height: 8),
          slot('week', 'Week', week),
        ],
      ],
    );
  }
}

/// M36 A1: one window: "5h | in 3:22 at 20:47" with the % used in bold at its right, then
/// an 8 px bar with rounded ends and the reserve's tick where only the reserve is left.
/// [id] ("0-5h") names its keys; null draws it unkeyed (the stand-in for a missing window).
/// No LayoutBuilder: the cards of a row share their height through [IntrinsicHeight].
class _WindowBar extends StatelessWidget {
  const _WindowBar({required this.id, required this.window, this.reserve, required this.now, this.base});

  final String? id;

  /// The bar's colour under 70 % used (the account's vendor's); null: the glass's cyan.
  final Color? base;
  final BoardWindow window;
  final double? reserve;
  final DateTime now;

  static const double height = 8;

  Key? _key(String name) => id == null ? null : Key('board-$name-$id');

  @override
  Widget build(BuildContext context) {
    final style = DocumentStyle.of(context);
    final colors = style.colors;
    final small = _LiveBoardState._small(style);
    final used = windowUsed(window);
    final reserve = this.reserve;
    final fill = ((used ?? 0) / 100).clamp(0.0, 1.0);
    final radius = BorderRadius.circular(height / 2);
    return Column(
      key: _key('bar'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          crossAxisAlignment: CrossAxisAlignment.baseline,
          textBaseline: TextBaseline.alphabetic,
          children: [
            Expanded(
              child: Text(
                windowLine(window, now),
                key: _key('line'),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: small.copyWith(color: colors.onSurface),
              ),
            ),
            const SizedBox(width: 8),
            Text(
              used == null ? '?' : _pct(used),
              key: _key('used'),
              style: small.copyWith(
                fontWeight: FontWeight.bold,
                fontFeatures: const [FontFeature.tabularFigures()],
                color: colors.onSurface,
              ),
            ),
          ],
        ),
        const SizedBox(height: 5),
        SizedBox(
          height: height,
          child: Stack(
            clipBehavior: Clip.none,
            children: [
              Positioned.fill(
                child: Container(
                  key: _key('meter'),
                  decoration: BoxDecoration(color: colors.onSurface.withValues(alpha: 0.12), borderRadius: radius),
                ),
              ),
              Positioned.fill(
                child: Align(
                  alignment: Alignment.centerLeft,
                  child: FractionallySizedBox(
                    widthFactor: fill,
                    heightFactor: 1,
                    child: Container(
                      key: _key('fill'),
                      decoration: BoxDecoration(
                        color: usedColor(used, base ?? GlassColors.local),
                        borderRadius: radius,
                      ),
                    ),
                  ),
                ),
              ),
              if (reserve != null)
                Positioned(
                  left: 0,
                  right: 0,
                  top: -3,
                  bottom: -3,
                  child: Align(
                    // The tick's centre at the share used when only the reserve is left.
                    alignment: Alignment(((100 - reserve) / 100).clamp(0.0, 1.0) * 2 - 1, 0),
                    child: Container(
                      key: _key('reserve'),
                      width: 2,
                      decoration: BoxDecoration(
                        color: colors.onSurface.withValues(alpha: 0.55),
                        borderRadius: BorderRadius.circular(1),
                      ),
                    ),
                  ),
                ),
            ],
          ),
        ),
      ],
    );
  }
}

/// In place of a window the account does not have: a muted line, as tall as a bar.
class _MissingWindow extends StatelessWidget {
  const _MissingWindow({required this.id, required this.text});

  final String id;
  final String text;

  @override
  Widget build(BuildContext context) {
    final style = DocumentStyle.of(context);
    return Stack(
      children: [
        Visibility(
          visible: false,
          maintainSize: true,
          maintainAnimation: true,
          maintainState: true,
          child: _WindowBar(id: null, window: const BoardWindow(), now: DateTime(2000)),
        ),
        Positioned.fill(
          child: Align(
            alignment: Alignment.topLeft,
            child: Text(
              text,
              key: Key('board-missing-$id'),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: _LiveBoardState._small(style)
                  .copyWith(color: style.colors.onSurfaceVariant, fontStyle: FontStyle.italic),
            ),
          ),
        ),
      ],
    );
  }
}

/// M37 D4: one running process as a card (M38 M3: frosted pearl): a dot in its agent's
/// vendor colour and the agent, the time it has run at the right; its project and branch; the
/// last line of its log in monospace (a faint dash without one, so cards are as tall).
class _ProcessCard extends StatelessWidget {
  const _ProcessCard({super.key, required this.work});

  final BoardWork work;

  @override
  Widget build(BuildContext context) {
    final w = work;
    final elapsed = w.elapsedS;
    final last = (w.last ?? '').trim();
    return PearlCard(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 13),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              StateDot.of(VendorColors.of(vendorOf(w.agent ?? ''))),
              const SizedBox(width: 9),
              Expanded(
                child: Text(
                  '${w.agent ?? 'agent'}${w.resumed ? ' (resumed)' : ''}',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: _cardTitle.copyWith(color: PearlCard.textOf(context)),
                ),
              ),
              if (elapsed != null)
                Text(
                  durationWords(Duration(seconds: elapsed.round())),
                  style: _cardTitle.copyWith(
                    color: PearlCard.textOf(context),
                    fontWeight: FontWeight.w500,
                    fontFeatures: const [FontFeature.tabularFigures()],
                  ),
                ),
            ],
          ),
          const SizedBox(height: 5),
          Row(
            children: [
              Icon(Icons.folder_outlined, size: 14, color: PearlCard.mutedOf(context)),
              const SizedBox(width: 4),
              Flexible(
                child: Text(w.project ?? '', maxLines: 1, overflow: TextOverflow.ellipsis, style: _cardNote.copyWith(color: PearlCard.mutedOf(context))),
              ),
              if ((w.branch ?? '').isNotEmpty) ...[
                const SizedBox(width: 12),
                Icon(Icons.call_split, size: 14, color: PearlCard.mutedOf(context)),
                const SizedBox(width: 4),
                Flexible(
                  child: Text(w.branch!, maxLines: 1, overflow: TextOverflow.ellipsis, style: _cardNote.copyWith(color: PearlCard.mutedOf(context))),
                ),
              ],
            ],
          ),
          const SizedBox(height: 8),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
            decoration: BoxDecoration(color: _lastLineBox, borderRadius: BorderRadius.circular(6)),
            child: Text(
              last.isEmpty ? '–' : last,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: _cardNote.copyWith(color: PearlCard.mutedOf(context), fontFamily: 'monospace', fontSize: 12),
            ),
          ),
        ],
      ),
    );
  }
}

// M38 M3: dark on the pearl.
// M64: the colours come from the sheets' palette where they are used (PearlCard.textOf).
const _cardTitle = TextStyle(fontSize: 15, fontWeight: FontWeight.w600, height: 1.3, color: PearlCard.text);
const _cardNote = TextStyle(fontSize: 13, height: 1.35, color: PearlCard.muted);

/// The last line's box: a faint shade of the navy on the pearl.
const _lastLineBox = Color(0x0F14213D);

/// The "stale" tag's ink: the amber deepened to read on the pearl.
const _staleInk = Color(0xFF8A5A00);

/// M37 D4: a series runner that is not finished, as a card (M38 M3: pearl) beside the
/// processes: its name, "running" or "asleep until 22:20", and its last line.
class _RunnerCard extends StatelessWidget {
  const _RunnerCard({super.key, required this.runner});

  final BoardRunner runner;

  @override
  Widget build(BuildContext context) {
    final r = runner;
    final wakes = r.wakes;
    final asleep = wakes != null;
    final last = (r.last ?? '').trim();
    return PearlCard(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 13),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              // M38 M3: green running, amber asleep.
              StateDot.of(asleep ? usedAmber : GlassColors.delivered),
              const SizedBox(width: 9),
              Expanded(
                child: Text(r.name, maxLines: 1, overflow: TextOverflow.ellipsis, style: _cardTitle.copyWith(color: PearlCard.textOf(context))),
              ),
              Text(asleep ? 'asleep until ${_clock(wakes)}' : 'running', style: _cardNote.copyWith(color: PearlCard.mutedOf(context))),
            ],
          ),
          const SizedBox(height: 5),
          Text('series runner', style: _cardNote.copyWith(color: PearlCard.mutedOf(context))),
          const SizedBox(height: 8),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
            decoration: BoxDecoration(color: _lastLineBox, borderRadius: BorderRadius.circular(6)),
            child: Text(
              last.isEmpty ? '–' : last,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: _cardNote.copyWith(color: PearlCard.mutedOf(context), fontFamily: 'monospace', fontSize: 12),
            ),
          ),
        ],
      ),
    );
  }
}
