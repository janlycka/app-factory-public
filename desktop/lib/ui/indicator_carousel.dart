// M40 C1, C2 (docs/milestones/M40.criteria.md): the sidebar's indicators as carousels. One
// slide at a time; every [IndicatorCarousel.every] the next slides in from the right, eased,
// the one shown sliding out to the left as it fades. Four carousels in one sidebar never
// move together: each owns one of [IndicatorCarousel.slots] beats of the period (a beat
// every 4.5 s; M46 C2: which carousel turns on which beat is shuffled each period). The pointer over a carousel holds it; a
// swipe or drag follows the finger and settles on the nearer slide; a sideways wheel turn
// goes to the next or previous slide. M51 D1 (Jan): no page dots. Reduced motion
// (MediaQuery.disableAnimations): no turning on its own, and a drag or wheel changes the
// slide at once.
//
// The carousel is as tall as its tallest slide, so a turn never moves what is around it.
// All slides stay built (each keeps its state); only the one shown, and during a turn the
// one coming in, is painted, hit and seen by finders ([_SlideStack]).
import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/gestures.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';


class IndicatorCarousel extends StatefulWidget {
  IndicatorCarousel({
    required this.id,
    required this.slides,
    this.slot = 0,
    this.every = const Duration(seconds: 18), // M46 C1 (Jan): 3x the 6 s step
    this.turn = const Duration(milliseconds: 750),
  }) : super(key: Key(id));

  /// The carousel's key.
  final String id;
  final List<Widget> slides;

  /// Which beat of the period this carousel turns on (0 to [slots] − 1).
  final int slot;

  /// How long a slide is shown before the next comes in.
  final Duration every;

  /// How long a turn takes.
  final Duration turn;

  /// The period's beats: four carousels, each on its own.
  static const int slots = 4;

  /// M46 C2 (Jan): which slot turns on each beat of period [period]: a shuffle of the
  /// slots, new each period, the same for every carousel (one seed per app start), so one
  /// turns at a time but in a random order. Tests may set it.
  static List<int> Function(int period) order = randomOrder;

  static final int _seed = math.Random().nextInt(1 << 30);

  static List<int> randomOrder(int period) =>
      [for (var i = 0; i < slots; i++) i]..shuffle(math.Random(_seed + period));

  /// Beats after a hover, a drag, swipe or wheel turn before the carousel turns on its own again.
  static const int restBeats = 2;

  @override
  State<IndicatorCarousel> createState() => _IndicatorCarouselState();
}

class _IndicatorCarouselState extends State<IndicatorCarousel> with SingleTickerProviderStateMixin {
  late final AnimationController _move = AnimationController(vsync: this)..addListener(_moved);
  Timer? _beat;
  int _beats = 0;

  /// Beats since the pointer left or the slide was chosen by hand.
  int _quiet = IndicatorCarousel.restBeats;

  int _index = 0;

  /// The slide coming in, and from which side: +1 from the right, −1 from the left.
  int? _target;
  int _direction = 1;

  bool _hovered = false;
  bool _dragging = false;
  double _dragDx = 0;

  // Read in build, used by the timer.
  bool _reduced = false;
  bool _shown = true;

  int get _count => widget.slides.length;

  @override
  void initState() {
    super.initState();
    _restartBeat();
  }

  @override
  void didUpdateWidget(IndicatorCarousel old) {
    super.didUpdateWidget(old);
    if (old.every != widget.every) _restartBeat();
    if (_index >= _count) _index = 0;
    if (_target != null && _target! >= _count) _settle(0, animate: false);
  }

  @override
  void dispose() {
    _beat?.cancel();
    _move.dispose();
    super.dispose();
  }

  void _restartBeat() {
    _beat?.cancel();
    _beats = 0;
    final beat = widget.every ~/ IndicatorCarousel.slots;
    _beat = Timer.periodic(beat, (_) => _onBeat());
  }

  void _onBeat() {
    if (!mounted) return;
    _beats++;
    _quiet++;
    if (_beats < IndicatorCarousel.slots) return; // the first turn after a full period
    final period = _beats ~/ IndicatorCarousel.slots;
    final beat = _beats % IndicatorCarousel.slots;
    if (IndicatorCarousel.order(period)[beat] != widget.slot % IndicatorCarousel.slots) return;
    if (_count < 2 || _reduced || !_shown || _hovered || _dragging || _target != null) return;
    if (_quiet < IndicatorCarousel.restBeats) return;
    _go((_index + 1) % _count, 1);
  }

  void _moved() => setState(() {});

  /// Starts a turn to [to], coming in from [direction]'s side.
  void _go(int to, int direction, {Curve curve = Curves.easeInOutCubic}) {
    if (to == _index) return;
    setState(() {
      _target = to;
      _direction = direction;
    });
    _move.value = 0;
    _settle(1, curve: curve);
  }

  /// Animates the turn to [end] (1: the target is shown, 0: back to the current one).
  void _settle(double end, {Curve curve = Curves.easeInOutCubic, bool? animate}) {
    final instant = !(animate ?? !_reduced);
    void done() {
      if (!mounted) return;
      setState(() {
        if (end >= 1 && _target != null) _index = _target!;
        _target = null;
        _move.value = 0;
      });
    }

    if (instant) {
      _move.value = end;
      done();
      return;
    }
    final left = (end - _move.value).abs();
    if (left == 0) {
      done();
      return;
    }
    final duration = widget.turn * math.max(0.35, left);
    _move.animateTo(end, duration: duration, curve: curve).whenCompleteOrCancel(() {
      if (_move.value == end && !_dragging) done();
    });
  }

  /// M51 D1: a sideways wheel turn (a touchpad's two-finger swipe, or Shift and the wheel)
  /// turns to the next slide or back; the upright wheel stays the page's.
  void _wheel(PointerSignalEvent e) {
    if (e is! PointerScrollEvent || _count < 2 || _dragging) return;
    final d = e.scrollDelta.dx != 0 ? e.scrollDelta.dx : (HardwareKeyboard.instance.isShiftPressed ? e.scrollDelta.dy : 0);
    if (d.abs() < 1 || _target != null) return;
    GestureBinding.instance.pointerSignalResolver.register(e, (_) {
      _quiet = 0;
      final direction = d > 0 ? 1 : -1;
      _go((_index + direction) % _count, direction, curve: Curves.easeOutCubic);
    });
  }

  void _dragStart(DragStartDetails d) {
    if (_count < 2) return;
    if (_target != null) {
      _move.stop();
      if (_move.value >= 0.5) _index = _target!;
      _target = null;
      _move.value = 0;
    }
    _dragging = true;
    _dragDx = 0;
    _quiet = 0;
  }

  void _dragUpdate(DragUpdateDetails d, double width) {
    if (!_dragging) return;
    _dragDx += d.delta.dx;
    final direction = _dragDx < 0 ? 1 : -1;
    setState(() {
      _direction = direction;
      _target = (_index + direction) % _count;
      _move.value = (_dragDx.abs() / math.max(1, width)).clamp(0.0, 1.0);
    });
  }

  void _dragEnd(DragEndDetails d) {
    if (!_dragging) return;
    _dragging = false;
    _quiet = 0;
    if (_target == null) return;
    final v = d.primaryVelocity ?? 0;
    // A fling the way of the drag, or past a quarter of the width, turns; else back.
    final fling = v.abs() > 350 && (v < 0) == (_direction > 0);
    final turn = _move.value > 0.25 || fling;
    _settle(turn ? 1 : 0, curve: Curves.easeOutCubic);
  }

  @override
  Widget build(BuildContext context) {
    _reduced = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    _shown = TickerMode.valuesOf(context).enabled;
    final target = _target;
    final slides = _SlideStack(
      current: _index,
      incoming: target,
      position: target == null ? 0 : _move.value,
      direction: _direction,
      children: [
        for (final (i, s) in widget.slides.indexed) ExcludeFocus(excluding: i != _index && i != target, child: s),
      ],
    );
    // M47 S4: a turning carousel repaints only itself.
    return RepaintBoundary(
      child: MouseRegion(
        onEnter: (_) => _hovered = true,
        onExit: (_) {
          _hovered = false;
          _quiet = 0;
        },
        // M51 D1: no page dots; the slides alone.
        child: Listener(
          behavior: HitTestBehavior.translucent,
          onPointerSignal: _wheel,
          child: GestureDetector(
            behavior: HitTestBehavior.translucent,
            onHorizontalDragStart: _count < 2 ? null : _dragStart,
            onHorizontalDragUpdate: _count < 2 ? null : (d) => _dragUpdate(d, context.size?.width ?? 1),
            onHorizontalDragEnd: _count < 2 ? null : _dragEnd,
            onHorizontalDragCancel: _count < 2 ? null : () => _dragEnd(DragEndDetails()),
            child: slides,
          ),
        ),
      ),
    );
  }
}

/// All slides laid out at the width given, as tall as the tallest, each at the top. Painted:
/// [current] alone, or during a turn [current] moving out and [incoming] moving in by
/// [position] (0 to 1) of the width, from the right when [direction] is +1.
class _SlideStack extends MultiChildRenderObjectWidget {
  const _SlideStack({
    required this.current,
    required this.incoming,
    required this.position,
    required this.direction,
    required super.children,
  });

  final int current;
  final int? incoming;
  final double position;
  final int direction;

  @override
  MultiChildRenderObjectElement createElement() => _SlideStackElement(this);

  @override
  _RenderSlideStack createRenderObject(BuildContext context) =>
      _RenderSlideStack(current: current, incoming: incoming, position: position, direction: direction);

  @override
  void updateRenderObject(BuildContext context, _RenderSlideStack r) => r
    ..current = current
    ..incoming = incoming
    ..position = position
    ..direction = direction;
}

/// Finders and the inspector see only the slides painted.
class _SlideStackElement extends MultiChildRenderObjectElement {
  _SlideStackElement(_SlideStack super.widget);

  @override
  void debugVisitOnstageChildren(ElementVisitor visitor) {
    final w = widget as _SlideStack;
    for (final (i, child) in children.indexed) {
      if (i == w.current || i == w.incoming) visitor(child);
    }
  }
}

class _SlideParentData extends ContainerBoxParentData<RenderBox> {}

class _RenderSlideStack extends RenderBox
    with
        ContainerRenderObjectMixin<RenderBox, _SlideParentData>,
        RenderBoxContainerDefaultsMixin<RenderBox, _SlideParentData> {
  _RenderSlideStack({required int current, required int? incoming, required double position, required int direction})
    : _current = current, // ignore: prefer_initializing_formals
      _incoming = incoming, // ignore: prefer_initializing_formals
      _position = position, // ignore: prefer_initializing_formals
      _direction = direction; // ignore: prefer_initializing_formals

  int _current;
  set current(int v) {
    if (v == _current) return;
    _current = v;
    markNeedsPaint();
    markNeedsSemanticsUpdate();
  }

  int? _incoming;
  set incoming(int? v) {
    if (v == _incoming) return;
    _incoming = v;
    markNeedsPaint();
    markNeedsSemanticsUpdate();
  }

  double _position;
  set position(double v) {
    if (v == _position) return;
    _position = v;
    markNeedsPaint();
  }

  int _direction;
  set direction(int v) {
    if (v == _direction) return;
    _direction = v;
    markNeedsPaint();
  }

  @override
  void setupParentData(RenderBox child) {
    if (child.parentData is! _SlideParentData) child.parentData = _SlideParentData();
  }

  RenderBox? _child(int? index) {
    if (index == null) return null;
    var i = 0;
    for (var c = firstChild; c != null; c = childAfter(c), i++) {
      if (i == index) return c;
    }
    return null;
  }

  double _tallest(double Function(RenderBox) of) {
    var h = 0.0;
    for (var c = firstChild; c != null; c = childAfter(c)) {
      h = math.max(h, of(c));
    }
    return h;
  }

  @override
  double computeMinIntrinsicHeight(double width) => _tallest((c) => c.getMinIntrinsicHeight(width));

  @override
  double computeMaxIntrinsicHeight(double width) => _tallest((c) => c.getMaxIntrinsicHeight(width));

  @override
  double computeMinIntrinsicWidth(double height) {
    var w = 0.0;
    for (var c = firstChild; c != null; c = childAfter(c)) {
      w = math.max(w, c.getMinIntrinsicWidth(height));
    }
    return w;
  }

  @override
  double computeMaxIntrinsicWidth(double height) {
    var w = 0.0;
    for (var c = firstChild; c != null; c = childAfter(c)) {
      w = math.max(w, c.getMaxIntrinsicWidth(height));
    }
    return w;
  }

  @override
  void performLayout() {
    final width = constraints.maxWidth;
    final inner = BoxConstraints.tightFor(width: width);
    var height = 0.0;
    for (var c = firstChild; c != null; c = childAfter(c)) {
      c.layout(inner, parentUsesSize: true);
      height = math.max(height, c.size.height);
    }
    size = constraints.constrain(Size(width, height));
  }

  /// The slides painted, each with its horizontal offset and opacity.
  List<(RenderBox, double, double)> _painted() {
    final current = _child(_current);
    final incoming = _child(_incoming);
    if (current == null) return const [];
    if (incoming == null || _position <= 0) return [(current, 0, 1)];
    final t = _position.clamp(0.0, 1.0);
    final w = size.width;
    return [(current, -_direction * t * w, 1 - t), (incoming, _direction * (1 - t) * w, t)];
  }

  @override
  void paint(PaintingContext context, Offset offset) {
    final painted = _painted();
    if (painted.length == 1) {
      context.paintChild(painted.single.$1, offset);
      return;
    }
    // During a turn: clipped a little outside the sides (up to the glass's own margin), and
    // well above and below, so the doughnuts' glow keeps its room.
    const bleed = 16.0;
    final clip = Rect.fromLTRB(-bleed, -24, size.width + bleed, size.height + 24);
    context.pushClipRect(needsCompositing, offset, clip, (context, offset) {
      for (final (child, dx, alpha) in painted) {
        final a = (alpha * 255).round().clamp(0, 255);
        if (a == 0) continue;
        if (a == 255) {
          context.paintChild(child, offset + Offset(dx, 0));
        } else {
          context.pushOpacity(offset + Offset(dx, 0), a, (context, o) => context.paintChild(child, o));
        }
      }
    });
  }

  @override
  bool hitTestChildren(BoxHitTestResult result, {required Offset position}) {
    for (final (child, dx, alpha) in _painted().reversed) {
      if (alpha < 0.5) continue;
      final hit = result.addWithPaintOffset(
        offset: Offset(dx, 0),
        position: position,
        hitTest: (result, p) => child.hitTest(result, position: p),
      );
      if (hit) return true;
    }
    return false;
  }

  @override
  void applyPaintTransform(RenderBox child, Matrix4 transform) {
    for (final (c, dx, _) in _painted()) {
      if (identical(c, child)) {
        transform.translateByDouble(dx, 0, 0, 1);
        return;
      }
    }
    // Not painted: placed off to the right, out of sight.
    transform.translateByDouble(size.width * 2, 0, 0, 1);
  }

  @override
  void visitChildrenForSemantics(RenderObjectVisitor visitor) {
    // By index only, so the set changes only where it is marked dirty.
    for (final c in [_child(_current), _child(_incoming)]) {
      if (c != null) visitor(c);
    }
  }
}
