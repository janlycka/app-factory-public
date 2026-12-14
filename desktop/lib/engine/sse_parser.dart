// Copied from spikes/b_flutter/lib/sse_parser.dart (Spike B), unchanged apart from this
// header. A Server-Sent Events parser.
//
// Follows the WHATWG "event stream interpretation" rules: lines end in \r\n, \n
// or \r (a \r at the end of one chunk and a \n at the start of the next are one
// line end); lines starting with ':' are comments (keep-alives); several `data:`
// lines join with '\n'; a blank line dispatches; an event without data is dropped;
// the last `id:` persists across events.
import 'dart:async';

class SseMessage {
  const SseMessage({required this.event, required this.data, this.id});

  /// The `event:` field, or "message" when absent.
  final String event;
  final String data;

  /// The last event id seen so far (persists across events, as in the spec).
  final String? id;

  @override
  String toString() => 'SseMessage($event, id=$id, $data)';
}

/// Feeds decoded text chunks in, gets whole messages out.
class SseParser {
  final StringBuffer _line = StringBuffer();
  bool _lastWasCr = false;

  final StringBuffer _data = StringBuffer();
  bool _hasData = false;
  String _event = '';
  String? _lastId;
  int? retryMs;

  /// Parses one chunk; returns the messages it completed.
  List<SseMessage> add(String chunk) {
    final out = <SseMessage>[];
    for (var i = 0; i < chunk.length; i++) {
      final c = chunk[i];
      if (c == '\n') {
        if (_lastWasCr) {
          _lastWasCr = false; // second half of \r\n: line already ended
          continue;
        }
        _endLine(out);
      } else if (c == '\r') {
        _lastWasCr = true;
        _endLine(out);
      } else {
        _lastWasCr = false;
        _line.write(c);
      }
    }
    return out;
  }

  void _endLine(List<SseMessage> out) {
    final line = _line.toString();
    _line.clear();
    if (line.isEmpty) {
      _dispatch(out);
      return;
    }
    if (line.startsWith(':')) return; // comment / keep-alive
    final colon = line.indexOf(':');
    final name = colon < 0 ? line : line.substring(0, colon);
    var value = colon < 0 ? '' : line.substring(colon + 1);
    if (value.startsWith(' ')) value = value.substring(1);
    switch (name) {
      case 'data':
        if (_hasData) _data.write('\n');
        _data.write(value);
        _hasData = true;
      case 'event':
        _event = value;
      case 'id':
        if (!value.contains('\u0000')) _lastId = value;
      case 'retry':
        final ms = int.tryParse(value);
        if (ms != null && RegExp(r'^\d+$').hasMatch(value)) retryMs = ms;
      default:
        break; // unknown field: ignored
    }
  }

  void _dispatch(List<SseMessage> out) {
    if (_hasData) {
      out.add(SseMessage(
        event: _event.isEmpty ? 'message' : _event,
        data: _data.toString(),
        id: _lastId,
      ));
    }
    _data.clear();
    _hasData = false;
    _event = '';
  }

  /// A stream transformer over decoded text.
  static StreamTransformer<String, SseMessage> transformer() =>
      StreamTransformer<String, SseMessage>.fromBind((input) async* {
        final parser = SseParser();
        await for (final chunk in input) {
          for (final m in parser.add(chunk)) {
            yield m;
          }
        }
      });
}
