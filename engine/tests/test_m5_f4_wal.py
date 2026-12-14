"""F4 (M5 review): `ideas.db` is opened `mode=ro&immutable=1` from its temporary copy, and a
WAL-mode db leaves no temporary files behind (`-wal` and `-shm` included)."""

import sqlite3
import tempfile
from pathlib import Path

import pytest

from app_factory import ideas


def _wal_db(tmp: Path) -> bytes:
    path = tmp / "src.db"
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE ideas (id TEXT, path TEXT, status TEXT)")
        conn.execute("INSERT INTO ideas VALUES ('idea-001', 'throwaway/a.md', 'pending')")
        conn.commit()
    finally:
        conn.close()
    data = path.read_bytes()
    assert data[18:20] == b"\x02\x02"  # WAL mode in the header
    return data


def test_a_wal_db_leaves_no_temporary_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = _wal_db(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    opened: list[str] = []
    real_connect = sqlite3.connect

    def spy(target: object, *args: object, **kwargs: object) -> sqlite3.Connection:
        opened.append(str(target))
        return real_connect(target, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(sqlite3, "connect", spy)
    rows = ideas.read_ideas_db(data)
    assert [r.id for r in rows] == ["idea-001"]
    assert opened and all("mode=ro" in o and "immutable=1" in o for o in opened)
    assert list(scratch.iterdir()) == []
