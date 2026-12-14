"""Invented ideas for the M5 tests (ADR-007): an `ideas.db` with Idea to Repo's `ideas` table
and spec files in its shape. Never Jan's real ideas; GitHub is an `httpx.MockTransport`."""

from __future__ import annotations

import sqlite3
import tempfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import httpx

COLUMNS = (
    "id",
    "name",
    "display_name",
    "slug",
    "folder",
    "path",
    "summary",
    "status",
    "logged_on",
)
REPO = "someone/ideas-fixture"
TOKEN = "ghp-test-token-never-sent-elsewhere-123"


def row(
    n: int | str,
    slug: str | None = None,
    *,
    folder: str = "throwaway",
    status: str = "pending",
    path: str | None = None,
    name: str | None = None,
) -> dict[str, str | None]:
    idea_id = n if isinstance(n, str) else f"idea-{n:03d}"
    slug = slug or f"gadget-{idea_id.split('-')[-1]}"
    return {
        "id": idea_id,
        "name": name or f"Gadget {idea_id}",
        "display_name": None,
        "slug": slug,
        "folder": folder,
        "path": path if path is not None else f"{folder}/{slug}.md",
        "summary": "An invented test idea.",
        "status": status,
        "logged_on": "2026-12-01",
    }


def spec(title: str, words: str = "a small page that counts cups of tea") -> str:
    return (
        f"# {title}\n\n> An invented idea for a test.\n\n- **Ledger id:** idea-000\n\n"
        f"## Summary\n\nHe wants {words}.\n\n## His words\n\n> {words}\n"
    )


def db_bytes(
    rows: Iterable[Mapping[str, str | None]], *, columns: tuple[str, ...] = COLUMNS
) -> bytes:
    """An `ideas.db` holding `rows`, with only `columns` in its table."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "ideas.db"
        conn = sqlite3.connect(path)
        try:
            conn.execute(f"CREATE TABLE ideas ({', '.join(c + ' TEXT' for c in columns)})")
            for r in rows:
                values = [r.get(c) for c in columns]
                conn.execute(
                    f"INSERT INTO ideas VALUES ({', '.join('?' for _ in columns)})", values
                )
            conn.commit()
        finally:
            conn.close()
        return path.read_bytes()


def write_folder(
    folder: Path,
    rows: list[dict[str, str | None]],
    specs: Mapping[str, str] | None = None,
    *,
    columns: tuple[str, ...] = COLUMNS,
) -> None:
    """Write `ideas.db` and a spec for every row (or only `specs`, path -> text)."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "ideas.db").write_bytes(db_bytes(rows, columns=columns))
    if specs is None:
        specs = {str(r["path"]): spec(str(r["name"])) for r in rows if r.get("path")}
    for rel, text in specs.items():
        target = folder / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")


@dataclass
class FakeGitHub:
    """A fake GitHub contents API for `REPO`: a commit per `commit(...)`, served at
    `/repos/<REPO>/commits/main` with an ETag, and files read at `?ref=<sha>`."""

    commits: list[tuple[str, dict[str, bytes]]] = field(default_factory=list)
    requests: list[httpx.Request] = field(default_factory=list)
    override: Callable[[httpx.Request], httpx.Response | None] | None = None

    def commit(
        self, rows: list[dict[str, str | None]], specs: Mapping[str, str] | None = None
    ) -> str:
        files: dict[str, bytes] = {"ideas.db": db_bytes(rows)}
        if specs is None:
            specs = {str(r["path"]): spec(str(r["name"])) for r in rows if r.get("path")}
        for rel, text in specs.items():
            files[rel] = text.encode()
        sha = f"{len(self.commits) + 1:040x}"
        self.commits.append((sha, files))
        return sha

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.override is not None:
            answer = self.override(request)
            if answer is not None:
                return answer
        head_sha, _ = self.commits[-1]
        prefix = f"/repos/{REPO}"
        path = request.url.path
        if path == f"{prefix}/commits/main":
            etag = f'"etag-{head_sha}"'
            if request.headers.get("if-none-match") == etag:
                return httpx.Response(304, headers={"etag": etag})
            return httpx.Response(200, json={"sha": head_sha}, headers={"etag": etag})
        if path.startswith(f"{prefix}/contents/"):
            rel = path[len(f"{prefix}/contents/") :]
            ref = request.url.params.get("ref")
            files = dict(self.commits).get(ref or "")
            if files is None:
                return httpx.Response(422, json={"message": "no ref"})
            if rel not in files:
                return httpx.Response(404, json={"message": "Not Found"})
            return httpx.Response(200, content=files[rel])
        return httpx.Response(404, json={"message": "Not Found"})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)
