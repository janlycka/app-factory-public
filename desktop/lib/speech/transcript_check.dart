// Source: Idea to Repo, lib/speech/transcript_check.dart (commit f6dc56b). Changed for App Factory.
// M53 M1: ported to the desktop from App Factory's phone/lib/speech/transcript_check.dart (itself from Idea to Repo).
// What Whisper returns is shown only if it looks like a transcript.
// Multilingual: words are compared with Unicode letters, so Czech loops are
// caught too.
//
// Whisper marks sounds and speech it cannot follow with text in brackets or
// parentheses: "[Music]", "(laughs)". Those are not the user's words, so they
// are removed. Whisper can also fall into a loop and repeat one phrase many
// times; a looping phrase is a visible failure, not text in the field.
import 'whisper.dart' show TranscribeError, nothingHeard;

/// The message when Whisper got stuck repeating itself.
const stuckRepeating = 'Whisper got stuck repeating itself. Please try again.';

/// A phrase of up to this many words, repeated [_loopRepeats] times in a row,
/// is a decoding loop. (Real loops repeat ~20 times, while
/// "no, no, no, no" is ordinary speech.)
const _loopPhraseWords = 6;
const _loopRepeats = 8;

final _marker = RegExp(r'\([^)]*\)|\[[^\]]*\]');
final _notWordChar = RegExp(r"[^\p{L}\p{N}']", unicode: true);

/// [text] without non-speech markers, or a [TranscribeError] when nothing of
/// the user's words is left, or the text loops.
String checkedTranscript(String text) {
  final words = text
      .replaceAll(_marker, ' ')
      .split(RegExp(r'\s+'))
      .where((word) => word.isNotEmpty)
      .toList();
  if (words.isEmpty) throw TranscribeError(nothingHeard);
  if (_loops(words)) throw TranscribeError(stuckRepeating);
  return words.join(' ');
}

/// Some phrase of 1 to [_loopPhraseWords] words follows itself at least
/// [_loopRepeats] times in a row (case and punctuation ignored).
bool _loops(List<String> words) {
  final plain = [
    for (final word in words) word.toLowerCase().replaceAll(_notWordChar, ''),
  ];
  for (var size = 1; size <= _loopPhraseWords; size++) {
    for (var start = 0; start + size * _loopRepeats <= plain.length; start++) {
      var repeats = 1;
      while (start + (repeats + 1) * size <= plain.length &&
          _same(plain, start, start + repeats * size, size)) {
        repeats++;
      }
      if (repeats >= _loopRepeats) return true;
    }
  }
  return false;
}

bool _same(List<String> words, int a, int b, int size) {
  for (var i = 0; i < size; i++) {
    if (words[a + i] != words[b + i]) return false;
  }
  return true;
}
