// Source: Idea to Repo, test/fixtures.dart (commit f6dc56b).
import 'dart:io';
import 'dart:typed_data';

import 'package:sqlite3/sqlite3.dart';

/// A small ideas.db with the ideas repo's schema and four rows.
Uint8List smallDb(Directory dir) {
  final path =
      '${dir.path}/fixture-${DateTime.now().microsecondsSinceEpoch}.db';
  final db = sqlite3.open(path);
  db.execute('''
CREATE TABLE ideas (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  slug TEXT NOT NULL,
  folder TEXT NOT NULL CHECK (folder IN ('personal','portfolio','throwaway')),
  path TEXT NOT NULL,
  summary TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('pending','in_progress','done','merged')),
  merged_into TEXT,
  repo_url TEXT,
  logged_on TEXT NOT NULL,
  updated_on TEXT NOT NULL,
  note TEXT,
  display_name TEXT,
  ledger_label TEXT,
  rank TEXT,
  sort_order INTEGER NOT NULL
);
INSERT INTO ideas VALUES
 ('idea-001','Rocket Garden','rocket-garden','personal','personal/rocket-garden.md',
  'Grow rockets from seeds.','pending',NULL,NULL,'2026-11-01','2026-11-01',NULL,NULL,'idea-001',NULL,1),
 ('idea-002','Old Listener','old-listener','personal','personal/old-listener.md',
  'Listens, then merged.','merged','idea-004',NULL,'2026-11-02','2026-11-03',NULL,NULL,'idea-002',NULL,2),
 ('idea-003','Tea Timer','tea-timer','throwaway','throwaway/tea-timer.md',
  'Counts down for tea.','done',NULL,NULL,'2026-11-03','2026-11-03',NULL,NULL,'idea-003','3',3),
 ('idea-004','New Listener','new-listener','personal','personal/new-listener.md',
  'Listens better.','in_progress',NULL,'https://github.com/me/new-listener','2026-11-04','2026-11-04',
  'parked once',NULL,'idea-004',NULL,4);
''');
  db.close();
  final bytes = File(path).readAsBytesSync();
  File(path).deleteSync();
  return bytes;
}
