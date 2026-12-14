CREATE TABLE bugs ( id INTEGER PRIMARY KEY, idea_id TEXT NOT NULL REFERENCES ideas(id), title TEXT NOT NULL, description TEXT NOT NULL, reported_on TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('open', 'synced', 'fixed')), synced_to_repo_on TEXT, kind TEXT NOT NULL DEFAULT 'bug' );
CREATE TABLE ideas ( id TEXT PRIMARY KEY, name TEXT NOT NULL, slug TEXT NOT NULL, folder TEXT NOT NULL CHECK (folder IN ('personal','portfolio','throwaway')), path TEXT NOT NULL, summary TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('pending','in_progress','done','merged')), merged_into TEXT, repo_url TEXT, logged_on TEXT NOT NULL, updated_on TEXT NOT NULL, note TEXT, display_name TEXT, ledger_label TEXT, rank TEXT, sort_order INTEGER NOT NULL );
INSERT INTO bugs VALUES (1, 'idea-001', 'Chart of the last seven days', 'The person wants a small chart of the cups of the last seven days.

In their words, as said or typed into the app on 9 Dec 2026:

> Show a small chart of the last seven days.', '2026-12-09', 'open', NULL, 'feature');
INSERT INTO bugs VALUES (2, 'idea-001', 'Count resets when the app closes', 'The count goes back to zero when the person closes the app; they expected it to stay until the next morning.', '2026-12-09', 'open', NULL, 'bug');
INSERT INTO ideas VALUES ('idea-001', 'Tea Counter', 'tea-counter', 'throwaway', 'throwaway/tea-counter.md', 'An app that counts the cups of tea drunk each day.', 'pending', NULL, NULL, '2026-12-09', '2026-12-09', NULL, 'Tea Counter', 'idea-001', NULL, 1);
