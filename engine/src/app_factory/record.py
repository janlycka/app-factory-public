"""The run record (ADR-002 section 5): runs, stage rows, events, model calls, approvals.

SQLite (stdlib), WAL, a busy timeout; one connection per `Record`, opened with
`check_same_thread=False` and guarded by a `threading.Lock`. Every write is its own short
transaction (`BEGIN IMMEDIATE ... COMMIT`), so several processes can use the same file.

The record is low level: `stage_started`/`stage_finished` write stage rows only; the stage
wrapper (`nodes.py`) emits the matching events. The one exception is `sink(...).book()`,
which writes a `model_calls` row and its `model_call` event in one transaction.

Timestamps are timezone-aware UTC, stored as ISO strings with milliseconds and a `Z`
(`2026-12-04T23:10:05.123Z`), taken from an injectable clock (`open_record(path, clock=...)`).
"""

import fcntl
import json
import os
import secrets
import sqlite3
import threading
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from time import sleep
from typing import Any, cast

from app_factory import caps as caps_mod
from app_factory.caps import Caps
from app_factory.errors import (
    AppNotFoundError,
    CapReachedError,
    DailyCapReachedError,
    FollowUpRefusedError,
    MeterError,
    RequestNotFoundError,
    RunNotFoundError,
    RunNotResumableError,
)
from app_factory.types import (
    EVENT_TYPES,
    CostStatus,
    Event,
    ModelCallRecord,
    RunStatus,
    RunSummary,
    RunUsage,
    ServerKind,
    StageOutcome,
    StageRow,
)

Clock = Callable[[], datetime]

SCHEMA_VERSION = 8
"""2: `approvals.commit_sha` (the delivered commit a publish approval is for; for an
`install` approval, ADR-021 section 1, `<device_hash>:<apk_sha256>` from
`runner.install_key`, with no schema change).
3: table `rule_status`, every rule status the engine writes (ADR-003 section 6).
4: `model_calls.server` (`scripted`, `openrouter`, `custom`) and `runs.model_server` (the
server a run uses, JSON, fixed when it starts; ADR-004 10.4, 10.6).
5: `runs.source` (JSON, null = typed), tables `idea_sources` and `ideas_in` (ADR-007
section 5).
6: table `build_steps`, one row per builder step (ADR-009 section 7).
7: table `apps`; `runs.app_id`, `kind`, `request`, `commit_sha`, `first_input`; tables
`requests_in` and `request_sources` (ADR-013 sections 1, 4). Every older run gets its own
app.
8: `runs.target`, `rules_applied`, `rules_overridden` (written by `plan`) and `stage_tiers`
(fixed at the run's start), ADR-018 sections 2.1 and 3.3. Older runs keep NULL: not
recorded.
Table `mark_done` (ADR-033, M56), one row per delivered run asked to mark its idea done
in the ideas repo, came without a new version: it is created when missing, and an older
engine leaves it alone."""
BUSY_TIMEOUT_MS = 10_000
TASTE_STAGES = ("review", "learn")
TASTE_CAP_REASON = "daily taste cost cap reached"
IDEAS_RUN_ID = "ideas"
"""`run_id` of an `idea_received` event: the idea has no run yet (ADR-007 section 4)."""
APPS_RUN_ID = "apps"
"""`run_id` of an `app_changed` event (ADR-013 section 5)."""

TITLE_CHARS = 60
"""An app's title at start: the idea's first this many characters (ADR-013 section 1)."""
SPEC_TITLE_CHARS = 200
"""The longest app title taken from a spec."""
REQUEST_MAX = 4000
FOLLOW_UP_KINDS = ("feature", "fix")

APP_BUSY = "app is busy"
NO_DELIVERED_RUN = "app has no delivered run"
NO_COMMIT = "no delivered commit recorded"
BAD_KIND = "kind must be feature or fix"
EMPTY_REQUEST = "request is empty"
LONG_REQUEST = f"request is longer than {REQUEST_MAX} characters"
REQUEST_STARTED = "request already started"
"""The reasons a follow-up is refused (ADR-013 section 2): fixed text, never the input."""

BUSY_STATUSES = ("running", "waiting", "interrupted")
"""A run in one of these makes its app `building` (an interrupted run blocks it)."""

_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    idea TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    status TEXT NOT NULL,
    stop_reason TEXT,
    caps TEXT NOT NULL,
    owner_pid INTEGER,
    owner_started INTEGER,
    owner_thread INTEGER,
    model_server TEXT,
    source TEXT,
    app_id TEXT,
    kind TEXT,
    request TEXT,
    commit_sha TEXT,
    first_input TEXT,
    target TEXT,
    rules_applied TEXT,
    rules_overridden TEXT,
    stage_tiers TEXT
);
CREATE TABLE IF NOT EXISTS stages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    round INTEGER NOT NULL,
    attempt INTEGER NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    outcome TEXT,
    error TEXT,
    UNIQUE (run_id, stage, round, attempt)
);
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    at TEXT NOT NULL,
    type TEXT NOT NULL,
    stage TEXT,
    data TEXT NOT NULL,
    dedupe_key TEXT UNIQUE
);
CREATE INDEX IF NOT EXISTS events_run_seq ON events (run_id, seq);
CREATE TABLE IF NOT EXISTS model_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    round INTEGER NOT NULL,
    attempt INTEGER NOT NULL,
    role TEXT NOT NULL,
    model_id TEXT NOT NULL,
    at TEXT NOT NULL,
    duration_ms INTEGER NOT NULL,
    outcome TEXT NOT NULL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    cost_usd REAL,
    cost_status TEXT NOT NULL,
    error TEXT,
    server TEXT NOT NULL DEFAULT 'scripted'
);
CREATE INDEX IF NOT EXISTS model_calls_run ON model_calls (run_id, stage, round, attempt);
CREATE INDEX IF NOT EXISTS model_calls_stage_at ON model_calls (stage, at);
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    decision TEXT NOT NULL,
    "by" TEXT NOT NULL,
    at TEXT NOT NULL,
    interrupt_id TEXT,
    commit_sha TEXT,
    UNIQUE (run_id, kind, interrupt_id)
);
CREATE TABLE IF NOT EXISTS rule_status (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_id TEXT NOT NULL,
    at TEXT NOT NULL,
    status TEXT NOT NULL,
    decision TEXT NOT NULL,
    "by" TEXT NOT NULL,
    reason TEXT NOT NULL,
    run_id TEXT
);
CREATE INDEX IF NOT EXISTS rule_status_rule ON rule_status (rule_id, id);
CREATE TABLE IF NOT EXISTS idea_sources (
    source TEXT PRIMARY KEY,
    baseline INTEGER,
    marker TEXT,
    etag TEXT,
    last_poll_at TEXT,
    last_error TEXT,
    retry_after TEXT,
    misses TEXT,
    poll_owner TEXT,
    poll_until TEXT
);
CREATE TABLE IF NOT EXISTS ideas_in (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    idea_id TEXT NOT NULL,
    path TEXT NOT NULL,
    title TEXT NOT NULL,
    state TEXT NOT NULL,
    skipped_reason TEXT,
    run_id TEXT,
    received_at TEXT NOT NULL,
    text TEXT,
    started_by TEXT,
    started_at TEXT,
    UNIQUE (source, idea_id, path)
);
CREATE TABLE IF NOT EXISTS build_steps (
    run_id TEXT NOT NULL,
    round INTEGER NOT NULL,
    attempt INTEGER NOT NULL,
    step INTEGER NOT NULL,
    tools TEXT NOT NULL,
    checks TEXT NOT NULL,
    wrote INTEGER NOT NULL,
    backward INTEGER NOT NULL,
    probed INTEGER NOT NULL,
    passed INTEGER,
    total INTEGER,
    passing TEXT,
    files INTEGER NOT NULL,
    lines INTEGER NOT NULL,
    guard TEXT,
    false_done INTEGER NOT NULL,
    at TEXT NOT NULL,
    PRIMARY KEY (run_id, round, attempt, step)
);
CREATE TABLE IF NOT EXISTS apps (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    workspace TEXT NOT NULL,
    origin TEXT
);
CREATE TABLE IF NOT EXISTS requests_in (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    bug_id INTEGER NOT NULL,
    idea_id TEXT,
    app_id TEXT,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    title TEXT NOT NULL,
    reported_on TEXT,
    pulled_at TEXT NOT NULL,
    run_id TEXT,
    started_by TEXT,
    started_at TEXT,
    UNIQUE (source, bug_id)
);
CREATE TABLE IF NOT EXISTS request_sources (
    source TEXT PRIMARY KEY,
    baseline INTEGER
);
CREATE INDEX IF NOT EXISTS runs_status ON runs (status);
CREATE INDEX IF NOT EXISTS runs_created ON runs (created_at);
CREATE INDEX IF NOT EXISTS model_calls_at ON model_calls (at);
CREATE INDEX IF NOT EXISTS requests_in_run ON requests_in (run_id);
CREATE TABLE IF NOT EXISTS mark_done (
    run_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    idea_id TEXT NOT NULL,
    state TEXT NOT NULL,
    asked_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    "by" TEXT,
    error TEXT,
    commit_sha TEXT,
    attempt TEXT
);
CREATE INDEX IF NOT EXISTS ideas_in_run ON ideas_in (run_id);
"""

BUILD_STEP_KEYS: tuple[str, ...] = (
    "step",
    "tools",
    "checks",
    "wrote",
    "backward",
    "probed",
    "passed",
    "total",
    "passing",
    "files",
    "lines",
    "guard",
    "false_done",
)
"""A `build_steps` row as the builder reports it (`BuildRequest.on_step`; ADR-009 section
7). `step` counts from 1 per attempt; `tools` and `checks` are lists of names (the checks
the builder ran by `run_check`); `wrote`, `backward`, `probed`, `false_done` are booleans
or counts; `passed`/`total`/`passing` (a list of passing item names) are the latest probe's
(None before the first); `files`/`lines` the workspace's size after the step; `guard` the
stop kind when the guard fired, else None."""


def utc_now() -> datetime:
    return datetime.now(UTC)


def to_iso(at: datetime) -> str:
    """UTC ISO string with milliseconds and `Z`. A naive datetime is refused."""
    if at.tzinfo is None:
        raise ValueError("naive datetime")
    return at.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def from_iso(text: str) -> datetime:
    return datetime.fromisoformat(text)


def migrate(conn: sqlite3.Connection) -> int:
    """Create missing tables and the schema version row. Idempotent. Returns the version."""
    # Statement by statement: `executescript` would commit the caller's transaction.
    for statement in _SCHEMA.split(";"):
        if statement.strip():
            conn.execute(statement)
    rows = conn.execute("SELECT version FROM schema_version").fetchall()
    if not rows:
        conn.execute("INSERT INTO schema_version (version) VALUES (?)", (SCHEMA_VERSION,))
        return SCHEMA_VERSION
    version = int(rows[0][0])
    if version > SCHEMA_VERSION:
        raise RuntimeError(f"record schema {version} is newer than this engine's")
    if version < 2:
        columns = {r[1] for r in conn.execute("PRAGMA table_info(approvals)").fetchall()}
        if "commit_sha" not in columns:
            conn.execute("ALTER TABLE approvals ADD COLUMN commit_sha TEXT")
    _add_column(conn, "model_calls", "server", "TEXT NOT NULL DEFAULT 'scripted'")
    _add_column(conn, "runs", "model_server", "TEXT")
    _add_column(conn, "runs", "source", "TEXT")
    for column in ("app_id", "kind", "request", "commit_sha", "first_input"):
        _add_column(conn, "runs", column, "TEXT")
    for column in ("target", "rules_applied", "rules_overridden", "stage_tiers"):
        _add_column(conn, "runs", column, "TEXT")
    _add_column(conn, "mark_done", "attempt", "TEXT")  # M56 review: who owns `writing`
    conn.execute("CREATE INDEX IF NOT EXISTS runs_app ON runs (app_id)")
    _apps_for_old_runs(conn)
    if version < SCHEMA_VERSION:
        conn.execute("UPDATE schema_version SET version = ?", (SCHEMA_VERSION,))
    return SCHEMA_VERSION


def _add_column(conn: sqlite3.Connection, table: str, column: str, decl: str) -> None:
    """Add `column` to `table` when it is absent (schemas 4, 5; idempotent)."""
    columns = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in columns:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")


def app_title(text: str, limit: int = TITLE_CHARS) -> str:
    """A title from free text: whitespace collapsed, cut to `limit` characters."""
    return " ".join(str(text).split())[:limit]


def new_app_id(at: datetime) -> str:
    """`a-YYYYMMDD-<6 hex>`, chosen like run ids (ADR-013 section 1)."""
    return f"a-{at.astimezone(UTC):%Y%m%d}-{secrets.token_hex(3)}"


def _free_app_id(conn: sqlite3.Connection, at: datetime) -> str:
    """A new app id the record does not hold yet (six hex digits collide; lessons, M6b)."""
    while True:
        app_id = new_app_id(at)
        if conn.execute("SELECT 1 FROM apps WHERE id = ?", (app_id,)).fetchone() is None:
            return app_id


def _apps_for_old_runs(conn: sqlite3.Connection) -> None:
    """Schema 7: every run without an app gets its own (title = the idea's first 60
    characters, workspace = the run id, kind `new`, no commit; origin = the run's source).
    Idempotent: a run that has an app is left alone. Title and commit come later from the
    run's checkpoint, best-effort (`runner.Engine` at start)."""
    rows = conn.execute(
        "SELECT id, idea, created_at, updated_at, source FROM runs WHERE app_id IS NULL"
        " ORDER BY created_at, rowid"
    ).fetchall()
    for run_id, idea, created_at, updated_at, source in (tuple(r) for r in rows):
        app_id = _free_app_id(conn, from_iso(created_at))
        conn.execute(
            "INSERT INTO apps (id, title, created_at, updated_at, workspace, origin)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (app_id, app_title(idea or ""), created_at, updated_at, run_id, source),
        )
        conn.execute(
            "UPDATE runs SET app_id = ?, kind = COALESCE(kind, 'new') WHERE id = ?",
            (app_id, run_id),
        )


def _tiers_json(tiers: Mapping[str, str] | None) -> str | None:
    """`runs.stage_tiers` as stored: JSON, or NULL for none (ADR-018 section 3.3)."""
    return None if tiers is None else json.dumps(dict(tiers), sort_keys=True)


def follow_up_input_refusal(request: str, kind: str) -> str | None:
    """Why the request or kind of a follow-up is refused (ADR-013 section 2), or None."""
    if kind not in FOLLOW_UP_KINDS:
        return BAD_KIND
    if not request.strip():
        return EMPTY_REQUEST
    if len(request) > REQUEST_MAX:
        return LONG_REQUEST
    return None


def process_start(pid: int) -> int | None:
    """Start time of `pid` in clock ticks (field 22 of /proc/<pid>/stat), or None when the
    process is gone or a zombie."""
    try:
        raw = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return None
    # Field 2 (comm) may hold spaces and parentheses: split after the last ')'.
    rest = raw[raw.rfind(")") + 2 :].split()
    # rest[0] is field 3 (state); field 22 is rest[19].
    if len(rest) < 20 or rest[0] in ("Z", "X"):
        return None
    return int(rest[19])


def _owner() -> tuple[int, int | None, int]:
    pid = os.getpid()
    return pid, process_start(pid), threading.get_ident()


class _Lost(Exception):
    """Raised inside a transaction to roll it back: another answer got there first."""


class Record:
    """See ADR-002 section 5. Use `open_record` to make one."""

    def __init__(self, path: Path, *, clock: Clock = utc_now, taste_daily_cap: float = 0.0) -> None:
        self.path = path
        self._clock = clock
        self._taste_daily_cap = Decimal(str(taste_daily_cap))
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            path, check_same_thread=False, isolation_level=None, timeout=BUSY_TIMEOUT_MS / 1000
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        self.migrate()

    # --- plumbing ---

    def _now(self) -> str:
        return to_iso(self._clock())

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        """One short write transaction under the connection lock."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            self._conn.execute("COMMIT")

    def _read(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    @staticmethod
    def _touch(conn: sqlite3.Connection, run_id: str, now: str) -> None:
        """The run's `updated_at`, and its app's (ADR-013 section 1)."""
        conn.execute("UPDATE runs SET updated_at = ? WHERE id = ?", (now, run_id))
        conn.execute(
            "UPDATE apps SET updated_at = ? WHERE id = (SELECT app_id FROM runs WHERE id = ?)",
            (now, run_id),
        )

    @staticmethod
    def _app_changed(conn: sqlite3.Connection, app_id: str | None, now: str) -> None:
        """An `app_changed` event: run id `APPS_RUN_ID`, data `{app_id}` (ADR-013 section 5)."""
        if app_id is not None:
            Record._insert_event(
                conn, APPS_RUN_ID, "app_changed", None, {"app_id": app_id}, None, now
            )

    @staticmethod
    def _app_of(conn: sqlite3.Connection, run_id: str) -> str | None:
        row = conn.execute("SELECT app_id FROM runs WHERE id = ?", (run_id,)).fetchone()
        return None if row is None or row[0] is None else str(row[0])

    def _insert_app(
        self, conn: sqlite3.Connection, run_id: str, idea: str, origin: str | None, now: str
    ) -> str:
        """A new app for a new run: workspace = the run id, title = the idea's first 60
        characters. Returns its id."""
        app_id = _free_app_id(conn, self._clock())
        conn.execute(
            "INSERT INTO apps (id, title, created_at, updated_at, workspace, origin)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (app_id, app_title(idea), now, now, run_id, origin),
        )
        return app_id

    def migrate(self) -> int:
        with self._tx() as conn:
            return migrate(conn)

    def schema_version(self) -> int:
        return int(self._read("SELECT version FROM schema_version")[0][0])

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # --- runs ---

    def create_run(
        self,
        run_id: str,
        idea: str,
        caps: Caps,
        *,
        model_server: Mapping[str, str] | None = None,
        stage_tiers: Mapping[str, str] | None = None,
    ) -> str:
        """`model_server`: the server and models every model call of the run uses (live
        mode; None in scripted mode), fixed now (ADR-004 10.4). `stage_tiers`: the run's
        tier per stage (ADR-018 section 3.3), None when every stage is `balanced`. The run's
        app is created in the same transaction (ADR-013 section 1). Returns the app's id."""
        now = self._now()
        stored = None if model_server is None else json.dumps(dict(model_server))
        with self._tx() as conn:
            app_id = self._insert_app(conn, run_id, idea, None, now)
            conn.execute(
                "INSERT INTO runs (id, idea, created_at, updated_at, status, caps, model_server,"
                " app_id, kind, stage_tiers) VALUES (?, ?, ?, ?, 'running', ?, ?, ?, 'new', ?)",
                (
                    run_id,
                    idea,
                    now,
                    now,
                    json.dumps(caps.to_dict()),
                    stored,
                    app_id,
                    _tiers_json(stage_tiers),
                ),
            )
            return app_id

    def app_changed(self, app_id: str) -> None:
        """Append an `app_changed` event for the app (the runner, after `create_run`)."""
        now = self._now()
        with self._tx() as conn:
            self._app_changed(conn, app_id, now)

    def model_server(self, run_id: str) -> dict[str, str] | None:
        """The server the run stored when it started, or None (a scripted run)."""
        rows = self._read("SELECT model_server FROM runs WHERE id = ?", (run_id,))
        if not rows:
            raise RunNotFoundError(run_id)
        raw = rows[0]["model_server"]
        return None if raw is None else cast(dict[str, str], json.loads(raw))

    def stage_tiers(self, run_id: str) -> dict[str, str] | None:
        """The tiers the run stored when it started (ADR-018 section 3.3), or None: every
        stage `balanced`, a run from before schema 8, or a run the record does not hold."""
        rows = self._read("SELECT stage_tiers FROM runs WHERE id = ?", (run_id,))
        if not rows or rows[0]["stage_tiers"] is None:
            return None
        return cast(dict[str, str], json.loads(rows[0]["stage_tiers"]))

    def set_plan_facts(
        self, run_id: str, target: str, applied: list[str], overridden: list[str]
    ) -> bool:
        """`plan`'s facts (ADR-018 section 2.1): the build target and the ids of the rules
        in force and overridden. Idempotent: the same facts again change nothing (a plan
        rerun after a kill). True when the row changed."""
        values = (target, json.dumps(list(applied)), json.dumps(list(overridden)))
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE runs SET target = ?, rules_applied = ?, rules_overridden = ?"
                " WHERE id = ? AND (target IS NOT ? OR rules_applied IS NOT ?"
                " OR rules_overridden IS NOT ?)",
                (*values, run_id, *values),
            )
            return cur.rowcount > 0

    def plan_facts(self, run_id: str) -> dict[str, Any] | None:
        """`target`, `rules_applied`, `rules_overridden` of a run (lists, or None when not
        recorded); None for a run the record does not hold."""
        rows = self._read(
            "SELECT target, rules_applied, rules_overridden FROM runs WHERE id = ?", (run_id,)
        )
        if not rows:
            return None
        r = rows[0]
        applied, overridden = r["rules_applied"], r["rules_overridden"]
        return {
            "target": r["target"],
            "rules_applied": None if applied is None else json.loads(applied),
            "rules_overridden": None if overridden is None else json.loads(overridden),
        }

    def caps(self, run_id: str) -> Caps:
        rows = self._read("SELECT caps FROM runs WHERE id = ?", (run_id,))
        if not rows:
            raise RunNotFoundError(run_id)
        return Caps.from_dict(json.loads(rows[0]["caps"]))

    def set_caps(self, run_id: str, caps: Caps) -> None:
        """M60 B1: the run's caps after the person raised one for a resume."""
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE runs SET caps = ? WHERE id = ?", (json.dumps(caps.to_dict()), run_id)
            )
            if cur.rowcount == 0:
                raise RunNotFoundError(run_id)

    def idea(self, run_id: str) -> str:
        rows = self._read("SELECT idea FROM runs WHERE id = ?", (run_id,))
        if not rows:
            raise RunNotFoundError(run_id)
        return str(rows[0]["idea"])

    def set_status(self, run_id: str, status: RunStatus, stop_reason: str | None = None) -> None:
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE runs SET status = ?, stop_reason = ?, updated_at = ? WHERE id = ?",
                (status, stop_reason, self._now(), run_id),
            )
            if cur.rowcount == 0:
                raise RunNotFoundError(run_id)
            now = self._now()
            self._touch(conn, run_id, now)
            self._app_changed(conn, self._app_of(conn, run_id), now)

    def claim(self, run_id: str) -> bool:
        """Take ownership of the run for this process and thread. True when the run has no
        owner, is already owned by this thread, or its owner process is gone (pid not alive,
        a zombie, or alive with a different start time: pid reuse). False otherwise."""
        pid, started, thread = _owner()
        with self._tx() as conn:
            row = conn.execute(
                "SELECT owner_pid, owner_started, owner_thread FROM runs WHERE id = ?",
                (run_id,),
            ).fetchone()
            if row is None:
                raise RunNotFoundError(run_id)
            owner_pid = row["owner_pid"]
            if owner_pid is not None and (owner_pid, row["owner_started"], row["owner_thread"]) != (
                pid,
                started,
                thread,
            ):
                live_start = process_start(int(owner_pid))
                if live_start is not None and live_start == row["owner_started"]:
                    return False
            conn.execute(
                "UPDATE runs SET owner_pid = ?, owner_started = ?, owner_thread = ? WHERE id = ?",
                (pid, started, thread, run_id),
            )
            return True

    def release(self, run_id: str) -> None:
        """Drop the claim if this process holds it (any thread of it: a claim taken in a
        request thread may be released by the background thread that ran the work)."""
        with self._tx() as conn:
            conn.execute(
                "UPDATE runs SET owner_pid = NULL, owner_started = NULL, owner_thread = NULL"
                " WHERE id = ? AND owner_pid = ?",
                (run_id, os.getpid()),
            )

    def owned_here(self, run_id: str) -> bool:
        """True when this process (same pid and start time, any thread) holds the run."""
        pid, started, _ = _owner()
        rows = self._read("SELECT owner_pid, owner_started FROM runs WHERE id = ?", (run_id,))
        if not rows:
            raise RunNotFoundError(run_id)
        return (rows[0]["owner_pid"], rows[0]["owner_started"]) == (pid, started)

    # --- stages ---

    def stage_started(self, run_id: str, stage: str, round: int) -> int:
        """Insert an open stage row; return its attempt (1 + earlier rows of stage:round)."""
        now = self._now()
        with self._tx() as conn:
            (count,) = conn.execute(
                "SELECT COUNT(*) FROM stages WHERE run_id = ? AND stage = ? AND round = ?",
                (run_id, stage, round),
            ).fetchone()
            attempt = int(count) + 1
            conn.execute(
                "INSERT INTO stages (run_id, stage, round, attempt, started_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (run_id, stage, round, attempt, now),
            )
            self._touch(conn, run_id, now)
            return attempt

    def stage_finished(
        self,
        run_id: str,
        stage: str,
        round: int,
        attempt: int,
        outcome: StageOutcome,
        error: str | None = None,
    ) -> None:
        """Close an open stage row. `error` is an exception class name, never its text.
        Raises LookupError when no such open row exists."""
        now = self._now()
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE stages SET ended_at = ?, outcome = ?, error = ?"
                " WHERE run_id = ? AND stage = ? AND round = ? AND attempt = ?"
                " AND ended_at IS NULL",
                (now, outcome, error, run_id, stage, round, attempt),
            )
            if cur.rowcount == 0:
                raise LookupError(f"no open stage row {run_id} {stage}:{round}:{attempt}")
            self._touch(conn, run_id, now)

    def stage_end_after(
        self, run_id: str, stage: str, round: int, attempt: int, seconds: float
    ) -> None:
        """Set a closed stage row's end to `seconds` after now (M24 B1). Before the wait
        that precedes a retry it books the wait into the failed attempt, so the wait counts
        against the time cap even if the process dies during it; after the wait (0) it puts
        the real end. Raises LookupError when no such closed row exists."""
        at = to_iso(self._clock() + timedelta(seconds=max(0.0, seconds)))
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE stages SET ended_at = ?"
                " WHERE run_id = ? AND stage = ? AND round = ? AND attempt = ?"
                " AND ended_at IS NOT NULL",
                (at, run_id, stage, round, attempt),
            )
            if cur.rowcount == 0:
                raise LookupError(f"no closed stage row {run_id} {stage}:{round}:{attempt}")

    def close_killed(self, run_id: str) -> int:
        """Close the run's open stage rows as `killed` (their process died). `ended_at` is the
        run's latest event time, or the row's `started_at` when that is later or there are
        no events, so a killed row's time counts and is never negative. Returns the count."""
        with self._tx() as conn:
            (latest,) = conn.execute(
                "SELECT MAX(at) FROM events WHERE run_id = ?", (run_id,)
            ).fetchone()
            rows = conn.execute(
                "SELECT id, started_at FROM stages WHERE run_id = ? AND ended_at IS NULL",
                (run_id,),
            ).fetchall()
            for row in rows:
                started = row["started_at"]
                ended = started
                if latest is not None and from_iso(latest) > from_iso(started):
                    ended = latest
                conn.execute(
                    "UPDATE stages SET ended_at = ?, outcome = 'killed' WHERE id = ?",
                    (ended, row["id"]),
                )
            if rows:
                self._touch(conn, run_id, self._now())
            return len(rows)

    # --- build steps (schema 6; ADR-009 section 7) ---

    def add_build_step(
        self, run_id: str, stage: str, round: int, attempt: int, row: dict[str, Any]
    ) -> bool:
        """Write one `build_steps` row; False when this (round, attempt, step) already has
        one (a replay writes no second row). When the probe ran (`probed`), also append a
        `build_progress` event `{round, step, passed, total}`."""
        missing = sorted(set(BUILD_STEP_KEYS) - set(row))
        if missing:
            raise ValueError("build step: missing " + ", ".join(missing))
        now = self._now()
        passing = row["passing"]
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO build_steps (run_id, round, attempt, step, tools, checks,"
                " wrote, backward, probed, passed, total, passing, files, lines, guard,"
                " false_done, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    round,
                    attempt,
                    int(row["step"]),
                    json.dumps(list(row["tools"])),
                    json.dumps(list(row["checks"])),
                    int(row["wrote"]),
                    int(row["backward"]),
                    int(bool(row["probed"])),
                    row["passed"],
                    row["total"],
                    json.dumps(sorted(passing)) if passing is not None else None,
                    int(row["files"]),
                    int(row["lines"]),
                    row["guard"],
                    int(row["false_done"]),
                    now,
                ),
            )
            if cur.rowcount == 0:
                return False
            if row["probed"]:
                self._insert_event(
                    conn,
                    run_id,
                    "build_progress",
                    stage,
                    {
                        "round": round,
                        "step": int(row["step"]),
                        "passed": row["passed"],
                        "total": row["total"],
                    },
                    None,
                    now,
                )
        return True

    def build_steps(self, run_id: str) -> list[dict[str, Any]]:
        """Every `build_steps` row of a run, in order (evaluation C's raw data)."""
        rows = self._read(
            "SELECT * FROM build_steps WHERE run_id = ? ORDER BY round, attempt, step",
            (run_id,),
        )
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            d["tools"] = json.loads(d["tools"])
            d["checks"] = json.loads(d["checks"])
            d["passing"] = json.loads(d["passing"]) if d["passing"] is not None else None
            out.append(d)
        return out

    def model_calls(self, run_id: str) -> list[dict[str, Any]]:
        """Every booked model call of a run, in order: `stage`, `round`, `attempt`, `role`,
        `model_id`, `outcome`, `input_tokens`, `output_tokens`, `cost_usd`, `cost_status`,
        `duration_ms`, `server` (evaluation C's metrics; ADR-010 section 5), `at` (when the
        call started, ISO) and `error` (a class name or None; ADR-018 section 1.3)."""
        rows = self._read(
            "SELECT stage, round, attempt, role, model_id, outcome, input_tokens,"
            " output_tokens, cost_usd, cost_status, duration_ms, server, at, error"
            " FROM model_calls WHERE run_id = ? ORDER BY id",
            (run_id,),
        )
        return [dict(r) for r in rows]

    def tool_calls(self, run_id: str) -> list[dict[str, Any]]:
        """Every `tool_call` event of a run in `seq` order: `seq`, `at` (ISO, when the tool
        ended), `stage`, `data` (ADR-018 section 1.3)."""
        rows = self._read(
            "SELECT seq, at, stage, data FROM events WHERE run_id = ? AND type = 'tool_call'"
            " ORDER BY seq",
            (run_id,),
        )
        return [
            {"seq": r["seq"], "at": r["at"], "stage": r["stage"], "data": json.loads(r["data"])}
            for r in rows
        ]

    def progress(self, run_id: str) -> dict[str, int] | None:
        """The latest probed step: `passed`, `total`, `round`, `step` (`RunView.progress`)."""
        rows = self._read(
            "SELECT round, step, passed, total FROM build_steps WHERE run_id = ? AND probed = 1"
            " ORDER BY round DESC, attempt DESC, step DESC LIMIT 1",
            (run_id,),
        )
        if not rows:
            return None
        r = rows[0]
        return {"passed": r["passed"], "total": r["total"], "round": r["round"], "step": r["step"]}

    def stages(self, run_id: str) -> list[StageRow]:
        rows = self._read(
            "SELECT s.stage, s.round, s.attempt, s.started_at, s.ended_at, s.outcome, s.error,"
            " (SELECT COALESCE(SUM(m.cost_usd), 0.0) FROM model_calls m"
            "   WHERE m.run_id = s.run_id AND m.stage = s.stage AND m.round = s.round"
            "   AND m.attempt = s.attempt) AS cost,"
            " (SELECT COUNT(*) FROM model_calls m"
            "   WHERE m.run_id = s.run_id AND m.stage = s.stage AND m.round = s.round"
            "   AND m.attempt = s.attempt AND m.cost_usd IS NULL) AS unknown"
            " FROM stages s WHERE s.run_id = ? ORDER BY s.id",
            (run_id,),
        )
        result: list[StageRow] = []
        for r in rows:
            started = from_iso(r["started_at"])
            ended = from_iso(r["ended_at"]) if r["ended_at"] else None
            duration = (
                round((ended - started).total_seconds() * 1000) if ended is not None else None
            )
            result.append(
                StageRow(
                    stage=r["stage"],
                    round=r["round"],
                    attempt=r["attempt"],
                    started_at=started,
                    ended_at=ended,
                    outcome=r["outcome"],
                    error=r["error"],
                    duration_ms=duration,
                    cost_usd=float(r["cost"]),
                    unknown_calls=int(r["unknown"]),
                )
            )
        return result

    # --- model calls ---

    def sink(self, run_id: str, stage: str, round: int, attempt: int) -> "RecordSink":
        return RecordSink(self, run_id, stage, round, attempt)

    def _taste_spend(self, at: datetime) -> Decimal:
        """The cost of calls started on the local calendar day containing `at`."""
        day = at.astimezone().date()
        # Convert the two local midnights separately so a clock change can make the day
        # shorter or longer than 24 hours.
        start = datetime.combine(day, time.min).timestamp()
        end = datetime.combine(day + timedelta(days=1), time.min).timestamp()
        rows = self._read(
            "SELECT cost_usd FROM model_calls WHERE stage IN (?, ?) AND at >= ? AND at < ?",
            (
                *TASTE_STAGES,
                to_iso(datetime.fromtimestamp(start, UTC)),
                to_iso(datetime.fromtimestamp(end, UTC)),
            ),
        )
        worst_case = Decimal(str(caps_mod.UNKNOWN_CALL_WORST_USD))
        return sum(
            (worst_case if row[0] is None else Decimal(str(row[0])) for row in rows), Decimal(0)
        )

    def taste_cap_reached(self, at: datetime | None = None) -> bool:
        return (
            self._taste_daily_cap > 0
            and self._taste_spend(at if at is not None else self._clock()) >= self._taste_daily_cap
        )

    def _book(
        self,
        run_id: str,
        stage: str,
        round: int,
        attempt: int,
        call: ModelCallRecord,
        *,
        write_event: bool = True,
        reservation_id: int | None = None,
    ) -> int:
        now = self._now()
        data = {
            "role": call.role,
            "model_id": call.model_id,
            "outcome": call.outcome,
            "duration_ms": call.duration_ms,
            "cost_usd": call.cost_usd,
            "cost_status": call.cost_status,
            "server": call.server,
        }
        with self._tx() as conn:
            row = conn.execute(
                "INSERT INTO model_calls (id, run_id, stage, round, attempt, role, model_id, at,"
                " duration_ms, outcome, input_tokens, output_tokens, cost_usd, cost_status,"
                " error, server) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(id) DO UPDATE SET duration_ms = excluded.duration_ms,"
                " outcome = excluded.outcome, input_tokens = excluded.input_tokens,"
                " output_tokens = excluded.output_tokens, cost_usd = excluded.cost_usd,"
                " cost_status = excluded.cost_status, error = excluded.error"
                " WHERE model_calls.outcome = 'pending' RETURNING id",
                (
                    reservation_id,
                    run_id,
                    stage,
                    round,
                    attempt,
                    call.role,
                    call.model_id,
                    to_iso(call.at),
                    call.duration_ms,
                    call.outcome,
                    call.input_tokens,
                    call.output_tokens,
                    call.cost_usd,
                    call.cost_status,
                    call.error,
                    call.server,
                ),
            ).fetchone()
            if row is None:
                raise MeterError("the call's cost reservation has already been settled")
            if write_event:
                self._insert_event(conn, run_id, "model_call", stage, data, None, now)
            return int(row["id"])

    def usage(self, run_id: str) -> RunUsage:
        """Steps = stage rows; seconds = closed rows' durations plus, for each open row, the
        time since it started (by the record's clock), so the budget check before a model
        call sees the running stage's time; cost from `model_calls`."""
        now = self._clock()
        with self._lock:
            stage_rows = self._conn.execute(
                "SELECT stage, round, started_at, ended_at, outcome FROM stages WHERE run_id = ?",
                (run_id,),
            ).fetchall()
            known, unknown = self._conn.execute(
                "SELECT COALESCE(SUM(cost_usd), 0.0), COUNT(*) - COUNT(cost_usd)"
                " FROM model_calls WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        seconds = 0.0
        failed: dict[str, int] = {}
        for r in stage_rows:
            started = from_iso(r["started_at"])
            if r["ended_at"] is not None:
                seconds += (from_iso(r["ended_at"]) - started).total_seconds()
            else:
                seconds += max(0.0, (now - started).total_seconds())
            if r["outcome"] == "failed":
                key = f"{r['stage']}:{r['round']}"
                failed[key] = failed.get(key, 0) + 1
        return RunUsage(
            steps=len(stage_rows),
            seconds=seconds,
            cost_known_usd=float(known),
            unknown_calls=int(unknown),
            failed_attempts=failed,
        )

    # --- approvals ---

    def record_approval(
        self,
        run_id: str,
        kind: str,
        decision: str,
        by: str,
        interrupt_id: str | None,
        *,
        commit: str | None = None,
    ) -> None:
        """One row per (run, kind, interrupt id) when an interrupt id is given. The same
        decision again keeps the first row (a node rerun after a kill records
        `by="unknown"`); another decision for the same interrupt (a re-answer after a kill
        inside the approval node) replaces it, so the row is the decision the graph took.
        `commit` is the delivered commit a publish approval is for."""
        now = self._now()
        with self._tx() as conn:
            self._insert_approval(conn, run_id, kind, decision, by, now, interrupt_id, commit)

    @staticmethod
    def _insert_approval(
        conn: sqlite3.Connection,
        run_id: str,
        kind: str,
        decision: str,
        by: str,
        now: str,
        interrupt_id: str | None,
        commit: str | None,
    ) -> None:
        conn.execute(
            "INSERT INTO approvals"
            ' (run_id, kind, decision, "by", at, interrupt_id, commit_sha)'
            " VALUES (?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (run_id, kind, interrupt_id) DO UPDATE SET"
            ' decision = excluded.decision, "by" = excluded."by", at = excluded.at,'
            " commit_sha = excluded.commit_sha"
            " WHERE approvals.decision != excluded.decision",
            (run_id, kind, decision, by, now, interrupt_id, commit),
        )
        Record._touch(conn, run_id, now)

    def has_approval(self, run_id: str, kind: str, decision: str) -> bool:
        rows = self._read(
            "SELECT 1 FROM approvals WHERE run_id = ? AND kind = ? AND decision = ? LIMIT 1",
            (run_id, kind, decision),
        )
        return bool(rows)

    def approval_commits(self, run_id: str, kind: str, decision: str) -> list[str | None]:
        """The commits the matching approvals were given for (None: no commit), oldest first."""
        rows = self._read(
            "SELECT commit_sha FROM approvals WHERE run_id = ? AND kind = ? AND decision = ?"
            " ORDER BY id",
            (run_id, kind, decision),
        )
        return [r["commit_sha"] for r in rows]

    # --- rule statuses (schema 3) ---

    def add_rule_status(
        self,
        rule_id: str,
        status: str,
        decision: str,
        by: str,
        reason: str,
        run_id: str | None = None,
    ) -> None:
        """Append one row: a status the engine wrote for a rule, and why (ADR-003 section 6).
        `decision`: seed, propose, approve, edit, reject or retire."""
        now = self._now()
        with self._tx() as conn:
            conn.execute(
                'INSERT INTO rule_status (rule_id, at, status, decision, "by", reason, run_id)'
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (rule_id, now, status, decision, by, reason, run_id),
            )

    def rule_history(self, rule_id: str) -> list[dict[str, Any]]:
        """The rule's rows in the order they were written: `at`, `status`, `decision`, `by`,
        `reason`, `run_id`."""
        rows = self._read(
            'SELECT at, status, decision, "by", reason, run_id FROM rule_status'
            " WHERE rule_id = ? ORDER BY id",
            (rule_id,),
        )
        return [dict(r) for r in rows]

    def rules_seeded(self) -> bool:
        """True once any `seed` row was written: the demo rulebook is never seeded again."""
        rows = self._read("SELECT 1 FROM rule_status WHERE decision = 'seed' LIMIT 1", ())
        return bool(rows)

    def rule_proposed_by(self, run_id: str) -> str | None:
        """The id of the rule a run's learn stage proposed (its `propose` row), if any."""
        rows = self._read(
            "SELECT rule_id FROM rule_status WHERE run_id = ? AND decision = 'propose'"
            " ORDER BY id LIMIT 1",
            (run_id,),
        )
        return str(rows[0]["rule_id"]) if rows else None

    # --- rule cards and trust (schema 8; ADR-018 sections 2.2, 4.2): read only ---

    def rule_card_facts(self) -> dict[str, Any]:
        """For every rule at once (ADR-018 section 2.2): `applied` {rule id: distinct apps
        of delivered runs whose `rules_applied` holds it}, `overridden` {rule id: distinct
        apps of any run whose `rules_overridden` holds it}, `not_recorded_apps` (distinct
        apps with a delivered run whose `rules_applied` is NULL) and `since` (the earliest
        `created_at` of a run with `rules_applied` set, or None)."""
        with self._lock:
            applied = self._conn.execute(
                "SELECT j.value, COUNT(DISTINCT r.app_id) FROM runs r,"
                " json_each(r.rules_applied) j WHERE r.status = 'delivered'"
                " AND r.rules_applied IS NOT NULL GROUP BY j.value"
            ).fetchall()
            overridden = self._conn.execute(
                "SELECT j.value, COUNT(DISTINCT r.app_id) FROM runs r,"
                " json_each(r.rules_overridden) j WHERE r.rules_overridden IS NOT NULL"
                " GROUP BY j.value"
            ).fetchall()
            (not_recorded,) = self._conn.execute(
                "SELECT COUNT(DISTINCT app_id) FROM runs WHERE status = 'delivered'"
                " AND rules_applied IS NULL"
            ).fetchone()
            (since,) = self._conn.execute(
                "SELECT MIN(created_at) FROM runs WHERE rules_applied IS NOT NULL"
            ).fetchone()
        return {
            "applied": {str(r[0]): int(r[1]) for r in applied},
            "overridden": {str(r[0]): int(r[1]) for r in overridden},
            "not_recorded_apps": int(not_recorded),
            "since": since,
        }

    def run_apps(self, run_ids: list[str]) -> dict[str, dict[str, Any]]:
        """{run id: {`app_id`, `app_title`}} for the runs the record holds (others left
        out); the title is None when the app row is missing."""
        if not run_ids:
            return {}
        marks = ", ".join("?" for _ in run_ids)
        rows = self._read(
            "SELECT r.id, r.app_id, a.title FROM runs r LEFT JOIN apps a ON a.id = r.app_id"
            f" WHERE r.id IN ({marks})",
            tuple(run_ids),
        )
        return {str(r[0]): {"app_id": r[1], "app_title": r[2]} for r in rows}

    def trust_facts(self) -> list[dict[str, Any]]:
        """One row per run for the trust number (ADR-018 section 4.2): `run_id`, `target`,
        `layout_rank` (the `origin_rank` of its last `layout_picked` event, or None),
        `spec_by` (`by` of its last approving spec answer, or None), `result_by` and
        `result_decision` (of its last result answer, or None)."""
        with self._lock:
            runs = self._conn.execute(
                "SELECT id, target FROM runs ORDER BY created_at, rowid"
            ).fetchall()
            picks = self._conn.execute(
                "SELECT run_id, data FROM events WHERE type = 'layout_picked' ORDER BY seq"
            ).fetchall()
            specs = self._conn.execute(
                "SELECT run_id, \"by\" FROM approvals WHERE kind = 'spec'"
                " AND decision = 'approve' ORDER BY id"
            ).fetchall()
            results = self._conn.execute(
                "SELECT run_id, decision, \"by\" FROM approvals WHERE kind = 'result' ORDER BY id"
            ).fetchall()
        rank: dict[str, Any] = {}
        for r in picks:
            rank[str(r[0])] = json.loads(r[1]).get("origin_rank")
        spec_by = {str(r[0]): r[1] for r in specs}
        result = {str(r[0]): (r[1], r[2]) for r in results}
        return [
            {
                "run_id": str(r[0]),
                "target": r[1],
                "layout_rank": rank.get(str(r[0])),
                "spec_by": spec_by.get(str(r[0])),
                "result_decision": result.get(str(r[0]), (None, None))[0],
                "result_by": result.get(str(r[0]), (None, None))[1],
            }
            for r in runs
        ]

    # --- events ---

    @staticmethod
    def _insert_event(
        conn: sqlite3.Connection,
        run_id: str,
        type: str,
        stage: str | None,
        data: dict[str, object],
        dedupe_key: str | None,
        now: str,
    ) -> int | None:
        if type not in EVENT_TYPES:
            raise ValueError(f"unknown event type {type!r}")
        cur = conn.execute(
            "INSERT OR IGNORE INTO events (run_id, at, type, stage, data, dedupe_key)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (run_id, now, type, stage, json.dumps(data), dedupe_key),
        )
        if cur.rowcount == 0:
            return None
        Record._touch(conn, run_id, now)
        return cast(int, cur.lastrowid)

    def append_event(
        self,
        run_id: str,
        type: str,
        stage: str | None,
        data: dict[str, object],
        dedupe_key: str | None = None,
    ) -> int | None:
        """Append one event; return its `seq`, or None when `dedupe_key` was already used."""
        now = self._now()
        with self._tx() as conn:
            return self._insert_event(conn, run_id, type, stage, data, dedupe_key, now)

    def events_after(self, after: int, run_id: str | None = None, limit: int = 500) -> list[Event]:
        sql = "SELECT seq, run_id, at, type, stage, data FROM events WHERE seq > ?"
        params: tuple[Any, ...] = (after,)
        if run_id is not None:
            sql += " AND run_id = ?"
            params += (run_id,)
        sql += " ORDER BY seq LIMIT ?"
        params += (limit,)
        return [
            Event(
                seq=r["seq"],
                run_id=r["run_id"],
                at=from_iso(r["at"]),
                type=r["type"],
                stage=r["stage"],
                data=json.loads(r["data"]),
            )
            for r in self._read(sql, params)
        ]

    def events_of(self, run_id: str, type: str) -> list[Event]:
        """M60 review F2: every event of one type of the run, in `seq` order (no page
        limit, unlike `events_after`)."""
        rows = self._read(
            "SELECT seq, run_id, at, type, stage, data FROM events"
            " WHERE run_id = ? AND type = ? ORDER BY seq",
            (run_id, type),
        )
        return [
            Event(
                seq=r["seq"],
                run_id=r["run_id"],
                at=from_iso(r["at"]),
                type=r["type"],
                stage=r["stage"],
                data=json.loads(r["data"]),
            )
            for r in rows
        ]

    def install_events(self) -> list[tuple[str, dict[str, Any]]]:
        """Every `install` event of every run (ADR-021 section 1, B7), oldest first: the
        run id and the event's data (device kind, model, APK and device sha256, outcome;
        never a serial)."""
        rows = self._read("SELECT run_id, data FROM events WHERE type = 'install' ORDER BY seq")
        return [(str(r["run_id"]), json.loads(r["data"])) for r in rows]

    def icon_jpeg_models(self) -> set[str]:
        """The image models that sent a JPEG for an icon (ADR-021 section 4: the picker
        says so), from every run's `icon` events."""
        rows = self._read("SELECT data FROM events WHERE type = 'icon' ORDER BY seq")
        out: set[str] = set()
        for r in rows:
            data = json.loads(r["data"])
            if data.get("jpeg") is True and isinstance(data.get("model"), str):
                out.add(data["model"])
        return out

    # --- ideas from the phone (schema 5; ADR-007 sections 3-5) ---

    _SOURCE_FIELDS = frozenset(
        {"marker", "etag", "last_poll_at", "last_error", "retry_after", "misses"}
    )

    def idea_source(self, source: str) -> dict[str, Any] | None:
        """The source's row (`baseline`, `marker`, `etag`, `last_poll_at`, `last_error`,
        `retry_after`, `misses` as a dict, `poll_owner`, `poll_until`), or None."""
        rows = self._read("SELECT * FROM idea_sources WHERE source = ?", (source,))
        if not rows:
            return None
        row = dict(rows[0])
        row["misses"] = json.loads(row["misses"]) if row["misses"] else {}
        return row

    def take_poll_lease(self, source: str, owner: str, now: datetime, until: datetime) -> bool:
        """Take the source's poll lease under `BEGIN IMMEDIATE` (so across processes): True
        when it is free, expired, or already `owner`'s; False when another owner holds it."""
        with self._tx() as conn:
            conn.execute("INSERT OR IGNORE INTO idea_sources (source) VALUES (?)", (source,))
            row = conn.execute(
                "SELECT poll_owner, poll_until FROM idea_sources WHERE source = ?", (source,)
            ).fetchone()
            held = row["poll_owner"] is not None and row["poll_owner"] != owner
            if held and row["poll_until"] and from_iso(row["poll_until"]) > now:
                return False
            conn.execute(
                "UPDATE idea_sources SET poll_owner = ?, poll_until = ? WHERE source = ?",
                (owner, to_iso(until), source),
            )
            return True

    def renew_poll_lease(self, source: str, owner: str, until: datetime) -> bool:
        """Extend `owner`'s lease to `until`; False when another owner holds it now."""
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE idea_sources SET poll_until = ? WHERE source = ? AND poll_owner = ?",
                (to_iso(until), source, owner),
            )
            return cur.rowcount == 1

    def release_poll_lease(self, source: str, owner: str) -> None:
        with self._tx() as conn:
            conn.execute(
                "UPDATE idea_sources SET poll_owner = NULL, poll_until = NULL"
                " WHERE source = ? AND poll_owner = ?",
                (source, owner),
            )

    def update_idea_source(self, source: str, **fields: Any) -> None:
        """Set some of `marker`, `etag`, `last_poll_at`, `last_error`, `retry_after` (a
        datetime or None) and `misses` (a dict)."""
        unknown = set(fields) - self._SOURCE_FIELDS
        if unknown:
            raise ValueError(f"unknown idea source fields: {sorted(unknown)}")
        values: list[Any] = []
        for name, value in fields.items():
            if name == "misses":
                value = json.dumps(value) if value else None
            elif isinstance(value, datetime):
                value = to_iso(value)
            values.append(value)
        sets = ", ".join(f"{name} = ?" for name in fields)
        with self._tx() as conn:
            conn.execute("INSERT OR IGNORE INTO idea_sources (source) VALUES (?)", (source,))
            if fields:
                conn.execute(f"UPDATE idea_sources SET {sets} WHERE source = ?", (*values, source))

    def set_baseline(self, source: str, baseline: int) -> int:
        """Fix the source's baseline once; return the stored one (an earlier one wins)."""
        with self._tx() as conn:
            conn.execute("INSERT OR IGNORE INTO idea_sources (source) VALUES (?)", (source,))
            conn.execute(
                "UPDATE idea_sources SET baseline = ? WHERE source = ? AND baseline IS NULL",
                (baseline, source),
            )
            (stored,) = conn.execute(
                "SELECT baseline FROM idea_sources WHERE source = ?", (source,)
            ).fetchone()
            return int(stored)

    def ideas_seen(self, source: str) -> set[tuple[str, str]]:
        """(idea id, path) of every `ideas_in` row of the source."""
        rows = self._read("SELECT idea_id, path FROM ideas_in WHERE source = ?", (source,))
        return {(r["idea_id"], r["path"]) for r in rows}

    def add_idea_in(
        self,
        source: str,
        idea_id: str,
        path: str,
        title: str,
        *,
        at: datetime,
        text: str | None = None,
        skipped_reason: str | None = None,
    ) -> bool:
        """One `ideas_in` row: `pulled` with its text, or `skipped` with a reason. A pulled
        idea's `idea_received` event (run id `IDEAS_RUN_ID`) is written in the same
        transaction. False when the row exists already."""
        state = "pulled" if skipped_reason is None else "skipped"
        now = to_iso(at)
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO ideas_in (source, idea_id, path, title, state,"
                " skipped_reason, received_at, text) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (source, idea_id, path, title, state, skipped_reason, now, text),
            )
            if cur.rowcount == 0:
                return False
            if state == "pulled":
                self._insert_event(
                    conn,
                    IDEAS_RUN_ID,
                    "idea_received",
                    None,
                    {"idea_id": idea_id, "title": title},
                    f"idea:{source}:{idea_id}:{path}",
                    self._now(),
                )
            return True

    def ideas_in(self, source: str, limit: int = 50) -> list[dict[str, Any]]:
        """The source's latest rows, newest first: `idea_id`, `title`, `state`, `run_id`,
        `skipped_reason`, `received_at`, plus `path` and `started_by`."""
        rows = self._read(
            "SELECT idea_id, path, title, state, run_id, skipped_reason, received_at,"
            " started_by FROM ideas_in WHERE source = ? ORDER BY id DESC LIMIT ?",
            (source, limit),
        )
        return [dict(r) for r in rows]

    def idea_text(self, source: str, idea_id: str) -> str:
        """The stored text of the idea's newest row ("" when none)."""
        rows = self._read(
            "SELECT text FROM ideas_in WHERE source = ? AND idea_id = ? ORDER BY id DESC LIMIT 1",
            (source, idea_id),
        )
        return str(rows[0]["text"] or "") if rows else ""

    def idea_rows(self, source: str, idea_id: str) -> list[dict[str, Any]]:
        """Every row of the idea (a reused number may have several), newest first."""
        rows = self._read(
            "SELECT idea_id, path, title, state, run_id FROM ideas_in"
            " WHERE source = ? AND idea_id = ? ORDER BY id DESC",
            (source, idea_id),
        )
        return [dict(r) for r in rows]

    # --- marking an idea done in the ideas repo (schema 9, ADR-033) ---

    def idea_of_run(self, run_id: str) -> dict[str, str] | None:
        """The run's recorded intake (ADR-007): `source` (`github:owner/name` or `folder`),
        `idea_id` (normalised) and `path` (the spec path in `ideas.db`) of the `ideas_in`
        row that started it; None for a typed run or a follow-up."""
        rows = self._read(
            "SELECT source, idea_id, path FROM ideas_in WHERE run_id = ? ORDER BY id LIMIT 1",
            (run_id,),
        )
        if not rows:
            return None
        return {k: str(rows[0][k]) for k in ("source", "idea_id", "path")}

    def ask_mark_done(self, run_id: str, source: str, idea_id: str) -> bool:
        """Open the question for `run_id` (state `asked`); False when it already has a row
        (a run is asked once)."""
        now = self._now()
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO mark_done"
                " (run_id, source, idea_id, state, asked_at, updated_at)"
                " VALUES (?, ?, ?, 'asked', ?, ?)",
                (run_id, source, idea_id, now, now),
            )
            return cur.rowcount == 1

    def mark_done_row(self, run_id: str) -> dict[str, Any] | None:
        rows = self._read("SELECT * FROM mark_done WHERE run_id = ?", (run_id,))
        return dict(rows[0]) if rows else None

    def set_mark_done(
        self,
        run_id: str,
        state: str,
        *,
        from_states: tuple[str, ...],
        by: str | None = None,
        error: str | None = None,
        commit: str | None = None,
        stale_before: str | None = None,
        attempt: str | None = None,
    ) -> bool:
        """Move the row to `state` only from one of `from_states` (or from `writing` last
        updated before `stale_before`: a process that died mid-write). With `attempt`, only
        while the row still belongs to that attempt (a write taken over as stale cannot
        finish the attempt that took it over). False when the row was in no such state:
        another answer got there first."""
        now = self._now()
        marks = ", ".join("?" for _ in from_states)
        sql = (
            'UPDATE mark_done SET state = ?, updated_at = ?, "by" = COALESCE(?, "by"),'
            " error = ?, commit_sha = COALESCE(?, commit_sha)"
            f" WHERE run_id = ? AND (state IN ({marks})"
        )
        params: tuple[Any, ...] = (state, now, by, error, commit, run_id, *from_states)
        if stale_before is not None:
            sql += " OR (state = 'writing' AND updated_at < ?)"
            params += (stale_before,)
        sql += ")"
        if attempt is not None:
            sql += " AND attempt = ?"
            params += (attempt,)
        with self._tx() as conn:
            return conn.execute(sql, params).rowcount == 1

    def claim_mark_done(
        self,
        run_id: str,
        source: str,
        idea_id: str,
        state: str,
        *,
        stale_before: str,
        by: str | None = None,
        attempt: str | None = None,
        decision: str | None = None,
        ref: str | None = None,
    ) -> bool:
        """One transaction (M56 review): open the question if the run was never asked
        (E5); move it from `asked` or `failed` (or a stale `writing`) to `state` (`writing`
        owned by `attempt`, or `declined`); with `decision`, record the `mark_done` approval
        for `ref` and its `approval_given` event; for `declined`, the `mark_done` event.
        False, with nothing recorded, when another answer got there first."""
        now = self._now()
        try:
            with self._tx() as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO mark_done"
                    " (run_id, source, idea_id, state, asked_at, updated_at)"
                    " VALUES (?, ?, ?, 'asked', ?, ?)",
                    (run_id, source, idea_id, now, now),
                )
                cur = conn.execute(
                    'UPDATE mark_done SET state = ?, updated_at = ?, "by" = COALESCE(?, "by"),'
                    " error = NULL, commit_sha = NULL, attempt = ?"
                    " WHERE run_id = ? AND (state IN ('asked', 'failed')"
                    " OR (state = 'writing' AND updated_at < ?))",
                    (state, now, by, attempt, run_id, stale_before),
                )
                if cur.rowcount != 1:
                    raise _Lost
                if decision is not None:
                    self._insert_approval(
                        conn, run_id, "mark_done", decision, by or "unknown", now, None, ref
                    )
                    data: dict[str, object] = {"kind": "mark_done", "decision": decision}
                    data["by"] = by
                    self._insert_event(conn, run_id, "approval_given", None, data, None, now)
                if state == "declined":
                    outcome: dict[str, object] = {"outcome": "declined"}
                    self._insert_event(conn, run_id, "mark_done", None, outcome, None, now)
        except _Lost:
            return False
        return True

    def note_mark_done_commit(self, run_id: str, attempt: str, commit: str) -> bool:
        """Keep the commit `attempt` made before it moves `main` (M56 review): a reply lost
        after the ref update leaves a trace of what may have landed."""
        now = self._now()
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE mark_done SET commit_sha = ?, updated_at = ?"
                " WHERE run_id = ? AND state = 'writing' AND attempt = ?",
                (commit, now, run_id, attempt),
            )
            return cur.rowcount == 1

    def mark_done_open(
        self, source: str, app_id: str | None = None, stale_before: str | None = None
    ) -> list[dict[str, Any]]:
        """Open questions of runs from `source`, of one app or all: `asked` and `failed`
        (and `writing` last updated before `stale_before`). Each: `run_id`, `app_id`,
        `title` (the app's), `idea_id`, `state`, `updated_at`."""
        rows = self._read(
            "SELECT m.run_id, r.app_id, a.title, m.idea_id, m.state, m.updated_at"
            " FROM mark_done m JOIN runs r ON r.id = m.run_id"
            " LEFT JOIN apps a ON a.id = r.app_id"
            " WHERE m.source = ? AND (? IS NULL OR r.app_id = ?) AND r.status = 'delivered'"
            " AND (m.state IN ('asked', 'failed')"
            " OR (m.state = 'writing' AND m.updated_at < COALESCE(?, '')))",
            (source, app_id, app_id, stale_before),
        )
        return [dict(r) for r in rows]

    def mark_done_offers(self, source: str, app_id: str) -> list[dict[str, Any]]:
        """Delivered runs of the app that came from `source` and were never asked (runs
        delivered before ADR-033): `run_id`, `idea_id`, `updated_at`."""
        rows = self._read(
            "SELECT r.id AS run_id, i.idea_id, r.updated_at FROM runs r"
            " JOIN ideas_in i ON i.run_id = r.id"
            " WHERE r.app_id = ? AND r.status = 'delivered' AND i.source = ?"
            " AND NOT EXISTS (SELECT 1 FROM mark_done m WHERE m.run_id = r.id)",
            (app_id, source),
        )
        return [dict(r) for r in rows]

    def create_idea_run(
        self,
        run_id: str,
        source: str,
        idea_id: str,
        path: str,
        caps: Caps,
        *,
        at: datetime,
        by: str,
        model_server: Mapping[str, str] | None = None,
        daily_cap: tuple[int, datetime] | None = None,
        stage_tiers: Mapping[str, str] | None = None,
    ) -> bool:
        """In one transaction: the `runs` row (idea = the stored text, `source` the phone's,
        claimed by this process and thread), its app (origin = that source; ADR-013 section
        1) and `ideas_in.run_id`. False, writing nothing,
        when the idea is not `pulled` or already has a run (ADR-007 section 3).

        `daily_cap` (limit, start of the day): the source's `auto` starts since then are
        counted in the same transaction; at the limit `DailyCapReachedError`, writing
        nothing (so two pollers cannot pass the cap)."""
        now = self._now()
        pid, started, thread = _owner()
        stored = None if model_server is None else json.dumps(dict(model_server))
        with self._tx() as conn:
            row = conn.execute(
                "SELECT title, text FROM ideas_in WHERE source = ? AND idea_id = ? AND path = ?"
                " AND state = 'pulled' AND run_id IS NULL",
                (source, idea_id, path),
            ).fetchone()
            if row is None:
                return False
            if daily_cap is not None:
                limit, since = daily_cap
                if self._autos_since(conn, source, since) >= limit:
                    raise DailyCapReachedError(source)
            phone = json.dumps({"kind": "phone", "idea_id": idea_id, "title": row["title"]})
            app_id = self._insert_app(conn, run_id, row["text"] or "", phone, now)
            conn.execute(
                "INSERT INTO runs (id, idea, created_at, updated_at, status, caps, model_server,"
                " source, owner_pid, owner_started, owner_thread, app_id, kind, stage_tiers)"
                " VALUES (?, ?, ?, ?, 'running', ?, ?, ?, ?, ?, ?, ?, 'new', ?)",
                (
                    run_id,
                    row["text"] or "",
                    now,
                    now,
                    json.dumps(caps.to_dict()),
                    stored,
                    phone,
                    pid,
                    started,
                    thread,
                    app_id,
                    _tiers_json(stage_tiers),
                ),
            )
            self._app_changed(conn, app_id, now)
            conn.execute(
                "UPDATE ideas_in SET run_id = ?, started_by = ?, started_at = ?"
                " WHERE source = ? AND idea_id = ? AND path = ?",
                (run_id, by, to_iso(at), source, idea_id, path),
            )
            return True

    @staticmethod
    def _autos_since(conn: sqlite3.Connection, source: str, since: datetime) -> int:
        """The source's runs auto-start began at or after `since`: ideas and requests
        together (ADR-013 section 4), on the caller's connection (in its transaction)."""
        rows = conn.execute(
            "SELECT started_at FROM ideas_in WHERE source = ? AND started_by = 'auto'"
            " UNION ALL SELECT started_at FROM requests_in WHERE source = ?"
            " AND started_by = 'auto'",
            (source, source),
        ).fetchall()
        return sum(1 for r in rows if r[0] and from_iso(r[0]) >= since)

    def auto_started_since(self, source: str, since: datetime) -> int:
        """How many of the source's runs auto-start began at or after `since`, ideas and
        requests together."""
        with self._lock:
            return self._autos_since(self._conn, source, since)

    def open_idea_runs(self, source: str) -> list[str]:
        """Runs started from the source's ideas, then follow-up runs of any source (ADR-013
        section 2), that are neither finished nor waiting (`running` or `interrupted`): the
        candidates for a run with no checkpoint."""
        rows = self._read(
            "SELECT i.run_id FROM ideas_in i JOIN runs r ON r.id = i.run_id"
            " WHERE i.source = ? AND r.status IN ('running', 'interrupted') ORDER BY i.id",
            (source,),
        )
        out = [str(r["run_id"]) for r in rows]
        return out + [r for r in self.open_follow_ups() if r not in out]

    def build_ran(self, run_id: str) -> bool:
        """True when the run's `build` stage got past its cap check at least once (a
        stage row whose outcome is not `capped`: finished, failed or still open), so the
        builder may have touched the workspace."""
        rows = self._read(
            "SELECT 1 FROM stages WHERE run_id = ? AND stage = 'build'"
            " AND (outcome IS NULL OR outcome != 'capped') LIMIT 1",
            (run_id,),
        )
        return bool(rows)

    def open_follow_ups(self) -> list[str]:
        """Follow-up runs of any source (`runs.kind` not `new`) that are `running` or
        `interrupted`, oldest first: the candidates for a run with no checkpoint, recovered
        at engine start whatever the ideas source (ADR-013 section 2)."""
        rows = self._read(
            "SELECT id FROM runs WHERE kind IS NOT NULL AND kind != 'new'"
            " AND status IN ('running', 'interrupted') ORDER BY created_at, rowid"
        )
        return [str(r["id"]) for r in rows]

    # --- requests from the phone (schema 7; ADR-013 section 4) ---

    def request_baseline(self, source: str) -> int | None:
        """The highest `bugs.id` at the first poll that saw the table, or None."""
        rows = self._read("SELECT baseline FROM request_sources WHERE source = ?", (source,))
        return None if not rows or rows[0][0] is None else int(rows[0][0])

    def set_request_baseline(self, source: str, baseline: int) -> int:
        """Fix the source's request baseline once; return the stored one (an earlier one
        wins)."""
        with self._tx() as conn:
            conn.execute("INSERT OR IGNORE INTO request_sources (source) VALUES (?)", (source,))
            conn.execute(
                "UPDATE request_sources SET baseline = ? WHERE source = ? AND baseline IS NULL",
                (baseline, source),
            )
            (stored,) = conn.execute(
                "SELECT baseline FROM request_sources WHERE source = ?", (source,)
            ).fetchone()
            return int(stored)

    def app_for_idea(self, source: str, idea_id: str) -> str | None:
        """The app of the newest run started from the source's idea, or None."""
        rows = self._read(
            "SELECT r.app_id FROM ideas_in i JOIN runs r ON r.id = i.run_id"
            " WHERE i.source = ? AND i.idea_id = ? AND r.app_id IS NOT NULL"
            " ORDER BY i.id DESC LIMIT 1",
            (source, idea_id),
        )
        return str(rows[0][0]) if rows else None

    def add_request_in(
        self,
        source: str,
        bug_id: int,
        *,
        idea_id: str,
        app_id: str,
        kind: str,
        text: str,
        title: str,
        reported_on: str | None,
        at: datetime,
    ) -> bool:
        """One `requests_in` row, once per (source, bug id) (`INSERT OR IGNORE`), and the
        app's `app_changed` event in the same transaction. False when it exists already."""
        if kind not in FOLLOW_UP_KINDS:
            raise ValueError("kind must be feature or fix")
        now = self._now()
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO requests_in (source, bug_id, idea_id, app_id, kind, text,"
                " title, reported_on, pulled_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (source, bug_id, idea_id, app_id, kind, text, title, reported_on, to_iso(at)),
            )
            if cur.rowcount == 0:
                return False
            self._app_changed(conn, app_id, now)
            return True

    def request(self, request_id: int) -> dict[str, Any] | None:
        """One `requests_in` row as a dict (`id`, `source`, `bug_id`, `idea_id`, `app_id`,
        `kind`, `text`, `title`, `reported_on`, `pulled_at`, `run_id`, `started_by`,
        `started_at`), or None."""
        rows = self._read("SELECT * FROM requests_in WHERE id = ?", (request_id,))
        return dict(rows[0]) if rows else None

    def requests_of(self, app_id: str) -> list[dict[str, Any]]:
        """The app's waiting requests (not started), oldest first: `request_id`, `kind`,
        `title`, `reported_on` (ADR-013 section 5)."""
        rows = self._read(
            "SELECT id AS request_id, kind, title, reported_on FROM requests_in"
            " WHERE app_id = ? AND run_id IS NULL ORDER BY id",
            (app_id,),
        )
        return [dict(r) for r in rows]

    def waiting_counts(self) -> dict[str, int]:
        """Waiting requests per app id (apps with none are left out)."""
        rows = self._read(
            "SELECT app_id, COUNT(*) FROM requests_in WHERE run_id IS NULL"
            " AND app_id IS NOT NULL GROUP BY app_id"
        )
        return {str(r[0]): int(r[1]) for r in rows}

    def waiting_requests(self, source: str) -> list[dict[str, Any]]:
        """The source's waiting requests, oldest first, with their app's derived state:
        `request_id`, `app_id`, `app_state`."""
        rows = self._read(
            "SELECT q.id AS request_id, q.app_id, " + self._APP_STATE_SQL + " AS app_state"
            " FROM requests_in q JOIN apps a ON a.id = q.app_id"
            " WHERE q.source = ? AND q.run_id IS NULL ORDER BY q.id",
            (source,),
        )
        return [dict(r) for r in rows]

    # --- the dashboard (M23, ADR-026): reads only, each query on an index ---

    OUTSTANDING_RUNS_SQL = (
        "SELECT r.id AS run_id, r.app_id, a.title, r.idea, r.status, r.stop_reason,"
        " r.updated_at, r.owner_pid, r.owner_started, e.data AS wait_data, e.at AS wait_at"
        " FROM runs r LEFT JOIN apps a ON a.id = r.app_id"
        " LEFT JOIN events e ON e.seq = (SELECT MAX(x.seq) FROM events x"
        "   WHERE x.run_id = r.id AND x.type = 'waiting_for_approval')"
        " WHERE r.status IN ('waiting', 'interrupted', 'running', 'stopped')"
        " AND (r.status != 'stopped' OR r.stop_reason = ?)"
        " AND (? IS NULL OR r.app_id = ?)"
    )
    STARTABLE_REQUESTS_SQL = (
        "SELECT q.id AS request_id, q.app_id, a.title AS app_title, q.kind, q.title, q.text,"
        " q.pulled_at FROM requests_in q JOIN apps a ON a.id = q.app_id"
        " WHERE q.run_id IS NULL AND (? IS NULL OR q.app_id = ?)"
        " AND NOT EXISTS (SELECT 1 FROM runs x WHERE x.app_id = q.app_id AND {busy})"
        " AND (SELECT d.commit_sha FROM runs d WHERE d.app_id = q.app_id"
        "   AND d.status = 'delivered' ORDER BY d.created_at DESC, d.rowid DESC LIMIT 1)"
        "   IS NOT NULL"
    )
    RUNS_SINCE_SQL = (
        "SELECT r.id AS run_id, r.created_at, r.status,"
        " (SELECT MAX(e.at) FROM events e WHERE e.run_id = r.id AND e.type = 'run_finished')"
        "   AS finished_at"
        " FROM runs r WHERE r.created_at >= ?"
    )
    CALLS_SINCE_SQL = (
        "SELECT at, cost_usd, cost_status, input_tokens, output_tokens FROM model_calls"
        " WHERE at >= ?"
    )

    def outstanding_runs(self, app_id: str | None = None) -> list[dict[str, Any]]:
        """Runs a person may have to act on, of one app or all: `waiting`, `interrupted`,
        `running` (the caller checks its owner is gone) and `stopped` by the daily taste
        cap. Each: `run_id`, `app_id`, `title` (the app's, None without one), `idea`,
        `status`, `stop_reason`, `updated_at`, `owner_alive` (a live process holds it), and
        `wait_data` and `wait_at` of the run's latest `waiting_for_approval` event (None
        without)."""
        rows = self._read(self.OUTSTANDING_RUNS_SQL, (TASTE_CAP_REASON, app_id, app_id))
        out: list[dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            item["wait_data"] = json.loads(r["wait_data"]) if r["wait_data"] else None
            pid, started = item.pop("owner_pid"), item.pop("owner_started")
            # as `claim`: the owner is gone when its pid is not alive with its start time
            item["owner_alive"] = (
                pid is not None and started is not None and process_start(int(pid)) == started
            )
            out.append(item)
        return out

    def startable_request_rows(self, app_id: str | None = None) -> list[dict[str, Any]]:
        """Requests from the phone not started yet whose app would take them now (as
        `create_follow_up` checks: not busy, its latest delivered run has a commit), of
        one app or all: `request_id`, `app_id`, `app_title`, `kind`, `title`, `text`,
        `pulled_at`. The caller checks the text (`follow_up_input_refusal`)."""
        sql = self.STARTABLE_REQUESTS_SQL.format(busy=self._BUSY_RUN_SQL)
        return [dict(r) for r in self._read(sql, (app_id, app_id))]

    def runs_created_since(self, since: datetime) -> list[dict[str, Any]]:
        """Runs created at or after `since`: `run_id`, `created_at`, `status`, and
        `finished_at`, the time of its latest `run_finished` event (None without one)."""
        return [dict(r) for r in self._read(self.RUNS_SINCE_SQL, (to_iso(since),))]

    def calls_since(self, since: datetime) -> list[dict[str, Any]]:
        """Every `model_calls` row booked at or after `since` (a connection test's
        included): `at`, `cost_usd` (None: unknown), `cost_status`, `input_tokens`,
        `output_tokens`."""
        return [dict(r) for r in self._read(self.CALLS_SINCE_SQL, (to_iso(since),))]

    def app_titles(self) -> dict[str, str]:
        """Every app's title by id."""
        return {str(r[0]): str(r[1]) for r in self._read("SELECT id, title FROM apps")}

    def app_count(self) -> int:
        return int(self._read("SELECT COUNT(*) FROM apps")[0][0])

    # --- apps (schema 7; ADR-013 sections 1, 2) ---

    _BUSY_RUN_SQL = (
        "(x.status IN ('running', 'waiting', 'interrupted') OR"
        f" (x.status = 'stopped' AND x.stop_reason = '{TASTE_CAP_REASON}'))"
    )
    _APP_STATE_SQL = (
        f"CASE WHEN EXISTS (SELECT 1 FROM runs x WHERE x.app_id = a.id AND {_BUSY_RUN_SQL})"
        " THEN 'building'"
        " WHEN EXISTS (SELECT 1 FROM runs x WHERE x.app_id = a.id AND x.status = 'delivered')"
        " THEN 'delivered' ELSE 'stopped' END"
    )
    _LATEST_DELIVERED_SQL = (
        "SELECT id, commit_sha, target FROM runs WHERE app_id = ? AND status = 'delivered'"
        " ORDER BY created_at DESC, rowid DESC LIMIT 1"
    )

    def apps(self) -> list[dict[str, Any]]:
        """Every app, newest `updated_at` first: `app_id`, `title`, `state` (derived),
        `runs` (count), `last_cost_usd` and `unknown_calls` (of its latest run),
        `updated_at` (ISO). M57 V4 (the Apps table): `created_at`, `last_run_at` (the
        latest run's `created_at`, None without runs) and `target` (the latest run's that
        recorded one, None when none did)."""
        rows = self._read(
            "SELECT a.id, a.title, a.created_at, a.updated_at, "
            + self._APP_STATE_SQL
            + " AS state,"
            " (SELECT COUNT(*) FROM runs x WHERE x.app_id = a.id) AS runs,"
            " (SELECT x.id FROM runs x WHERE x.app_id = a.id"
            "   ORDER BY x.created_at DESC, x.rowid DESC LIMIT 1) AS last_run,"
            " (SELECT x.created_at FROM runs x WHERE x.app_id = a.id"
            "   ORDER BY x.created_at DESC, x.rowid DESC LIMIT 1) AS last_run_at,"
            " (SELECT x.target FROM runs x WHERE x.app_id = a.id AND x.target IS NOT NULL"
            "   ORDER BY x.created_at DESC, x.rowid DESC LIMIT 1) AS target"
            " FROM apps a ORDER BY a.updated_at DESC, a.rowid DESC"
        )
        out: list[dict[str, Any]] = []
        for r in rows:
            cost, unknown = 0.0, 0
            if r["last_run"] is not None:
                cost, unknown = self._run_cost(str(r["last_run"]))
            out.append(
                {
                    "app_id": r["id"],
                    "title": r["title"],
                    "state": r["state"],
                    "runs": int(r["runs"]),
                    "last_cost_usd": cost,
                    "unknown_calls": unknown,
                    "updated_at": r["updated_at"],
                    "created_at": r["created_at"],
                    "last_run_at": r["last_run_at"],
                    "target": r["target"],
                }
            )
        return out

    def _run_cost(self, run_id: str) -> tuple[float, int]:
        known, unknown = self._read(
            "SELECT COALESCE(SUM(cost_usd), 0.0), COUNT(*) - COUNT(cost_usd)"
            " FROM model_calls WHERE run_id = ?",
            (run_id,),
        )[0]
        return float(known), int(unknown)

    def app(self, app_id: str) -> dict[str, Any] | None:
        """One app: `app_id`, `title`, `state`, the latest delivered run's `head` (commit),
        `delivered_run` (id) and `target`, `workspace` (the folder's name), `origin`,
        `created_at`, `updated_at`; None when unknown."""
        rows = self._read(
            "SELECT a.*, " + self._APP_STATE_SQL + " AS state FROM apps a WHERE a.id = ?",
            (app_id,),
        )
        if not rows:
            return None
        r = rows[0]
        latest = self._read(self._LATEST_DELIVERED_SQL, (app_id,))
        delivered = latest[0] if latest else None
        return {
            "app_id": r["id"],
            "title": r["title"],
            "state": r["state"],
            "head": delivered["commit_sha"] if delivered is not None else None,
            "delivered_run": delivered["id"] if delivered is not None else None,
            "target": delivered["target"] if delivered is not None else None,
            "workspace": r["workspace"],
            "origin": json.loads(r["origin"]) if r["origin"] else None,
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        }

    def app_search_texts(self) -> list[tuple[str, str, str, str]]:
        """For search (M26): each run with an app as (app id, run id, its idea and request
        joined, its `updated_at`), newest first. Read only."""
        rows = self._read(
            "SELECT app_id, id, idea, request, updated_at FROM runs WHERE app_id IS NOT NULL"
            " ORDER BY created_at DESC, rowid DESC"
        )
        return [
            (
                str(r["app_id"]),
                str(r["id"]),
                f"{r['idea'] or ''}\n{r['request'] or ''}",
                str(r["updated_at"]),
            )
            for r in rows
        ]

    def search_marker(self) -> tuple[Any, ...]:
        """A cheap change marker for search's app index (M26), in one query: the last
        event's seq and the number of runs (primary keys), and the apps' count, latest
        `updated_at` and titles (a handful of rows). A run that moves appends an event."""
        row = self._read(
            "SELECT (SELECT MAX(seq) FROM events), (SELECT COUNT(*) FROM runs),"
            " (SELECT COUNT(*) FROM apps), (SELECT MAX(updated_at) FROM apps),"
            " (SELECT group_concat(title, char(31)) FROM apps)"
        )[0]
        return tuple(row)

    def app_runs(self, app_id: str) -> list[RunSummary]:
        """The app's runs, newest first."""
        rows = self._read(
            self._SUMMARY_SQL + " WHERE r.app_id = ? ORDER BY r.created_at DESC, r.rowid DESC",
            (app_id,),
        )
        return [self._summary(r) for r in rows]

    def app_of(self, run_id: str) -> str | None:
        rows = self._read("SELECT app_id FROM runs WHERE id = ?", (run_id,))
        if not rows:
            raise RunNotFoundError(run_id)
        return None if rows[0]["app_id"] is None else str(rows[0]["app_id"])

    def set_app_title(self, run_id: str, title: str) -> bool:
        """The app's title from the spec of its `new` run (ADR-013 section 1); a follow-up
        never renames its app. True when the title changed."""
        title = app_title(title, SPEC_TITLE_CHARS)
        if not title:
            return False
        now = self._now()
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE apps SET title = ? WHERE title != ? AND id = (SELECT app_id FROM runs"
                " WHERE id = ? AND kind = 'new')",
                (title, title, run_id),
            )
            if cur.rowcount == 0:
                return False
            self._touch(conn, run_id, now)
            self._app_changed(conn, self._app_of(conn, run_id), now)
            return True

    def set_commit(self, run_id: str, commit: str) -> None:
        """`runs.commit_sha`: the delivered commit (`Engine._after` on delivery)."""
        now = self._now()
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE runs SET commit_sha = ? WHERE id = ? AND commit_sha IS NOT ?",
                (commit, run_id, commit),
            )
            if cur.rowcount:
                self._touch(conn, run_id, now)
                self._app_changed(conn, self._app_of(conn, run_id), now)

    def commit_of(self, run_id: str) -> str | None:
        rows = self._read("SELECT commit_sha FROM runs WHERE id = ?", (run_id,))
        if not rows:
            raise RunNotFoundError(run_id)
        return rows[0]["commit_sha"]

    def kind(self, run_id: str) -> str:
        """The run's kind: `new`, `feature` or `fix`."""
        rows = self._read("SELECT kind FROM runs WHERE id = ?", (run_id,))
        if not rows:
            raise RunNotFoundError(run_id)
        return str(rows[0]["kind"] or "new")

    def first_input(self, run_id: str) -> dict[str, Any] | None:
        """A follow-up's frozen part of its first input (ADR-013 section 2), or None."""
        rows = self._read("SELECT first_input FROM runs WHERE id = ?", (run_id,))
        if not rows:
            raise RunNotFoundError(run_id)
        raw = rows[0]["first_input"]
        return None if raw is None else cast(dict[str, Any], json.loads(raw))

    def uncommitted_delivered_runs(self) -> list[str]:
        """Delivered runs with no `commit_sha` (old runs before schema 7), oldest first:
        the candidates for the backfill from their checkpoints."""
        rows = self._read(
            "SELECT id FROM runs WHERE status = 'delivered' AND commit_sha IS NULL"
            " ORDER BY created_at, rowid"
        )
        return [str(r["id"]) for r in rows]

    def follow_up_basis(self, app_id: str) -> dict[str, Any]:
        """What a follow-up of the app is built on: `workspace` (the folder's name),
        `run_id` and `head` of its latest delivered run (None when there is none).
        `AppNotFoundError` when unknown. Read before `create_follow_up`, which checks
        again."""
        rows = self._read("SELECT workspace FROM apps WHERE id = ?", (app_id,))
        if not rows:
            raise AppNotFoundError(app_id)
        latest = self._read(self._LATEST_DELIVERED_SQL, (app_id,))
        return {
            "workspace": str(rows[0]["workspace"]),
            "run_id": str(latest[0]["id"]) if latest else None,
            "head": latest[0]["commit_sha"] if latest else None,
        }

    def reserve_restart(self, run_id: str) -> None:
        """M60 review F1: in one transaction, a stopped run becomes `running` again for its
        restart, unless another run of its app is busy (`_BUSY_RUN_SQL`, the check
        `create_follow_up` makes): then `RunNotResumableError` and nothing changes. Its stop
        reason stays until the graph runs. Once it is `running`, no follow-up of its app can
        start (`APP_BUSY`)."""
        now = self._now()
        with self._tx() as conn:
            row = conn.execute("SELECT status, app_id FROM runs WHERE id = ?", (run_id,)).fetchone()
            if row is None:
                raise RunNotFoundError(run_id)
            if row["status"] != "stopped":
                raise RunNotResumableError(f"a {row['status']} run is not restarted")
            if row["app_id"] is not None:
                other = conn.execute(
                    f"SELECT 1 FROM runs x WHERE x.app_id = ? AND x.id != ?"
                    f" AND {self._BUSY_RUN_SQL} LIMIT 1",
                    (row["app_id"], run_id),
                ).fetchone()
                if other is not None:
                    raise RunNotResumableError("another run of this app is going")
            conn.execute(
                "UPDATE runs SET status = 'running', updated_at = ? WHERE id = ?", (now, run_id)
            )
            self._touch(conn, run_id, now)
            self._app_changed(conn, row["app_id"], now)

    def create_follow_up(
        self,
        run_id: str,
        app_id: str,
        request: str,
        kind: str,
        caps: Caps,
        *,
        basis_run: str | None,
        first_input: Mapping[str, Any] | None,
        model_server: Mapping[str, str] | None = None,
        source: Mapping[str, Any] | None = None,
        request_id: int | None = None,
        by: str = "person",
        at: datetime | None = None,
        daily_cap: tuple[int, datetime] | None = None,
        stage_tiers: Mapping[str, str] | None = None,
    ) -> None:
        """In one transaction, check and insert (ADR-013 section 2): `AppNotFoundError` for
        an unknown app; `FollowUpRefusedError` with its reason, writing nothing, for a wrong
        kind, an empty or over-long request, a busy app, an app with no delivered run, or
        no recorded commit. `basis_run` is the latest delivered run the caller built
        `first_input` from; when it is no longer the latest, the app has changed under the
        caller: refused as busy. The run row (idea = the request) is claimed by this process
        and thread.

        `request_id`: the run starts a waiting request of the app (ADR-013 section 4); in
        the same transaction its `run_id`, `started_by` (`by`) and `started_at` (`at`) are
        set. `RequestNotFoundError` when the app has no such request; refused with
        `"request already started"` when it has a run. `daily_cap` (limit, start of the
        day): the request's source's `auto` starts, ideas and requests together, are
        counted here; at the limit `DailyCapReachedError`, writing nothing."""
        now = self._now()
        pid, started, thread = _owner()
        stored = None if model_server is None else json.dumps(dict(model_server))
        with self._tx() as conn:
            if conn.execute("SELECT 1 FROM apps WHERE id = ?", (app_id,)).fetchone() is None:
                raise AppNotFoundError(app_id)
            queued = None
            if request_id is not None:
                queued = conn.execute(
                    "SELECT source, run_id FROM requests_in WHERE id = ? AND app_id = ?",
                    (request_id, app_id),
                ).fetchone()
                if queued is None:
                    raise RequestNotFoundError(request_id)
                if queued["run_id"] is not None:
                    raise FollowUpRefusedError(REQUEST_STARTED)
            reason = follow_up_input_refusal(request, kind)
            if reason is not None:
                raise FollowUpRefusedError(reason)
            busy = conn.execute(
                f"SELECT 1 FROM runs x WHERE x.app_id = ? AND {self._BUSY_RUN_SQL} LIMIT 1",
                (app_id,),
            ).fetchone()
            if busy is not None:
                raise FollowUpRefusedError(APP_BUSY)
            latest = conn.execute(self._LATEST_DELIVERED_SQL, (app_id,)).fetchone()
            if latest is None:
                raise FollowUpRefusedError(NO_DELIVERED_RUN)
            if not latest["commit_sha"]:
                raise FollowUpRefusedError(NO_COMMIT)
            if latest["id"] != basis_run or first_input is None:
                raise FollowUpRefusedError(APP_BUSY)
            if queued is not None and daily_cap is not None:
                limit, since = daily_cap
                if self._autos_since(conn, str(queued["source"]), since) >= limit:
                    raise DailyCapReachedError(str(queued["source"]))
            conn.execute(
                "INSERT INTO runs (id, idea, created_at, updated_at, status, caps, model_server,"
                " source, owner_pid, owner_started, owner_thread, app_id, kind, request,"
                " first_input, stage_tiers)"
                " VALUES (?, ?, ?, ?, 'running', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    request,
                    now,
                    now,
                    json.dumps(caps.to_dict()),
                    stored,
                    None if source is None else json.dumps(dict(source)),
                    pid,
                    started,
                    thread,
                    app_id,
                    kind,
                    request,
                    json.dumps(dict(first_input)),
                    _tiers_json(stage_tiers),
                ),
            )
            if request_id is not None:
                conn.execute(
                    "UPDATE requests_in SET run_id = ?, started_by = ?, started_at = ?"
                    " WHERE id = ? AND run_id IS NULL",
                    (run_id, by, now if at is None else to_iso(at), request_id),
                )
            self._touch(conn, run_id, now)
            self._app_changed(conn, app_id, now)

    # --- summaries ---

    _SUMMARY_SQL = (
        "SELECT r.id, r.created_at, r.updated_at, r.status, r.stop_reason, r.source,"
        " r.app_id, r.kind, r.request, r.idea,"
        " (SELECT s.stage FROM stages s WHERE s.run_id = r.id"
        "   ORDER BY (s.ended_at IS NULL) DESC, s.id DESC LIMIT 1) AS current_stage,"
        " (SELECT COALESCE(SUM(m.cost_usd), 0.0) FROM model_calls m WHERE m.run_id = r.id)"
        "   AS cost,"
        " (SELECT COUNT(*) FROM model_calls m WHERE m.run_id = r.id AND m.cost_usd IS NULL)"
        "   AS unknown"
        " FROM runs r"
    )

    @staticmethod
    def _summary(r: sqlite3.Row) -> RunSummary:
        return RunSummary(
            run_id=r["id"],
            created_at=from_iso(r["created_at"]),
            updated_at=from_iso(r["updated_at"]),
            status=r["status"],
            stop_reason=r["stop_reason"],
            current_stage=r["current_stage"],
            cost_known_usd=float(r["cost"]),
            unknown_calls=int(r["unknown"]),
            source=json.loads(r["source"]) if r["source"] else {"kind": "typed"},
            app_id=r["app_id"],
            kind=r["kind"] or "new",
            idea=r["idea"],
            request=r["request"],
        )

    def runs(self) -> list[RunSummary]:
        """Newest first."""
        rows = self._read(self._SUMMARY_SQL + " ORDER BY r.created_at DESC, r.rowid DESC")
        return [self._summary(r) for r in rows]

    def run(self, run_id: str) -> RunSummary | None:
        rows = self._read(self._SUMMARY_SQL + " WHERE r.id = ?", (run_id,))
        return self._summary(rows[0]) if rows else None


SETTINGS_TEST = "settings-test"
"""`run_id` and `stage` of a connection test's `model_calls` row (ADR-004 10.5)."""


class SettingsTestSink:
    """A `types.CallSink` for the connection test (ADR-004 10.5): no budget lookup; one
    `model_calls` row with `run_id` and `stage` "settings-test", round 0, attempt 0, and no
    event (it is not a run)."""

    def __init__(self, record: Record) -> None:
        self.record = record

    def budget(self) -> str | None:
        return None

    def book(self, call: ModelCallRecord) -> None:
        self.record._book(SETTINGS_TEST, SETTINGS_TEST, 0, 0, call, write_event=False)


class RecordSink:
    """A `types.CallSink` for one stage attempt. `budget()` runs
    `caps.check_budget(record.caps(run), record.usage(run))` through the module, so a
    switch-off plugin can patch it; `book()` writes the call and its `model_call` event."""

    def __init__(
        self,
        record: Record,
        run_id: str,
        stage: str,
        round: int,
        attempt: int,
        *,
        reservation_id: int | None = None,
    ) -> None:
        self.record = record
        self.run_id = run_id
        self.stage = stage
        self.round = round
        self.attempt = attempt
        self._reservation_id = reservation_id

    def budget(self) -> str | None:
        return caps_mod.check_budget(self.record.caps(self.run_id), self.record.usage(self.run_id))

    @contextmanager
    def model_call(
        self,
        *,
        role: str,
        model_id: str,
        server: ServerKind,
        initial_cost: tuple[float | None, CostStatus],
    ) -> Iterator[tuple[datetime, "RecordSink"]]:
        """Date a call and, when capped, reserve its cost under the taste lock."""
        record = self.record
        if self.stage not in TASTE_STAGES or record._taste_daily_cap == 0:
            yield record._clock(), self
            return

        # All processes using this record share the lock. Release it after committing
        # the reservation so other runs can use the remaining budget during the call.
        path = record.path.resolve()
        try:
            lock = path.with_name(path.name + ".taste.lock").open("ab")
        except OSError as exc:
            raise MeterError("the taste cost meter could not open its lock") from exc
        with lock:
            try:
                while True:
                    reason = self.budget()
                    if reason is not None:
                        raise CapReachedError(reason)
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        sleep(0.1)
                at = record._clock()
                if record.taste_cap_reached(at):
                    raise CapReachedError(TASTE_CAP_REASON)
                cost_usd, cost_status = initial_cost
                # Committed before entering the provider. A crash leaves this row
                # counting against the day at the unknown-cost estimate or known cost.
                reserved = record._book(
                    self.run_id,
                    self.stage,
                    self.round,
                    self.attempt,
                    ModelCallRecord(
                        role=role,
                        model_id=model_id,
                        at=at,
                        duration_ms=0,
                        outcome="pending",
                        cost_usd=cost_usd,
                        cost_status=cost_status,
                        server=server,
                    ),
                    write_event=False,
                )
            except (OSError, sqlite3.Error) as exc:
                raise MeterError("the taste cost meter could not reserve today's spend") from exc
        yield (
            at,
            RecordSink(
                record,
                self.run_id,
                self.stage,
                self.round,
                self.attempt,
                reservation_id=reserved,
            ),
        )

    def book(self, call: ModelCallRecord) -> None:
        self.record._book(
            self.run_id,
            self.stage,
            self.round,
            self.attempt,
            call,
            reservation_id=self._reservation_id,
        )


def open_record(path: Path, *, clock: Clock = utc_now, taste_daily_cap: float = 0.0) -> Record:
    """Open the record at `path`, creating or migrating it."""
    return Record(path, clock=clock, taste_daily_cap=taste_daily_cap)
