// M52 (docs/milestones/M52.criteria.md): the table of M48's Runs window (T1-T3), shared by
// Runs and the Rulebook: headings that order by their column (a second click reverses, an
// arrow shows the order), one row per item on one line, a click on a row opens it.
// Taken out of runs_screen.dart's RunsTable, whose keys it keeps through [keyPrefix].
import 'package:material_ui/material_ui.dart';

/// One column of a [SortableTable]: its key name, its heading and its share of the width.
typedef TableColumnSpec = ({String name, String heading, int flex});

class SortableTable<T> extends StatelessWidget {
  const SortableTable({
    super.key,
    required this.keyPrefix,
    required this.columns,
    required this.sortBy,
    required this.ascending,
    required this.onSort,
    required this.rows,
    required this.rowKey,
    required this.cells,
    required this.onOpen,
    required this.emptyText,
    this.minWidth = 0,
  });

  /// The least width the columns need; a narrower sheet scrolls the table sideways.
  final double minWidth;

  /// The keys' start: `<prefix>-headings`, `<prefix>-sort-<column>`, `<prefix>-sort-arrow-up`.
  final String keyPrefix;
  final List<TableColumnSpec> columns;

  /// The index in [columns] the rows are ordered by.
  final int sortBy;
  final bool ascending;
  final ValueChanged<int> onSort;
  final List<T> rows;
  final Key Function(T) rowKey;

  /// A row's cells, one per column, left to right.
  final List<Widget> Function(T) cells;
  final ValueChanged<T> onOpen;

  /// Said when [rows] is empty (key `no-match`).
  final String emptyText;

  static const double side = 24;

  /// A cell's text: one line, cut short.
  static Text plain(String t, {Key? key, TextStyle? style}) =>
      Text(t, key: key, maxLines: 1, overflow: TextOverflow.ellipsis, style: style);

  @override
  Widget build(BuildContext context) {
    final strong = Theme.of(context).textTheme.titleSmall;

    Widget heading(int i) {
      final c = columns[i];
      final active = i == sortBy;
      return Expanded(
        flex: c.flex,
        child: InkWell(
          key: Key('$keyPrefix-sort-${c.name}'),
          onTap: () => onSort(i),
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 12),
            child: Row(children: [
              Flexible(child: plain(c.heading, style: strong)),
              if (active) ...[
                const SizedBox(width: 4),
                Icon(
                  ascending ? Icons.arrow_upward : Icons.arrow_downward,
                  key: Key('$keyPrefix-sort-arrow-${ascending ? 'up' : 'down'}'),
                  size: 16,
                ),
              ],
            ]),
          ),
        ),
      );
    }

    Widget row(T item) {
      final cs = cells(item);
      return InkWell(
        key: rowKey(item),
        onTap: () => onOpen(item),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: side, vertical: 10),
          child: Row(children: [
            for (final (i, c) in columns.indexed) Expanded(flex: c.flex, child: cs[i]),
          ]),
        ),
      );
    }

    final table = Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          key: Key('$keyPrefix-headings'),
          padding: const EdgeInsets.fromLTRB(side, 8, side, 0),
          child: Row(children: [for (var i = 0; i < columns.length; i++) heading(i)]),
        ),
        const Divider(height: 1),
        Expanded(
          child: rows.isEmpty
              ? Center(child: Text(emptyText, key: const Key('no-match')))
              : ListView.separated(
                  padding: const EdgeInsets.only(bottom: 24),
                  itemCount: rows.length,
                  separatorBuilder: (_, _) => const Divider(height: 1, indent: side, endIndent: side),
                  itemBuilder: (_, i) => row(rows[i]),
                ),
        ),
      ],
    );
    if (minWidth <= 0) return table;
    return LayoutBuilder(
      builder: (context, box) => box.maxWidth >= minWidth
          ? table
          : SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              primary: false,
              child: SizedBox(width: minWidth, height: box.maxHeight, child: table),
            ),
    );
  }
}
