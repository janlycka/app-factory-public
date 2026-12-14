"""Invented features and bugs for the M7 P7/P8 tests (ADR-013 section 4): Idea to Repo's
`bugs` table, added to an `ideas.db` written by `ideas_fixtures`. Never Jan's real data."""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from ideas_fixtures import row, write_folder

BUG_COLUMNS = ("id", "idea_id", "title", "description", "reported_on", "status", "kind")


def bug(
    n: int,
    idea_id: str = "idea-002",
    *,
    title: str | None = None,
    description: str | None = "It does not count laps.",
    reported_on: str | None = "2026-12-05",
    status: str | None = "open",
    kind: str | None = "bug",
) -> dict[str, Any]:
    return {
        "id": n,
        "idea_id": idea_id,
        "title": title if title is not None else f"Request {n}",
        "description": description,
        "reported_on": reported_on,
        "status": status,
        "kind": kind,
    }


def write_bugs(
    folder: Path, bugs: Iterable[Mapping[str, Any]], *, columns: tuple[str, ...] = BUG_COLUMNS
) -> None:
    """Replace the `bugs` table of `folder/ideas.db` with `bugs`, only `columns` in it."""
    conn = sqlite3.connect(folder / "ideas.db")
    try:
        conn.execute("DROP TABLE IF EXISTS bugs")
        decl = ", ".join("id INTEGER PRIMARY KEY" if c == "id" else f"{c} TEXT" for c in columns)
        conn.execute(f"CREATE TABLE bugs ({decl})")
        for b in bugs:
            conn.execute(
                f"INSERT INTO bugs ({', '.join(columns)})"
                f" VALUES ({', '.join('?' for _ in columns)})",
                [b.get(c) for c in columns],
            )
        conn.commit()
    finally:
        conn.close()


def publish(
    folder: Path,
    bugs: Iterable[Mapping[str, Any]] | None,
    *,
    ideas: int = 2,
    columns: tuple[str, ...] = BUG_COLUMNS,
) -> None:
    """`ideas.db` with ideas 1..`ideas` and, unless `bugs` is None, a `bugs` table."""
    write_folder(folder, [row(n) for n in range(1, ideas + 1)])
    if bugs is not None:
        write_bugs(folder, bugs, columns=columns)


def requests_in(record_path: Path) -> list[dict[str, Any]]:
    """Every `requests_in` row, oldest first."""
    conn = sqlite3.connect(record_path)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM requests_in ORDER BY id")]
    finally:
        conn.close()


def fingerprint(folder: Path) -> dict[str, tuple[str, int]]:
    """Every file under the folder: its sha256 and modification time (ns)."""
    return {
        str(p.relative_to(folder)): (
            hashlib.sha256(p.read_bytes()).hexdigest(),
            p.stat().st_mtime_ns,
        )
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }
