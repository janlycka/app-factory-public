"""The dashboard (M23, ADR-026): what is outstanding for the person, and usage metrics.

`outstanding(engine)` is `GET /outstanding`: one item per thing waiting for a person, each
with a fixed title set here and a stable id `<kind>:<what it points to>`, newest first:
- `spec` / `result`: a run `waiting` whose latest `waiting_for_approval` event is of that
  kind;
- `resume`: a run that `Engine.resume` would carry on: `interrupted` (an unexpected error)
  or `running` with its owner process gone (killed mid-stage, as `Record.claim` decides),
  when no live process holds it and its checkpoint has a next step; or `stopped` by the
  daily taste cap while that cap is no longer reached today (resuming before then does
  nothing). A run stopped by its own caps, a guard or a rejection is finished: its
  checkpoint has no next step, so it is not listed;
- `request`: a phone request not started yet that its app would take now (not busy, a
  delivered commit, a valid text: the start route's checks);
- `rule`: a proposed rule (the Inbox);
- `pitch`: a ready pitch not opened yet (`pitch.pitch_status`);
- `setup`: a required setup row that is red (`ok` false; optional rows are left out);
- `mark_done`: a delivered run from the ideas repo asks to mark its idea done there
  (ADR-033): asked after delivery, or a write that failed. The app page also offers it
  for a run delivered before ADR-033 that was never asked (M56 E5).

`metrics(engine)` is `GET /metrics`. Both read only: the record (each query on an index,
the metrics within 30 days), the rule files, the cached setup facts (no probe is started)
and the run checkpoints; no model call, no write. (M39 `trend` reads every finished run.)
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import statistics
import subprocess
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from app_factory import config, criteria, flutter_target, mark_done, nodes, pitch, setup_check
from app_factory.config import EUR_PER_USD, Settings
from app_factory.errors import WorkspaceEscapeError
from app_factory.plugs import contained_path
from app_factory.record import Record, follow_up_input_refusal, from_iso, to_iso, utc_now

TITLES: dict[str, str] = {
    "spec": "Answer the spec",
    "result": "Approve the result",
    "resume": "Resume the run",
    "request": "Start the request",
    "rule": "Decide on a proposed rule",
    "pitch": "Look at the pitch",
    "setup": "Finish the setup",
    "mark_done": mark_done.TITLE,
}
"""The fixed title of each kind (the contract in `docs/milestones/M23.criteria.md`)."""

DETAIL_CHARS = 120
"""The longest `detail` (an idea's first line, a rule's principle)."""

ICON_FILE = ("icon", "icon.png")
"""Where a run's drawn icon is kept under `<artifacts>/<run_id>/` (`api.read_icon`)."""


def available(engine: Any) -> bool:
    """The dashboard needs a real engine: its record and rulebook (a test fake has
    neither, and the routes are then 404)."""
    return isinstance(getattr(engine, "record", None), Record) and hasattr(engine, "rulebook")


def _short(text: str | None) -> str:
    lines = (text or "").strip().splitlines()
    line = lines[0] if lines else ""
    return line if len(line) <= DETAIL_CHARS else line[: DETAIL_CHARS - 1] + "…"


def _iso(text: str) -> str:
    return to_iso(from_iso(text))


def _item(
    kind: str,
    ref: str,
    *,
    detail: str,
    since: str,
    app_id: str | None = None,
    run_id: str | None = None,
    rule_id: str | None = None,
    request_id: int | None = None,
) -> dict[str, Any]:
    return {
        "id": f"{kind}:{ref}",
        "kind": kind,
        "title": TITLES[kind],
        "detail": detail,
        "app_id": app_id,
        "run_id": run_id,
        "rule_id": rule_id,
        "request_id": request_id,
        "since": since,
    }


def newest_first(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """By `since`, newest first; equal times by id (a stable order)."""
    by_id = sorted(items, key=lambda i: str(i["id"]))
    return sorted(by_id, key=lambda i: from_iso(str(i["since"])), reverse=True)


# --- the items ---


def _resumable(engine: Any, row: dict[str, Any]) -> bool:
    """An `interrupted` or `running` run: no live process holds it (else `claim` refuses)
    and its checkpoint has a next step (else `_prepare_resume` says it has finished)."""
    if row["owner_alive"]:
        return False
    return bool(engine.state(str(row["run_id"])).next)


def run_items(engine: Any, app_id: str | None = None) -> list[dict[str, Any]]:
    """`spec`, `result` and `resume` items of one app's runs, or of every run."""
    record: Record = engine.record
    out: list[dict[str, Any]] = []
    cap_reached: bool | None = None
    for r in record.outstanding_runs(app_id):
        run_id = str(r["run_id"])
        detail = str(r["title"]) if r["title"] else _short(r["idea"])
        common: dict[str, Any] = {"detail": detail, "app_id": r["app_id"], "run_id": run_id}
        if r["status"] == "waiting":
            kind = (r["wait_data"] or {}).get("kind")
            if kind not in ("spec", "result") or r["wait_at"] is None:
                continue
            out.append(_item(str(kind), run_id, since=_iso(str(r["wait_at"])), **common))
            continue
        if r["status"] == "stopped":
            if cap_reached is None:
                cap_reached = record.taste_cap_reached()
            if cap_reached:
                continue
        elif not _resumable(engine, r):  # interrupted, or running
            continue
        out.append(_item("resume", run_id, since=_iso(str(r["updated_at"])), **common))
    return out


def request_items(record: Record, app_id: str | None = None) -> list[dict[str, Any]]:
    return [
        _item(
            "request",
            str(q["request_id"]),
            detail=str(q["app_title"]),
            since=_iso(str(q["pulled_at"])),
            app_id=str(q["app_id"]),
            request_id=int(q["request_id"]),
        )
        for q in record.startable_request_rows(app_id)
        if follow_up_input_refusal(str(q["text"]), str(q["kind"])) is None
    ]


def pitch_item(engine: Any, app_id: str, title: str) -> dict[str, Any] | None:
    status = pitch.pitch_status(engine, app_id)
    if status.get("state") != "ready" or status.get("opened"):
        return None
    since = status.get("updated_at")
    return _item(
        "pitch",
        app_id,
        detail=title,
        since=_iso(str(since)) if since else to_iso(utc_now()),
        app_id=app_id,
    )


def rule_items(engine: Any) -> list[dict[str, Any]]:
    """One item per proposed rule; `since` is its latest status row, else its date."""
    record: Record = engine.record
    rules, _problems = engine.rulebook.load()
    out: list[dict[str, Any]] = []
    for rule in rules:
        if rule.status != "proposed":
            continue
        history = record.rule_history(rule.id)
        if history:
            since = _iso(str(history[-1]["at"]))
        else:
            since = to_iso(datetime.combine(rule.source.date, time.min, tzinfo=UTC))
        out.append(
            _item("rule", rule.id, detail=_short(rule.principle), since=since, rule_id=rule.id)
        )
    return out


def setup_items(setup: setup_check.SetupService | None, since: datetime) -> list[dict[str, Any]]:
    """The red required rows, from the cached facts (no probe is started, unlike
    `GET /setup`). The checklist is a state, not an event: `since` is given (the API
    gives the time it started, so the item stays the same while nothing changes)."""
    if setup is None:
        return []
    facts = setup_check.facts(setup.settings, setup.record, setup.source_key, setup.probes)
    return [
        _item("setup", str(row["id"]), detail=str(row["label"]), since=to_iso(since))
        for row in setup_check.answer(facts)["items"]
        if row["ok"] is False and not row["optional"]
    ]


def mark_done_items(
    engine: Any, app_id: str | None = None, *, offers: bool = False
) -> list[dict[str, Any]]:
    """`mark_done` items (ADR-033); `offers`: the app page's offers too (M56 E5)."""
    if not hasattr(engine, "settings"):
        return []
    return [
        _item(
            "mark_done",
            str(m["run_id"]),
            detail=str(m["title"] or m["idea_id"]),
            since=_iso(str(m["since"])),
            app_id=m["app_id"],
            run_id=str(m["run_id"]),
        )
        for m in mark_done.items(engine, app_id, offers=offers)
    ]


def app_items(engine: Any) -> dict[str, list[dict[str, Any]]]:
    """Each app's own items (runs, requests, pitch), newest first, by app id; every app
    is a key."""
    record: Record = engine.record
    by_app: dict[str, list[dict[str, Any]]] = {}
    for app_id, title in record.app_titles().items():
        items = by_app.setdefault(app_id, [])
        found = pitch_item(engine, app_id, title)
        if found is not None:
            items.append(found)
    for item in run_items(engine) + request_items(record) + mark_done_items(engine):
        if item["app_id"] is not None and item["app_id"] in by_app:
            by_app[item["app_id"]].append(item)
    return {k: newest_first(v) for k, v in by_app.items()}


def items_of_app(engine: Any, app_id: str, title: str) -> list[dict[str, Any]]:
    record: Record = engine.record
    items = run_items(engine, app_id) + request_items(record, app_id)
    items += mark_done_items(engine, app_id, offers=True)
    found = pitch_item(engine, app_id, title)
    if found is not None:
        items.append(found)
    return newest_first(items)


def outstanding(
    engine: Any,
    *,
    setup: setup_check.SetupService | None = None,
    setup_since: datetime | None = None,
) -> list[dict[str, Any]]:
    """`GET /outstanding`: every item, newest first. `setup_since`: the `since` of the
    setup items (default now)."""
    at = setup_since if setup_since is not None else utc_now()
    by_app = app_items(engine)
    items = [i for group in by_app.values() for i in group]
    # a run with no app (before ADR-013) still gets its approval or resume item
    items += [i for i in run_items(engine) if i["app_id"] is None]
    items += rule_items(engine) + setup_items(setup, at)
    return newest_first(items)


# --- the app page's extras ---


def icon_run(artifacts: Path, run_ids: list[str]) -> str | None:
    """The first run of `run_ids` (pass them newest first) with a drawn icon: a regular
    file at `<artifacts>/<run_id>/icon/icon.png`, no link on the way."""
    for run_id in run_ids:
        folder = artifacts / run_id
        parts = [folder, folder / ICON_FILE[0], folder / ICON_FILE[0] / ICON_FILE[1]]
        if any(p.is_symlink() for p in parts):
            continue
        if parts[-1].is_file():
            return run_id
    return None


def overview(engine: Any, run_ids: list[str]) -> dict[str, Any] | None:
    """The overview (M22, `Spec.overview`) of the newest run in `run_ids` (pass them
    newest first) whose spec has one; None when none has."""
    for run_id in run_ids:
        values = engine.state(run_id).values or {}
        spec = values.get("spec") if isinstance(values, dict) else None
        found = spec.get("overview") if isinstance(spec, dict) else None
        if isinstance(found, dict) and found:
            return found
    return None


WEB_ENTRY = "index.html"
"""The file a delivered web app opens with."""
RUN_DIR = "run"
"""`<data>/run/<app_id>/<commit>/`: a delivered commit's files, exported for Run."""
EXPORT_MAX_BYTES = 64 * 1024 * 1024
"""A delivered commit with more bytes than this is not exported (Run is then null)."""
EXPORT_MAX_FILES = 5000
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
APP_ID = re.compile(r"a-\d{8}-[0-9a-f]{6}")
GIT_SECONDS = 60


def delivered_workspace(workspaces: Path, name: str) -> Path | None:
    """The app's workspace, resolved, only when it lies inside the resolved workspaces
    folder (hard rule 2, as `nodes.workspace_of`); None otherwise (a link out, `..`)."""
    root = workspaces.resolve()
    ws = (root / name).resolve()
    if ws == root or not ws.is_relative_to(root):
        return None
    return ws


def _git_bytes(ws: Path, *args: str, stdin: bytes | None = None) -> bytes | None:
    """One git command in `ws` as `nodes.git` runs it (the factory's identity, `GIT_SAFE`,
    the child environment, a timeout), its stdout as bytes; None when it fails."""
    try:
        done = subprocess.run(
            ["git", *nodes.GIT_IDENTITY, *nodes.GIT_SAFE, *args],
            cwd=ws,
            env=config.child_env(),
            input=stdin,
            capture_output=True,
            timeout=GIT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def _tree(ws: Path, commit: str) -> list[tuple[str, str]] | None:
    """The commit's regular files as (path, blob id); links and submodules are left out.
    None when the commit is unknown, a path is not plain, or it is over the caps."""
    out = _git_bytes(ws, "ls-tree", "-r", "-z", "-l", "--full-tree", commit)
    if out is None:
        return None
    files: list[tuple[str, str]] = []
    total = 0
    for entry in out.split(b"\0"):
        if not entry:
            continue
        meta, _, raw = entry.partition(b"\t")
        mode, kind, blob, size = meta.decode("ascii", "replace").split()
        if kind != "blob" or mode not in ("100644", "100755"):
            continue
        path = raw.decode("utf-8", "surrogateescape")
        parts = path.split("/")
        if path.startswith("/") or any(p in ("", ".", "..") for p in parts):
            return None
        total += int(size)
        files.append((path, blob))
        if total > EXPORT_MAX_BYTES or len(files) > EXPORT_MAX_FILES:
            return None
    return files


def _export(ws: Path, commit: str, dest: Path) -> bool:
    """Write the commit's regular files into `dest` (absent), through a temporary folder
    renamed into place. Blobs are read raw (`cat-file --batch`): no filter, attribute or
    hook of the workspace runs. False when anything fails; nothing is left half-written."""
    files = _tree(ws, commit)
    if files is None:
        return False
    data = _git_bytes(ws, "cat-file", "--batch", stdin="".join(f"{b}\n" for _, b in files).encode())
    if data is None:
        return False
    tmp = dest.parent / f".tmp-{commit[:12]}-{secrets.token_hex(4)}"
    try:
        tmp.mkdir(parents=True)
        at = 0
        for path, blob in files:
            header_end = data.index(b"\n", at)
            got, kind, size = data[at:header_end].decode("ascii").split()
            if got != blob or kind != "blob":
                return False
            start = header_end + 1
            body = data[start : start + int(size)]
            at = start + int(size) + 1
            target = contained_path(tmp, path)
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "xb") as handle:  # never through a link
                handle.write(body)
        try:
            os.rename(tmp, dest)
        except OSError:
            if not dest.is_dir():  # another request won the race: its copy is the same
                return False
        return True
    except (OSError, ValueError, WorkspaceEscapeError):
        return False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def run_entry(settings: Settings, found: dict[str, Any]) -> dict[str, Any] | None:
    """`GET /apps/{id}`'s `run` (M23): how the delivered app runs here. `found` is
    `Record.app`'s dict. A phone app: `{"kind": "phone", "run_id"}` (its delivered run).
    A web app: `{"kind": "web", "path"}`, the absolute path of `index.html` in the
    DELIVERED commit, exported once into `<data>/run/<app_id>/<commit>/` (reused after),
    so a follow-up changing the workspace never makes Run open unapproved code. The
    workspace must lie inside the workspaces folder after resolving links, and the
    exported `index.html` must be a regular file inside the export (hard rule 2's
    check). Else None: not delivered, no commit, no such file, a link out, another
    target. A delivered run before targets (ADR-019) is web."""
    run_id = found.get("delivered_run")
    if run_id is None:
        return None
    target = found.get("target") or criteria.WEB
    if target == flutter_target.TARGET:
        return {"kind": "phone", "run_id": str(run_id)}
    if target != criteria.WEB:
        return None
    commit, app_id = str(found.get("head") or ""), str(found.get("app_id") or "")
    if not COMMIT.fullmatch(commit) or not APP_ID.fullmatch(app_id):
        return None
    ws = delivered_workspace(settings.workspaces_dir, str(found["workspace"]))
    if ws is None:
        return None
    dest = settings.data_dir / RUN_DIR / app_id / commit
    if dest.is_symlink():
        return None
    if not dest.is_dir() and not _export(ws, commit, dest):
        return None
    try:
        path = contained_path(dest, WEB_ENTRY)
    except (WorkspaceEscapeError, OSError):
        return None
    return {"kind": "web", "path": str(path)} if path.is_file() else None


# --- the metrics ---


def metrics(engine: Any, now: datetime | None = None) -> dict[str, Any]:
    """`GET /metrics`. Run counts are by `created_at` (7 and 30 days back from `now`);
    costs are the booked calls' known costs by the call's time, a call with no cost is
    counted in `unknown_cost_calls_30d` and never as 0; `local_calls_7d` counts calls
    booked `local`; "today" is the local calendar day (as the taste cap's day). A run's
    minutes are from its creation to its latest `run_finished` event (time waiting at an
    approval included), over delivered and stopped runs."""
    record: Record = engine.record
    at = now if now is not None else utc_now()
    week, month = at - timedelta(days=7), at - timedelta(days=30)
    day = at.astimezone().date()
    today = datetime.combine(day, time.min).astimezone()

    runs = record.runs_created_since(month)
    runs_7d = [r for r in runs if from_iso(r["created_at"]) >= week]
    finished = [r for r in runs if r["status"] in ("delivered", "stopped")]
    delivered_30d = sum(1 for r in finished if r["status"] == "delivered")
    minutes = [
        (from_iso(r["finished_at"]) - from_iso(r["created_at"])).total_seconds() / 60
        for r in finished
        if r["finished_at"] is not None
    ]

    calls = record.calls_since(month)
    calls_7d = [c for c in calls if from_iso(c["at"]) >= week]

    def known(rows: list[dict[str, Any]]) -> float:
        return round(sum(float(c["cost_usd"]) for c in rows if c["cost_usd"] is not None), 6)

    rules, _problems = engine.rulebook.load()
    settings = getattr(engine, "settings", None)
    return {
        "daily": _daily(runs, calls, day),
        # M39 T1: "Is the factory getting better?": per-run quality and its weekly medians.
        **trend(record, day),
        # M35 S1: the desktop shows the known cost in euro at this rate.
        "eur_per_usd": settings.eur_per_usd if isinstance(settings, Settings) else EUR_PER_USD,
        "runs_7d": len(runs_7d),
        "delivered_7d": sum(1 for r in runs_7d if r["status"] == "delivered"),
        "stopped_7d": sum(1 for r in runs_7d if r["status"] == "stopped"),
        "delivered_rate_30d": delivered_30d / len(finished) if finished else None,
        "cost_today_usd": known([c for c in calls if from_iso(c["at"]) >= today]),
        "cost_7d_usd": known(calls_7d),
        "cost_30d_usd": known(calls),
        "unknown_cost_calls_30d": sum(1 for c in calls if c["cost_usd"] is None),
        "model_calls_7d": len(calls_7d),
        "local_calls_7d": sum(1 for c in calls_7d if c["cost_status"] == "local"),
        "tokens_7d": sum(
            int(c["input_tokens"] or 0) + int(c["output_tokens"] or 0) for c in calls_7d
        ),
        # M37 D7: the hours the factory has worked, all time and in the same week.
        **working_hours(record, at, week),
        # M37 D5: the same week's tokens split by vendor.
        "vendor_tokens_7d": vendor_tokens(record, week),
        "median_run_minutes_30d": round(statistics.median(minutes), 1) if minutes else None,
        "apps": record.app_count(),
        "rules_approved": sum(1 for r in rules if r.status == "approved"),
    }


_RUN_SPANS_SQL = (
    "SELECT r.created_at, r.status,"
    " (SELECT MAX(e.at) FROM events e WHERE e.run_id = r.id AND e.type = 'run_finished')"
    "   AS finished_at,"
    " (SELECT MAX(e.at) FROM events e WHERE e.run_id = r.id) AS last_at"
    " FROM runs r"
)


def working_hours(record: Record, now: datetime, week: datetime) -> dict[str, float]:
    """M37 D7: the hours the factory has worked: every run's wall-clock span, from its
    creation to its end, added up (`working_hours_total`), and the same spans cut to the
    week from `week` to `now` (`working_hours_7d`). A run's end is its latest
    `run_finished` event; a run still `running` ends now; any other run without a finish
    (waiting for a person, interrupted) ends at its latest event. The record keeps no
    working spans inside a run, so time waiting for a person between start and end
    counts."""
    total = week_s = 0.0
    rows = record._read(_RUN_SPANS_SQL, ())  # pyright: ignore[reportPrivateUsage]
    for r in rows:
        start = from_iso(str(r["created_at"]))
        if r["finished_at"] is not None:
            end = from_iso(str(r["finished_at"]))
        elif r["status"] == "running":
            end = now
        else:
            end = from_iso(str(r["last_at"])) if r["last_at"] is not None else start
        end = min(end, now)
        total += max(0.0, (end - start).total_seconds())
        week_s += max(0.0, (end - max(start, week)).total_seconds())
    return {
        "working_hours_total": round(total / 3600, 2),
        "working_hours_7d": round(week_s / 3600, 2),
    }


VENDORS = ("claude", "codex", "grok", "own")
"""M37 D5: the vendors of `vendor_tokens_7d`, in the order the desktop draws them."""

_VENDOR_PREFIXES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("claude", ("claude", "anthropic/")),
    ("codex", ("gpt", "o1", "o3", "o4", "codex", "openai/")),
    ("grok", ("grok", "x-ai/")),
)


def vendor_of(model_id: str) -> str:
    """M37 D5: a booked call's vendor from its model name: `claude`, `codex`, `grok`, or
    `own` for anything else (a model on his own server, the scripted model)."""
    name = model_id.strip().lower()
    for vendor, prefixes in _VENDOR_PREFIXES:
        if name.startswith(prefixes):
            return vendor
    return "own"


def vendor_tokens(record: Record, since: datetime) -> dict[str, int]:
    """M37 D5: the tokens (input and output) of every call booked at or after `since`, by
    [vendor_of] its model; a call that reported no tokens adds 0."""
    out: dict[str, int] = dict.fromkeys(VENDORS, 0)
    rows = record._read(  # pyright: ignore[reportPrivateUsage]
        "SELECT model_id, input_tokens, output_tokens FROM model_calls WHERE at >= ?",
        (to_iso(since),),
    )
    for r in rows:
        out[vendor_of(str(r["model_id"] or ""))] += int(r["input_tokens"] or 0) + int(
            r["output_tokens"] or 0
        )
    return out


DAILY_DAYS = 14
"""M34 E1 (ADR-031): `/metrics`' `daily` covers this many local calendar days."""


def _daily(
    runs: list[dict[str, Any]], calls: list[dict[str, Any]], today: date
) -> list[dict[str, Any]]:
    """M34 E1: one entry per local calendar day, oldest first, `today` last. Runs by their
    `created_at`'s local day, calls by their `at`'s local day (as `cost_today_usd`).
    `cost_usd` is the known cost; a call without one is counted in `unknown_cost_calls`,
    never as 0. `median_run_minutes` is over the day's runs that are delivered or stopped
    (by the run's creation day, as the 30-day median), None when there are none. `runs` and
    `calls` are the 30-day rows, which hold every row of the 14 days."""
    days = [today - timedelta(days=n) for n in range(DAILY_DAYS - 1, -1, -1)]
    runs_on: dict[date, list[dict[str, Any]]] = {d: [] for d in days}
    calls_on: dict[date, list[dict[str, Any]]] = {d: [] for d in days}
    for r in runs:
        runs_on.get(from_iso(r["created_at"]).astimezone().date(), []).append(r)
    for c in calls:
        calls_on.get(from_iso(c["at"]).astimezone().date(), []).append(c)
    out: list[dict[str, Any]] = []
    for d in days:
        day_runs, day_calls = runs_on[d], calls_on[d]
        minutes = [
            (from_iso(r["finished_at"]) - from_iso(r["created_at"])).total_seconds() / 60
            for r in day_runs
            if r["status"] in ("delivered", "stopped") and r["finished_at"] is not None
        ]
        out.append(
            {
                "day": d.isoformat(),
                "runs": len(day_runs),
                "delivered": sum(1 for r in day_runs if r["status"] == "delivered"),
                "stopped": sum(1 for r in day_runs if r["status"] == "stopped"),
                "cost_usd": round(
                    sum(float(c["cost_usd"]) for c in day_calls if c["cost_usd"] is not None), 6
                ),
                "unknown_cost_calls": sum(1 for c in day_calls if c["cost_usd"] is None),
                "model_calls": len(day_calls),
                "local_calls": sum(1 for c in day_calls if c["cost_status"] == "local"),
                "tokens": sum(
                    int(c["input_tokens"] or 0) + int(c["output_tokens"] or 0) for c in day_calls
                ),
                "median_run_minutes": (round(statistics.median(minutes), 1) if minutes else None),
            }
        )
    return out


TREND_RUNS = 12
"""M39 T1: `/metrics`' `trend` holds this many finished runs."""

TREND_WEEKS = 6
"""M39 T1: `/metrics`' `trend_weeks` covers this many local weeks, this one last."""

# A finished run's measures. `finished_at`: its latest `run_finished` event (its last update
# when it has none). `tokens`: the input+output tokens its calls reported; NULL when none of
# them reported any (unknown, never 0, as hard rule 7 has it for cost); a call that
# reported nothing (a timeout, a failed call) adds nothing. `build_rounds`: the distinct
# rounds of its `build` stage rows. A build's round is the number of reviews before it
# (`nodes.round_of`): 0 for the first build, one more for each fix round the review sent
# back, a retry keeping its round; so the fix rounds are the build rounds after the first.
_TREND_SQL = (
    "SELECT r.id AS run_id, r.created_at, r.status,"
    " COALESCE((SELECT MAX(e.at) FROM events e"
    "   WHERE e.run_id = r.id AND e.type = 'run_finished'), r.updated_at) AS finished_at,"
    " (SELECT SUM(COALESCE(m.input_tokens, 0) + COALESCE(m.output_tokens, 0))"
    "   FROM model_calls m WHERE m.run_id = r.id"
    "   AND (m.input_tokens IS NOT NULL OR m.output_tokens IS NOT NULL)) AS tokens,"
    " (SELECT COUNT(DISTINCT s.round) FROM stages s"
    "   WHERE s.run_id = r.id AND s.stage = 'build') AS build_rounds"
    " FROM runs r WHERE r.status IN ('delivered', 'stopped')"
)


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 1) if values else None


def trend(record: Record, today: date) -> dict[str, list[dict[str, Any]]]:
    """M39 T1: `trend`, the last `TREND_RUNS` finished runs (delivered or stopped) by
    their finish, oldest first, each `{run_id, finished_at, status, tokens, minutes,
    fix_rounds}`; `trend_weeks`, the last `TREND_WEEKS` local weeks (Monday to Sunday, the
    one holding `today` last), each `{week_start, finished, delivered, delivered_rate,
    tokens, minutes, fix_rounds}` over the runs that finished in it: the delivered share
    (None with none finished) and the medians, tokens over the delivered runs whose tokens
    are known. Minutes are wall-clock, creation to finish (time waiting for a person
    included, as `median_run_minutes_30d`). Reads every finished run: one row each, a
    personal factory has a few hundred at most."""
    rows = record._read(_TREND_SQL, ())  # pyright: ignore[reportPrivateUsage]
    runs: list[dict[str, Any]] = []
    for r in rows:
        finished = from_iso(str(r["finished_at"]))
        runs.append(
            {
                "run_id": str(r["run_id"]),
                "finished_at": finished.isoformat(),
                "status": str(r["status"]),
                "tokens": int(r["tokens"]) if r["tokens"] is not None else None,
                "minutes": round(
                    max(0.0, (finished - from_iso(str(r["created_at"]))).total_seconds()) / 60, 1
                ),
                "fix_rounds": max(0, int(r["build_rounds"] or 0) - 1),
                "_at": finished,
            }
        )
    runs.sort(key=lambda r: r["_at"])
    monday = today - timedelta(days=today.weekday())
    starts = [monday - timedelta(weeks=n) for n in range(TREND_WEEKS - 1, -1, -1)]
    in_week: dict[date, list[dict[str, Any]]] = {s: [] for s in starts}
    for r in runs:
        local = r["_at"].astimezone().date()
        in_week.get(local - timedelta(days=local.weekday()), []).append(r)
    weeks: list[dict[str, Any]] = []
    for s in starts:
        week = in_week[s]
        delivered = [r for r in week if r["status"] == "delivered"]
        weeks.append(
            {
                "week_start": s.isoformat(),
                "finished": len(week),
                "delivered": len(delivered),
                "delivered_rate": len(delivered) / len(week) if week else None,
                "tokens": _median([r["tokens"] for r in delivered if r["tokens"] is not None]),
                "minutes": _median([r["minutes"] for r in week]),
                "fix_rounds": _median([r["fix_rounds"] for r in week]),
            }
        )
    last = [{k: v for k, v in r.items() if k != "_at"} for r in runs[-TREND_RUNS:]]
    return {"trend": last, "trend_weeks": weeks}
