// M27 N2 (docs/milestones/M27.criteria.md): one short date for every list: dd.MM.yy HH:mm
// in local time (Jan, 11 December: "a date as dd.MM.yy").

/// [t] as `dd.MM.yy HH:mm` in local time: 11.12.26 14:05.
String shortDate(DateTime t) {
  final l = t.toLocal();
  String two(int n) => n.toString().padLeft(2, '0');
  return '${two(l.day)}.${two(l.month)}.${two(l.year % 100)} ${two(l.hour)}:${two(l.minute)}';
}

/// [t] as `dd.MM.yy` in local time, for a date with no time of day: 11.12.26.
String shortDay(DateTime t) {
  final l = t.toLocal();
  String two(int n) => n.toString().padLeft(2, '0');
  return '${two(l.day)}.${two(l.month)}.${two(l.year % 100)}';
}

/// An engine timestamp [at] as [shortDate]; the raw text when it does not parse.
String shortDateText(String at) {
  final t = DateTime.tryParse(at);
  return t == null ? at : shortDate(t);
}
