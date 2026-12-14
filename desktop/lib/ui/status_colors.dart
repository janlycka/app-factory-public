// M27 (Jan, 11 December): one pastel colour per state, shown as a stripe and a soft tint on
// every card, so a list reads at a glance. Green: done. Blue: needs you. Yellow: building.
// Red: stopped by an error or a cap. Grey: retired or not counted.
import 'package:material_ui/material_ui.dart';

/// A state's pastel pair: [tint] fills the card (light), [stripe] marks its left edge.
class StatusColor {
  const StatusColor(this.name, this.tint, this.stripe);

  /// One word for tests and the legend: done, attention, building, error, idle.
  final String name;
  final Color tint;
  final Color stripe;

  static const done = StatusColor('done', Color(0xFFE6F4EA), Color(0xFF8CCB9B));
  static const attention = StatusColor('attention', Color(0xFFE3EEFB), Color(0xFF8DB5E8));
  static const building = StatusColor('building', Color(0xFFFFF6D6), Color(0xFFE8C95C));
  static const error = StatusColor('error', Color(0xFFFBE4E4), Color(0xFFE39A9A));
  static const idle = StatusColor('idle', Color(0xFFF0F0F2), Color(0xFFB9B9C3));

  /// Every colour with what it means, for a legend. Grey's word depends on the list
  /// ([StatusLegend.greyWord]): "retired" for rules, "other" for apps and runs (an
  /// unknown state there); this is the default.
  static const legend = <(StatusColor, String)>[
    (done, 'done'),
    (attention, 'needs you'),
    (building, 'building'),
    (error, 'stopped'),
    (idle, 'other'),
  ];

  /// Grey's word in a list of rules.
  static const retiredWord = 'retired';
}

/// An app: something for you to do wins over its state (blue); then building (yellow),
/// delivered (green), stopped (red).
StatusColor appColor({required String state, required int outstanding}) {
  if (outstanding > 0) return StatusColor.attention;
  return switch (state) {
    'building' => StatusColor.building,
    'delivered' => StatusColor.done,
    'stopped' => StatusColor.error,
    _ => StatusColor.idle,
  };
}

/// A run: waiting for your answer or interrupted (resumable) is blue, running yellow,
/// delivered green, stopped red.
StatusColor runColor(String status) => switch (status) {
      'waiting' || 'interrupted' => StatusColor.attention,
      'running' => StatusColor.building,
      'delivered' => StatusColor.done,
      'stopped' => StatusColor.error,
      _ => StatusColor.idle,
    };

/// A rule: approved green, proposed (waiting for your decision) blue, retired grey.
StatusColor ruleColor(String status) => switch (status) {
      'approved' => StatusColor.done,
      'proposed' => StatusColor.attention,
      _ => StatusColor.idle,
    };

/// M29 A2: a state as a chip in its pastel pair: the tint fills it, the stripe edges it.
/// The run page shows its run's status this way (runColor, the same pair as its card).
class StatusChip extends StatelessWidget {
  const StatusChip({super.key, required this.color, required this.label});

  final StatusColor color;

  /// Plain text (data never becomes markup).
  final String label;

  @override
  Widget build(BuildContext context) {
    final style = Theme.of(context).textTheme.labelLarge?.copyWith(color: Colors.black87);
    return DecoratedBox(
      decoration: ShapeDecoration(
        color: color.tint,
        shape: StadiumBorder(side: BorderSide(color: color.stripe, width: 1.5)),
      ),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
        child: Text(label, maxLines: 1, overflow: TextOverflow.ellipsis, style: style),
      ),
    );
  }
}
