"""Ideas from the phone (ADR-007): sources, reading `ideas.db`, path rules, pulling and
starting runs.

Idea to Repo commits a row to `ideas.db` and a spec file `<folder>/<slug>.md` to the ideas
repository. The engine only reads: from GitHub (`GitHubIdeasSource`, GET only, token sent
only to `https://api.github.com`) or from a folder (`LocalIdeasSource`). `ideas.db` is
opened from a temporary copy with `mode=ro&immutable=1`, never from the source path.

`IdeasService.poll()` takes the source's lease, reads a snapshot, fixes the baseline on the
first poll (pulling nothing) and then writes one `ideas_in` row per new `idea-NNN` above it.
A person starts a run (`start`), or auto-start does, up to a daily cap. The same snapshot's
`bugs` table brings features and fixes for apps (ADR-013 section 4) into `requests_in`;
auto-start also starts those on idle apps, under the same daily cap. A run row with no
checkpoint and no live owner is started from its first input (`recover`).

The host guard `require_github_host` is called through this module at call time
(`_self.require_github_host`), so the switch-off plugin `off_rule9_github_host` can patch it.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import secrets
import sqlite3
import tempfile
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Protocol

import httpx

import app_factory.ideas as _self
from app_factory import config, stage_models
from app_factory.config import IdeasSettings, Settings
from app_factory.errors import (
    DailyCapReachedError,
    HostNotAllowedError,
    IdeaNotFoundError,
    IdeaNotStartableError,
    IdeasOffError,
    PollBusyError,
    SettingsError,
)
from app_factory.record import IDEAS_RUN_ID, Record, to_iso, utc_now

Clock = Callable[[], datetime]

GITHUB_API = "https://api.github.com"
"""The only host the GitHub token is sent to (hard rule 9)."""
GITHUB_TIMEOUT = 20.0
RAW = "application/vnd.github.raw"
MAX_IDEA_CHARS = 20_000
"""The idea text passed to intake: the spec file, cut to this many characters."""
MISS_LIMIT = 3
"""A spec file missing on this many polls skips its idea."""
LEASE_SECONDS = 300.0
"""How long a poll's lease lasts; a poll that dies frees it after this."""
LIST_LIMIT = 50
MAX_DB_BYTES = 20 * 1024 * 1024
"""`ideas.db` above this size is a failed poll (GitHub body streamed, folder file stat'ed)."""
MAX_SPEC_BYTES = 1024 * 1024
"""A spec file above this size skips its idea."""
MAX_ROWS = 100_000
"""Rows read from the `ideas` table at most."""
DB_OP_BUDGET = 50_000_000
"""SQLite virtual-machine steps one read of `ideas.db` may take before it is stopped."""
DB_SECONDS = 10.0
"""Wall-clock time one read of `ideas.db` may take before it is stopped."""
_PROGRESS_STEP = 1_000
TITLE_CHARS = 200

IDEA_ID = re.compile(r"^idea-(\d{1,9})$")
SPEC_PATH = re.compile(r"^(personal|portfolio|throwaway)/[a-z0-9-]+\.md$")
REFUSED_NAMES = frozenset({"readme.md", "claude.md", "agents.md"})
_REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_SHA = re.compile(r"^[0-9a-f]{40}$")
REQUIRED_COLUMNS = ("id", "path", "status")
OPTIONAL_COLUMNS = ("name", "display_name", "folder", "logged_on")


class _Missing:
    def __repr__(self) -> str:
        return "MISSING"


MISSING = _Missing()
"""A spec file that is not there (a 404)."""


class PollError(Exception):
    """A failed poll: an HTTP status (None: no answer) and a short reason, never a body or
    the token. `retry_at`: do not poll again before this time (a rate limit)."""

    def __init__(self, status: int | None, reason: str, retry_at: datetime | None = None):
        super().__init__(f"{status} {reason}" if status is not None else reason)
        self.status = status
        self.reason = reason
        self.retry_at = retry_at


class SpecSkipped(Exception):
    """A spec file that is not read: its idea is skipped with `reason`."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class LeaseLost(PollError):
    """Another poll took the source's lease while this one was reading: stop."""

    def __init__(self) -> None:
        super().__init__(None, "poll lease lost")


class PathRefused(SpecSkipped):
    """A spec path that resolves outside the source's folder."""


SPEC_TOO_LARGE = "spec file is too large"


class _TooLarge(Exception):
    """A file above its byte cap (turned into a `PollError` or a `SpecSkipped`)."""


# --- ideas.db ---


def normalise_id(idea_id: str) -> str:
    """`idea-1`, `idea-001` and `idea-0001` are one idea: `idea-{n:03d}`. Other ids as
    they are."""
    match = IDEA_ID.match(idea_id)
    return f"idea-{int(match.group(1)):03d}" if match else idea_id


@dataclass(frozen=True)
class IdeaRow:
    id: str
    path: str | None
    status: str | None
    name: str | None = None
    display_name: str | None = None
    folder: str | None = None
    logged_on: str | None = None

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> IdeaRow:
        def text(name: str) -> str | None:
            value = values.get(name)
            return None if value is None else str(value)

        return cls(
            id=normalise_id(str(values.get("id") or "")),
            path=text("path"),
            status=text("status"),
            name=text("name"),
            display_name=text("display_name"),
            folder=text("folder"),
            logged_on=text("logged_on"),
        )

    @property
    def number(self) -> int | None:
        match = IDEA_ID.match(self.id)
        return int(match.group(1)) if match else None

    @property
    def title(self) -> str:
        raw = self.display_name or self.name or self.id
        one_line = " ".join("".join(c if c.isprintable() else " " for c in raw).split())
        return one_line[:TITLE_CHARS] or self.id


def read_ideas_db(db_bytes: bytes) -> list[IdeaRow]:
    """The `ideas` table's rows (at most `MAX_ROWS`), read from a temporary copy opened with
    `mode=ro&immutable=1` (no `-wal`/`-shm` files) and `trusted_schema=OFF`. `ideas` must be
    a plain table; a query past `DB_OP_BUDGET` steps or `DB_SECONDS` is stopped. Each of
    these, a missing `id`, `path` or `status` column, or bytes that are not a database, is a
    `PollError`."""
    return _read_copy(db_bytes, _read_rows)


def _read_copy[T](db_bytes: bytes, read: Callable[[sqlite3.Connection], T]) -> T:
    """`read` over a temporary copy of `db_bytes` (see `read_ideas_db`)."""
    fd, tmp = tempfile.mkstemp(prefix="factory-ideas-", suffix=".db")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(db_bytes)
        conn = sqlite3.connect(f"{Path(tmp).as_uri()}?mode=ro&immutable=1", uri=True)
        try:
            return read(conn)
        finally:
            conn.close()
    except sqlite3.OperationalError as exc:
        if "interrupted" in str(exc):
            raise PollError(None, "ideas.db: query too long") from None
        raise PollError(None, f"ideas.db: {type(exc).__name__}") from None
    except sqlite3.DatabaseError as exc:
        raise PollError(None, f"ideas.db: {type(exc).__name__}") from None
    finally:
        for leftover in (tmp, f"{tmp}-wal", f"{tmp}-shm", f"{tmp}-journal"):
            with contextlib.suppress(OSError):
                os.unlink(leftover)


def _guard(conn: sqlite3.Connection) -> None:
    """The operation budget, the wall-clock limit and `trusted_schema=OFF` on `conn`."""
    steps = 0
    deadline = time.monotonic() + DB_SECONDS
    budget = _self.DB_OP_BUDGET

    def progress() -> int:
        nonlocal steps
        steps += _PROGRESS_STEP
        return int(steps > budget or time.monotonic() > deadline)

    conn.set_progress_handler(progress, _PROGRESS_STEP)
    conn.execute("PRAGMA trusted_schema=OFF")


def _read_rows(conn: sqlite3.Connection) -> list[IdeaRow]:
    _guard(conn)
    kind = conn.execute(
        "SELECT type, sql FROM sqlite_master WHERE name = 'ideas' COLLATE NOCASE"
    ).fetchall()
    if not kind:
        raise PollError(None, "ideas.db: no ideas table")
    if len(kind) != 1 or kind[0][0] != "table" or _is_virtual(kind[0][1]):
        raise PollError(None, "ideas.db: ideas is not a table")
    columns = {r[1] for r in conn.execute("PRAGMA table_info(ideas)").fetchall()}
    missing = [c for c in REQUIRED_COLUMNS if c not in columns]
    if missing:
        raise PollError(None, f"ideas.db: missing column {', '.join(missing)}")
    chosen = [c for c in (*REQUIRED_COLUMNS, *OPTIONAL_COLUMNS) if c in columns]
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        f"SELECT {', '.join(chosen)} FROM ideas LIMIT ?", (int(_self.MAX_ROWS),)
    ).fetchall()
    return [IdeaRow.from_mapping(dict(r)) for r in rows]


def _is_virtual(sql: object) -> bool:
    return " ".join(str(sql or "").split()).upper().startswith("CREATE VIRTUAL")


# --- the bugs table: features and fixes from the phone (ADR-013 section 4) ---

BUG_REQUIRED = ("id", "idea_id", "title", "status")
BUG_OPTIONAL = ("description", "reported_on", "kind")
BUG_STATUSES = frozenset({"open", "synced"})
BUG_KINDS = {"bug": "fix", "feature": "feature"}
"""A taken row's `bugs.kind` and the follow-up kind it becomes."""
REQUEST_CHARS = 4000
"""A request's text (title, a blank line, description) is cut to this many characters."""


@dataclass(frozen=True)
class BugRow:
    """One `bugs` row: `idea_id` normalised, `kind` `bug` when the column is missing or
    null, `description` empty and `reported_on` None when missing."""

    id: int
    idea_id: str
    title: str
    status: str | None
    kind: str
    description: str = ""
    reported_on: str | None = None

    @property
    def request_kind(self) -> str | None:
        """`fix` for a bug, `feature` for a feature, None for any other kind."""
        return BUG_KINDS.get(self.kind)

    @property
    def text(self) -> str:
        """Title, a blank line, description; cut to `REQUEST_CHARS` as a whole."""
        whole = f"{self.title}\n\n{self.description}" if self.description else self.title
        return whole[:REQUEST_CHARS]

    @property
    def short_title(self) -> str:
        """The title on one line, cut to `TITLE_CHARS`."""
        one_line = " ".join("".join(c if c.isprintable() else " " for c in self.title).split())
        return one_line[:TITLE_CHARS]


def _bug_id(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def read_bugs_db(db_bytes: bytes) -> list[BugRow] | None:
    """The `bugs` table's rows (the newest `MAX_ROWS` by id), read like `read_ideas_db`
    from the same snapshot's bytes. None, with no error, when there is no plain `bugs`
    table or one of its `id`, `idea_id`, `title`, `status` columns is missing. Rows whose
    id is not a whole number are left out."""
    try:
        return _read_copy(db_bytes, _read_bugs)
    except sqlite3.OperationalError as exc:
        if "interrupted" in str(exc):
            raise PollError(None, "ideas.db: query too long") from None
        raise PollError(None, f"ideas.db: {type(exc).__name__}") from None
    except sqlite3.DatabaseError as exc:
        raise PollError(None, f"ideas.db: {type(exc).__name__}") from None


def _read_bugs(conn: sqlite3.Connection) -> list[BugRow] | None:
    _guard(conn)
    kind = conn.execute(
        "SELECT type, sql FROM sqlite_master WHERE name = 'bugs' COLLATE NOCASE"
    ).fetchall()
    if len(kind) != 1 or kind[0][0] != "table" or _is_virtual(kind[0][1]):
        return None
    columns = {r[1] for r in conn.execute("PRAGMA table_info(bugs)").fetchall()}
    if any(c not in columns for c in BUG_REQUIRED):
        return None
    chosen = [c for c in (*BUG_REQUIRED, *BUG_OPTIONAL) if c in columns]
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        f"SELECT {', '.join(chosen)} FROM bugs ORDER BY id DESC LIMIT ?",
        (int(_self.MAX_ROWS),),
    ).fetchall()
    out: list[BugRow] = []
    for r in rows:
        values = {k: None if v is None else str(v) for k, v in dict(r).items() if k != "id"}
        number = _bug_id(r["id"])
        if number is None:
            continue
        out.append(
            BugRow(
                id=number,
                idea_id=normalise_id(values.get("idea_id") or ""),
                title=values.get("title") or "",
                status=values.get("status"),
                kind=values.get("kind") or "bug",
                description=values.get("description") or "",
                reported_on=values.get("reported_on"),
            )
        )
    return out


def path_problem(row: IdeaRow) -> str | None:
    """Why the row's spec path is refused (hard rule 6), or None. Never echoes the path."""
    path = row.path or ""
    name = path.rsplit("/", 1)[-1].casefold()
    if name in REFUSED_NAMES:
        return "spec file name is not allowed"
    if not SPEC_PATH.match(path):
        return "spec path is not allowed"
    if not row.folder or not path.startswith(f"{row.folder}/"):
        return "spec path is not in the idea's folder"
    return None


# --- sources ---


@dataclass
class Snapshot:
    """One state of the source: a change marker, the ETag (GitHub), `ideas.db`'s bytes, and
    `spec_text(path)`: the file's text, `MISSING`, or `PollError`/`SpecSkipped`."""

    marker: str
    etag: str | None
    db_bytes: bytes
    reader: Callable[[str], str | _Missing]

    def spec_text(self, path: str) -> str | _Missing:
        return self.reader(path)


class IdeasSource(Protocol):
    key: str
    """The record's key for this source: `github:owner/name` or `folder:<path>`."""
    label: str
    """What `GET /ideas` shows: `github:owner/name` or `folder`."""

    def snapshot(self, marker: str | None, etag: str | None) -> Snapshot | None:
        """None when nothing changed since `marker`/`etag`; `PollError` on failure."""
        ...


class LocalIdeasSource:
    """A folder holding `ideas.db` and the spec files (a local clone, or a fixture). Paths
    are resolved inside the folder, symlinks included. The marker is the db's sha256."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder.expanduser().absolute()
        self.key = f"folder:{self.folder}"
        self.label = "folder"

    def _inside(self, rel: str) -> Path:
        root = self.folder.resolve()
        target = (root / rel).resolve()
        if not target.is_relative_to(root) or target == root:
            raise PathRefused("spec path is outside the folder")
        return target

    def snapshot(self, marker: str | None, etag: str | None) -> Snapshot | None:
        try:
            db = self._inside("ideas.db")
        except PathRefused:
            raise PollError(None, "ideas.db is outside the folder") from None
        try:
            data = _read_capped(db, MAX_DB_BYTES)
        except FileNotFoundError:
            raise PollError(None, "ideas.db not found") from None
        except _TooLarge:
            raise PollError(None, "ideas.db: too large") from None
        except OSError as exc:
            raise PollError(None, f"ideas.db: {type(exc).__name__}") from None
        digest = hashlib.sha256(data).hexdigest()
        if marker is not None and digest == marker:
            return None
        return Snapshot(digest, None, data, self._spec)

    def _spec(self, rel: str) -> str | _Missing:
        target = self._inside(rel)
        try:
            data = _read_capped(target, MAX_SPEC_BYTES)
        except FileNotFoundError:
            return MISSING
        except _TooLarge:
            raise SpecSkipped(SPEC_TOO_LARGE) from None
        except OSError as exc:
            raise PollError(None, f"spec file: {type(exc).__name__}") from None
        return data.decode("utf-8", errors="replace")


def _read_capped(path: Path, cap: int) -> bytes:
    """The file's bytes; `_TooLarge` above `cap` (never reads more than `cap + 1`)."""
    with path.open("rb") as f:
        data = f.read(cap + 1)
    if len(data) > cap:
        raise _TooLarge()
    return data


def require_github_host(base_url: str) -> None:
    """Hard rule 9: the GitHub token goes only to `https://api.github.com`."""
    if base_url != GITHUB_API:
        raise HostNotAllowedError("the GitHub token is sent only to https://api.github.com")


def github_client(
    base_url: str, token: str | None, transport: httpx.BaseTransport | None
) -> httpx.Client:
    """The one place that builds a client carrying the token: host checked first (through
    this module), no redirects, no proxy or netrc from the environment, 20 s timeout."""
    _self.require_github_host(base_url)
    headers = {"User-Agent": "app-factory-engine", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return httpx.Client(
        base_url=base_url,
        headers=headers,
        follow_redirects=False,
        trust_env=False,
        timeout=GITHUB_TIMEOUT,
        transport=transport,
    )


class GitHubIdeasSource:
    """`ideas.db` and spec files from `main` of `repo` on GitHub, read at one commit sha per
    poll. GET only."""

    def __init__(
        self,
        repo: str,
        token: str | None,
        *,
        base_url: str = GITHUB_API,
        transport: httpx.BaseTransport | None = None,
        clock: Clock = utc_now,
    ) -> None:
        if not _REPO.match(repo) or ".." in repo.split("/"):
            raise ValueError("FACTORY_IDEAS_REPO: not owner/name")
        self.repo = repo
        self.key = f"github:{repo}"
        self.label = self.key
        self._token = token
        self._base_url = base_url
        self._transport = transport
        self._clock = clock

    def _get(
        self, client: httpx.Client, path: str, what: str, headers: dict[str, str], **params: str
    ) -> httpx.Response:
        try:
            resp = client.get(f"/repos/{self.repo}/{path}", headers=headers, params=params)
        except httpx.HTTPError as exc:
            raise PollError(None, f"{what}: {type(exc).__name__}") from None
        self._rate_limited(resp, what)
        return resp

    def _rate_limited(self, resp: httpx.Response, what: str) -> None:
        if resp.status_code in (403, 429):
            retry_at = self._retry_at(resp)
            if retry_at is not None or resp.status_code == 429:
                raise PollError(resp.status_code, f"{what}: rate limited", retry_at)

    def _retry_at(self, resp: httpx.Response) -> datetime | None:
        after = resp.headers.get("retry-after", "").strip()
        if after.isdigit():
            return self._clock() + timedelta(seconds=int(after))
        if after:
            with contextlib.suppress(TypeError, ValueError):
                return parsedate_to_datetime(after).astimezone(UTC)
        reset = resp.headers.get("x-ratelimit-reset", "").strip()
        if reset.isdigit() and resp.headers.get("x-ratelimit-remaining", "") == "0":
            return datetime.fromtimestamp(int(reset), UTC)
        return None

    def snapshot(self, marker: str | None, etag: str | None) -> Snapshot | None:
        client = _self.github_client(self._base_url, self._token, self._transport)
        try:
            headers = {"Accept": "application/vnd.github+json"}
            if etag:
                headers["If-None-Match"] = etag
            resp = self._get(client, "commits/main", "commit", headers)
            if resp.status_code == 304:
                return None
            if resp.status_code != 200:
                raise PollError(resp.status_code, "commit: not read")
            try:
                sha = str(resp.json()["sha"])
            except (ValueError, KeyError, TypeError):
                raise PollError(resp.status_code, "commit: no sha") from None
            if not _SHA.match(sha):
                raise PollError(resp.status_code, "commit: no sha")
            new_etag = resp.headers.get("etag")
            try:
                db = self._raw(client, "ideas.db", sha, "ideas.db", MAX_DB_BYTES)
            except _TooLarge:
                raise PollError(200, "ideas.db: too large") from None
            if db is MISSING:
                raise PollError(404, "ideas.db not found")
            assert isinstance(db, bytes)
        finally:
            client.close()

        def spec(rel: str) -> str | _Missing:
            if not SPEC_PATH.match(rel):
                raise PathRefused("spec path is not allowed")
            with _self.github_client(self._base_url, self._token, self._transport) as c:
                try:
                    raw = self._raw(c, rel, sha, "spec file", MAX_SPEC_BYTES)
                except _TooLarge:
                    raise SpecSkipped(SPEC_TOO_LARGE) from None
            return raw if isinstance(raw, _Missing) else raw.decode("utf-8", errors="replace")

        return Snapshot(sha, new_etag, db, spec)

    def _raw(
        self, client: httpx.Client, rel: str, sha: str, what: str, cap: int
    ) -> bytes | _Missing:
        """The file at `sha`, streamed: `_TooLarge` as soon as it passes `cap` bytes."""
        url = f"/repos/{self.repo}/contents/{rel}"
        try:
            with client.stream("GET", url, headers={"Accept": RAW}, params={"ref": sha}) as resp:
                self._rate_limited(resp, what)
                if resp.status_code == 404:
                    return MISSING
                if resp.status_code != 200:
                    raise PollError(resp.status_code, f"{what}: not read")
                length = resp.headers.get("content-length", "").strip()
                if length.isdigit() and int(length) > cap:
                    raise _TooLarge()
                body = bytearray()
                for chunk in resp.iter_bytes():
                    body.extend(chunk)
                    if len(body) > cap:
                        raise _TooLarge()
                return bytes(body)
        except httpx.HTTPError as exc:
            raise PollError(None, f"{what}: {type(exc).__name__}") from None


def source_from_settings(
    settings: Settings, *, transport: httpx.BaseTransport | None = None
) -> IdeasSource | None:
    """The configured source, or None (intake from the phone is off)."""
    ideas = settings.ideas
    if ideas.repo is not None:
        token = config.github_token(settings.env_file)
        return GitHubIdeasSource(ideas.repo, token, transport=transport)
    if ideas.folder is not None:
        return LocalIdeasSource(ideas.folder)
    return None


# --- pulling and starting ---


class EngineHooks(Protocol):
    """What the service needs from the engine (`runner.Engine` implements it)."""

    def start_idea_run(
        self,
        source: str,
        idea_id: str,
        path: str,
        *,
        by: str,
        at: datetime,
        background: bool,
        daily_cap: tuple[int, datetime] | None = None,
    ) -> str | None:
        """Write the run row and the idea's run id in one transaction, then start the run.
        None when the idea is not pulled or already has a run; `DailyCapReachedError` when
        `daily_cap` (limit, start of the day) is reached, counted in that transaction."""
        ...

    def recover_idea_run(self, run_id: str) -> bool:
        """Start a run that has no checkpoint and no live owner from its first input."""
        ...

    def start_request_run(
        self, request_id: int, *, at: datetime, daily_cap: tuple[int, datetime] | None = None
    ) -> str | None:
        """Auto-start a waiting request as a follow-up of its app (ADR-013 section 4),
        `started_by` `auto`. None when it is refused (its app is busy or not delivered, the
        request already started); `DailyCapReachedError` when `daily_cap` is reached,
        counted with the ideas in the transaction that creates the run."""
        ...


def _format_id(number: int | None) -> str | None:
    return None if number is None else f"idea-{number:03d}"


class IdeasService:
    """Polls one source into the record, lists ideas and starts their runs (ADR-007
    sections 3, 4). `hooks` None: pulls only (tests of the pull logic)."""

    def __init__(
        self,
        record: Record,
        settings: IdeasSettings,
        source: IdeasSource | None,
        hooks: EngineHooks | None,
        *,
        clock: Clock = utc_now,
        stage_models_path: Path | None = None,
    ) -> None:
        """`stage_models_path`: the stage tiers file (ADR-018 section 3.2); when set, an
        auto-start with a bad file starts nothing (`autostart_refused`, once per file)."""
        self.record = record
        self.settings = settings
        self.source = source
        self.hooks = hooks
        self._clock = clock
        self.stage_models_path = stage_models_path

    @property
    def enabled(self) -> bool:
        return self.source is not None

    @property
    def poll_seconds(self) -> float:
        return self.settings.poll_seconds

    # --- reading ---

    def status(self) -> dict[str, Any]:
        """`GET /ideas` (ADR-007 section 4)."""
        body: dict[str, Any] = {
            "enabled": self.enabled,
            "autostart": self.enabled and self.settings.autostart,
            "source": None,
            "last_poll_at": None,
            "last_error": None,
            "baseline": None,
            "ideas": [],
        }
        if self.source is None:
            return body
        body["source"] = self.source.label
        row = self.record.idea_source(self.source.key)
        if row is not None:
            body["last_poll_at"] = row["last_poll_at"]
            body["last_error"] = row["last_error"]
            body["baseline"] = _format_id(row["baseline"])
        body["ideas"] = [
            {
                "idea_id": i["idea_id"],
                "title": i["title"],
                "state": i["state"],
                "run_id": i["run_id"],
                "skipped_reason": i["skipped_reason"],
                "received_at": i["received_at"],
            }
            for i in self.record.ideas_in(self.source.key, LIST_LIMIT)
        ]
        return body

    # --- polling ---

    def poll(self) -> dict[str, Any]:
        """One poll under the source's lease; `PollBusyError` when another poll holds it,
        `IdeasOffError` without a source. A failed poll is recorded (`last_error`), never
        raised. Then recovers runs with no checkpoint and auto-starts, and returns
        `status()`."""
        if self.source is None:
            raise IdeasOffError("ideas from the phone are off")
        key = self.source.key
        owner = f"{os.getpid()}:{secrets.token_hex(6)}"
        now = utc_now()  # the lease is compared across processes: real time
        if not self.record.take_poll_lease(key, owner, now, now + timedelta(seconds=LEASE_SECONDS)):
            raise PollBusyError("another poll is running")
        try:
            if self._poll_once(self.source, owner):
                self.recover()
                self._autostart()
        finally:
            # only our own lease is released: a lease another poll took stays its own
            self.record.release_poll_lease(key, owner)
        return self.status()

    def _renew(self, key: str, owner: str | None) -> None:
        """Before each spec read: extend the lease; `LeaseLost` when another poll has it."""
        if owner is None:
            return
        until = utc_now() + timedelta(seconds=LEASE_SECONDS)
        if not self.record.renew_poll_lease(key, owner, until):
            raise LeaseLost()

    def _poll_once(self, source: IdeasSource, owner: str | None = None) -> bool:
        """One read of the source into the record. False only when the lease was lost (the
        poll stops: nothing more is done under a lease that is not ours)."""
        key = source.key
        row = self.record.idea_source(key) or {}
        now = self._clock()
        retry_after = row.get("retry_after")
        if retry_after and datetime.fromisoformat(retry_after) > now:
            return True  # rate limited: wait for the next poll
        misses: dict[str, int] = dict(row.get("misses") or {})
        note: str | None = None
        force = bool(misses) or row.get("baseline") is None
        try:
            snap = source.snapshot(
                None if force else row.get("marker"), None if force else row.get("etag")
            )
            if snap is not None:
                misses, note = self._pull(source, snap, row.get("baseline"), misses, owner)
        except PollError as exc:
            self.record.update_idea_source(
                key, last_poll_at=to_iso(now), last_error=str(exc), retry_after=exc.retry_at
            )
            return not isinstance(exc, LeaseLost)
        except HostNotAllowedError:
            self.record.update_idea_source(
                key, last_poll_at=to_iso(now), last_error="host not allowed", retry_after=None
            )
            return True
        except Exception as exc:  # a poll never crashes the engine; the class name only
            self.record.update_idea_source(
                key, last_poll_at=to_iso(now), last_error=type(exc).__name__, retry_after=None
            )
            return True
        fields: dict[str, Any] = {
            "last_poll_at": to_iso(now),
            "last_error": note,
            "retry_after": None,
            "misses": misses,
        }
        if snap is not None:
            fields["marker"] = snap.marker
            fields["etag"] = snap.etag
        self.record.update_idea_source(key, **fields)
        return True

    def _pull(
        self,
        source: IdeasSource,
        snap: Snapshot,
        baseline: int | None,
        misses: dict[str, int],
        owner: str | None = None,
    ) -> tuple[dict[str, int], str | None]:
        """Write the new ideas of `snap`; return the open misses and the poll's error note
        (an unreadable `bugs` table: noted, and the ideas are still read)."""
        rows = read_ideas_db(snap.db_bytes)
        note: str | None = None
        try:
            self._pull_requests(source.key, snap.db_bytes)
        except PollError as exc:
            note = f"bugs: {exc}"
        numbered = [(r.number, r) for r in rows if r.number is not None]
        if baseline is None:
            if self.settings.since is not None:
                baseline = self.record.set_baseline(source.key, self.settings.since)
            else:
                highest = max((n for n, _ in numbered if n is not None), default=0)
                self.record.set_baseline(source.key, highest)
                return {}, note
        seen = self.record.ideas_seen(source.key)
        open_misses: dict[str, int] = {}
        for number, r in sorted(numbered, key=lambda p: p[0] or 0):
            assert number is not None
            path = r.path or ""
            if number <= baseline or (r.id, path) in seen:
                continue
            miss_key = f"{r.id}|{path}"
            reason = self._skip_reason(r)
            text: str | None = None
            if reason is None:
                self._renew(source.key, owner)
                try:
                    got = snap.spec_text(path)
                except SpecSkipped as exc:
                    got, reason = MISSING, exc.reason
                if reason is None and isinstance(got, _Missing):
                    count = misses.get(miss_key, 0) + 1
                    if count < MISS_LIMIT:
                        open_misses[miss_key] = count
                        continue
                    reason = "spec file missing"
                elif reason is None:
                    assert isinstance(got, str)
                    text = got[:MAX_IDEA_CHARS]
            self.record.add_idea_in(
                source.key, r.id, path, r.title, at=self._clock(), text=text, skipped_reason=reason
            )
        return open_misses, note

    def _pull_requests(self, key: str, db_bytes: bytes) -> None:
        """Features and fixes from the phone (ADR-013 section 4): the `bugs` rows of the
        same snapshot above the source's request baseline. The first poll that sees the
        table fixes the baseline (its highest id) and takes nothing. A row is taken once
        (`INSERT OR IGNORE`) when its status is open or synced, its kind bug or feature,
        its text not blank, and its idea's run belongs to an app; other rows are left."""
        bugs = read_bugs_db(db_bytes)
        if bugs is None:
            return  # no bugs table, or a required column missing: nothing read
        baseline = self.record.request_baseline(key)
        if baseline is None:
            self.record.set_request_baseline(key, max((b.id for b in bugs), default=0))
            return
        for bug in sorted(bugs, key=lambda b: b.id):
            kind = bug.request_kind
            if bug.id <= baseline or bug.status not in BUG_STATUSES or kind is None:
                continue
            if not bug.text.strip():
                continue
            app_id = self.record.app_for_idea(key, bug.idea_id)
            if app_id is None:
                continue
            self.record.add_request_in(
                key,
                bug.id,
                idea_id=bug.idea_id,
                app_id=app_id,
                kind=kind,
                text=bug.text,
                title=bug.short_title,
                reported_on=bug.reported_on,
                at=self._clock(),
            )

    def _skip_reason(self, row: IdeaRow) -> str | None:
        if row.status != "pending":
            return "not pending"
        if row.folder not in self.settings.folders:
            return "folder not allowed"
        return path_problem(row)

    # --- starting ---

    def start(self, idea_id: str, *, by: str = "person", background: bool = True) -> str:
        """Start a run from a pulled idea (`IdeaNotFoundError`, `IdeaNotStartableError`)."""
        if self.source is None or self.hooks is None:
            raise IdeaNotFoundError(idea_id)
        idea_id = normalise_id(idea_id)
        rows = self.record.idea_rows(self.source.key, idea_id)
        if not rows:
            raise IdeaNotFoundError(idea_id)
        for r in rows:
            if r["state"] == "pulled" and r["run_id"] is None:
                run_id = self.hooks.start_idea_run(
                    self.source.key,
                    idea_id,
                    r["path"],
                    by=by,
                    at=self._clock(),
                    background=background,
                )
                if run_id is not None:
                    return run_id
        raise IdeaNotStartableError(idea_id)

    def _stage_models_refused(self) -> bool:
        """ADR-018 section 3.2: the tiers read once before the loop. With a bad file, True
        and one `autostart_refused {reason: "stage_models"}` event per version of the file
        (deduped by its mtime and size; a file that cannot even be stat'ed, by the day), so a
        bad file is recorded once, not every poll."""
        path = self.stage_models_path
        if path is None:
            return False
        try:
            stage_models.read_path(path)
        except SettingsError:
            try:
                st = path.stat()
                version = f"{st.st_mtime_ns}:{st.st_size}"
            except OSError:  # no size or time to tell versions apart: once a day
                version = f"unreadable:{self._clock().astimezone().date().isoformat()}"
            self.record.append_event(
                IDEAS_RUN_ID,
                "autostart_refused",
                None,
                {"reason": "stage_models"},
                dedupe_key=f"autostart:stage_models:{version}",
            )
            return True
        return False

    def _autostart(self) -> None:
        if self.source is None or self.hooks is None or not self.settings.autostart:
            return
        if self._stage_models_refused():
            return  # nothing started, nothing skipped: they wait for a fixed file
        now = self._clock()
        local = now.astimezone()
        day_start = local.replace(hour=0, minute=0, second=0, microsecond=0)
        started = self.record.auto_started_since(self.source.key, day_start)
        waiting = [
            i
            for i in reversed(self.record.ideas_in(self.source.key, limit=10_000))
            if i["state"] == "pulled" and i["run_id"] is None
        ]
        cap = (self.settings.daily_runs, day_start)
        for item in waiting:
            if started >= self.settings.daily_runs:
                return
            try:
                run_id = self.hooks.start_idea_run(
                    self.source.key,
                    item["idea_id"],
                    item["path"],
                    by="auto",
                    at=now,
                    background=True,
                    daily_cap=cap,
                )
            except DailyCapReachedError:
                return  # another poller started the rest of today's runs
            if run_id is not None:
                started += 1
        # then requests waiting on idle, delivered apps; one per app, oldest first; the
        # same daily cap counts both (ADR-013 section 4)
        tried: set[str] = set()
        for request in self.record.waiting_requests(self.source.key):
            if started >= self.settings.daily_runs:
                return
            app_id = str(request["app_id"])
            if request["app_state"] != "delivered" or app_id in tried:
                continue  # never while the app is busy
            tried.add(app_id)
            try:
                run_id = self.hooks.start_request_run(
                    int(request["request_id"]), at=now, daily_cap=cap
                )
            except DailyCapReachedError:
                return
            if run_id is not None:
                started += 1

    def recover(self) -> list[str]:
        """Start every run of this source's ideas that has no checkpoint and no live owner
        (its process died between the row and the first step). Returns their ids."""
        if self.source is None or self.hooks is None:
            return []
        return [
            run_id
            for run_id in self.record.open_idea_runs(self.source.key)
            if self.hooks.recover_idea_run(run_id)
        ]
