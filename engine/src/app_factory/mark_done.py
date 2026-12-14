"""Marking a delivered app's idea done in the ideas repo (ADR-033, M56).

The one write the engine makes to the ideas repository, and only after its own approval
(hard rule 1): one commit on `main` holding `ideas.db` with only the idea's `status` set to
`done` (and its `updated_on`), and `icons/<idea-id>.png` with the run's icon.

`publish_mark_done(...)` is the one entry point: an absolute wall-clock deadline over
every request, and one retry when `main` moved (a conflict: the retry reads `ideas.db`
again on top of the new head). `GitHubIdeasWriter` talks to GitHub's
git data API (the same steps as Idea to Repo's writes, `docs/ideas-db.md` there), through
`ideas.github_client`, which sends the token only to https://api.github.com (hard rule 9).
Tests pass a fake writer, or this writer over an `httpx.MockTransport`; no test writes to
GitHub.

What is written comes from the run's recorded intake (the `ideas_in` row's source and idea
id), never from idea, spec or builder text (hard rule 6); the commit message is fixed.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import os
import re
import secrets
import sqlite3
import tempfile
import time
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any, Protocol

import httpx

import app_factory.mark_done as _self
from app_factory import config, icons, ideas, models
from app_factory.config import Settings
from app_factory.errors import (
    MarkDoneRefusedError,
    ModelDeadlineError,
    NotApprovedError,
    RunNotFoundError,
)
from app_factory.record import Record, to_iso

TITLE = "Mark the idea done in the ideas repo"
"""The question's wording (the to-do's title)."""
SECONDS = 60.0
"""The wall-clock deadline of one `publish_mark_done` call, both attempts together."""
SETTLE_SECONDS = 10.0
"""Kept back from the ref update's own time: what is left to read `main` again when its
reply is lost or refused, and settle whether the commit landed."""
BRANCH = "main"
DB_PATH = "ideas.db"
ICON_MAX_BYTES = 4 * 1024 * 1024
"""A larger icon file is not sent (the icon stage keeps at most 4 MB)."""
DONE = "done"
IDEA_ID = re.compile(r"^idea-\d{1,9}$")
_SHA = re.compile(r"^[0-9a-f]{40}$")
_REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
"""As `ideas._REPO`: owner/name."""


def icon_path(idea_id: str) -> str:
    return f"icons/{idea_id}.png"


def message(idea_id: str, run_id: str) -> str:
    """The fixed commit message: the idea id and the run id, nothing from any text."""
    return f"{idea_id}: done\n\nFrom App Factory, run {run_id}."


class WriteFailed(Exception):
    """The write did not happen. `reason` is short and fixed (a step and a status or an
    exception's class name), never a response body or the token."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class WriteConflict(WriteFailed):
    """`main` moved between reading and the ref update (found by reading `main` again just
    before it, or after a refused or lost update): read again and retry."""

    def __init__(self) -> None:
        super().__init__("conflict: main moved")


class IdeasWriter(Protocol):
    def write(
        self,
        repo: str,
        idea_id: str,
        icon: bytes | None,
        message: str,
        day: str,
        deadline: float,
        *,
        path: str | None = None,
        on_commit: Callable[[str], None] | None = None,
    ) -> str | None:
        """One attempt: read `ideas.db` at the head of `main`, set the idea done (the row
        with this id, normalised, and the recorded spec `path`), commit it with the icon on
        top of that head. The new commit's sha; None when nothing changed (the idea already
        done, the same icon). `on_commit` gets the new commit before `main` is moved.
        `deadline` is `time.monotonic()` time. `WriteConflict` when `main` moved;
        `WriteFailed` for anything else."""
        ...


def publish_mark_done(
    writer: IdeasWriter,
    repo: str,
    idea_id: str,
    icon: bytes | None,
    message: str,
    day: str,
    *,
    seconds: float = SECONDS,
    path: str | None = None,
    on_commit: Callable[[str], None] | None = None,
) -> str | None:
    """The one entry point (ADR-033): at most two attempts within `seconds`, the second
    only after a conflict. Raises `WriteFailed` (a second conflict included)."""
    if not IDEA_ID.match(idea_id):
        raise WriteFailed("idea id is not idea-NNN")
    deadline = time.monotonic() + seconds
    for _ in range(2):
        try:
            return writer.write(
                repo, idea_id, icon, message, day, deadline, path=path, on_commit=on_commit
            )
        except WriteConflict:
            continue
    raise WriteFailed("conflict: main moved twice")


# --- ideas.db ---


def set_done(db_bytes: bytes, idea_id: str, day: str, path: str | None = None) -> bytes:
    """`db_bytes` with only the idea's row changed: `status` `done` and, when the column
    exists, `updated_on` `day`. The row is the one whose id, normalised (`idea-2` is
    `idea-002`, as the intake reads it), is `idea_id` and, when the table has a `path`
    column and `path` is given, whose spec path is the one recorded at intake; it is
    updated by the id it is stored under. An idea already `done` is left as it is: the
    same bytes come back, so nothing is committed. Done on a temporary copy with
    `trusted_schema=OFF`, the same step and time limits as the reads (`ideas.DB_OP_BUDGET`,
    `ideas.DB_SECONDS`), as `UPDATE OR ABORT` (a constraint's `ON CONFLICT REPLACE` could
    delete another row) and with the table's row count checked to be the same. Refused
    (`WriteFailed`): `ideas` not one plain table, any trigger in the file (an update would
    run it), no `status` column, not exactly one matching row, any other row touched."""
    fd, tmp = tempfile.mkstemp(prefix="factory-mark-done-", suffix=".db")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(db_bytes)
        conn = sqlite3.connect(tmp, isolation_level=None)
        try:
            _guard(conn)
            columns = _check(conn)
            by_path = path is not None and "path" in columns
            stored, current = _find(conn, idea_id, path if by_path else None)
            if current == DONE:
                return db_bytes  # already done: nothing to change, nothing to commit
            sets = "status = ?" + (", updated_on = ?" if "updated_on" in columns else "")
            values: tuple[object, ...] = (DONE, day) if "updated_on" in columns else (DONE,)
            where = "id = ?" + (" AND path = ?" if by_path else "")
            keys: tuple[object, ...] = (stored, path) if by_path else (stored,)
            conn.execute("BEGIN")
            total = _count(conn)
            changed = conn.execute(
                f"UPDATE OR ABORT ideas SET {sets} WHERE {where}", (*values, *keys)
            )
            if changed.rowcount != 1 or _count(conn) != total:
                conn.execute("ROLLBACK")
                raise WriteFailed("ideas.db: other rows changed")
            conn.execute("COMMIT")
        finally:
            conn.close()
        return Path(tmp).read_bytes()
    except sqlite3.OperationalError as exc:
        if "interrupted" in str(exc):
            raise WriteFailed("ideas.db: query too long") from None
        raise WriteFailed(f"ideas.db: {type(exc).__name__}") from None
    except sqlite3.DatabaseError as exc:
        raise WriteFailed(f"ideas.db: {type(exc).__name__}") from None
    finally:
        for leftover in (tmp, f"{tmp}-wal", f"{tmp}-shm", f"{tmp}-journal"):
            with contextlib.suppress(OSError):
                os.unlink(leftover)


def _count(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM ideas").fetchone()[0])


def _find(conn: sqlite3.Connection, idea_id: str, path: str | None) -> tuple[object, object]:
    """The one row for `idea_id` (normalised) and `path` (when given): its stored id and
    its status. `WriteFailed` unless exactly one row matches."""
    sql = "SELECT id, status" + (", path" if path is not None else "") + " FROM ideas"
    found = [
        r
        for r in conn.execute(sql).fetchall()
        if isinstance(r[0], str)
        and ideas.normalise_id(r[0]) == idea_id
        and (path is None or r[2] == path)
    ]
    if len(found) != 1:
        raise WriteFailed("ideas.db: idea not found")
    return found[0][0], found[0][1]


def _guard(conn: sqlite3.Connection) -> None:
    """As `ideas._guard`: a step budget, a wall-clock limit, `trusted_schema=OFF`."""
    steps = 0
    deadline = time.monotonic() + ideas.DB_SECONDS
    budget = ideas.DB_OP_BUDGET

    def progress() -> int:
        nonlocal steps
        steps += 1_000
        return int(steps > budget or time.monotonic() > deadline)

    conn.set_progress_handler(progress, 1_000)
    conn.execute("PRAGMA trusted_schema=OFF")


def _check(conn: sqlite3.Connection) -> set[str]:
    """The `ideas` table's columns, after the checks on the file."""
    kind = conn.execute(
        "SELECT type, sql FROM sqlite_master WHERE name = 'ideas' COLLATE NOCASE"
    ).fetchall()
    if len(kind) != 1 or kind[0][0] != "table" or _is_virtual(kind[0][1]):
        raise WriteFailed("ideas.db: ideas is not a table")
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'trigger' LIMIT 1").fetchall():
        raise WriteFailed("ideas.db: has triggers")
    columns = {r[1] for r in conn.execute("PRAGMA table_info(ideas)").fetchall()}
    if not {"id", "status"} <= columns:
        raise WriteFailed("ideas.db: missing column")
    return columns


def _is_virtual(sql: object) -> bool:
    return " ".join(str(sql or "").split()).upper().startswith("CREATE VIRTUAL")


# --- GitHub's git data API ---


class GitHubIdeasWriter:
    """One commit on `main` through the git data API: read the head, its tree and
    `ideas.db`; post the blobs, a tree on top of the head's, a commit; read `main` again
    and move it with `force: false` only when it is still the head that was read.

    `force: false` refuses only an update that is not a fast-forward: a `main` moved back
    to an ancestor of the head that was read would be moved forward again, bringing back
    the commits someone removed. Reading `main` again just before the update turns that
    into a conflict (retried on the head found) and leaves a window of one request.

    A refused (409, 422, 5xx) or lost reply to the update is settled by reading `main`
    again: the new commit there is success; another head is a conflict; the same head
    keeps the failure."""

    def __init__(
        self,
        token: str | None,
        *,
        base_url: str = ideas.GITHUB_API,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._token = token
        self._base_url = base_url
        self._transport = transport

    def write(
        self,
        repo: str,
        idea_id: str,
        icon: bytes | None,
        message: str,
        day: str,
        deadline: float,
        *,
        path: str | None = None,
        on_commit: Callable[[str], None] | None = None,
    ) -> str | None:
        if not _REPO.match(repo) or ".." in repo.split("/"):
            raise WriteFailed("repo is not owner/name")
        with ideas.github_client(self._base_url, self._token, self._transport) as client:
            call = _Calls(client, repo, deadline)
            head = call.head("ref")
            tree = _sha(call.json("GET", f"git/commits/{head}", "commit"), "tree", "commit")
            db = set_done(call.raw(DB_PATH, head, "ideas.db"), idea_id, day, path)
            entries = [_entry(DB_PATH, call.blob(db))]
            if icon is not None:
                entries.append(_entry(icon_path(idea_id), call.blob(icon)))
            body = {"base_tree": tree, "tree": entries}
            new_tree = _sha(call.json("POST", "git/trees", "tree", body), None, "tree")
            if new_tree == tree:
                return None  # already done, the same icon: nothing to commit
            body = {"message": message, "tree": new_tree, "parents": [head]}
            commit = _sha(call.json("POST", "git/commits", "new commit", body), None, "commit")
            if on_commit is not None:
                on_commit(commit)
            call.update_ref(head, commit)
            return commit


def _entry(path: str, sha: str) -> dict[str, str]:
    return {"path": path, "mode": "100644", "type": "blob", "sha": sha}


def _sha(body: dict[str, Any], key: str | None, what: str) -> str:
    """`body["sha"]`, or `body[key]["sha"]`; checked to be 40 hex digits."""
    try:
        value = body[key]["sha"] if key is not None else body["sha"]
    except (KeyError, TypeError):
        raise WriteFailed(f"{what}: no sha") from None
    if not isinstance(value, str) or not _SHA.match(value):
        raise WriteFailed(f"{what}: no sha")
    return value


class _Calls:
    """The requests of one attempt. Each runs under `models.call_with_deadline` with what
    is left of the deadline (an absolute bound: httpx's timeouts are per phase and per
    chunk, so a slow reply could outlast them), and with that as its httpx timeout too (at
    most `ideas.GITHUB_TIMEOUT`)."""

    def __init__(self, client: httpx.Client, repo: str, deadline: float) -> None:
        self._client = client
        self._prefix = f"/repos/{repo}"
        self._deadline = deadline

    def _bounded[T](self, what: str, fn: Callable[[float], T], reserve: float = 0.0) -> T:
        left = self._deadline - reserve - time.monotonic()
        if left <= 0:
            raise WriteFailed(f"{what}: deadline")
        try:
            return models.call_with_deadline(
                lambda: fn(min(ideas.GITHUB_TIMEOUT, left)), seconds=left, what=f"ideas {what}"
            )
        except (ModelDeadlineError, httpx.TimeoutException):
            raise WriteFailed(f"{what}: deadline") from None
        except httpx.HTTPError as exc:
            raise WriteFailed(f"{what}: {type(exc).__name__}") from None

    def _send(
        self,
        method: str,
        path: str,
        what: str,
        body: dict[str, Any] | None,
        reserve: float = 0.0,
    ) -> httpx.Response:
        def send(timeout: float) -> httpx.Response:
            return self._client.request(
                method,
                f"{self._prefix}/{path}",
                json=body,
                headers={"Accept": "application/vnd.github+json"},
                timeout=timeout,
            )

        return self._bounded(what, send, reserve)

    def json(
        self, method: str, path: str, what: str, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        return _json(self._send(method, path, what, body), what)

    def head(self, what: str) -> str:
        """The sha `main` points at now."""
        return _sha(self.json("GET", f"git/ref/heads/{BRANCH}", what), "object", what)

    def blob(self, data: bytes) -> str:
        body = {"content": base64.b64encode(data).decode("ascii"), "encoding": "base64"}
        return _sha(self.json("POST", "git/blobs", "blob", body), None, "blob")

    def raw(self, rel: str, ref: str, what: str) -> bytes:
        """The file at `ref`, streamed, at most `ideas.MAX_DB_BYTES`."""
        url = f"{self._prefix}/contents/{rel}"

        def read(timeout: float) -> bytes:
            with self._client.stream(
                "GET", url, headers={"Accept": ideas.RAW}, params={"ref": ref}, timeout=timeout
            ) as resp:
                if resp.status_code != 200:
                    raise WriteFailed(f"{what}: {resp.status_code}")
                body = bytearray()
                for chunk in resp.iter_bytes():
                    body.extend(chunk)
                    if len(body) > ideas.MAX_DB_BYTES:
                        raise WriteFailed(f"{what}: too large")
                return bytes(body)

        return self._bounded(what, read)

    def update_ref(self, head: str, commit: str) -> None:
        """Move `main` from `head` to `commit`, never forced. `main` is read again first:
        moved (on, or back) since `head` was read is a conflict, nothing sent. The update
        keeps `SETTLE_SECONDS` back for reading `main` after a refused or lost reply."""
        if self.head("ref check") != head:
            raise WriteConflict()
        if self._deadline - SETTLE_SECONDS - time.monotonic() <= 0:
            raise WriteFailed("ref update: deadline")  # not sent
        body = {"sha": commit, "force": False}
        try:
            resp = self._send(
                "PATCH", f"git/refs/heads/{BRANCH}", "ref update", body, SETTLE_SECONDS
            )
        except WriteFailed as exc:  # sent or not, its reply is unknown
            self._settle(head, commit, exc.reason)
            return
        if resp.status_code == 200:
            return
        if resp.status_code in (409, 422) or resp.status_code >= 500:
            self._settle(head, commit, f"ref update: {resp.status_code}")
            return
        raise WriteFailed(f"ref update: {resp.status_code}")

    def _settle(self, head: str, commit: str, reason: str) -> None:
        """After a refused or lost reply to the update: `main` at `commit` is success, at
        another sha a conflict, still at `head` the failure `reason`."""
        try:
            now = self.head("ref after")
        except WriteFailed:
            raise WriteFailed(f"{reason}, not confirmed") from None
        if now == commit:
            return
        if now != head:
            raise WriteConflict()
        raise WriteFailed(reason)


def _json(resp: httpx.Response, what: str) -> dict[str, Any]:
    if resp.status_code not in (200, 201):
        raise WriteFailed(f"{what}: {resp.status_code}")
    try:
        found = resp.json()
    except ValueError:
        raise WriteFailed(f"{what}: not JSON") from None
    if not isinstance(found, dict):
        raise WriteFailed(f"{what}: not JSON")
    return {str(k): v for k, v in found.items()}  # pyright: ignore[reportUnknownVariableType]


def writer_from_settings(
    settings: Settings, *, transport: httpx.BaseTransport | None = None
) -> IdeasWriter | None:
    """The writer for the configured ideas repo (`FACTORY_IDEAS_REPO`), with the token from
    the env file only; None without a GitHub ideas repo (a folder source is never
    written)."""
    if settings.ideas.repo is None:
        return None
    return GitHubIdeasWriter(config.github_token(settings.env_file), transport=transport)


# --- the question and the write, for the engine (`runner.Engine` calls these) ---

STALE_SECONDS = 3 * SECONDS
"""A `writing` row older than this was left by a process that died mid-write: the
question is open again."""
OFFERED = "offered"
"""The state shown for a run delivered before ADR-033 that was never asked (E5)."""

NOT_DELIVERED = "run is not delivered"
NOT_FROM_REPO = "run did not come from the configured ideas repo"
ANSWERED = "already answered"
WRITING = "a write is already going"
NO_WRITER = "no ideas repo writer"


def source_key(settings: Settings) -> str | None:
    """The configured ideas repo as `ideas_in.source` names it; None without one."""
    repo = settings.ideas.repo
    return f"github:{repo}" if repo is not None else None


def approval_ref(source: str, idea_id: str) -> str:
    """What a `mark_done` approval is given for, kept in the approval's `commit_sha`
    column: the recorded source and idea id."""
    return f"{source}#{idea_id}"


def require_approval(record: Record, run_id: str, ref: str) -> None:
    """Hard rule 1: nothing is written to the ideas repo without its own approval, given
    for this run's idea. Called through this module (`_self`), so the switch-off plugin
    `off_mark_done` can patch it."""
    if ref not in record.approval_commits(run_id, "mark_done", "approve"):
        raise NotApprovedError("mark done: no approval for this run's idea")


def _intake(engine: Any, run_id: str) -> dict[str, str] | None:
    """The run's recorded intake when it came from the configured ideas repo with an
    `idea-NNN` id; None otherwise."""
    key = source_key(engine.settings)
    found = engine.record.idea_of_run(run_id)
    if key is None or found is None or found["source"] != key:
        return None
    return found if IDEA_ID.match(found["idea_id"]) else None


def ask(engine: Any, run_id: str) -> None:
    """After delivery: open the question when the run came from the configured ideas
    repo (once per run)."""
    found = _intake(engine, run_id)
    if found is None:
        return
    if engine.record.ask_mark_done(run_id, found["source"], found["idea_id"]):
        engine.record.append_event(
            run_id, "mark_done", None, {"outcome": "asked", "idea_id": found["idea_id"]}
        )


def _stale_before(engine: Any) -> str:
    return to_iso(engine.clock() - timedelta(seconds=STALE_SECONDS))


def status(engine: Any, run_id: str) -> dict[str, Any]:
    """`GET /runs/{id}/mark-done`: `state` (`asked`, `writing`, `done`, `failed`,
    `declined`, `offered` for a run delivered before ADR-033, or null: not from the
    configured ideas repo), `idea_id`, `repo`, `error`, `commit`, `at`."""
    record: Record = engine.record
    summary = record.run(run_id)
    if summary is None:
        raise RunNotFoundError(f"run {run_id}")
    row = record.mark_done_row(run_id)
    if row is None:
        found = _intake(engine, run_id) if summary.status == "delivered" else None
        if found is None:
            return {
                "state": None,
                "idea_id": None,
                "repo": None,
                "error": None,
                "commit": None,
                "at": None,
            }
        return {
            "state": OFFERED,
            "idea_id": found["idea_id"],
            "repo": found["source"].removeprefix("github:"),
            "error": None,
            "commit": None,
            "at": None,
        }
    state = str(row["state"])
    if state == "writing" and str(row["updated_at"]) < _stale_before(engine):
        state, row["error"] = "failed", "interrupted"
    return {
        "state": state,
        "idea_id": row["idea_id"],
        "repo": str(row["source"]).removeprefix("github:"),
        "error": row["error"],
        "commit": row["commit_sha"],
        "at": row["updated_at"],
    }


def answer(engine: Any, run_id: str, decision: str, by: str) -> dict[str, Any]:
    """`POST /runs/{id}/mark-done`: `approve` writes, `decline` closes the question and
    writes nothing; the run stays delivered either way. A failed write leaves the question
    open. The decision, its approval and its event are recorded in the same transaction
    that claims the question, and the write starts only after it: a refused answer
    (`MarkDoneRefusedError`) leaves nothing recorded."""
    record: Record = engine.record
    summary = record.run(run_id)
    if summary is None:
        raise RunNotFoundError(f"run {run_id}")
    if summary.status != "delivered":
        raise MarkDoneRefusedError(NOT_DELIVERED)
    found = _intake(engine, run_id)
    if found is None:
        raise MarkDoneRefusedError(NOT_FROM_REPO)
    _refuse_if_answered(status(engine, run_id)["state"])
    if decision == "approve" and engine.ideas_writer is None:
        raise MarkDoneRefusedError(NO_WRITER)
    attempt = secrets.token_hex(8) if decision == "approve" else None
    claimed = record.claim_mark_done(
        run_id,
        found["source"],
        found["idea_id"],
        "writing" if decision == "approve" else "declined",
        stale_before=_stale_before(engine),
        by=by,
        attempt=attempt,
        decision=decision,
        ref=approval_ref(found["source"], found["idea_id"]),
    )
    if not claimed:
        _refuse_if_answered(status(engine, run_id)["state"])
        raise MarkDoneRefusedError(WRITING)
    if attempt is None:
        return status(engine, run_id)
    return _publish(engine, run_id, found, attempt)


def _refuse_if_answered(state: str | None) -> None:
    if state in ("done", "declined"):
        raise MarkDoneRefusedError(ANSWERED)
    if state == "writing":
        raise MarkDoneRefusedError(WRITING)


def write(engine: Any, run_id: str, *, by: str | None = None) -> dict[str, Any]:
    """The write itself, only with an approval for this run's idea (hard rule 1). The repo,
    idea id and spec path come from the run's recorded intake (hard rule 6), the icon from
    its artifacts. A failure is recorded (`failed`, with its reason) and the question stays
    open."""
    record: Record = engine.record
    found = _intake(engine, run_id)
    if found is None:
        raise MarkDoneRefusedError(NOT_FROM_REPO)
    _self.require_approval(record, run_id, approval_ref(found["source"], found["idea_id"]))
    if engine.ideas_writer is None:
        raise MarkDoneRefusedError(NO_WRITER)
    attempt = secrets.token_hex(8)
    claimed = record.claim_mark_done(
        run_id,
        found["source"],
        found["idea_id"],
        "writing",
        stale_before=_stale_before(engine),
        by=by,
        attempt=attempt,
    )
    if not claimed:
        raise MarkDoneRefusedError(WRITING)
    return _publish(engine, run_id, found, attempt)


def _publish(engine: Any, run_id: str, found: dict[str, str], attempt: str) -> dict[str, Any]:
    """Run the write of the claimed `attempt` and record its end, only while the question
    still belongs to that attempt (a write taken over as stale changes nothing)."""
    record: Record = engine.record
    source, idea_id = found["source"], found["idea_id"]
    try:
        _self.require_approval(record, run_id, approval_ref(source, idea_id))  # hard rule 1
    except NotApprovedError:
        _failed(record, run_id, attempt, "no approval")
        raise
    writer: IdeasWriter = engine.ideas_writer
    day = engine.clock().astimezone().date().isoformat()

    def candidate(commit: str) -> None:
        record.note_mark_done_commit(run_id, attempt, commit)

    try:
        commit = publish_mark_done(
            writer,
            source.removeprefix("github:"),
            idea_id,
            _icon(engine, run_id),
            message(idea_id, run_id),
            day,
            path=found.get("path"),
            on_commit=candidate,
        )
    except WriteFailed as exc:
        _failed(record, run_id, attempt, exc.reason)
    except Exception as exc:  # recorded and shown, never a crash of the route
        _failed(record, run_id, attempt, type(exc).__name__)
    else:
        if record.set_mark_done(
            run_id, "done", from_states=("writing",), commit=commit, attempt=attempt
        ):
            record.append_event(run_id, "mark_done", None, {"outcome": "done", "commit": commit})
    return status(engine, run_id)


def _failed(record: Record, run_id: str, attempt: str, reason: str) -> None:
    if record.set_mark_done(
        run_id, "failed", from_states=("writing",), error=reason, attempt=attempt
    ):
        record.append_event(run_id, "mark_done", None, {"outcome": "failed", "error": reason})


def _icon(engine: Any, run_id: str) -> bytes | None:
    """The app's newest drawn icon, over its runs newest first: read as the icon route
    reads it (`api.read_icon`: each part opened with `O_NOFOLLOW`, no hard link, at most
    `ICON_MAX_BYTES`), a PNG the icon stage would take (`icons.png_problem`), and the very
    bytes the icon stage recorded (`icon.json`'s `sha256`, `drawn`). None without one."""
    from app_factory import api  # api imports dashboard, which imports this module

    record: Record = engine.record
    artifacts: Path = engine.settings.artifacts_dir
    app_id = record.app_of(run_id)
    run_ids = [r.run_id for r in record.app_runs(app_id)] if app_id else [run_id]
    for candidate in run_ids:
        data = api.read_icon(artifacts, candidate)
        if data is None or len(data) > ICON_MAX_BYTES or icons.png_problem(data) is not None:
            continue
        entry = icons.entry_of(artifacts / candidate / "icon") or {}
        if entry.get("drawn") is True and entry.get("sha256") == hashlib.sha256(data).hexdigest():
            return data
    return None


def items(engine: Any, app_id: str | None = None, *, offers: bool = False) -> list[dict[str, Any]]:
    """The open questions as outstanding items (`mark_done:<run_id>`), of one app or all.
    `offers` (the app page only, E5): also each delivered run from the ideas repo that was
    never asked."""
    key = source_key(engine.settings)
    if key is None:
        return []
    record: Record = engine.record
    out = [
        {
            "run_id": str(r["run_id"]),
            "app_id": r["app_id"],
            "title": r["title"],
            "idea_id": r["idea_id"],
            "since": str(r["updated_at"]),
        }
        for r in record.mark_done_open(key, app_id, _stale_before(engine))
    ]
    if offers and app_id is not None:
        title = record.app_titles().get(app_id)
        out += [
            {
                "run_id": str(r["run_id"]),
                "app_id": app_id,
                "title": title,
                "idea_id": r["idea_id"],
                "since": str(r["updated_at"]),
            }
            for r in record.mark_done_offers(key, app_id)
            if IDEA_ID.match(str(r["idea_id"]))
        ]
    return out
