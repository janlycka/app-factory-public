"""F1 (M5 review): a hostile `ideas.db` cannot hang or flood a poll. `ideas` must be a table
(a view is a recorded poll error), `trusted_schema` is off, an operation budget stops a
runaway query, at most `MAX_ROWS` rows are read; GitHub bodies are streamed with byte caps
(20 MB `ideas.db`, 1 MB a spec file) and the folder source has the same caps."""

import sqlite3
import tempfile
import threading
from pathlib import Path

import httpx
import pytest

from app_factory import ideas
from app_factory.config import IdeasSettings
from app_factory.record import Record
from ideas_fixtures import COLUMNS, REPO, TOKEN, FakeGitHub, db_bytes, row, write_folder

RUNAWAY_VIEW = (
    "CREATE VIEW ideas AS WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c)"
    " SELECT 'idea-' || x AS id, 'throwaway/a.md' AS path, 'pending' AS status FROM c"
    " WHERE x < 0"
)


def _db_from(*statements: str, rows: int = 0) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "ideas.db"
        conn = sqlite3.connect(path)
        try:
            for sql in statements:
                conn.execute(sql)
            if rows:
                conn.executemany(
                    "INSERT INTO ideas (id, path, status) VALUES (?, ?, 'pending')",
                    ((f"idea-{n}", f"throwaway/i{n}.md") for n in range(1, rows + 1)),
                )
            conn.commit()
        finally:
            conn.close()
        return path.read_bytes()


def _read_within(data: bytes, seconds: float) -> BaseException | list[ideas.IdeaRow]:
    out: list[BaseException | list[ideas.IdeaRow]] = []

    def work() -> None:
        try:
            out.append(ideas.read_ideas_db(data))
        except BaseException as exc:
            out.append(exc)

    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(seconds)
    assert out, f"read_ideas_db still running after {seconds} s"
    return out[0]


def test_a_view_named_ideas_is_a_poll_error_and_finishes_quickly() -> None:
    got = _read_within(_db_from(RUNAWAY_VIEW), 10.0)
    assert isinstance(got, ideas.PollError)
    assert "not a table" in got.reason


def test_a_virtual_table_is_a_poll_error() -> None:
    data = _db_from("CREATE VIRTUAL TABLE ideas USING fts5(id, path, status)")
    with pytest.raises(ideas.PollError):
        ideas.read_ideas_db(data)


def test_a_runaway_query_is_stopped_by_the_operation_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = _db_from("CREATE TABLE ideas (id TEXT, path TEXT, status TEXT)", rows=5_000)
    assert len(ideas.read_ideas_db(data)) == 5_000
    monkeypatch.setattr(ideas, "DB_OP_BUDGET", 10_000)
    with pytest.raises(ideas.PollError) as info:
        ideas.read_ideas_db(data)
    assert "too long" in info.value.reason


def test_trusted_schema_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    statements: list[str] = []
    real_connect = sqlite3.connect

    def spy(*args: object, **kwargs: object) -> sqlite3.Connection:
        conn = real_connect(*args, **kwargs)  # type: ignore[arg-type]
        conn.set_trace_callback(statements.append)
        return conn

    monkeypatch.setattr(sqlite3, "connect", spy)
    ideas.read_ideas_db(db_bytes([row(1)]))
    assert any(s.replace(" ", "").lower() == "pragmatrusted_schema=off" for s in statements)


def test_at_most_max_rows_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    assert ideas.MAX_ROWS == 100_000
    data = _db_from("CREATE TABLE ideas (id TEXT, path TEXT, status TEXT)", rows=300)
    monkeypatch.setattr(ideas, "MAX_ROWS", 120)
    assert len(ideas.read_ideas_db(data)) == 120


# --- byte caps ---


def _source(fake: FakeGitHub) -> ideas.GitHubIdeasSource:
    return ideas.GitHubIdeasSource(REPO, TOKEN, transport=fake.transport())


def test_caps() -> None:
    assert ideas.MAX_DB_BYTES == 20 * 1024 * 1024
    assert ideas.MAX_SPEC_BYTES == 1024 * 1024


def test_an_oversized_ideas_db_from_github_is_a_poll_error() -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    big = b"\0" * (ideas.MAX_DB_BYTES + 1)
    fake.override = lambda r: (
        httpx.Response(200, content=big) if r.url.path.endswith("/ideas.db") else None
    )
    with pytest.raises(ideas.PollError) as info:
        _source(fake).snapshot(None, None)
    assert "too large" in info.value.reason


def test_an_oversized_spec_from_github_is_skipped_with_a_reason(record: Record) -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    fake.commit([row(1), row(2)], {"throwaway/gadget-002.md": "x" * (ideas.MAX_SPEC_BYTES + 1)})
    snap = _source(fake).snapshot(None, None)
    assert snap is not None
    with pytest.raises(ideas.SpecSkipped) as info:
        snap.spec_text("throwaway/gadget-002.md")
    assert info.value.reason == "spec file is too large"


def test_an_oversized_ideas_db_in_the_folder_is_a_poll_error(tmp_path: Path) -> None:
    folder = tmp_path / "ideas"
    folder.mkdir()
    (folder / "ideas.db").write_bytes(b"\0" * (ideas.MAX_DB_BYTES + 1))
    with pytest.raises(ideas.PollError) as info:
        ideas.LocalIdeasSource(folder).snapshot(None, None)
    assert "too large" in info.value.reason


def test_an_oversized_spec_in_the_folder_is_skipped(tmp_path: Path, record: Record) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1)])
    service = ideas.IdeasService(
        record, IdeasSettings(folder=folder), ideas.LocalIdeasSource(folder), hooks=None
    )
    service.poll()
    big = "x" * (ideas.MAX_SPEC_BYTES + 1)
    write_folder(folder, [row(1), row(2)], {"throwaway/gadget-002.md": big}, columns=COLUMNS)
    status = service.poll()
    assert status["last_error"] is None
    (item,) = status["ideas"]
    assert (item["state"], item["skipped_reason"]) == ("skipped", "spec file is too large")
