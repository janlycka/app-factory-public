// Source: Idea to Repo, lib/ui/status_chip.dart (commit f6dc56b).
import 'package:material_ui/material_ui.dart';

import '../ideas/idea.dart';

class StatusChip extends StatelessWidget {
  const StatusChip({super.key, required this.status, this.dense = false});

  final IdeaStatus status;
  final bool dense;

  @override
  Widget build(BuildContext context) {
    // M50: the status's own colour, white words (the sketch's green Done).
    final bg = statusColor(status);
    const fg = Colors.white;
    return Container(
      padding: EdgeInsets.symmetric(
        horizontal: dense ? 6 : 10,
        vertical: dense ? 1 : 4,
      ),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(dense ? 8 : 13),
      ),
      child: Text(
        status.label,
        style:
            (dense
                    ? Theme.of(context).textTheme.labelSmall
                    : Theme.of(context).textTheme.labelMedium)
                ?.copyWith(color: fg),
      ),
    );
  }
}

/// M50 I2: each status's colour, for the dot in front of it on a white
/// card (after sketch E: grey, blue, green, violet).
Color statusColor(IdeaStatus status) => switch (status) {
  IdeaStatus.pending => const Color(0xFF9AA1AE),
  IdeaStatus.inProgress => const Color(0xFF3B6FE0),
  IdeaStatus.done => const Color(0xFF22A35A),
  IdeaStatus.merged => const Color(0xFF8A5CC7),
};

/// A small round dot in [statusColor].
class StatusDot extends StatelessWidget {
  const StatusDot({super.key, required this.status, this.size = 9});

  final IdeaStatus status;
  final double size;

  @override
  Widget build(BuildContext context) => Container(
    width: size,
    height: size,
    decoration: BoxDecoration(
      color: statusColor(status),
      shape: BoxShape.circle,
    ),
  );
}
