"""P1 (ADR-007 section 2): `LocalIdeasSource` reads `ideas.db` read-only from a temporary
copy, and spec files inside its folder only. `..`, absolute paths, symlinks out, a path not
under the row's folder and `README.md`/`CLAUDE.md`/`AGENTS.md` in any case are skipped with
a reason; a db without `id`/`path`/`status` is a recorded poll error, never a crash."""

import os
import sqlite3
from pathlib import Path

import pytest

from app_factory import ideas
from ideas_fixtures import COLUMNS, row, spec, write_folder


def test_reads_rows_from_a_read_only_copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1), row(2, folder="personal")])
    db = folder / "ideas.db"
    before = (db.read_bytes(), db.stat().st_mtime_ns)
    opened: list[str] = []
    real_connect = sqlite3.connect

    def spy(target: object, *args: object, **kwargs: object) -> sqlite3.Connection:
        opened.append(str(target))
        return real_connect(target, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(sqlite3, "connect", spy)
    snap = ideas.LocalIdeasSource(folder).snapshot(None, None)
    assert snap is not None
    rows = ideas.read_ideas_db(snap.db_bytes)
    assert [r.id for r in rows] == ["idea-001", "idea-002"]
    assert rows[1].folder == "personal"
    assert opened and all("mode=ro" in o for o in opened)
    assert all(str(db) not in o for o in opened)
    for o in opened:  # the copy is gone afterwards
        assert not Path(o.removeprefix("file:").split("?")[0]).exists()
    assert (db.read_bytes(), db.stat().st_mtime_ns) == before
    assert sorted(p.name for p in folder.iterdir()) == ["ideas.db", "personal", "throwaway"]


def test_unchanged_file_is_no_snapshot(tmp_path: Path) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1)])
    source = ideas.LocalIdeasSource(folder)
    snap = source.snapshot(None, None)
    assert snap is not None
    assert source.snapshot(snap.marker, None) is None
    write_folder(folder, [row(1), row(2)])
    assert source.snapshot(snap.marker, None) is not None


def test_reads_a_spec_inside_the_folder(tmp_path: Path) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1, "tea-counter")], {"throwaway/tea-counter.md": spec("Tea")})
    snap = ideas.LocalIdeasSource(folder).snapshot(None, None)
    assert snap is not None
    assert str(snap.spec_text("throwaway/tea-counter.md")).startswith("# Tea")
    assert snap.spec_text("throwaway/nope.md") is ideas.MISSING


@pytest.mark.parametrize(
    "bad_path",
    [
        "../outside.md",
        "throwaway/../../outside.md",
        "/etc/passwd",
        "throwaway/README.md",
        "throwaway/readme.md",
        "throwaway/Claude.md",
        "throwaway/AGENTS.md",
        "personal/gadget.md",  # not under the row's folder (throwaway)
        "throwaway/sub/deep.md",
        "throwaway/gadget.txt",
        "other/gadget.md",
    ],
)
def test_bad_paths_are_refused_with_a_reason(bad_path: str) -> None:
    r = ideas.IdeaRow.from_mapping({**row(1), "path": bad_path})
    reason = ideas.path_problem(r)
    assert reason is not None
    assert bad_path not in reason  # never echoes the input


@pytest.mark.parametrize("name", ["readme", "claude", "agents"])
def test_instruction_file_names_are_refused_by_name(name: str) -> None:
    r = ideas.IdeaRow.from_mapping({**row(1), "path": f"throwaway/{name}.md"})
    assert ideas.path_problem(r) == "spec file name is not allowed"


def test_good_path_passes() -> None:
    r = ideas.IdeaRow.from_mapping(row(7, "tea-counter", folder="portfolio"))
    assert ideas.path_problem(r) is None


def test_symlink_out_of_the_folder_is_refused(tmp_path: Path) -> None:
    folder = tmp_path / "ideas"
    outside = tmp_path / "secret.md"
    outside.write_text("not an idea", encoding="utf-8")
    write_folder(folder, [row(1, "linked")], {})
    (folder / "throwaway").mkdir()
    os.symlink(outside, folder / "throwaway" / "linked.md")
    snap = ideas.LocalIdeasSource(folder).snapshot(None, None)
    assert snap is not None
    with pytest.raises(ideas.PathRefused):
        snap.spec_text("throwaway/linked.md")


def test_symlinked_db_out_of_the_folder_is_a_poll_error(tmp_path: Path) -> None:
    folder = tmp_path / "ideas"
    folder.mkdir()
    write_folder(tmp_path / "elsewhere", [row(1)])
    os.symlink(tmp_path / "elsewhere" / "ideas.db", folder / "ideas.db")
    with pytest.raises(ideas.PollError):
        ideas.LocalIdeasSource(folder).snapshot(None, None)


@pytest.mark.parametrize("missing", ["id", "path", "status"])
def test_db_without_a_required_column_is_a_poll_error(tmp_path: Path, missing: str) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1)], {}, columns=tuple(c for c in COLUMNS if c != missing))
    snap = ideas.LocalIdeasSource(folder).snapshot(None, None)
    assert snap is not None
    with pytest.raises(ideas.PollError) as info:
        ideas.read_ideas_db(snap.db_bytes)
    assert missing in info.value.reason


def test_missing_optional_columns_read_as_null(tmp_path: Path) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1)], {}, columns=("id", "path", "status"))
    snap = ideas.LocalIdeasSource(folder).snapshot(None, None)
    assert snap is not None
    (r,) = ideas.read_ideas_db(snap.db_bytes)
    assert r.name is None and r.folder is None and r.title == "idea-001"


def test_not_a_database_is_a_poll_error() -> None:
    with pytest.raises(ideas.PollError):
        ideas.read_ideas_db(b"this is not sqlite at all" * 100)


def test_no_db_in_the_folder_is_a_poll_error(tmp_path: Path) -> None:
    (tmp_path / "ideas").mkdir()
    with pytest.raises(ideas.PollError):
        ideas.LocalIdeasSource(tmp_path / "ideas").snapshot(None, None)


def test_a_poll_with_a_broken_db_records_the_error(tmp_path: Path, record: object) -> None:
    """Through the service: the error is recorded, the poll does not raise."""
    from app_factory.config import IdeasSettings
    from app_factory.record import Record

    assert isinstance(record, Record)
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1)], {}, columns=("id", "name", "folder"))
    service = ideas.IdeasService(
        record, IdeasSettings(folder=folder), ideas.LocalIdeasSource(folder), hooks=None
    )
    status = service.poll()
    assert status["last_error"] is not None
    assert "path" in status["last_error"] or "status" in status["last_error"]
    assert status["baseline"] is None
