// Source: Idea to Repo, lib/speech/pieces.dart (commit f6dc56b). Changed for App Factory.
// M53 M1: ported to the desktop from App Factory's phone/lib/speech/pieces.dart (itself from Idea to Repo).
// Cutting speech into pieces Whisper can hear whole.
//
// Whisper hears at most ~30 s at a time and silently drops the rest, so no
// piece may be longer than 29 s. Silero VAD finds the stretches of speech;
// its own length limit is soft, so a stretch over 29 s is cut again here, at
// its quietest moment near the limit. Short stretches are joined (with a
// little silence between them), because Whisper does poorly on sub-second
// clips. Pure functions: tested without the native library.
import 'dart:typed_data';

/// All audio is 16 kHz mono (the microphone's format).
const pieceSampleRate = 16000;

/// The longest piece Whisper is given: 29 s.
const maxPieceSamples = 29 * pieceSampleRate;

/// The silence put between two joined stretches of speech: 0.3 s.
const mergeGapSamples = pieceSampleRate * 3 ~/ 10;

/// How far back from the limit a cut looks for a pause: 5 s.
const _cutSearchSamples = 5 * pieceSampleRate;

/// One stretch of a recording: its samples and where it starts, in samples.
class Piece {
  const Piece(this.start, this.samples);

  final int start;
  final Float32List samples;

  int get end => start + samples.length;
}

/// [segments] in order, neighbours joined while the result stays within
/// [maxSamples]. A segment already over the limit is left alone.
List<Piece> mergeShort(
  List<Piece> segments, {
  int maxSamples = maxPieceSamples,
}) {
  final merged = <Piece>[];
  for (final segment in segments) {
    final last = merged.isEmpty ? null : merged.last;
    if (last != null &&
        last.samples.length + mergeGapSamples + segment.samples.length <=
            maxSamples) {
      final joined =
          Float32List(
              last.samples.length + mergeGapSamples + segment.samples.length,
            )
            ..setAll(0, last.samples)
            ..setAll(last.samples.length + mergeGapSamples, segment.samples);
      merged[merged.length - 1] = Piece(last.start, joined);
    } else {
      merged.add(segment);
    }
  }
  return merged;
}

/// [segments] in order, each one over [maxSamples] cut into pieces of at most
/// [maxSamples] that together hold every one of its samples.
List<Piece> splitLong(
  List<Piece> segments, {
  int maxSamples = maxPieceSamples,
}) {
  final pieces = <Piece>[];
  for (final segment in segments) {
    if (segment.samples.length <= maxSamples) {
      pieces.add(segment);
      continue;
    }
    var from = 0;
    final samples = segment.samples;
    while (samples.length - from > maxSamples) {
      final cut = _quietestCut(samples, from, maxSamples);
      pieces.add(
        Piece(
          segment.start + from,
          Float32List.sublistView(samples, from, cut),
        ),
      );
      from = cut;
    }
    pieces.add(
      Piece(segment.start + from, Float32List.sublistView(samples, from)),
    );
  }
  return pieces;
}

/// Where to end a piece starting at [from]: the start of the quietest 20 ms
/// in the last stretch before the limit, so the cut falls in a pause if there
/// is one. Always after [from] and at most [maxSamples] past it.
int _quietestCut(Float32List samples, int from, int maxSamples) {
  const frame = pieceSampleRate ~/ 50; // 20 ms
  const step = frame ~/ 2;
  final limit = from + maxSamples;
  final search = _cutSearchSamples < maxSamples ~/ 2
      ? _cutSearchSamples
      : maxSamples ~/ 2;
  var best = limit;
  var bestEnergy = double.infinity;
  for (var at = limit - search; at + frame <= limit; at += step) {
    var energy = 0.0;
    for (var i = at; i < at + frame; i++) {
      energy += samples[i] * samples[i];
    }
    if (energy < bestEnergy) {
      bestEnergy = energy;
      best = at;
    }
  }
  return best > from ? best : limit;
}

/// The pieces' texts as one transcript: each trimmed, empty ones skipped.
String joinPieces(Iterable<String> texts) => [
  for (final text in texts)
    if (text.trim().isNotEmpty) text.trim(),
].join(' ');

/// The transcript of [segments]: joined where short, cut where long, each
/// piece decoded by [decode] in order.
String transcribePieces(
  List<Piece> segments,
  String Function(Float32List samples) decode, {
  int maxSamples = maxPieceSamples,
}) {
  final pieces = splitLong(
    mergeShort(segments, maxSamples: maxSamples),
    maxSamples: maxSamples,
  );
  return joinPieces([for (final piece in pieces) decode(piece.samples)]);
}

/// How much audio around each stretch of speech is kept: 0.25 s. The VAD
/// marks speech a little late, and a soft first word ("Each") was lost.
const segmentPadSamples = pieceSampleRate ~/ 4;

/// [segments] (in order) widened by [pad] samples each side, taken from the
/// whole [note]; never before its start, past its end, or into the previous
/// piece.
List<Piece> widen(
  List<Piece> segments,
  Float32List note, {
  int pad = segmentPadSamples,
}) {
  final widened = <Piece>[];
  for (final segment in segments) {
    var start = segment.start - pad;
    if (start < 0) start = 0;
    if (widened.isNotEmpty && start < widened.last.end) {
      start = widened.last.end;
    }
    var end = segment.end + pad;
    if (end > note.length) end = note.length;
    if (end <= start) continue;
    widened.add(Piece(start, Float32List.sublistView(note, start, end)));
  }
  return widened;
}
