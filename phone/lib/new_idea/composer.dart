// M55 D1, D2: the glass composer of the new idea page (M50 N1-N3), taken
// out so the idea details page has the same one: the words, then Shape, the
// silver mic and Send with their centres on one line; while the mic is on
// it grows up over the white card and shrinks back. Also what shapes and
// sends a fix or a feature, shared by both pages.
import 'dart:math';

import 'package:material_ui/material_ui.dart';

import '../ideas/bug.dart';
import '../ideas/catalog.dart';
import '../ideas/idea.dart';
import '../ui/kit.dart';
import 'dictation.dart';
import 'idea_draft.dart';
import 'mic_button.dart';

/// Refines [text] as a bug in [idea]'s project (or by [kind] a feature for
/// it), whose spec is [spec].
typedef RefineBug = Future<BugDraft> Function(
  String text, {
  required Idea idea,
  required String spec,
  Map<String, String> edits,
  BugKind kind,
});

/// Shapes and sends a fix or a feature for [target]'s app. The spec is read
/// once, at the first shaping.
class BugReporter {
  BugReporter({
    required this.catalog,
    required this.refineBug,
    required this.target,
  });

  final Catalog catalog;
  final RefineBug? refineBug;
  final Idea target;
  String? _spec;

  Future<BugDraft> shape(
    String text, {
    required BugKind kind,
    Map<String, String> edits = const {},
  }) async {
    _spec ??= await catalog.readSpec(target);
    return refineBug!(
      text,
      idea: target,
      spec: _spec!,
      edits: Map.of(edits),
      kind: kind,
    );
  }

  /// One commit adding the `bugs` row (and for a fix, the spec's section).
  Future<void> send(
    BugDraft bug, {
    required BugKind kind,
    required String words,
  }) => catalog.reportBug(target, bug, words: words, kind: kind);
}

/// The glass composer. Its height is set by its parent ([ComposerLayout]):
/// the words field takes what the rest leaves.
class Composer extends StatelessWidget {
  const Composer({
    super.key,
    required this.text,
    required this.dictation,
    required this.hint,
    required this.onShape,
    required this.shaping,
    required this.onSend,
    required this.sending,
    this.showSend = true,
    this.header,
    this.cardKey,
    this.micKey = defaultMicKey,
    this.textKey = defaultTextKey,
    this.shapeKey = defaultShapeKey,
    this.sendKey = defaultSendKey,
    this.listeningKey = defaultListeningKey,
  });

  final TextEditingController text;
  final Dictation dictation;
  final String hint;

  /// Null: Shape (or Send) is greyed out.
  final VoidCallback? onShape;
  final bool shaping;
  final VoidCallback? onSend;
  final bool sending;

  /// Send is offered only once everything is set.
  final bool showSend;

  /// Above the words (the details page's Fix / Feature switcher).
  final Widget? header;

  /// The glass card's key.
  final Key? cardKey;
  final Key micKey;
  final Key textKey;
  final Key shapeKey;
  final Key sendKey;
  final Key listeningKey;

  static const defaultTextKey = Key('new-idea-text');
  static const defaultMicKey = Key('new-idea-mic');
  static const defaultShapeKey = Key('new-idea-shape');
  static const defaultSendKey = Key('new-idea-save');
  static const defaultListeningKey = Key('new-idea-listening');

  // ---- M50 measures (N1-N3) ----
  /// The silver mic's radius; its outer ring is [SilverMic.outerRing] of it.
  static const micRadius = 48.0;

  /// Shape and Send: glass circles of this radius.
  static const sideRadius = 24.0;

  /// The words field's bottom edge sits this far above the mic's outer
  /// ring, listening or not.
  static const fieldToRing = 12.0;

  /// The field's height when not listening.
  static const fieldIdleHeight = 96.0;

  /// The words' size, and while listening.
  static const wordsFontSize = 16.0;
  static const listeningFontSize = 19.0;

  static const side = 14.0;
  static const top = 14.0;
  static const bottom = 8.0;

  /// Under the header (the switcher).
  static const headerGap = 12.0;

  /// The composer's height when not listening, with a header [headerHeight]
  /// tall (0: none).
  static double idleHeight({double headerHeight = 0}) =>
      top +
      (headerHeight > 0 ? headerHeight + headerGap : 0) +
      fieldIdleHeight +
      fieldToRing +
      2 * SilverMic.outerRing(micRadius) +
      bottom;

  @override
  Widget build(BuildContext context) {
    final outer = SilverMic.outerRing(micRadius);
    final grown = dictation.grown;
    final message = dictation.message;
    Widget sideButton(Widget button) => Expanded(
      child: Align(
        alignment: Alignment.topCenter,
        child: Padding(
          padding: EdgeInsets.only(top: outer - sideRadius),
          child: button,
        ),
      ),
    );
    Widget spinning(Widget button, bool on) => Stack(
      alignment: Alignment.topCenter,
      children: [
        button,
        if (on)
          const IgnorePointer(
            child: SizedBox.square(
              dimension: sideRadius * 2,
              child: CircularProgressIndicator(
                strokeWidth: 2,
                color: OnNavy.text,
              ),
            ),
          ),
      ],
    );
    return GlassCard(
      key: cardKey,
      padding: const EdgeInsets.fromLTRB(side, top, side, bottom),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (header case final h?) ...[h, const SizedBox(height: headerGap)],
          if (grown)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Row(
                children: [
                  Container(
                    width: 10,
                    height: 10,
                    decoration: const BoxDecoration(
                      color: SilverMic.ring,
                      shape: BoxShape.circle,
                    ),
                  ),
                  const SizedBox(width: 8),
                  Text(
                    dictation.listeningLine,
                    key: listeningKey,
                    style: const TextStyle(
                      color: Color(0xFFF3A9A3),
                      fontSize: 14,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ],
              ),
            ),
          Expanded(
            child: TextField(
              key: textKey,
              controller: text,
              readOnly: !dictation.idle || sending,
              expands: true,
              minLines: null,
              maxLines: null,
              textAlignVertical: TextAlignVertical.top,
              keyboardType: TextInputType.multiline,
              textCapitalization: TextCapitalization.sentences,
              cursorColor: OnNavy.text,
              style: TextStyle(
                color: OnNavy.text,
                fontSize: grown ? listeningFontSize : wordsFontSize,
                height: 1.4,
              ),
              decoration: InputDecoration(
                hintText: hint,
                hintStyle: const TextStyle(color: OnNavy.faint),
                filled: true,
                fillColor: const Color(0x14FFFFFF),
                contentPadding: const EdgeInsets.all(14),
                enabledBorder: _fieldBorder(const Color(0x40FFFFFF)),
                focusedBorder: _fieldBorder(const Color(0x8CFFFFFF)),
                border: _fieldBorder(const Color(0x40FFFFFF)),
              ),
            ),
          ),
          const SizedBox(height: fieldToRing),
          SizedBox(
            height: outer * 2,
            child: Row(
              children: [
                sideButton(
                  spinning(
                    GlassCircleButton(
                      key: shapeKey,
                      icon: Icons.auto_awesome,
                      label: 'Shape',
                      radius: sideRadius,
                      onPressed: onShape,
                    ),
                    shaping,
                  ),
                ),
                if (dictation.setup != null)
                  ComposerMic(
                    key: micKey,
                    radius: micRadius,
                    state: dictation.mic,
                    enabled:
                        !sending &&
                        (dictation.mic == MicState.idle ||
                            dictation.mic == MicState.listening),
                    greyed: !dictation.modelReady,
                    download: dictation.download,
                    tooltip: dictation.tooltip,
                    onDown: (_) => dictation.down(context),
                    onUp: (_) => dictation.up(),
                  )
                else
                  SizedBox(width: outer * 2),
                sideButton(
                  showSend
                      ? spinning(
                          GlassCircleButton(
                            key: sendKey,
                            icon: Icons.send,
                            label: 'Send',
                            radius: sideRadius,
                            onPressed: onSend,
                          ),
                          sending,
                        )
                      : const SizedBox.shrink(),
                ),
              ],
            ),
          ),
          if (message != null)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Semantics(
                liveRegion: true,
                child: Text(
                  message,
                  textAlign: TextAlign.center,
                  style: const TextStyle(color: OnNavy.muted, fontSize: 12.5),
                ),
              ),
            ),
        ],
      ),
    );
  }

  static OutlineInputBorder _fieldBorder(Color color) => OutlineInputBorder(
    borderRadius: BorderRadius.circular(12),
    borderSide: BorderSide(color: color),
  );
}

/// The white card over the composer. While [grown], the white card folds
/// away and the composer grows up into its place (its bottom stays put).
class ComposerLayout extends StatelessWidget {
  const ComposerLayout({
    super.key,
    required this.grown,
    required this.white,
    required this.composer,
    required this.composerIdleHeight,
    this.gap = 12,
  });

  final bool grown;
  final Widget white;
  final Widget composer;
  final double composerIdleHeight;
  final double gap;

  /// How the composer grows while listening and shrinks back.
  static const growDuration = Duration(milliseconds: 250);
  static const growCurve = Curves.easeOut;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final whiteHeight = max(0.0, box.maxHeight - gap - composerIdleHeight);
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          // Collapsed behind the growing composer while listening.
          AnimatedContainer(
            duration: growDuration,
            curve: growCurve,
            height: grown ? 0 : whiteHeight,
            child: IgnorePointer(
              ignoring: grown,
              child: ExcludeSemantics(excluding: grown, child: white),
            ),
          ),
          AnimatedContainer(
            duration: growDuration,
            curve: growCurve,
            height: grown ? 0 : gap,
          ),
          Expanded(child: composer),
        ],
      );
    },
  );
}
