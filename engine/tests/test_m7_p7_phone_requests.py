"""P7 (ADR-013 section 4): the ideas poll reads `bugs` rows above the source's baseline
(`open`/`synced`, `feature`/`bug`) of ideas that belong to an app into `requests_in` once each;
the first poll that sees the table only sets the baseline; `idea_id` is normalised; the text
is cut to 4 000 characters as a whole; a missing table or column reads nothing without error;
a bug becomes `fix`; other rows are ignored; the engine never writes to the ideas source.
Offline: the scripted model, a folder source or a fake GitHub."""

import dataclasses
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest

from app_factory import ideas
from app_factory.config import IdeasSettings, Settings
from app_factory.runner import Engine
from ideas_fixtures import REPO, TOKEN, FakeGitHub, db_bytes, row, spec
from requests_fixtures import BUG_COLUMNS, bug, fingerprint, publish, requests_in, write_bugs


@dataclass
class Setup:
    engine: Engine
    folder: Path
    app_id: str
    run_id: str


def _engine(settings: Settings, folder: Path) -> Engine:
    return Engine(dataclasses.replace(settings, ideas=IdeasSettings(folder=folder)))


@pytest.fixture
def setup(tmp_settings: Settings, tmp_path: Path) -> Iterator[Setup]:
    """idea-002 has a run (and so an app) waiting at its spec approval; the `bugs` table
    first appears with bug 1, which fixes the baseline at 1."""
    folder = tmp_path / "ideas"
    publish(folder, None, ideas=1)
    engine = _engine(tmp_settings, folder)
    try:
        engine.ideas.poll()  # ideas baseline: idea-001; no bugs table yet
        publish(folder, None)
        engine.ideas.poll()
        run_id = engine.ideas.start("idea-002", background=False)
        app_id = engine.record.app_of(run_id)
        assert app_id is not None
        assert engine.record.request_baseline(engine.ideas.source.key) is None  # type: ignore[union-attr]
        publish(folder, [bug(1)])
        engine.ideas.poll()
        yield Setup(engine, folder, app_id, run_id)
    finally:
        engine.close()


def _key(s: Setup) -> str:
    assert s.engine.ideas.source is not None
    return s.engine.ideas.source.key


def _poll(s: Setup) -> dict[str, Any]:
    status = s.engine.ideas.poll()
    assert status["last_error"] is None
    return status


def test_the_first_poll_that_sees_the_table_only_sets_the_baseline(setup: Setup) -> None:
    # bug 1 qualifies (open, a bug, idea-002 has an app) but came with the table
    assert setup.engine.record.request_baseline(_key(setup)) == 1
    assert requests_in(setup.engine.record.path) == []
    publish(setup.folder, [bug(1), bug(2)])
    _poll(setup)
    assert [r["bug_id"] for r in requests_in(setup.engine.record.path)] == [2]


def test_an_empty_table_at_first_sight_sets_baseline_zero(
    tmp_settings: Settings, tmp_path: Path
) -> None:
    folder = tmp_path / "ideas"
    publish(folder, [])
    engine = _engine(tmp_settings, folder)
    try:
        engine.ideas.poll()
        assert engine.ideas.source is not None
        assert engine.record.request_baseline(engine.ideas.source.key) == 0
    finally:
        engine.close()


def test_rows_go_in_once_each_and_a_bug_becomes_fix(setup: Setup) -> None:
    bugs = [bug(1), bug(2, kind="feature", status="synced"), bug(3, kind="bug")]
    publish(setup.folder, bugs)
    _poll(setup)
    publish(setup.folder, [*bugs, bug(4, status="fixed")])  # a new snapshot, same rows
    _poll(setup)
    rows = requests_in(setup.engine.record.path)
    assert [(r["bug_id"], r["kind"]) for r in rows] == [(2, "feature"), (3, "fix")]
    first = rows[0]
    assert first["source"] == _key(setup)
    assert first["idea_id"] == "idea-002"
    assert first["app_id"] == setup.app_id
    assert first["title"] == "Request 2"
    assert first["text"] == "Request 2\n\nIt does not count laps."
    assert first["reported_on"] == "2026-12-05"
    assert first["pulled_at"] is not None
    assert first["run_id"] is first["started_by"] is first["started_at"] is None
    # the record keeps one row per (source, bug id) whoever adds it
    again = setup.engine.record.add_request_in(
        _key(setup),
        2,
        idea_id="idea-002",
        app_id=setup.app_id,
        kind="feature",
        text="x",
        title="x",
        reported_on=None,
        at=setup.engine.record._clock(),
    )
    assert again is False
    assert len(requests_in(setup.engine.record.path)) == 2


def test_idea_id_is_normalised(setup: Setup) -> None:
    publish(setup.folder, [bug(1), bug(2, "idea-2"), bug(3, "idea-0002")])
    _poll(setup)
    rows = requests_in(setup.engine.record.path)
    assert [(r["bug_id"], r["idea_id"], r["app_id"]) for r in rows] == [
        (2, "idea-002", setup.app_id),
        (3, "idea-002", setup.app_id),
    ]


def test_text_is_cut_to_4000_as_a_whole_and_title_to_200(setup: Setup) -> None:
    long_title = "T" * 300
    publish(
        setup.folder,
        [
            bug(1),
            bug(2, title=long_title, description="D" * 5000),
            bug(3, title="Only a title", description=None),
            bug(4, title="Short", description="D" * 3995),
        ],
    )
    _poll(setup)
    rows = {r["bug_id"]: r for r in requests_in(setup.engine.record.path)}
    assert rows[2]["text"] == (long_title + "\n\n" + "D" * 5000)[:4000]
    assert len(rows[2]["text"]) == 4000
    assert rows[2]["title"] == "T" * 200
    assert rows[3]["text"] == "Only a title"
    assert rows[4]["text"] == ("Short\n\n" + "D" * 3995)[:4000]
    assert rows[4]["text"].endswith("D") and len(rows[4]["text"]) == 4000


def test_other_rows_are_ignored(setup: Setup) -> None:
    publish(
        setup.folder,
        [
            bug(1),
            bug(2, status="fixed"),
            bug(3, status=None),
            bug(4, status="OPEN"),
            bug(5, kind="question"),
            bug(6, "idea-001"),  # an idea below the baseline: no run, no app
            bug(7, "idea-009"),  # an idea the engine never saw
            bug(8, "not-an-idea"),
            bug(9, title="", description=""),  # nothing to ask
            bug(10, "idea-002", kind="feature"),  # the one taken
        ],
    )
    status = _poll(setup)
    assert status["last_error"] is None
    assert [r["bug_id"] for r in requests_in(setup.engine.record.path)] == [10]


def test_an_idea_pulled_but_not_started_has_no_app(setup: Setup) -> None:
    publish(setup.folder, [bug(1), bug(2, "idea-003")], ideas=3)
    _poll(setup)
    assert setup.engine.ideas.status()["ideas"][0]["idea_id"] == "idea-003"
    assert requests_in(setup.engine.record.path) == []


@pytest.mark.parametrize("dropped", ["id", "idea_id", "title", "status"])
def test_a_missing_required_column_reads_nothing_without_error(setup: Setup, dropped: str) -> None:
    columns = tuple(c for c in BUG_COLUMNS if c != dropped)
    publish(setup.folder, [bug(1), bug(2), bug(3)], columns=columns)
    _poll(setup)
    assert requests_in(setup.engine.record.path) == []
    assert setup.engine.record.request_baseline(_key(setup)) == 1


def test_a_missing_table_reads_nothing_without_error(setup: Setup) -> None:
    publish(setup.folder, None, ideas=3)
    status = _poll(setup)
    assert status["ideas"][0]["idea_id"] == "idea-003"  # ideas still pulled
    assert requests_in(setup.engine.record.path) == []


def _break_bugs(db: Path) -> None:
    """Overwrite the `bugs` table's root page with junk: the file stays readable, the
    `ideas` table too, but reading `bugs` fails ("database disk image is malformed")."""
    conn = sqlite3.connect(db)
    try:
        (root,) = conn.execute("SELECT rootpage FROM sqlite_master WHERE name = 'bugs'").fetchone()
        (size,) = conn.execute("PRAGMA page_size").fetchone()
    finally:
        conn.close()
    with db.open("r+b") as f:
        f.seek((int(root) - 1) * int(size))
        f.write(b"\xff" * int(size))


def test_a_malformed_bugs_table_does_not_stop_the_ideas(setup: Setup) -> None:
    """Milestone review, finding 6: an unreadable `bugs` table is the poll's error note,
    and the new ideas of the same snapshot are still pulled."""
    publish(setup.folder, [bug(1), bug(2)], ideas=3)
    _break_bugs(setup.folder / "ideas.db")
    status = setup.engine.ideas.poll()
    assert status["ideas"][0]["idea_id"] == "idea-003"  # ideas still pulled
    assert status["last_error"] == "bugs: ideas.db: DatabaseError"
    assert requests_in(setup.engine.record.path) == []
    publish(setup.folder, [bug(1), bug(2)], ideas=3)  # mended: the next poll reads it
    _poll(setup)
    assert [r["bug_id"] for r in requests_in(setup.engine.record.path)] == [2]


def test_a_view_named_bugs_reads_nothing_without_error(setup: Setup) -> None:
    publish(setup.folder, None)
    conn = sqlite3.connect(setup.folder / "ideas.db")
    conn.execute(
        "CREATE VIEW bugs AS SELECT 5 AS id, 'idea-002' AS idea_id, 't' AS title, 'open' AS status"
    )
    conn.commit()
    conn.close()
    _poll(setup)
    assert requests_in(setup.engine.record.path) == []


def test_missing_optional_columns(setup: Setup) -> None:
    publish(setup.folder, [bug(1), bug(2), bug(3)], columns=("id", "idea_id", "title", "status"))
    _poll(setup)
    rows = requests_in(setup.engine.record.path)
    assert [(r["bug_id"], r["kind"], r["text"], r["reported_on"]) for r in rows] == [
        (2, "fix", "Request 2", None),
        (3, "fix", "Request 3", None),
    ]


def test_a_null_kind_is_a_bug(setup: Setup) -> None:
    publish(setup.folder, [bug(1), bug(2, kind=None)])
    _poll(setup)
    assert [r["kind"] for r in requests_in(setup.engine.record.path)] == ["fix"]


def test_a_pulled_request_sends_app_changed(setup: Setup) -> None:
    before = setup.engine.record.events_after(0, "apps")
    publish(setup.folder, [bug(1), bug(2)])
    _poll(setup)
    after = setup.engine.record.events_after(before[-1].seq if before else 0, "apps")
    assert [(e.type, e.data) for e in after] == [("app_changed", {"app_id": setup.app_id})]


def test_the_engine_never_writes_to_the_ideas_source(setup: Setup) -> None:
    publish(setup.folder, [bug(1), bug(2), bug(3, kind="feature")])
    before = fingerprint(setup.folder)
    _poll(setup)
    _poll(setup)
    setup.engine.ideas.status()
    assert len(requests_in(setup.engine.record.path)) == 2
    assert fingerprint(setup.folder) == before
    conn = sqlite3.connect(f"{(setup.folder / 'ideas.db').as_uri()}?mode=ro", uri=True)
    try:
        statuses = [r[0] for r in conn.execute("SELECT status FROM bugs ORDER BY id")]
    finally:
        conn.close()
    assert statuses == ["open", "open", "open"]


def test_the_github_source_reads_bugs_from_the_same_snapshot_with_get_only(
    tmp_settings: Settings, tmp_path: Path
) -> None:
    work = tmp_path / "work"
    fake = FakeGitHub()

    def commit(bugs: list[dict[str, object]] | None, n_ideas: int) -> None:
        publish(work, bugs, ideas=n_ideas)
        files = {"ideas.db": (work / "ideas.db").read_bytes()}
        for n in range(1, n_ideas + 1):
            r = row(n)
            files[str(r["path"])] = spec(str(r["name"])).encode()
        fake.commits.append((f"{len(fake.commits) + 1:040x}", files))

    commit(None, 1)
    source = ideas.GitHubIdeasSource(REPO, TOKEN, transport=httpx.MockTransport(fake.handler))
    engine = Engine(
        dataclasses.replace(tmp_settings, ideas=IdeasSettings(repo=REPO)), ideas_source=source
    )
    try:
        engine.ideas.poll()
        commit(None, 2)
        engine.ideas.poll()
        run_id = engine.ideas.start("idea-002", background=False)
        commit([bug(1)], 2)
        engine.ideas.poll()  # baseline 1
        commit([bug(1), bug(2, kind="feature")], 2)
        assert engine.ideas.poll()["last_error"] is None
        (only,) = requests_in(engine.record.path)
        assert (only["bug_id"], only["kind"]) == (2, "feature")
        assert only["app_id"] == engine.record.app_of(run_id)
        assert {r.method for r in fake.requests} == {"GET"}
    finally:
        engine.close()


def test_read_bugs_db_without_the_table_is_none() -> None:
    assert ideas.read_bugs_db(db_bytes([row(1)])) is None


def test_write_bugs_helper_keeps_the_ideas(tmp_path: Path) -> None:
    folder = tmp_path / "f"
    publish(folder, [bug(1)])
    write_bugs(folder, [bug(1), bug(2)])
    rows = ideas.read_ideas_db((folder / "ideas.db").read_bytes())
    assert [r.id for r in rows] == ["idea-001", "idea-002"]
    got = ideas.read_bugs_db((folder / "ideas.db").read_bytes())
    assert got is not None and sorted(b.id for b in got) == [1, 2]
